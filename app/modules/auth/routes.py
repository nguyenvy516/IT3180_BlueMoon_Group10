"""Blueprint Xác thực & Tài khoản cá nhân — TV1 phụ trách (UC01–UC04)."""

from datetime import datetime, timezone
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
from sqlalchemy import func
from sqlalchemy.exc import IntegrityError

from app import limiter
from app.decorators import login_required
from app.models import (
    Apartment,
    HOUSEHOLD_ACTIVE,
    Household,
    RESIDENT_ACCOUNT_ELIGIBLE_STATUSES,
    ROLE_BQT,
    ROLE_RESIDENT,
    Resident,
    User,
    db,
    sync_expired_temporary_records,
    utc_now,
)
from app.utils import (
    sync_contact_info,
    validate_cccd,
    validate_email,
    validate_full_name,
    validate_password_strength,
    validate_phone,
    validate_username,
)

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")

# Theo dõi số lần đăng nhập sai liên tiếp theo cặp (username_lower, ip) trong 15 phút (SRS Mục 4.1)
_LOGIN_FAIL_WINDOW_SECONDS = 15 * 60
_LOGIN_MAX_CONSECUTIVE_FAILS = 5
_failed_login_tracker: dict[tuple[str, str], list[float]] = {}


def _is_login_locked(username_val: str, remote_ip: str, now_ts: float) -> bool:
    key = (username_val.lower(), remote_ip or "unknown")
    attempts = [ts for ts in _failed_login_tracker.get(key, []) if now_ts - ts <= _LOGIN_FAIL_WINDOW_SECONDS]
    if attempts:
        _failed_login_tracker[key] = attempts
    else:
        _failed_login_tracker.pop(key, None)
    return len(attempts) >= _LOGIN_MAX_CONSECUTIVE_FAILS


def _record_login_failure(username_val: str, remote_ip: str, now_ts: float) -> None:
    key = (username_val.lower(), remote_ip or "unknown")
    attempts = [ts for ts in _failed_login_tracker.get(key, []) if now_ts - ts <= _LOGIN_FAIL_WINDOW_SECONDS]
    attempts.append(now_ts)
    _failed_login_tracker[key] = attempts


def _clear_login_failures(username_val: str, remote_ip: str) -> None:
    _failed_login_tracker.pop((username_val.lower(), remote_ip or "unknown"), None)


def _safe_next_url(next_url: str | None) -> str | None:
    """Chỉ cho phép điều hướng nội bộ (tránh open redirect)."""
    if next_url and next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return None


@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("30 per 15 minutes", methods=["POST"])
def login():
    """UC01: Đăng nhập hệ thống."""
    if getattr(g, "current_user", None) is not None:
        return redirect(url_for("dashboard"))

    errors = {}
    username_val = ""
    next_url = _safe_next_url(request.args.get("next") or request.form.get("next"))

    if request.method == "POST":
        username_val = (request.form.get("username") or "").strip()
        password_val = request.form.get("password") or ""
        remote_ip = request.remote_addr or "unknown"
        now_ts = datetime.now(timezone.utc).timestamp()

        if not username_val:
            errors["username"] = "Vui lòng nhập Tên đăng nhập."
        if not password_val:
            errors["password"] = "Vui lòng nhập Mật khẩu."

        if not errors and _is_login_locked(username_val, remote_ip, now_ts):
            errors["general"] = (
                "Tài khoản tạm thời bị khóa do đăng nhập sai quá 5 lần liên tiếp. "
                "Vui lòng thử lại sau 15 phút."
            )

        if not errors:
            user = User.query.filter(
                func.lower(User.username) == username_val.lower()
            ).first()
            # Luôn kiểm tra mật khẩu trước để tránh lộ trạng thái tồn tại tài khoản (Account Enumeration)
            if user is None or not user.check_password(password_val):
                _record_login_failure(username_val, remote_ip, now_ts)
                errors["general"] = "Tên đăng nhập hoặc mật khẩu không chính xác."
            elif not user.is_valid_session_user():
                errors["general"] = (
                    "Tài khoản của bạn đã hết hiệu lực sử dụng "
                    "(hộ gia đình đã chuyển đi hoặc tài khoản bị vô hiệu hóa)."
                )
            else:
                _clear_login_failures(username_val, remote_ip)
                session.clear()
                session.permanent = True
                session["user_id"] = user.id
                session["last_activity"] = int(now_ts)
                user.last_login_at = utc_now()
                db.session.commit()
                flash(f"Chào mừng {user.full_name} đã đăng nhập hệ thống.", "success")
                return redirect(next_url or url_for("dashboard"))

    return render_template(
        "landing.html",
        auto_open_login=True,
        errors=errors,
        username=username_val,
        next_url=next_url or "",
    )


@auth_bp.route("/logout", methods=["POST"])
@login_required
def logout():
    """UC04: Đăng xuất khỏi hệ thống."""
    session.clear()
    flash("Bạn đã đăng xuất khỏi hệ thống an toàn.", "info")
    return redirect(url_for("index"))


@auth_bp.route("/register", methods=["GET", "POST"])
@limiter.limit("10 per 15 minutes", methods=["POST"])
def register():
    """UC02: Tự đăng ký tài khoản cư dân (đối chiếu Căn hộ + CCCD, kế thừa Họ tên & kích hoạt ngay)."""
    if getattr(g, "current_user", None) is not None:
        return redirect(url_for("dashboard"))

    errors: dict[str, str] = {}
    form_data = {
        "apartment_number": "",
        "cccd": "",
        "phone": "",
        "email": "",
        "username": "",
    }

    if request.method == "POST":
        sync_expired_temporary_records()
        apartment_number = (request.form.get("apartment_number") or "").strip().upper()
        cccd = (request.form.get("cccd") or "").strip()
        phone = (request.form.get("phone") or "").strip()
        email = (request.form.get("email") or "").strip()
        username = (request.form.get("username") or "").strip()
        password = request.form.get("password") or ""
        confirm_password = request.form.get("confirm_password") or ""

        form_data = {
            "apartment_number": apartment_number,
            "cccd": cccd,
            "phone": phone,
            "email": email,
            "username": username,
        }

        # Bước 5 & 6: Kiểm tra bắt buộc và định dạng chuẩn SRS
        if not apartment_number:
            errors["apartment_number"] = "Vui lòng nhập Số căn hộ."

        if not cccd:
            errors["cccd"] = "Vui lòng nhập Số CCCD."
        else:
            ok, msg = validate_cccd(cccd)
            if not ok:
                errors["cccd"] = msg

        if not phone:
            errors["phone"] = "Vui lòng nhập Số điện thoại."
        else:
            ok, msg = validate_phone(phone)
            if not ok:
                errors["phone"] = msg

        if not email:
            errors["email"] = "Vui lòng nhập địa chỉ Email."
        else:
            ok, msg = validate_email(email)
            if not ok:
                errors["email"] = msg

        if not username:
            errors["username"] = "Vui lòng nhập Tên đăng nhập."
        else:
            ok, msg = validate_username(username)
            if not ok:
                errors["username"] = msg

        if not password:
            errors["password"] = "Vui lòng nhập Mật khẩu."
        else:
            ok, msg = validate_password_strength(password)
            if not ok:
                errors["password"] = msg

        if not confirm_password:
            errors["confirm_password"] = "Vui lòng nhập Xác nhận mật khẩu."
        elif password and confirm_password != password:
            errors["confirm_password"] = "Xác nhận mật khẩu không trùng khớp."

        # Bước 7: Kiểm tra duy nhất Tên đăng nhập và Email
        if "username" not in errors:
            if User.query.filter(func.lower(User.username) == username.lower()).first():
                errors["username"] = "Tên đăng nhập này đã tồn tại trong hệ thống."

        if "email" not in errors:
            if User.query.filter(
                func.lower(User.email) == email.lower(),
                User.is_active.is_(True),
            ).first():
                errors["email"] = "Email này đã được sử dụng cho một tài khoản đang hoạt động khác."

        # Bước 8: Đối chiếu tự động Căn hộ -> Hộ đang cư trú -> Nhân khẩu (Thường trú / Tạm vắng) -> Chưa có TK hoạt động
        matched_household = None
        matched_resident = None
        if not errors:
            apt = Apartment.query.filter(
                func.upper(Apartment.apartment_number) == apartment_number,
                Apartment.is_deleted.is_(False),
            ).first()
            if apt is None or apt.active_household is None:
                errors["apartment_number"] = (
                    "Số căn hộ không tồn tại hoặc hiện không có hộ gia đình đang cư trú. "
                    "Vui lòng kiểm tra lại hoặc liên hệ Ban quản trị."
                )
            else:
                matched_household = apt.active_household
                existing_active_acc = User.query.filter_by(
                    household_id=matched_household.id,
                    role=ROLE_RESIDENT,
                    is_active=True,
                ).first()
                if existing_active_acc is not None:
                    errors["apartment_number"] = (
                        "Căn hộ này đã có tài khoản đại diện đang hoạt động "
                        "(mỗi căn hộ chỉ được đăng ký tối đa 01 tài khoản)."
                    )
                else:
                    matched_resident = Resident.query.filter(
                        Resident.household_id == matched_household.id,
                        Resident.cccd == cccd,
                        Resident.residence_status.in_(RESIDENT_ACCOUNT_ELIGIBLE_STATUSES),
                    ).first()
                    if matched_resident is None:
                        errors["cccd"] = (
                            f"Số CCCD không khớp với nhân khẩu thường trú/tạm vắng tại căn hộ {apartment_number}. "
                            "Vui lòng kiểm tra lại hoặc liên hệ Ban quản trị cập nhật hồ sơ."
                        )

        # Bước 9: Tạo tài khoản kế thừa Họ tên chuẩn từ hồ sơ nhân khẩu, kích hoạt ngay & đồng bộ SSOT
        if not errors and matched_household and matched_resident:
            rounds = current_app.config.get("BCRYPT_LOG_ROUNDS", 12)
            new_user = User(
                username=username,
                role=ROLE_RESIDENT,
                full_name=matched_resident.full_name,
                phone=phone,
                email=email,
                household_id=matched_household.id,
                resident_id=matched_resident.id,
                is_active=True,
            )
            new_user.set_password(password, rounds=rounds)
            db.session.add(new_user)
            sync_contact_info(
                user=new_user,
                resident=matched_resident,
                household=matched_household,
                phone=phone,
                email=email,
            )
            try:
                db.session.commit()
            except IntegrityError:
                db.session.rollback()
                errors["username"] = (
                    "Không thể tạo tài khoản do tên đăng nhập, email hoặc căn hộ vừa được đăng ký đồng thời. Vui lòng thử lại."
                )
            else:
                flash(
                    "Đăng ký và kích hoạt tài khoản thành công. Bạn có thể đăng nhập ngay.",
                    "success",
                )
                return redirect(url_for("auth.login"))

    return render_template(
        "auth/register.html",
        errors=errors,
        form_data=form_data,
    )


@auth_bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    """UC03 (Luồng 1): Xem & cập nhật thông tin cá nhân kèm đồng bộ Single Source of Truth."""
    user = g.current_user
    errors: dict[str, str] = {}
    form_data = {
        "full_name": user.full_name,
        "phone": user.phone,
        "email": user.email,
    }

    if request.method == "POST":
        phone = (request.form.get("phone") or "").strip()
        email = (request.form.get("email") or "").strip()
        full_name = (
            (request.form.get("full_name") or "").strip()
            if user.role == ROLE_BQT
            else user.full_name
        )

        form_data = {"full_name": full_name, "phone": phone, "email": email}

        if user.role == ROLE_BQT:
            full_name = " ".join(full_name.split())
            form_data["full_name"] = full_name
            if not full_name:
                errors["full_name"] = "Vui lòng nhập Họ và tên."
            else:
                ok_name, msg_name = validate_full_name(full_name)
                if not ok_name:
                    errors["full_name"] = msg_name

        if not phone:
            errors["phone"] = "Vui lòng nhập Số điện thoại."
        else:
            ok_phone, msg_phone = validate_phone(phone)
            if not ok_phone:
                errors["phone"] = msg_phone

        if not email:
            errors["email"] = "Vui lòng nhập địa chỉ Email."
        else:
            ok_email, msg_email = validate_email(email)
            if not ok_email:
                errors["email"] = msg_email
            else:
                dup_email = User.query.filter(
                    func.lower(User.email) == email.lower(),
                    User.is_active.is_(True),
                    User.id != user.id,
                ).first()
                if dup_email is not None:
                    errors["email"] = "Email mới đã tồn tại trên một tài khoản đang hoạt động khác."

        if not errors:
            sync_contact_info(
                user=user,
                resident=user.resident if user.role == ROLE_RESIDENT else None,
                household=user.household if user.role == ROLE_RESIDENT else None,
                phone=phone,
                email=email,
                full_name=full_name if user.role == ROLE_BQT else None,
            )
            db.session.commit()
            flash("Cập nhật thông tin cá nhân thành công.", "success")
            return redirect(url_for("auth.profile"))

    return render_template(
        "auth/profile.html",
        active_tab="profile",
        profile_errors=errors,
        profile_data=form_data,
        password_errors={},
    )


@auth_bp.route("/change-password", methods=["GET", "POST"])
@login_required
def change_password():
    """UC03 (Luồng 2): Đổi mật khẩu bảo mật cho tài khoản đang đăng nhập."""
    user = g.current_user
    errors: dict[str, str] = {}

    if request.method == "POST":
        current_pw = request.form.get("current_password") or ""
        new_pw = request.form.get("new_password") or ""
        confirm_pw = request.form.get("confirm_new_password") or ""

        if not current_pw:
            errors["current_password"] = "Vui lòng nhập Mật khẩu hiện tại."
        elif not user.check_password(current_pw):
            errors["current_password"] = "Mật khẩu hiện tại không đúng."

        if not new_pw:
            errors["new_password"] = "Vui lòng nhập Mật khẩu mới."
        else:
            ok_pw, msg_pw = validate_password_strength(new_pw)
            if not ok_pw:
                errors["new_password"] = msg_pw
            elif current_pw and new_pw == current_pw:
                errors["new_password"] = "Mật khẩu mới phải khác với Mật khẩu hiện tại."

        if not confirm_pw:
            errors["confirm_new_password"] = "Vui lòng nhập Xác nhận mật khẩu mới."
        elif new_pw and confirm_pw != new_pw:
            errors["confirm_new_password"] = "Xác nhận mật khẩu mới không trùng khớp."

        if not errors:
            rounds = current_app.config.get("BCRYPT_LOG_ROUNDS", 12)
            user.set_password(new_pw, rounds=rounds)
            db.session.commit()
            flash("Đổi mật khẩu thành công.", "success")
            return redirect(url_for("auth.profile"))

    return render_template(
        "auth/profile.html",
        active_tab="password",
        profile_errors={},
        profile_data={
            "full_name": user.full_name,
            "phone": user.phone,
            "email": user.email,
        },
        password_errors=errors,
    )
