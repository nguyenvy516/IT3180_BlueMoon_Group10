"""Blueprint Quản lý khoản thu & Thông báo thu phí — TV3 phụ trách (UC12–UC14)."""

from datetime import date, datetime, timedelta
from flask import (
    Blueprint,
    current_app,
    flash,
    g,
    redirect,
    render_template,
    request,
    url_for,
)
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.decorators import bqt_required
from app.models import (
    Apartment,
    BillingPeriod,
    FEE_GROUP_MANDATORY,
    FEE_GROUP_VOLUNTARY,
    FEE_STATUS_CLOSED,
    FEE_STATUS_OPEN,
    FEE_SUBTYPE_MANAGEMENT,
    FEE_SUBTYPE_OTHER,
    FEE_SUBTYPE_SERVICE,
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
    db,
)
from app.utils import (
    format_area,
    format_date_vn,
    format_vnd,
    generate_sequence_code,
    parse_date_vn,
    today_vn,
)

fees_bp = Blueprint("fees", __name__, url_prefix="/fees")


def _validate_mandatory_price(subtype: str, name: str, unit_price: int) -> str | None:
    """Kiểm tra khung đơn giá chặt chẽ theo phân loại subtype (không suy diễn nhầm từ tên khi subtype=OTHER)."""
    if subtype == FEE_SUBTYPE_SERVICE:
        if unit_price < 2500 or unit_price > 16500:
            return "Đơn giá Phí dịch vụ chung cư phải từ 2.500 đến 16.500 đồng/m²/tháng."
    elif subtype == FEE_SUBTYPE_MANAGEMENT:
        if unit_price < 7000:
            return "Đơn giá Phí quản lý chung cư tối thiểu là 7.000 đồng/m²/tháng."
    elif unit_price <= 0:
        return "Đơn giá phải là số nguyên dương (> 0)."
    return None


def _calc_fee_amount(ft: FeeType, area_sqm) -> int:
    """Tính tiền phải nộp của 1 khoản phí bắt buộc: Phí khác tính theo hộ/tháng, phí cố định tính theo m²/tháng."""
    if ft.mandatory_subtype == FEE_SUBTYPE_OTHER:
        return int(ft.unit_price or 0)
    return int(round(float(area_sqm) * int(ft.unit_price or 0)))


def _auto_publish_new_fee(ft: FeeType, actor_id: int) -> int:
    """Tự động phát hành thông báo riêng cho khoản thu vừa tạo (và sinh phiếu thu cho Phí khác)."""
    active_households = (
        Household.query.options(
            selectinload(Household.apartment),
            selectinload(Household.residents),
        )
        .join(Apartment, Household.apartment_id == Apartment.id)
        .filter(Household.status == HOUSEHOLD_ACTIVE)
        .order_by(Apartment.floor_number.asc(), Apartment.apartment_number.asc())
        .all()
    )
    if not active_households:
        return 0

    default_bank = (
        f"STK: {current_app.config['BQT_ACCOUNT_NO']} – "
        f"{current_app.config['BQT_BANK_NAME']} – Chủ TK: {current_app.config['BQT_ACCOUNT_NAME']}"
    )
    batch_code = generate_sequence_code("BATCH", Notification, "batch_code", sep="_", digits=3)
    created_count = 0

    if ft.fee_group == FEE_GROUP_MANDATORY:
        # Gắn khoản Phí khác vào kỳ tương ứng (tạo kỳ nếu chưa có) để cư dân thanh toán trực tiếp ngay
        target_year = ft.start_date.year
        target_month = ft.start_date.month
        period_code = f"{target_year:04d}-{target_month:02d}"
        period = BillingPeriod.query.filter_by(period_code=period_code).first()
        if period is None:
            period = BillingPeriod(
                period_code=period_code,
                month=target_month,
                year=target_year,
                due_date=ft.end_date,
                status=PERIOD_STATUS_FINALIZED,
                notes=f"Kỳ thu phí tháng {target_month:02d}/{target_year}",
                created_by=actor_id,
            )
            db.session.add(period)
            db.session.flush()

        for hh in active_households:
            inv = Invoice.query.filter_by(
                billing_period_id=period.id, household_id=hh.id
            ).first()
            if inv is None:
                inv = Invoice(
                    billing_period_id=period.id,
                    household_id=hh.id,
                    previous_debt_snapshot=0,
                    created_by=actor_id,
                )
                db.session.add(inv)
                db.session.flush()

            exists_item = InvoiceItem.query.filter_by(
                invoice_id=inv.id, fee_type_id=ft.id
            ).first()
            if exists_item is None:
                db.session.add(
                    InvoiceItem(
                        invoice_id=inv.id,
                        fee_type_id=ft.id,
                        fee_name_snapshot=ft.name,
                        area_sqm_snapshot=hh.apartment.area_sqm,
                        unit_price_snapshot=int(ft.unit_price or 0),
                        amount=int(ft.unit_price or 0),
                    )
                )

            head = hh.head_resident
            lines = [
                f"Kính gửi hộ gia đình ông/bà {head.full_name if head else ''} – Căn hộ {hh.apartment.apartment_number} ({hh.household_code}),",
                f"Ban quản trị Chung cư BlueMoon trân trọng thông báo khoản thu mới: {ft.name}.",
                f"• Số tiền cần đóng: {format_vnd(ft.unit_price)} VNĐ/hộ/tháng.",
                f"• Thời gian áp dụng: {format_date_vn(ft.start_date)} – {format_date_vn(ft.end_date)}.",
            ]
            if ft.description:
                lines.append(f"• Nội dung / Căn cứ thu: {ft.description}")
            lines.append(f"Hạn nộp: {format_date_vn(ft.end_date)}.")

            ncode = generate_sequence_code("TB", Notification, "notif_code", sep="_", digits=3)
            full_title = f"Thông báo khoản thu mới: {ft.name} – Căn hộ {hh.apartment.apartment_number}"[:200]
            db.session.add(
                Notification(
                    notif_code=ncode,
                    batch_code=batch_code,
                    household_id=hh.id,
                    notif_type=NOTIF_MANDATORY,
                    billing_period_id=period.id,
                    fee_type_id=ft.id,
                    title=full_title,
                    content="\n".join(lines),
                    due_date=ft.end_date,
                    bank_info=default_bank,
                    created_by=actor_id,
                )
            )
            db.session.flush()
            created_count += 1
    else:
        for hh in active_households:
            head = hh.head_resident
            sug = (
                f"Mức ủng hộ tham khảo: {format_vnd(ft.suggested_amount)} VNĐ (hoàn toàn tự nguyện, không bắt buộc)."
                if ft.suggested_amount
                else "Mức ủng hộ tùy tâm theo tinh thần tự nguyện."
            )
            lines = [
                f"Kính gửi hộ gia đình ông/bà {head.full_name if head else ''} – Căn hộ {hh.apartment.apartment_number},",
                f"Ban quản trị Chung cư BlueMoon trân trọng thông báo đợt vận động mới: {ft.name}.",
                ft.description or "",
                sug,
                f"Thời hạn tiếp nhận: {format_date_vn(ft.start_date)} – {format_date_vn(ft.end_date)}.",
            ]
            ncode = generate_sequence_code("TB", Notification, "notif_code", sep="_", digits=3)
            full_title = f"Thông báo đợt đóng góp mới: {ft.name}"[:200]
            db.session.add(
                Notification(
                    notif_code=ncode,
                    batch_code=batch_code,
                    household_id=hh.id,
                    notif_type=NOTIF_VOLUNTARY,
                    billing_period_id=None,
                    fee_type_id=ft.id,
                    title=full_title,
                    content="\n".join([x for x in lines if x]),
                    due_date=ft.end_date,
                    bank_info=default_bank,
                    created_by=actor_id,
                )
            )
            db.session.flush()
            created_count += 1

    return created_count


def _compute_period_preview(month: int, year: int, fee_ids: list[int], due_date: date):
    if not (1 <= month <= 12) or not (2020 <= year <= 2100):
        return None, "Tháng (1–12) hoặc Năm (2020–2100) của kỳ thu không hợp lệ."

    period_code = f"{year:04d}-{month:02d}"
    existing_period = BillingPeriod.query.filter_by(period_code=period_code).first()
    if existing_period is not None:
        existing_fee_ids = {
            row[0]
            for row in db.session.query(InvoiceItem.fee_type_id)
            .join(Invoice, InvoiceItem.invoice_id == Invoice.id)
            .filter(Invoice.billing_period_id == existing_period.id)
            .distinct()
            .all()
        }
        overlap = existing_fee_ids.intersection(set(fee_ids))
        if overlap:
            return (
                None,
                f"Kỳ thu phí {month:02d}/{year} đã chốt các khoản phí đã chọn trước đó, không được phép lập trùng lặp.",
            )

    if (due_date.year, due_date.month) < (year, month):
        return None, "Hạn thanh toán phải nằm trong hoặc sau tháng của Kỳ thu."

    fee_types = FeeType.query.filter(
        FeeType.id.in_(fee_ids),
        FeeType.fee_group == FEE_GROUP_MANDATORY,
        FeeType.is_effective_open,
    ).order_by(FeeType.id.asc()).all()
    if not fee_types or len(fee_types) != len(set(fee_ids)):
        return None, "Vui lòng chọn ít nhất 01 khoản phí bắt buộc đang mở hợp lệ."

    active_households = (
        Household.query.options(
            selectinload(Household.apartment),
            selectinload(Household.residents),
        )
        .join(Apartment, Household.apartment_id == Apartment.id)
        .filter(Household.status == HOUSEHOLD_ACTIVE, Apartment.area_sqm > 0)
        .order_by(Apartment.floor_number.asc(), Apartment.apartment_number.asc())
        .all()
    )
    if not active_households:
        return None, "Không có hộ gia đình đang cư trú hợp lệ để lập danh sách thu phí."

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

    rows = []
    total_period = 0
    total_prior = 0
    for hh in active_households:
        area = hh.apartment.area_sqm
        items_detail = []
        hh_period_sum = 0
        for ft in fee_types:
            amt = _calc_fee_amount(ft, area)
            hh_period_sum += amt
            items_detail.append({
                "fee_type": ft,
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
            "period_amount": hh_period_sum,
            "previous_debt": prev_debt,
            "grand_total": hh_period_sum + prev_debt,
        })

    return {
        "month": month,
        "year": year,
        "period_code": period_code,
        "display_name": f"{month:02d}/{year}",
        "due_date": due_date,
        "fee_types": fee_types,
        "fee_ids": [f.id for f in fee_types],
        "rows": rows,
        "total_period": total_period,
        "total_prior": total_prior,
        "grand_total": total_period + total_prior,
    }, None


# ==============================================================================
# QUẢN LÝ DANH MỤC KHOẢN THU (UC12)
# ==============================================================================


@fees_bp.route("/categories", methods=["GET"])
@bqt_required
def categories():
    """Danh sách danh mục khoản thu tách 3 bảng: Phí bắt buộc (m²), Đóng góp tự nguyện, Phí khác (hộ/tháng)."""
    all_mandatory = (
        FeeType.query.filter_by(fee_group=FEE_GROUP_MANDATORY)
        .order_by(FeeType.status.desc(), FeeType.id.asc())
        .all()
    )
    mandatory_fees = [f for f in all_mandatory if f.mandatory_subtype != FEE_SUBTYPE_OTHER]
    other_fees = [f for f in all_mandatory if f.mandatory_subtype == FEE_SUBTYPE_OTHER]
    voluntary_fees = (
        FeeType.query.filter_by(fee_group=FEE_GROUP_VOLUNTARY)
        .order_by(FeeType.status.desc(), FeeType.id.desc())
        .all()
    )
    return render_template(
        "fees/categories.html",
        mandatory_fees=mandatory_fees,
        voluntary_fees=voluntary_fees,
        other_fees=other_fees,
        today_iso=today_vn().isoformat(),
    )


@fees_bp.route("/categories/create", methods=["POST"])
@bqt_required
def create_category():
    """Thêm mới khoản phí bắt buộc hoặc đợt vận động đóng góp tự nguyện."""
    name = " ".join((request.form.get("name") or "").strip().split())
    fee_group = (request.form.get("fee_group") or "").strip()
    subtype = (request.form.get("mandatory_subtype") or FEE_SUBTYPE_OTHER).strip()
    if subtype not in (FEE_SUBTYPE_SERVICE, FEE_SUBTYPE_MANAGEMENT, FEE_SUBTYPE_OTHER):
        subtype = FEE_SUBTYPE_OTHER
    raw_unit = (request.form.get("unit_price") or "").strip().replace(".", "").replace(",", "")
    raw_sug = (request.form.get("suggested_amount") or "").strip().replace(".", "").replace(",", "")
    start_date = parse_date_vn(request.form.get("start_date") or "")
    end_date = parse_date_vn(request.form.get("end_date") or "")
    description = (request.form.get("description") or "").strip()

    errs = []
    if len(name) < 3 or len(name) > 150:
        errs.append("Tên khoản thu phải từ 3–150 ký tự.")
    if fee_group not in (FEE_GROUP_MANDATORY, FEE_GROUP_VOLUNTARY):
        errs.append("Nhóm khoản thu không hợp lệ.")

    unit_price = None
    suggested_amount = None
    if fee_group == FEE_GROUP_MANDATORY:
        try:
            unit_price = int(raw_unit)
            perr = _validate_mandatory_price(subtype, name, unit_price)
            if perr:
                errs.append(perr)
        except ValueError:
            errs.append("Vui lòng nhập Đơn giá (VNĐ/m²/tháng) là số nguyên hợp lệ.")
    else:
        subtype = None
        if raw_sug:
            try:
                suggested_amount = int(raw_sug)
                if suggested_amount <= 0:
                    errs.append("Mức gợi ý tham khảo phải là số nguyên dương.")
            except ValueError:
                errs.append("Mức gợi ý tham khảo không hợp lệ.")

    today = today_vn()
    if not start_date or not end_date or end_date < start_date:
        errs.append("Khoảng ngày hiệu lực không hợp lệ (Ngày kết thúc phải ≥ Ngày bắt đầu).")
    elif end_date < today:
        errs.append("Ngày kết thúc / Hạn thu không được nằm trong quá khứ (phải ≥ ngày hôm nay).")
    if len(description) > 500:
        errs.append("Mô tả tối đa 500 ký tự.")

    if not errs:
        dup = FeeType.query.filter(
            func.lower(FeeType.name) == name.lower(),
            FeeType.fee_group == fee_group,
            FeeType.status == FEE_STATUS_OPEN,
        ).first()
        if dup:
            errs.append("Tên khoản thu này đã tồn tại trong danh mục đang mở cùng nhóm.")

    if errs:
        flash(" ".join(errs), "danger")
        return redirect(url_for("fees.categories"))

    prefix = "PK" if fee_group == FEE_GROUP_MANDATORY else "DG"
    code = generate_sequence_code(prefix, FeeType, "code", sep="_", digits=3)
    ft = FeeType(
        code=code,
        name=name,
        fee_group=fee_group,
        mandatory_subtype=FEE_SUBTYPE_OTHER if fee_group == FEE_GROUP_MANDATORY else None,
        unit_price=unit_price,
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
        notified_cnt = _auto_publish_new_fee(ft, g.current_user.id)
        db.session.commit()
    except IntegrityError:
        db.session.rollback()
        flash("Không thể tạo khoản thu do trùng mã hoặc tên khoản thu đang mở. Vui lòng thử lại.", "danger")
        return redirect(url_for("fees.categories"))
    flash(
        f"Đã thêm mới khoản thu '{name}' thành công và tự động gửi thông báo tới {notified_cnt} hộ gia đình.",
        "success",
    )
    return redirect(url_for("fees.categories"))


@fees_bp.route("/categories/<int:fee_id>/update", methods=["POST"])
@bqt_required
def update_category(fee_id: int):
    """Cập nhật thông tin/đơn giá kỳ tương lai hoặc đóng đợt thu."""
    ft = db.get_or_404(FeeType, fee_id)
    name = " ".join((request.form.get("name") or "").strip().split())
    end_date = parse_date_vn(request.form.get("end_date") or "")
    status = (request.form.get("status") or ft.status).strip()
    description = (request.form.get("description") or "").strip()

    errs = []
    if len(name) < 3 or len(name) > 150:
        errs.append("Tên khoản thu phải từ 3–150 ký tự.")
    if not end_date or end_date < ft.start_date:
        errs.append("Ngày kết thúc phải lớn hơn hoặc bằng Ngày bắt đầu.")
    if status not in (FEE_STATUS_OPEN, FEE_STATUS_CLOSED):
        errs.append("Trạng thái không hợp lệ.")

    unit_price = ft.unit_price
    suggested_amount = ft.suggested_amount
    if ft.fee_group == FEE_GROUP_MANDATORY:
        raw_unit = (request.form.get("unit_price") or "").strip().replace(".", "").replace(",", "")
        try:
            unit_price = int(raw_unit)
            perr = _validate_mandatory_price(ft.mandatory_subtype or FEE_SUBTYPE_OTHER, name, unit_price)
            if perr:
                errs.append(perr)
        except ValueError:
            errs.append("Đơn giá mới không hợp lệ.")
    else:
        raw_sug = (request.form.get("suggested_amount") or "").strip().replace(".", "").replace(",", "")
        if raw_sug:
            try:
                suggested_amount = int(raw_sug)
                if suggested_amount <= 0:
                    errs.append("Mức gợi ý phải là số nguyên dương.")
            except ValueError:
                errs.append("Mức gợi ý không hợp lệ.")
        else:
            suggested_amount = None

    if status == FEE_STATUS_OPEN:
        dup = FeeType.query.filter(
            func.lower(FeeType.name) == name.lower(),
            FeeType.fee_group == ft.fee_group,
            FeeType.status == FEE_STATUS_OPEN,
            FeeType.id != ft.id,
        ).first()
        if dup:
            errs.append("Tên khoản thu bị trùng với khoản thu đang mở khác cùng nhóm.")

    if errs:
        flash(" ".join(errs), "danger")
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
        flash("Không thể cập nhật khoản thu do trùng tên với khoản thu đang mở khác.", "danger")
        return redirect(url_for("fees.categories"))
    flash(f"Đã cập nhật khoản thu '{ft.name}' thành công (dữ liệu các kỳ đã chốt trước đó được bảo toàn).", "success")
    return redirect(url_for("fees.categories"))


@fees_bp.route("/categories/<int:fee_id>/delete", methods=["POST"])
@bqt_required
def delete_category(fee_id: int):
    """Xóa vật lý nếu chưa phát sinh dữ liệu tài chính; ngược lại yêu cầu đóng đợt thu (xóa mềm)."""
    ft = db.get_or_404(FeeType, fee_id)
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
    """Xem các kỳ đã chốt, tính phí tự động theo diện tích m² và xem trước trước khi chốt."""
    open_mandatory = FeeType.query.filter(
        FeeType.fee_group == FEE_GROUP_MANDATORY,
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

    preview = None
    today = today_vn()
    sel_month = today.month
    sel_year = today.year
    sel_due = date(sel_year, sel_month, 15).isoformat()
    sel_fee_ids = [f.id for f in open_mandatory]

    if request.method == "POST":
        sel_month = request.form.get("month", type=int) or sel_month
        sel_year = request.form.get("year", type=int) or sel_year
        due_raw = request.form.get("due_date") or ""
        sel_due = due_raw or sel_due
        due_dt = parse_date_vn(due_raw)
        sel_fee_ids = [int(x) for x in request.form.getlist("fee_ids") if x.isdigit()]

        if not (1 <= sel_month <= 12) or not (2020 <= sel_year <= 2100):
            flash("Tháng (1–12) hoặc Năm (2020–2100) của kỳ thu không hợp lệ.", "danger")
        elif not due_dt:
            flash("Vui lòng nhập Hạn thanh toán hợp lệ.", "danger")
        else:
            preview, err_msg = _compute_period_preview(sel_month, sel_year, sel_fee_ids, due_dt)
            if err_msg:
                flash(err_msg, "danger")

    return render_template(
        "fees/billing_periods.html",
        open_mandatory=open_mandatory,
        periods=periods,
        preview=preview,
        sel_month=sel_month,
        sel_year=sel_year,
        sel_due=sel_due,
        sel_fee_ids=sel_fee_ids,
    )


@fees_bp.route("/billing-periods/commit", methods=["POST"])
@bqt_required
def commit_billing_period():
    """Chốt danh sách phiếu công nợ kỳ phí bắt buộc nguyên tử (ACID)."""
    month = request.form.get("month", type=int)
    year = request.form.get("year", type=int)
    due_dt = parse_date_vn(request.form.get("due_date") or "")
    fee_ids = [int(x) for x in request.form.getlist("fee_ids") if x.isdigit()]

    if not month or not year or not due_dt:
        flash("Thiếu thông tin kỳ thu hoặc hạn thanh toán.", "danger")
        return redirect(url_for("fees.billing_periods"))

    preview, err_msg = _compute_period_preview(month, year, fee_ids, due_dt)
    if err_msg or not preview:
        flash(err_msg or "Không thể chốt kỳ thu phí.", "danger")
        return redirect(url_for("fees.billing_periods"))

    period = BillingPeriod.query.filter_by(period_code=preview["period_code"]).first()
    if period is None:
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
        db.session.flush()
    else:
        period.due_date = due_dt

    for r in preview["rows"]:
        inv = Invoice.query.filter_by(
            billing_period_id=period.id, household_id=r["household"].id
        ).first()
        if inv is None:
            inv = Invoice(
                billing_period_id=period.id,
                household_id=r["household"].id,
                previous_debt_snapshot=r["previous_debt"],
                created_by=g.current_user.id,
            )
            db.session.add(inv)
            db.session.flush()
        else:
            inv.previous_debt_snapshot = r["previous_debt"]
        for it in r["items"]:
            ft = it["fee_type"]
            if InvoiceItem.query.filter_by(invoice_id=inv.id, fee_type_id=ft.id).first() is None:
                db.session.add(
                    InvoiceItem(
                        invoice_id=inv.id,
                        fee_type_id=ft.id,
                        fee_name_snapshot=ft.name,
                        area_sqm_snapshot=r["area"],
                        unit_price_snapshot=int(ft.unit_price),
                        amount=it["amount"],
                    )
                )
    db.session.commit()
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
    active_households = (
        Household.query.options(selectinload(Household.apartment), selectinload(Household.residents))
        .join(Apartment, Household.apartment_id == Apartment.id)
        .filter(Household.status == HOUSEHOLD_ACTIVE)
        .order_by(Apartment.floor_number.asc(), Apartment.apartment_number.asc())
        .all()
    )

    default_bank = (
        f"STK: {current_app.config['BQT_ACCOUNT_NO']} – "
        f"{current_app.config['BQT_BANK_NAME']} – Chủ TK: {current_app.config['BQT_ACCOUNT_NAME']}"
    )
    preselect_period_id = request.args.get("period_id", type=int) or (periods[0].id if periods else None)

    if request.method == "POST":
        source_type = (request.form.get("source_type") or NOTIF_MANDATORY).strip()
        period_id = request.form.get("billing_period_id", type=int)
        fee_type_id = request.form.get("fee_type_id", type=int)
        target_scope = (request.form.get("target_scope") or "ALL").strip()
        manual_ids = {int(x) for x in request.form.getlist("household_ids") if x.isdigit()}
        title = (request.form.get("title") or "").strip()
        due_date = parse_date_vn(request.form.get("due_date") or "")
        bank_info = (request.form.get("bank_info") or "").strip()
        note = (request.form.get("note") or "").strip()

        errs = []
        if len(title) < 5 or len(title) > 180:
            errs.append("Tiêu đề thông báo phải từ 5–180 ký tự.")
        if not due_date:
            errs.append("Vui lòng nhập Hạn nộp hợp lệ.")
        elif due_date <= today:
            errs.append("Hạn nộp thông báo phải lớn hơn ngày hiện tại.")
        if not bank_info or len(bank_info) > 250:
            errs.append("Vui lòng nhập Thông tin tài khoản BQT (tối đa 250 ký tự).")
        if len(note) > 1000:
            errs.append("Ghi chú hướng dẫn tối đa 1.000 ký tự.")
        if source_type == NOTIF_VOLUNTARY and target_scope == "DEBT_ONLY":
            errs.append("Quỹ đóng góp tự nguyện không phát sinh công nợ, vui lòng chọn 'Tất cả hộ đang cư trú' hoặc 'Chọn thủ công'.")
        if target_scope == "MANUAL" and not manual_ids:
            errs.append("Vui lòng chọn ít nhất 01 hộ gia đình khi gửi thủ công.")

        if errs:
            flash(" ".join(errs), "danger")
            return redirect(url_for("fees.send_notifications"))

        batch_code = generate_sequence_code("BATCH", Notification, "batch_code", sep="_", digits=3)
        created_count = 0

        if source_type == NOTIF_MANDATORY:
            period = db.session.get(BillingPeriod, period_id) if period_id else None
            if not period:
                flash("Vui lòng chọn Kỳ thu phí bắt buộc đã chốt.", "danger")
                return redirect(url_for("fees.send_notifications"))

            invoices = (
                Invoice.query.options(
                    selectinload(Invoice.household).selectinload(Household.apartment),
                    selectinload(Invoice.household).selectinload(Household.residents),
                    selectinload(Invoice.items),
                    selectinload(Invoice.allocations).selectinload(PaymentAllocation.payment),
                )
                .filter_by(billing_period_id=period.id)
                .all()
            )
            for inv in invoices:
                hh = inv.household
                if hh.status != HOUSEHOLD_ACTIVE:
                    continue
                if target_scope == "DEBT_ONLY" and inv.remaining_debt <= 0:
                    continue
                if target_scope == "MANUAL" and hh.id not in manual_ids:
                    continue

                head = hh.head_resident
                lines = [
                    f"Kính gửi hộ gia đình ông/bà {head.full_name if head else ''} – Căn hộ {hh.apartment.apartment_number} ({hh.household_code}),",
                    f"Diện tích căn hộ tính phí: {format_area(inv.area_sqm_snapshot)} m².",
                ]
                for it in inv.items:
                    if it.fee_type and it.fee_type.mandatory_subtype == FEE_SUBTYPE_OTHER:
                        lines.append(
                            f"• {it.fee_name_snapshot}: {format_vnd(it.amount)} VNĐ/hộ/tháng"
                        )
                    else:
                        lines.append(
                            f"• {it.fee_name_snapshot}: {format_area(it.area_sqm_snapshot)} m² × {format_vnd(it.unit_price_snapshot)} đ = {format_vnd(it.amount)} VNĐ"
                        )
                lines.append(
                    f"• Tổng phí kỳ {period.display_name}: {format_vnd(inv.total_amount)} VNĐ "
                    f"(Đã xác nhận: {format_vnd(inv.paid_amount)} VNĐ | Còn nợ kỳ này: {format_vnd(inv.remaining_debt)} VNĐ)."
                )
                if inv.previous_debt_snapshot > 0:
                    lines.append(f"• Nợ tồn đọng kỳ trước (tham chiếu): {format_vnd(inv.previous_debt_snapshot)} VNĐ.")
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
                        created_by=g.current_user.id,
                    )
                )
                db.session.flush()
                created_count += 1
        else:
            ft = db.session.get(FeeType, fee_type_id) if fee_type_id else None
            if not ft or ft.fee_group != FEE_GROUP_VOLUNTARY or not ft.is_effective_open:
                flash("Vui lòng chọn Đợt đóng góp tự nguyện đang mở và còn hạn tiếp nhận.", "danger")
                return redirect(url_for("fees.send_notifications"))

            for hh in active_households:
                if target_scope == "MANUAL" and hh.id not in manual_ids:
                    continue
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
                    f"Thời hạn tiếp nhận đến ngày {format_date_vn(due_date)}.",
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
                        created_by=g.current_user.id,
                    )
                )
                db.session.flush()
                created_count += 1

        if created_count == 0:
            db.session.rollback()
            flash("Không có hộ gia đình nào thuộc phạm vi nhận thông báo đã chọn.", "warning")
            return redirect(url_for("fees.send_notifications"))

        db.session.commit()
        flash(f"Đã phát hành thông báo khoản thu thành công tới {created_count} hộ gia đình.", "success")
        return redirect(url_for("fees.send_notifications", last_batch=batch_code))

    # Gom nhật ký theo từng đợt phát hành (không giới hạn 30 dòng phẳng để không mất các đợt cũ)
    all_notifs = (
        Notification.query.options(
            selectinload(Notification.household).selectinload(Household.apartment),
            selectinload(Notification.billing_period),
            selectinload(Notification.fee_type),
        )
        .order_by(Notification.id.desc())
        .all()
    )
    batches_map: dict[str, dict] = {}
    for n in all_notifs:
        key = n.batch_code or f"SINGLE_{n.id}"
        if key not in batches_map:
            source_label = (
                f"Kỳ {n.billing_period.display_name}"
                if n.billing_period
                else (n.fee_type.name if n.fee_type else "Thông báo")
            )
            batches_map[key] = {
                "batch_code": n.batch_code,
                "notif_code": n.notif_code,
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

    recent_batches = list(batches_map.values())

    return render_template(
        "fees/send_notifications.html",
        periods=periods,
        open_voluntary=open_voluntary,
        active_households=active_households,
        preselect_period_id=preselect_period_id,
        default_bank=default_bank,
        recent_batches=recent_batches,
        last_batch=request.args.get("last_batch") or "",
        today_iso=today.isoformat(),
        min_due_iso=tomorrow.isoformat(),
    )


@fees_bp.route("/notifications/print/<batch_code>", methods=["GET"])
@bqt_required
def print_notices(batch_code: str):
    """Bản in phiếu báo phí chuẩn PDF cho toàn bộ đợt thông báo."""
    notifs = (
        Notification.query.options(
            selectinload(Notification.household).selectinload(Household.apartment),
            selectinload(Notification.household).selectinload(Household.residents),
        )
        .filter_by(batch_code=batch_code)
        .order_by(Notification.id.asc())
        .all()
    )
    if not notifs:
        flash("Không tìm thấy phiếu báo phí cho đợt phát hành này.", "warning")
        return redirect(url_for("fees.send_notifications"))
    return render_template("fees/print_notices.html", notifications=notifs, batch_code=batch_code)
