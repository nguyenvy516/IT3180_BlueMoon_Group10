"""Blueprint Quản lý khoản thu & Thông báo thu phí — TV3 phụ trách (UC12–UC14)."""

from flask import Blueprint, render_template

from app.decorators import bqt_required

fees_bp = Blueprint("fees", __name__, url_prefix="/fees")


@fees_bp.route("/categories", methods=["GET"])
@bqt_required
def categories():
    """UC12: Quản lý danh mục khoản thu (Phí bắt buộc & Đóng góp tự nguyện)."""
    return render_template(
        "fees/placeholder.html",
        section="Khoản thu & Thông báo",
        icon="bi-tags",
        uc_code="UC12",
        uc_title="Danh mục khoản thu",
        owner="Thành viên 3 (TV3 — Nguyễn Hoàng Oanh)",
        description="Thiết lập phí dịch vụ (2.500–16.500 đ/m²), phí quản lý (>= 7.000 đ/m²) và các đợt vận động đóng góp tự nguyện.",
    )


@fees_bp.route("/billing-periods", methods=["GET"])
@bqt_required
def billing_periods():
    """UC13: Lập và chốt danh sách khoản phí bắt buộc theo kỳ (MM/YYYY)."""
    return render_template(
        "fees/placeholder.html",
        section="Khoản thu & Thông báo",
        icon="bi-calendar2-check",
        uc_code="UC13",
        uc_title="Lập kỳ phí bắt buộc",
        owner="Thành viên 3 (TV3 — Nguyễn Hoàng Oanh)",
        description="Tự động tính Diện tích (m²) × Đơn giá, tổng hợp nợ cũ, xem trước và chốt phiếu phải thu toàn tòa nhà.",
    )


@fees_bp.route("/notifications/send", methods=["GET"])
@bqt_required
def send_notifications():
    """UC14: Phát hành thông báo khoản thu In-app tới các hộ gia đình."""
    return render_template(
        "fees/placeholder.html",
        section="Khoản thu & Thông báo",
        icon="bi-megaphone",
        uc_code="UC14",
        uc_title="Gửi thông báo thu phí",
        owner="Thành viên 3 (TV3 — Nguyễn Hoàng Oanh)",
        description="Phát hành thông báo In-app gắn trực tiếp từng hộ gia đình kèm hướng dẫn tài khoản BQT và bản in phiếu báo phí.",
    )
