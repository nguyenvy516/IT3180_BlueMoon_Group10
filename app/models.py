"""Lược đồ cơ sở dữ liệu chuẩn hóa (Phương án A) cho Phần mềm BlueMoon v2.0.

Bao gồm:
- 16 bảng chuẩn hóa: kế thừa trọn vẹn 14 bảng v1.0 (UC01–UC22) và bổ sung 02 bảng mới
  cho v2.0 (`vehicles` quản lý phương tiện gửi xe và `utility_bills` thu hộ Điện–Nước–Internet).
- Loại bỏ triệt để cột dư thừa/suy diễn trên `apartments` và `invoices` (sử dụng SQL VIEW
  `v_invoice_summary` kết hợp `@hybrid_property` chuẩn SQLAlchemy).
- Hệ thống CheckConstraint, Partial Unique Index, B-Tree Index và 12 SQLite TRIGGER bảo vệ
  toàn vẹn nghiệp vụ liên bảng ngay tại tầng cơ sở dữ liệu.
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import bcrypt
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy import CheckConstraint, Index, and_, case, event, func, select, text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import selectinload

db = SQLAlchemy()


def utc_now() -> datetime:
    """Trả về thời điểm hiện tại theo UTC (naive UTC để lưu nhất quán trên SQLite)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _today_vn() -> date:
    """Trả về ngày hiện tại theo múi giờ Việt Nam (UTC+7)."""
    return (datetime.now(timezone.utc) + timedelta(hours=7)).date()


# ==============================================================================
# HẰNG SỐ ENUM DÙNG CHUNG TOÀN HỆ THỐNG (MÃ TIẾNG ANH VIẾT HOA)
# ==============================================================================

# Vai trò người dùng (SRS Mục 2.1)
ROLE_BQT = "BQT"
ROLE_RESIDENT = "RESIDENT"

# Trạng thái & loại căn hộ (UC05) — status suy diễn động từ households
APT_VACANT = "VACANT"
APT_OCCUPIED = "OCCUPIED"
APT_TYPE_STANDARD = "STANDARD"
APT_TYPE_PENTHOUSE = "PENTHOUSE"

# Trạng thái hộ gia đình (UC05, UC06)
HOUSEHOLD_ACTIVE = "ACTIVE"
HOUSEHOLD_MOVED_OUT = "MOVED_OUT"

# Giới tính & Trạng thái cư trú nhân khẩu (UC07, UC08, UC09)
GENDER_MALE = "MALE"
GENDER_FEMALE = "FEMALE"

RESIDENCE_PERMANENT = "PERMANENT"
RESIDENCE_TEMPORARY_RESIDENCE = "TEMPORARY_RESIDENCE"
RESIDENCE_TEMPORARY_ABSENCE = "TEMPORARY_ABSENCE"
RESIDENCE_MOVED_OUT = "MOVED_OUT"
RESIDENCE_DECEASED = "DECEASED"

# Nhóm nhân khẩu còn đang hiện diện/tính sĩ số tại căn hộ
ACTIVE_RESIDENCE_STATUSES = (
    RESIDENCE_PERMANENT,
    RESIDENCE_TEMPORARY_RESIDENCE,
    RESIDENCE_TEMPORARY_ABSENCE,
)

# Chỉ nhân khẩu thường trú hoặc tạm vắng (không phải khách tạm trú) mới được đăng ký tài khoản cư dân (UC02)
RESIDENT_ACCOUNT_ELIGIBLE_STATUSES = (
    RESIDENCE_PERMANENT,
    RESIDENCE_TEMPORARY_ABSENCE,
)

# Biến động hộ gia đình & nhân khẩu (UC06, UC08)
CHANGE_HOUSEHOLD_MOVE_OUT = "MOVE_OUT"
CHANGE_HOUSEHOLD_CHANGE_HEAD = "CHANGE_HEAD"
CHANGE_HOUSEHOLD_SPLIT = "SPLIT"

CHANGE_RESIDENT_ADD = "ADD"
CHANGE_RESIDENT_MOVE_OUT = "MOVE_OUT"
CHANGE_RESIDENT_DECEASED = "DECEASED"
CHANGE_RESIDENT_SPLIT = "SPLIT"

# Hồ sơ tạm trú / tạm vắng (UC09)
TEMP_TYPE_RESIDENCE = "TEMPORARY_RESIDENCE"
TEMP_TYPE_ABSENCE = "TEMPORARY_ABSENCE"
TEMP_STATUS_ACTIVE = "ACTIVE"
TEMP_STATUS_ENDED = "ENDED"

# Danh mục khoản thu & kỳ thu phí (UC12, UC13)
FEE_GROUP_MANDATORY = "MANDATORY"
FEE_GROUP_VOLUNTARY = "VOLUNTARY"

FEE_SUBTYPE_SERVICE = "SERVICE"
FEE_SUBTYPE_MANAGEMENT = "MANAGEMENT"
FEE_SUBTYPE_PARKING_MOTORBIKE = "PARKING_MOTORBIKE"
FEE_SUBTYPE_PARKING_CAR = "PARKING_CAR"
FEE_SUBTYPE_ELECTRICITY = "ELECTRICITY"
FEE_SUBTYPE_WATER = "WATER"
FEE_SUBTYPE_INTERNET = "INTERNET"
FEE_SUBTYPE_OTHER = "OTHER"

# Phương pháp tính phí trên danh mục khoản thu & dòng hóa đơn (v2.0)
CALC_METHOD_PER_SQM = "PER_SQM"
CALC_METHOD_PER_VEHICLE = "PER_VEHICLE"
CALC_METHOD_UTILITY_BILL = "UTILITY_BILL"
CALC_METHOD_VOLUNTARY = "VOLUNTARY"

# Phương tiện gửi xe (v2.0)
VEHICLE_TYPE_MOTORBIKE = "MOTORBIKE"
VEHICLE_TYPE_CAR = "CAR"
VEHICLE_ACTIVE = "ACTIVE"
VEHICLE_INACTIVE = "INACTIVE"

# Thu hộ tiện ích Điện - Nước - Internet (v2.0)
UTILITY_ELECTRICITY = "ELECTRICITY"
UTILITY_WATER = "WATER"
UTILITY_INTERNET = "INTERNET"
UTILITY_TYPES = (UTILITY_ELECTRICITY, UTILITY_WATER, UTILITY_INTERNET)

FEE_STATUS_OPEN = "OPEN"
FEE_STATUS_CLOSED = "CLOSED"

PERIOD_STATUS_FINALIZED = "FINALIZED"

# Trạng thái phiếu thu / công nợ kỳ (UC13, UC15, UC20 — suy diễn qua VIEW & hybrid_property)
INVOICE_UNPAID = "UNPAID"
INVOICE_PARTIAL = "PARTIAL"
INVOICE_PENDING = "PENDING"
INVOICE_PAID = "PAID"

# Giao dịch thanh toán & đóng góp (UC16–UC19)
PAYMENT_MANDATORY = "MANDATORY"
PAYMENT_VOLUNTARY = "VOLUNTARY"

CHANNEL_ONLINE = "ONLINE"
CHANNEL_DIRECT = "DIRECT"

METHOD_CASH = "CASH"
METHOD_BANK_TRANSFER = "BANK_TRANSFER"
METHOD_VIETQR = "VIETQR"

PAYMENT_PENDING = "PENDING"
PAYMENT_CONFIRMED = "CONFIRMED"
PAYMENT_REJECTED = "REJECTED"

# Thông báo In-app (UC14, UC15)
NOTIF_MANDATORY = "MANDATORY"
NOTIF_VOLUNTARY = "VOLUNTARY"

# Từ điển nhãn tiếng Việt hiển thị trên UI (SRS Mục 4.2)
STATUS_LABELS = {
    # Roles
    ROLE_BQT: "Ban quản trị",
    ROLE_RESIDENT: "Cư dân",
    # Apartments
    APT_VACANT: "Trống",
    APT_OCCUPIED: "Đang có hộ ở",
    APT_TYPE_STANDARD: "Căn hộ tiêu chuẩn",
    APT_TYPE_PENTHOUSE: "Penthouse",
    # Households
    HOUSEHOLD_ACTIVE: "Đang cư trú",
    HOUSEHOLD_MOVED_OUT: "Đã chuyển đi",
    # Gender & Residence
    GENDER_MALE: "Nam",
    GENDER_FEMALE: "Nữ",
    RESIDENCE_PERMANENT: "Thường trú",
    RESIDENCE_TEMPORARY_RESIDENCE: "Tạm trú",
    RESIDENCE_TEMPORARY_ABSENCE: "Tạm vắng",
    RESIDENCE_MOVED_OUT: "Đã chuyển đi",
    RESIDENCE_DECEASED: "Qua đời",
    # Household & Resident changes
    CHANGE_HOUSEHOLD_MOVE_OUT: "Hộ chuyển đi",
    CHANGE_HOUSEHOLD_CHANGE_HEAD: "Đổi chủ hộ",
    CHANGE_HOUSEHOLD_SPLIT: "Tách hộ",
    CHANGE_RESIDENT_ADD: "Tiếp nhận nhân khẩu",
    # Temp residence status
    TEMP_STATUS_ACTIVE: "Đang hiệu lực",
    TEMP_STATUS_ENDED: "Đã kết thúc",
    # Fee categories
    FEE_GROUP_MANDATORY: "Phí bắt buộc",
    FEE_GROUP_VOLUNTARY: "Đóng góp tự nguyện",
    FEE_SUBTYPE_SERVICE: "Phí dịch vụ chung cư",
    FEE_SUBTYPE_MANAGEMENT: "Phí quản lý chung cư",
    FEE_SUBTYPE_PARKING_MOTORBIKE: "Phí gửi xe máy",
    FEE_SUBTYPE_PARKING_CAR: "Phí gửi ô tô",
    FEE_SUBTYPE_ELECTRICITY: "Tiền điện (thu hộ)",
    FEE_SUBTYPE_WATER: "Tiền nước (thu hộ)",
    FEE_SUBTYPE_INTERNET: "Tiền Internet (thu hộ)",
    FEE_SUBTYPE_OTHER: "Phí bắt buộc khác",
    CALC_METHOD_PER_SQM: "Theo diện tích (m²)",
    CALC_METHOD_PER_VEHICLE: "Theo phương tiện (xe)",
    CALC_METHOD_UTILITY_BILL: "Thu hộ theo thông báo NCC",
    CALC_METHOD_VOLUNTARY: "Đóng góp tự nguyện",
    VEHICLE_TYPE_MOTORBIKE: "Xe máy",
    VEHICLE_TYPE_CAR: "Ô tô",
    VEHICLE_INACTIVE: "Đã hủy gửi",
    FEE_STATUS_OPEN: "Đang mở",
    FEE_STATUS_CLOSED: "Đã đóng",
    PERIOD_STATUS_FINALIZED: "Đã chốt kỳ thu",
    # Invoices
    INVOICE_UNPAID: "Chưa đóng",
    INVOICE_PARTIAL: "Đóng một phần",
    INVOICE_PENDING: "Chờ BQT xác nhận",
    INVOICE_PAID: "Đã hoàn thành",
    # Payments
    CHANNEL_ONLINE: "Nộp trực tuyến",
    CHANNEL_DIRECT: "Thu trực tiếp tại BQT",
    METHOD_CASH: "Tiền mặt",
    METHOD_BANK_TRANSFER: "Chuyển khoản ngân hàng",
    METHOD_VIETQR: "Quét mã VietQR",
    PAYMENT_PENDING: "Chờ BQT xác nhận",
    PAYMENT_CONFIRMED: "Đã xác nhận",
    PAYMENT_REJECTED: "Bị từ chối",
}

# Bootstrap 5.3 Soft Badges (bg-*-subtle text-*)
STATUS_BADGE_CLASSES = {
    APT_VACANT: "bg-secondary-subtle text-secondary-emphasis",
    APT_OCCUPIED: "bg-primary-subtle text-primary-emphasis",
    HOUSEHOLD_ACTIVE: "bg-success-subtle text-success-emphasis",
    HOUSEHOLD_MOVED_OUT: "bg-secondary-subtle text-secondary-emphasis",
    RESIDENCE_PERMANENT: "bg-success-subtle text-success-emphasis",
    RESIDENCE_TEMPORARY_RESIDENCE: "bg-info-subtle text-info-emphasis",
    RESIDENCE_TEMPORARY_ABSENCE: "bg-warning-subtle text-warning-emphasis",
    RESIDENCE_MOVED_OUT: "bg-secondary-subtle text-secondary-emphasis",
    RESIDENCE_DECEASED: "bg-dark-subtle text-dark-emphasis",
    TEMP_STATUS_ACTIVE: "bg-success-subtle text-success-emphasis",
    TEMP_STATUS_ENDED: "bg-secondary-subtle text-secondary-emphasis",
    FEE_GROUP_MANDATORY: "bg-primary-subtle text-primary-emphasis",
    FEE_GROUP_VOLUNTARY: "bg-info-subtle text-info-emphasis",
    FEE_STATUS_OPEN: "bg-success-subtle text-success-emphasis",
    FEE_STATUS_CLOSED: "bg-secondary-subtle text-secondary-emphasis",
    PERIOD_STATUS_FINALIZED: "bg-primary-subtle text-primary-emphasis",
    INVOICE_UNPAID: "bg-danger-subtle text-danger-emphasis",
    INVOICE_PARTIAL: "bg-warning-subtle text-warning-emphasis",
    INVOICE_PENDING: "bg-warning-subtle text-warning-emphasis",
    INVOICE_PAID: "bg-success-subtle text-success-emphasis",
    PAYMENT_PENDING: "bg-warning-subtle text-warning-emphasis",
    PAYMENT_CONFIRMED: "bg-success-subtle text-success-emphasis",
    PAYMENT_REJECTED: "bg-danger-subtle text-danger-emphasis",
    # Vehicles & Utilities (v2.0)
    VEHICLE_TYPE_MOTORBIKE: "bg-info-subtle text-info-emphasis",
    VEHICLE_TYPE_CAR: "bg-primary-subtle text-primary-emphasis",
    VEHICLE_INACTIVE: "bg-secondary-subtle text-secondary-emphasis",
    UTILITY_ELECTRICITY: "bg-warning-subtle text-warning-emphasis",
    UTILITY_WATER: "bg-info-subtle text-info-emphasis",
    UTILITY_INTERNET: "bg-primary-subtle text-primary-emphasis",
    CALC_METHOD_PER_SQM: "bg-primary-subtle text-primary-emphasis",
    CALC_METHOD_PER_VEHICLE: "bg-info-subtle text-info-emphasis",
    CALC_METHOD_UTILITY_BILL: "bg-warning-subtle text-warning-emphasis",
    CALC_METHOD_VOLUNTARY: "bg-success-subtle text-success-emphasis",
}

# Từ điển nhãn & badge riêng cho trạng thái phương tiện (tránh xung đột key 'ACTIVE' với Household)
VEHICLE_STATUS_LABELS = {
    VEHICLE_ACTIVE: "Đang gửi",
    VEHICLE_INACTIVE: "Đã hủy gửi",
}

VEHICLE_STATUS_BADGE_CLASSES = {
    VEHICLE_ACTIVE: "bg-success-subtle text-success-emphasis",
    VEHICLE_INACTIVE: "bg-secondary-subtle text-secondary-emphasis",
}


# ==============================================================================
# CÁC MODEL CƠ SỞ DỮ LIỆU (16 BẢNG CHUẨN HÓA — v2.0)
# ==============================================================================


class User(db.Model):
    """Tài khoản đăng nhập của Ban quản trị và Cư dân (UC01–UC04).

    Tính nhất quán liên bảng (users.household_id == residents.household_id) được khóa
    bằng SQLite Trigger thông minh (`trg_users_validate_*`), cho phép giữ lịch sử kiểm toán
    của tài khoản cũ đã vô hiệu hóa (`is_active = 0`) khi nhân khẩu tách hộ tại UC06.
    """

    __tablename__ = "users"

    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), nullable=False, index=True)
    full_name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(10), nullable=False)
    email = db.Column(db.String(100), unique=False, nullable=False, index=True)

    household_id = db.Column(
        db.Integer,
        db.ForeignKey("households.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    resident_id = db.Column(
        db.Integer,
        db.ForeignKey("residents.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )

    is_active = db.Column(db.Boolean, nullable=False, default=True, index=True)
    deactivated_at = db.Column(db.DateTime, nullable=True)
    deactivation_reason = db.Column(db.String(255), nullable=True)
    last_login_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    household = db.relationship(
        "Household",
        foreign_keys=[household_id],
        back_populates="users",
    )
    resident = db.relationship(
        "Resident",
        foreign_keys=[resident_id],
        back_populates="user_account",
    )

    __table_args__ = (
        CheckConstraint(
            f"role IN ('{ROLE_BQT}', '{ROLE_RESIDENT}')",
            name="ck_users_role",
        ),
        CheckConstraint(
            f"(role = '{ROLE_BQT}' AND household_id IS NULL AND resident_id IS NULL) OR "
            f"(role = '{ROLE_RESIDENT}' AND household_id IS NOT NULL AND resident_id IS NOT NULL)",
            name="ck_users_role_links",
        ),
        CheckConstraint(
            "(is_active = 1 AND deactivated_at IS NULL) OR "
            "(is_active = 0 AND deactivated_at IS NOT NULL)",
            name="ck_users_active_deactivated_pair",
        ),
        # Mỗi hộ gia đình chỉ có tối đa 01 tài khoản Cư dân đang hoạt động (UC02)
        Index(
            "uq_active_resident_account_per_household",
            "household_id",
            unique=True,
            sqlite_where=text(
                f"role = '{ROLE_RESIDENT}' AND is_active = 1 AND household_id IS NOT NULL"
            ),
        ),
        # Mỗi nhân khẩu chỉ đứng tên tối đa 01 tài khoản Cư dân đang hoạt động
        Index(
            "uq_active_resident_account_per_resident",
            "resident_id",
            unique=True,
            sqlite_where=text(
                f"role = '{ROLE_RESIDENT}' AND is_active = 1 AND resident_id IS NOT NULL"
            ),
        ),
        # Email chỉ duy nhất trong nhóm tài khoản đang hoạt động (cho phép tái sử dụng sau tách hộ/vô hiệu hóa)
        Index(
            "uq_active_user_email",
            text("lower(email)"),
            unique=True,
            sqlite_where=text("is_active = 1"),
        ),
    )

    def set_password(self, plain_password: str, rounds: int = 12) -> None:
        """Băm mật khẩu một chiều bằng bcrypt với cost factor >= 10."""
        effective_rounds = max(10, int(rounds))
        salt = bcrypt.gensalt(rounds=effective_rounds)
        self.password_hash = bcrypt.hashpw(
            plain_password.encode("utf-8"), salt
        ).decode("utf-8")

    def check_password(self, plain_password: str) -> bool:
        """Kiểm tra mật khẩu thuần với chuỗi băm bcrypt đang lưu."""
        if not plain_password or not self.password_hash:
            return False
        try:
            return bcrypt.checkpw(
                plain_password.encode("utf-8"),
                self.password_hash.encode("utf-8"),
            )
        except ValueError:
            return False

    def is_valid_session_user(self) -> bool:
        """Kiểm tra tài khoản còn hiệu lực truy cập theo quy tắc SRS."""
        if not self.is_active:
            return False
        if self.role == ROLE_RESIDENT:
            if not self.household_id or not self.household:
                return False
            if self.household.status != HOUSEHOLD_ACTIVE:
                return False
            if self.resident and (
                self.resident.household_id != self.household_id
                or self.resident.residence_status
                not in RESIDENT_ACCOUNT_ELIGIBLE_STATUSES
            ):
                return False
        return True

    def __repr__(self) -> str:
        return f"<User {self.username} ({self.role})>"


class Apartment(db.Model):
    """Căn hộ chung cư BlueMoon — diện tích m² tính phí; `status` suy diễn động từ `households` (UC05)."""

    __tablename__ = "apartments"

    id = db.Column(db.Integer, primary_key=True)
    apartment_number = db.Column(db.String(20), unique=True, nullable=False, index=True)
    floor = db.Column(db.String(20), nullable=False)
    floor_number = db.Column(db.Integer, nullable=False, index=True)
    area_sqm = db.Column(db.Numeric(8, 2), nullable=False)
    apartment_type = db.Column(
        db.String(20), nullable=False, default=APT_TYPE_STANDARD
    )
    notes = db.Column(db.String(255), nullable=True)
    is_deleted = db.Column(db.Boolean, nullable=False, default=False)
    created_by = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_apartments_created_by",
        ),
        nullable=True,
    )
    updated_by = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_apartments_updated_by",
        ),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    households = db.relationship(
        "Household",
        back_populates="apartment",
        order_by="Household.move_in_date.desc()",
    )

    __table_args__ = (
        CheckConstraint("area_sqm > 0", name="ck_apartments_area_positive"),
        CheckConstraint(
            "floor_number >= 1 AND floor_number <= 30", name="ck_apartments_floor_range"
        ),
        CheckConstraint(
            f"apartment_type IN ('{APT_TYPE_STANDARD}', '{APT_TYPE_PENTHOUSE}')",
            name="ck_apartments_type",
        ),
    )

    @property
    def active_household(self):
        """Trả về hộ gia đình đang cư trú tại căn hộ (nếu có)."""
        return next(
            (h for h in self.households if h.status == HOUSEHOLD_ACTIVE),
            None,
        )

    @hybrid_property
    def status(self) -> str:
        """Trạng thái căn hộ suy diễn trực tiếp từ hộ đang cư trú ('OCCUPIED' | 'VACANT')."""
        return APT_OCCUPIED if self.active_household is not None else APT_VACANT

    @status.expression
    def status(cls):
        active_exists = (
            select(1)
            .where(
                and_(
                    Household.apartment_id == cls.id,
                    Household.status == HOUSEHOLD_ACTIVE,
                )
            )
            .correlate(cls)
            .exists()
        )
        return case((active_exists, APT_OCCUPIED), else_=APT_VACANT)

    def __repr__(self) -> str:
        return f"<Apartment {self.apartment_number} ({self.area_sqm} m2)>"


class Household(db.Model):
    """Hộ gia đình / Hộ khẩu gắn liền với căn hộ tại chung cư BlueMoon (UC05, UC06)."""

    __tablename__ = "households"

    id = db.Column(db.Integer, primary_key=True)
    household_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    apartment_id = db.Column(
        db.Integer,
        db.ForeignKey("apartments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    move_in_date = db.Column(db.Date, nullable=False)
    move_out_date = db.Column(db.Date, nullable=True)
    contact_phone = db.Column(db.String(10), nullable=False)
    contact_email = db.Column(db.String(100), nullable=False)
    status = db.Column(
        db.String(20), nullable=False, default=HOUSEHOLD_ACTIVE, index=True
    )
    notes = db.Column(db.String(255), nullable=True)
    created_by = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_households_created_by",
        ),
        nullable=True,
    )
    updated_by = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_households_updated_by",
        ),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    apartment = db.relationship("Apartment", back_populates="households")
    residents = db.relationship(
        "Resident",
        foreign_keys="Resident.household_id",
        back_populates="household",
    )
    hosted_temp_records = db.relationship(
        "TemporaryResidence",
        foreign_keys="TemporaryResidence.household_id",
        back_populates="household",
    )
    users = db.relationship(
        "User",
        foreign_keys="User.household_id",
        back_populates="household",
    )
    invoices = db.relationship("Invoice", back_populates="household")
    payments = db.relationship("Payment", back_populates="household")
    vehicles = db.relationship(
        "Vehicle",
        back_populates="household",
        order_by="Vehicle.id.asc()",
    )
    utility_bills = db.relationship(
        "UtilityBill",
        back_populates="household",
        order_by="UtilityBill.period_code.desc(), UtilityBill.id.asc()",
    )
    notifications = db.relationship(
        "Notification",
        back_populates="household",
        order_by="Notification.created_at.desc()",
    )

    __table_args__ = (
        CheckConstraint(
            f"status IN ('{HOUSEHOLD_ACTIVE}', '{HOUSEHOLD_MOVED_OUT}')",
            name="ck_households_status",
        ),
        CheckConstraint(
            f"(status = '{HOUSEHOLD_ACTIVE}' AND move_out_date IS NULL) OR "
            f"(status = '{HOUSEHOLD_MOVED_OUT}' AND move_out_date IS NOT NULL)",
            name="ck_households_move_out_pair",
        ),
        # Tại một thời điểm, mỗi căn hộ có tối đa 01 hộ đang cư trú (UC05)
        Index(
            "uq_active_household_per_apartment",
            "apartment_id",
            unique=True,
            sqlite_where=text(f"status = '{HOUSEHOLD_ACTIVE}'"),
        ),
        Index("ix_households_apartment_status", "apartment_id", "status"),
    )

    @property
    def head_resident(self):
        """Trả về Chủ hộ đại diện qua cờ is_head (không tạo vòng lặp FK vật lý)."""
        for r in self.residents:
            if r.is_head and r.residence_status in (
                RESIDENCE_PERMANENT,
                RESIDENCE_TEMPORARY_ABSENCE,
            ):
                return r
        return next((r for r in self.residents if r.is_head), None)

    @property
    def active_members(self):
        """Danh sách nhân khẩu đang hiện diện (gồm cả khách tạm trú tái sử dụng resident_id ở UC09)."""
        seen_ids: set[int] = set()
        members = []
        for r in self.residents:
            if r.residence_status in ACTIVE_RESIDENCE_STATUSES:
                if r.residence_status == RESIDENCE_TEMPORARY_RESIDENCE:
                    # Chỉ tính khách tạm trú khi còn ít nhất 1 hồ sơ tạm trú hiệu lực tại hộ này
                    has_eff = any(
                        tr.household_id == self.id
                        and tr.record_type == TEMP_TYPE_RESIDENCE
                        and tr.is_effective_active
                        for tr in r.temporary_records
                    )
                    if not has_eff:
                        continue
                seen_ids.add(r.id)
                members.append(r)

        for tr in self.hosted_temp_records:
            if (
                tr.record_type == TEMP_TYPE_RESIDENCE
                and tr.is_effective_active
                and tr.resident is not None
                and tr.resident.id not in seen_ids
            ):
                seen_ids.add(tr.resident.id)
                members.append(tr.resident)
        return members

    @property
    def active_member_count(self) -> int:
        """Sĩ số nhân khẩu đang cư trú trong hộ."""
        return len(self.active_members)

    @property
    def active_vehicles(self):
        """Danh sách phương tiện đang đăng ký gửi của hộ gia đình."""
        return [v for v in self.vehicles if v.status == VEHICLE_ACTIVE]

    @property
    def active_motorbike_count(self) -> int:
        """Số lượng xe máy đang gửi của hộ."""
        return sum(
            1
            for v in self.vehicles
            if v.status == VEHICLE_ACTIVE and v.vehicle_type == VEHICLE_TYPE_MOTORBIKE
        )

    @property
    def active_car_count(self) -> int:
        """Số lượng ô tô đang gửi của hộ."""
        return sum(
            1
            for v in self.vehicles
            if v.status == VEHICLE_ACTIVE and v.vehicle_type == VEHICLE_TYPE_CAR
        )

    def __repr__(self) -> str:
        return f"<Household {self.household_code} ({self.status})>"


class Resident(db.Model):
    """Nhân khẩu thuộc hộ gia đình — hỗ trợ cả Thường trú, Tạm trú, Tạm vắng (UC07–UC09)."""

    __tablename__ = "residents"

    id = db.Column(db.Integer, primary_key=True)
    household_id = db.Column(
        db.Integer,
        db.ForeignKey("households.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    full_name = db.Column(db.String(100), nullable=False, index=True)
    # Mọi nhân khẩu (thường trú lẫn tạm trú) đều bắt buộc có ngày sinh và giới tính
    date_of_birth = db.Column(db.Date, nullable=False)
    gender = db.Column(db.String(10), nullable=False)
    # Trẻ dưới 14 tuổi chưa cấp CCCD có thể để NULL và bổ sung sau (UC07)
    cccd = db.Column(db.String(12), nullable=True, index=True)
    relationship_to_head = db.Column(db.String(50), nullable=False)
    is_head = db.Column(db.Boolean, nullable=False, default=False)
    phone = db.Column(db.String(10), nullable=True)
    email = db.Column(db.String(100), nullable=True)
    hometown = db.Column(db.String(150), nullable=True)
    ethnicity = db.Column(db.String(50), nullable=True)
    occupation = db.Column(db.String(100), nullable=True)
    residence_status = db.Column(
        db.String(30), nullable=False, default=RESIDENCE_PERMANENT, index=True
    )
    created_by = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_residents_created_by",
        ),
        nullable=True,
    )
    updated_by = db.Column(
        db.Integer,
        db.ForeignKey(
            "users.id",
            ondelete="SET NULL",
            use_alter=True,
            name="fk_residents_updated_by",
        ),
        nullable=True,
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    household = db.relationship(
        "Household",
        foreign_keys=[household_id],
        back_populates="residents",
    )
    user_account = db.relationship(
        "User",
        foreign_keys="User.resident_id",
        back_populates="resident",
        uselist=False,
    )
    temporary_records = db.relationship(
        "TemporaryResidence",
        back_populates="resident",
    )

    __table_args__ = (
        db.UniqueConstraint("id", "household_id", name="uq_residents_id_household"),
        CheckConstraint(
            f"gender IN ('{GENDER_MALE}', '{GENDER_FEMALE}')",
            name="ck_residents_gender",
        ),
        CheckConstraint(
            f"residence_status IN ('{RESIDENCE_PERMANENT}', '{RESIDENCE_TEMPORARY_RESIDENCE}', "
            f"'{RESIDENCE_TEMPORARY_ABSENCE}', '{RESIDENCE_MOVED_OUT}', '{RESIDENCE_DECEASED}')",
            name="ck_residents_status",
        ),
        CheckConstraint(
            f"NOT (residence_status = '{RESIDENCE_TEMPORARY_RESIDENCE}' AND is_head = 1)",
            name="ck_residents_temp_not_head",
        ),
        # CCCD duy nhất trên tập nhân khẩu đang hoạt động (khi đã có CCCD)
        Index(
            "uq_active_resident_cccd",
            "cccd",
            unique=True,
            sqlite_where=text(
                f"cccd IS NOT NULL AND residence_status IN "
                f"('{RESIDENCE_PERMANENT}', '{RESIDENCE_TEMPORARY_RESIDENCE}', '{RESIDENCE_TEMPORARY_ABSENCE}')"
            ),
        ),
        # Mỗi hộ đang hoạt động chỉ có tối đa 01 Chủ hộ (UC06, UC07)
        Index(
            "uq_one_head_per_household",
            "household_id",
            unique=True,
            sqlite_where=text(
                f"is_head = 1 AND residence_status IN "
                f"('{RESIDENCE_PERMANENT}', '{RESIDENCE_TEMPORARY_ABSENCE}')"
            ),
        ),
        Index("ix_residents_household_status", "household_id", "residence_status"),
    )

    @property
    def can_register_account(self) -> bool:
        """Kiểm tra nhân khẩu có đủ điều kiện đăng ký tài khoản cư dân (UC02)."""
        return (
            self.residence_status in RESIDENT_ACCOUNT_ELIGIBLE_STATUSES
            and self.cccd is not None
            and self.household is not None
            and self.household.status == HOUSEHOLD_ACTIVE
        )

    def __repr__(self) -> str:
        return f"<Resident {self.full_name} ({self.residence_status})>"


class HouseholdHistory(db.Model):
    """Nhật ký biến động cấp hộ gia đình: chuyển đi, đổi chủ hộ, tách hộ (UC06)."""

    __tablename__ = "household_histories"

    id = db.Column(db.Integer, primary_key=True)
    change_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    household_id = db.Column(
        db.Integer,
        db.ForeignKey("households.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    change_type = db.Column(db.String(30), nullable=False)
    change_date = db.Column(db.Date, nullable=False, index=True)
    reason = db.Column(db.String(255), nullable=False)
    destination_address = db.Column(db.String(255), nullable=True)
    old_head_id = db.Column(
        db.Integer, db.ForeignKey("residents.id", ondelete="SET NULL"), nullable=True
    )
    new_head_id = db.Column(
        db.Integer, db.ForeignKey("residents.id", ondelete="SET NULL"), nullable=True
    )
    new_household_id = db.Column(
        db.Integer, db.ForeignKey("households.id", ondelete="SET NULL"), nullable=True
    )
    details = db.Column(db.String(500), nullable=True)
    recorded_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    __table_args__ = (
        CheckConstraint(
            f"change_type IN ('{CHANGE_HOUSEHOLD_MOVE_OUT}', '{CHANGE_HOUSEHOLD_CHANGE_HEAD}', "
            f"'{CHANGE_HOUSEHOLD_SPLIT}')",
            name="ck_household_histories_type",
        ),
    )


class ResidentHistory(db.Model):
    """Nhật ký biến động nhân khẩu: tiếp nhận, chuyển đi, qua đời, tách hộ (UC06–UC08)."""

    __tablename__ = "resident_histories"

    id = db.Column(db.Integer, primary_key=True)
    change_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    resident_id = db.Column(
        db.Integer,
        db.ForeignKey("residents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    household_id = db.Column(
        db.Integer,
        db.ForeignKey("households.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    change_type = db.Column(db.String(30), nullable=False)
    change_date = db.Column(db.Date, nullable=False, index=True)
    destination_or_reason = db.Column(db.String(255), nullable=False)
    recorded_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    __table_args__ = (
        CheckConstraint(
            f"change_type IN ('{CHANGE_RESIDENT_ADD}', '{CHANGE_RESIDENT_MOVE_OUT}', "
            f"'{CHANGE_RESIDENT_DECEASED}', '{CHANGE_RESIDENT_SPLIT}')",
            name="ck_resident_histories_type",
        ),
    )


class TemporaryResidence(db.Model):
    """Hồ sơ đăng ký tạm trú / khai báo tạm vắng có thời hạn (UC09)."""

    __tablename__ = "temporary_residences"

    id = db.Column(db.Integer, primary_key=True)
    record_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    record_type = db.Column(db.String(30), nullable=False, index=True)
    household_id = db.Column(
        db.Integer,
        db.ForeignKey("households.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    resident_id = db.Column(
        db.Integer,
        db.ForeignKey("residents.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    permanent_address_or_destination = db.Column(db.String(255), nullable=False)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    reason = db.Column(db.String(255), nullable=True)
    status = db.Column(
        db.String(20), nullable=False, default=TEMP_STATUS_ACTIVE, index=True
    )
    recorded_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    household = db.relationship("Household", back_populates="hosted_temp_records")
    resident = db.relationship("Resident", back_populates="temporary_records")

    __table_args__ = (
        CheckConstraint(
            f"record_type IN ('{TEMP_TYPE_RESIDENCE}', '{TEMP_TYPE_ABSENCE}')",
            name="ck_temp_res_type",
        ),
        CheckConstraint(
            f"status IN ('{TEMP_STATUS_ACTIVE}', '{TEMP_STATUS_ENDED}')",
            name="ck_temp_res_status",
        ),
        CheckConstraint("end_date >= start_date", name="ck_temp_res_dates"),
    )

    @hybrid_property
    def is_effective_active(self) -> bool:
        """Hồ sơ tạm trú/tạm vắng còn đang hiệu lực theo cả trạng thái và hạn ngày (giờ VN)."""
        return (
            self.status == TEMP_STATUS_ACTIVE
            and self.end_date is not None
            and self.end_date >= _today_vn()
        )

    @is_effective_active.expression
    def is_effective_active(cls):
        return and_(cls.status == TEMP_STATUS_ACTIVE, cls.end_date >= _today_vn())

    def end_record(self, actor_id: int | None = None) -> None:
        """Kết thúc nguyên tử hồ sơ tạm trú/tạm vắng và đồng bộ trạng thái nhân khẩu (UC09)."""
        self.status = TEMP_STATUS_ENDED
        if self.resident is None:
            return
        if (
            self.record_type == TEMP_TYPE_ABSENCE
            and self.resident.residence_status == RESIDENCE_TEMPORARY_ABSENCE
        ):
            self.resident.residence_status = RESIDENCE_PERMANENT
            if actor_id is not None:
                self.resident.updated_by = actor_id
        elif (
            self.record_type == TEMP_TYPE_RESIDENCE
            and self.resident.residence_status == RESIDENCE_TEMPORARY_RESIDENCE
        ):
            other_active = any(
                tr.id != self.id
                and tr.record_type == TEMP_TYPE_RESIDENCE
                and tr.is_effective_active
                for tr in self.resident.temporary_records
            )
            if not other_active:
                self.resident.residence_status = RESIDENCE_MOVED_OUT
                if actor_id is not None:
                    self.resident.updated_by = actor_id


def sync_expired_temporary_records() -> int:
    """Tự động đồng bộ (lazy-sync) các hồ sơ tạm trú/tạm vắng đã quá hạn (end_date < hôm nay).

    Chuyển trạng thái hồ sơ sang ENDED và cập nhật lại residents.residence_status
    (PERMANENT cho tạm vắng, MOVED_OUT cho tạm trú nếu không còn phiếu hiệu lực khác).
    Không ghi đè updated_by để bảo toàn lịch sử người thao tác thủ công cuối cùng.
    """
    today = _today_vn()
    expired_records = (
        TemporaryResidence.query.options(
            selectinload(TemporaryResidence.resident).selectinload(
                Resident.temporary_records
            )
        )
        .filter(
            TemporaryResidence.status == TEMP_STATUS_ACTIVE,
            TemporaryResidence.end_date < today,
        )
        .all()
    )
    if not expired_records:
        return 0

    for rec in expired_records:
        rec.end_record(actor_id=None)

    try:
        db.session.commit()
    except SQLAlchemyError:
        db.session.rollback()
        return 0
    return len(expired_records)


class FeeType(db.Model):
    """Danh mục khoản phí bắt buộc và đợt đóng góp tự nguyện (UC12)."""

    __tablename__ = "fee_types"

    id = db.Column(db.Integer, primary_key=True)
    code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    name = db.Column(db.String(150), nullable=False)
    fee_group = db.Column(db.String(20), nullable=False, index=True)
    mandatory_subtype = db.Column(db.String(20), nullable=True)
    calc_method = db.Column(
        db.String(20), nullable=False, default=CALC_METHOD_PER_SQM, index=True
    )
    # Đơn giá VNĐ/m²/tháng hoặc VNĐ/xe/tháng (NULL với thu hộ theo hóa đơn NCC & đóng góp tự nguyện)
    unit_price = db.Column(db.Integer, nullable=True)
    # Mức gợi ý tham khảo VNĐ cho Đóng góp tự nguyện
    suggested_amount = db.Column(db.Integer, nullable=True)
    start_date = db.Column(db.Date, nullable=False)
    end_date = db.Column(db.Date, nullable=False)
    status = db.Column(
        db.String(20), nullable=False, default=FEE_STATUS_OPEN, index=True
    )
    description = db.Column(db.String(500), nullable=True)
    created_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    updated_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    __table_args__ = (
        CheckConstraint(
            f"fee_group IN ('{FEE_GROUP_MANDATORY}', '{FEE_GROUP_VOLUNTARY}')",
            name="ck_fee_types_group",
        ),
        CheckConstraint(
            f"calc_method IN ('{CALC_METHOD_PER_SQM}', '{CALC_METHOD_PER_VEHICLE}', "
            f"'{CALC_METHOD_UTILITY_BILL}', '{CALC_METHOD_VOLUNTARY}')",
            name="ck_fee_types_calc_method",
        ),
        CheckConstraint(
            f"mandatory_subtype IS NULL OR mandatory_subtype IN ("
            f"'{FEE_SUBTYPE_SERVICE}', '{FEE_SUBTYPE_MANAGEMENT}', "
            f"'{FEE_SUBTYPE_PARKING_MOTORBIKE}', '{FEE_SUBTYPE_PARKING_CAR}', "
            f"'{FEE_SUBTYPE_ELECTRICITY}', '{FEE_SUBTYPE_WATER}', '{FEE_SUBTYPE_INTERNET}', "
            f"'{FEE_SUBTYPE_OTHER}')",
            name="ck_fee_types_mandatory_subtype",
        ),
        CheckConstraint(
            f"status IN ('{FEE_STATUS_OPEN}', '{FEE_STATUS_CLOSED}')",
            name="ck_fee_types_status",
        ),
        CheckConstraint("end_date >= start_date", name="ck_fee_types_dates"),
        CheckConstraint(
            "unit_price IS NULL OR unit_price > 0", name="ck_fee_types_unit_price"
        ),
        CheckConstraint(
            "suggested_amount IS NULL OR suggested_amount > 0",
            name="ck_fee_types_suggested_amount",
        ),
        Index(
            "uq_open_fee_name_per_group",
            "fee_group",
            "name",
            unique=True,
            sqlite_where=text(f"status = '{FEE_STATUS_OPEN}'"),
        ),
    )

    @hybrid_property
    def is_effective_open(self) -> bool:
        """Khoản thu/quỹ còn đang mở thu và chưa quá hạn kết thúc theo ngày Việt Nam (UTC+7)."""
        return (
            self.status == FEE_STATUS_OPEN
            and self.end_date is not None
            and self.end_date >= _today_vn()
        )

    @is_effective_open.expression
    def is_effective_open(cls):
        return and_(cls.status == FEE_STATUS_OPEN, cls.end_date >= _today_vn())

    @property
    def unit_label(self) -> str:
        """Nhãn đơn vị tính hiển thị theo phương pháp tính phí."""
        if self.calc_method == CALC_METHOD_PER_VEHICLE:
            return "xe"
        if self.calc_method == CALC_METHOD_UTILITY_BILL:
            return "thông báo NCC"
        if self.calc_method == CALC_METHOD_VOLUNTARY:
            return "lần"
        return "m²"

    def __repr__(self) -> str:
        return f"<FeeType {self.code}: {self.name} ({self.fee_group})>"


class BillingPeriod(db.Model):
    """Kỳ thu phí bắt buộc hằng tháng MM/YYYY đã chốt (UC13)."""

    __tablename__ = "billing_periods"

    id = db.Column(db.Integer, primary_key=True)
    period_code = db.Column(db.String(7), unique=True, nullable=False, index=True)
    month = db.Column(db.Integer, nullable=False)
    year = db.Column(db.Integer, nullable=False)
    due_date = db.Column(db.Date, nullable=False)
    status = db.Column(
        db.String(20), nullable=False, default=PERIOD_STATUS_FINALIZED
    )
    notes = db.Column(db.String(255), nullable=True)
    created_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    invoices = db.relationship(
        "Invoice",
        back_populates="billing_period",
        order_by="Invoice.id.asc()",
    )

    __table_args__ = (
        CheckConstraint("month >= 1 AND month <= 12", name="ck_billing_periods_month"),
        CheckConstraint("year >= 2020 AND year <= 2100", name="ck_billing_periods_year"),
        CheckConstraint(
            "period_code = printf('%04d-%02d', year, month)",
            name="ck_billing_periods_code_format",
        ),
        db.UniqueConstraint("year", "month", name="uq_billing_period_year_month"),
    )

    @property
    def display_name(self) -> str:
        """Định dạng hiển thị MM/YYYY chuẩn SRS."""
        return f"{self.month:02d}/{self.year}"

    def __repr__(self) -> str:
        return f"<BillingPeriod {self.display_name}>"


class Invoice(db.Model):
    """Phiếu phải thu phí bắt buộc theo kỳ đã chuẩn hóa (Phương án A — UC13, UC15, UC16, UC18, UC20).

    Các trường `total_amount`, `paid_amount`, `pending_amount`, `remaining_debt`,
    `available_debt`, `due_date`, `area_sqm_snapshot` và `status` không lưu dư thừa trên bảng vật lý
    mà được tính nhất quán qua SQL VIEW `v_invoice_summary` và `@hybrid_property` dưới đây.

    Lưu ý quan trọng về `previous_debt_snapshot`:
        Chỉ dùng để hiển thị tham chiếu nợ tồn đọng kỳ trước tại bảng xem trước UC13
        và thông báo thu phí UC14; TUYỆT ĐỐI KHÔNG cộng gộp vào `total_amount` của kỳ này.
    """

    __tablename__ = "invoices"

    id = db.Column(db.Integer, primary_key=True)
    billing_period_id = db.Column(
        db.Integer,
        db.ForeignKey("billing_periods.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    household_id = db.Column(
        db.Integer,
        db.ForeignKey("households.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    previous_debt_snapshot = db.Column(db.Integer, nullable=False, default=0)
    created_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    billing_period = db.relationship("BillingPeriod", back_populates="invoices")
    household = db.relationship("Household", back_populates="invoices")
    items = db.relationship(
        "InvoiceItem",
        back_populates="invoice",
        order_by="InvoiceItem.id.asc()",
    )
    allocations = db.relationship("PaymentAllocation", back_populates="invoice")

    __table_args__ = (
        db.UniqueConstraint(
            "billing_period_id", "household_id", name="uq_invoice_period_household"
        ),
        CheckConstraint(
            "previous_debt_snapshot >= 0", name="ck_invoices_prev_debt_nonneg"
        ),
    )

    @hybrid_property
    def due_date(self) -> date | None:
        """Hạn nộp phí của kỳ thu (suy diễn từ billing_periods.due_date)."""
        return self.billing_period.due_date if self.billing_period else None

    @due_date.expression
    def due_date(cls):
        return (
            select(BillingPeriod.due_date)
            .where(BillingPeriod.id == cls.billing_period_id)
            .correlate(cls)
            .scalar_subquery()
        )

    @hybrid_property
    def area_sqm_snapshot(self) -> Decimal:
        """Diện tích căn hộ tại thời điểm chốt kỳ (suy diễn từ invoice_items hoặc căn hộ)."""
        if self.items:
            max_area = max(Decimal(str(it.area_sqm_snapshot)) for it in self.items)
            if max_area > 0:
                return max_area
        if self.household and self.household.apartment:
            return Decimal(str(self.household.apartment.area_sqm))
        return Decimal("0.0")

    @area_sqm_snapshot.expression
    def area_sqm_snapshot(cls):
        return func.coalesce(
            select(func.max(InvoiceItem.area_sqm_snapshot))
            .where(InvoiceItem.invoice_id == cls.id)
            .correlate(cls)
            .scalar_subquery(),
            0,
        )

    @hybrid_property
    def total_amount(self) -> int:
        """Tổng phải nộp kỳ này (= SUM(invoice_items.amount), không cộng previous_debt_snapshot)."""
        return sum((int(item.amount) for item in self.items), 0)

    @total_amount.expression
    def total_amount(cls):
        return func.coalesce(
            select(func.sum(InvoiceItem.amount))
            .where(InvoiceItem.invoice_id == cls.id)
            .correlate(cls)
            .scalar_subquery(),
            0,
        )

    @hybrid_property
    def paid_amount(self) -> int:
        """Tổng số tiền đã được BQT xác nhận (status = 'CONFIRMED') phân bổ vào phiếu này."""
        return sum(
            (
                int(alloc.allocated_amount)
                for alloc in self.allocations
                if alloc.payment and alloc.payment.status == PAYMENT_CONFIRMED
            ),
            0,
        )

    @paid_amount.expression
    def paid_amount(cls):
        return func.coalesce(
            select(func.sum(PaymentAllocation.allocated_amount))
            .select_from(PaymentAllocation)
            .join(Payment, Payment.id == PaymentAllocation.payment_id)
            .where(
                and_(
                    PaymentAllocation.invoice_id == cls.id,
                    Payment.status == PAYMENT_CONFIRMED,
                )
            )
            .correlate(cls)
            .scalar_subquery(),
            0,
        )

    @hybrid_property
    def pending_amount(self) -> int:
        """Tổng tiền đang chờ BQT đối soát (status = 'PENDING') phân bổ vào phiếu này."""
        return sum(
            (
                int(alloc.allocated_amount)
                for alloc in self.allocations
                if alloc.payment and alloc.payment.status == PAYMENT_PENDING
            ),
            0,
        )

    @pending_amount.expression
    def pending_amount(cls):
        return func.coalesce(
            select(func.sum(PaymentAllocation.allocated_amount))
            .select_from(PaymentAllocation)
            .join(Payment, Payment.id == PaymentAllocation.payment_id)
            .where(
                and_(
                    PaymentAllocation.invoice_id == cls.id,
                    Payment.status == PAYMENT_PENDING,
                )
            )
            .correlate(cls)
            .scalar_subquery(),
            0,
        )

    @hybrid_property
    def remaining_debt(self) -> int:
        """Công nợ thực tế chưa hoàn thành (= MAX(0, total_amount - paid_amount))."""
        return max(0, self.total_amount - self.paid_amount)

    @remaining_debt.expression
    def remaining_debt(cls):
        diff = cls.total_amount - cls.paid_amount
        return case((diff > 0, diff), else_=0)

    @hybrid_property
    def available_debt(self) -> int:
        """Dư nợ khả dụng được phép tạo thêm yêu cầu thanh toán trực tuyến (UC16)."""
        return max(0, self.total_amount - self.paid_amount - self.pending_amount)

    @available_debt.expression
    def available_debt(cls):
        diff = cls.total_amount - cls.paid_amount - cls.pending_amount
        return case((diff > 0, diff), else_=0)

    @hybrid_property
    def status(self) -> str:
        """Trạng thái nghĩa vụ phí kỳ theo thứ tự ưu tiên chuẩn SRS."""
        total = self.total_amount
        paid = self.paid_amount
        pending = self.pending_amount
        if total > 0 and paid >= total:
            return INVOICE_PAID
        if paid < total and pending > 0:
            return INVOICE_PENDING
        if 0 < paid < total and pending == 0:
            return INVOICE_PARTIAL
        return INVOICE_UNPAID

    @status.expression
    def status(cls):
        total = cls.total_amount
        paid = cls.paid_amount
        pending = cls.pending_amount
        return case(
            (and_(total > 0, paid >= total), INVOICE_PAID),
            (and_(paid < total, pending > 0), INVOICE_PENDING),
            (and_(paid > 0, paid < total, pending == 0), INVOICE_PARTIAL),
            else_=INVOICE_UNPAID,
        )

    def allocated_paid_by_fee_type(self) -> dict[int, int]:
        """Phân bổ `self.paid_amount` theo tỷ trọng từng loại phí bắt buộc cho thống kê UC21.

        Làm tròn về số nguyên VNĐ và dồn phần chênh lệch làm tròn vào khoản cuối cùng
        để đảm bảo `sum(result.values()) == self.paid_amount` chính xác từng đồng.
        """
        ordered_items = sorted(self.items, key=lambda it: it.id or 0)
        if not ordered_items:
            return {}

        paid = self.paid_amount
        total = self.total_amount
        if paid <= 0 or total <= 0:
            return {it.fee_type_id: 0 for it in ordered_items}
        if paid >= total:
            return {it.fee_type_id: int(it.amount) for it in ordered_items}

        result: dict[int, int] = {}
        allocated_so_far = 0
        for it in ordered_items[:-1]:
            share = int(round(paid * int(it.amount) / total))
            share = max(0, min(int(it.amount), paid - allocated_so_far, share))
            result[it.fee_type_id] = share
            allocated_so_far += share

        last_item = ordered_items[-1]
        result[last_item.fee_type_id] = max(0, paid - allocated_so_far)
        return result

    def __repr__(self) -> str:
        return f"<Invoice period={self.billing_period_id} hh={self.household_id} rem={self.remaining_debt}>"


class InvoiceItem(db.Model):
    """Chi tiết từng khoản phí trong phiếu thu kỳ (khóa cứng đơn giá/số lượng tại thời điểm chốt UC13)."""

    __tablename__ = "invoice_items"

    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(
        db.Integer,
        db.ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    fee_type_id = db.Column(
        db.Integer,
        db.ForeignKey("fee_types.id", ondelete="RESTRICT"),
        nullable=False,
    )
    fee_name_snapshot = db.Column(db.String(150), nullable=False)
    quantity_snapshot = db.Column(
        db.Numeric(8, 2), nullable=False, default=Decimal("0.00")
    )
    area_sqm_snapshot = db.Column(
        db.Numeric(8, 2), nullable=False, default=Decimal("0.00")
    )
    unit_price_snapshot = db.Column(db.Integer, nullable=False, default=0)
    detail_note = db.Column(db.String(255), nullable=True)
    amount = db.Column(db.Integer, nullable=False)

    invoice = db.relationship("Invoice", back_populates="items")
    fee_type = db.relationship("FeeType")

    __table_args__ = (
        db.UniqueConstraint("invoice_id", "fee_type_id", name="uq_invoice_item_fee"),
        CheckConstraint("quantity_snapshot >= 0", name="ck_invoice_items_quantity_nonneg"),
        CheckConstraint("unit_price_snapshot >= 0", name="ck_invoice_items_unit_price_nonneg"),
        CheckConstraint("amount >= 0", name="ck_invoice_items_amount_nonneg"),
    )

    @property
    def formatted_formula(self) -> str:
        """Diễn giải công thức tính phí chuẩn hóa theo từng loại khoản thu (v1 + v2)."""
        calc_method = self.fee_type.calc_method if self.fee_type else CALC_METHOD_PER_SQM
        price_str = f"{int(self.unit_price_snapshot or 0):,}".replace(",", ".")
        if calc_method == CALC_METHOD_PER_VEHICLE:
            qty_int = int(Decimal(str(self.quantity_snapshot or 0)))
            unit = (
                "xe máy"
                if self.fee_type and self.fee_type.mandatory_subtype == FEE_SUBTYPE_PARKING_MOTORBIKE
                else "ô tô"
            )
            base = f"{qty_int} {unit} × {price_str} đ"
            return f"{base} ({self.detail_note})" if self.detail_note else base
        if calc_method == CALC_METHOD_UTILITY_BILL:
            base = "Theo thông báo nhà cung cấp"
            return f"{base} ({self.detail_note})" if self.detail_note else base
        area_val = float(Decimal(str(self.area_sqm_snapshot or 0)))
        area_str = f"{area_val:.1f}".replace(".", ",")
        return f"{area_str} m² × {price_str} đ"


class Vehicle(db.Model):
    """Phương tiện gửi xe đăng ký theo hộ gia đình (9 cột thiết yếu — BlueMoon v2.0)."""

    __tablename__ = "vehicles"

    id = db.Column(db.Integer, primary_key=True)
    household_id = db.Column(
        db.Integer,
        db.ForeignKey("households.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    vehicle_type = db.Column(db.String(20), nullable=False, index=True)
    license_plate = db.Column(db.String(20), nullable=False, index=True)
    registered_date = db.Column(db.Date, nullable=False)
    cancelled_date = db.Column(db.Date, nullable=True)
    status = db.Column(
        db.String(20), nullable=False, default=VEHICLE_ACTIVE, index=True
    )
    notes = db.Column(db.String(255), nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    household = db.relationship("Household", back_populates="vehicles")

    __table_args__ = (
        CheckConstraint(
            f"vehicle_type IN ('{VEHICLE_TYPE_MOTORBIKE}', '{VEHICLE_TYPE_CAR}')",
            name="ck_vehicles_type",
        ),
        CheckConstraint(
            f"status IN ('{VEHICLE_ACTIVE}', '{VEHICLE_INACTIVE}')",
            name="ck_vehicles_status",
        ),
        CheckConstraint(
            f"(status = '{VEHICLE_ACTIVE}' AND cancelled_date IS NULL) OR "
            f"(status = '{VEHICLE_INACTIVE}' AND cancelled_date IS NOT NULL AND cancelled_date >= registered_date)",
            name="ck_vehicles_cancelled_pair",
        ),
        Index(
            "uq_active_vehicle_plate",
            text("upper(license_plate)"),
            unique=True,
            sqlite_where=text(f"status = '{VEHICLE_ACTIVE}'"),
        ),
        Index("ix_vehicles_household_status_type", "household_id", "status", "vehicle_type"),
    )

    def __repr__(self) -> str:
        return f"<Vehicle {self.license_plate} ({self.vehicle_type}, {self.status})>"


class UtilityBill(db.Model):
    """Bảng ghi thu hộ tiền Điện, Nước, Internet theo thông báo nhà cung cấp (7 cột thiết yếu — BlueMoon v2.0)."""

    __tablename__ = "utility_bills"

    id = db.Column(db.Integer, primary_key=True)
    period_code = db.Column(db.String(7), nullable=False, index=True)
    household_id = db.Column(
        db.Integer,
        db.ForeignKey("households.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    utility_type = db.Column(db.String(20), nullable=False, index=True)
    amount = db.Column(db.Integer, nullable=False, default=0)
    notes = db.Column(db.String(255), nullable=True)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    household = db.relationship("Household", back_populates="utility_bills")

    __table_args__ = (
        CheckConstraint(
            "length(period_code) = 7 AND period_code GLOB '[0-9][0-9][0-9][0-9]-[0-1][0-9]'",
            name="ck_utility_bills_period_format",
        ),
        CheckConstraint(
            f"utility_type IN ('{UTILITY_ELECTRICITY}', '{UTILITY_WATER}', '{UTILITY_INTERNET}')",
            name="ck_utility_bills_type",
        ),
        CheckConstraint("amount >= 0", name="ck_utility_bills_amount_nonneg"),
        db.UniqueConstraint(
            "period_code",
            "household_id",
            "utility_type",
            name="uq_utility_bill_period_hh_type",
        ),
        Index("ix_utility_bills_period_hh", "period_code", "household_id"),
    )

    def __repr__(self) -> str:
        return f"<UtilityBill {self.period_code} hh={self.household_id} {self.utility_type}={self.amount}>"


class Payment(db.Model):
    """Giao dịch thanh toán phí bắt buộc & đóng góp tự nguyện theo cơ chế đối soát 2 bước (UC15–UC19).

    Lưu ý lưu vết đối soát:
        Hai cột `confirmed_by` và `confirmed_at` lưu thành viên Ban quản trị và thời điểm
        xử lý đối soát đối với CẢ HAI trạng thái kết thúc: `CONFIRMED` (phê duyệt / thu trực tiếp)
        và `REJECTED` (từ chối giao dịch trực tuyến kèm `rejection_reason`).
    """

    __tablename__ = "payments"

    id = db.Column(db.Integer, primary_key=True)
    transaction_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    receipt_code = db.Column(db.String(30), nullable=True)
    household_id = db.Column(
        db.Integer,
        db.ForeignKey("households.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    payment_type = db.Column(db.String(20), nullable=False, index=True)
    channel = db.Column(db.String(20), nullable=False, index=True)
    # Gắn trực tiếp với đợt đóng góp tự nguyện khi payment_type == VOLUNTARY
    fee_type_id = db.Column(
        db.Integer,
        db.ForeignKey("fee_types.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    amount = db.Column(db.Integer, nullable=False)
    payment_method = db.Column(db.String(30), nullable=False)
    bank_ref_code = db.Column(db.String(50), nullable=True)
    transfer_time = db.Column(db.DateTime, nullable=True)
    payment_date = db.Column(db.Date, nullable=False, index=True)
    proof_file = db.Column(db.String(255), nullable=True)
    notes = db.Column(db.String(255), nullable=True)
    status = db.Column(
        db.String(20), nullable=False, default=PAYMENT_PENDING, index=True
    )
    rejection_reason = db.Column(db.String(255), nullable=True)
    submitted_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    confirmed_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    confirmed_at = db.Column(db.DateTime, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now, index=True)
    updated_at = db.Column(
        db.DateTime, nullable=False, default=utc_now, onupdate=utc_now
    )

    household = db.relationship("Household", back_populates="payments")
    fee_type = db.relationship("FeeType")
    allocations = db.relationship(
        "PaymentAllocation",
        back_populates="payment",
    )
    submitter = db.relationship("User", foreign_keys=[submitted_by])
    confirmer = db.relationship("User", foreign_keys=[confirmed_by])

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_payments_amount_positive"),
        CheckConstraint(
            f"payment_type IN ('{PAYMENT_MANDATORY}', '{PAYMENT_VOLUNTARY}')",
            name="ck_payments_type",
        ),
        CheckConstraint(
            f"channel IN ('{CHANNEL_ONLINE}', '{CHANNEL_DIRECT}')",
            name="ck_payments_channel",
        ),
        CheckConstraint(
            f"payment_method IN ('{METHOD_CASH}', '{METHOD_BANK_TRANSFER}', '{METHOD_VIETQR}')",
            name="ck_payments_method",
        ),
        CheckConstraint(
            f"status IN ('{PAYMENT_PENDING}', '{PAYMENT_CONFIRMED}', '{PAYMENT_REJECTED}')",
            name="ck_payments_status",
        ),
        CheckConstraint(
            f"(payment_type = '{PAYMENT_VOLUNTARY}' AND fee_type_id IS NOT NULL) OR "
            f"(payment_type = '{PAYMENT_MANDATORY}' AND fee_type_id IS NULL)",
            name="ck_payments_fee_type_by_group",
        ),
        CheckConstraint(
            f"status != '{PAYMENT_CONFIRMED}' OR "
            "(receipt_code IS NOT NULL AND confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL)",
            name="ck_payments_confirmed_audit",
        ),
        CheckConstraint(
            f"status != '{PAYMENT_REJECTED}' OR "
            "(rejection_reason IS NOT NULL AND trim(rejection_reason) != '' "
            "AND confirmed_by IS NOT NULL AND confirmed_at IS NOT NULL)",
            name="ck_payments_rejected_audit",
        ),
        CheckConstraint(
            f"channel != '{CHANNEL_ONLINE}' OR "
            f"(bank_ref_code IS NOT NULL AND transfer_time IS NOT NULL "
            f"AND payment_method IN ('{METHOD_BANK_TRANSFER}', '{METHOD_VIETQR}'))",
            name="ck_payments_online_fields",
        ),
        # Chặn trùng mã chuyển khoản ngân hàng toàn hệ thống (UC16 & UC17)
        Index(
            "uq_payments_bank_ref_not_null",
            "bank_ref_code",
            unique=True,
            sqlite_where=text("bank_ref_code IS NOT NULL"),
        ),
        # Mã biên lai duy nhất khi đã xác nhận (BL-... / BLDG-...)
        Index(
            "uq_payments_receipt_not_null",
            "receipt_code",
            unique=True,
            sqlite_where=text("receipt_code IS NOT NULL"),
        ),
        Index("ix_payments_household_status", "household_id", "status"),
        Index("ix_payments_type_status", "payment_type", "status"),
    )

    def __repr__(self) -> str:
        return f"<Payment {self.transaction_code} {self.amount} ({self.status})>"


class PaymentAllocation(db.Model):
    """Phân bổ số tiền của một giao dịch phí bắt buộc vào một hoặc nhiều kỳ hóa đơn (UC16, UC18)."""

    __tablename__ = "payment_allocations"

    id = db.Column(db.Integer, primary_key=True)
    payment_id = db.Column(
        db.Integer,
        db.ForeignKey("payments.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    invoice_id = db.Column(
        db.Integer,
        db.ForeignKey("invoices.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    allocated_amount = db.Column(db.Integer, nullable=False)
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now)

    payment = db.relationship("Payment", back_populates="allocations")
    invoice = db.relationship("Invoice", back_populates="allocations")

    __table_args__ = (
        db.UniqueConstraint(
            "payment_id", "invoice_id", name="uq_payment_allocation_pair"
        ),
        CheckConstraint("allocated_amount > 0", name="ck_alloc_amount_positive"),
    )


class Notification(db.Model):
    """Thông báo khoản thu In-app gắn trực tiếp theo từng hộ gia đình (UC14, UC15)."""

    __tablename__ = "notifications"

    id = db.Column(db.Integer, primary_key=True)
    notif_code = db.Column(db.String(30), unique=True, nullable=False, index=True)
    batch_code = db.Column(db.String(30), nullable=True, index=True)
    household_id = db.Column(
        db.Integer,
        db.ForeignKey("households.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    notif_type = db.Column(db.String(20), nullable=False)
    billing_period_id = db.Column(
        db.Integer,
        db.ForeignKey("billing_periods.id", ondelete="RESTRICT"),
        nullable=True,
    )
    fee_type_id = db.Column(
        db.Integer,
        db.ForeignKey("fee_types.id", ondelete="RESTRICT"),
        nullable=True,
    )
    title = db.Column(db.String(200), nullable=False)
    content = db.Column(db.Text, nullable=False)
    due_date = db.Column(db.Date, nullable=True)
    bank_info = db.Column(db.String(250), nullable=True)
    is_read = db.Column(db.Boolean, nullable=False, default=False, index=True)
    read_at = db.Column(db.DateTime, nullable=True)
    created_by = db.Column(
        db.Integer, db.ForeignKey("users.id", ondelete="RESTRICT"), nullable=False
    )
    created_at = db.Column(db.DateTime, nullable=False, default=utc_now, index=True)

    household = db.relationship("Household", back_populates="notifications")
    billing_period = db.relationship("BillingPeriod")
    fee_type = db.relationship("FeeType")
    creator = db.relationship("User", foreign_keys=[created_by])

    __table_args__ = (
        CheckConstraint(
            f"notif_type IN ('{NOTIF_MANDATORY}', '{NOTIF_VOLUNTARY}')",
            name="ck_notifications_type",
        ),
        CheckConstraint(
            "(is_read = 0 AND read_at IS NULL) OR (is_read = 1 AND read_at IS NOT NULL)",
            name="ck_notifications_read_pair",
        ),
        CheckConstraint(
            f"(notif_type = '{NOTIF_MANDATORY}' AND billing_period_id IS NOT NULL AND fee_type_id IS NULL) OR "
            f"(notif_type = '{NOTIF_VOLUNTARY}' AND fee_type_id IS NOT NULL AND billing_period_id IS NULL)",
            name="ck_notifications_source_by_type",
        ),
        Index("ix_notifications_household_read", "household_id", "is_read"),
    )

    def __repr__(self) -> str:
        return f"<Notification {self.notif_code} hh={self.household_id} read={self.is_read}>"


# ==============================================================================
# SQLITE VIEW `v_invoice_summary` & TRIGGERS BẢO VỆ TOÀN VẸN LIÊN BẢNG
# ==============================================================================

SQL_VIEW_INVOICE_SUMMARY = """
CREATE VIEW IF NOT EXISTS v_invoice_summary AS
SELECT
    base.invoice_id,
    base.billing_period_id,
    base.household_id,
    base.due_date,
    base.area_sqm_snapshot,
    base.previous_debt_snapshot,
    base.total_amount,
    base.paid_amount,
    base.pending_amount,
    MAX(0, base.total_amount - base.paid_amount) AS remaining_debt,
    MAX(0, base.total_amount - base.paid_amount - base.pending_amount) AS available_debt,
    CASE
        WHEN base.total_amount > 0 AND base.paid_amount >= base.total_amount THEN 'PAID'
        WHEN base.paid_amount < base.total_amount AND base.pending_amount > 0 THEN 'PENDING'
        WHEN base.paid_amount > 0 AND base.paid_amount < base.total_amount AND base.pending_amount = 0 THEN 'PARTIAL'
        ELSE 'UNPAID'
    END AS status
FROM (
    SELECT
        i.id AS invoice_id,
        i.billing_period_id,
        i.household_id,
        bp.due_date AS due_date,
        COALESCE(
            (SELECT MAX(ii.area_sqm_snapshot) FROM invoice_items ii WHERE ii.invoice_id = i.id),
            0
        ) AS area_sqm_snapshot,
        i.previous_debt_snapshot,
        COALESCE(
            (SELECT SUM(ii.amount) FROM invoice_items ii WHERE ii.invoice_id = i.id),
            0
        ) AS total_amount,
        COALESCE(
            (
                SELECT SUM(pa.allocated_amount)
                FROM payment_allocations pa
                JOIN payments p ON p.id = pa.payment_id
                WHERE pa.invoice_id = i.id AND p.status = 'CONFIRMED'
            ),
            0
        ) AS paid_amount,
        COALESCE(
            (
                SELECT SUM(pa.allocated_amount)
                FROM payment_allocations pa
                JOIN payments p ON p.id = pa.payment_id
                WHERE pa.invoice_id = i.id AND p.status = 'PENDING'
            ),
            0
        ) AS pending_amount
    FROM invoices i
    JOIN billing_periods bp ON bp.id = i.billing_period_id
) AS base;
"""

SQLITE_TRIGGERS = [
    # 1. Chặn phân bổ sai loại khoản thu, chéo hộ gia đình, hoặc thu lố khi INSERT payment_allocations
    """
    CREATE TRIGGER IF NOT EXISTS trg_payment_allocations_validate_insert
    BEFORE INSERT ON payment_allocations
    FOR EACH ROW
    BEGIN
        SELECT CASE
            WHEN (SELECT payment_type FROM payments WHERE id = NEW.payment_id) != 'MANDATORY'
            THEN RAISE(ABORT, 'payment_allocations requires payment_type = MANDATORY')
            WHEN (SELECT household_id FROM payments WHERE id = NEW.payment_id)
                 != (SELECT household_id FROM invoices WHERE id = NEW.invoice_id)
            THEN RAISE(ABORT, 'Cross-household payment allocation is forbidden')
            WHEN (SELECT status FROM payments WHERE id = NEW.payment_id) = 'CONFIRMED'
                 AND (
                     COALESCE((
                         SELECT SUM(pa.allocated_amount)
                         FROM payment_allocations pa
                         JOIN payments p ON p.id = pa.payment_id
                         WHERE pa.invoice_id = NEW.invoice_id AND p.status = 'CONFIRMED'
                     ), 0) + NEW.allocated_amount
                     > COALESCE((
                         SELECT SUM(ii.amount) FROM invoice_items ii WHERE ii.invoice_id = NEW.invoice_id
                     ), 0)
                 )
            THEN RAISE(ABORT, 'Confirmed payment allocation exceeds invoice total_amount')
        END;
    END;
    """,
    # 2. Chặn phân bổ sai loại khoản thu, chéo hộ gia đình, hoặc thu lố khi UPDATE payment_allocations
    """
    CREATE TRIGGER IF NOT EXISTS trg_payment_allocations_validate_update
    BEFORE UPDATE ON payment_allocations
    FOR EACH ROW
    BEGIN
        SELECT CASE
            WHEN (SELECT payment_type FROM payments WHERE id = NEW.payment_id) != 'MANDATORY'
            THEN RAISE(ABORT, 'payment_allocations requires payment_type = MANDATORY')
            WHEN (SELECT household_id FROM payments WHERE id = NEW.payment_id)
                 != (SELECT household_id FROM invoices WHERE id = NEW.invoice_id)
            THEN RAISE(ABORT, 'Cross-household payment allocation is forbidden')
            WHEN (SELECT status FROM payments WHERE id = NEW.payment_id) = 'CONFIRMED'
                 AND (
                     COALESCE((
                         SELECT SUM(pa.allocated_amount)
                         FROM payment_allocations pa
                         JOIN payments p ON p.id = pa.payment_id
                         WHERE pa.invoice_id = NEW.invoice_id
                           AND p.status = 'CONFIRMED'
                           AND pa.id != OLD.id
                     ), 0) + NEW.allocated_amount
                     > COALESCE((
                         SELECT SUM(ii.amount) FROM invoice_items ii WHERE ii.invoice_id = NEW.invoice_id
                     ), 0)
                 )
            THEN RAISE(ABORT, 'Confirmed payment allocation exceeds invoice total_amount')
        END;
    END;
    """,
    # 3. Chặn thu lố khi BQT xác nhận (PENDING -> CONFIRMED) một giao dịch phí bắt buộc tại UC18
    """
    CREATE TRIGGER IF NOT EXISTS trg_payments_validate_confirm_overpay
    BEFORE UPDATE OF status ON payments
    FOR EACH ROW
    WHEN NEW.status = 'CONFIRMED' AND OLD.status != 'CONFIRMED' AND NEW.payment_type = 'MANDATORY'
    BEGIN
        SELECT CASE
            WHEN EXISTS (
                SELECT 1
                FROM payment_allocations pa_new
                WHERE pa_new.payment_id = NEW.id
                  AND (
                      COALESCE((
                          SELECT SUM(pa.allocated_amount)
                          FROM payment_allocations pa
                          JOIN payments p ON p.id = pa.payment_id
                          WHERE pa.invoice_id = pa_new.invoice_id
                            AND p.status = 'CONFIRMED'
                            AND p.id != NEW.id
                      ), 0) + pa_new.allocated_amount
                      > COALESCE((
                          SELECT SUM(ii.amount)
                          FROM invoice_items ii
                          WHERE ii.invoice_id = pa_new.invoice_id
                      ), 0)
                  )
            )
            THEN RAISE(ABORT, 'Confirming payment would exceed invoice total_amount')
        END;
    END;
    """,
    # 4. Đảm bảo khi tạo tài khoản Cư dân thì household_id khớp đúng hộ của nhân khẩu
    """
    CREATE TRIGGER IF NOT EXISTS trg_users_validate_resident_household_insert
    BEFORE INSERT ON users
    FOR EACH ROW
    WHEN NEW.role = 'RESIDENT'
    BEGIN
        SELECT CASE
            WHEN COALESCE((SELECT household_id FROM residents WHERE id = NEW.resident_id), -1) != NEW.household_id
            THEN RAISE(ABORT, 'users.household_id must match residents.household_id')
        END;
    END;
    """,
    # 5. Đảm bảo tài khoản Cư dân đang hoạt động (hoặc đổi liên kết) luôn khớp hộ của nhân khẩu
    """
    CREATE TRIGGER IF NOT EXISTS trg_users_validate_resident_household_update
    BEFORE UPDATE ON users
    FOR EACH ROW
    WHEN NEW.role = 'RESIDENT'
         AND (NEW.is_active = 1 OR NEW.resident_id != OLD.resident_id OR NEW.household_id != OLD.household_id)
    BEGIN
        SELECT CASE
            WHEN COALESCE((SELECT household_id FROM residents WHERE id = NEW.resident_id), -1) != NEW.household_id
            THEN RAISE(ABORT, 'Active or relinked RESIDENT user must match residents.household_id')
        END;
    END;
    """,
    # 6. Ở UC06 Tách hộ: bắt buộc khóa tài khoản cũ (is_active = 0) trước khi chuyển nhân khẩu sang hộ mới
    """
    CREATE TRIGGER IF NOT EXISTS trg_residents_block_split_active_user
    BEFORE UPDATE OF household_id ON residents
    FOR EACH ROW
    WHEN NEW.household_id != OLD.household_id
    BEGIN
        SELECT CASE
            WHEN EXISTS (SELECT 1 FROM users WHERE resident_id = NEW.id AND is_active = 1)
            THEN RAISE(ABORT, 'Deactivate linked RESIDENT user (is_active=0) before moving resident to another household')
        END;
    END;
    """,
    # 7. v2.0: Chặn đăng ký xe ACTIVE cho hộ đã chuyển đi (INSERT)
    """
    CREATE TRIGGER IF NOT EXISTS trg_vehicles_validate_insert
    BEFORE INSERT ON vehicles
    FOR EACH ROW
    BEGIN
        SELECT CASE
            WHEN NEW.status = 'ACTIVE'
                 AND COALESCE((SELECT status FROM households WHERE id = NEW.household_id), '') != 'ACTIVE'
            THEN RAISE(ABORT, 'Cannot register active vehicle for a non-active household')
        END;
    END;
    """,
    # 8. v2.0: Chặn kích hoạt lại xe ACTIVE cho hộ đã chuyển đi (UPDATE)
    """
    CREATE TRIGGER IF NOT EXISTS trg_vehicles_validate_update
    BEFORE UPDATE ON vehicles
    FOR EACH ROW
    BEGIN
        SELECT CASE
            WHEN NEW.status = 'ACTIVE'
                 AND COALESCE((SELECT status FROM households WHERE id = NEW.household_id), '') != 'ACTIVE'
            THEN RAISE(ABORT, 'Cannot keep or activate vehicle for a non-active household')
        END;
    END;
    """,
    # 9. v2.0: Tự động hủy toàn bộ xe đang gửi khi hộ gia đình chuyển đi (MOVED_OUT)
    """
    CREATE TRIGGER IF NOT EXISTS trg_households_auto_deactivate_vehicles_on_move_out
    AFTER UPDATE OF status ON households
    FOR EACH ROW
    WHEN NEW.status = 'MOVED_OUT' AND OLD.status != 'MOVED_OUT'
    BEGIN
        UPDATE vehicles
        SET status = 'INACTIVE',
            cancelled_date = CASE
                WHEN COALESCE(NEW.move_out_date, date('now')) >= registered_date
                THEN COALESCE(NEW.move_out_date, date('now'))
                ELSE registered_date
            END
        WHERE household_id = NEW.id AND status = 'ACTIVE';
    END;
    """,
    # 10. v2.0: Chặn thêm thu hộ Điện-Nước-Internet cho kỳ đã chốt (FINALIZED) hoặc hộ không còn cư trú
    """
    CREATE TRIGGER IF NOT EXISTS trg_utility_bills_block_finalized_insert
    BEFORE INSERT ON utility_bills
    FOR EACH ROW
    BEGIN
        SELECT CASE
            WHEN EXISTS (
                SELECT 1 FROM billing_periods
                WHERE period_code = NEW.period_code AND status = 'FINALIZED'
            )
            THEN RAISE(ABORT, 'Cannot insert utility_bills for a finalized billing period')
            WHEN COALESCE((SELECT status FROM households WHERE id = NEW.household_id), '') != 'ACTIVE'
            THEN RAISE(ABORT, 'Cannot insert utility_bills for a non-active household')
        END;
    END;
    """,
    # 11. v2.0: Chặn sửa thu hộ Điện-Nước-Internet nếu kỳ cũ hoặc kỳ mới đã chốt (FINALIZED)
    """
    CREATE TRIGGER IF NOT EXISTS trg_utility_bills_block_finalized_update
    BEFORE UPDATE ON utility_bills
    FOR EACH ROW
    BEGIN
        SELECT CASE
            WHEN EXISTS (
                SELECT 1 FROM billing_periods
                WHERE period_code IN (OLD.period_code, NEW.period_code) AND status = 'FINALIZED'
            )
            THEN RAISE(ABORT, 'Cannot update utility_bills of a finalized billing period')
        END;
    END;
    """,
    # 12. v2.0: Chặn xóa thu hộ Điện-Nước-Internet của kỳ đã chốt (FINALIZED)
    """
    CREATE TRIGGER IF NOT EXISTS trg_utility_bills_block_finalized_delete
    BEFORE DELETE ON utility_bills
    FOR EACH ROW
    BEGIN
        SELECT CASE
            WHEN EXISTS (
                SELECT 1 FROM billing_periods
                WHERE period_code = OLD.period_code AND status = 'FINALIZED'
            )
            THEN RAISE(ABORT, 'Cannot delete utility_bills of a finalized billing period')
        END;
    END;
    """,
]


@event.listens_for(db.metadata, "after_create")
def _create_sqlite_views_and_triggers(_target, connection, **_kwargs):
    """Tự động sinh VIEW `v_invoice_summary` và các SQLite TRIGGER ngay sau `db.create_all()`."""
    if connection.dialect.name != "sqlite":
        return
    connection.execute(text(SQL_VIEW_INVOICE_SUMMARY))
    for trigger_sql in SQLITE_TRIGGERS:
        connection.execute(text(trigger_sql))
