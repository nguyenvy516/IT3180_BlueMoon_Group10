"""Blueprint Theo dõi & Thống kê báo cáo thu chi — TV5 phụ trách (UC20–UC22)."""

from flask import Blueprint, render_template

from app.decorators import bqt_required

reports_bp = Blueprint("reports", __name__, url_prefix="/reports")


@reports_bp.route("/household-status", methods=["GET"])
@bqt_required
def household_status():
    """UC20: Tra cứu trạng thái đóng phí & đóng góp các hộ."""
    return render_template(
        "reports/placeholder.html",
        section="Thống kê báo cáo",
        icon="bi-card-checklist",
        uc_code="UC20",
        uc_title="Trạng thái đóng phí hộ",
        owner="Thành viên 5 (TV5 — Nguyễn Thị Thảo Vy)",
        description="Tra cứu tức thời số phải nộp, đã xác nhận, còn nợ và tình hình đóng góp của từng hộ gia đình.",
    )


@reports_bp.route("/mandatory-stats", methods=["GET"])
@bqt_required
def mandatory_stats():
    """UC21: Thống kê tình hình thu phí bắt buộc theo kỳ & danh sách hộ còn nợ."""
    return render_template(
        "reports/placeholder.html",
        section="Thống kê báo cáo",
        icon="bi-bar-chart-line",
        uc_code="UC21",
        uc_title="Thống kê phí bắt buộc",
        owner="Thành viên 5 (TV5 — Nguyễn Thị Thảo Vy)",
        description="Tổng hợp số liệu phải thu, thực thu, công nợ tồn đọng, tỷ lệ thu theo kỳ và biểu đồ Chart.js.",
    )


@reports_bp.route("/voluntary-stats", methods=["GET"])
@bqt_required
def voluntary_stats():
    """UC22: Thống kê các khoản đóng góp tự nguyện & Ma trận hộ – quỹ."""
    return render_template(
        "reports/placeholder.html",
        section="Thống kê báo cáo",
        icon="bi-pie-chart",
        uc_code="UC22",
        uc_title="Thống kê đóng góp quỹ",
        owner="Thành viên 5 (TV5 — Nguyễn Thị Thảo Vy)",
        description="Tổng hợp kết quả từng quỹ và bảng ma trận hộ gia đình – quỹ đóng góp kèm xuất Excel / In PDF.",
    )
