"""Blueprint Xác thực & Tài khoản cá nhân — TV1 phụ trách (UC01–UC04)."""

from datetime import datetime, timezone
from flask import (
    Blueprint,
    flash,
    g,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from app import limiter
from app.decorators import login_required
from app.models import User, db, utc_now

auth_bp = Blueprint("auth", __name__, url_prefix="/auth")


def _safe_next_url(next_url: str | None) -> str | None:
    """Chỉ cho phép điều hướng nội bộ (tránh open redirect)."""
    if next_url and next_url.startswith("/") and not next_url.startswith("//"):
        return next_url
    return None


@auth_bp.route("/login", methods=["GET", "POST"])
@limiter.limit("5 per 15 minutes", methods=["POST"])
def login():
    """UC01: Đăng nhập hệ thống (Khởi chạy sẵn cho cả 5 thành viên dùng thử)."""
    if getattr(g, "current_user", None) is not None:
        return redirect(url_for("dashboard"))

    errors = {}
    username_val = ""
    next_url = _safe_next_url(request.args.get("next") or request.form.get("next"))

    if request.method == "POST":
        username_val = (request.form.get("username") or "").strip()
        password_val = request.form.get("password") or ""

        if not username_val:
            errors["username"] = "Vui lòng nhập Tên đăng nhập."
        if not password_val:
            errors["password"] = "Vui lòng nhập Mật khẩu."

        if not errors:
            user = User.query.filter_by(username=username_val).first()
            if user is None:
                errors["general"] = "Tên đăng nhập hoặc mật khẩu không chính xác."
            elif not user.is_valid_session_user():
                errors["general"] = (
                    "Tài khoản của bạn đã hết hiệu lực sử dụng "
                    "(hộ gia đình đã chuyển đi hoặc tài khoản bị vô hiệu hóa)."
                )
            elif not user.check_password(password_val):
                errors["general"] = "Tên đăng nhập hoặc mật khẩu không chính xác."
            else:
                session.clear()
                session.permanent = True
                session["user_id"] = user.id
                session["last_activity"] = int(datetime.now(timezone.utc).timestamp())
                user.last_login_at = utc_now()
                db.session.commit()
                flash(f"Chào mừng {user.full_name} đã đăng nhập hệ thống.", "success")
                return redirect(next_url or url_for("dashboard"))

    return render_template(
        "auth/login.html",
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
    return redirect(url_for("auth.login"))


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    """UC02: Đăng ký tài khoản cư dân (Placeholder cho TV1 hoàn thiện)."""
    if getattr(g, "current_user", None) is not None:
        return redirect(url_for("dashboard"))
    return render_template(
        "auth/register.html",
        uc_code="UC02",
        uc_title="Đăng ký tài khoản cư dân",
        owner="Thành viên 1 (TV1)",
    )


@auth_bp.route("/profile", methods=["GET"])
@login_required
def profile():
    """UC03 (Luồng 1): Xem & cập nhật thông tin cá nhân (Placeholder cho TV1)."""
    return render_template(
        "auth/profile.html",
        uc_code="UC03",
        uc_title="Thông tin tài khoản cá nhân",
        owner="Thành viên 1 (TV1)",
    )


@auth_bp.route("/change-password", methods=["GET"])
@login_required
def change_password():
    """UC03 (Luồng 2): Đổi mật khẩu (Placeholder cho TV1)."""
    return render_template(
        "auth/profile.html",
        uc_code="UC03",
        uc_title="Đổi mật khẩu tài khoản",
        owner="Thành viên 1 (TV1)",
        active_tab="password",
    )
