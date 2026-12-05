"""Blueprint Thanh toán, Đóng góp & Đối soát — TV4 phụ trách (UC15–UC19).

Bao gồm khung Thông báo In-app chạy sẵn (xem danh sách, đọc chi tiết & tự động đánh dấu đã đọc)
để badge đỏ unread_notif_count trên thanh điều hướng hoạt động ngay từ bước khởi tạo.
"""

from flask import Blueprint, flash, redirect, render_template, url_for

from app.decorators import (
    bqt_required,
    ensure_household_access,
    get_current_household_id,
    resident_required,
)
from app.models import Notification, db, utc_now

payments_bp = Blueprint("payments", __name__, url_prefix="/payments")


# ==============================================================================
# KHUNG THÔNG BÁO IN-APP CHẠY SẴN CHO CƯ DÂN (UC15 — LUỒNG 1)
# ==============================================================================


@payments_bp.route("/notifications", methods=["GET"])
@resident_required
def notifications():
    """Danh sách thông báo In-app của hộ gia đình hiện tại (cô lập theo household_id)."""
    hh_id = get_current_household_id()
    items = (
        Notification.query.filter_by(household_id=hh_id)
        .order_by(Notification.created_at.desc())
        .all()
    )
    return render_template("payments/notifications.html", notifications=items)


@payments_bp.route("/notifications/<int:notif_id>", methods=["GET"])
@resident_required
def notification_detail(notif_id: int):
    """Xem chi tiết thông báo và tự động đánh dấu Đã đọc (giảm unread_notif_count)."""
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
    unread_items = Notification.query.filter_by(
        household_id=hh_id, is_read=False
    ).all()
    for item in unread_items:
        item.is_read = True
        item.read_at = now
    if unread_items:
        db.session.commit()
    flash("Đã đánh dấu tất cả thông báo là đã đọc.", "success")
    return redirect(url_for("payments.notifications"))


# ==============================================================================
# CÁC ROUTE PLACEHOLDER CHO TV4 PHÁT TRIỂN TIẾP (UC15–UC19)
# ==============================================================================


@payments_bp.route("/obligations", methods=["GET"])
@resident_required
def obligations():
    """UC15 (Luồng 2): Xem khoản phí bắt buộc, công nợ & đợt đóng góp."""
    return render_template(
        "payments/placeholder.html",
        section="Cổng thông tin Cư dân",
        icon="bi-receipt",
        uc_code="UC15",
        uc_title="Khoản thu & Công nợ",
        owner="Thành viên 4 (TV4)",
        description="Hiển thị bảng kê chi tiết công nợ phí bắt buộc từng kỳ và danh sách các đợt đóng góp tự nguyện.",
    )


@payments_bp.route("/mandatory", methods=["GET"])
@resident_required
def pay_mandatory():
    """UC16: Thanh toán các khoản phí bắt buộc (Chuyển khoản / VietQR)."""
    return render_template(
        "payments/placeholder.html",
        section="Cổng thông tin Cư dân",
        icon="bi-qr-code-scan",
        uc_code="UC16",
        uc_title="Thanh toán phí bắt buộc",
        owner="Thành viên 4 (TV4)",
        description="Chọn kỳ phí còn dư nợ khả dụng, quét mã VietQR động và gửi khai báo giao dịch chờ BQT đối soát.",
    )


@payments_bp.route("/voluntary", methods=["GET"])
@resident_required
def contribute_voluntary():
    """UC17: Tham gia đóng góp tự nguyện."""
    return render_template(
        "payments/placeholder.html",
        section="Cổng thông tin Cư dân",
        icon="bi-heart-fill",
        uc_code="UC17",
        uc_title="Đóng góp tự nguyện",
        owner="Thành viên 4 (TV4)",
        description="Chọn đợt vận động quỹ đang mở, nhập số tiền ủng hộ tùy tâm và gửi khai báo chuyển khoản.",
    )


@payments_bp.route("/history", methods=["GET"])
@resident_required
def history():
    """UC15 (Luồng 3): Lịch sử đóng tiền & Biên lai điện tử."""
    return render_template(
        "payments/placeholder.html",
        section="Cổng thông tin Cư dân",
        icon="bi-clock-history",
        uc_code="UC15",
        uc_title="Lịch sử đóng tiền",
        owner="Thành viên 4 (TV4)",
        description="Theo dõi trạng thái đối soát 2 bước, xem lý do từ chối và in biên lai đối với giao dịch đã xác nhận.",
    )


@payments_bp.route("/reconcile/mandatory", methods=["GET"])
@bqt_required
def reconcile_mandatory():
    """UC18: Ghi nhận thu trực tiếp & Đối soát thanh toán phí bắt buộc."""
    return render_template(
        "payments/placeholder.html",
        section="Thu phí & Đối soát",
        icon="bi-cash-coin",
        uc_code="UC18",
        uc_title="Thu & Đối soát phí",
        owner="Thành viên 4 (TV4)",
        description="Ghi nhận thu tiền mặt/chuyển khoản tại văn phòng và phê duyệt/từ chối giao dịch trực tuyến của cư dân.",
    )


@payments_bp.route("/reconcile/voluntary", methods=["GET"])
@bqt_required
def reconcile_voluntary():
    """UC19: Ghi nhận thu trực tiếp & Đối soát đóng góp tự nguyện."""
    return render_template(
        "payments/placeholder.html",
        section="Thu phí & Đối soát",
        icon="bi-heart",
        uc_code="UC19",
        uc_title="Thu & Đối soát quỹ",
        owner="Thành viên 4 (TV4)",
        description="Ghi nhận ủng hộ trực tiếp tại văn phòng và đối soát xác nhận giao dịch đóng góp từ cổng cư dân.",
    )
