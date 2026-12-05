"""Blueprint Quản lý hộ gia đình, căn hộ & nhân khẩu — TV2 phụ trách (UC05–UC11)."""

from flask import Blueprint, g, render_template

from app.decorators import bqt_required, resident_required

residents_bp = Blueprint("residents", __name__, url_prefix="/residents")


@residents_bp.route("/households", methods=["GET"])
@bqt_required
def households():
    """UC05 & UC06: Quản lý hộ gia đình, căn hộ và biến động cấp hộ."""
    return render_template(
        "residents/placeholder.html",
        section="Quản lý dân cư",
        icon="bi-house-door",
        uc_code="UC05 – UC06",
        uc_title="Hộ gia đình & Căn hộ",
        owner="Thành viên 2 (TV2 — Hoàng Đặng Xuân Mỹ)",
        description="Thiết lập hồ sơ căn hộ (diện tích m²), hộ khẩu, ghi nhận chuyển đi, đổi chủ hộ và tách hộ có lưu vết lịch sử.",
    )


@residents_bp.route("/members", methods=["GET"])
@bqt_required
def members():
    """UC07 & UC08: Quản lý nhân khẩu trong hộ & biến động nhân khẩu."""
    return render_template(
        "residents/placeholder.html",
        section="Quản lý dân cư",
        icon="bi-people",
        uc_code="UC07 – UC08",
        uc_title="Nhân khẩu & Biến động",
        owner="Thành viên 2 (TV2 — Hoàng Đặng Xuân Mỹ)",
        description="Tiếp nhận nhân khẩu mới sinh/chuyển đến, cập nhật thông tin định danh và ghi nhận chuyển đi/qua đời theo cơ chế xóa mềm.",
    )


@residents_bp.route("/temporary", methods=["GET"])
@bqt_required
def temporary():
    """UC09: Quản lý đăng ký tạm trú, khai báo tạm vắng."""
    return render_template(
        "residents/placeholder.html",
        section="Quản lý dân cư",
        icon="bi-person-vcard",
        uc_code="UC09",
        uc_title="Tạm trú & Tạm vắng",
        owner="Thành viên 2 (TV2 — Hoàng Đặng Xuân Mỹ)",
        description="Tiếp nhận khai báo tạm trú cho khách đến lưu trú và tạm vắng cho nhân khẩu thường trú có thời hạn.",
    )


@residents_bp.route("/search", methods=["GET"])
@bqt_required
def search():
    """UC10: Tra cứu & Xuất danh sách cư dân, hộ khẩu (Excel / In PDF)."""
    return render_template(
        "residents/placeholder.html",
        section="Quản lý dân cư",
        icon="bi-search",
        uc_code="UC10",
        uc_title="Tra cứu & Xuất danh sách cư dân, hộ khẩu",
        owner="Thành viên 2 (TV2 — Hoàng Đặng Xuân Mỹ)",
        description="Tìm kiếm đa tiêu chí theo hộ gia đình hoặc nhân khẩu và kết xuất danh sách bàn giao cơ quan chức năng.",
    )


@residents_bp.route("/my-household", methods=["GET"])
@resident_required
def my_household():
    """UC11: Cư dân xem thông tin hộ gia đình & nhân khẩu của hộ mình (chỉ đọc)."""
    household = g.current_user.household
    return render_template(
        "residents/placeholder.html",
        section="Cổng thông tin Cư dân",
        icon="bi-house-heart",
        uc_code="UC11",
        uc_title="Thông tin hộ gia đình",
        owner="Thành viên 2 (TV2 — Hoàng Đặng Xuân Mỹ)",
        description=(
            f"Hiển thị chỉ đọc hồ sơ căn hộ {household.apartment.apartment_number} "
            f"(Mã hộ: {household.household_code}, Diện tích: {household.apartment.area_sqm} m²) "
            "và danh sách nhân khẩu thuộc hộ."
        ),
        household=household,
    )
