"""Blueprint Theo dõi & Thống kê báo cáo thu chi — TV5 phụ trách (UC20–UC22)."""

from datetime import date
from io import BytesIO
import re

from flask import (
    Blueprint,
    flash,
    redirect,
    render_template,
    request,
    send_file,
    url_for,
)
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy import func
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
    FeeType,
    HOUSEHOLD_ACTIVE,
    Household,
    INVOICE_PAID,
    INVOICE_PARTIAL,
    INVOICE_PENDING,
    INVOICE_UNPAID,
    Invoice,
    InvoiceItem,
    PAYMENT_CONFIRMED,
    PAYMENT_PENDING,
    PAYMENT_VOLUNTARY,
    Payment,
    PaymentAllocation,
    db,
)
from app.utils import (
    create_styled_workbook,
    format_percent,
    format_period_vn,
    parse_date_vn,
    today_vn,
)

reports_bp = Blueprint("reports", __name__, url_prefix="/reports")
_RE_PERIOD_CODE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


# ==============================================================================
# TRA CỨU TRẠNG THÁI ĐÓNG PHÍ & ĐÓNG GÓP CÁC HỘ (UC20)
# ==============================================================================


@reports_bp.route("/household-status", methods=["GET"])
@bqt_required
def household_status():
    """Tra cứu trạng thái đóng phí bắt buộc & đóng góp tự nguyện của các hộ theo kỳ."""
    periods = BillingPeriod.query.order_by(BillingPeriod.year.desc(), BillingPeriod.month.desc()).all()
    vol_funds = FeeType.query.filter_by(fee_group=FEE_GROUP_VOLUNTARY).order_by(FeeType.id.desc()).all()

    if not periods:
        return render_template(
            "reports/household_status.html",
            periods=[],
            vol_funds=vol_funds,
            rows=[],
            status_counts={},
            total_debt=0,
            selected_period=None,
            apt_q="",
            status_q="",
            fund_id=None,
            apt_error=None,
        )

    period_id = request.args.get("period_id", type=int) or periods[0].id
    selected_period = db.session.get(BillingPeriod, period_id) or periods[0]
    apt_q = (request.args.get("apartment_number") or "").strip().upper()
    status_q = (request.args.get("payment_status") or "").strip()
    fund_id = request.args.get("voluntary_fund_id", type=int)

    apt_error = None
    if apt_q:
        exists_apt = Apartment.query.filter(
            func.upper(Apartment.apartment_number) == apt_q,
            Apartment.is_deleted.is_(False),
        ).first()
        if not exists_apt:
            apt_error = f"Số căn hộ '{apt_q}' không tồn tại trong danh mục căn hộ."

    invoices = (
        Invoice.query.options(
            selectinload(Invoice.household).selectinload(Household.apartment),
            selectinload(Invoice.household).selectinload(Household.residents),
            selectinload(Invoice.items),
            selectinload(Invoice.allocations).selectinload(PaymentAllocation.payment),
        )
        .join(Household, Invoice.household_id == Household.id)
        .join(Apartment, Household.apartment_id == Apartment.id)
        .filter(Invoice.billing_period_id == selected_period.id)
        .order_by(Apartment.floor_number.asc(), Apartment.apartment_number.asc())
        .all()
    )

    # Tổng hợp đóng góp tự nguyện Đã xác nhận & số giao dịch đang chờ xác nhận theo hộ
    vol_query = Payment.query.filter_by(
        payment_type=PAYMENT_VOLUNTARY, status=PAYMENT_CONFIRMED
    )
    if fund_id:
        vol_query = vol_query.filter_by(fee_type_id=fund_id)
    vol_confirmed_map: dict[int, int] = {}
    for p in vol_query.all():
        vol_confirmed_map[p.household_id] = vol_confirmed_map.get(p.household_id, 0) + p.amount

    # Chỉ đếm giao dịch PENDING phân bổ vào kỳ đang tra cứu (tránh lẫn kỳ khác/quỹ khác)
    pending_cnt_map: dict[int, int] = {}
    pending_for_period = (
        Payment.query.join(PaymentAllocation, PaymentAllocation.payment_id == Payment.id)
        .join(Invoice, PaymentAllocation.invoice_id == Invoice.id)
        .filter(
            Payment.status == PAYMENT_PENDING,
            Invoice.billing_period_id == selected_period.id,
        )
        .distinct()
        .all()
    )
    for p in pending_for_period:
        pending_cnt_map[p.household_id] = pending_cnt_map.get(p.household_id, 0) + 1

    # Chi tiết đóng góp tự nguyện từng hộ cho modal chi tiết (khớp bộ lọc quỹ nếu có)
    all_vol_q = Payment.query.options(selectinload(Payment.fee_type)).filter_by(
        payment_type=PAYMENT_VOLUNTARY
    )
    if fund_id:
        all_vol_q = all_vol_q.filter_by(fee_type_id=fund_id)
    all_vol_by_hh: dict[int, list] = {}
    for p in all_vol_q.order_by(Payment.created_at.desc()).all():
        all_vol_by_hh.setdefault(p.household_id, []).append(p)

    rows = []
    status_counts = {
        INVOICE_PAID: 0,
        INVOICE_PENDING: 0,
        INVOICE_PARTIAL: 0,
        INVOICE_UNPAID: 0,
    }
    total_debt = 0

    if not apt_error:
        for inv in invoices:
            if apt_q and inv.household.apartment.apartment_number.upper() != apt_q:
                continue
            st = inv.status
            if status_q and st != status_q:
                continue
            status_counts[st] = status_counts.get(st, 0) + 1
            total_debt += inv.remaining_debt
            rows.append({
                "invoice": inv,
                "household": inv.household,
                "head": inv.household.head_resident,
                "voluntary_confirmed": vol_confirmed_map.get(inv.household_id, 0),
                "pending_count": pending_cnt_map.get(inv.household_id, 0),
                "voluntary_list": all_vol_by_hh.get(inv.household_id, []),
            })

    return render_template(
        "reports/household_status.html",
        periods=periods,
        vol_funds=vol_funds,
        selected_period=selected_period,
        rows=rows,
        status_counts=status_counts,
        total_debt=total_debt,
        apt_q=apt_q,
        status_q=status_q,
        fund_id=fund_id,
        apt_error=apt_error,
    )


# ==============================================================================
# THỐNG KÊ TÌNH HÌNH THU PHÍ BẮT BUỘC THEO KỲ (UC21)
# ==============================================================================


def _resolve_item_group(item: InvoiceItem) -> str:
    """Phân nhóm một dòng InvoiceItem vào Vận hành / Gửi xe / Thu hộ dựa trên calc_method."""
    cm = item.fee_type.calc_method if item.fee_type else CALC_METHOD_PER_SQM
    if cm == CALC_METHOD_PER_VEHICLE:
        return "PARKING"
    if cm == CALC_METHOD_UTILITY_BILL:
        return "UTILITY"
    return "OPERATING"


def _compute_mandatory_stats(from_code: str, to_code: str, fee_type_id: int | None):
    periods = (
        BillingPeriod.query.options(
            selectinload(BillingPeriod.invoices)
            .selectinload(Invoice.items)
            .selectinload(InvoiceItem.fee_type),
            selectinload(BillingPeriod.invoices)
            .selectinload(Invoice.allocations)
            .selectinload(PaymentAllocation.payment),
            selectinload(BillingPeriod.invoices)
            .selectinload(Invoice.household)
            .selectinload(Household.apartment),
            selectinload(BillingPeriod.invoices)
            .selectinload(Invoice.household)
            .selectinload(Household.residents),
        )
        .filter(
            BillingPeriod.period_code >= from_code,
            BillingPeriod.period_code <= to_code,
        )
        .order_by(BillingPeriod.year.asc(), BillingPeriod.month.asc())
        .all()
    )

    period_rows = []
    structure_totals: dict[str, int] = {}
    group_map = {
        "OPERATING": {
            "key": "OPERATING",
            "label": "Vận hành",
            "expected": 0,
            "collected": 0,
            "color": "#2563eb",
        },
        "PARKING": {
            "key": "PARKING",
            "label": "Gửi xe",
            "expected": 0,
            "collected": 0,
            "color": "#0ea5e9",
        },
        "UTILITY": {
            "key": "UTILITY",
            "label": "Thu hộ (Điện – Nước – Internet)",
            "expected": 0,
            "collected": 0,
            "color": "#f59e0b",
        },
    }
    grand_expected = 0
    grand_collected = 0
    grand_debt = 0

    for p in periods:
        hh_count = 0
        paid_cnt = 0
        pending_cnt = 0
        partial_cnt = 0
        unpaid_cnt = 0
        p_exp = 0
        p_col = 0
        debtors = []

        for inv in p.invoices:
            if fee_type_id:
                matched_items = [it for it in inv.items if it.fee_type_id == fee_type_id]
                if not matched_items:
                    continue
                alloc_paid_map = inv.allocated_paid_by_fee_type()
                exp_val = sum(int(it.amount) for it in matched_items)
                col_val = alloc_paid_map.get(fee_type_id, 0)
                rem_val = max(0, exp_val - col_val)
                st = (
                    INVOICE_PAID
                    if rem_val == 0
                    else (INVOICE_PENDING if inv.pending_amount > 0 else (INVOICE_PARTIAL if col_val > 0 else INVOICE_UNPAID))
                )
            else:
                matched_items = list(inv.items)
                alloc_paid_map = inv.allocated_paid_by_fee_type() if matched_items else {}
                exp_val = inv.total_amount
                col_val = inv.paid_amount
                rem_val = inv.remaining_debt
                st = inv.status

            seen_ft_ids: set[int] = set()
            for it in matched_items:
                structure_totals[it.fee_name_snapshot] = structure_totals.get(it.fee_name_snapshot, 0) + int(it.amount)
                gkey = _resolve_item_group(it)
                group_map[gkey]["expected"] += int(it.amount)
                if it.fee_type_id not in seen_ft_ids:
                    seen_ft_ids.add(it.fee_type_id)
                    group_map[gkey]["collected"] += int(alloc_paid_map.get(it.fee_type_id, 0))

            hh_count += 1
            if st == INVOICE_PAID:
                paid_cnt += 1
            elif st == INVOICE_PENDING:
                pending_cnt += 1
            elif st == INVOICE_PARTIAL:
                partial_cnt += 1
            else:
                unpaid_cnt += 1

            p_exp += exp_val
            p_col += col_val
            if rem_val > 0:
                head = inv.household.head_resident
                debtors.append({
                    "apartment_number": inv.household.apartment.apartment_number,
                    "head_name": head.full_name if head else "—",
                    "remaining_debt": rem_val,
                    "status": st,
                })

        if hh_count == 0:
            continue

        p_debt = max(0, p_exp - p_col)
        rate = round((p_col / p_exp * 100.0), 1) if p_exp > 0 else 0.0
        debtors.sort(key=lambda x: (-x["remaining_debt"], x["apartment_number"]))

        grand_expected += p_exp
        grand_collected += p_col
        grand_debt += p_debt

        period_rows.append({
            "period": p,
            "hh_count": hh_count,
            "paid_cnt": paid_cnt,
            "pending_cnt": pending_cnt,
            "partial_cnt": partial_cnt,
            "unpaid_cnt": unpaid_cnt,
            "expected": p_exp,
            "collected": p_col,
            "debt": p_debt,
            "rate": rate,
            "debtors": debtors,
        })

    grand_rate = round((grand_collected / grand_expected * 100.0), 1) if grand_expected > 0 else 0.0

    total_group_expected = sum(g["expected"] for g in group_map.values())
    total_group_collected = sum(g["collected"] for g in group_map.values())
    group_breakdown = []
    for key in ("OPERATING", "PARKING", "UTILITY"):
        g = group_map[key]
        g_debt = max(0, g["expected"] - g["collected"])
        share_pct = (
            round((g["expected"] / total_group_expected * 100.0), 1)
            if total_group_expected > 0
            else 0.0
        )
        group_breakdown.append({
            "key": g["key"],
            "label": g["label"],
            "expected": g["expected"],
            "collected": g["collected"],
            "debt": g_debt,
            "share_pct": share_pct,
            "color": g["color"],
        })

    return {
        "rows": period_rows,
        "grand_expected": grand_expected,
        "grand_collected": grand_collected,
        "grand_debt": grand_debt,
        "grand_rate": grand_rate,
        "structure": structure_totals,
        "group_breakdown": group_breakdown,
        "group_totals": {
            "expected": total_group_expected,
            "collected": total_group_collected,
            "debt": max(0, total_group_expected - total_group_collected),
        },
    }


@reports_bp.route("/mandatory-stats", methods=["GET"])
@bqt_required
def mandatory_stats():
    """Thống kê tình hình thu phí bắt buộc theo khoảng kỳ kèm biểu đồ Chart.js và danh sách hộ nợ."""
    all_periods = BillingPeriod.query.order_by(BillingPeriod.year.asc(), BillingPeriod.month.asc()).all()
    mandatory_fees = FeeType.query.filter_by(fee_group=FEE_GROUP_MANDATORY).order_by(FeeType.id.asc()).all()

    if not all_periods:
        return render_template(
            "reports/mandatory_stats.html",
            all_periods=[],
            mandatory_fees=mandatory_fees,
            stats=None,
            from_code="",
            to_code="",
            fee_type_id=None,
            error_msg="Chưa có kỳ thu phí nào được lập để thống kê.",
        )

    from_code = (request.args.get("from_period") or all_periods[0].period_code).strip()
    to_code = (request.args.get("to_period") or all_periods[-1].period_code).strip()
    fee_type_id = request.args.get("fee_type_id", type=int)

    error_msg = None
    stats = None
    if not _RE_PERIOD_CODE.match(from_code) or not _RE_PERIOD_CODE.match(to_code):
        error_msg = "Mã kỳ thu phí không đúng định dạng hợp lệ (YYYY-MM)."
    elif from_code > to_code:
        error_msg = "Khoảng kỳ thu phí không hợp lệ (Từ kỳ không được sau Đến kỳ)."
    else:
        stats = _compute_mandatory_stats(from_code, to_code, fee_type_id)

    return render_template(
        "reports/mandatory_stats.html",
        all_periods=all_periods,
        mandatory_fees=mandatory_fees,
        stats=stats,
        from_code=from_code,
        to_code=to_code,
        fee_type_id=fee_type_id,
        error_msg=error_msg,
    )


@reports_bp.route("/mandatory-stats/export", methods=["GET"])
@bqt_required
def export_mandatory_stats():
    """Xuất tệp Excel (.xlsx) báo cáo thống kê tình hình thu phí bắt buộc."""
    all_periods = BillingPeriod.query.order_by(BillingPeriod.year.asc(), BillingPeriod.month.asc()).all()
    if not all_periods:
        flash("Chưa có dữ liệu kỳ thu phí để xuất.", "warning")
        return redirect(url_for("reports.mandatory_stats"))

    from_code = (request.args.get("from_period") or all_periods[0].period_code).strip()
    to_code = (request.args.get("to_period") or all_periods[-1].period_code).strip()
    fee_type_id = request.args.get("fee_type_id", type=int)
    if not _RE_PERIOD_CODE.match(from_code) or not _RE_PERIOD_CODE.match(to_code) or from_code > to_code:
        flash("Khoảng kỳ thu phí không hợp lệ.", "danger")
        return redirect(url_for("reports.mandatory_stats"))

    stats = _compute_mandatory_stats(from_code, to_code, fee_type_id)
    if not stats["rows"]:
        flash("Không có dữ liệu thống kê phù hợp để xuất tệp Excel.", "warning")
        return redirect(url_for("reports.mandatory_stats"))

    headers = [
        "Kỳ thu phí",
        "Số hộ phải nộp",
        "Đã hoàn thành",
        "Chờ BQT xác nhận",
        "Đóng một phần",
        "Chưa đóng",
        "Tổng phải thu (VNĐ)",
        "Tổng đã thu (VNĐ)",
        "Tổng còn nợ (VNĐ)",
        "Tỷ lệ thu (%)",
    ]
    aligns = ["center", "right", "right", "right", "right", "right", "right", "right", "right", "right"]
    rows = []
    for r in stats["rows"]:
        rows.append([
            r["period"].display_name,
            r["hh_count"],
            r["paid_cnt"],
            r["pending_cnt"],
            r["partial_cnt"],
            r["unpaid_cnt"],
            r["expected"],
            r["collected"],
            r["debt"],
            format_percent(r["rate"]),
        ])
    rows.append([
        "TỔNG CỘNG",
        "",
        "",
        "",
        "",
        "",
        stats["grand_expected"],
        stats["grand_collected"],
        stats["grand_debt"],
        format_percent(stats["grand_rate"]),
    ])

    output = create_styled_workbook(
        f"BÁO CÁO THỐNG KÊ TÌNH HÌNH THU PHÍ BẮT BUỘC ({format_period_vn(from_code)} – {format_period_vn(to_code)})",
        headers,
        rows,
        col_alignments=aligns,
    )
    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"BlueMoon_ThongKePhiBatBuoc_{today_vn().strftime('%Y%m%d')}.xlsx",
    )


# ==============================================================================
# THỐNG KÊ CÁC KHOẢN ĐÓNG GÓP TỰ NGUYỆN & MA TRẬN HỘ – QUỸ (UC22)
# ==============================================================================


def _compute_voluntary_stats(selected_ids: list[int], from_dt: date | None, to_dt: date | None):
    if selected_ids:
        campaigns = FeeType.query.filter(
            FeeType.fee_group == FEE_GROUP_VOLUNTARY,
            FeeType.id.in_(selected_ids),
        ).order_by(FeeType.id.asc()).all()
    else:
        campaigns = FeeType.query.filter_by(fee_group=FEE_GROUP_VOLUNTARY).order_by(FeeType.id.asc()).all()

    if not campaigns:
        return None

    camp_ids = [c.id for c in campaigns]
    active_hh_count = Household.query.filter_by(status=HOUSEHOLD_ACTIVE).count()

    pq = (
        Payment.query.options(
            selectinload(Payment.household).selectinload(Household.apartment),
            selectinload(Payment.household).selectinload(Household.residents),
            selectinload(Payment.fee_type),
        )
        .filter(
            Payment.payment_type == PAYMENT_VOLUNTARY,
            Payment.status == PAYMENT_CONFIRMED,
            Payment.fee_type_id.in_(camp_ids),
        )
        .order_by(Payment.payment_date.desc(), Payment.created_at.desc(), Payment.id.desc())
    )
    if from_dt:
        pq = pq.filter(Payment.payment_date >= from_dt)
    if to_dt:
        pq = pq.filter(Payment.payment_date <= to_dt)

    payments = pq.all()
    if not payments:
        return {
            "campaigns": campaigns,
            "active_hh_count": active_hh_count,
            "summary_rows": [],
            "matrix_rows": [],
            "contribution_rows": [],
            "col_totals": {},
            "grand_total": 0,
        }

    camp_totals: dict[int, int] = {c.id: 0 for c in campaigns}
    camp_hhs: dict[int, set[int]] = {c.id: set() for c in campaigns}
    camp_active_hhs: dict[int, set[int]] = {c.id: set() for c in campaigns}
    matrix_map: dict[int, dict] = {}

    for p in payments:
        cid = p.fee_type_id
        hid = p.household_id
        camp_totals[cid] += p.amount
        camp_hhs[cid].add(hid)
        if p.household and p.household.status == HOUSEHOLD_ACTIVE:
            camp_active_hhs[cid].add(hid)

        if hid not in matrix_map:
            head = p.household.head_resident
            matrix_map[hid] = {
                "apartment_number": p.household.apartment.apartment_number,
                "head_name": head.full_name if head else "—",
                "by_fund": {},
                "row_total": 0,
            }
        matrix_map[hid]["by_fund"][cid] = matrix_map[hid]["by_fund"].get(cid, 0) + p.amount
        matrix_map[hid]["row_total"] += p.amount

    summary_rows = []
    grand_total = 0
    for c in campaigns:
        p_cnt = len(camp_hhs[c.id])
        active_p_cnt = len(camp_active_hhs[c.id])
        t_amt = camp_totals[c.id]
        grand_total += t_amt
        rate = min(100.0, round((active_p_cnt / active_hh_count * 100.0), 1)) if active_hh_count > 0 else 0.0
        avg = int(round(t_amt / p_cnt)) if p_cnt > 0 else 0
        summary_rows.append({
            "campaign": c,
            "participant_count": p_cnt,
            "total_amount": t_amt,
            "participation_rate": rate,
            "average_amount": avg,
        })

    matrix_rows = sorted(matrix_map.values(), key=lambda x: x["apartment_number"])
    return {
        "campaigns": campaigns,
        "active_hh_count": active_hh_count,
        "summary_rows": summary_rows,
        "matrix_rows": matrix_rows,
        "contribution_rows": payments,
        "col_totals": camp_totals,
        "grand_total": grand_total,
    }


@reports_bp.route("/voluntary-stats", methods=["GET"])
@bqt_required
def voluntary_stats():
    """Thống kê các khoản đóng góp tự nguyện theo từng quỹ & bảng ma trận hộ – quỹ."""
    all_campaigns = FeeType.query.filter_by(fee_group=FEE_GROUP_VOLUNTARY).order_by(FeeType.id.asc()).all()
    selected_ids = [int(x) for x in request.args.getlist("campaign_ids") if x.isdigit()]
    from_raw = (request.args.get("from_date") or "").strip()
    to_raw = (request.args.get("to_date") or "").strip()

    from_dt = parse_date_vn(from_raw) if from_raw else None
    to_dt = parse_date_vn(to_raw) if to_raw else None
    error_msg = None
    stats = None

    if (from_raw and not from_dt) or (to_raw and not to_dt):
        error_msg = "Định dạng ngày lọc không hợp lệ."
    elif from_dt and to_dt and from_dt > to_dt:
        error_msg = "Khoảng thời gian không hợp lệ (Từ ngày không được sau Đến ngày)."
    else:
        stats = _compute_voluntary_stats(selected_ids, from_dt, to_dt)

    return render_template(
        "reports/voluntary_stats.html",
        all_campaigns=all_campaigns,
        selected_ids=selected_ids,
        from_date=from_raw,
        to_date=to_raw,
        stats=stats,
        error_msg=error_msg,
    )


@reports_bp.route("/voluntary-stats/export", methods=["GET"])
@bqt_required
def export_voluntary_stats():
    """Xuất tệp Excel (.xlsx) gồm 2 sheet: Tổng hợp theo quỹ & Ma trận hộ – quỹ công khai."""
    selected_ids = [int(x) for x in request.args.getlist("campaign_ids") if x.isdigit()]
    from_dt = parse_date_vn(request.args.get("from_date") or "")
    to_dt = parse_date_vn(request.args.get("to_date") or "")
    if from_dt and to_dt and from_dt > to_dt:
        flash("Khoảng thời gian không hợp lệ.", "danger")
        return redirect(url_for("reports.voluntary_stats"))

    stats = _compute_voluntary_stats(selected_ids, from_dt, to_dt)
    if not stats or not stats["matrix_rows"]:
        flash("Chưa có dữ liệu đóng góp phù hợp để xuất báo cáo.", "warning")
        return redirect(url_for("reports.voluntary_stats"))

    wb = Workbook()
    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    thin_side = Side(style="thin", color="CBD5E1")
    border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    def _fill_sheet(ws, title, headers, rows, right_cols):
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max(1, len(headers)))
        tcell = ws.cell(row=1, column=1, value=title)
        tcell.font = Font(name="Arial", size=13, bold=True, color="1E3A8A")
        tcell.alignment = Alignment(horizontal="center", vertical="center")
        ws.row_dimensions[1].height = 26

        for ci, h in enumerate(headers, start=1):
            c = ws.cell(row=3, column=ci, value=h)
            c.fill = header_fill
            c.font = header_font
            c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            c.border = border
        ws.row_dimensions[3].height = 24

        for ri, rdata in enumerate(rows, start=4):
            for ci, val in enumerate(rdata, start=1):
                c = ws.cell(row=ri, column=ci, value=val)
                c.font = Font(name="Arial", size=10)
                c.border = border
                c.alignment = Alignment(horizontal="right" if (ci - 1) in right_cols else "left", vertical="center")

        for ci in range(1, len(headers) + 1):
            ws.column_dimensions[get_column_letter(ci)].width = 22

    # Sheet 1: Tổng hợp theo quỹ
    ws1 = wb.active
    ws1.title = "TongHopTheoQuy"
    s_headers = ["Khoản đóng góp", "Số hộ tham gia", "Tổng số tiền (VNĐ)", "Tỷ lệ hộ tham gia (%)", "Bình quân mỗi hộ (VNĐ)"]
    s_rows = [
        [
            r["campaign"].name,
            r["participant_count"],
            r["total_amount"],
            format_percent(r["participation_rate"]),
            r["average_amount"],
        ]
        for r in stats["summary_rows"]
    ]
    _fill_sheet(ws1, "BÁO CÁO TỔNG HỢP CÁC QUỸ ĐÓNG GÓP TỰ NGUYỆN", s_headers, s_rows, {1, 2, 3, 4})

    # Sheet 2: Ma trận Hộ – Quỹ
    ws2 = wb.create_sheet("MaTranHo_Quy")
    camps = stats["campaigns"]
    m_headers = ["Số căn hộ", "Chủ hộ", *[c.name for c in camps], "Tổng theo hộ (VNĐ)"]
    m_rows = []
    for r in stats["matrix_rows"]:
        row_vals = [r["apartment_number"], r["head_name"]]
        for c in camps:
            v = r["by_fund"].get(c.id)
            row_vals.append(v if v else "")
        row_vals.append(r["row_total"])
        m_rows.append(row_vals)
    footer = ["TỔNG THEO KHOẢN", ""]
    for c in camps:
        footer.append(stats["col_totals"].get(c.id, 0))
    footer.append(stats["grand_total"])
    m_rows.append(footer)
    _fill_sheet(ws2, "BẢNG MA TRẬN CHI TIẾT HỘ GIA ĐÌNH – QUỸ ĐÓNG GÓP", m_headers, m_rows, set(range(2, len(m_headers))))

    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=f"BlueMoon_ThongKeDongGop_{today_vn().strftime('%Y%m%d')}.xlsx",
    )
