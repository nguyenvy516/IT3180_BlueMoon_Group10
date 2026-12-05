"""Middleware bảo mật, phân quyền và cô lập dữ liệu hộ gia đình cho BlueMoon v1.0.

Đáp ứng yêu cầu SRS Mục 4.1:
- Mọi màn hình nghiệp vụ từ UC03 trở đi bắt buộc phải xác thực phiên hợp lệ.
- Ban quản trị (BQT) toàn quyền quản lý dữ liệu toàn chung cư.
- Cư dân (RESIDENT) bị cô lập dữ liệu nghiêm ngặt ở tầng máy chủ theo đúng household_id liên kết.
"""

from functools import wraps
from flask import abort, flash, g, redirect, request, url_for

from app.models import ROLE_BQT, ROLE_RESIDENT
from app.utils import api_error


def _wants_json_response() -> bool:
    """Xác định request hiện tại có kỳ vọng phản hồi JSON (AJAX/API) hay HTML."""
    if request.path.startswith("/api/"):
        return True
    if request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return True
    best = request.accept_mimetypes.best_match(["application/json", "text/html"])
    return (
        best == "application/json"
        and request.accept_mimetypes[best] > request.accept_mimetypes["text/html"]
    )


def login_required(view_func):
    """Yêu cầu người dùng đã đăng nhập với tài khoản còn hiệu lực."""

    @wraps(view_func)
    def wrapped(*args, **kwargs):
        user = getattr(g, "current_user", None)
        if user is None:
            if _wants_json_response():
                return api_error("Phiên đăng nhập không hợp lệ hoặc đã hết hạn.", 401)
            flash("Vui lòng đăng nhập để tiếp tục sử dụng hệ thống.", "warning")
            return redirect(url_for("auth.login", next=request.full_path.rstrip("?")))
        return view_func(*args, **kwargs)

    return wrapped


def role_required(*allowed_roles: str):
    """Yêu cầu người dùng đã đăng nhập và thuộc một trong các vai trò cho phép."""

    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped(*args, **kwargs):
            user = g.current_user
            if user.role not in allowed_roles:
                if _wants_json_response():
                    return api_error("Bạn không có quyền truy cập chức năng này.", 403)
                abort(403)
            return view_func(*args, **kwargs)

        return wrapped

    return decorator


def bqt_required(view_func):
    """Chỉ cho phép tác nhân Ban quản trị (ROLE_BQT) truy cập."""
    return role_required(ROLE_BQT)(view_func)


def resident_required(view_func):
    """Chỉ cho phép tác nhân Cư dân (ROLE_RESIDENT) có mã hộ gia đình hợp lệ truy cập."""

    @wraps(view_func)
    @role_required(ROLE_RESIDENT)
    def wrapped(*args, **kwargs):
        if not g.current_user.household_id:
            if _wants_json_response():
                return api_error("Tài khoản chưa được liên kết hộ gia đình hợp lệ.", 403)
            abort(403)
        return view_func(*args, **kwargs)

    return wrapped


def get_current_household_id() -> int | None:
    """Lấy household_id gắn với phiên đăng nhập hiện tại của Cư dân."""
    user = getattr(g, "current_user", None)
    if user and user.role == ROLE_RESIDENT:
        return user.household_id
    return None


def ensure_household_access(target_household_id: int) -> None:
    """Kiểm tra cô lập dữ liệu: Cư dân chỉ được truy xuất đúng household_id của mình.

    Ban quản trị được phép truy xuất mọi hộ gia đình. Nếu Cư dân truy xuất hộ khác,
    hệ thống ném lỗi HTTP 403 ngay tại tầng máy chủ.
    """
    user = getattr(g, "current_user", None)
    if user is None:
        abort(401)
    if user.role == ROLE_BQT:
        return
    if user.role == ROLE_RESIDENT and user.household_id == int(target_household_id):
        return
    abort(403)


def household_isolated(param_name: str = "household_id"):
    """Decorator kiểm tra tham số route <household_id> để cô lập dữ liệu hộ gia đình."""

    def decorator(view_func):
        @wraps(view_func)
        @login_required
        def wrapped(*args, **kwargs):
            if param_name in kwargs and kwargs[param_name] is not None:
                ensure_household_access(int(kwargs[param_name]))
            return view_func(*args, **kwargs)

        return wrapped

    return decorator
