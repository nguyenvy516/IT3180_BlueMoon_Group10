"""Blueprint Quản lý hộ gia đình, căn hộ & nhân khẩu — TV2 phụ trách (UC05–UC11)."""

from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
import re

from flask import (
    Blueprint,
    flash,
    g,
    redirect,
    render_template,
    request,
    send_file,
    session,
    url_for,
)
from sqlalchemy import func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload

from app.decorators import bqt_required, resident_required
from app.models import (
    ACTIVE_RESIDENCE_STATUSES,
    APT_OCCUPIED,
    APT_TYPE_PENTHOUSE,
    APT_TYPE_STANDARD,
    APT_VACANT,
    Apartment,
    CHANGE_HOUSEHOLD_CHANGE_HEAD,
    CHANGE_HOUSEHOLD_MOVE_OUT,
    CHANGE_HOUSEHOLD_SPLIT,
    CHANGE_RESIDENT_ADD,
    CHANGE_RESIDENT_DECEASED,
    CHANGE_RESIDENT_MOVE_OUT,
    CHANGE_RESIDENT_SPLIT,
    GENDER_FEMALE,
    GENDER_MALE,
    HOUSEHOLD_ACTIVE,
    HOUSEHOLD_MOVED_OUT,
    Household,
    HouseholdHistory,
    Invoice,
    PaymentAllocation,
    RESIDENCE_DECEASED,
    RESIDENCE_MOVED_OUT,
    RESIDENCE_PERMANENT,
    RESIDENCE_TEMPORARY_ABSENCE,
    RESIDENCE_TEMPORARY_RESIDENCE,
    ROLE_RESIDENT,
    Resident,
    ResidentHistory,
    TEMP_STATUS_ACTIVE,
    TEMP_STATUS_ENDED,
    TEMP_TYPE_ABSENCE,
    TEMP_TYPE_RESIDENCE,
    TemporaryResidence,
    User,
    db,
    sync_expired_temporary_records,
    utc_now,
)
from app.utils import (
    create_styled_workbook,
    format_area,
    format_date_vn,
    format_vnd,
    generate_sequence_code,
    get_status_label,
    parse_date_vn,
    sync_contact_info,
    today_vn,
    validate_cccd,
    validate_email,
    validate_full_name,
    validate_phone,
)

residents_bp = Blueprint("residents", __name__, url_prefix="/residents")

RE_HOUSEHOLD_CODE = re.compile(r"^[A-Z0-9_]{3,30}$")


def _calc_age(dob: date | None) -> int | None:
    if not dob:
        return None
    today = today_vn()
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def _extract_floor_num(floor_str: str) -> int | None:
    m = re.search(r"(\d+)", floor_str or "")
    return int(m.group(1)) if m else None


def _household_unpaid_debt(household_id: int) -> int:
    invs = (
        Invoice.query.options(
            selectinload(Invoice.items),
            selectinload(Invoice.allocations).selectinload(PaymentAllocation.payment),
        )
        .filter_by(household_id=household_id)
        .all()
    )
    return sum(inv.remaining_debt for inv in invs)


# ==============================================================================
# QUẢN LÝ HỘ GIA ĐÌNH, CĂN HỘ & BIẾN ĐỘNG CẤP HỘ (UC05 – UC06)
# ==============================================================================


@residents_bp.route("/households", methods=["GET"])
@bqt_required
def households():
    """Danh sách hộ gia đình & căn hộ kèm tìm kiếm, lọc trạng thái và lịch sử biến động hộ."""
    sync_expired_temporary_records()
    q = (request.args.get("q") or "").strip().lower()
    status_filter = (request.args.get("status") or "").strip()

    all_households = (
        Household.query.options(
            selectinload(Household.apartment),
            selectinload(Household.residents).selectinload(Resident.temporary_records),
            selectinload(Household.hosted_temp_records).selectinload(TemporaryResidence.resident),
        )
        .join(Apartment, Household.apartment_id == Apartment.id)
        .order_by(
            Household.status.asc(),
            Apartment.floor_number.asc(),
            Apartment.apartment_number.asc(),
        )
        .all()
    )

    filtered = []
    if status_filter != APT_VACANT:
        for hh in all_households:
            if status_filter and hh.status != status_filter:
                continue
            head = hh.head_resident
            if q:
                hay = " ".join(
                    [
                        hh.household_code or "",
                        hh.apartment.apartment_number if hh.apartment else "",
                        head.full_name if head else "",
                        head.cccd if head and head.cccd else "",
                        hh.contact_phone or "",
                    ]
                ).lower()
                if q not in hay:
                    continue
            filtered.append(hh)

    vacant_apartments = [
        apt
        for apt in Apartment.query.options(selectinload(Apartment.households))
        .filter_by(is_deleted=False)
        .order_by(Apartment.floor_number.asc(), Apartment.apartment_number.asc())
        .all()
        if apt.status == APT_VACANT
    ]

    filtered_vacant_apartments = []
    if status_filter in ("", APT_VACANT):
        for apt in vacant_apartments:
            if q:
                hay = f"{apt.apartment_number} {apt.floor} {apt.notes or ''}".lower()
                if q not in hay:
                    continue
            filtered_vacant_apartments.append(apt)

    histories = (
        HouseholdHistory.query.order_by(HouseholdHistory.change_date.desc(), HouseholdHistory.id.desc())
        .limit(30)
        .all()
    )
    hh_lookup = {h.id: h for h in all_households}
    user_lookup = {u.id: u.full_name for u in User.query.all()}
    create_state = session.pop("create_household_state", None) or {}
    create_form_data = create_state.get("data") or {}
    create_form_errors = create_state.get("errors") or {}
    reopen_create_modal = bool(create_form_errors)

    return render_template(
        "residents/households.html",
        households=filtered,
        vacant_apartments=vacant_apartments,
        filtered_vacant_apartments=filtered_vacant_apartments,
        histories=histories,
        hh_lookup=hh_lookup,
        user_lookup=user_lookup,
        q=request.args.get("q") or "",
        status_filter=status_filter,
        today_iso=today_vn().isoformat(),
        create_form_data=create_form_data,
        create_form_errors=create_form_errors,
        reopen_create_modal=reopen_create_modal,
    )


@residents_bp.route("/households/create", methods=["POST"])
@bqt_required
def create_household():
    """Thêm mới căn hộ trống hoặc thêm mới hồ sơ hộ gia đình & căn hộ kèm Chủ hộ ban đầu."""
    apt_num_raw = (request.form.get("apartment_number") or "").strip()
    apt_num = apt_num_raw.upper()
    floor = (request.form.get("floor") or "").strip()
    raw_area_display = (request.form.get("area_sqm") or "").strip()
    raw_area = raw_area_display.replace(",", ".")
    apt_type = (request.form.get("apartment_type") or APT_TYPE_STANDARD).strip()
    apt_notes = (request.form.get("apartment_notes") or "").strip()
    vacant_only = request.form.get("vacant_only") == "1"

    hh_code_raw = (request.form.get("household_code") or "").strip()
    hh_code = hh_code_raw.upper()
    move_in_raw = (request.form.get("move_in_date") or "").strip()
    move_in = parse_date_vn(move_in_raw)
    phone = (request.form.get("contact_phone") or "").strip()
    email = (request.form.get("contact_email") or "").strip()

    head_name = " ".join((request.form.get("head_full_name") or "").strip().split())
    head_cccd = (request.form.get("head_cccd") or "").strip()
    head_dob_raw = (request.form.get("head_dob") or "").strip()
    head_dob = parse_date_vn(head_dob_raw)
    head_gender = (request.form.get("head_gender") or GENDER_MALE).strip()
    head_hometown = (request.form.get("head_hometown") or "Hà Nội").strip()
    head_occupation = (request.form.get("head_occupation") or "").strip()

    form_data = {
        "apartment_number": apt_num_raw,
        "floor": floor,
        "area_sqm": raw_area_display,
        "apartment_type": apt_type,
        "apartment_notes": apt_notes,
        "vacant_only": "1" if vacant_only else "",
        "household_code": hh_code_raw,
        "move_in_date": move_in_raw or today_vn().isoformat(),
        "contact_phone": phone,
        "contact_email": email,
        "head_full_name": head_name,
        "head_cccd": head_cccd,
        "head_dob": head_dob_raw,
        "head_gender": head_gender,
        "head_hometown": head_hometown,
    }

    def _fail_with_state(errors_dict: dict[str, str]):
        session["create_household_state"] = {
            "data": form_data,
            "errors": errors_dict,
        }
        return redirect(url_for("residents.households"))

    # Nếu bật chế độ căn hộ trống hoặc bỏ trống toàn bộ thông tin hộ gia đình & chủ hộ -> chỉ tạo căn hộ trống
    is_vacant_creation = vacant_only or not any(
        [hh_code, phone, email, head_name, head_cccd, head_dob_raw]
    )

    field_errors: dict[str, str] = {}
    if not apt_num:
        field_errors["apartment_number"] = "Vui lòng nhập Số căn hộ."
    fnum = _extract_floor_num(floor)
    if not floor:
        field_errors["floor"] = "Vui lòng nhập Tầng."
    elif fnum is None or fnum < 2 or fnum > 30:
        field_errors["floor"] = "Tầng căn hộ phải ghi rõ số tầng trong khoảng Tầng 2 đến Tầng 30."

    area_dec = None
    if not raw_area:
        field_errors["area_sqm"] = "Vui lòng nhập Diện tích sở hữu (m²)."
    else:
        try:
            area_dec = Decimal(raw_area)
            if area_dec <= 0:
                field_errors["area_sqm"] = "Diện tích sở hữu (m²) phải lớn hơn 0."
        except (InvalidOperation, ValueError):
            field_errors["area_sqm"] = "Diện tích sở hữu (m²) không hợp lệ."

    if apt_type not in (APT_TYPE_STANDARD, APT_TYPE_PENTHOUSE):
        field_errors["apartment_type"] = "Loại căn hộ không hợp lệ."

    apt = (
        Apartment.query.filter(
            func.upper(Apartment.apartment_number) == apt_num,
            Apartment.is_deleted.is_(False),
        ).first()
        if apt_num
        else None
    )

    if is_vacant_creation:
        form_data["vacant_only"] = "1"
        if apt is not None and "apartment_number" not in field_errors:
            field_errors["apartment_number"] = f"Căn hộ {apt_num} đã tồn tại trong hệ thống."
        if field_errors:
            return _fail_with_state(field_errors)

        new_apt = Apartment(
            apartment_number=apt_num,
            floor=floor,
            floor_number=fnum,
            area_sqm=area_dec,
            apartment_type=apt_type,
            notes=apt_notes or None,
            created_by=g.current_user.id,
        )
        db.session.add(new_apt)
        try:
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            return _fail_with_state(
                {"_general": "Không thể thêm mới căn hộ trống do lỗi dữ liệu. Vui lòng thử lại."}
            )
        flash(
            f"Đã thêm mới căn hộ trống {apt_num} ({floor}, {format_area(area_dec)} m²) thành công.",
            "success",
        )
        return redirect(url_for("residents.households"))

    if not hh_code:
        field_errors["household_code"] = "Vui lòng nhập Mã hộ gia đình."
    elif not RE_HOUSEHOLD_CODE.match(hh_code):
        field_errors["household_code"] = "Mã hộ gia đình chỉ gồm chữ in hoa và số, không chứa khoảng trắng (vd: HK012A06)."
    elif Household.query.filter_by(household_code=hh_code).first():
        field_errors["household_code"] = f"Mã hộ gia đình '{hh_code}' đã tồn tại."

    if not move_in:
        field_errors["move_in_date"] = "Vui lòng nhập Ngày chuyển đến hợp lệ."

    ok_p, msg_p = validate_phone(phone)
    if not ok_p:
        field_errors["contact_phone"] = msg_p
    ok_e, msg_e = validate_email(email)
    if not ok_e:
        field_errors["contact_email"] = msg_e

    if len(head_name) < 2 or len(head_name) > 100:
        field_errors["head_full_name"] = "Họ và tên Chủ hộ phải từ 2–100 ký tự."
    else:
        ok_hn, msg_hn = validate_full_name(head_name)
        if not ok_hn:
            field_errors["head_full_name"] = msg_hn.replace("Họ và tên", "Họ và tên Chủ hộ")

    ok_c, msg_c = validate_cccd(head_cccd)
    if not ok_c:
        field_errors["head_cccd"] = msg_c
    else:
        dup_cccd = Resident.query.filter(
            Resident.cccd == head_cccd,
            Resident.residence_status.in_(ACTIVE_RESIDENCE_STATUSES),
        ).first()
        if dup_cccd:
            field_errors["head_cccd"] = "Số CCCD Chủ hộ đã trùng với nhân khẩu đang cư trú trong hệ thống."

    if not head_dob or head_dob > today_vn():
        field_errors["head_dob"] = "Ngày sinh Chủ hộ không hợp lệ hoặc lớn hơn ngày hiện tại."
    elif (_calc_age(head_dob) or 0) < 18:
        field_errors["head_dob"] = "Chủ hộ phải từ đủ 18 tuổi trở lên."

    if head_gender not in (GENDER_MALE, GENDER_FEMALE):
        field_errors["head_gender"] = "Vui lòng chọn Giới tính Chủ hộ hợp lệ."

    if apt and apt.active_household is not None and "apartment_number" not in field_errors:
        field_errors["apartment_number"] = (
            f"Căn hộ {apt_num} hiện đang có hộ {apt.active_household.household_code} cư trú."
        )

    if field_errors:
        return _fail_with_state(field_errors)

    if apt is None:
        apt = Apartment(
            apartment_number=apt_num,
            floor=floor,
            floor_number=fnum,
            area_sqm=area_dec,
            apartment_type=apt_type,
            notes=apt_notes or None,
            created_by=g.current_user.id,
        )
        db.session.add(apt)
        db.session.flush()
    else:
        apt.floor = floor
        apt.floor_number = fnum
        apt.area_sqm = area_dec
        apt.apartment_type = apt_type
        if apt_notes:
            apt.notes = apt_notes
        apt.updated_by = g.current_user.id

    hh = Household(
        household_code=hh_code,
        apartment_id=apt.id,
        move_in_date=move_in,
        contact_phone=phone,
        contact_email=email,
        status=HOUSEHOLD_ACTIVE,
        created_by=g.current_user.id,
        updated_by=g.current_user.id,
    )
    db.session.add(hh)
    db.session.flush()

    head = Resident(
        household_id=hh.id,
        full_name=head_name,
        date_of_birth=head_dob,
        gender=head_gender,
        cccd=head_cccd,
        relationship_to_head="Chủ hộ",
        is_head=True,
        phone=phone,
        email=email,
        hometown=head_hometown,
        ethnicity="Kinh",
        occupation=head_occupation,
        residence_status=RESIDENCE_PERMANENT,
        created_by=g.current_user.id,
    )
    db.session.add(head)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        return _fail_with_state(
            {"_general": "Không thể lưu hồ sơ hộ gia đình do lỗi dữ liệu. Vui lòng thử lại."}
        )
    flash(f"Đã thêm mới hộ gia đình {hh_code} (Căn hộ {apt_num}) thành công.", "success")
    return redirect(url_for("residents.households"))


@residents_bp.route("/apartments/<int:apartment_id>/update", methods=["POST"])
@bqt_required
def update_apartment(apartment_id: int):
    """Cập nhật thông tin căn hộ trống (tầng, diện tích, loại căn hộ, ghi chú)."""
    apt = db.get_or_404(Apartment, apartment_id)
    if apt.is_deleted:
        flash("Căn hộ không còn tồn tại trong hệ thống.", "warning")
        return redirect(url_for("residents.households"))

    floor = (request.form.get("floor") or "").strip()
    raw_area = (request.form.get("area_sqm") or "").strip().replace(",", ".")
    apt_type = (request.form.get("apartment_type") or apt.apartment_type).strip()
    notes = (request.form.get("notes") or "").strip()

    errs = []
    fnum = _extract_floor_num(floor)
    if not floor:
        errs.append("Vui lòng nhập Tầng.")
    elif fnum is None or fnum < 2 or fnum > 30:
        errs.append("Tầng căn hộ phải từ Tầng 2 đến Tầng 30.")

    area_dec = None
    try:
        area_dec = Decimal(raw_area)
        if area_dec <= 0:
            errs.append("Diện tích sở hữu (m²) phải lớn hơn 0.")
    except (InvalidOperation, ValueError):
        errs.append("Diện tích sở hữu (m²) không hợp lệ.")

    if apt_type not in (APT_TYPE_STANDARD, APT_TYPE_PENTHOUSE):
        errs.append("Loại căn hộ không hợp lệ.")

    if errs:
        flash(" ".join(errs), "danger")
        return redirect(url_for("residents.households"))

    apt.floor = floor
    apt.floor_number = fnum
    apt.area_sqm = area_dec
    apt.apartment_type = apt_type
    apt.notes = notes or None
    apt.updated_by = g.current_user.id
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Không thể cập nhật thông tin căn hộ do lỗi dữ liệu. Vui lòng thử lại.", "danger")
        return redirect(url_for("residents.households"))

    flash(f"Đã cập nhật thông tin căn hộ {apt.apartment_number} thành công.", "success")
    return redirect(url_for("residents.households"))


@residents_bp.route("/households/<int:household_id>/update", methods=["POST"])
@bqt_required
def update_household(household_id: int):
    """Cập nhật thông tin căn hộ & hộ gia đình (đồng bộ SSOT với Chủ hộ và tài khoản Cư dân)."""
    hh = db.get_or_404(Household, household_id)
    floor = (request.form.get("floor") or "").strip()
    raw_area = (request.form.get("area_sqm") or "").strip().replace(",", ".")
    move_in = parse_date_vn(request.form.get("move_in_date") or "")
    phone = (request.form.get("contact_phone") or "").strip()
    email = (request.form.get("contact_email") or "").strip()

    errs = []
    fnum = _extract_floor_num(floor)
    if not floor:
        errs.append("Vui lòng nhập Tầng.")
    elif fnum is None or fnum < 2 or fnum > 30:
        errs.append("Tầng căn hộ phải từ Tầng 2 đến Tầng 30.")

    area_dec = None
    try:
        area_dec = Decimal(raw_area)
        if area_dec <= 0:
            errs.append("Diện tích sở hữu (m²) phải lớn hơn 0.")
    except (InvalidOperation, ValueError):
        errs.append("Diện tích sở hữu (m²) không hợp lệ.")

    if not move_in:
        errs.append("Ngày chuyển đến không hợp lệ.")
    elif hh.move_out_date and move_in > hh.move_out_date:
        errs.append("Ngày chuyển đến không được sau Ngày chuyển đi của hộ.")
    ok_p, msg_p = validate_phone(phone)
    if not ok_p:
        errs.append(msg_p)
    ok_e, msg_e = validate_email(email)
    if not ok_e:
        errs.append(msg_e)

    linked_user = User.query.filter_by(
        household_id=hh.id, role=ROLE_RESIDENT, is_active=True
    ).first()
    if linked_user and ok_e:
        dup_u = User.query.filter(
            func.lower(User.email) == email.lower(),
            User.is_active.is_(True),
            User.id != linked_user.id,
        ).first()
        if dup_u:
            errs.append("Email đã được sử dụng trên một tài khoản khác.")

    if errs:
        flash(" ".join(errs), "danger")
        return redirect(url_for("residents.households"))

    hh.apartment.floor = floor
    hh.apartment.floor_number = fnum
    hh.apartment.area_sqm = area_dec
    hh.apartment.updated_by = g.current_user.id
    hh.move_in_date = move_in
    hh.updated_by = g.current_user.id

    head = hh.head_resident
    sync_contact_info(
        user=linked_user if (linked_user and head and linked_user.resident_id == head.id) else None,
        resident=head,
        household=hh,
        phone=phone,
        email=email,
    )
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Không thể cập nhật hồ sơ hộ gia đình do lỗi dữ liệu. Vui lòng thử lại.", "danger")
        return redirect(url_for("residents.households"))
    flash(f"Đã cập nhật hồ sơ hộ gia đình {hh.household_code} thành công.", "success")
    return redirect(url_for("residents.households"))


@residents_bp.route("/households/<int:household_id>/change", methods=["POST"])
@bqt_required
def record_household_change(household_id: int):
    """Ghi nhận biến động cấp hộ: Hộ chuyển đi / Đổi chủ hộ / Tách hộ."""
    hh = db.get_or_404(Household, household_id)
    if hh.status != HOUSEHOLD_ACTIVE:
        flash("Chỉ có thể ghi nhận biến động đối với hộ gia đình đang cư trú.", "warning")
        return redirect(url_for("residents.households"))

    change_type = (request.form.get("change_type") or "").strip()
    change_date = parse_date_vn(request.form.get("change_date") or "")
    reason = (request.form.get("reason") or "").strip()

    if change_type not in (CHANGE_HOUSEHOLD_MOVE_OUT, CHANGE_HOUSEHOLD_CHANGE_HEAD, CHANGE_HOUSEHOLD_SPLIT):
        flash("Loại biến động hộ không hợp lệ.", "danger")
        return redirect(url_for("residents.households"))
    if not change_date or change_date > today_vn():
        flash("Ngày biến động không hợp lệ hoặc lớn hơn ngày hiện tại.", "danger")
        return redirect(url_for("residents.households"))
    if len(reason) < 3 or len(reason) > 255:
        flash("Vui lòng nhập Lý do biến động từ 3–255 ký tự.", "danger")
        return redirect(url_for("residents.households"))

    ref_dt = datetime(change_date.year, change_date.month, change_date.day)
    code = generate_sequence_code("BDH", HouseholdHistory, "change_code", sep="_", digits=3, dt=ref_dt)
    now = utc_now()

    # 1. HỘ CHUYỂN ĐI
    if change_type == CHANGE_HOUSEHOLD_MOVE_OUT:
        destination = (request.form.get("destination_address") or "").strip()
        force_confirm = request.form.get("force_confirm") == "1"
        if change_date < hh.move_in_date:
            flash("Ngày chuyển đi không được nhỏ hơn Ngày chuyển đến của hộ gia đình.", "danger")
            return redirect(url_for("residents.households"))
        if len(destination) < 3:
            flash("Vui lòng nhập Nơi chuyển đến (tối thiểu 3 ký tự).", "danger")
            return redirect(url_for("residents.households"))

        unpaid = _household_unpaid_debt(hh.id)
        if unpaid > 0 and not force_confirm:
            flash(
                f"Cảnh báo: Hộ {hh.household_code} (Căn hộ {hh.apartment.apartment_number}) hiện còn công nợ phí bắt buộc "
                f"{format_vnd(unpaid)} VNĐ. Vui lòng thu nợ trước hoặc đánh dấu xác nhận tiếp tục ghi nhận chuyển đi.",
                "warning",
            )
            return redirect(url_for("residents.households"))

        old_head = hh.head_resident
        hh.status = HOUSEHOLD_MOVED_OUT
        hh.move_out_date = change_date
        hh.updated_by = g.current_user.id

        for r in hh.residents:
            if r.residence_status in ACTIVE_RESIDENCE_STATUSES:
                r.residence_status = RESIDENCE_MOVED_OUT
                r.updated_by = g.current_user.id

        for tr in hh.hosted_temp_records:
            if tr.status == TEMP_STATUS_ACTIVE:
                tr.end_record()

        for u in User.query.filter_by(household_id=hh.id, role=ROLE_RESIDENT, is_active=True).all():
            u.is_active = False
            u.deactivated_at = now
            u.deactivation_reason = f"Hộ gia đình chuyển đi ngày {format_date_vn(change_date)}"

        debt_note = f" (Lưu vết công nợ tồn đọng: {format_vnd(unpaid)} VNĐ)" if unpaid > 0 else ""
        db.session.add(
            HouseholdHistory(
                change_code=code,
                household_id=hh.id,
                change_type=CHANGE_HOUSEHOLD_MOVE_OUT,
                change_date=change_date,
                reason=reason,
                destination_address=destination,
                old_head_id=old_head.id if old_head else None,
                details=f"Chuyển đến: {destination}{debt_note}",
                recorded_by=g.current_user.id,
            )
        )
        db.session.commit()
        flash(
            f"Đã ghi nhận hộ {hh.household_code} chuyển đi. Căn hộ {hh.apartment.apartment_number} đã chuyển sang Trống và tài khoản Cư dân liên kết đã hết hiệu lực.",
            "success",
        )
        return redirect(url_for("residents.households"))

    # 2. ĐỔI CHỦ HỘ
    if change_type == CHANGE_HOUSEHOLD_CHANGE_HEAD:
        new_head_id = request.form.get("new_head_id", type=int)
        old_head_new_rel = (request.form.get("old_head_relation") or "Thành viên").strip()
        old_head = hh.head_resident
        new_head = Resident.query.filter(
            Resident.id == new_head_id,
            Resident.household_id == hh.id,
            Resident.residence_status.in_((RESIDENCE_PERMANENT, RESIDENCE_TEMPORARY_ABSENCE)),
        ).first()
        if not new_head or (old_head and new_head.id == old_head.id):
            flash("Vui lòng chọn thành viên thường trú/tạm vắng khác trong hộ làm Chủ hộ mới.", "danger")
            return redirect(url_for("residents.households"))
        if (_calc_age(new_head.date_of_birth) or 0) < 18 or not new_head.cccd:
            flash("Chủ hộ mới phải từ đủ 18 tuổi trở lên và đã có Số CCCD 12 chữ số.", "danger")
            return redirect(url_for("residents.households"))

        if old_head:
            old_head.is_head = False
            old_head.relationship_to_head = old_head_new_rel
            old_head.updated_by = g.current_user.id
            db.session.flush()

        new_head.is_head = True
        new_head.relationship_to_head = "Chủ hộ"
        new_head.updated_by = g.current_user.id
        if new_head.phone:
            hh.contact_phone = new_head.phone
        if new_head.email:
            hh.contact_email = new_head.email
        hh.updated_by = g.current_user.id

        db.session.add(
            HouseholdHistory(
                change_code=code,
                household_id=hh.id,
                change_type=CHANGE_HOUSEHOLD_CHANGE_HEAD,
                change_date=change_date,
                reason=reason,
                old_head_id=old_head.id if old_head else None,
                new_head_id=new_head.id,
                details=f"Đổi Chủ hộ từ {old_head.full_name if old_head else '—'} sang {new_head.full_name}",
                recorded_by=g.current_user.id,
            )
        )
        db.session.commit()
        flash(f"Đã đổi Chủ hộ của {hh.household_code} sang {new_head.full_name}.", "success")
        return redirect(url_for("residents.households"))

    # 3. TÁCH HỘ SANG CĂN HỘ TRỐNG
    split_ids = [int(x) for x in request.form.getlist("split_member_ids") if x.isdigit()]
    new_hh_code = (request.form.get("new_household_code") or "").strip().upper()
    target_apt_id = request.form.get("target_apartment_id", type=int)
    split_head_id = request.form.get("split_head_id", type=int)

    if not split_ids:
        flash("Phải chọn ít nhất 01 nhân khẩu để tách hộ.", "danger")
        return redirect(url_for("residents.households"))
    if not RE_HOUSEHOLD_CODE.match(new_hh_code) or Household.query.filter_by(household_code=new_hh_code).first():
        flash("Mã hộ gia đình mới không hợp lệ hoặc đã tồn tại.", "danger")
        return redirect(url_for("residents.households"))

    target_apt = db.session.get(Apartment, target_apt_id) if target_apt_id else None
    if not target_apt or target_apt.is_deleted or target_apt.status != APT_VACANT:
        flash("Căn hộ tiếp nhận tách hộ phải tồn tại và đang ở trạng thái Trống.", "danger")
        return redirect(url_for("residents.households"))

    old_head = hh.head_resident
    if old_head and old_head.id in split_ids:
        flash("Không thể tách Chủ hộ hiện tại (vui lòng thực hiện Đổi chủ hộ trước nếu cần).", "danger")
        return redirect(url_for("residents.households"))

    if not split_head_id or split_head_id not in split_ids:
        flash("Chủ hộ của hộ mới phải thuộc danh sách nhân khẩu tách ra.", "danger")
        return redirect(url_for("residents.households"))

    members_to_move = Resident.query.filter(
        Resident.id.in_(split_ids),
        Resident.household_id == hh.id,
        Resident.residence_status.in_((RESIDENCE_PERMANENT, RESIDENCE_TEMPORARY_ABSENCE)),
    ).all()
    if len(members_to_move) != len(set(split_ids)):
        flash("Danh sách nhân khẩu tách hộ không hợp lệ.", "danger")
        return redirect(url_for("residents.households"))

    split_head = next((m for m in members_to_move if m.id == split_head_id), None)
    if not split_head or not split_head.cccd or (_calc_age(split_head.date_of_birth) or 0) < 18:
        flash("Chủ hộ của hộ mới phải từ đủ 18 tuổi trở lên và đã có Số CCCD 12 chữ số.", "danger")
        return redirect(url_for("residents.households"))

    new_hh = Household(
        household_code=new_hh_code,
        apartment_id=target_apt.id,
        move_in_date=change_date,
        contact_phone=split_head.phone or hh.contact_phone,
        contact_email=split_head.email or f"{new_hh_code.lower()}@bluemoon.vn",
        status=HOUSEHOLD_ACTIVE,
        created_by=g.current_user.id,
        updated_by=g.current_user.id,
    )
    db.session.add(new_hh)
    db.session.flush()

    # Vô hiệu hóa tài khoản Cư dân cũ trước khi chuyển household_id của nhân khẩu (tuân thủ SQLite trigger)
    for m in members_to_move:
        acc = User.query.filter_by(
            household_id=hh.id, resident_id=m.id, role=ROLE_RESIDENT, is_active=True
        ).first()
        if acc:
            acc.is_active = False
            acc.deactivated_at = now
            acc.deactivation_reason = f"Nhân khẩu tách sang hộ mới {new_hh_code}"
    db.session.flush()

    for m in members_to_move:
        m.household_id = new_hh.id
        m.is_head = m.id == split_head.id
        m.relationship_to_head = "Chủ hộ" if m.is_head else "Thành viên"
        m.updated_by = g.current_user.id
        for tr in m.temporary_records:
            if tr.status == TEMP_STATUS_ACTIVE and tr.record_type == TEMP_TYPE_ABSENCE:
                tr.household_id = new_hh.id
        rc = generate_sequence_code("BDN", ResidentHistory, "change_code", sep="_", digits=3, dt=ref_dt)
        db.session.add(
            ResidentHistory(
                change_code=rc,
                resident_id=m.id,
                household_id=hh.id,
                change_type=CHANGE_RESIDENT_SPLIT,
                change_date=change_date,
                destination_or_reason=f"Tách sang hộ {new_hh_code} (Căn hộ {target_apt.apartment_number})",
                recorded_by=g.current_user.id,
            )
        )
        db.session.flush()

    db.session.add(
        HouseholdHistory(
            change_code=code,
            household_id=hh.id,
            change_type=CHANGE_HOUSEHOLD_SPLIT,
            change_date=change_date,
            reason=reason,
            new_head_id=split_head.id,
            new_household_id=new_hh.id,
            details=f"Tách {len(members_to_move)} nhân khẩu sang hộ {new_hh_code} – Căn hộ {target_apt.apartment_number}",
            recorded_by=g.current_user.id,
        )
    )
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Không thể hoàn tất tách hộ do lỗi dữ liệu hoặc thao tác đồng thời. Vui lòng thử lại.", "danger")
        return redirect(url_for("residents.households"))
    flash(
        f"Đã tách {len(members_to_move)} nhân khẩu sang hộ mới {new_hh_code} (Căn hộ {target_apt.apartment_number}).",
        "success",
    )
    return redirect(url_for("residents.households"))


# ==============================================================================
# QUẢN LÝ NHÂN KHẨU TRONG HỘ & BIẾN ĐỘNG NHÂN KHẨU (UC07 – UC08)
# ==============================================================================


@residents_bp.route("/members", methods=["GET"])
@bqt_required
def members():
    """Quản lý thông tin nhân khẩu trong hộ & lịch sử biến động nhân khẩu."""
    sync_expired_temporary_records()
    selected_hh_id = request.args.get("household_id", type=int)
    q = (request.args.get("q") or "").strip().lower()

    active_households = (
        Household.query.options(selectinload(Household.apartment))
        .join(Apartment, Household.apartment_id == Apartment.id)
        .filter(Household.status == HOUSEHOLD_ACTIVE)
        .order_by(Apartment.floor_number.asc(), Apartment.apartment_number.asc())
        .all()
    )

    query = (
        Resident.query.options(
            selectinload(Resident.household).selectinload(Household.apartment)
        )
        .join(Household, Resident.household_id == Household.id)
        .join(Apartment, Household.apartment_id == Apartment.id)
    )
    if selected_hh_id:
        query = query.filter(Resident.household_id == selected_hh_id)

    all_residents = query.order_by(
        Apartment.floor_number.asc(),
        Apartment.apartment_number.asc(),
        Resident.is_head.desc(),
        Resident.id.asc(),
    ).all()

    filtered = []
    for r in all_residents:
        if q:
            hay = f"{r.full_name} {r.cccd or ''} {r.household.household_code} {r.household.apartment.apartment_number}".lower()
            if q not in hay:
                continue
        filtered.append(r)

    res_histories = (
        ResidentHistory.query.order_by(ResidentHistory.change_date.desc(), ResidentHistory.id.desc())
        .limit(30)
        .all()
    )
    res_lookup = {r.id: r for r in Resident.query.all()}
    hh_lookup = {h.id: h for h in Household.query.options(selectinload(Household.apartment)).all()}

    return render_template(
        "residents/members.html",
        residents=filtered,
        active_households=active_households,
        selected_hh_id=selected_hh_id,
        q=request.args.get("q") or "",
        res_histories=res_histories,
        res_lookup=res_lookup,
        hh_lookup=hh_lookup,
        today_iso=today_vn().isoformat(),
    )


@residents_bp.route("/members/create", methods=["POST"])
@bqt_required
def create_member():
    """Tiếp nhận nhân khẩu mới (mới sinh / chuyển đến) vào hộ đang cư trú."""
    hh_id = request.form.get("household_id", type=int)
    hh = db.session.get(Household, hh_id) if hh_id else None
    if not hh or hh.status != HOUSEHOLD_ACTIVE:
        flash("Vui lòng chọn hộ gia đình đang cư trú hợp lệ.", "danger")
        return redirect(url_for("residents.members"))

    full_name = " ".join((request.form.get("full_name") or "").strip().split())
    dob = parse_date_vn(request.form.get("date_of_birth") or "")
    gender = (request.form.get("gender") or "").strip()
    cccd = (request.form.get("cccd") or "").strip()
    relation = (request.form.get("relationship_to_head") or "").strip()
    phone = (request.form.get("phone") or "").strip()
    email = (request.form.get("email") or "").strip()
    hometown = (request.form.get("hometown") or "Hà Nội").strip()
    ethnicity = (request.form.get("ethnicity") or "Kinh").strip() or "Kinh"
    occupation = (request.form.get("occupation") or "").strip()

    errs = []
    ok_fn, msg_fn = validate_full_name(full_name)
    if not ok_fn:
        errs.append(msg_fn)
    if not dob or dob > today_vn():
        errs.append("Ngày sinh không hợp lệ hoặc lớn hơn ngày hiện tại.")
    if gender not in (GENDER_MALE, GENDER_FEMALE):
        errs.append("Vui lòng chọn Giới tính hợp lệ.")
    if not relation:
        errs.append("Vui lòng nhập Quan hệ với chủ hộ.")
    elif relation.lower() == "chủ hộ":
        errs.append("Hộ đã có Chủ hộ. Để đổi chủ hộ, vui lòng thao tác tại mục Hộ gia đình & Căn hộ.")

    if dob and dob <= today_vn():
        age = _calc_age(dob) or 0
        if age >= 14 and not cccd:
            errs.append("Nhân khẩu từ đủ 14 tuổi trở lên bắt buộc phải có Số CCCD 12 chữ số.")
        elif cccd:
            ok_c, msg_c = validate_cccd(cccd)
            if not ok_c:
                errs.append(msg_c)
            else:
                dup = Resident.query.filter(
                    Resident.cccd == cccd,
                    Resident.residence_status.in_(ACTIVE_RESIDENCE_STATUSES),
                ).first()
                if dup:
                    errs.append("Số CCCD đã trùng với nhân khẩu đang cư trú khác.")

    if phone:
        ok_p, msg_p = validate_phone(phone)
        if not ok_p:
            errs.append(msg_p)
    if email:
        ok_e, msg_e = validate_email(email)
        if not ok_e:
            errs.append(msg_e)
        elif User.query.filter(func.lower(User.email) == email.lower(), User.is_active.is_(True)).first():
            errs.append("Email đã trùng với một tài khoản người dùng đang hoạt động khác.")

    if errs:
        flash(" ".join(errs), "danger")
        return redirect(url_for("residents.members", household_id=hh.id))

    new_res = Resident(
        household_id=hh.id,
        full_name=full_name,
        date_of_birth=dob,
        gender=gender,
        cccd=cccd or None,
        relationship_to_head=relation,
        is_head=False,
        phone=phone or None,
        email=email or None,
        hometown=hometown,
        ethnicity=ethnicity,
        occupation=occupation,
        residence_status=RESIDENCE_PERMANENT,
        created_by=g.current_user.id,
    )
    db.session.add(new_res)
    db.session.flush()

    rc = generate_sequence_code("BDN", ResidentHistory, "change_code", sep="_", digits=3)
    db.session.add(
        ResidentHistory(
            change_code=rc,
            resident_id=new_res.id,
            household_id=hh.id,
            change_type=CHANGE_RESIDENT_ADD,
            change_date=today_vn(),
            destination_or_reason="Tiếp nhận nhân khẩu mới vào hộ gia đình",
            recorded_by=g.current_user.id,
        )
    )
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Không thể thêm nhân khẩu do lỗi dữ liệu. Vui lòng thử lại.", "danger")
        return redirect(url_for("residents.members", household_id=hh.id))
    flash(f"Đã thêm nhân khẩu {full_name} vào hộ {hh.household_code}.", "success")
    return redirect(url_for("residents.members", household_id=hh.id))


@residents_bp.route("/members/<int:resident_id>/update", methods=["POST"])
@bqt_required
def update_member(resident_id: int):
    """Cập nhật thông tin định danh nhân khẩu & đồng bộ SSOT với tài khoản Cư dân."""
    res = db.get_or_404(Resident, resident_id)
    if res.residence_status not in ACTIVE_RESIDENCE_STATUSES:
        flash("Không thể chỉnh sửa nhân khẩu đã chuyển đi hoặc qua đời.", "warning")
        return redirect(url_for("residents.members"))

    full_name = " ".join((request.form.get("full_name") or "").strip().split())
    dob = parse_date_vn(request.form.get("date_of_birth") or "")
    gender = (request.form.get("gender") or "").strip()
    cccd = (request.form.get("cccd") or "").strip()
    relation = (request.form.get("relationship_to_head") or "").strip()
    phone = (request.form.get("phone") or "").strip()
    email = (request.form.get("email") or "").strip()
    hometown = (request.form.get("hometown") or "").strip()
    ethnicity = (request.form.get("ethnicity") or "Kinh").strip() or "Kinh"
    occupation = (request.form.get("occupation") or "").strip()

    errs = []
    ok_fn, msg_fn = validate_full_name(full_name)
    if not ok_fn:
        errs.append(msg_fn)
    if not dob or dob > today_vn():
        errs.append("Ngày sinh không hợp lệ hoặc lớn hơn ngày hiện tại.")
    if gender not in (GENDER_MALE, GENDER_FEMALE):
        errs.append("Vui lòng chọn Giới tính hợp lệ.")

    if res.is_head and relation.lower() != "chủ hộ":
        errs.append("Không thể thay đổi vai trò của Chủ hộ tại đây; hãy sử dụng Đổi chủ hộ.")
    elif not res.is_head and relation.lower() == "chủ hộ":
        errs.append("Hộ đã có Chủ hộ; hãy sử dụng chức năng Đổi chủ hộ.")
    elif not relation:
        errs.append("Vui lòng nhập Quan hệ với chủ hộ.")

    if dob and (_calc_age(dob) or 0) >= 14 and not cccd:
        errs.append("Người từ đủ 14 tuổi trở lên bắt buộc có Số CCCD 12 chữ số.")
    elif cccd:
        ok_c, msg_c = validate_cccd(cccd)
        if not ok_c:
            errs.append(msg_c)
        else:
            dup = Resident.query.filter(
                Resident.cccd == cccd,
                Resident.residence_status.in_(ACTIVE_RESIDENCE_STATUSES),
                Resident.id != res.id,
            ).first()
            if dup:
                errs.append("Số CCCD đã trùng với nhân khẩu đang cư trú khác.")

    linked_user = User.query.filter_by(
        resident_id=res.id, role=ROLE_RESIDENT, is_active=True
    ).first()
    if phone:
        ok_p, msg_p = validate_phone(phone)
        if not ok_p:
            errs.append(msg_p)
    elif linked_user:
        errs.append("Nhân khẩu đang đứng tên tài khoản Cư dân bắt buộc có Số điện thoại.")

    if email:
        ok_e, msg_e = validate_email(email)
        if not ok_e:
            errs.append(msg_e)
        else:
            excl_id = linked_user.id if linked_user else -1
            if User.query.filter(
                func.lower(User.email) == email.lower(),
                User.is_active.is_(True),
                User.id != excl_id,
            ).first():
                errs.append("Email đã trùng với một tài khoản đang hoạt động khác trong hệ thống.")
    elif linked_user:
        errs.append("Nhân khẩu đang đứng tên tài khoản Cư dân bắt buộc có Email.")

    if errs:
        flash(" ".join(errs), "danger")
        return redirect(url_for("residents.members", household_id=res.household_id))

    res.date_of_birth = dob
    res.gender = gender or res.gender
    res.cccd = cccd or None
    res.relationship_to_head = "Chủ hộ" if res.is_head else relation
    res.hometown = hometown
    res.ethnicity = ethnicity
    res.occupation = occupation
    res.updated_by = g.current_user.id

    sync_contact_info(
        user=linked_user,
        resident=res,
        household=res.household if res.is_head else None,
        phone=phone if phone else None,
        email=email if email else None,
        full_name=full_name,
    )
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Không thể cập nhật thông tin nhân khẩu do lỗi dữ liệu. Vui lòng thử lại.", "danger")
        return redirect(url_for("residents.members", household_id=res.household_id))
    flash(f"Đã cập nhật thông tin nhân khẩu {res.full_name}.", "success")
    return redirect(url_for("residents.members", household_id=res.household_id))


@residents_bp.route("/members/<int:resident_id>/change", methods=["POST"])
@bqt_required
def record_member_change(resident_id: int):
    """Ghi nhận biến động giảm nhân khẩu (Chuyển đi nơi khác / Qua đời) theo cơ chế xóa mềm."""
    res = db.get_or_404(Resident, resident_id)
    if res.residence_status not in ACTIVE_RESIDENCE_STATUSES:
        flash("Nhân khẩu này đã không còn trong danh sách đang cư trú.", "warning")
        return redirect(url_for("residents.members"))

    if res.is_head:
        other_active = Resident.query.filter(
            Resident.household_id == res.household_id,
            Resident.id != res.id,
            Resident.residence_status.in_((RESIDENCE_PERMANENT, RESIDENCE_TEMPORARY_ABSENCE)),
        ).count()
        if other_active > 0:
            flash(
                "Nhân khẩu đang giữ vai trò Chủ hộ. Vui lòng thực hiện Đổi chủ hộ tại mục Hộ gia đình & Căn hộ trước khi ghi nhận biến động giảm nhân khẩu này.",
                "warning",
            )
        else:
            flash(
                "Nhân khẩu là Chủ hộ và là thành viên duy nhất còn lại của hộ. Vui lòng thực hiện biến động cấp hộ 'Hộ chuyển đi' tại mục Hộ gia đình & Căn hộ.",
                "warning",
            )
        return redirect(url_for("residents.households"))

    change_type = (request.form.get("change_type") or "").strip()
    change_date = parse_date_vn(request.form.get("change_date") or "")
    dest_reason = (request.form.get("destination_or_reason") or "").strip()

    if change_type not in (CHANGE_RESIDENT_MOVE_OUT, CHANGE_RESIDENT_DECEASED):
        flash("Loại biến động nhân khẩu không hợp lệ.", "danger")
        return redirect(url_for("residents.members", household_id=res.household_id))
    if not change_date or change_date > today_vn():
        flash("Ngày biến động không hợp lệ hoặc lớn hơn ngày hiện tại.", "danger")
        return redirect(url_for("residents.members", household_id=res.household_id))
    if len(dest_reason) < 3 or len(dest_reason) > 255:
        flash("Vui lòng nhập Nơi chuyển đến / Lý do (3–255 ký tự).", "danger")
        return redirect(url_for("residents.members", household_id=res.household_id))

    new_status = RESIDENCE_MOVED_OUT if change_type == CHANGE_RESIDENT_MOVE_OUT else RESIDENCE_DECEASED
    res.residence_status = new_status
    res.updated_by = g.current_user.id

    now = utc_now()
    for acc in User.query.filter_by(resident_id=res.id, role=ROLE_RESIDENT, is_active=True).all():
        acc.is_active = False
        acc.deactivated_at = now
        acc.deactivation_reason = f"Nhân khẩu đại diện: {get_status_label(new_status)}"

    for tr in res.temporary_records:
        if tr.status == TEMP_STATUS_ACTIVE:
            tr.status = TEMP_STATUS_ENDED

    ref_dt = datetime(change_date.year, change_date.month, change_date.day)
    rc = generate_sequence_code("BDN", ResidentHistory, "change_code", sep="_", digits=3, dt=ref_dt)
    db.session.add(
        ResidentHistory(
            change_code=rc,
            resident_id=res.id,
            household_id=res.household_id,
            change_type=change_type,
            change_date=change_date,
            destination_or_reason=dest_reason,
            recorded_by=g.current_user.id,
        )
    )
    db.session.commit()
    flash(f"Đã ghi nhận biến động '{get_status_label(new_status)}' cho nhân khẩu {res.full_name}.", "success")
    return redirect(url_for("residents.members", household_id=res.household_id))


# ==============================================================================
# QUẢN LÝ TẠM TRÚ, TẠM VẮNG (UC09)
# ==============================================================================


@residents_bp.route("/temporary", methods=["GET"])
@bqt_required
def temporary():
    """Danh sách hồ sơ tạm trú & tạm vắng có thời hạn."""
    sync_expired_temporary_records()
    rtype = (request.args.get("record_type") or "").strip()
    status = (request.args.get("status") or "").strip()

    query = TemporaryResidence.query.options(
        selectinload(TemporaryResidence.household).selectinload(Household.apartment),
        selectinload(TemporaryResidence.resident),
    )
    if rtype:
        query = query.filter(TemporaryResidence.record_type == rtype)
    if status:
        query = query.filter(TemporaryResidence.status == status)

    records = query.order_by(TemporaryResidence.status.asc(), TemporaryResidence.id.desc()).all()

    active_households = (
        Household.query.options(selectinload(Household.apartment))
        .join(Apartment, Household.apartment_id == Apartment.id)
        .filter(Household.status == HOUSEHOLD_ACTIVE)
        .order_by(Apartment.floor_number.asc(), Apartment.apartment_number.asc())
        .all()
    )
    permanent_residents = (
        Resident.query.options(selectinload(Resident.household).selectinload(Household.apartment))
        .join(Household, Resident.household_id == Household.id)
        .filter(
            Household.status == HOUSEHOLD_ACTIVE,
            Resident.residence_status == RESIDENCE_PERMANENT,
        )
        .order_by(Resident.full_name.asc())
        .all()
    )

    return render_template(
        "residents/temporary.html",
        records=records,
        active_households=active_households,
        permanent_residents=permanent_residents,
        rtype=rtype,
        status=status,
        today_iso=today_vn().isoformat(),
        timedelta=timedelta,
    )


@residents_bp.route("/temporary/create", methods=["POST"])
@bqt_required
def create_temporary():
    """Khai báo hồ sơ Tạm trú hoặc Tạm vắng."""
    sync_expired_temporary_records()
    record_type = (request.form.get("record_type") or "").strip()
    start_date = parse_date_vn(request.form.get("start_date") or "")
    end_date = parse_date_vn(request.form.get("end_date") or "")
    addr_dest = (request.form.get("permanent_address_or_destination") or "").strip()
    reason = (request.form.get("reason") or "").strip()

    if record_type not in (TEMP_TYPE_RESIDENCE, TEMP_TYPE_ABSENCE):
        flash("Loại hồ sơ không hợp lệ.", "danger")
        return redirect(url_for("residents.temporary"))
    if not start_date or not end_date or end_date < start_date:
        flash("Khoảng thời gian hiệu lực không hợp lệ (Ngày kết thúc phải ≥ Ngày bắt đầu).", "danger")
        return redirect(url_for("residents.temporary"))
    if end_date < today_vn():
        flash("Ngày kết thúc không được nhỏ hơn ngày hiện tại.", "danger")
        return redirect(url_for("residents.temporary"))
    if len(addr_dest) < 3 or len(addr_dest) > 255:
        flash("Vui lòng nhập Địa chỉ thường trú / Nơi đến (3–255 ký tự).", "danger")
        return redirect(url_for("residents.temporary"))

    ref_dt = datetime(start_date.year, start_date.month, start_date.day)

    if record_type == TEMP_TYPE_RESIDENCE:
        hh_id = request.form.get("household_id", type=int)
        full_name = " ".join((request.form.get("full_name") or "").strip().split())
        dob = parse_date_vn(request.form.get("date_of_birth") or "")
        gender = (request.form.get("gender") or "").strip()
        cccd = (request.form.get("cccd") or "").strip()

        hh = db.session.get(Household, hh_id) if hh_id else None
        if not hh or hh.status != HOUSEHOLD_ACTIVE:
            flash("Vui lòng chọn căn hộ đang có hộ cư trú.", "danger")
            return redirect(url_for("residents.temporary"))
        ok_fn, msg_fn = validate_full_name(full_name)
        if not ok_fn:
            flash(msg_fn, "danger")
            return redirect(url_for("residents.temporary"))
        if not dob or dob > today_vn():
            flash("Ngày sinh không hợp lệ hoặc lớn hơn ngày hiện tại.", "danger")
            return redirect(url_for("residents.temporary"))
        if gender not in (GENDER_MALE, GENDER_FEMALE):
            flash("Vui lòng chọn Giới tính hợp lệ.", "danger")
            return redirect(url_for("residents.temporary"))

        age = _calc_age(dob) or 0
        if age >= 14:
            ok_c, msg_c = validate_cccd(cccd)
            if not ok_c:
                flash(msg_c, "danger")
                return redirect(url_for("residents.temporary"))
        elif cccd:
            ok_c, msg_c = validate_cccd(cccd)
            if not ok_c:
                flash(msg_c, "danger")
                return redirect(url_for("residents.temporary"))

        guest = None
        if cccd:
            dup = Resident.query.filter(
                Resident.cccd == cccd,
                Resident.residence_status.in_(ACTIVE_RESIDENCE_STATUSES),
            ).first()
            if dup:
                flash("Công dân có Số CCCD này hiện đã có trong danh sách đang cư trú tại tòa nhà.", "danger")
                return redirect(url_for("residents.temporary"))

            # Tái sử dụng resident_id cũ nếu từng là khách tạm trú đã kết thúc (tránh nhân bản dòng & giữ nguyên lịch sử)
            old_guest = (
                Resident.query.join(
                    TemporaryResidence, TemporaryResidence.resident_id == Resident.id
                )
                .filter(
                    Resident.cccd == cccd,
                    Resident.residence_status == RESIDENCE_MOVED_OUT,
                    Resident.is_head.is_(False),
                    TemporaryResidence.record_type == TEMP_TYPE_RESIDENCE,
                )
                .order_by(Resident.id.desc())
                .first()
            )
            if old_guest is not None:
                old_guest.household_id = hh.id
                old_guest.full_name = full_name
                old_guest.date_of_birth = dob
                old_guest.gender = gender
                old_guest.relationship_to_head = "Khách tạm trú"
                old_guest.is_head = False
                old_guest.hometown = addr_dest
                old_guest.residence_status = RESIDENCE_TEMPORARY_RESIDENCE
                old_guest.updated_by = g.current_user.id
                guest = old_guest

        if guest is None:
            guest = Resident(
                household_id=hh.id,
                full_name=full_name,
                date_of_birth=dob,
                gender=gender,
                cccd=cccd or None,
                relationship_to_head="Khách tạm trú",
                is_head=False,
                hometown=addr_dest,
                residence_status=RESIDENCE_TEMPORARY_RESIDENCE,
                created_by=g.current_user.id,
            )
            db.session.add(guest)

        try:
            db.session.flush()
            rec_code = generate_sequence_code("TT", TemporaryResidence, "record_code", sep="_", digits=3, dt=ref_dt)
            db.session.add(
                TemporaryResidence(
                    record_code=rec_code,
                    record_type=TEMP_TYPE_RESIDENCE,
                    household_id=hh.id,
                    resident_id=guest.id,
                    permanent_address_or_destination=addr_dest,
                    start_date=start_date,
                    end_date=end_date,
                    reason=reason or None,
                    status=TEMP_STATUS_ACTIVE,
                    recorded_by=g.current_user.id,
                )
            )
            db.session.commit()
        except SQLAlchemyError:
            db.session.rollback()
            flash("Không thể lưu hồ sơ tạm trú do lỗi dữ liệu hoặc thao tác trùng lặp. Vui lòng thử lại.", "danger")
            return redirect(url_for("residents.temporary"))

        flash(f"Đã khai báo tạm trú ({rec_code}) thành công.", "success")
        return redirect(url_for("residents.temporary"))

    # Tạm vắng
    res_id = request.form.get("resident_id", type=int)
    res = db.session.get(Resident, res_id) if res_id else None
    if not res or res.residence_status != RESIDENCE_PERMANENT or res.household.status != HOUSEHOLD_ACTIVE:
        flash("Vui lòng chọn nhân khẩu thường trú hợp lệ.", "danger")
        return redirect(url_for("residents.temporary"))

    res.residence_status = RESIDENCE_TEMPORARY_ABSENCE
    res.updated_by = g.current_user.id

    try:
        rec_code = generate_sequence_code("TV", TemporaryResidence, "record_code", sep="_", digits=3, dt=ref_dt)
        db.session.add(
            TemporaryResidence(
                record_code=rec_code,
                record_type=TEMP_TYPE_ABSENCE,
                household_id=res.household_id,
                resident_id=res.id,
                permanent_address_or_destination=addr_dest,
                start_date=start_date,
                end_date=end_date,
                reason=reason or None,
                status=TEMP_STATUS_ACTIVE,
                recorded_by=g.current_user.id,
            )
        )
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Không thể lưu hồ sơ tạm vắng do lỗi dữ liệu hoặc thao tác trùng lặp. Vui lòng thử lại.", "danger")
        return redirect(url_for("residents.temporary"))

    flash(f"Đã khai báo tạm vắng ({rec_code}) cho {res.full_name} thành công.", "success")
    return redirect(url_for("residents.temporary"))


@residents_bp.route("/temporary/<int:record_id>/extend", methods=["POST"])
@bqt_required
def extend_temporary(record_id: int):
    """Gia hạn thời gian tạm trú / tạm vắng."""
    sync_expired_temporary_records()
    rec = db.get_or_404(TemporaryResidence, record_id)
    if rec.status != TEMP_STATUS_ACTIVE:
        flash("Hồ sơ đã kết thúc, không thể gia hạn.", "warning")
        return redirect(url_for("residents.temporary"))

    new_end = parse_date_vn(request.form.get("end_date") or "")
    if not new_end or new_end <= rec.end_date or new_end < today_vn():
        flash("Ngày kết thúc mới phải lớn hơn ngày hết hạn hiện tại và không nhỏ hơn ngày hôm nay.", "danger")
        return redirect(url_for("residents.temporary"))

    rec.end_date = new_end
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Không thể gia hạn hồ sơ do lỗi dữ liệu. Vui lòng thử lại.", "danger")
        return redirect(url_for("residents.temporary"))

    flash(f"Đã gia hạn hồ sơ {rec.record_code} đến ngày {format_date_vn(new_end)}.", "success")
    return redirect(url_for("residents.temporary"))


@residents_bp.route("/temporary/<int:record_id>/end", methods=["POST"])
@bqt_required
def end_temporary(record_id: int):
    """Xác nhận kết thúc hồ sơ tạm trú / tạm vắng."""
    sync_expired_temporary_records()
    rec = db.get_or_404(TemporaryResidence, record_id)
    if rec.status != TEMP_STATUS_ACTIVE:
        flash("Hồ sơ này đã được kết thúc trước đó.", "info")
        return redirect(url_for("residents.temporary"))

    rec.end_record(actor_id=g.current_user.id)
    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        flash("Không thể kết thúc hồ sơ do lỗi dữ liệu. Vui lòng thử lại.", "danger")
        return redirect(url_for("residents.temporary"))

    flash(f"Đã xác nhận kết thúc hồ sơ {rec.record_code}.", "success")
    return redirect(url_for("residents.temporary"))


# ==============================================================================
# TRA CỨU ĐA TIÊU CHÍ & XUẤT DANH SÁCH CƯ DÂN, HỘ KHẨU (UC10)
# ==============================================================================


def _filter_search_data(args):
    sync_expired_temporary_records()
    mode = (args.get("mode") or "resident").strip()
    q = (args.get("q") or "").strip().lower()
    floor_str = (args.get("floor") or "").strip()
    apt_num = (args.get("apartment_number") or "").strip().upper()
    res_status = (args.get("residence_status") or "").strip()
    gender = (args.get("gender") or "").strip()
    age_from_raw = (args.get("age_from") or "").strip()
    age_to_raw = (args.get("age_to") or "").strip()
    chg_from_raw = (args.get("change_from") or "").strip()
    chg_to_raw = (args.get("change_to") or "").strip()

    errors: dict[str, str] = {}
    age_from = None
    age_to = None
    if age_from_raw:
        try:
            age_from = int(age_from_raw)
            if age_from < 0:
                errors["age_from"] = "Tuổi không được là số âm."
        except ValueError:
            errors["age_from"] = "Tuổi từ phải là số nguyên."
    if age_to_raw:
        try:
            age_to = int(age_to_raw)
            if age_to < 0:
                errors["age_to"] = "Tuổi không được là số âm."
        except ValueError:
            errors["age_to"] = "Tuổi đến phải là số nguyên."
    if age_from is not None and age_to is not None and age_from > age_to:
        errors["age_from"] = "Tuổi từ không được lớn hơn Tuổi đến."

    chg_from = parse_date_vn(chg_from_raw) if chg_from_raw else None
    chg_to = parse_date_vn(chg_to_raw) if chg_to_raw else None
    if chg_from_raw and not chg_from:
        errors["change_from"] = "Từ ngày sai định dạng."
    if chg_to_raw and not chg_to:
        errors["change_to"] = "Đến ngày sai định dạng."
    if chg_from and chg_to and chg_from > chg_to:
        errors["change_from"] = "Từ ngày không được lớn hơn Đến ngày."

    if errors:
        return [], mode, errors

    if mode == "household":
        changed_hh_ids = None
        if chg_from or chg_to:
            hq = HouseholdHistory.query
            if chg_from:
                hq = hq.filter(HouseholdHistory.change_date >= chg_from)
            if chg_to:
                hq = hq.filter(HouseholdHistory.change_date <= chg_to)
            changed_hh_ids = {h.household_id for h in hq.all()}

            tq = TemporaryResidence.query
            if chg_from:
                tq = tq.filter(TemporaryResidence.start_date >= chg_from)
            if chg_to:
                tq = tq.filter(TemporaryResidence.start_date <= chg_to)
            changed_hh_ids.update(t.household_id for t in tq.all())

        hhs = (
            Household.query.options(
                selectinload(Household.apartment),
                selectinload(Household.residents).selectinload(Resident.temporary_records),
                selectinload(Household.hosted_temp_records).selectinload(TemporaryResidence.resident),
            )
            .join(Apartment, Household.apartment_id == Apartment.id)
            .order_by(Apartment.floor_number.asc(), Apartment.apartment_number.asc())
            .all()
        )
        items = []
        for hh in hhs:
            if floor_str and floor_str not in str(hh.apartment.floor_number) and floor_str.lower() not in hh.apartment.floor.lower():
                continue
            if apt_num and hh.apartment.apartment_number.upper() != apt_num:
                continue
            if res_status:
                if res_status in (HOUSEHOLD_ACTIVE, RESIDENCE_PERMANENT):
                    if hh.status != HOUSEHOLD_ACTIVE:
                        continue
                elif res_status == HOUSEHOLD_MOVED_OUT:
                    if hh.status != HOUSEHOLD_MOVED_OUT:
                        continue
                elif res_status == RESIDENCE_TEMPORARY_RESIDENCE:
                    has_temp_res = hh.status == HOUSEHOLD_ACTIVE and any(
                        tr.record_type == TEMP_TYPE_RESIDENCE and tr.is_effective_active
                        for tr in hh.hosted_temp_records
                    )
                    if not has_temp_res:
                        continue
                elif res_status == RESIDENCE_TEMPORARY_ABSENCE:
                    has_temp_abs = hh.status == HOUSEHOLD_ACTIVE and any(
                        r.residence_status == RESIDENCE_TEMPORARY_ABSENCE
                        for r in hh.residents
                    )
                    if not has_temp_abs:
                        continue
                elif res_status == RESIDENCE_DECEASED:
                    if not any(r.residence_status == RESIDENCE_DECEASED for r in hh.residents):
                        continue
                else:
                    continue
            if changed_hh_ids is not None and hh.id not in changed_hh_ids:
                continue
            head = hh.head_resident
            if q:
                hay = f"{hh.apartment.apartment_number} {hh.household_code} {head.full_name if head else ''} {head.cccd if head and head.cccd else ''}".lower()
                if q not in hay:
                    continue
            items.append(hh)
        return items, mode, {}

    # Mode: Theo Nhân khẩu
    changed_res_ids = None
    if chg_from or chg_to:
        rq = ResidentHistory.query
        if chg_from:
            rq = rq.filter(ResidentHistory.change_date >= chg_from)
        if chg_to:
            rq = rq.filter(ResidentHistory.change_date <= chg_to)
        changed_res_ids = {r.resident_id for r in rq.all()}

        tq = TemporaryResidence.query
        if chg_from:
            tq = tq.filter(TemporaryResidence.start_date >= chg_from)
        if chg_to:
            tq = tq.filter(TemporaryResidence.start_date <= chg_to)
        changed_res_ids.update(t.resident_id for t in tq.all())

    res_list = (
        Resident.query.options(selectinload(Resident.household).selectinload(Household.apartment))
        .join(Household, Resident.household_id == Household.id)
        .join(Apartment, Household.apartment_id == Apartment.id)
        .order_by(Apartment.floor_number.asc(), Apartment.apartment_number.asc(), Resident.id.asc())
        .all()
    )
    items = []
    for r in res_list:
        age = _calc_age(r.date_of_birth)
        if floor_str and floor_str not in str(r.household.apartment.floor_number) and floor_str.lower() not in r.household.apartment.floor.lower():
            continue
        if apt_num and r.household.apartment.apartment_number.upper() != apt_num:
            continue
        if res_status and r.residence_status != res_status:
            continue
        if gender and r.gender != gender:
            continue
        if age_from is not None and (age is None or age < age_from):
            continue
        if age_to is not None and (age is None or age > age_to):
            continue
        if changed_res_ids is not None and r.id not in changed_res_ids:
            continue
        if q:
            hay = f"{r.household.apartment.apartment_number} {r.household.household_code} {r.full_name} {r.cccd or ''}".lower()
            if q not in hay:
                continue
        items.append(r)
    return items, mode, {}


@residents_bp.route("/search", methods=["GET"])
@bqt_required
def search():
    """Tra cứu đa tiêu chí cư dân & hộ khẩu."""
    items, mode, errors = _filter_search_data(request.args)
    return render_template(
        "residents/search.html",
        items=items,
        mode=mode,
        errors=errors,
        filters=request.args,
        calc_age=_calc_age,
    )


@residents_bp.route("/export", methods=["GET"])
@bqt_required
def export_excel():
    """Xuất danh sách cư dân / hộ khẩu định dạng Excel (.xlsx) bàn giao cơ quan chức năng."""
    items, mode, errors = _filter_search_data(request.args)
    if errors or not items:
        flash("Không có dữ liệu phù hợp để xuất tệp Excel.", "warning")
        return redirect(url_for("residents.search", **request.args))

    if mode == "household":
        title = "DANH SÁCH HỘ KHẨU CHUNG CƯ BLUEMOON"
        headers = ["STT", "Số căn hộ – Mã hộ", "Tầng", "Diện tích (m²)", "Chủ hộ", "Số CCCD", "Ngày chuyển đến", "Sĩ số", "Trạng thái"]
        aligns = ["center", "left", "left", "right", "left", "left", "center", "right", "left"]
        rows = []
        for idx, hh in enumerate(items, start=1):
            head = hh.head_resident
            rows.append([
                idx,
                f"{hh.apartment.apartment_number} – {hh.household_code}",
                hh.apartment.floor,
                float(hh.apartment.area_sqm),
                head.full_name if head else "",
                head.cccd if (head and head.cccd) else "",
                format_date_vn(hh.move_in_date),
                hh.active_member_count,
                get_status_label(hh.status),
            ])
    else:
        title = "DANH SÁCH NHÂN KHẨU CƯ TRÚ CHUNG CƯ BLUEMOON"
        headers = ["STT", "Số căn hộ – Mã hộ", "Họ và tên", "Ngày sinh", "Giới tính", "Số CCCD / Định danh", "Quan hệ với chủ hộ", "Trạng thái cư trú"]
        aligns = ["center", "left", "left", "center", "center", "left", "left", "left"]
        rows = []
        for idx, r in enumerate(items, start=1):
            rows.append([
                idx,
                f"{r.household.apartment.apartment_number} – {r.household.household_code}",
                r.full_name,
                format_date_vn(r.date_of_birth) if r.date_of_birth else "—",
                get_status_label(r.gender) if r.gender else "—",
                r.cccd or "Chưa cấp",
                r.relationship_to_head,
                get_status_label(r.residence_status),
            ])

    output = create_styled_workbook(title, headers, rows, col_alignments=aligns)
    fname = f"BlueMoon_DanhSach_{mode}_{today_vn().strftime('%Y%m%d')}.xlsx"
    return send_file(
        output,
        mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        as_attachment=True,
        download_name=fname,
    )


# ==============================================================================
# CỔNG CƯ DÂN: XEM THÔNG TIN HỘ GIA ĐÌNH & NHÂN KHẨU CHỈ ĐỌC (UC11)
# ==============================================================================


@residents_bp.route("/my-household", methods=["GET"])
@resident_required
def my_household():
    """Cư dân xem thông tin căn hộ (diện tích m²) và danh sách nhân khẩu của hộ mình (chỉ đọc)."""
    sync_expired_temporary_records()
    household = (
        Household.query.options(
            selectinload(Household.apartment),
            selectinload(Household.residents).selectinload(Resident.temporary_records),
            selectinload(Household.hosted_temp_records).selectinload(TemporaryResidence.resident),
        )
        .filter_by(id=g.current_user.household_id)
        .first_or_404()
    )
    members_list = household.active_members
    return render_template(
        "residents/my_household.html",
        household=household,
        members=members_list,
    )
