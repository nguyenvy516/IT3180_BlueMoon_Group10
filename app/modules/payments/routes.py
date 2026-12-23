"""Blueprint Thanh toán, Đóng góp & Đối soát — TV4 phụ trách (UC15–UC19)."""

from datetime import date, datetime, timezone
import os
from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    g,
    make_response,
    redirect,
    render_template,
    request,
    send_from_directory,
    url_for,
)
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import selectinload

from app.decorators import (
    bqt_required,
    ensure_household_access,
    get_current_household_id,
    login_required,
    resident_required,
)
from app.models import (
    Apartment,
    BillingPeriod,
    CHANNEL_DIRECT,
    CHANNEL_ONLINE,
    FEE_GROUP_VOLUNTARY,
    FEE_STATUS_OPEN,
    FeeType,
    HOUSEHOLD_ACTIVE,
    Household,
    Invoice,
    METHOD_BANK_TRANSFER,
    METHOD_CASH,
    METHOD_VIETQR,
    Notification,
    PAYMENT_CONFIRMED,
    PAYMENT_MANDATORY,
    PAYMENT_PENDING,
    PAYMENT_REJECTED,
    PAYMENT_VOLUNTARY,
    Payment,
    PaymentAllocation,
    ROLE_BQT,
    db,
    utc_now,
)
from app.utils import (
    VN_TZ,
    build_vietqr_url,
    create_mandatory_payment,
    format_vnd,
    generate_sequence_code,
    now_vn,
    parse_date_vn,
    today_vn,
    validate_and_save_upload,
    validate_bank_ref_code,
)

payments_bp = Blueprint("payments", __name__, url_prefix="/payments")


def _parse_datetime_input(val: str) -> datetime | None:
    s = (val or "").strip()
    if not s:
        return None
    for fmt in ("%Y-%m-%dT%H:%M", "%d/%m/%Y %H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    return None


def _bank_context() -> dict:
    return {
        "bank_id": current_app.config.get("BQT_BANK_ID", "TCB"),
        "bank_name": current_app.config.get("BQT_BANK_NAME", "Techcombank"),
        "account_no": current_app.config.get("BQT_ACCOUNT_NO", "190388889999"),
        "account_name": current_app.config.get("BQT_ACCOUNT_NAME", "BAN QUAN TRI CHUNG CU BLUEMOON"),
    }


# ==============================================================================
# THÔNG BÁO IN-APP CHO CƯ DÂN (UC15 — LUỒNG 1)
# ==============================================================================


@payments_bp.route("/notifications", methods=["GET"])
@resident_required
def notifications():
    """Danh sách thông báo In-app của hộ gia đình hiện tại (có lọc loại, trạng thái đọc & tìm kiếm)."""
    hh_id = get_current_household_id()
    filter_type = (request.args.get("notif_type") or "").strip()
    filter_read = (request.args.get("is_read") or "").strip()
    q = (request.args.get("q") or "").strip()

    nq = Notification.query.filter_by(household_id=hh_id)
    if filter_type in ("MANDATORY", "VOLUNTARY"):
        nq = nq.filter(Notification.notif_type == filter_type)
    if filter_read == "unread":
        nq = nq.filter(Notification.is_read.is_(False))
    elif filter_read == "read":
        nq = nq.filter(Notification.is_read.is_(True))
    if q:
        like_q = f"%{q}%"
        nq = nq.filter(
            Notification.title.ilike(like_q)
            | Notification.notif_code.ilike(like_q)
            | Notification.content.ilike(like_q)
        )

    items = nq.order_by(Notification.created_at.desc()).all()
    return render_template(
        "payments/notifications.html",
        notifications=items,
        filter_type=filter_type,
        filter_read=filter_read,
        q=q,
    )


@payments_bp.route("/notifications/<int:notif_id>", methods=["GET"])
@resident_required
def notification_detail(notif_id: int):
    """Xem chi tiết thông báo và tự động đánh dấu Đã đọc."""
    notif = db.get_or_404(Notification, notif_id)
    ensure_household_access(notif.household_id)

    if not notif.is_read:
        notif.is_read = True
        notif.read_at = utc_now()
        db.session.commit()

    return render_template("payments/notification_detail.html", notif=notif)


@payments_bp.route("/notifications/mark-all-read", methods=["POST"])
@resident_required
def mark_all_notifications_read():
    """Đánh dấu toàn bộ thông báo của hộ gia đình hiện tại là đã đọc."""
    hh_id = get_current_household_id()
    now = utc_now()
    unread_items = Notification.query.filter_by(household_id=hh_id, is_read=False).all()
    for item in unread_items:
        item.is_read = True
        item.read_at = now
    if unread_items:
        db.session.commit()
    flash("Đã đánh dấu tất cả thông báo là đã đọc.", "success")
    return redirect(url_for("payments.notifications"))


# ==============================================================================
# CỔNG CƯ DÂN: KHOẢN THU, CÔNG NỢ, THANH TOÁN & ĐÓNG GÓP (UC15–UC17)
# ==============================================================================


@payments_bp.route("/obligations", methods=["GET"])
@resident_required
def obligations():
    """Xem bảng kê chi tiết công nợ phí bắt buộc từng kỳ và các đợt đóng góp tự nguyện."""
    hh_id = get_current_household_id()
    period_q = (request.args.get("period") or "").strip()
    status_q = (request.args.get("status") or "").strip()

    all_invoices = (
        Invoice.query.options(
            selectinload(Invoice.billing_period),
            selectinload(Invoice.items),
            selectinload(Invoice.allocations).selectinload(PaymentAllocation.payment),
        )
        .join(BillingPeriod, Invoice.billing_period_id == BillingPeriod.id)
        .filter(Invoice.household_id == hh_id)
        .order_by(BillingPeriod.year.desc(), BillingPeriod.month.desc())
        .all()
    )

    total_debt = sum(inv.remaining_debt for inv in all_invoices)
    total_pending = int(
        db.session.query(func.coalesce(func.sum(Payment.amount), 0))
        .filter(
            Payment.household_id == hh_id,
            Payment.status == PAYMENT_PENDING,
        )
        .scalar()
        or 0
    )
    total_avail = sum(inv.available_debt for inv in all_invoices)

    invoices = []
    for inv in all_invoices:
        if period_q and period_q not in inv.billing_period.display_name:
            continue
        if status_q and inv.status != status_q:
            continue
        invoices.append(inv)

    campaigns = FeeType.query.filter_by(fee_group=FEE_GROUP_VOLUNTARY).order_by(
        FeeType.status.desc(), FeeType.id.desc()
    ).all()

    vol_payments = Payment.query.filter_by(
        household_id=hh_id, payment_type=PAYMENT_VOLUNTARY
    ).all()
    confirmed_by_fund: dict[int, int] = {}
    pending_by_fund: dict[int, int] = {}
    for p in vol_payments:
        if p.fee_type_id:
            if p.status == PAYMENT_CONFIRMED:
                confirmed_by_fund[p.fee_type_id] = confirmed_by_fund.get(p.fee_type_id, 0) + p.amount
            elif p.status == PAYMENT_PENDING:
                pending_by_fund[p.fee_type_id] = pending_by_fund.get(p.fee_type_id, 0) + p.amount

    return render_template(
        "payments/obligations.html",
        invoices=invoices,
        campaigns=campaigns,
        confirmed_by_fund=confirmed_by_fund,
        pending_by_fund=pending_by_fund,
        total_debt=total_debt,
        total_pending=total_pending,
        total_avail=total_avail,
        period_q=period_q,
        status_q=status_q,
        today=today_vn(),
    )


@payments_bp.route("/mandatory", methods=["GET", "POST"])
@resident_required
def pay_mandatory():
    """Cư dân thanh toán trực tuyến một hoặc nhiều kỳ phí bắt buộc (đối soát 2 bước + VietQR)."""
    hh = g.current_user.household
    all_invoices = (
        Invoice.query.options(
            selectinload(Invoice.billing_period),
            selectinload(Invoice.items),
            selectinload(Invoice.allocations).selectinload(PaymentAllocation.payment),
        )
        .join(BillingPeriod, Invoice.billing_period_id == BillingPeriod.id)
        .filter(Invoice.household_id == hh.id)
        .order_by(BillingPeriod.year.asc(), BillingPeriod.month.asc())
        .all()
    )
    payable_invoices = [inv for inv in all_invoices if inv.available_debt > 0]
    bank = _bank_context()
    apt_num = hh.apartment.apartment_number
    errors: dict[str, str] = {}
    default_now_local = now_vn().strftime("%Y-%m-%dT%H:%M")

    # Hỗ trợ điều hướng trực tiếp từ thông báo kỳ thu phí (?period_id=...)
    focus_period_id = request.args.get("period_id", type=int)

    default_invoice_ids = [inv.id for inv in payable_invoices]
    default_amount = sum(inv.available_debt for inv in payable_invoices)

    if focus_period_id:
        matched_invs = [inv for inv in payable_invoices if inv.billing_period_id == focus_period_id]
        if matched_invs:
            default_invoice_ids = [inv.id for inv in matched_invs]
            default_amount = sum(inv.available_debt for inv in matched_invs)

    form_data = {
        "invoice_ids": default_invoice_ids,
        "payment_method": METHOD_VIETQR,
        "amount": str(default_amount),
        "bank_ref_code": "",
        "transfer_time": default_now_local,
        "notes": "",
    }

    if request.method == "POST":
        raw_ids = [int(x) for x in request.form.getlist("invoice_ids") if x.isdigit()]
        method = (request.form.get("payment_method") or METHOD_VIETQR).strip()
        raw_amount = (request.form.get("amount") or "").strip().replace(".", "").replace(",", "")
        bank_ref = (request.form.get("bank_ref_code") or "").strip()
        raw_transfer_time = (request.form.get("transfer_time") or "").strip()
        transfer_dt = _parse_datetime_input(raw_transfer_time)
        notes = (request.form.get("notes") or "").strip()

        form_data = {
            "invoice_ids": raw_ids,
            "payment_method": method,
            "amount": raw_amount,
            "bank_ref_code": bank_ref,
            "transfer_time": raw_transfer_time or default_now_local,
            "notes": notes,
        }

        if not raw_ids:
            errors["invoice_ids"] = "Vui lòng chọn ít nhất một kỳ phí bắt buộc cần thanh toán."
        if method not in (METHOD_BANK_TRANSFER, METHOD_VIETQR):
            errors["payment_method"] = "Phương thức thanh toán không hợp lệ."

        amount = 0
        try:
            amount = int(raw_amount)
            if amount <= 0:
                errors["amount"] = "Số tiền thanh toán phải là số nguyên dương."
        except ValueError:
            errors["amount"] = "Vui lòng nhập Số tiền thanh toán hợp lệ."

        ok_ref, msg_ref = validate_bank_ref_code(bank_ref)
        if not ok_ref:
            errors["bank_ref_code"] = msg_ref
        elif Payment.query.filter(func.upper(Payment.bank_ref_code) == bank_ref.upper()).first():
            errors["bank_ref_code"] = "Mã giao dịch ngân hàng này đã tồn tại trên hệ thống."

        now_vn_naive = now_vn().replace(tzinfo=None)
        if not transfer_dt:
            errors["transfer_time"] = "Vui lòng nhập Thời điểm chuyển khoản hợp lệ."
        elif transfer_dt > now_vn_naive:
            errors["transfer_time"] = "Thời điểm chuyển khoản không được lớn hơn thời điểm hiện tại."

        if len(notes) > 255:
            errors["notes"] = "Ghi chú tối đa 255 ký tự."

        selected_invs = [inv for inv in payable_invoices if inv.id in set(raw_ids)]
        if raw_ids and len(selected_invs) != len(set(raw_ids)):
            errors["invoice_ids"] = "Dư nợ khả dụng của kỳ đã chọn vừa thay đổi. Vui lòng kiểm tra lại."

        proof_path = None
        if not errors:
            proof_path, upload_err = validate_and_save_upload(request.files.get("proof_file"))
            if upload_err:
                errors["proof_file"] = upload_err

        if not errors and selected_invs:
            total_avail = sum(inv.available_debt for inv in selected_invs)
            min_req = total_avail if total_avail < 1000 else 1000
            if amount < min_req:
                errors["amount"] = f"Số tiền thanh toán tối thiểu là {format_vnd(min_req)} VNĐ."
            elif amount > total_avail:
                errors["amount"] = f"Số tiền thanh toán vượt quá tổng dư nợ khả dụng ({format_vnd(total_avail)} VNĐ)."

        if not errors and selected_invs:
            rem_left = amount
            allocs: list[tuple[int, int]] = []
            for inv in selected_invs:
                take = min(inv.available_debt, rem_left)
                if take > 0:
                    allocs.append((inv.id, take))
                    rem_left -= take
            transfer_utc = transfer_dt.replace(tzinfo=VN_TZ).astimezone(timezone.utc).replace(tzinfo=None)
            try:
                pay = create_mandatory_payment(
                    household_id=hh.id,
                    allocations=allocs,
                    payment_method=method,
                    submitted_by=g.current_user.id,
                    channel=CHANNEL_ONLINE,
                    payment_date=transfer_dt.date(),
                    bank_ref_code=bank_ref,
                    transfer_time=transfer_utc,
                    proof_file=proof_path,
                    notes=notes or None,
                    commit=True,
                )
                flash(
                    f"Gửi yêu cầu thanh toán thành công (Mã GD: {pay.transaction_code}). Giao dịch đang ở trạng thái Chờ BQT xác nhận.",
                    "success",
                )
                return redirect(url_for("payments.history"))
            except (ValueError, IntegrityError) as exc:
                db.session.rollback()
                flash(str(exc), "danger")

    selected_for_qr = [inv for inv in payable_invoices if inv.id in set(form_data["invoice_ids"])] or payable_invoices
    default_periods = "-".join(inv.billing_period.period_code.replace("-", "") for inv in selected_for_qr)
    add_info = f"{apt_num} TTP {default_periods or 'PHI'}"
    try:
        qr_amount = max(0, int(form_data["amount"])) if form_data["amount"] else default_amount
    except (ValueError, TypeError):
        qr_amount = default_amount
    qr_url = build_vietqr_url(qr_amount, add_info)

    return render_template(
        "payments/pay_mandatory.html",
        payable_invoices=payable_invoices,
        bank=bank,
        apt_num=apt_num,
        default_amount=default_amount,
        add_info=add_info,
        qr_url=qr_url,
        errors=errors,
        form_data=form_data,
        now_dt_local=default_now_local,
    )


@payments_bp.route("/voluntary", methods=["GET", "POST"])
@resident_required
def contribute_voluntary():
    """Cư dân tham gia ủng hộ các đợt đóng góp tự nguyện đang mở."""
    hh = g.current_user.household
    open_campaigns = [
        c
        for c in FeeType.query.filter_by(fee_group=FEE_GROUP_VOLUNTARY, status=FEE_STATUS_OPEN)
        .order_by(FeeType.id.desc())
        .all()
        if c.is_effective_open
    ]
    bank = _bank_context()
    apt_num = hh.apartment.apartment_number
    errors: dict[str, str] = {}
    default_now_local = now_vn().strftime("%Y-%m-%dT%H:%M")

    preselect_id = request.args.get("fee_type_id", type=int) or (open_campaigns[0].id if open_campaigns else None)
    default_sug = 200000
    default_code = open_campaigns[0].code if open_campaigns else "QUY"
    for c in open_campaigns:
        if c.id == preselect_id:
            default_sug = c.suggested_amount or 200000
            default_code = c.code
            break

    form_data = {
        "fee_type_id": preselect_id,
        "amount": str(default_sug),
        "payment_method": METHOD_VIETQR,
        "bank_ref_code": "",
        "transfer_time": default_now_local,
        "notes": "",
    }

    if request.method == "POST":
        fee_id = request.form.get("fee_type_id", type=int)
        raw_amount = (request.form.get("amount") or "").strip().replace(".", "").replace(",", "")
        method = (request.form.get("payment_method") or METHOD_VIETQR).strip()
        bank_ref = (request.form.get("bank_ref_code") or "").strip()
        raw_transfer_time = (request.form.get("transfer_time") or "").strip()
        transfer_dt = _parse_datetime_input(raw_transfer_time)
        notes = (request.form.get("notes") or "").strip()

        form_data = {
            "fee_type_id": fee_id,
            "amount": raw_amount,
            "payment_method": method,
            "bank_ref_code": bank_ref,
            "transfer_time": raw_transfer_time or default_now_local,
            "notes": notes,
        }

        campaign = db.session.get(FeeType, fee_id) if fee_id else None
        if not campaign or campaign.fee_group != FEE_GROUP_VOLUNTARY or not campaign.is_effective_open:
            errors["fee_type_id"] = "Đợt đóng góp đã kết thúc tiếp nhận hoặc không hợp lệ."

        amount = 0
        try:
            amount = int(raw_amount)
            if amount < 1000:
                errors["amount"] = "Số tiền ủng hộ tối thiểu là 1.000 VNĐ."
        except ValueError:
            errors["amount"] = "Vui lòng nhập Số tiền đóng góp hợp lệ."

        if method not in (METHOD_BANK_TRANSFER, METHOD_VIETQR):
            errors["payment_method"] = "Phương thức nộp không hợp lệ."

        ok_ref, msg_ref = validate_bank_ref_code(bank_ref)
        if not ok_ref:
            errors["bank_ref_code"] = msg_ref
        elif Payment.query.filter(func.upper(Payment.bank_ref_code) == bank_ref.upper()).first():
            errors["bank_ref_code"] = "Mã giao dịch ngân hàng này đã tồn tại trên hệ thống."

        now_vn_naive = now_vn().replace(tzinfo=None)
        if not transfer_dt:
            errors["transfer_time"] = "Vui lòng nhập Thời điểm chuyển khoản hợp lệ."
        elif transfer_dt > now_vn_naive:
            errors["transfer_time"] = "Thời điểm chuyển khoản không được lớn hơn hiện tại."

        if len(notes) > 255:
            errors["notes"] = "Lời nhắn gửi Ban quản trị tối đa 255 ký tự."

        proof_path = None
        if not errors:
            proof_path, upload_err = validate_and_save_upload(request.files.get("proof_file"))
            if upload_err:
                errors["proof_file"] = upload_err

        if not errors and campaign:
            transfer_utc = transfer_dt.replace(tzinfo=VN_TZ).astimezone(timezone.utc).replace(tzinfo=None)
            saved_tx = None
            for _attempt in range(3):
                tx_code = generate_sequence_code("GDDG", Payment, "transaction_code", sep="-", digits=4)
                pay = Payment(
                    transaction_code=tx_code,
                    receipt_code=None,
                    household_id=hh.id,
                    payment_type=PAYMENT_VOLUNTARY,
                    channel=CHANNEL_ONLINE,
                    fee_type_id=campaign.id,
                    amount=amount,
                    payment_method=method,
                    bank_ref_code=bank_ref,
                    transfer_time=transfer_utc,
                    payment_date=transfer_dt.date(),
                    proof_file=proof_path,
                    notes=notes or None,
                    status=PAYMENT_PENDING,
                    submitted_by=g.current_user.id,
                )
                db.session.add(pay)
                try:
                    db.session.commit()
                    saved_tx = tx_code
                    break
                except IntegrityError:
                    db.session.rollback()
                    if Payment.query.filter(func.upper(Payment.bank_ref_code) == bank_ref.upper()).first():
                        errors["bank_ref_code"] = "Mã giao dịch ngân hàng này đã tồn tại trên hệ thống."
                        break
            if saved_tx:
                flash(
                    f"Cảm ơn hộ gia đình đã tham gia ủng hộ! Yêu cầu (Mã GD: {saved_tx}) đang ở trạng thái Chờ BQT xác nhận.",
                    "success",
                )
                return redirect(url_for("payments.history"))
            if "bank_ref_code" not in errors:
                flash("Không thể ghi nhận giao dịch do xung đột dữ liệu đồng thời. Vui lòng thử lại.", "danger")

    qr_code_str = default_code
    for c in open_campaigns:
        if c.id == (form_data["fee_type_id"] or preselect_id):
            qr_code_str = c.code
            break
    try:
        qr_amount = max(0, int(form_data["amount"])) if form_data["amount"] else default_sug
    except (ValueError, TypeError):
        qr_amount = default_sug
    add_info = f"{apt_num} UNGHO {qr_code_str}"
    qr_url = build_vietqr_url(qr_amount, add_info)

    return render_template(
        "payments/contribute_voluntary.html",
        open_campaigns=open_campaigns,
        preselect_id=form_data["fee_type_id"] or preselect_id,
        bank=bank,
        apt_num=apt_num,
        default_sug=default_sug,
        add_info=add_info,
        qr_url=qr_url,
        errors=errors,
        form_data=form_data,
        now_dt_local=default_now_local,
    )


@payments_bp.route("/history", methods=["GET"])
@resident_required
def history():
    """Lịch sử đóng tiền & tải/in biên lai điện tử của hộ gia đình."""
    hh_id = get_current_household_id()
    from_raw = (request.args.get("from_date") or "").strip()
    to_raw = (request.args.get("to_date") or "").strip()
    ptype = (request.args.get("payment_type") or "").strip()
    status = (request.args.get("status") or "").strip()

    from_dt = parse_date_vn(from_raw) if from_raw else None
    to_dt = parse_date_vn(to_raw) if to_raw else None
    if (from_raw and not from_dt) or (to_raw and not to_dt):
        flash("Định dạng ngày lọc không hợp lệ.", "warning")
        from_dt = to_dt = None
    elif from_dt and to_dt and from_dt > to_dt:
        flash("Ngày bắt đầu không được lớn hơn ngày kết thúc.", "danger")
        from_dt = to_dt = None

    q = (
        Payment.query.options(
            selectinload(Payment.fee_type),
            selectinload(Payment.allocations)
            .selectinload(PaymentAllocation.invoice)
            .selectinload(Invoice.billing_period),
            selectinload(Payment.confirmer),
        )
        .filter_by(household_id=hh_id)
    )
    if from_dt:
        q = q.filter(Payment.payment_date >= from_dt)
    if to_dt:
        q = q.filter(Payment.payment_date <= to_dt)
    if ptype:
        q = q.filter(Payment.payment_type == ptype)
    if status:
        q = q.filter(Payment.status == status)

    payments_list = q.order_by(Payment.created_at.desc(), Payment.id.desc()).all()

    return render_template(
        "payments/history.html",
        payments=payments_list,
        from_date=from_raw,
        to_date=to_raw,
        ptype=ptype,
        status=status,
    )


@payments_bp.route("/receipt/<int:payment_id>", methods=["GET"])
@login_required
def receipt(payment_id: int):
    """Biên lai điện tử chỉ đọc đối với các giao dịch đã được BQT xác nhận."""
    pay = (
        Payment.query.options(
            selectinload(Payment.household).selectinload(Household.apartment),
            selectinload(Payment.household).selectinload(Household.residents),
            selectinload(Payment.fee_type),
            selectinload(Payment.confirmer),
            selectinload(Payment.allocations)
            .selectinload(PaymentAllocation.invoice)
            .selectinload(Invoice.billing_period),
        )
        .filter_by(id=payment_id)
        .first_or_404()
    )
    ensure_household_access(pay.household_id)
    if pay.status != PAYMENT_CONFIRMED:
        flash("Chỉ các giao dịch đã được xác nhận mới có biên lai điện tử.", "warning")
        if g.current_user.role == ROLE_BQT:
            target = (
                "payments.reconcile_voluntary"
                if pay.payment_type == PAYMENT_VOLUNTARY
                else "payments.reconcile_mandatory"
            )
            return redirect(url_for(target))
        return redirect(url_for("payments.history"))
    return render_template("payments/receipt.html", payment=pay)


@payments_bp.route("/proof/<int:payment_id>", methods=["GET"])
@login_required
def view_proof(payment_id: int):
    """Phục vụ ảnh/PDF chứng từ chuyển khoản có kiểm tra quyền (chỉ BQT hoặc đúng chủ hộ)."""
    pay = db.get_or_404(Payment, payment_id)
    ensure_household_access(pay.household_id)
    if not pay.proof_file:
        abort(404)

    rel_path = pay.proof_file.replace("\\", "/").lstrip("/")
    if rel_path.startswith("uploads/"):
        rel_path = rel_path[len("uploads/"):]

    upload_root = os.path.abspath(current_app.config["UPLOAD_FOLDER"])
    full_path = os.path.abspath(os.path.join(upload_root, rel_path))
    try:
        in_root = os.path.commonpath([upload_root, full_path]) == upload_root
    except ValueError:
        in_root = False
    if not in_root or not os.path.isfile(full_path):
        abort(404)

    resp = make_response(send_from_directory(upload_root, rel_path))
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


# ==============================================================================
# BAN QUẢN TRỊ: THU TRỰC TIẾP & ĐỐI SOÁT 2 BƯỚC (UC18 – UC19)
# ==============================================================================


@payments_bp.route("/reconcile/mandatory", methods=["GET", "POST"])
@bqt_required
def reconcile_mandatory():
    """BQT ghi nhận thu phí bắt buộc trực tiếp tại văn phòng & đối soát giao dịch trực tuyến."""
    periods = BillingPeriod.query.order_by(BillingPeriod.year.desc(), BillingPeriod.month.desc()).all()

    # Tra cứu công nợ trực tiếp theo kỳ & số căn hộ (Luồng 1)
    lookup_period_id = request.args.get("lookup_period_id", type=int) or (periods[0].id if periods else None)
    lookup_apt = (request.args.get("lookup_apt") or "").strip().upper()
    looked_up_invoice = None
    lookup_error = None

    if lookup_apt and lookup_period_id:
        inv = (
            Invoice.query.options(
                selectinload(Invoice.billing_period),
                selectinload(Invoice.household).selectinload(Household.apartment),
                selectinload(Invoice.household).selectinload(Household.residents),
                selectinload(Invoice.items),
                selectinload(Invoice.allocations).selectinload(PaymentAllocation.payment),
            )
            .join(Household, Invoice.household_id == Household.id)
            .join(Apartment, Household.apartment_id == Apartment.id)
            .filter(
                Invoice.billing_period_id == lookup_period_id,
                (func.upper(Apartment.apartment_number) == lookup_apt)
                | (func.upper(Household.household_code) == lookup_apt),
            )
            .first()
        )
        if inv is None:
            lookup_error = f"Không tìm thấy phiếu phải thu của căn hộ / hộ '{lookup_apt}' trong kỳ đã chọn."
        elif inv.remaining_debt <= 0:
            lookup_error = f"Căn hộ {inv.household.apartment.apartment_number} đã hoàn thành nghĩa vụ nộp phí của kỳ {inv.billing_period.display_name}."
        else:
            looked_up_invoice = inv

    # Xử lý ghi nhận thu trực tiếp (POST)
    if request.method == "POST":
        inv_id = request.form.get("invoice_id", type=int)
        raw_amount = (request.form.get("amount") or "").strip().replace(".", "").replace(",", "")
        method = (request.form.get("payment_method") or METHOD_CASH).strip()
        col_date = parse_date_vn(request.form.get("payment_date") or "")
        notes = (request.form.get("notes") or "").strip()

        inv = db.session.get(Invoice, inv_id) if inv_id else None
        if not inv:
            flash("Không tìm thấy phiếu phải thu để ghi nhận.", "danger")
            return redirect(url_for("payments.reconcile_mandatory"))
        if not col_date or col_date > today_vn():
            flash("Ngày thu phải hợp lệ và không sau ngày hiện tại.", "danger")
            return redirect(
                url_for(
                    "payments.reconcile_mandatory",
                    lookup_period_id=inv.billing_period_id,
                    lookup_apt=inv.household.apartment.apartment_number,
                )
            )
        if len(notes) > 255:
            flash("Ghi chú tối đa 255 ký tự.", "danger")
            return redirect(
                url_for(
                    "payments.reconcile_mandatory",
                    lookup_period_id=inv.billing_period_id,
                    lookup_apt=inv.household.apartment.apartment_number,
                )
            )
        try:
            amount = int(raw_amount)
        except ValueError:
            flash("Vui lòng nhập Số tiền thu là số nguyên dương hợp lệ.", "danger")
            return redirect(
                url_for(
                    "payments.reconcile_mandatory",
                    lookup_period_id=inv.billing_period_id,
                    lookup_apt=inv.household.apartment.apartment_number,
                )
            )
        try:
            pay = create_mandatory_payment(
                household_id=inv.household_id,
                allocations=[(inv.id, amount)],
                payment_method=method if method in (METHOD_CASH, METHOD_BANK_TRANSFER) else METHOD_CASH,
                submitted_by=g.current_user.id,
                channel=CHANNEL_DIRECT,
                payment_date=col_date,
                notes=notes or None,
                confirmed_by=g.current_user.id,
                commit=True,
            )
            flash(
                f"Ghi nhận thu phí thành công! Mã biên lai: {pay.receipt_code}.",
                "success",
            )
            return redirect(url_for("payments.receipt", payment_id=pay.id))
        except ValueError as exc:
            db.session.rollback()
            flash(str(exc), "danger")
            return redirect(
                url_for(
                    "payments.reconcile_mandatory",
                    lookup_period_id=inv.billing_period_id,
                    lookup_apt=inv.household.apartment.apartment_number,
                )
            )
        except IntegrityError:
            db.session.rollback()
            flash("Không thể ghi nhận thu phí do xung đột dữ liệu hoặc vượt quá công nợ còn lại. Vui lòng thử lại.", "danger")
            return redirect(
                url_for(
                    "payments.reconcile_mandatory",
                    lookup_period_id=inv.billing_period_id,
                    lookup_apt=inv.household.apartment.apartment_number,
                )
            )

    # Luồng 2: Danh sách giao dịch trực tuyến chờ đối soát
    filter_status = (request.args.get("status") or PAYMENT_PENDING).strip()
    filter_apt = (request.args.get("apt") or "").strip().upper()
    filter_period_id = request.args.get("period_id", type=int)
    pq = (
        Payment.query.options(
            selectinload(Payment.household).selectinload(Household.apartment),
            selectinload(Payment.household).selectinload(Household.residents),
            selectinload(Payment.allocations)
            .selectinload(PaymentAllocation.invoice)
            .selectinload(Invoice.billing_period),
            selectinload(Payment.allocations)
            .selectinload(PaymentAllocation.invoice)
            .selectinload(Invoice.items),
            selectinload(Payment.allocations)
            .selectinload(PaymentAllocation.invoice)
            .selectinload(Invoice.allocations)
            .selectinload(PaymentAllocation.payment),
        )
        .join(Household, Payment.household_id == Household.id)
        .join(Apartment, Household.apartment_id == Apartment.id)
        .filter(Payment.payment_type == PAYMENT_MANDATORY)
    )
    if filter_status != "ALL":
        pq = pq.filter(Payment.status == filter_status)
    if filter_apt:
        pq = pq.filter(func.upper(Apartment.apartment_number).like(f"%{filter_apt}%"))
    if filter_period_id:
        pq = pq.filter(
            Payment.allocations.any(
                PaymentAllocation.invoice.has(Invoice.billing_period_id == filter_period_id)
            )
        )

    if filter_status == PAYMENT_PENDING:
        payments_list = pq.order_by(Payment.created_at.asc()).all()
    else:
        payments_list = pq.order_by(Payment.created_at.desc()).limit(60).all()

    pending_row = (
        db.session.query(func.count(Payment.id), func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.payment_type == PAYMENT_MANDATORY, Payment.status == PAYMENT_PENDING)
        .first()
    )
    pending_queue_count = int(pending_row[0] or 0) if pending_row else 0
    pending_queue_amount = int(pending_row[1] or 0) if pending_row else 0

    return render_template(
        "payments/reconcile_mandatory.html",
        periods=periods,
        lookup_period_id=lookup_period_id,
        lookup_apt=lookup_apt,
        looked_up_invoice=looked_up_invoice,
        lookup_error=lookup_error,
        payments=payments_list,
        filter_status=filter_status,
        filter_apt=filter_apt,
        filter_period_id=filter_period_id,
        pending_queue_count=pending_queue_count,
        pending_queue_amount=pending_queue_amount,
        today_iso=today_vn().isoformat(),
    )


@payments_bp.route("/reconcile/mandatory/<int:payment_id>/approve", methods=["POST"])
@bqt_required
def approve_mandatory(payment_id: int):
    """Phê duyệt giao dịch thanh toán phí bắt buộc trực tuyến (PENDING -> CONFIRMED)."""
    pay = db.get_or_404(Payment, payment_id)
    if pay.payment_type != PAYMENT_MANDATORY or pay.status != PAYMENT_PENDING:
        flash("Giao dịch đã được xử lý trước đó.", "warning")
        return redirect(url_for("payments.reconcile_mandatory"))

    # Kiểm tra từng phân bổ không vượt quá công nợ còn lại
    for alloc in pay.allocations:
        if alloc.allocated_amount > alloc.invoice.remaining_debt:
            flash(
                f"Cảnh báo: Số tiền phân bổ ({format_vnd(alloc.allocated_amount)} VNĐ) vượt quá công nợ còn lại "
                f"({format_vnd(alloc.invoice.remaining_debt)} VNĐ) của kỳ {alloc.invoice.billing_period.display_name}.",
                "danger",
            )
            return redirect(url_for("payments.reconcile_mandatory"))

    approved_rc = None
    for _attempt in range(3):
        try:
            rc = generate_sequence_code("BL", Payment, "receipt_code", sep="-", digits=4)
            pay.status = PAYMENT_CONFIRMED
            pay.receipt_code = rc
            pay.confirmed_by = g.current_user.id
            pay.confirmed_at = utc_now()
            db.session.commit()
            approved_rc = rc
            break
        except IntegrityError:
            db.session.rollback()
            pay = db.session.get(Payment, payment_id)
            if pay is None or pay.status != PAYMENT_PENDING:
                flash("Giao dịch đã được xử lý trước đó.", "warning")
                return redirect(url_for("payments.reconcile_mandatory"))
            for alloc in pay.allocations:
                if alloc.allocated_amount > alloc.invoice.remaining_debt:
                    flash(
                        f"Cảnh báo: Số tiền phân bổ ({format_vnd(alloc.allocated_amount)} VNĐ) vượt quá công nợ còn lại "
                        f"({format_vnd(alloc.invoice.remaining_debt)} VNĐ) của kỳ {alloc.invoice.billing_period.display_name}.",
                        "danger",
                    )
                    return redirect(url_for("payments.reconcile_mandatory"))

    if approved_rc:
        flash(f"Đã xác nhận giao dịch {pay.transaction_code} và sinh biên lai {approved_rc}.", "success")
    else:
        flash("Không thể xác nhận giao dịch do vi phạm ràng buộc công nợ hoặc xung đột đồng thời. Vui lòng thử lại.", "danger")
    return redirect(url_for("payments.reconcile_mandatory"))


@payments_bp.route("/reconcile/mandatory/<int:payment_id>/reject", methods=["POST"])
@bqt_required
def reject_mandatory(payment_id: int):
    """Từ chối giao dịch thanh toán phí bắt buộc trực tuyến kèm lý do bắt buộc."""
    pay = db.get_or_404(Payment, payment_id)
    if pay.payment_type != PAYMENT_MANDATORY or pay.status != PAYMENT_PENDING:
        flash("Giao dịch đã được xử lý trước đó.", "warning")
        return redirect(url_for("payments.reconcile_mandatory"))

    reason = (request.form.get("rejection_reason") or "").strip()
    if not reason or len(reason) > 255:
        flash("Vui lòng nhập Lý do từ chối (tối đa 255 ký tự).", "danger")
        return redirect(url_for("payments.reconcile_mandatory"))

    pay.status = PAYMENT_REJECTED
    pay.rejection_reason = reason
    pay.confirmed_by = g.current_user.id
    pay.confirmed_at = utc_now()
    db.session.commit()
    flash(f"Đã từ chối giao dịch {pay.transaction_code} và lưu lý do phản hồi cho cư dân.", "info")
    return redirect(url_for("payments.reconcile_mandatory"))


@payments_bp.route("/reconcile/voluntary", methods=["GET", "POST"])
@bqt_required
def reconcile_voluntary():
    """BQT ghi nhận đóng góp tự nguyện trực tiếp tại văn phòng & đối soát đóng góp trực tuyến."""
    all_funds = FeeType.query.filter_by(fee_group=FEE_GROUP_VOLUNTARY).order_by(FeeType.id.desc()).all()
    open_funds = [f for f in all_funds if f.is_effective_open]

    if request.method == "POST":
        fee_id = request.form.get("fee_type_id", type=int)
        apt_num = (request.form.get("apartment_number") or "").strip().upper()
        raw_amount = (request.form.get("amount") or "").strip().replace(".", "").replace(",", "")
        method = (request.form.get("payment_method") or METHOD_CASH).strip()
        col_date = parse_date_vn(request.form.get("payment_date") or "")
        notes = (request.form.get("notes") or "").strip()

        fund = db.session.get(FeeType, fee_id) if fee_id else None
        if not fund or fund.fee_group != FEE_GROUP_VOLUNTARY or not fund.is_effective_open:
            flash("Khoản đóng góp đã đóng, đã hết hạn tiếp nhận hoặc không hợp lệ.", "danger")
            return redirect(url_for("payments.reconcile_voluntary"))

        if len(notes) > 255:
            flash("Ghi chú tối đa 255 ký tự.", "danger")
            return redirect(url_for("payments.reconcile_voluntary"))

        apt = Apartment.query.filter(
            func.upper(Apartment.apartment_number) == apt_num,
            Apartment.is_deleted.is_(False),
        ).first()
        if not apt or apt.active_household is None:
            flash(f"Không tìm thấy hộ gia đình đang cư trú tại căn hộ '{apt_num}'.", "danger")
            return redirect(url_for("payments.reconcile_voluntary"))

        try:
            amount = int(raw_amount)
            if amount < 1000:
                raise ValueError()
        except ValueError:
            flash("Số tiền đóng góp tối thiểu là 1.000 VNĐ.", "danger")
            return redirect(url_for("payments.reconcile_voluntary"))

        if not col_date or col_date > today_vn():
            flash("Ngày thu không hợp lệ hoặc sau ngày hiện tại.", "danger")
            return redirect(url_for("payments.reconcile_voluntary"))

        ref_dt = datetime(col_date.year, col_date.month, col_date.day)
        saved_pay = None
        for _attempt in range(3):
            tx_code = generate_sequence_code("GDDG", Payment, "transaction_code", sep="-", digits=4, dt=ref_dt)
            rc_code = generate_sequence_code("BLDG", Payment, "receipt_code", sep="-", digits=4, dt=ref_dt)
            pay = Payment(
                transaction_code=tx_code,
                receipt_code=rc_code,
                household_id=apt.active_household.id,
                payment_type=PAYMENT_VOLUNTARY,
                channel=CHANNEL_DIRECT,
                fee_type_id=fund.id,
                amount=amount,
                payment_method=method if method in (METHOD_CASH, METHOD_BANK_TRANSFER) else METHOD_CASH,
                payment_date=col_date,
                notes=notes or None,
                status=PAYMENT_CONFIRMED,
                submitted_by=g.current_user.id,
                confirmed_by=g.current_user.id,
                confirmed_at=utc_now(),
            )
            db.session.add(pay)
            try:
                db.session.commit()
                saved_pay = pay
                break
            except IntegrityError:
                db.session.rollback()
        if saved_pay is None:
            flash("Không thể ghi nhận đóng góp do xung đột dữ liệu đồng thời. Vui lòng thử lại.", "danger")
            return redirect(url_for("payments.reconcile_voluntary"))
        flash(f"Đã ghi nhận đóng góp thành công! Mã biên lai: {saved_pay.receipt_code}.", "success")
        return redirect(url_for("payments.receipt", payment_id=saved_pay.id))

    filter_status = (request.args.get("status") or PAYMENT_PENDING).strip()
    filter_fund = request.args.get("fee_type_id", type=int)
    filter_apt = (request.args.get("apt") or "").strip().upper()

    pq = (
        Payment.query.options(
            selectinload(Payment.household).selectinload(Household.apartment),
            selectinload(Payment.household).selectinload(Household.residents),
            selectinload(Payment.fee_type),
        )
        .join(Household, Payment.household_id == Household.id)
        .join(Apartment, Household.apartment_id == Apartment.id)
        .filter(Payment.payment_type == PAYMENT_VOLUNTARY)
    )
    if filter_status != "ALL":
        pq = pq.filter(Payment.status == filter_status)
    if filter_fund:
        pq = pq.filter(Payment.fee_type_id == filter_fund)
    if filter_apt:
        pq = pq.filter(func.upper(Apartment.apartment_number).like(f"%{filter_apt}%"))

    if filter_status == PAYMENT_PENDING:
        payments_list = pq.order_by(Payment.created_at.asc()).all()
    else:
        payments_list = pq.order_by(Payment.created_at.desc()).limit(60).all()

    pending_row = (
        db.session.query(func.count(Payment.id), func.coalesce(func.sum(Payment.amount), 0))
        .filter(Payment.payment_type == PAYMENT_VOLUNTARY, Payment.status == PAYMENT_PENDING)
        .first()
    )
    pending_queue_count = int(pending_row[0] or 0) if pending_row else 0
    pending_queue_amount = int(pending_row[1] or 0) if pending_row else 0

    return render_template(
        "payments/reconcile_voluntary.html",
        all_funds=all_funds,
        open_funds=open_funds,
        payments=payments_list,
        filter_status=filter_status,
        filter_fund=filter_fund,
        filter_apt=filter_apt,
        pending_queue_count=pending_queue_count,
        pending_queue_amount=pending_queue_amount,
        today_iso=today_vn().isoformat(),
    )


@payments_bp.route("/reconcile/voluntary/<int:payment_id>/approve", methods=["POST"])
@bqt_required
def approve_voluntary(payment_id: int):
    """Phê duyệt giao dịch đóng góp tự nguyện trực tuyến."""
    pay = db.get_or_404(Payment, payment_id)
    if pay.payment_type != PAYMENT_VOLUNTARY or pay.status != PAYMENT_PENDING:
        flash("Giao dịch đã được xử lý trước đó.", "warning")
        return redirect(url_for("payments.reconcile_voluntary"))

    approved_rc = None
    for _attempt in range(3):
        try:
            rc = generate_sequence_code("BLDG", Payment, "receipt_code", sep="-", digits=4)
            pay.status = PAYMENT_CONFIRMED
            pay.receipt_code = rc
            pay.confirmed_by = g.current_user.id
            pay.confirmed_at = utc_now()
            db.session.commit()
            approved_rc = rc
            break
        except IntegrityError:
            db.session.rollback()
            pay = db.session.get(Payment, payment_id)
            if pay is None or pay.status != PAYMENT_PENDING:
                flash("Giao dịch đã được xử lý trước đó.", "warning")
                return redirect(url_for("payments.reconcile_voluntary"))
    if approved_rc:
        flash(f"Đã xác nhận đóng góp {pay.transaction_code} và sinh biên lai {approved_rc}.", "success")
    else:
        flash("Không thể xác nhận đóng góp do xung đột dữ liệu đồng thời. Vui lòng thử lại.", "danger")
    return redirect(url_for("payments.reconcile_voluntary"))


@payments_bp.route("/reconcile/voluntary/<int:payment_id>/reject", methods=["POST"])
@bqt_required
def reject_voluntary(payment_id: int):
    """Từ chối giao dịch đóng góp tự nguyện trực tuyến kèm lý do bắt buộc."""
    pay = db.get_or_404(Payment, payment_id)
    if pay.payment_type != PAYMENT_VOLUNTARY or pay.status != PAYMENT_PENDING:
        flash("Giao dịch đã được xử lý trước đó.", "warning")
        return redirect(url_for("payments.reconcile_voluntary"))

    reason = (request.form.get("rejection_reason") or "").strip()
    if not reason or len(reason) > 255:
        flash("Vui lòng nhập Lý do từ chối (tối đa 255 ký tự).", "danger")
        return redirect(url_for("payments.reconcile_voluntary"))

    pay.status = PAYMENT_REJECTED
    pay.rejection_reason = reason
    pay.confirmed_by = g.current_user.id
    pay.confirmed_at = utc_now()
    db.session.commit()
    flash(f"Đã từ chối giao dịch đóng góp {pay.transaction_code}.", "info")
    return redirect(url_for("payments.reconcile_voluntary"))
