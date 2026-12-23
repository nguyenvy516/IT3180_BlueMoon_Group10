"""Blueprint Quản lý khoản thu & Thông báo thu phí — TV3 phụ trách (UC12–UC14)."""

from datetime import date, timedelta
from decimal import Decimal
from math import ceil
from flask import (
    Blueprint,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.decorators import bqt_required
from app.models import (
    Apartment,
    BillingPeriod,
    CALC_METHOD_PER_SQM,
    CALC_METHOD_PER_VEHICLE,
    CALC_METHOD_UTILITY_BILL,
    FEE_GROUP_MANDATORY,
    FEE_GROUP_VOLUNTARY,
    FEE_STATUS_CLOSED,
    FEE_STATUS_OPEN,
    FEE_SUBTYPE_ELECTRICITY,
    FEE_SUBTYPE_INTERNET,
    FEE_SUBTYPE_MANAGEMENT,
    FEE_SUBTYPE_OTHER,
    FEE_SUBTYPE_PARKING_CAR,
    FEE_SUBTYPE_PARKING_MOTORBIKE,
    FEE_SUBTYPE_SERVICE,
    FEE_SUBTYPE_WATER,
    FeeType,
    HOUSEHOLD_ACTIVE,
    Household,
    Invoice,
    InvoiceItem,
    NOTIF_MANDATORY,
    NOTIF_VOLUNTARY,
    Notification,
    PERIOD_STATUS_FINALIZED,
    Payment,
    PaymentAllocation,
    VEHICLE_ACTIVE,
    VEHICLE_TYPE_CAR,
    VEHICLE_TYPE_MOTORBIKE,
    db,
)
from app.utils import (
    format_area,
    format_date_vn,
    format_vnd,
    generate_sequence_code,
    get_period_utility_map,
    parse_date_vn,
    today_vn,
)

fees_bp = Blueprint("fees", __name__, url_prefix="/fees")

_ALL_MANDATORY_SUBTYPES = (
    FEE_SUBTYPE_SERVICE,
    FEE_SUBTYPE_MANAGEMENT,
    FEE_SUBTYPE_PARKING_MOTORBIKE,
    FEE_SUBTYPE_PARKING_CAR,
    FEE_SUBTYPE_ELECTRICITY,
    FEE_SUBTYPE_WATER,
    FEE_SUBTYPE_INTERNET,
)
_DUE_SOON_DAYS = 3
_BATCHES_PER_PAGE = 10


def _default_bank_info() -> str:
    return (
        f"STK: {current_app.config['BQT_ACCOUNT_NO']} – "
        f"{current_app.config['BQT_BANK_NAME']} – Chủ TK: {current_app.config['BQT_ACCOUNT_NAME']}"
    )


def _safe_fees_next_url(raw_url: str | None) -> str | None:
    """Chỉ cho phép chuyển hướng nội bộ trong phân hệ /fees/ để chống Open Redirect."""
    val = (raw_url or "").strip()
    if val.startswith("/fees/") and "//" not in val and "\r" not in val and "\n" not in val:
        return val
    return None


def _validate_mandatory_price(subtype: str, name: str, unit_price: int) -> str | None:
    """Kiểm tra khung đơn giá chặt chẽ theo phân loại subtype."""
    if subtype == FEE_SUBTYPE_SERVICE:
        if unit_price < 2500 or unit_price > 16500:
            return "Đơn giá Phí dịch vụ chung cư phải từ 2.500 đến 16.500 đồng/m²/tháng."
    elif subtype == FEE_SUBTYPE_MANAGEMENT:
        if unit_price < 7000:
            return "Đơn giá Phí quản lý chung cư tối thiểu là 7.000 đồng/m²/tháng."
    elif subtype in (FEE_SUBTYPE_PARKING_MOTORBIKE, FEE_SUBTYPE_PARKING_CAR):
        if unit_price <= 0:
            return f"Đơn giá '{name}' phải là số nguyên dương (> 0 đồng/xe/tháng)."
    elif unit_price <= 0:
        return "Đơn giá phải là số nguyên dương (> 0)."
    return None


def _has_open_duplicate_name(name: str, fee_group: str, exclude_id: int | None = None) -> bool:
    """Kiểm tra trùng tên khoản thu đang mở cùng nhóm (hỗ trợ đầy đủ Unicode tiếng Việt)."""
    target = name.lower()
    open_fees = FeeType.query.filter_by(fee_group=fee_group, status=FEE_STATUS_OPEN).all()
    for f in open_fees:
        if exclude_id is not None and f.id == exclude_id:
            continue
        if (f.name or "").strip().lower() == target:
            return True
    return False


def _active_households_ordered() -> list[Household]:
    return (
        Household.query.options(
            selectinload(Household.apartment),
            selectinload(Household.residents),
        )
        .join(Apartment, Household.apartment_id == Apartment.id)
        .filter(Household.status == HOUSEHOLD_ACTIVE)
        .order_by(Apartment.floor_number.asc(), Apartment.apartment_number.asc())
        .all()
    )


def _publish_mandatory_notifications(
    period: BillingPeriod,
    *,
    actor_id: int,
    title: str,
    due_date: date,
    bank_info: str,
    target_scope: str = "ALL",
    manual_ids: set[int] | None = None,
    note: str = "",
) -> tuple[str | None, int]:
    """Tạo một đợt thông báo phí bắt buộc cho kỳ đã chốt (chưa commit)."""
    invoices = (
        Invoice.query.options(
            selectinload(Invoice.household).selectinload(Household.apartment),
            selectinload(Invoice.household).selectinload(Household.residents),
            selectinload(Invoice.items).selectinload(InvoiceItem.fee_type),
            selectinload(Invoice.allocations).selectinload(PaymentAllocation.payment),
        )
        .join(Household, Invoice.household_id == Household.id)
        .join(Apartment, Household.apartment_id == Apartment.id)
        .filter(Invoice.billing_period_id == period.id)
        .order_by(Apartment.floor_number.asc(), Apartment.apartment_number.asc())
        .all()
    )

    eligible: list[Invoice] = []
    manual_set = manual_ids or set()
    for inv in invoices:
        hh = inv.household
        if hh.status != HOUSEHOLD_ACTIVE:
            continue
        if target_scope == "DEBT_ONLY" and inv.remaining_debt <= 0:
            continue
        if target_scope == "MANUAL" and hh.id not in manual_set:
            continue
        eligible.append(inv)

    if not eligible:
        return None, 0

    batch_code = generate_sequence_code("BATCH", Notification, "batch_code", sep="_", digits=3)
    created_count = 0
    for inv in eligible:
        hh = inv.household
        head = hh.head_resident
        lines = [
            f"Kính gửi hộ gia đình ông/bà {head.full_name if head else ''} – Căn hộ {hh.apartment.apartment_number} ({hh.household_code}),",
            f"Diện tích căn hộ tính phí: {format_area(inv.area_sqm_snapshot)} m².",
        ]
        for it in inv.items:
            lines.append(
                f"• {it.fee_name_snapshot}: {it.formatted_formula} = {format_vnd(it.amount)} VNĐ"
            )
        lines.append(
            f"• Tổng phí kỳ {period.display_name}: {format_vnd(inv.total_amount)} VNĐ "
            f"(Đã xác nhận: {format_vnd(inv.paid_amount)} VNĐ | Còn nợ kỳ này: {format_vnd(inv.remaining_debt)} VNĐ)."
        )
        if inv.previous_debt_snapshot > 0:
            lines.append(
                f"• Nợ tồn đọng kỳ trước (tham chiếu): {format_vnd(inv.previous_debt_snapshot)} VNĐ."
            )
        lines.append(f"Hạn nộp: {format_date_vn(due_date)}.")
        if note:
            lines.append(f"Ghi chú: {note}")

        ncode = generate_sequence_code("TB", Notification, "notif_code", sep="_", digits=3)
        full_title = f"{title} – Căn hộ {hh.apartment.apartment_number}"[:200]
        db.session.add(
            Notification(
                notif_code=ncode,
                batch_code=batch_code,
                household_id=hh.id,
                notif_type=NOTIF_MANDATORY,
                billing_period_id=period.id,
                fee_type_id=None,
                title=full_title,
                content="\n".join(lines),
                due_date=due_date,
                bank_info=bank_info,
                created_by=actor_id,
            )
        )
        db.session.flush()
        created_count += 1

    return batch_code, created_count


def _publish_voluntary_notifications(
    ft: FeeType,
    *,
    actor_id: int,
    title: str,
    due_date: date,
    bank_info: str,
    target_scope: str = "ALL",
    manual_ids: set[int] | None = None,
    note: str = "",
) -> tuple[str | None, int]:
    """Tạo một đợt thông báo vận động đóng góp tự nguyện (chưa commit)."""
    active_households = _active_households_ordered()
    manual_set = manual_ids or set()
    eligible = [
        hh
        for hh in active_households
        if target_scope != "MANUAL" or hh.id in manual_set
    ]
    if not eligible:
        return None, 0

    batch_code = generate_sequence_code("BATCH", Notification, "batch_code", sep="_", digits=3)
    created_count = 0
    for hh in eligible:
        head = hh.head_resident
        sug = (
            f"Mức ủng hộ tham khảo: {format_vnd(ft.suggested_amount)} VNĐ (hoàn toàn tự nguyện, không bắt buộc)."
            if ft.suggested_amount
            else "Mức ủng hộ tùy tâm theo tinh thần tự nguyện."
        )
        lines = [
            f"Kính gửi hộ gia đình ông/bà {head.full_name if head else ''} – Căn hộ {hh.apartment.apartment_number},",
            f"Ban quản trị Chung cư BlueMoon trân trọng thông báo đợt vận động: {ft.name}.",
            ft.description or "",
            sug,
            f"Thời hạn tiếp nhận: {format_date_vn(ft.start_date)} – {format_date_vn(due_date)}.",
        ]
        if note:
            lines.append(f"Ghi chú: {note}")

        ncode = generate_sequence_code("TB", Notification, "notif_code", sep="_", digits=3)
        db.session.add(
            Notification(
                notif_code=ncode,
                batch_code=batch_code,
                household_id=hh.id,
                notif_type=NOTIF_VOLUNTARY,
                billing_period_id=None,
                fee_type_id=ft.id,
                title=title[:200],
                content="\n".join([x for x in lines if x]),
                due_date=due_date,
                bank_info=bank_info,
                created_by=actor_id,
            )
        )
        db.session.flush()
        created_count += 1

    return batch_code, created_count


def _suggest_next_period(existing_codes: set[str], today: date) -> tuple[int, int]:
    """Gợi ý tháng/năm kỳ thu kế tiếp chưa được chốt, bắt đầu từ tháng hiện tại."""
    y, m = today.year, today.month
    for _ in range(24):
        if f"{y:04d}-{m:02d}" not in existing_codes:
            return m, y
        m += 1
        if m > 12:
            m = 1
            y += 1
    return today.month, today.year


def _compute_period_preview(month: int, year: int, fee_ids: list[int], due_date: date):
    if not (1 <= month <= 12) or not (2020 <= year <= 2100):
        return None, "Tháng (1–12) hoặc Năm (2020–2100) của kỳ thu không hợp lệ."

    period_code = f"{year:04d}-{month:02d}"
    if BillingPeriod.query.filter_by(period_code=period_code).first():
        return None, f"Kỳ thu phí {month:02d}/{year} đã được chốt trước đó, không được phép lập trùng lặp."

    if (due_date.year, due_date.month) < (year, month):
        return None, "Hạn thanh toán phải nằm trong hoặc sau tháng của Kỳ thu."

    unique_fee_ids = list(dict.fromkeys(fee_ids))
    fee_types = FeeType.query.filter(
        FeeType.id.in_(unique_fee_ids),
        FeeType.fee_group == FEE_GROUP_MANDATORY,
        FeeType.mandatory_subtype.in_(_ALL_MANDATORY_SUBTYPES),
        FeeType.is_effective_open,
    ).order_by(FeeType.id.asc()).all()
    if not fee_types or len(fee_types) != len(unique_fee_ids):
        return None, "Vui lòng chọn ít nhất 01 khoản phí bắt buộc đang mở hợp lệ."

    active_households = (
        Household.query.options(
            selectinload(Household.apartment),
            selectinload(Household.residents),
            selectinload(Household.vehicles),
        )
        .join(Apartment, Household.apartment_id == Apartment.id)
        .filter(Household.status == HOUSEHOLD_ACTIVE, Apartment.area_sqm > 0)
        .order_by(Apartment.floor_number.asc(), Apartment.apartment_number.asc())
        .all()
    )
    if not active_households:
        return None, "Không có hộ gia đình đang cư trú hợp lệ để lập danh sách thu phí."

    utility_map = get_period_utility_map(period_code)

    # Tính nợ kỳ trước cho từng hộ
    prior_invs = (
        Invoice.query.options(
            selectinload(Invoice.items),
            selectinload(Invoice.allocations).selectinload(PaymentAllocation.payment),
            selectinload(Invoice.billing_period),
        )
        .join(BillingPeriod, Invoice.billing_period_id == BillingPeriod.id)
        .filter(BillingPeriod.period_code < period_code)
        .all()
    )
    prior_debt_map: dict[int, int] = {}
    for inv in prior_invs:
        prior_debt_map[inv.household_id] = prior_debt_map.get(inv.household_id, 0) + inv.remaining_debt

    has_utility_selected = any(ft.calc_method == CALC_METHOD_UTILITY_BILL for ft in fee_types)
    missing_utility_apartments: list[str] = []

    rows = []
    total_period = 0
    total_prior = 0
    for hh in active_households:
        area = hh.apartment.area_sqm
        items_detail = []
        hh_period_sum = 0
        hh_utilities = utility_map.get(hh.id, {})
        if has_utility_selected and not hh_utilities:
            missing_utility_apartments.append(hh.apartment.apartment_number)
        for ft in fee_types:
            if ft.calc_method == CALC_METHOD_PER_VEHICLE:
                target_vtype = (
                    VEHICLE_TYPE_MOTORBIKE
                    if ft.mandatory_subtype == FEE_SUBTYPE_PARKING_MOTORBIKE
                    else VEHICLE_TYPE_CAR
                )
                matched_vehicles = [
                    v
                    for v in hh.vehicles
                    if v.status == VEHICLE_ACTIVE and v.vehicle_type == target_vtype
                ]
                cnt = len(matched_vehicles)
                if cnt == 0:
                    continue
                unit_price_snap = int(ft.unit_price or 0)
                amt = cnt * unit_price_snap
                qty_snap = Decimal(cnt)
                area_snap = Decimal("0.00")
                detail_note = "Biển số: " + ", ".join(v.license_plate for v in matched_vehicles)
            elif ft.calc_method == CALC_METHOD_UTILITY_BILL:
                bill = hh_utilities.get(ft.mandatory_subtype or "")
                if bill is None or int(bill.amount or 0) <= 0:
                    continue
                amt = int(bill.amount)
                qty_snap = Decimal("1.00")
                area_snap = Decimal("0.00")
                unit_price_snap = amt
                detail_note = bill.notes
            else:
                unit_price_snap = int(ft.unit_price or 0)
                amt = int(round(float(area) * unit_price_snap))
                qty_snap = area
                area_snap = area
                detail_note = None

            hh_period_sum += amt
            items_detail.append({
                "fee_type": ft,
                "quantity": qty_snap,
                "area_sqm": area_snap,
                "unit_price": unit_price_snap,
                "detail_note": detail_note,
                "amount": amt,
            })
        prev_debt = prior_debt_map.get(hh.id, 0)
        total_period += hh_period_sum
        total_prior += prev_debt
        rows.append({
            "household": hh,
            "head": hh.head_resident,
            "area": area,
            "items": items_detail,
            "item_amounts": {it["fee_type"].id: it["amount"] for it in items_detail},
            "period_amount": hh_period_sum,
            "previous_debt": prev_debt,
            "grand_total": hh_period_sum + prev_debt,
        })

    fee_totals = {
        ft.id: sum(r["item_amounts"].get(ft.id, 0) for r in rows)
        for ft in fee_types
    }

    return {
        "month": month,
        "year": year,
        "period_code": period_code,
        "display_name": f"{month:02d}/{year}",
        "due_date": due_date,
        "fee_types": fee_types,
        "fee_ids": [f.id for f in fee_types],
        "fee_totals": fee_totals,
        "rows": rows,
        "total_period": total_period,
        "total_prior": total_prior,
        "grand_total": total_period + total_prior,
        "has_utility_selected": has_utility_selected,
        "missing_utility_apartments": missing_utility_apartments,
    }, None


# ==============================================================================
# QUẢN LÝ DANH MỤC KHOẢN THU (UC12)
# ==============================================================================


@fees_bp.route("/categories", methods=["GET"])
@bqt_required
def categories():
    """Danh sách danh mục khoản thu: Phí vận hành (m²), Phí gửi xe, Thu hộ tiện ích & Đóng góp tự nguyện."""
    today = today_vn()
    tomorrow = today + timedelta(days=1)

    mandatory_fees = (
        FeeType.query.filter(
            FeeType.fee_group == FEE_GROUP_MANDATORY,
            FeeType.mandatory_subtype.in_(_ALL_MANDATORY_SUBTYPES),
        )
        .order_by(FeeType.status.desc(), FeeType.id.asc())
        .all()
    )
    sqm_fees = [f for f in mandatory_fees if f.calc_method == CALC_METHOD_PER_SQM]
    parking_fees = [f for f in mandatory_fees if f.calc_method == CALC_METHOD_PER_VEHICLE]
    utility_fees = [f for f in mandatory_fees if f.calc_method == CALC_METHOD_UTILITY_BILL]
    voluntary_fees = (
        FeeType.query.filter_by(fee_group=FEE_GROUP_VOLUNTARY)
        .order_by(FeeType.status.desc(), FeeType.id.desc())
        .all()
    )

    open_mandatory_list = [f for f in mandatory_fees if f.is_effective_open]
    open_sqm_list = [f for f in sqm_fees if f.is_effective_open]
    mandatory_total_rate = sum(int(f.unit_price or 0) for f in open_sqm_list)
    open_voluntary_count = sum(1 for f in voluntary_fees if f.is_effective_open)
    closed_voluntary_count = len(voluntary_fees) - open_voluntary_count

    # Khôi phục dữ liệu + lỗi inline nếu vừa submit modal bị lỗi (không làm mất dữ liệu đang gõ)
    create_state = session.pop("fee_create_state", None) or {}
    edit_state = session.pop("fee_edit_state", None) or {}

    return render_template(
        "fees/categories.html",
        mandatory_fees=mandatory_fees,
        sqm_fees=sqm_fees,
        parking_fees=parking_fees,
        utility_fees=utility_fees,
        voluntary_fees=voluntary_fees,
        mandatory_open_count=len(open_mandatory_list),
        mandatory_total_rate=mandatory_total_rate,
        open_voluntary_count=open_voluntary_count,
        closed_voluntary_count=closed_voluntary_count,
        today_iso=today.isoformat(),
        min_due_iso=tomorrow.isoformat(),
        default_bank=_default_bank_info(),
        active_households=_active_households_ordered(),
        last_batch=request.args.get("last_batch") or "",
        create_data=create_state.get("data", {}),
        create_errors=create_state.get("errors", {}),
        open_create_modal=bool(create_state.get("errors")),
        edit_fee_id=edit_state.get("fee_id"),
        edit_data=edit_state.get("data", {}),
        edit_errors=edit_state.get("errors", {}),
    )


@fees_bp.route("/categories/create", methods=["POST"])
@bqt_required
def create_category():
    """Thêm mới đợt vận động đóng góp tự nguyện (không thêm mục Phí khác ở phiên bản v1)."""
    name = " ".join((request.form.get("name") or "").strip().split())
    fee_group = (request.form.get("fee_group") or FEE_GROUP_VOLUNTARY).strip()
    raw_sug = (request.form.get("suggested_amount") or "").strip().replace(".", "").replace(",", "")
    raw_start = (request.form.get("start_date") or "").strip()
    raw_end = (request.form.get("end_date") or "").strip()
    start_date = parse_date_vn(raw_start)
    end_date = parse_date_vn(raw_end)
    description = (request.form.get("description") or "").strip()
    auto_notify = request.form.get("auto_notify", "1") != "0"

    if fee_group != FEE_GROUP_VOLUNTARY:
        flash(
            "Phiên bản hiện tại chỉ hỗ trợ thêm mới đợt Đóng góp tự nguyện; "
            "các loại phí bắt buộc theo tháng khác (tiền điện, tiền gửi xe...) sẽ được tích hợp tự động ở phiên bản v2.",
            "warning",
        )
        return redirect(url_for("fees.categories"))

    form_data = {
        "name": name,
        "suggested_amount": raw_sug,
        "start_date": raw_start,
        "end_date": raw_end,
        "description": description,
        "auto_notify": "1" if auto_notify else "0",
    }
    errors: dict[str, str] = {}

    if len(name) < 3 or len(name) > 150:
        errors["name"] = "Tên đợt đóng góp phải từ 3–150 ký tự."
    elif _has_open_duplicate_name(name, FEE_GROUP_VOLUNTARY):
        errors["name"] = "Tên đợt đóng góp này đã tồn tại trong danh mục đang mở."

    suggested_amount = None
    if raw_sug:
        try:
            suggested_amount = int(raw_sug)
            if suggested_amount < 1000:
                errors["suggested_amount"] = "Mức gợi ý tham khảo tối thiểu là 1.000 VNĐ."
        except ValueError:
            errors["suggested_amount"] = "Mức gợi ý tham khảo không hợp lệ."

    today = today_vn()
    if not start_date:
        errors["start_date"] = "Vui lòng chọn Ngày bắt đầu hợp lệ."
    if not end_date:
        errors["end_date"] = "Vui lòng chọn Ngày kết thúc hợp lệ."
    elif start_date and end_date < start_date:
        errors["end_date"] = "Ngày kết thúc phải lớn hơn hoặc bằng Ngày bắt đầu."
    elif end_date < today:
        errors["end_date"] = "Ngày kết thúc / Hạn thu không được nằm trong quá khứ (phải ≥ ngày hôm nay)."

    if len(description) > 500:
        errors["description"] = "Mô tả tối đa 500 ký tự."

    if errors:
        session["fee_create_state"] = {"data": form_data, "errors": errors}
        flash(" ".join(errors.values()), "danger")
        return redirect(url_for("fees.categories"))

    # Thử tối đa 3 lần khi sinh mã đồng thời (chống Race Condition BUG-SYS-05)
    batch_code = None
    notified_cnt = 0
    saved = False
    for _ in range(3):
        code = generate_sequence_code("DG", FeeType, "code", sep="_", digits=3)
        ft = FeeType(
            code=code,
            name=name,
            fee_group=FEE_GROUP_VOLUNTARY,
            mandatory_subtype=None,
            unit_price=None,
            suggested_amount=suggested_amount,
            start_date=start_date,
            end_date=end_date,
            status=FEE_STATUS_OPEN,
            description=description or None,
            created_by=g.current_user.id,
        )
        db.session.add(ft)
        try:
            db.session.flush()
            if auto_notify:
                batch_code, notified_cnt = _publish_voluntary_notifications(
                    ft,
                    actor_id=g.current_user.id,
                    title=f"Thông báo đợt đóng góp mới: {ft.name}",
                    due_date=ft.end_date,
                    bank_info=_default_bank_info(),
                    target_scope="ALL",
                )
            db.session.commit()
            saved = True
            break
        except IntegrityError:
            db.session.rollback()
            if _has_open_duplicate_name(name, FEE_GROUP_VOLUNTARY):
                session["fee_create_state"] = {
                    "data": form_data,
                    "errors": {"name": "Tên đợt đóng góp này đã tồn tại trong danh mục đang mở."},
                }
                flash("Tên đợt đóng góp này đã tồn tại trong danh mục đang mở.", "danger")
                return redirect(url_for("fees.categories"))

    if not saved:
        session["fee_create_state"] = {"data": form_data, "errors": {"name": "Không thể tạo đợt đóng góp do xung đột dữ liệu. Vui lòng thử lại."}}
        flash("Không thể tạo đợt đóng góp do trùng mã hoặc dữ liệu đồng thời. Vui lòng thử lại.", "danger")
        return redirect(url_for("fees.categories"))

    if notified_cnt > 0:
        flash(
            f"Đã thêm mới đợt đóng góp '{name}' thành công và tự động gửi thông báo tới {notified_cnt} hộ gia đình.",
            "success",
        )
        return redirect(url_for("fees.categories", last_batch=batch_code))
    flash(f"Đã thêm mới đợt đóng góp '{name}' thành công.", "success")
    return redirect(url_for("fees.categories"))


@fees_bp.route("/categories/<int:fee_id>/update", methods=["POST"])
@bqt_required
def update_category(fee_id: int):
    """Cập nhật thông tin/đơn giá kỳ tương lai hoặc đóng đợt thu (giữ nguyên dữ liệu modal nếu lỗi)."""
    ft = db.get_or_404(FeeType, fee_id)
    name = " ".join((request.form.get("name") or "").strip().split())
    raw_end = (request.form.get("end_date") or "").strip()
    end_date = parse_date_vn(raw_end)
    status = (request.form.get("status") or ft.status).strip()
    description = (request.form.get("description") or "").strip()
    raw_unit = (request.form.get("unit_price") or "").strip().replace(".", "").replace(",", "")
    raw_sug = (request.form.get("suggested_amount") or "").strip().replace(".", "").replace(",", "")

    form_data = {
        "name": name,
        "unit_price": raw_unit,
        "suggested_amount": raw_sug,
        "end_date": raw_end,
        "status": status,
        "description": description,
    }
    errors: dict[str, str] = {}

    if len(name) < 3 or len(name) > 150:
        errors["name"] = "Tên khoản thu phải từ 3–150 ký tự."

    if not end_date:
        errors["end_date"] = "Vui lòng chọn Ngày kết thúc hợp lệ."
    elif end_date < ft.start_date:
        errors["end_date"] = "Ngày kết thúc phải lớn hơn hoặc bằng Ngày bắt đầu."

    if status not in (FEE_STATUS_OPEN, FEE_STATUS_CLOSED):
        errors["status"] = "Trạng thái không hợp lệ."
    elif status == FEE_STATUS_OPEN and end_date and end_date < today_vn():
        errors["end_date"] = "Không thể để trạng thái 'Đang mở' khi Ngày kết thúc nằm trong quá khứ."

    if len(description) > 500:
        errors["description"] = "Mô tả tối đa 500 ký tự."

    unit_price = ft.unit_price
    suggested_amount = ft.suggested_amount
    if ft.fee_group == FEE_GROUP_MANDATORY:
        if ft.calc_method == CALC_METHOD_UTILITY_BILL:
            unit_price = None
        else:
            try:
                unit_price = int(raw_unit)
                perr = _validate_mandatory_price(ft.mandatory_subtype or FEE_SUBTYPE_OTHER, name, unit_price)
                if perr:
                    errors["unit_price"] = perr
            except ValueError:
                errors["unit_price"] = "Đơn giá mới phải là số nguyên hợp lệ."
    else:
        if raw_sug:
            try:
                suggested_amount = int(raw_sug)
                if suggested_amount < 1000:
                    errors["suggested_amount"] = "Mức gợi ý tham khảo tối thiểu là 1.000 VNĐ."
            except ValueError:
                errors["suggested_amount"] = "Mức gợi ý không hợp lệ."
        else:
            suggested_amount = None

    if status == FEE_STATUS_OPEN and "name" not in errors and _has_open_duplicate_name(name, ft.fee_group, exclude_id=ft.id):
        errors["name"] = "Tên khoản thu bị trùng với khoản thu đang mở khác cùng nhóm."

    if errors:
        session["fee_edit_state"] = {"fee_id": ft.id, "data": form_data, "errors": errors}
        flash(" ".join(errors.values()), "danger")
        return redirect(url_for("fees.categories"))

    ft.name = name
    ft.unit_price = unit_price
    ft.suggested_amount = suggested_amount
    ft.end_date = end_date
    ft.status = status
    ft.description = description or None
    ft.updated_by = g.current_user.id
    try:
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        session["fee_edit_state"] = {
            "fee_id": ft.id,
            "data": form_data,
            "errors": {"name": "Không thể cập nhật khoản thu do trùng tên với khoản thu đang mở khác."},
        }
        flash("Không thể cập nhật khoản thu do trùng tên với khoản thu đang mở khác.", "danger")
        return redirect(url_for("fees.categories"))
    flash(f"Đã cập nhật khoản thu '{ft.name}' thành công (dữ liệu các kỳ đã chốt trước đó được bảo toàn).", "success")
    return redirect(url_for("fees.categories"))


@fees_bp.route("/categories/<int:fee_id>/delete", methods=["POST"])
@bqt_required
def delete_category(fee_id: int):
    """Xóa vật lý đợt đóng góp tự nguyện nếu chưa phát sinh dữ liệu; không xóa khoản phí bắt buộc hệ thống."""
    ft = db.get_or_404(FeeType, fee_id)
    if ft.fee_group == FEE_GROUP_MANDATORY:
        flash(
            f"Khoản phí bắt buộc hệ thống '{ft.name}' không được phép xóa vật lý. "
            "Vui lòng cập nhật đơn giá/thông tin hoặc chuyển trạng thái sang 'Đã đóng' nếu tạm ngưng áp dụng.",
            "warning",
        )
        return redirect(url_for("fees.categories"))

    has_items = InvoiceItem.query.filter_by(fee_type_id=ft.id).first() is not None
    has_payments = Payment.query.filter_by(fee_type_id=ft.id).first() is not None
    has_notifs = Notification.query.filter_by(fee_type_id=ft.id).first() is not None

    if has_items or has_payments or has_notifs:
        flash(
            f"Khoản thu '{ft.name}' đã phát sinh dữ liệu lịch sử nên không thể xóa vật lý. Vui lòng cập nhật trạng thái sang 'Đã đóng' để lưu vết.",
            "warning",
        )
        return redirect(url_for("fees.categories"))

    name = ft.name
    db.session.delete(ft)
    db.session.commit()
    flash(f"Đã xóa khoản thu '{name}' khỏi danh mục.", "success")
    return redirect(url_for("fees.categories"))


# ==============================================================================
# LẬP & CHỐT DANH SÁCH KHOẢN PHÍ BẮT BUỘC THEO KỲ (UC13)
# ==============================================================================


@fees_bp.route("/billing-periods", methods=["GET", "POST"])
@bqt_required
def billing_periods():
    """Xem các kỳ đã chốt, tính phí tự động theo diện tích m², chốt kỳ & phát hành/nhắc nợ trực tiếp."""
    today = today_vn()
    tomorrow = today + timedelta(days=1)

    open_mandatory = FeeType.query.filter(
        FeeType.fee_group == FEE_GROUP_MANDATORY,
        FeeType.mandatory_subtype.in_(_ALL_MANDATORY_SUBTYPES),
        FeeType.is_effective_open,
    ).order_by(FeeType.id.asc()).all()

    periods = (
        BillingPeriod.query.options(
            selectinload(BillingPeriod.invoices).selectinload(Invoice.items),
            selectinload(BillingPeriod.invoices)
            .selectinload(Invoice.allocations)
            .selectinload(PaymentAllocation.payment),
        )
        .order_by(BillingPeriod.year.desc(), BillingPeriod.month.desc())
        .all()
    )

    # Thống kê thông báo theo từng kỳ thu để hiển thị nút In phiếu & Nhắc nợ ngay tại bảng
    period_notifs = (
        Notification.query.filter(
            Notification.notif_type == NOTIF_MANDATORY,
            Notification.billing_period_id.isnot(None),
        )
        .order_by(Notification.id.desc())
        .all()
    )
    notif_meta_by_period: dict[int, dict] = {}
    for n in period_notifs:
        pid = n.billing_period_id
        info = notif_meta_by_period.setdefault(
            pid,
            {"batches": set(), "latest_batch": None, "total_sent": 0, "read_count": 0},
        )
        if n.batch_code:
            info["batches"].add(n.batch_code)
            if info["latest_batch"] is None:
                info["latest_batch"] = n.batch_code
        info["total_sent"] += 1
        if n.is_read:
            info["read_count"] += 1

    period_rows = []
    overdue_period_count = 0
    due_soon_period_count = 0
    for p in periods:
        exp = sum(inv.total_amount for inv in p.invoices)
        col = sum(inv.paid_amount for inv in p.invoices)
        rem = max(0, exp - col)
        unpaid_hh = sum(1 for inv in p.invoices if inv.remaining_debt > 0)
        is_overdue = bool(p.due_date and p.due_date < today and rem > 0)
        is_due_soon = bool(
            p.due_date
            and today <= p.due_date <= today + timedelta(days=_DUE_SOON_DAYS)
            and rem > 0
        )
        if is_overdue:
            overdue_period_count += 1
        if is_due_soon:
            due_soon_period_count += 1
        pct = round((col * 100.0 / exp), 1) if exp > 0 else 100.0
        nmeta = notif_meta_by_period.get(p.id, {})
        period_rows.append(
            {
                "period": p,
                "expected": exp,
                "collected": col,
                "remaining": rem,
                "pct": pct,
                "household_count": len(p.invoices),
                "unpaid_hh": unpaid_hh,
                "is_overdue": is_overdue,
                "is_due_soon": is_due_soon,
                "batch_count": len(nmeta.get("batches", set())),
                "latest_batch": nmeta.get("latest_batch"),
                "read_count": nmeta.get("read_count", 0),
                "total_sent": nmeta.get("total_sent", 0),
            }
        )

    existing_codes = {p.period_code for p in periods}
    sug_month, sug_year = _suggest_next_period(existing_codes, today)

    preview = None
    sel_month = sug_month
    sel_year = sug_year
    sel_due = date(sel_year, sel_month, 15).isoformat()
    sel_fee_ids = [f.id for f in open_mandatory]

    if request.method == "POST":
        raw_month = request.form.get("month", type=int)
        raw_year = request.form.get("year", type=int)
        due_raw = request.form.get("due_date") or ""
        sel_due = due_raw or sel_due
        due_dt = parse_date_vn(due_raw)
        sel_fee_ids = [int(x) for x in request.form.getlist("fee_ids") if x.isdigit()]

        if raw_month is not None and 1 <= raw_month <= 12:
            sel_month = raw_month
        if raw_year is not None and 2020 <= raw_year <= 2100:
            sel_year = raw_year

        if raw_month is None or raw_year is None or not (1 <= raw_month <= 12) or not (2020 <= raw_year <= 2100):
            flash("Tháng (1–12) hoặc Năm (2020–2100) của kỳ thu không hợp lệ.", "danger")
        elif not due_dt:
            flash("Vui lòng nhập Hạn thanh toán hợp lệ.", "danger")
        else:
            preview, err_msg = _compute_period_preview(raw_month, raw_year, sel_fee_ids, due_dt)
            if err_msg:
                flash(err_msg, "danger")

    return render_template(
        "fees/billing_periods.html",
        open_mandatory=open_mandatory,
        periods=periods,
        period_rows=period_rows,
        overdue_period_count=overdue_period_count,
        due_soon_period_count=due_soon_period_count,
        preview=preview,
        sel_month=sel_month,
        sel_year=sel_year,
        sel_due=sel_due,
        sel_fee_ids=sel_fee_ids,
        today_iso=today.isoformat(),
        min_due_iso=tomorrow.isoformat(),
        default_bank=_default_bank_info(),
        active_households=_active_households_ordered(),
        last_batch=request.args.get("last_batch") or "",
        last_period_id=request.args.get("last_period_id", type=int),
    )


@fees_bp.route("/billing-periods/commit", methods=["POST"])
@bqt_required
def commit_billing_period():
    """Chốt danh sách phiếu công nợ kỳ phí bắt buộc nguyên tử (ACID), tùy chọn phát hành thông báo ngay."""
    month = request.form.get("month", type=int)
    year = request.form.get("year", type=int)
    due_dt = parse_date_vn(request.form.get("due_date") or "")
    fee_ids = [int(x) for x in request.form.getlist("fee_ids") if x.isdigit()]
    auto_notify = request.form.get("auto_notify") == "1"
    notif_note = (request.form.get("notif_note") or "").strip()[:1000]

    if month is None or year is None or not due_dt:
        flash("Thiếu thông tin kỳ thu hoặc hạn thanh toán.", "danger")
        return redirect(url_for("fees.billing_periods"))

    preview, err_msg = _compute_period_preview(month, year, fee_ids, due_dt)
    if err_msg or not preview:
        flash(err_msg or "Không thể chốt kỳ thu phí.", "danger")
        return redirect(url_for("fees.billing_periods"))

    period = BillingPeriod(
        period_code=preview["period_code"],
        month=month,
        year=year,
        due_date=due_dt,
        status=PERIOD_STATUS_FINALIZED,
        notes=f"Kỳ thu phí vận hành tháng {month:02d}/{year}",
        created_by=g.current_user.id,
    )
    db.session.add(period)
    batch_code = None
    notified_cnt = 0
    try:
        db.session.flush()
        for r in preview["rows"]:
            inv = Invoice(
                billing_period_id=period.id,
                household_id=r["household"].id,
                previous_debt_snapshot=r["previous_debt"],
                created_by=g.current_user.id,
            )
            db.session.add(inv)
            db.session.flush()
            for it in r["items"]:
                ft = it["fee_type"]
                db.session.add(
                    InvoiceItem(
                        invoice_id=inv.id,
                        fee_type_id=ft.id,
                        fee_name_snapshot=ft.name,
                        quantity_snapshot=it["quantity"],
                        area_sqm_snapshot=it["area_sqm"],
                        unit_price_snapshot=it["unit_price"],
                        detail_note=it["detail_note"],
                        amount=it["amount"],
                    )
                )

        if auto_notify:
            today = today_vn()
            notif_due = due_dt if due_dt > today else (today + timedelta(days=7))
            batch_code, notified_cnt = _publish_mandatory_notifications(
                period,
                actor_id=g.current_user.id,
                title=f"Thông báo nộp phí vận hành kỳ {period.display_name}",
                due_date=notif_due,
                bank_info=_default_bank_info(),
                target_scope="ALL",
                note=notif_note,
            )

        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash(
            f"Kỳ thu phí {month:02d}/{year} đã được chốt trước đó, không được phép lập trùng lặp.",
            "danger",
        )
        return redirect(url_for("fees.billing_periods"))

    missing_apts = preview.get("missing_utility_apartments") or []
    if missing_apts:
        flash(
            f"Lưu ý: {len(missing_apts)} căn hộ chưa có số liệu thu hộ Điện – Nước – Internet "
            f"({', '.join(missing_apts)}) đã được mặc định tính 0đ.",
            "warning",
        )

    if auto_notify and batch_code:
        flash(
            f"Chốt danh sách kỳ {period.display_name} thành công cho {len(preview['rows'])} hộ gia đình "
            f"và đã tự động phát hành thông báo thu phí ({notified_cnt} hộ).",
            "success",
        )
        return redirect(
            url_for("fees.billing_periods", last_batch=batch_code, last_period_id=period.id)
        )

    flash(
        f"Chốt danh sách khoản phí bắt buộc kỳ {period.display_name} thành công cho {len(preview['rows'])} hộ gia đình.",
        "success",
    )
    return redirect(url_for("fees.send_notifications", period_id=period.id))


# ==============================================================================
# PHÁT HÀNH THÔNG BÁO KHOẢN THU & PHIẾU BÁO PHÍ IN ẤN (UC14)
# ==============================================================================


@fees_bp.route("/notifications/send", methods=["GET", "POST"])
@bqt_required
def send_notifications():
    """Soạn và phát hành thông báo khoản thu In-app tới từng hộ gia đình kèm bản in phiếu báo phí."""
    today = today_vn()
    tomorrow = today + timedelta(days=1)
    periods = BillingPeriod.query.order_by(BillingPeriod.year.desc(), BillingPeriod.month.desc()).all()
    open_voluntary = FeeType.query.filter(
        FeeType.fee_group == FEE_GROUP_VOLUNTARY,
        FeeType.is_effective_open,
    ).order_by(FeeType.id.desc()).all()
    active_households = _active_households_ordered()
    default_bank = _default_bank_info()

    preselect_period_id = request.args.get("period_id", type=int) or (periods[0].id if periods else None)
    default_due = tomorrow
    if preselect_period_id:
        preselect_period = next((p for p in periods if p.id == preselect_period_id), None)
        if preselect_period and preselect_period.due_date and preselect_period.due_date > today:
            default_due = preselect_period.due_date

    if request.method == "POST":
        next_url = _safe_fees_next_url(request.form.get("next_url"))
        source_type = (request.form.get("source_type") or NOTIF_MANDATORY).strip()
        period_id = request.form.get("billing_period_id", type=int)
        fee_type_id = request.form.get("fee_type_id", type=int)
        target_scope = (request.form.get("target_scope") or "ALL").strip()
        manual_ids = {int(x) for x in request.form.getlist("household_ids") if x.isdigit()}
        title = (request.form.get("title") or "").strip()
        raw_due = (request.form.get("due_date") or "").strip()
        due_date = parse_date_vn(raw_due)
        bank_info = (request.form.get("bank_info") or "").strip()
        note = (request.form.get("note") or "").strip()

        form_data = {
            "source_type": source_type,
            "billing_period_id": period_id,
            "fee_type_id": fee_type_id,
            "target_scope": target_scope,
            "household_ids": list(manual_ids),
            "title": title,
            "due_date": raw_due,
            "bank_info": bank_info,
            "note": note,
        }
        errors: dict[str, str] = {}

        if source_type not in (NOTIF_MANDATORY, NOTIF_VOLUNTARY):
            errors["source_type"] = "Nguồn khoản thu thông báo không hợp lệ."
        if target_scope not in ("ALL", "DEBT_ONLY", "MANUAL"):
            errors["target_scope"] = "Phạm vi hộ nhận thông báo không hợp lệ."
        if len(title) < 5 or len(title) > 180:
            errors["title"] = "Tiêu đề thông báo phải từ 5–180 ký tự."
        if not due_date:
            errors["due_date"] = "Vui lòng nhập Hạn nộp hợp lệ."
        elif due_date <= today:
            errors["due_date"] = "Hạn nộp thông báo phải lớn hơn ngày hiện tại."
        if not bank_info or len(bank_info) > 250:
            errors["bank_info"] = "Vui lòng nhập Thông tin tài khoản BQT (tối đa 250 ký tự)."
        if len(note) > 1000:
            errors["note"] = "Ghi chú hướng dẫn tối đa 1.000 ký tự."
        if source_type == NOTIF_VOLUNTARY and target_scope == "DEBT_ONLY":
            errors["target_scope"] = (
                "Quỹ đóng góp tự nguyện không phát sinh công nợ, vui lòng chọn 'Tất cả hộ đang cư trú' hoặc 'Chọn thủ công'."
            )
        if target_scope == "MANUAL" and not manual_ids:
            errors["household_ids"] = "Vui lòng chọn ít nhất 01 hộ gia đình khi gửi thủ công."

        period = None
        ft = None
        if not errors:
            if source_type == NOTIF_MANDATORY:
                period = db.session.get(BillingPeriod, period_id) if period_id else None
                if not period:
                    errors["billing_period_id"] = "Vui lòng chọn Kỳ thu phí bắt buộc đã chốt."
            else:
                ft = db.session.get(FeeType, fee_type_id) if fee_type_id else None
                if not ft or ft.fee_group != FEE_GROUP_VOLUNTARY or not ft.is_effective_open:
                    errors["fee_type_id"] = "Vui lòng chọn Đợt đóng góp tự nguyện đang mở và còn hạn tiếp nhận."
                elif ft.end_date and due_date and due_date > ft.end_date:
                    errors["due_date"] = (
                        f"Hạn nộp thông báo không được sau ngày kết thúc của đợt đóng góp ({format_date_vn(ft.end_date)})."
                    )

        if errors:
            if not next_url:
                session["send_notif_state"] = {"data": form_data, "errors": errors}
            flash(" ".join(errors.values()), "danger")
            return redirect(next_url or url_for("fees.send_notifications"))

        batch_code = None
        created_count = 0
        saved = False
        for _ in range(3):
            try:
                if source_type == NOTIF_MANDATORY:
                    batch_code, created_count = _publish_mandatory_notifications(
                        period,
                        actor_id=g.current_user.id,
                        title=title,
                        due_date=due_date,
                        bank_info=bank_info,
                        target_scope=target_scope,
                        manual_ids=manual_ids,
                        note=note,
                    )
                else:
                    batch_code, created_count = _publish_voluntary_notifications(
                        ft,
                        actor_id=g.current_user.id,
                        title=title,
                        due_date=due_date,
                        bank_info=bank_info,
                        target_scope=target_scope,
                        manual_ids=manual_ids,
                        note=note,
                    )

                if created_count == 0:
                    db.session.rollback()
                    flash("Không có hộ gia đình nào thuộc phạm vi nhận thông báo đã chọn.", "warning")
                    return redirect(next_url or url_for("fees.send_notifications"))

                db.session.commit()
                saved = True
                break
            except IntegrityError:
                db.session.rollback()

        if not saved:
            flash("Không thể phát hành thông báo do xung đột mã đồng thời. Vui lòng thử lại.", "danger")
            return redirect(next_url or url_for("fees.send_notifications"))

        flash(f"Đã phát hành thông báo khoản thu thành công tới {created_count} hộ gia đình.", "success")
        if next_url:
            sep = "&" if "?" in next_url else "?"
            extra = f"&last_period_id={period.id}" if period else ""
            return redirect(f"{next_url}{sep}last_batch={batch_code}{extra}")
        return redirect(
            url_for(
                "fees.send_notifications",
                last_batch=batch_code,
                last_period_id=period.id if period else None,
                last_fee_id=ft.id if ft else None,
            )
        )

    # Khôi phục dữ liệu form khi validate lỗi
    saved_state = session.pop("send_notif_state", None) or {}
    form_data = saved_state.get("data") or {
        "source_type": NOTIF_MANDATORY,
        "billing_period_id": preselect_period_id,
        "fee_type_id": open_voluntary[0].id if open_voluntary else None,
        "target_scope": "ALL",
        "household_ids": [],
        "title": "Thông báo nộp phí vận hành chung cư BlueMoon",
        "due_date": default_due.isoformat(),
        "bank_info": default_bank,
        "note": "",
    }
    form_errors = saved_state.get("errors") or {}

    # Bộ lọc & phân trang cho Nhật ký các đợt thông báo (BUG-ADM-04)
    filter_type = (request.args.get("notif_type") or "").strip()
    filter_q = (request.args.get("q") or "").strip()
    page = max(1, request.args.get("page", 1, type=int) or 1)

    all_notifs = (
        Notification.query.options(
            selectinload(Notification.household).selectinload(Household.apartment),
            selectinload(Notification.billing_period),
            selectinload(Notification.fee_type),
        )
        .order_by(Notification.id.desc())
        .all()
    )
    batches_map: dict[tuple, dict] = {}
    for n in all_notifs:
        key = (n.batch_code or f"SINGLE_{n.id}", n.billing_period_id, n.fee_type_id)
        if key not in batches_map:
            source_label = (
                f"Kỳ {n.billing_period.display_name}"
                if n.billing_period
                else (n.fee_type.name if n.fee_type else "Thông báo")
            )
            batches_map[key] = {
                "batch_code": n.batch_code,
                "notif_code": n.notif_code,
                "billing_period_id": n.billing_period_id,
                "fee_type_id": n.fee_type_id,
                "title": n.title.split(" – Căn hộ ")[0],
                "notif_type": n.notif_type,
                "source_label": source_label,
                "created_at": n.created_at,
                "due_date": n.due_date,
                "total_count": 0,
                "read_count": 0,
            }
        batches_map[key]["total_count"] += 1
        if n.is_read:
            batches_map[key]["read_count"] += 1

    filtered_batches = list(batches_map.values())
    if filter_type in (NOTIF_MANDATORY, NOTIF_VOLUNTARY):
        filtered_batches = [b for b in filtered_batches if b["notif_type"] == filter_type]
    if filter_q:
        q_low = filter_q.lower()
        filtered_batches = [
            b
            for b in filtered_batches
            if q_low in (b["batch_code"] or "").lower()
            or q_low in (b["title"] or "").lower()
            or q_low in (b["source_label"] or "").lower()
        ]

    total_batches = len(filtered_batches)
    total_pages = max(1, ceil(total_batches / _BATCHES_PER_PAGE))
    if page > total_pages:
        page = total_pages
    start_idx = (page - 1) * _BATCHES_PER_PAGE
    paged_batches = filtered_batches[start_idx : start_idx + _BATCHES_PER_PAGE]

    return render_template(
        "fees/send_notifications.html",
        periods=periods,
        open_voluntary=open_voluntary,
        active_households=active_households,
        preselect_period_id=preselect_period_id,
        default_bank=default_bank,
        form_data=form_data,
        form_errors=form_errors,
        recent_batches=paged_batches,
        total_batches=total_batches,
        page=page,
        total_pages=total_pages,
        filter_type=filter_type,
        filter_q=filter_q,
        last_batch=request.args.get("last_batch") or "",
        last_period_id=request.args.get("last_period_id", type=int),
        last_fee_id=request.args.get("last_fee_id", type=int),
        today_iso=today.isoformat(),
        min_due_iso=tomorrow.isoformat(),
        default_due_iso=default_due.isoformat(),
    )


@fees_bp.route("/notifications/print/<batch_code>", methods=["GET"])
@bqt_required
def print_notices(batch_code: str):
    """Bản in phiếu báo phí chuẩn PDF cho đúng đợt thông báo (có hỗ trợ lọc kỳ/quỹ tránh lẫn đợt)."""
    period_id = request.args.get("period_id", type=int)
    fee_type_id = request.args.get("fee_type_id", type=int)

    q = (
        Notification.query.options(
            selectinload(Notification.household).selectinload(Household.apartment),
            selectinload(Notification.household).selectinload(Household.residents),
        )
        .filter_by(batch_code=batch_code)
    )
    if period_id:
        q = q.filter(Notification.billing_period_id == period_id)
    if fee_type_id:
        q = q.filter(Notification.fee_type_id == fee_type_id)

    notifs = q.order_by(Notification.id.asc()).all()
    if not notifs:
        flash("Không tìm thấy phiếu báo phí cho đợt phát hành này.", "warning")
        return redirect(url_for("fees.send_notifications"))
    return render_template("fees/print_notices.html", notifications=notifs, batch_code=batch_code)
