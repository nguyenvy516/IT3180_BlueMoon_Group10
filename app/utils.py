"""Tiện ích dùng chung toàn hệ thống BlueMoon v1.0.

Gồm định dạng chuẩn Việt Nam (tiền tệ VNĐ, diện tích m², ngày DD/MM/YYYY),
kiểm tra hợp lệ đầu vào theo SRS, CSRF helper, sinh mã giao dịch/biên lai,
đồng bộ Single Source of Truth, tạo URL VietQR và kết xuất Excel bằng openpyxl.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from io import BytesIO
import os
import re
import secrets
from urllib.parse import quote
import uuid

from flask import current_app, jsonify, request, session
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from sqlalchemy.exc import IntegrityError
from werkzeug.utils import secure_filename

# Múi giờ chuẩn Việt Nam (UTC+7)
VN_TZ = timezone(timedelta(hours=7))


def now_vn() -> datetime:
    """Trả về datetime hiện tại theo múi giờ Việt Nam (UTC+7)."""
    return datetime.now(VN_TZ)


def today_vn() -> date:
    """Trả về ngày hiện tại theo múi giờ Việt Nam (UTC+7)."""
    return now_vn().date()


def to_vn_datetime(dt: datetime | None) -> datetime | None:
    """Quy đổi datetime (naive UTC hoặc aware) sang múi giờ Việt Nam (UTC+7)."""
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(VN_TZ)

from app.models import (
    CHANNEL_DIRECT,
    CHANNEL_ONLINE,
    Invoice,
    PAYMENT_CONFIRMED,
    PAYMENT_MANDATORY,
    PAYMENT_PENDING,
    Payment,
    PaymentAllocation,
    STATUS_BADGE_CLASSES,
    STATUS_LABELS,
    db,
    utc_now,
)

# Regex kiểm tra dữ liệu chuẩn SRS
RE_CCCD = re.compile(r"^\d{12}$")
RE_PHONE = re.compile(r"^0\d{9}$")
RE_EMAIL = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")
RE_USERNAME = re.compile(r"^[A-Za-z0-9_]{4,50}$")
RE_BANK_REF = re.compile(r"^[A-Za-z0-9\-]{4,50}$")


# ==============================================================================
# ĐỊNH DẠNG HIỂN THỊ & JINJA2 FILTERS (SRS MỤC 4.2)
# ==============================================================================


def format_vnd(amount) -> str:
    """Định dạng số nguyên tiền tệ VNĐ phân tách hàng nghìn bằng dấu chấm (vd: 1.453.500)."""
    if amount is None:
        return "0"
    try:
        val = int(round(float(amount)))
    except (TypeError, ValueError):
        return "0"
    return f"{val:,}".replace(",", ".")


def format_area(area) -> str:
    """Định dạng diện tích m² làm tròn 1 chữ số thập phân dùng dấu phẩy (vd: 85,5)."""
    if area is None:
        return "0,0"
    try:
        val = float(Decimal(str(area)))
    except (TypeError, ValueError):
        return "0,0"
    return f"{val:.1f}".replace(".", ",")


def format_percent(ratio) -> str:
    """Định dạng phần trăm 1 chữ số thập phân kèm ký hiệu % (vd: 80,0%)."""
    if ratio is None:
        return "0,0%"
    try:
        val = float(ratio)
    except (TypeError, ValueError):
        return "0,0%"
    return f"{val:.1f}%".replace(".", ",")


def format_date_vn(d) -> str:
    """Định dạng ngày theo chuẩn DD/MM/YYYY."""
    if not d:
        return ""
    if isinstance(d, datetime):
        return d.strftime("%d/%m/%Y")
    if isinstance(d, date):
        return d.strftime("%d/%m/%Y")
    return str(d)


def format_datetime_vn(dt) -> str:
    """Định dạng ngày giờ theo chuẩn DD/MM/YYYY HH:mm (tự động quy đổi UTC -> giờ Việt Nam UTC+7)."""
    if not dt:
        return ""
    if isinstance(dt, datetime):
        vn_dt = to_vn_datetime(dt)
        return vn_dt.strftime("%d/%m/%Y %H:%M")
    if isinstance(dt, date):
        return dt.strftime("%d/%m/%Y 00:00")
    return str(dt)


def format_period_vn(period_code: str) -> str:
    """Chuyển mã kỳ 'YYYY-MM' sang hiển thị 'MM/YYYY'."""
    if not period_code:
        return ""
    if "-" in period_code and len(period_code) == 7:
        yyyy, mm = period_code.split("-", 1)
        return f"{mm}/{yyyy}"
    return period_code


def get_status_label(code: str) -> str:
    """Dịch mã trạng thái tiếng Anh sang nhãn tiếng Việt chuẩn SRS."""
    if not code:
        return ""
    return STATUS_LABELS.get(code, code)


def get_status_badge_class(code: str) -> str:
    """Trả về class Soft Badge Bootstrap 5.3 tương ứng với mã trạng thái."""
    if not code:
        return "bg-secondary-subtle text-secondary-emphasis"
    return STATUS_BADGE_CLASSES.get(
        code, "bg-secondary-subtle text-secondary-emphasis"
    )


# ==============================================================================
# KIỂM TRA HỢP LỆ DỮ LIỆU ĐẦU VÀO (VALIDATORS)
# ==============================================================================


def validate_cccd(value: str) -> tuple[bool, str | None]:
    """Kiểm tra Số CCCD gồm đúng 12 chữ số (UC02, UC05, UC07, UC09)."""
    v = (value or "").strip()
    if not RE_CCCD.match(v):
        return False, "Số CCCD phải gồm đúng 12 chữ số."
    return True, None


def validate_phone(value: str) -> tuple[bool, str | None]:
    """Kiểm tra Số điện thoại đúng 10 chữ số liền nhau, bắt đầu bằng 0."""
    v = (value or "").strip()
    if not RE_PHONE.match(v):
        return False, "Số điện thoại phải gồm đúng 10 chữ số và bắt đầu bằng số 0."
    return True, None


def validate_email(value: str) -> tuple[bool, str | None]:
    """Kiểm tra Email đúng định dạng và tối đa 100 ký tự."""
    v = (value or "").strip()
    if not v or len(v) > 100 or not RE_EMAIL.match(v):
        return False, "Email không đúng định dạng hoặc vượt quá 100 ký tự."
    return True, None


def validate_username(value: str) -> tuple[bool, str | None]:
    """Kiểm tra Tên đăng nhập 4–50 ký tự, chỉ gồm chữ không dấu, số và dấu gạch dưới."""
    v = (value or "").strip()
    if not RE_USERNAME.match(v):
        return (
            False,
            "Tên đăng nhập dài 4–50 ký tự, chỉ gồm chữ cái không dấu, số và dấu '_'.",
        )
    return True, None


def validate_password_strength(value: str) -> tuple[bool, str | None]:
    """Kiểm tra mật khẩu >= 8 ký tự, có ít nhất 1 chữ cái và 1 chữ số, không khoảng trắng."""
    if not value or len(value) < 8:
        return False, "Mật khẩu phải có tối thiểu 8 ký tự."
    if any(ch.isspace() for ch in value):
        return False, "Mật khẩu không được chứa khoảng trắng."
    has_alpha = any(ch.isalpha() for ch in value)
    has_digit = any(ch.isdigit() for ch in value)
    if not (has_alpha and has_digit):
        return False, "Mật khẩu phải có ít nhất 1 chữ cái và 1 chữ số."
    return True, None


def validate_bank_ref_code(value: str) -> tuple[bool, str | None]:
    """Kiểm tra Mã giao dịch ngân hàng 4–50 ký tự, chỉ gồm chữ không dấu, số và '-'."""
    v = (value or "").strip()
    if not RE_BANK_REF.match(v):
        return (
            False,
            "Mã giao dịch ngân hàng dài 4–50 ký tự, chỉ gồm chữ cái không dấu, số và dấu '-'.",
        )
    return True, None


def validate_full_name(value: str) -> tuple[bool, str | None]:
    """Kiểm tra Họ và tên (2–100 ký tự, chỉ gồm chữ cái tiếng Việt/Latin và khoảng trắng)."""
    cleaned = " ".join((value or "").strip().split())
    if len(cleaned) < 2 or len(cleaned) > 100:
        return False, "Họ và tên phải có độ dài từ 2 đến 100 ký tự."
    if not all(ch.isalpha() or ch == " " for ch in cleaned):
        return False, "Họ và tên chỉ được chứa chữ cái và khoảng trắng, không chứa số hay ký tự đặc biệt."
    return True, None


def parse_date_vn(value: str) -> date | None:
    """Phân tích chuỗi ngày DD/MM/YYYY hoặc YYYY-MM-DD (input type=date) thành date."""
    v = (value or "").strip()
    if not v:
        return None
    for fmt in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            continue
    return None


def validate_and_save_upload(file_storage, subdir: str = "proofs") -> tuple[str | None, str | None]:
    """Kiểm tra định dạng (JPG/JPEG/PNG/PDF) và dung lượng <= MAX_UPLOAD_MB trước khi lưu.

    Trả về (relative_path, error_message).
    """
    if not file_storage or not file_storage.filename:
        return None, None

    filename = secure_filename(file_storage.filename)
    if "." not in filename:
        return None, "Tệp minh chứng không có phần mở rộng hợp lệ."

    ext = filename.rsplit(".", 1)[1].lower()
    allowed = current_app.config.get(
        "ALLOWED_UPLOAD_EXTENSIONS", {"jpg", "jpeg", "png", "pdf"}
    )
    if ext not in allowed:
        return None, "Chỉ chấp nhận tệp định dạng JPG, JPEG, PNG hoặc PDF."

    file_storage.stream.seek(0, os.SEEK_END)
    size_bytes = file_storage.stream.tell()
    file_storage.stream.seek(0)

    max_bytes = current_app.config.get("MAX_CONTENT_LENGTH", 5 * 1024 * 1024)
    if size_bytes > max_bytes:
        max_mb = current_app.config.get("MAX_UPLOAD_MB", 5)
        return None, f"Dung lượng tệp vượt quá giới hạn tối đa {max_mb} MB."

    # Kiểm tra chữ ký nhị phân (Magic Bytes) chống giả mạo đuôi tệp
    header = file_storage.stream.read(16)
    file_storage.stream.seek(0)
    valid_magic = (
        (ext in ("jpg", "jpeg") and header.startswith(b"\xff\xd8\xff"))
        or (ext == "png" and header.startswith(b"\x89PNG\r\n\x1a\n"))
        or (ext == "pdf" and header.startswith(b"%PDF-"))
    )
    if not valid_magic:
        return None, "Nội dung tệp không khớp định dạng JPG, PNG hoặc PDF hợp lệ."

    upload_root = current_app.config["UPLOAD_FOLDER"]
    target_dir = os.path.join(upload_root, subdir)
    os.makedirs(target_dir, exist_ok=True)

    unique_name = f"{now_vn().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}.{ext}"
    full_path = os.path.join(target_dir, unique_name)
    file_storage.save(full_path)

    return f"{subdir}/{unique_name}", None


# ==============================================================================
# CSRF HELPER (FLASK SESSION THUẦN)
# ==============================================================================


def generate_csrf_token() -> str:
    """Sinh và lưu CSRF token ngẫu nhiên trong Flask session."""
    token = session.get("_csrf_token")
    if not token:
        token = secrets.token_urlsafe(32)
        session["_csrf_token"] = token
    return token


def validate_csrf_token() -> bool:
    """Xác thực CSRF token gửi từ form field 'csrf_token' hoặc header 'X-CSRFToken'."""
    session_token = session.get("_csrf_token")
    submitted_token = (
        request.form.get("csrf_token")
        or request.headers.get("X-CSRFToken")
        or (request.get_json(silent=True) or {}).get("csrf_token")
    )
    if not session_token or not submitted_token:
        return False
    return secrets.compare_digest(str(session_token), str(submitted_token))


# ==============================================================================
# NGHIỆP VỤ DÙNG CHUNG: SINH MÃ, SINGLE SOURCE OF TRUTH, VIETQR, API, EXCEL
# ==============================================================================


def generate_sequence_code(
    prefix: str,
    model_cls,
    column_name: str,
    sep: str = "-",
    digits: int = 4,
    dt: datetime | None = None,
) -> str:
    """Sinh mã định danh duy nhất theo tháng giờ Việt Nam (vd: GD-202611-0001, BL-202611-0001, TB202611_001)."""
    now = dt or now_vn()
    ym = now.strftime("%Y%m")
    base = f"{prefix}{ym}{sep}" if sep == "_" else f"{prefix}{sep}{ym}{sep}"
    col = getattr(model_cls, column_name)
    latest = (
        model_cls.query.filter(col.like(f"{base}%"))
        .order_by(col.desc())
        .first()
    )
    next_num = 1
    if latest is not None:
        raw = getattr(latest, column_name) or ""
        tail = raw[len(base) :]
        if tail.isdigit():
            next_num = int(tail) + 1
    return f"{base}{next_num:0{digits}d}"


def sync_contact_info(
    user=None,
    resident=None,
    household=None,
    phone: str | None = None,
    email: str | None = None,
    full_name: str | None = None,
) -> None:
    """Đồng bộ Họ tên, Số điện thoại & Email theo nguyên tắc Single Source of Truth (UC03, UC05, UC07)."""
    if full_name is not None:
        clean_name = " ".join(full_name.strip().split())
        if clean_name:
            if resident is not None:
                resident.full_name = clean_name
            if user is not None:
                user.full_name = clean_name

    if phone is not None:
        clean_phone = phone.strip()
        if user is not None:
            user.phone = clean_phone
        if resident is not None:
            resident.phone = clean_phone
        if household is not None and (resident is None or resident.is_head):
            household.contact_phone = clean_phone

    if email is not None:
        clean_email = email.strip()
        if user is not None:
            user.email = clean_email
        if resident is not None:
            resident.email = clean_email
        if household is not None and (resident is None or resident.is_head):
            household.contact_email = clean_email


def create_mandatory_payment(
    household_id: int,
    allocations: list[tuple[int, int]] | dict[int, int],
    payment_method: str,
    submitted_by: int,
    channel: str = CHANNEL_ONLINE,
    payment_date: date | None = None,
    bank_ref_code: str | None = None,
    transfer_time: datetime | None = None,
    proof_file: str | None = None,
    notes: str | None = None,
    confirmed_by: int | None = None,
    commit: bool = True,
) -> Payment:
    """Khởi tạo giao dịch thanh toán phí bắt buộc đa kỳ chuẩn ACID cho UC16 & UC18.

    Kiểm tra chặt chẽ:
    - Tổng `allocated_amount` bằng đúng `payment.amount` (> 0).
    - Mỗi hóa đơn thuộc đúng `household_id`.
    - Số tiền phân bổ không vượt quá `invoice.available_debt` (nộp trực tuyến)
      hoặc `invoice.remaining_debt` (thu trực tiếp tại văn phòng BQT).
    """
    pairs = (
        list(allocations.items())
        if isinstance(allocations, dict)
        else list(allocations)
    )
    if not pairs:
        raise ValueError("Phải chọn ít nhất một kỳ hóa đơn phí bắt buộc để thanh toán.")

    seen_invoice_ids: set[int] = set()
    validated_items: list[tuple[Invoice, int]] = []
    total_payment_amount = 0

    for raw_inv_id, raw_amt in pairs:
        inv_id = int(raw_inv_id)
        alloc_amt = int(raw_amt)
        if inv_id in seen_invoice_ids:
            raise ValueError(f"Hóa đơn #{inv_id} bị chọn trùng lặp trong cùng giao dịch.")
        if alloc_amt <= 0:
            raise ValueError("Số tiền phân bổ cho từng kỳ phải là số nguyên dương.")

        invoice = db.session.get(Invoice, inv_id)
        if invoice is None or invoice.household_id != int(household_id):
            raise ValueError("Hóa đơn không tồn tại hoặc không thuộc hộ gia đình này.")

        max_allowed = (
            invoice.available_debt
            if channel == CHANNEL_ONLINE
            else invoice.remaining_debt
        )
        if alloc_amt > max_allowed:
            raise ValueError(
                f"Số tiền phân bổ ({format_vnd(alloc_amt)} VNĐ) vượt quá dư nợ cho phép "
                f"({format_vnd(max_allowed)} VNĐ) của kỳ {invoice.billing_period.display_name}."
            )

        seen_invoice_ids.add(inv_id)
        validated_items.append((invoice, alloc_amt))
        total_payment_amount += alloc_amt

    max_total_cap = sum(
        (inv.available_debt if channel == CHANNEL_ONLINE else inv.remaining_debt)
        for inv, _ in validated_items
    )
    if max_total_cap >= 1000 and total_payment_amount < 1000:
        raise ValueError("Số tiền thanh toán tối thiểu là 1.000 VNĐ.")

    now = utc_now()
    eff_date = payment_date or today_vn()
    ref_dt = datetime(eff_date.year, eff_date.month, eff_date.day)
    is_direct = channel == CHANNEL_DIRECT
    status = PAYMENT_CONFIRMED if is_direct else PAYMENT_PENDING

    last_err = None
    for _attempt in range(3):
        tx_code = generate_sequence_code(
            "GD", Payment, "transaction_code", sep="-", digits=4, dt=ref_dt
        )
        receipt_code = (
            generate_sequence_code(
                "BL", Payment, "receipt_code", sep="-", digits=4, dt=ref_dt
            )
            if is_direct
            else None
        )
        try:
            payment = Payment(
                transaction_code=tx_code,
                receipt_code=receipt_code,
                household_id=int(household_id),
                payment_type=PAYMENT_MANDATORY,
                channel=channel,
                fee_type_id=None,
                amount=total_payment_amount,
                payment_method=payment_method,
                bank_ref_code=(bank_ref_code.strip() if bank_ref_code else None),
                transfer_time=transfer_time,
                payment_date=eff_date,
                proof_file=proof_file,
                notes=notes,
                status=status,
                submitted_by=int(submitted_by),
                confirmed_by=int(confirmed_by or submitted_by) if is_direct else None,
                confirmed_at=now if is_direct else None,
            )
            db.session.add(payment)
            db.session.flush()

            for invoice, alloc_amt in validated_items:
                db.session.add(
                    PaymentAllocation(
                        payment=payment,
                        invoice=invoice,
                        allocated_amount=alloc_amt,
                    )
                )
            db.session.flush()

            if commit:
                db.session.commit()
            return payment
        except IntegrityError as exc:
            last_err = exc
            db.session.rollback()
            continue
        except Exception:
            if commit:
                db.session.rollback()
            raise
    raise last_err


def build_vietqr_url(
    amount: int,
    add_info: str,
    bank_id: str | None = None,
    account_no: str | None = None,
    account_name: str | None = None,
    template: str = "compact2",
) -> str:
    """Sinh đường dẫn ảnh mã VietQR động từ cấu hình tài khoản ngân hàng BQT (UC16, UC17)."""
    b_id = bank_id or current_app.config.get("BQT_BANK_ID", "TCB")
    acc_no = account_no or current_app.config.get("BQT_ACCOUNT_NO", "190388889999")
    acc_name = account_name or current_app.config.get(
        "BQT_ACCOUNT_NAME", "BAN QUAN TRI CHUNG CU BLUEMOON"
    )
    safe_amount = max(0, int(amount or 0))
    return (
        f"https://img.vietqr.io/image/{quote(b_id)}-{quote(acc_no)}-{quote(template)}.png"
        f"?amount={safe_amount}&addInfo={quote(add_info or '')}&accountName={quote(acc_name)}"
    )


def api_success(data=None, message: str = "Thành công", status_code: int = 200):
    """Chuẩn phản hồi JSON thành công cho các endpoint AJAX."""
    return (
        jsonify({"success": True, "message": message, "data": data}),
        status_code,
    )


def api_error(message: str, status_code: int = 400, errors: dict | None = None):
    """Chuẩn phản hồi JSON lỗi thống nhất toàn hệ thống."""
    return (
        jsonify(
            {
                "success": False,
                "message": message,
                "errors": errors or {},
            }
        ),
        status_code,
    )


def create_styled_workbook(
    title: str,
    headers: list[str],
    rows: list[list],
    col_alignments: list[str] | None = None,
) -> BytesIO:
    """Tạo tệp Excel (.xlsx) chuẩn mẫu BlueMoon bằng openpyxl, trả về BytesIO."""
    wb = Workbook()
    ws = wb.active
    ws.title = "BaoCao"

    total_cols = max(1, len(headers))
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=total_cols)
    title_cell = ws.cell(row=1, column=1, value=title)
    title_cell.font = Font(name="Arial", size=13, bold=True, color="1E3A8A")
    title_cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 28

    header_fill = PatternFill(start_color="1E3A8A", end_color="1E3A8A", fill_type="solid")
    header_font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
    thin_side = Side(style="thin", color="CBD5E1")
    border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    for col_idx, header_text in enumerate(headers, start=1):
        cell = ws.cell(row=3, column=col_idx, value=header_text)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = border
    ws.row_dimensions[3].height = 24

    for row_offset, row_data in enumerate(rows, start=4):
        for col_idx, val in enumerate(row_data, start=1):
            cell = ws.cell(row=row_offset, column=col_idx, value=val)
            cell.font = Font(name="Arial", size=10)
            cell.border = border
            horiz = "left"
            if col_alignments and col_idx - 1 < len(col_alignments):
                horiz = col_alignments[col_idx - 1]
            cell.alignment = Alignment(horizontal=horiz, vertical="center")

    for col_idx in range(1, total_cols + 1):
        col_letter = get_column_letter(col_idx)
        max_len = len(str(headers[col_idx - 1])) if col_idx - 1 < len(headers) else 10
        for row_data in rows:
            if col_idx - 1 < len(row_data) and row_data[col_idx - 1] is not None:
                max_len = max(max_len, len(str(row_data[col_idx - 1])))
        ws.column_dimensions[col_letter].width = min(max_len + 5, 42)

    output = BytesIO()
    wb.save(output)
    output.seek(0)
    return output
