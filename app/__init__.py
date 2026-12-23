"""Application Factory và cấu hình lõi cho Phần mềm BlueMoon v1.0."""

from datetime import datetime, timezone
import os

from flask import (
    Flask,
    abort,
    flash,
    g,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from sqlalchemy import event, func, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import selectinload

from app.config import Config
from app.decorators import login_required
from app.schema_migrations import migrate_legacy_sqlite_schema
from app.models import (
    APT_OCCUPIED,
    APT_VACANT,
    Apartment,
    BillingPeriod,
    HOUSEHOLD_ACTIVE,
    Household,
    INVOICE_PAID,
    INVOICE_PARTIAL,
    INVOICE_PENDING,
    INVOICE_UNPAID,
    Invoice,
    Notification,
    PAYMENT_CONFIRMED,
    PAYMENT_MANDATORY,
    PAYMENT_PENDING,
    PAYMENT_VOLUNTARY,
    Payment,
    PaymentAllocation,
    RESIDENCE_MOVED_OUT,
    RESIDENCE_DECEASED,
    RESIDENCE_TEMPORARY_ABSENCE,
    RESIDENCE_TEMPORARY_RESIDENCE,
    ROLE_BQT,
    ROLE_RESIDENT,
    Resident,
    STATUS_BADGE_CLASSES,
    STATUS_LABELS,
    TemporaryResidence,
    User,
    db,
    sync_expired_temporary_records,
)
from app.utils import (
    api_error,
    format_area,
    format_date_vn,
    format_datetime_vn,
    format_percent,
    format_period_vn,
    format_vnd,
    generate_csrf_token,
    get_status_badge_class,
    get_status_label,
    get_vehicle_status_badge_class,
    get_vehicle_status_label,
    validate_csrf_token,
)

limiter = Limiter(
    key_func=get_remote_address,
    storage_uri="memory://",
    headers_enabled=True,
)


def _register_sqlite_pragmas(app: Flask) -> None:
    """Bắt buộc bật PRAGMA foreign_keys=ON và PRAGMA journal_mode=WAL trên mọi kết nối SQLite."""
    with app.app_context():
        engine = db.engine
        if engine.dialect.name != "sqlite":
            return

        @event.listens_for(engine, "connect")
        def _set_sqlite_pragma(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON;")
            cursor.execute("PRAGMA journal_mode=WAL;")
            cursor.execute("PRAGMA busy_timeout=5000;")
            cursor.close()


def _register_jinja_filters(app: Flask) -> None:
    """Đăng ký các Jinja2 filter chuẩn hóa hiển thị tiếng Việt (SRS Mục 4.2)."""
    app.add_template_filter(format_vnd, "vnd")
    app.add_template_filter(format_area, "area")
    app.add_template_filter(format_percent, "pct")
    app.add_template_filter(format_date_vn, "date_vn")
    app.add_template_filter(format_datetime_vn, "datetime_vn")
    app.add_template_filter(format_period_vn, "period_vn")
    app.add_template_filter(get_status_label, "status_label")
    app.add_template_filter(get_status_badge_class, "status_badge")
    app.add_template_filter(get_vehicle_status_label, "vehicle_status_label")
    app.add_template_filter(get_vehicle_status_badge_class, "vehicle_status_badge")


def _register_request_hooks(app: Flask) -> None:
    """Nạp phiên người dùng, kiểm tra timeout 30 phút, thu hồi tài khoản hết hiệu lực & kiểm tra CSRF."""

    @app.before_request
    def _load_user_and_check_csrf():
        if request.endpoint == "static":
            return None

        g.current_user = None
        user_id = session.get("user_id")
        now_ts = int(datetime.now(timezone.utc).timestamp())
        timeout_seconds = app.config.get("SESSION_TIMEOUT_MINUTES", 30) * 60

        if user_id is not None:
            last_activity = session.get("last_activity")
            if last_activity is not None and (now_ts - int(last_activity)) > timeout_seconds:
                session.clear()
                if request.endpoint not in ("index", "landing", "auth.login", "health"):
                    flash(
                        "Phiên làm việc đã hết hạn do không thao tác. Vui lòng đăng nhập lại.",
                        "warning",
                    )
                    return redirect(url_for("auth.login"))
            else:
                user = db.session.get(User, user_id)
                if user is None or not user.is_valid_session_user():
                    session.clear()
                    if request.endpoint not in ("index", "landing", "auth.login", "health"):
                        flash(
                            "Tài khoản của bạn đã hết hiệu lực truy cập hoặc hộ gia đình đã chuyển đi.",
                            "danger",
                        )
                        return redirect(url_for("auth.login"))
                else:
                    g.current_user = user
                    session["last_activity"] = now_ts
                    session.modified = True

        if request.method in ("POST", "PUT", "PATCH", "DELETE") and request.path != "/health":
            if not validate_csrf_token():
                abort(400)

        return None

    @app.context_processor
    def _inject_global_context():
        user = getattr(g, "current_user", None)
        unread_notif_count = 0
        pending_mandatory_count = 0
        pending_voluntary_count = 0
        if user is not None and user.role == ROLE_RESIDENT and user.household_id:
            unread_notif_count = (
                db.session.query(func.count(Notification.id))
                .filter(
                    Notification.household_id == user.household_id,
                    Notification.is_read.is_(False),
                )
                .scalar()
                or 0
            )
        elif user is not None and user.role == ROLE_BQT:
            pending_mandatory_count = (
                db.session.query(func.count(Payment.id))
                .filter(
                    Payment.status == PAYMENT_PENDING,
                    Payment.payment_type == PAYMENT_MANDATORY,
                )
                .scalar()
                or 0
            )
            pending_voluntary_count = (
                db.session.query(func.count(Payment.id))
                .filter(
                    Payment.status == PAYMENT_PENDING,
                    Payment.payment_type == PAYMENT_VOLUNTARY,
                )
                .scalar()
                or 0
            )
        return {
            "current_user": user,
            "csrf_token": generate_csrf_token,
            "unread_notif_count": unread_notif_count,
            "pending_mandatory_count": pending_mandatory_count,
            "pending_voluntary_count": pending_voluntary_count,
            "ROLE_BQT": ROLE_BQT,
            "ROLE_RESIDENT": ROLE_RESIDENT,
            "STATUS_LABELS": STATUS_LABELS,
            "STATUS_BADGE_CLASSES": STATUS_BADGE_CLASSES,
            "app_name": "BlueMoon v2.0",
        }


def _register_error_handlers(app: Flask) -> None:
    """Chuẩn hóa xử lý lỗi HTTP 400/403/404/429/500 và lỗi giao dịch CSDL."""

    def _is_json():
        return request.path.startswith("/api/") or (
            request.headers.get("X-Requested-With") == "XMLHttpRequest"
        )

    @app.errorhandler(400)
    def handle_400(_err):
        if _is_json():
            return api_error("Yêu cầu không hợp lệ hoặc thiếu mã bảo mật CSRF.", 400)
        flash("Phiên biểu mẫu không hợp lệ hoặc đã hết hạn. Vui lòng thử lại.", "danger")
        return redirect(request.referrer or url_for("index"))

    @app.errorhandler(403)
    def handle_403(_err):
        if _is_json():
            return api_error("Bạn không có quyền truy cập tài nguyên này.", 403)
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def handle_404(_err):
        if _is_json():
            return api_error("Không tìm thấy tài nguyên yêu cầu.", 404)
        return render_template("errors/404.html"), 404

    @app.errorhandler(413)
    def handle_413(_err):
        max_mb = app.config.get("MAX_UPLOAD_MB", 5)
        msg = f"Dung lượng tệp tải lên vượt quá giới hạn tối đa {max_mb} MB. Vui lòng chọn tệp nhỏ hơn."
        if _is_json():
            return api_error(msg, 413)
        flash(msg, "danger")
        return redirect(request.referrer or url_for("dashboard"))

    @app.errorhandler(429)
    def handle_429(_err):
        msg = "Bạn đã thao tác quá số lần cho phép. Vui lòng thử lại sau 15 phút."
        if _is_json():
            return api_error(msg, 429)
        return render_template("errors/429.html", message=msg), 429

    @app.errorhandler(500)
    def handle_500(_err):
        db.session.rollback()
        if _is_json():
            return api_error("Đã xảy ra lỗi hệ thống. Dữ liệu đã được hoàn tác an toàn.", 500)
        return render_template("errors/500.html"), 500

    @app.errorhandler(SQLAlchemyError)
    def handle_sqlalchemy_error(_err):
        db.session.rollback()
        if _is_json():
            return api_error("Lỗi kết nối hoặc toàn vẹn cơ sở dữ liệu.", 500)
        return render_template("errors/500.html"), 500


def _register_core_routes(app: Flask) -> None:
    """Đăng ký các route lõi: /health, / và /dashboard theo vai trò."""

    @app.route("/health", methods=["GET"])
    def health():
        try:
            db.session.execute(text("SELECT 1"))
            fk_row = db.session.execute(text("PRAGMA foreign_keys;")).fetchone()
            wal_row = db.session.execute(text("PRAGMA journal_mode;")).fetchone()
            return jsonify(
                {
                    "status": "ok",
                    "app": "BlueMoon v2.0",
                    "database": "connected",
                    "foreign_keys": int(fk_row[0]) if fk_row else None,
                    "journal_mode": str(wal_row[0]) if wal_row else None,
                }
            ), 200
        except Exception as exc:
            return jsonify({"status": "error", "detail": str(exc)}), 500

    @app.route("/", methods=["GET"])
    def index():
        return render_template("landing.html")

    @app.route("/home", methods=["GET"])
    def landing():
        return render_template("landing.html")

    @app.route("/dashboard", methods=["GET"])
    @login_required
    def dashboard():
        sync_expired_temporary_records()
        user = g.current_user
        if user.role == ROLE_BQT:
            total_apartments = Apartment.query.filter_by(is_deleted=False).count()
            occupied_apartments = Apartment.query.filter(
                Apartment.is_deleted.is_(False),
                Apartment.status == APT_OCCUPIED,
            ).count()
            vacant_apartments = Apartment.query.filter(
                Apartment.is_deleted.is_(False),
                Apartment.status == APT_VACANT,
            ).count()
            active_households = Household.query.filter_by(
                status=HOUSEHOLD_ACTIVE
            ).count()
            active_residents = Resident.query.filter(
                Resident.residence_status.notin_(
                    [RESIDENCE_MOVED_OUT, RESIDENCE_DECEASED]
                )
            ).count()
            pending_payments = Payment.query.filter_by(status=PAYMENT_PENDING).count()

            latest_period = BillingPeriod.query.order_by(
                BillingPeriod.year.desc(), BillingPeriod.month.desc()
            ).first()
            latest_expected = 0
            latest_collected = 0
            latest_unpaid_count = 0
            debt_breakdown = {
                "total": 0,
                "paid": {"count": 0, "pct": 0.0},
                "partial": {"count": 0, "pct": 0.0},
                "pending": {"count": 0, "pct": 0.0},
                "unpaid": {"count": 0, "pct": 0.0},
            }
            invoices_by_hh: dict[int, Invoice] = {}
            if latest_period:
                invoices = (
                    Invoice.query.options(
                        selectinload(Invoice.items),
                        selectinload(Invoice.allocations).selectinload(
                            PaymentAllocation.payment
                        ),
                    )
                    .filter_by(billing_period_id=latest_period.id)
                    .all()
                )
                invoices_by_hh = {inv.household_id: inv for inv in invoices}
                latest_expected = sum(inv.total_amount for inv in invoices)
                latest_collected = sum(inv.paid_amount for inv in invoices)
                latest_unpaid_count = sum(
                    1 for inv in invoices if inv.status != INVOICE_PAID
                )
                total_inv = len(invoices)
                debt_breakdown["total"] = total_inv
                if total_inv > 0:
                    for key, status_val in [
                        ("paid", INVOICE_PAID),
                        ("partial", INVOICE_PARTIAL),
                        ("pending", INVOICE_PENDING),
                        ("unpaid", INVOICE_UNPAID),
                    ]:
                        cnt = sum(1 for inv in invoices if inv.status == status_val)
                        debt_breakdown[key] = {
                            "count": cnt,
                            "pct": round(cnt / total_inv * 100, 1),
                        }

            collection_rate = (
                round(latest_collected / latest_expected * 100, 1)
                if latest_expected > 0
                else 0.0
            )
            latest_debt = max(0, latest_expected - latest_collected)
            recent_pending_payments = (
                Payment.query.filter_by(status=PAYMENT_PENDING)
                .order_by(Payment.created_at.asc())
                .limit(6)
                .all()
            )

            # Dữ liệu thật 30 tầng cho Sa bàn 3D BlueMoon & Mặt bằng từng tầng
            all_apartments = (
                Apartment.query.options(
                    selectinload(Apartment.households)
                    .selectinload(Household.residents)
                    .selectinload(Resident.temporary_records),
                    selectinload(Apartment.households)
                    .selectinload(Household.hosted_temp_records)
                    .selectinload(TemporaryResidence.resident),
                )
                .filter_by(is_deleted=False)
                .order_by(Apartment.floor_number.asc(), Apartment.apartment_number.asc())
                .all()
            )

            voluntary_rows = (
                db.session.query(
                    Payment.household_id,
                    func.coalesce(func.sum(Payment.amount), 0),
                    func.count(Payment.id),
                )
                .filter(
                    Payment.payment_type == PAYMENT_VOLUNTARY,
                    Payment.status == PAYMENT_CONFIRMED,
                )
                .group_by(Payment.household_id)
                .all()
            )
            voluntary_by_hh = {
                hh_id: {"amount": int(total_amt or 0), "count": int(cnt or 0)}
                for hh_id, total_amt, cnt in voluntary_rows
            }

            diorama_floors: dict[str, list[dict]] = {}
            for apt in all_apartments:
                hh = apt.active_household
                apt_num = apt.apartment_number
                area_str = format_area(apt.area_sqm)

                if hh is None:
                    apt_obj = {
                        "code": apt_num,
                        "floor": apt.floor,
                        "floor_number": apt.floor_number,
                        "area": area_str + " m²",
                        "occupied": False,
                        "owner": "Căn hộ trống",
                        "household_code": "",
                        "phone": "",
                        "members_count": 0,
                        "res_alert": "",
                        "status": "VACANT",
                        "status_label": "Trống",
                        "total_vnd": "0 ₫",
                        "paid_vnd": "0 ₫",
                        "debt_vnd": "0 ₫",
                        "pending_vnd": "0 ₫",
                        "remaining_debt": 0,
                        "fund_vnd": "0 ₫",
                        "fund_amount": 0,
                        "reconcile_url": url_for("payments.reconcile_mandatory"),
                        "household_url": url_for("residents.households", q=apt_num),
                        "members_url": url_for("residents.members"),
                        "status_url": url_for("reports.household_status", q=apt_num),
                    }
                else:
                    head = hh.head_resident
                    members = hh.active_members
                    temp_res_cnt = sum(
                        1 for m in members if m.residence_status == RESIDENCE_TEMPORARY_RESIDENCE
                    )
                    temp_abs_cnt = sum(
                        1 for m in members if m.residence_status == RESIDENCE_TEMPORARY_ABSENCE
                    )
                    alerts = []
                    if temp_res_cnt:
                        alerts.append(f"{temp_res_cnt} tạm trú")
                    if temp_abs_cnt:
                        alerts.append(f"{temp_abs_cnt} tạm vắng")

                    inv = invoices_by_hh.get(hh.id)
                    if inv is not None:
                        inv_status = inv.status
                        inv_total = int(inv.total_amount)
                        inv_paid = int(inv.paid_amount)
                        inv_pending = int(inv.pending_amount)
                        inv_debt = int(inv.remaining_debt)
                    else:
                        inv_status = "NO_INVOICE"
                        inv_total = inv_paid = inv_pending = inv_debt = 0

                    vol = voluntary_by_hh.get(hh.id, {"amount": 0, "count": 0})
                    rec_params = {"lookup_apt": apt_num}
                    if latest_period:
                        rec_params["lookup_period_id"] = latest_period.id
                    if inv_status == INVOICE_PENDING:
                        rec_params["apt"] = apt_num
                        rec_params["status"] = PAYMENT_PENDING

                    apt_obj = {
                        "code": apt_num,
                        "floor": apt.floor,
                        "floor_number": apt.floor_number,
                        "area": area_str + " m²",
                        "occupied": True,
                        "owner": head.full_name if head else hh.household_code,
                        "household_code": hh.household_code,
                        "phone": hh.contact_phone or "",
                        "members_count": len(members),
                        "res_alert": " · ".join(alerts),
                        "status": inv_status,
                        "status_label": (
                            "Chưa chốt kỳ"
                            if inv_status == "NO_INVOICE"
                            else get_status_label(inv_status)
                        ),
                        "total_vnd": format_vnd(inv_total) + " ₫",
                        "paid_vnd": format_vnd(inv_paid) + " ₫",
                        "debt_vnd": format_vnd(inv_debt) + " ₫",
                        "pending_vnd": format_vnd(inv_pending) + " ₫",
                        "remaining_debt": inv_debt,
                        "fund_vnd": format_vnd(vol["amount"]) + " ₫",
                        "fund_amount": vol["amount"],
                        "reconcile_url": url_for("payments.reconcile_mandatory", **rec_params),
                        "household_url": url_for("residents.households", q=apt_num),
                        "members_url": url_for("residents.members", household_id=hh.id),
                        "status_url": url_for("reports.household_status", q=apt_num),
                    }

                diorama_floors.setdefault(str(apt.floor_number), []).append(apt_obj)

            return render_template(
                "dashboard.html",
                stats={
                    "total_apartments": total_apartments,
                    "occupied_apartments": occupied_apartments,
                    "vacant_apartments": vacant_apartments,
                    "active_households": active_households,
                    "active_residents": active_residents,
                    "pending_payments": pending_payments,
                    "latest_period": latest_period,
                    "latest_expected": latest_expected,
                    "latest_collected": latest_collected,
                    "latest_debt": latest_debt,
                    "collection_rate": collection_rate,
                    "latest_unpaid_count": latest_unpaid_count,
                    "debt_breakdown": debt_breakdown,
                    "recent_pending_payments": recent_pending_payments,
                    "diorama_floors": diorama_floors,
                },
            )

        # Giao diện tổng quan cho Cư dân (cô lập theo household_id)
        household = user.household
        invoices = (
            Invoice.query.options(
                selectinload(Invoice.items),
                selectinload(Invoice.allocations).selectinload(
                    PaymentAllocation.payment
                ),
            )
            .filter_by(household_id=household.id)
            .order_by(Invoice.id.desc())
            .all()
        )
        total_debt = sum(inv.remaining_debt for inv in invoices)
        pending_amount = int(
            db.session.query(func.coalesce(func.sum(Payment.amount), 0))
            .filter(
                Payment.household_id == household.id,
                Payment.status == PAYMENT_PENDING,
            )
            .scalar()
            or 0
        )
        confirmed_voluntary = sum(
            p.amount
            for p in Payment.query.filter_by(
                household_id=household.id,
                payment_type="VOLUNTARY",
                status=PAYMENT_CONFIRMED,
            ).all()
        )
        recent_notifications = (
            Notification.query.filter_by(household_id=household.id)
            .order_by(Notification.created_at.desc())
            .limit(5)
            .all()
        )

        return render_template(
            "dashboard.html",
            household=household,
            stats={
                "member_count": household.active_member_count if household else 0,
                "total_debt": total_debt,
                "pending_amount": pending_amount,
                "confirmed_voluntary": confirmed_voluntary,
                "recent_notifications": recent_notifications,
            },
        )


def create_app(config_class=Config) -> Flask:
    """Khởi tạo và cấu hình ứng dụng Flask BlueMoon v1.0."""
    app = Flask(
        __name__,
        instance_relative_config=True,
        template_folder="templates",
        static_folder="static",
    )
    app.config.from_object(config_class)

    os.makedirs(app.config["INSTANCE_DIR"], exist_ok=True)
    os.makedirs(app.config["UPLOAD_FOLDER"], exist_ok=True)

    db.init_app(app)
    limiter.init_app(app)

    _register_sqlite_pragmas(app)
    with app.app_context():
        migrate_legacy_sqlite_schema(db.engine)
    _register_jinja_filters(app)
    _register_request_hooks(app)
    _register_error_handlers(app)
    _register_core_routes(app)

    # Đăng ký 07 Blueprint nghiệp vụ (05 phân hệ v1.0 + 02 phân hệ v2.0)
    from app.modules.auth.routes import auth_bp
    from app.modules.residents.routes import residents_bp
    from app.modules.fees.routes import fees_bp
    from app.modules.payments.routes import payments_bp
    from app.modules.reports.routes import reports_bp
    from app.modules.parking.routes import parking_bp
    from app.modules.utilities.routes import utilities_bp

    app.register_blueprint(auth_bp)
    app.register_blueprint(residents_bp)
    app.register_blueprint(fees_bp)
    app.register_blueprint(payments_bp)
    app.register_blueprint(reports_bp)
    app.register_blueprint(parking_bp)
    app.register_blueprint(utilities_bp)

    return app
