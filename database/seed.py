"""Script nạp dữ liệu mẫu chuẩn hóa (Phương án A) cho Phần mềm BlueMoon v1.0.

Cách chạy từ thư mục gốc dự án:
    python database/seed.py          # Nạp dữ liệu nếu CSDL đang trống (an toàn khi chạy lại)
    python database/seed.py --reset  # Xóa sạch và nạp lại toàn bộ dữ liệu mẫu
"""

import argparse
from datetime import date, datetime
from decimal import Decimal
import os
import sys

# Bảo đảm import được package `app` khi chạy trực tiếp `python database/seed.py`
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from sqlalchemy import text  # noqa: E402

from app import create_app  # noqa: E402
from app.models import (  # noqa: E402
    APT_TYPE_PENTHOUSE,
    APT_TYPE_STANDARD,
    Apartment,
    BillingPeriod,
    CHANGE_HOUSEHOLD_MOVE_OUT,
    CHANGE_RESIDENT_ADD,
    CHANGE_RESIDENT_MOVE_OUT,
    CHANNEL_DIRECT,
    CHANNEL_ONLINE,
    FEE_GROUP_MANDATORY,
    FEE_GROUP_VOLUNTARY,
    FEE_STATUS_CLOSED,
    FEE_STATUS_OPEN,
    FEE_SUBTYPE_MANAGEMENT,
    FEE_SUBTYPE_SERVICE,
    FeeType,
    GENDER_FEMALE,
    GENDER_MALE,
    HOUSEHOLD_ACTIVE,
    HOUSEHOLD_MOVED_OUT,
    Household,
    HouseholdHistory,
    Invoice,
    InvoiceItem,
    METHOD_BANK_TRANSFER,
    METHOD_CASH,
    METHOD_VIETQR,
    NOTIF_MANDATORY,
    NOTIF_VOLUNTARY,
    Notification,
    PAYMENT_CONFIRMED,
    PAYMENT_MANDATORY,
    PAYMENT_PENDING,
    PAYMENT_REJECTED,
    PAYMENT_VOLUNTARY,
    PERIOD_STATUS_FINALIZED,
    Payment,
    PaymentAllocation,
    RESIDENCE_MOVED_OUT,
    RESIDENCE_PERMANENT,
    RESIDENCE_TEMPORARY_ABSENCE,
    RESIDENCE_TEMPORARY_RESIDENCE,
    ROLE_BQT,
    ROLE_RESIDENT,
    Resident,
    ResidentHistory,
    TEMP_STATUS_ACTIVE,
    TEMP_TYPE_ABSENCE,
    TEMP_TYPE_RESIDENCE,
    TemporaryResidence,
    User,
    db,
)


def _reset_database() -> None:
    """Xóa sạch VIEW, bảng cũ và tái tạo toàn bộ lược đồ SQLite an toàn khóa ngoại."""
    db.session.remove()
    with db.engine.begin() as conn:
        if db.engine.dialect.name == "sqlite":
            conn.execute(text("PRAGMA foreign_keys=OFF;"))
            conn.execute(text("DROP VIEW IF EXISTS v_invoice_summary;"))
            for table_name in list(db.metadata.tables.keys()):
                conn.execute(text(f'DROP TABLE IF EXISTS "{table_name}";'))
            conn.execute(text("PRAGMA foreign_keys=ON;"))
        else:
            db.metadata.drop_all(bind=conn)
    db.create_all()


def seed_all(reset: bool = False) -> None:
    """Nạp đầy đủ dữ liệu mẫu bao phủ cả 5 phân hệ BlueMoon v1.0."""
    if reset:
        print("[*] Đang đặt lại cơ sở dữ liệu (--reset)...")
        _reset_database()
    else:
        db.create_all()
        if User.query.first() is not None:
            print(
                "[!] Cơ sở dữ liệu đã có dữ liệu. Bỏ qua bước nạp (dùng --reset để nạp lại)."
            )
            return

    rounds = 12

    # ------------------------------------------------------------------
    # 1. TÀI KHOẢN BAN QUẢN TRỊ KHỞI TẠO SẴN
    # ------------------------------------------------------------------
    bqt_admin = User(
        username="bqt_admin",
        role=ROLE_BQT,
        full_name="Trần Thị Bình",
        phone="0987654321",
        email="binh.tt@bluemoon.vn",
        is_active=True,
    )
    bqt_admin.set_password("BlueMoon@2026", rounds=rounds)

    bqt_ketoan = User(
        username="bqt_ketoan",
        role=ROLE_BQT,
        full_name="Phạm Minh Đức",
        phone="0987654322",
        email="duc.pm@bluemoon.vn",
        is_active=True,
    )
    bqt_ketoan.set_password("BlueMoon@2026", rounds=rounds)

    db.session.add_all([bqt_admin, bqt_ketoan])
    db.session.flush()

    # ------------------------------------------------------------------
    # 2. DANH MỤC 12 CĂN HỘ (status suy diễn động từ hộ ACTIVE)
    # ------------------------------------------------------------------
    apartments_spec = [
        ("0601", "Tầng 6", 6, Decimal("68.0"), APT_TYPE_STANDARD),
        ("0602", "Tầng 6", 6, Decimal("74.5"), APT_TYPE_STANDARD),
        ("0801", "Tầng 8", 8, Decimal("78.0"), APT_TYPE_STANDARD),
        ("0802", "Tầng 8", 8, Decimal("78.0"), APT_TYPE_STANDARD),
        ("12A01", "Tầng 12A", 13, Decimal("92.0"), APT_TYPE_STANDARD),
        ("12A05", "Tầng 12A", 13, Decimal("85.5"), APT_TYPE_STANDARD),
        ("12A06", "Tầng 12A", 13, Decimal("85.5"), APT_TYPE_STANDARD),
        ("1501", "Tầng 15", 15, Decimal("70.0"), APT_TYPE_STANDARD),
        ("1502", "Tầng 15", 15, Decimal("82.0"), APT_TYPE_STANDARD),
        ("2001", "Tầng 20", 20, Decimal("96.5"), APT_TYPE_STANDARD),
        ("2004", "Tầng 20", 20, Decimal("96.5"), APT_TYPE_STANDARD),
        ("3001", "Tầng 30 (Penthouse)", 30, Decimal("145.5"), APT_TYPE_PENTHOUSE),
    ]
    apt_map: dict[str, Apartment] = {}
    for num, floor_lbl, floor_num, area, apt_type in apartments_spec:
        apt = Apartment(
            apartment_number=num,
            floor=floor_lbl,
            floor_number=floor_num,
            area_sqm=area,
            apartment_type=apt_type,
            created_by=bqt_admin.id,
        )
        db.session.add(apt)
        apt_map[num] = apt
    db.session.flush()

    # ------------------------------------------------------------------
    # 3. HỘ GIA ĐÌNH (9 ĐANG CƯ TRÚ + 1 ĐÃ CHUYỂN ĐI) & NHÂN KHẨU
    # ------------------------------------------------------------------
    households_spec = [
        ("HK00601", "0601", date(2023, 6, 1), None, "0904111222", "cuong.lv0601@gmail.com", HOUSEHOLD_ACTIVE),
        ("HK00602", "0602", date(2023, 8, 12), None, "0904111333", "tuan.pm0602@gmail.com", HOUSEHOLD_ACTIVE),
        ("HK00801", "0801", date(2024, 1, 10), None, "0904111444", "huong.nt0801@gmail.com", HOUSEHOLD_ACTIVE),
        ("HK00802", "0802", date(2023, 4, 20), date(2026, 9, 15), "0904111555", "long.dt0802@gmail.com", HOUSEHOLD_MOVED_OUT),
        ("HK012A01", "12A01", date(2023, 3, 5), None, "0904111666", "hung.nv12a01@gmail.com", HOUSEHOLD_ACTIVE),
        ("HK012A05", "12A05", date(2023, 5, 15), None, "0912345678", "an.nv12a05@gmail.com", HOUSEHOLD_ACTIVE),
        ("HK01501", "1501", date(2024, 2, 1), None, "0904111777", "dung.ht1501@gmail.com", HOUSEHOLD_ACTIVE),
        ("HK01502", "1502", date(2024, 5, 20), None, "0904111888", "khanh.pq1502@gmail.com", HOUSEHOLD_ACTIVE),
        ("HK02001", "2001", date(2023, 11, 8), None, "0904111999", "mai.vt2001@gmail.com", HOUSEHOLD_ACTIVE),
        ("HK03001", "3001", date(2023, 12, 1), None, "0905222111", "son.th3001@gmail.com", HOUSEHOLD_ACTIVE),
    ]
    hh_map: dict[str, Household] = {}
    for code, apt_num, move_in, move_out, phone, email, status in households_spec:
        hh = Household(
            household_code=code,
            apartment_id=apt_map[apt_num].id,
            move_in_date=move_in,
            move_out_date=move_out,
            contact_phone=phone,
            contact_email=email,
            status=status,
            created_by=bqt_admin.id,
        )
        db.session.add(hh)
        hh_map[code] = hh
    db.session.flush()

    def add_resident(
        hh_code: str,
        full_name: str,
        dob: date | None,
        gender: str | None,
        cccd: str | None,
        rel: str,
        is_head: bool = False,
        phone: str | None = None,
        email: str | None = None,
        status: str = RESIDENCE_PERMANENT,
        hometown: str = "Hà Nội",
        occupation: str = "Nhân viên văn phòng",
    ) -> Resident:
        r = Resident(
            household_id=hh_map[hh_code].id,
            full_name=full_name,
            date_of_birth=dob,
            gender=gender,
            cccd=cccd,
            relationship_to_head=rel,
            is_head=is_head,
            phone=phone,
            email=email,
            hometown=hometown,
            ethnicity="Kinh",
            occupation=occupation,
            residence_status=status,
            created_by=bqt_admin.id,
        )
        db.session.add(r)
        db.session.flush()
        return r

    # Hộ 12A05 (Hộ chuẩn minh họa trong SRS: Nguyễn Văn An, vợ, con < 14t chưa CCCD, khách tạm trú)
    r_an_12a05 = add_resident(
        "HK012A05", "Nguyễn Văn An", date(1990, 8, 15), GENDER_MALE,
        "001090012345", "Chủ hộ", is_head=True, phone="0912345678", email="an.nv12a05@gmail.com",
        occupation="Kỹ sư phần mềm",
    )
    add_resident(
        "HK012A05", "Trần Thị Mai", date(1992, 3, 20), GENDER_FEMALE,
        "001192045678", "Vợ", phone="0912345679", occupation="Kế toán",
    )
    add_resident(
        "HK012A05", "Nguyễn Minh Anh", date(2018, 4, 10), GENDER_FEMALE,
        None, "Con", occupation="Học sinh",
    )
    # Khách Tạm trú tại 12A05: có đầy đủ ngày sinh và giới tính
    r_tamtru_12a05 = add_resident(
        "HK012A05", "Lê Hoàng Nam", date(1995, 5, 12), GENDER_MALE,
        "001095008812", "Khách tạm trú", is_head=False,
        status=RESIDENCE_TEMPORARY_RESIDENCE, hometown="Hà Đông, Hà Nội", occupation="Kỹ sư",
    )

    # Hộ 0601 (có 1 thành viên Tạm vắng)
    r_cuong_0601 = add_resident(
        "HK00601", "Lê Văn Cường", date(1985, 11, 2), GENDER_MALE,
        "001085003344", "Chủ hộ", is_head=True, phone="0904111222", email="cuong.lv0601@gmail.com",
    )
    r_lan_0601 = add_resident(
        "HK00601", "Nguyễn Thị Lan", date(1987, 7, 19), GENDER_FEMALE,
        "001187003345", "Vợ", status=RESIDENCE_TEMPORARY_ABSENCE,
    )

    # Hộ 0602 (chưa tạo tài khoản cư dân -> dùng test UC02; có trẻ <14t chưa CCCD)
    add_resident(
        "HK00602", "Phạm Minh Tuấn", date(1988, 1, 25), GENDER_MALE,
        "001088004411", "Chủ hộ", is_head=True, phone="0904111333", email="tuan.pm0602@gmail.com",
    )
    add_resident(
        "HK00602", "Phạm Gia Bảo", date(2020, 9, 5), GENDER_MALE,
        None, "Con", occupation="Mầm non",
    )

    # Hộ 0801
    add_resident(
        "HK00801", "Nguyễn Thu Hương", date(1991, 5, 14), GENDER_FEMALE,
        "001191005522", "Chủ hộ", is_head=True, phone="0904111444", email="huong.nt0801@gmail.com",
    )

    # Hộ 0802 (Đã chuyển đi — giữ is_head=True trên chủ hộ cuối để truy vết lịch sử)
    r_long_0802 = add_resident(
        "HK00802", "Đỗ Thành Long", date(1984, 10, 30), GENDER_MALE,
        "001084009901", "Chủ hộ", is_head=True, status=RESIDENCE_MOVED_OUT,
        phone="0904111555", email="long.dt0802@gmail.com",
    )

    # Hộ 12A01 (có 1 nhân khẩu lịch sử đã chuyển đi)
    add_resident(
        "HK012A01", "Nguyễn Văn Hùng", date(1982, 4, 12), GENDER_MALE,
        "001082006611", "Chủ hộ", is_head=True, phone="0904111666", email="hung.nv12a01@gmail.com",
    )
    add_resident(
        "HK012A01", "Hoàng Thị Hà", date(1984, 9, 18), GENDER_FEMALE,
        "001184006612", "Vợ",
    )
    r_hai_12a01 = add_resident(
        "HK012A01", "Nguyễn Văn Hải", date(2003, 6, 1), GENDER_MALE,
        "001203006613", "Con", status=RESIDENCE_MOVED_OUT,
    )

    # Hộ 1501
    r_dung_1501 = add_resident(
        "HK01501", "Hoàng Tiến Dũng", date(1989, 12, 10), GENDER_MALE,
        "001089007711", "Chủ hộ", is_head=True, phone="0904111777", email="dung.ht1501@gmail.com",
    )

    # Hộ 1502, 2001, 3001 (chưa tạo tài khoản cư dân)
    add_resident(
        "HK01502", "Phan Quốc Khánh", date(1986, 2, 14), GENDER_MALE,
        "001086008811", "Chủ hộ", is_head=True, phone="0904111888", email="khanh.pq1502@gmail.com",
    )
    add_resident(
        "HK02001", "Vũ Thị Mai", date(1979, 8, 22), GENDER_FEMALE,
        "001179009911", "Chủ hộ", is_head=True, phone="0904111999", email="mai.vt2001@gmail.com",
    )
    add_resident(
        "HK03001", "Trịnh Hoàng Sơn", date(1976, 3, 8), GENDER_MALE,
        "001076001122", "Chủ hộ", is_head=True, phone="0905222111", email="son.th3001@gmail.com",
        occupation="Giám đốc doanh nghiệp",
    )
    add_resident(
        "HK03001", "Ngô Thị Linh", date(1980, 11, 20), GENDER_FEMALE,
        "001180001123", "Vợ",
    )

    # ------------------------------------------------------------------
    # 4. LỊCH SỬ BIẾN ĐỘNG & HỒ SƠ TẠM TRÚ / TẠM VẮNG (UC06, UC08, UC09)
    # ------------------------------------------------------------------
    db.session.add(
        HouseholdHistory(
            change_code="BDH202609_001",
            household_id=hh_map["HK00802"].id,
            change_type=CHANGE_HOUSEHOLD_MOVE_OUT,
            change_date=date(2026, 9, 15),
            reason="Chuyển công tác vào TP. Hồ Chí Minh",
            destination_address="Quận 7, TP. Hồ Chí Minh",
            old_head_id=r_long_0802.id,
            details="Hộ chuyển đi toàn bộ; vô hiệu hóa tài khoản cư dân liên kết.",
            recorded_by=bqt_admin.id,
        )
    )
    db.session.add_all(
        [
            ResidentHistory(
                change_code="BDN202610_001",
                resident_id=r_hai_12a01.id,
                household_id=hh_map["HK012A01"].id,
                change_type=CHANGE_RESIDENT_MOVE_OUT,
                change_date=date(2026, 10, 5),
                destination_or_reason="Chuyển ra ở riêng tại quận Cầu Giấy, Hà Nội",
                recorded_by=bqt_admin.id,
            ),
            ResidentHistory(
                change_code="BDN202611_001",
                resident_id=r_tamtru_12a05.id,
                household_id=hh_map["HK012A05"].id,
                change_type=CHANGE_RESIDENT_ADD,
                change_date=date(2026, 11, 1),
                destination_or_reason="Đăng ký tạm trú ngắn hạn tại căn hộ 12A05",
                recorded_by=bqt_admin.id,
            ),
        ]
    )
    db.session.add_all(
        [
            TemporaryResidence(
                record_code="TT202611_001",
                record_type=TEMP_TYPE_RESIDENCE,
                household_id=hh_map["HK012A05"].id,
                resident_id=r_tamtru_12a05.id,
                permanent_address_or_destination="Phường Quang Trung, Hà Đông, Hà Nội",
                start_date=date(2026, 11, 1),
                end_date=date(2027, 6, 30),
                reason="Lưu trú công tác ngắn hạn",
                status=TEMP_STATUS_ACTIVE,
                recorded_by=bqt_admin.id,
            ),
            TemporaryResidence(
                record_code="TV202611_001",
                record_type=TEMP_TYPE_ABSENCE,
                household_id=hh_map["HK00601"].id,
                resident_id=r_lan_0601.id,
                permanent_address_or_destination="Thành phố Hải Phòng",
                start_date=date(2026, 11, 5),
                end_date=date(2027, 6, 30),
                reason="Công tác dài ngày tại chi nhánh",
                status=TEMP_STATUS_ACTIVE,
                recorded_by=bqt_admin.id,
            ),
        ]
    )

    # ------------------------------------------------------------------
    # 5. TÀI KHOẢN CƯ DÂN (3 ĐANG HOẠT ĐỘNG + 1 HẾT HIỆU LỰC)
    # ------------------------------------------------------------------
    resident_users_spec = [
        ("cudan_12a05", hh_map["HK012A05"], r_an_12a05, True, None),
        ("cudan_0601", hh_map["HK00601"], r_cuong_0601, True, None),
        ("cudan_1501", hh_map["HK01501"], r_dung_1501, True, None),
        (
            "cudan_0802_old",
            hh_map["HK00802"],
            r_long_0802,
            False,
            "Hộ gia đình đã chuyển đi ngày 15/09/2026",
        ),
    ]
    user_map: dict[str, User] = {}
    for uname, hh, res, active, reason in resident_users_spec:
        u = User(
            username=uname,
            role=ROLE_RESIDENT,
            full_name=res.full_name,
            phone=res.phone or hh.contact_phone,
            email=res.email or hh.contact_email,
            household_id=hh.id,
            resident_id=res.id,
            is_active=active,
            deactivated_at=datetime(2026, 9, 15, 10, 0) if not active else None,
            deactivation_reason=reason,
        )
        u.set_password("BlueMoon@2026", rounds=rounds)
        db.session.add(u)
        user_map[uname] = u
    db.session.flush()

    # ------------------------------------------------------------------
    # 6. DANH MỤC KHOẢN THU (UC12) — Mở đến năm 2027 phục vụ bảo vệ đồ án
    # ------------------------------------------------------------------
    fee_service = FeeType(
        code="PHI_DV_CC",
        name="Phí dịch vụ chung cư",
        fee_group=FEE_GROUP_MANDATORY,
        mandatory_subtype=FEE_SUBTYPE_SERVICE,
        unit_price=10000,
        start_date=date(2026, 1, 1),
        end_date=date(2027, 12, 31),
        status=FEE_STATUS_OPEN,
        description="Vệ sinh, an ninh, thang máy, chiếu sáng công cộng (khung 2.500–16.500 đ/m²).",
        created_by=bqt_admin.id,
    )
    fee_mgmt = FeeType(
        code="PHI_QL_CC",
        name="Phí quản lý chung cư",
        fee_group=FEE_GROUP_MANDATORY,
        mandatory_subtype=FEE_SUBTYPE_MANAGEMENT,
        unit_price=7000,
        start_date=date(2026, 1, 1),
        end_date=date(2027, 12, 31),
        status=FEE_STATUS_OPEN,
        description="Phí quản lý vận hành tòa nhà (tối thiểu 7.000 đ/m²/tháng).",
        created_by=bqt_admin.id,
    )
    fund_vnn = FeeType(
        code="DG2026_VNN",
        name="Quỹ vì người nghèo năm 2026",
        fee_group=FEE_GROUP_VOLUNTARY,
        suggested_amount=200000,
        start_date=date(2026, 11, 1),
        end_date=date(2027, 6, 30),
        status=FEE_STATUS_OPEN,
        description="Vận động cư dân BlueMoon ủng hộ hộ nghèo dịp cuối năm 2026.",
        created_by=bqt_admin.id,
    )
    fund_bd = FeeType(
        code="DG2026_BD",
        name="Quỹ biển đảo quê hương 2026",
        fee_group=FEE_GROUP_VOLUNTARY,
        suggested_amount=100000,
        start_date=date(2026, 11, 1),
        end_date=date(2027, 6, 30),
        status=FEE_STATUS_OPEN,
        description="Chung tay hướng về cán bộ, chiến sĩ và nhân dân vùng biển đảo.",
        created_by=bqt_admin.id,
    )
    fund_closed = FeeType(
        code="DG2026_BL",
        name="Quỹ hỗ trợ đồng bào bão lũ 2026",
        fee_group=FEE_GROUP_VOLUNTARY,
        suggested_amount=300000,
        start_date=date(2026, 9, 1),
        end_date=date(2026, 10, 15),
        status=FEE_STATUS_CLOSED,
        description="Đợt vận động đã kết thúc và bàn giao cho Ủy ban MTTQ phường.",
        created_by=bqt_admin.id,
    )
    db.session.add_all([fee_service, fee_mgmt, fund_vnn, fund_bd, fund_closed])
    db.session.flush()

    # ------------------------------------------------------------------
    # 7. HAI KỲ THU PHÍ BẮT BUỘC (10/2026 & 11/2026) & HÓA ĐƠN (UC13)
    # ------------------------------------------------------------------
    p_oct = BillingPeriod(
        period_code="2026-10",
        month=10,
        year=2026,
        due_date=date(2026, 10, 15),
        status=PERIOD_STATUS_FINALIZED,
        notes="Kỳ thu phí vận hành tháng 10/2026",
        created_by=bqt_admin.id,
    )
    p_nov = BillingPeriod(
        period_code="2026-11",
        month=11,
        year=2026,
        due_date=date(2026, 11, 15),
        status=PERIOD_STATUS_FINALIZED,
        notes="Kỳ thu phí vận hành tháng 11/2026",
        created_by=bqt_admin.id,
    )
    db.session.add_all([p_oct, p_nov])
    db.session.flush()

    active_hh_codes = [
        "HK00601", "HK00602", "HK00801", "HK012A01", "HK012A05",
        "HK01501", "HK01502", "HK02001", "HK03001",
    ]

    def create_invoice_for(period: BillingPeriod, hh_code: str, prev_debt: int) -> Invoice:
        hh = hh_map[hh_code]
        area = hh.apartment.area_sqm
        amt_dv = int(round(float(area) * fee_service.unit_price))
        amt_ql = int(round(float(area) * fee_mgmt.unit_price))
        inv = Invoice(
            billing_period_id=period.id,
            household_id=hh.id,
            previous_debt_snapshot=prev_debt,
            created_by=bqt_admin.id,
        )
        db.session.add(inv)
        db.session.flush()
        db.session.add_all(
            [
                InvoiceItem(
                    invoice_id=inv.id,
                    fee_type_id=fee_service.id,
                    fee_name_snapshot=fee_service.name,
                    area_sqm_snapshot=area,
                    unit_price_snapshot=fee_service.unit_price,
                    amount=amt_dv,
                ),
                InvoiceItem(
                    invoice_id=inv.id,
                    fee_type_id=fee_mgmt.id,
                    fee_name_snapshot=fee_mgmt.name,
                    area_sqm_snapshot=area,
                    unit_price_snapshot=fee_mgmt.unit_price,
                    amount=amt_ql,
                ),
            ]
        )
        db.session.flush()
        return inv

    oct_invoices: dict[str, Invoice] = {}
    for code in active_hh_codes:
        oct_invoices[code] = create_invoice_for(p_oct, code, prev_debt=0)

    # ------------------------------------------------------------------
    # 8. GIAO DỊCH & PHÂN BỔ KỲ 10/2026 + 11/2026 (ĐẦY ĐỦ PAYMENT_ALLOCATIONS)
    # ------------------------------------------------------------------
    # 8.1. Kỳ 10/2026: 8 hộ đã thanh toán đủ (chỉ HK012A01 còn nợ tồn đọng)
    pay_oct_12a05 = Payment(
        transaction_code="GD-202610-0001",
        receipt_code="BL-202610-0001",
        household_id=hh_map["HK012A05"].id,
        payment_type=PAYMENT_MANDATORY,
        channel=CHANNEL_ONLINE,
        amount=oct_invoices["HK012A05"].total_amount,
        payment_method=METHOD_VIETQR,
        bank_ref_code="FT26283100001",
        transfer_time=datetime(2026, 10, 10, 19, 30),
        payment_date=date(2026, 10, 10),
        notes="Thanh toán đủ phí kỳ 10/2026",
        status=PAYMENT_CONFIRMED,
        submitted_by=user_map["cudan_12a05"].id,
        confirmed_by=bqt_admin.id,
        confirmed_at=datetime(2026, 10, 11, 9, 0),
    )
    db.session.add(pay_oct_12a05)
    db.session.flush()
    db.session.add(
        PaymentAllocation(
            payment_id=pay_oct_12a05.id,
            invoice_id=oct_invoices["HK012A05"].id,
            allocated_amount=oct_invoices["HK012A05"].total_amount,
        )
    )

    oct_other_paid = [
        "HK00601", "HK00602", "HK00801", "HK01501", "HK01502", "HK02001", "HK03001"
    ]
    for idx, code in enumerate(oct_other_paid, start=2):
        inv = oct_invoices[code]
        pay = Payment(
            transaction_code=f"GD-202610-{idx:04d}",
            receipt_code=f"BL-202610-{idx:04d}",
            household_id=hh_map[code].id,
            payment_type=PAYMENT_MANDATORY,
            channel=CHANNEL_DIRECT,
            amount=inv.total_amount,
            payment_method=METHOD_CASH,
            payment_date=date(2026, 10, 12),
            notes=f"Thu trực tiếp phí kỳ 10/2026 hộ {code}",
            status=PAYMENT_CONFIRMED,
            submitted_by=bqt_ketoan.id,
            confirmed_by=bqt_ketoan.id,
            confirmed_at=datetime(2026, 10, 12, 16, 0),
        )
        db.session.add(pay)
        db.session.flush()
        db.session.add(
            PaymentAllocation(
                payment_id=pay.id,
                invoice_id=inv.id,
                allocated_amount=inv.total_amount,
            )
        )
    db.session.flush()

    # Khởi tạo hóa đơn kỳ 11/2026 (nạp previous_debt_snapshot từ dư nợ thực tế kỳ 10/2026)
    nov_invoices: dict[str, Invoice] = {}
    for code in active_hh_codes:
        prev = oct_invoices[code].remaining_debt
        nov_invoices[code] = create_invoice_for(p_nov, code, prev_debt=prev)

    # 8.2. Kỳ 11/2026 — Giao dịch thực tế tạo đủ 4 trạng thái (PAID, PARTIAL, PENDING, UNPAID):
    # (a) 12A05: PARTIAL (đã xác nhận 855.000 đ) + 1 giao dịch REJECTED
    pay_nov_12a05 = Payment(
        transaction_code="GD-202611-0001",
        receipt_code="BL-202611-0001",
        household_id=hh_map["HK012A05"].id,
        payment_type=PAYMENT_MANDATORY,
        channel=CHANNEL_ONLINE,
        amount=855000,
        payment_method=METHOD_BANK_TRANSFER,
        bank_ref_code="FT263149827105",
        transfer_time=datetime(2026, 11, 10, 19, 45),
        payment_date=date(2026, 11, 10),
        notes="Nộp trước phần Phí dịch vụ tháng 11/2026",
        status=PAYMENT_CONFIRMED,
        submitted_by=user_map["cudan_12a05"].id,
        confirmed_by=bqt_admin.id,
        confirmed_at=datetime(2026, 11, 11, 8, 30),
    )
    db.session.add(pay_nov_12a05)
    db.session.flush()
    db.session.add(
        PaymentAllocation(
            payment_id=pay_nov_12a05.id,
            invoice_id=nov_invoices["HK012A05"].id,
            allocated_amount=855000,
        )
    )

    pay_rejected_12a05 = Payment(
        transaction_code="GD-202611-0002",
        receipt_code=None,
        household_id=hh_map["HK012A05"].id,
        payment_type=PAYMENT_MANDATORY,
        channel=CHANNEL_ONLINE,
        amount=598500,
        payment_method=METHOD_VIETQR,
        bank_ref_code="FT263160000999",
        transfer_time=datetime(2026, 11, 12, 21, 10),
        payment_date=date(2026, 11, 12),
        notes="Thanh toán phần còn lại kỳ 11/2026",
        status=PAYMENT_REJECTED,
        rejection_reason="Số tiền chuyển khoản chưa về tài khoản BQT tại thời điểm đối soát.",
        submitted_by=user_map["cudan_12a05"].id,
        confirmed_by=bqt_ketoan.id,
        confirmed_at=datetime(2026, 11, 13, 10, 15),
    )
    db.session.add(pay_rejected_12a05)
    db.session.flush()
    db.session.add(
        PaymentAllocation(
            payment_id=pay_rejected_12a05.id,
            invoice_id=nov_invoices["HK012A05"].id,
            allocated_amount=598500,
        )
    )

    # (b) 0601: PENDING (chờ BQT xác nhận toàn phần 1.156.000 đ)
    pay_pending_0601 = Payment(
        transaction_code="GD-202611-0003",
        receipt_code=None,
        household_id=hh_map["HK00601"].id,
        payment_type=PAYMENT_MANDATORY,
        channel=CHANNEL_ONLINE,
        amount=nov_invoices["HK00601"].total_amount,
        payment_method=METHOD_VIETQR,
        bank_ref_code="FT263180012345",
        transfer_time=datetime(2026, 11, 14, 20, 5),
        payment_date=date(2026, 11, 14),
        notes="Căn hộ 0601 nộp đủ phí tháng 11/2026",
        status=PAYMENT_PENDING,
        submitted_by=user_map["cudan_0601"].id,
    )
    db.session.add(pay_pending_0601)
    db.session.flush()
    db.session.add(
        PaymentAllocation(
            payment_id=pay_pending_0601.id,
            invoice_id=nov_invoices["HK00601"].id,
            allocated_amount=nov_invoices["HK00601"].total_amount,
        )
    )

    # (c) 1501, 0801, 2001: PAID (thu trực tiếp tại văn phòng BQT)
    nov_direct_paid = [
        ("HK01501", "GD-202611-0004", "BL-202611-0002", nov_invoices["HK01501"].total_amount, date(2026, 11, 12)),
        ("HK00801", "GD-202611-0005", "BL-202611-0003", nov_invoices["HK00801"].total_amount, date(2026, 11, 13)),
        ("HK02001", "GD-202611-0006", "BL-202611-0004", nov_invoices["HK02001"].total_amount, date(2026, 11, 14)),
        # (d) 1502: PARTIAL (thu một phần 700.000 đ tại văn phòng)
        ("HK01502", "GD-202611-0007", "BL-202611-0005", 700000, date(2026, 11, 14)),
    ]
    for code, tx_code, rc_code, amt, p_date in nov_direct_paid:
        pay = Payment(
            transaction_code=tx_code,
            receipt_code=rc_code,
            household_id=hh_map[code].id,
            payment_type=PAYMENT_MANDATORY,
            channel=CHANNEL_DIRECT,
            amount=amt,
            payment_method=METHOD_CASH,
            payment_date=p_date,
            notes=f"Thu trực tiếp tại văn phòng BQT ({code})",
            status=PAYMENT_CONFIRMED,
            submitted_by=bqt_ketoan.id,
            confirmed_by=bqt_ketoan.id,
            confirmed_at=datetime(p_date.year, p_date.month, p_date.day, 15, 20),
        )
        db.session.add(pay)
        db.session.flush()
        db.session.add(
            PaymentAllocation(
                payment_id=pay.id,
                invoice_id=nov_invoices[code].id,
                allocated_amount=amt,
            )
        )

    # 8.3. Đóng góp tự nguyện (đã duyệt + chờ duyệt để test UC17/UC19/UC22)
    db.session.add_all(
        [
            Payment(
                transaction_code="GDDG-202611-0001",
                receipt_code="BLDG-202611-0001",
                household_id=hh_map["HK012A05"].id,
                payment_type=PAYMENT_VOLUNTARY,
                channel=CHANNEL_DIRECT,
                fee_type_id=fund_vnn.id,
                amount=200000,
                payment_method=METHOD_CASH,
                payment_date=date(2026, 11, 8),
                notes="Gia đình 12A05 ủng hộ Quỹ vì người nghèo",
                status=PAYMENT_CONFIRMED,
                submitted_by=bqt_admin.id,
                confirmed_by=bqt_admin.id,
                confirmed_at=datetime(2026, 11, 8, 16, 0),
            ),
            Payment(
                transaction_code="GDDG-202611-0002",
                receipt_code="BLDG-202611-0002",
                household_id=hh_map["HK03001"].id,
                payment_type=PAYMENT_VOLUNTARY,
                channel=CHANNEL_DIRECT,
                fee_type_id=fund_vnn.id,
                amount=1000000,
                payment_method=METHOD_BANK_TRANSFER,
                bank_ref_code="FT263100098765",
                transfer_time=datetime(2026, 11, 9, 10, 0),
                payment_date=date(2026, 11, 9),
                notes="Penthouse 3001 ủng hộ Quỹ vì người nghèo",
                status=PAYMENT_CONFIRMED,
                submitted_by=bqt_ketoan.id,
                confirmed_by=bqt_ketoan.id,
                confirmed_at=datetime(2026, 11, 9, 10, 30),
            ),
            Payment(
                transaction_code="GDDG-202611-0003",
                receipt_code="BLDG-202611-0003",
                household_id=hh_map["HK01501"].id,
                payment_type=PAYMENT_VOLUNTARY,
                channel=CHANNEL_ONLINE,
                fee_type_id=fund_bd.id,
                amount=300000,
                payment_method=METHOD_VIETQR,
                bank_ref_code="FT263110055511",
                transfer_time=datetime(2026, 11, 11, 18, 45),
                payment_date=date(2026, 11, 11),
                notes="Ủng hộ Quỹ biển đảo quê hương",
                status=PAYMENT_CONFIRMED,
                submitted_by=user_map["cudan_1501"].id,
                confirmed_by=bqt_admin.id,
                confirmed_at=datetime(2026, 11, 12, 9, 15),
            ),
            Payment(
                transaction_code="GDDG-202611-0004",
                receipt_code=None,
                household_id=hh_map["HK012A05"].id,
                payment_type=PAYMENT_VOLUNTARY,
                channel=CHANNEL_ONLINE,
                fee_type_id=fund_bd.id,
                amount=150000,
                payment_method=METHOD_VIETQR,
                bank_ref_code="FT263200044422",
                transfer_time=datetime(2026, 11, 15, 20, 20),
                payment_date=date(2026, 11, 15),
                notes="Gia đình 12A05 ủng hộ Quỹ biển đảo (chờ xác nhận)",
                status=PAYMENT_PENDING,
                submitted_by=user_map["cudan_12a05"].id,
            ),
        ]
    )

    # ------------------------------------------------------------------
    # 9. THÔNG BÁO IN-APP (UC14, UC15) — 12A05 CÓ 2 CHƯA ĐỌC + 1 ĐÃ ĐỌC
    # ------------------------------------------------------------------
    bqt_bank_str = "STK: 190388889999 – Ngân hàng Techcombank – Chủ TK: BAN QUAN TRI CHUNG CU BLUEMOON"
    db.session.add_all(
        [
            Notification(
                notif_code="TB202610_001",
                batch_code="BATCH-202610-001",
                household_id=hh_map["HK012A05"].id,
                notif_type=NOTIF_MANDATORY,
                billing_period_id=p_oct.id,
                title="Thông báo thu phí bắt buộc tháng 10/2026 – Căn hộ 12A05",
                content=(
                    "Kính gửi hộ gia đình căn hộ 12A05 (Mã hộ: HK012A05),\n"
                    "Chi tiết phí tháng 10/2026 (Diện tích 85,5 m²):\n"
                    "- Phí dịch vụ chung cư (10.000 đ/m²): 855.000 VNĐ\n"
                    "- Phí quản lý chung cư (7.000 đ/m²): 598.500 VNĐ\n"
                    "Tổng phải nộp: 1.453.500 VNĐ."
                ),
                due_date=date(2026, 10, 15),
                bank_info=bqt_bank_str,
                is_read=True,
                read_at=datetime(2026, 10, 5, 19, 0),
                created_by=bqt_admin.id,
                created_at=datetime(2026, 10, 1, 8, 30),
            ),
            Notification(
                notif_code="TB202611_001",
                batch_code="BATCH-202611-001",
                household_id=hh_map["HK012A05"].id,
                notif_type=NOTIF_MANDATORY,
                billing_period_id=p_nov.id,
                title="Thông báo thu phí bắt buộc tháng 11/2026 – Căn hộ 12A05",
                content=(
                    "Kính gửi hộ gia đình căn hộ 12A05 (Mã hộ: HK012A05),\n"
                    "Chi tiết phí tháng 11/2026 (Diện tích 85,5 m²):\n"
                    "- Phí dịch vụ chung cư (10.000 đ/m²): 855.000 VNĐ\n"
                    "- Phí quản lý chung cư (7.000 đ/m²): 598.500 VNĐ\n"
                    "Tổng phải nộp kỳ 11/2026: 1.453.500 VNĐ.\n"
                    "Cú pháp chuyển khoản: 12A05 - PHI T11/2026"
                ),
                due_date=date(2026, 11, 15),
                bank_info=bqt_bank_str,
                is_read=False,
                created_by=bqt_admin.id,
                created_at=datetime(2026, 11, 1, 8, 30),
            ),
            Notification(
                notif_code="TB202611_002",
                batch_code="BATCH-202611-002",
                household_id=hh_map["HK012A05"].id,
                notif_type=NOTIF_VOLUNTARY,
                fee_type_id=fund_vnn.id,
                title="Thư ngỏ vận động Quỹ vì người nghèo năm 2026 – Căn hộ 12A05",
                content=(
                    "Kính gửi Quý cư dân căn hộ 12A05,\n"
                    "Ban quản trị chung cư BlueMoon phát động đợt quyên góp Quỹ vì người nghèo năm 2026 "
                    "trên tinh thần tự nguyện, không ép định mức.\n"
                    "Mọi khoản ủng hộ đều được công khai minh bạch và xuất biên lai điện tử."
                ),
                due_date=date(2027, 6, 30),
                bank_info=bqt_bank_str,
                is_read=False,
                created_by=bqt_admin.id,
                created_at=datetime(2026, 11, 3, 9, 0),
            ),
            Notification(
                notif_code="TB202611_003",
                batch_code="BATCH-202611-001",
                household_id=hh_map["HK00601"].id,
                notif_type=NOTIF_MANDATORY,
                billing_period_id=p_nov.id,
                title="Thông báo thu phí bắt buộc tháng 11/2026 – Căn hộ 0601",
                content=(
                    "Kính gửi hộ gia đình căn hộ 0601 (Diện tích 68,0 m²),\n"
                    "Tổng phí kỳ 11/2026: 1.156.000 VNĐ."
                ),
                due_date=date(2026, 11, 15),
                bank_info=bqt_bank_str,
                is_read=False,
                created_by=bqt_admin.id,
                created_at=datetime(2026, 11, 1, 8, 30),
            ),
            Notification(
                notif_code="TB202611_004",
                batch_code="BATCH-202611-001",
                household_id=hh_map["HK01501"].id,
                notif_type=NOTIF_MANDATORY,
                billing_period_id=p_nov.id,
                title="Thông báo thu phí bắt buộc tháng 11/2026 – Căn hộ 1501",
                content=(
                    "Kính gửi hộ gia đình căn hộ 1501 (Diện tích 70,0 m²),\n"
                    "Tổng phí kỳ 11/2026: 1.190.000 VNĐ."
                ),
                due_date=date(2026, 11, 15),
                bank_info=bqt_bank_str,
                is_read=True,
                read_at=datetime(2026, 11, 2, 10, 0),
                created_by=bqt_admin.id,
                created_at=datetime(2026, 11, 1, 8, 30),
            ),
        ]
    )

    db.session.commit()
    print("[+] Nạp dữ liệu mẫu BlueMoon v1.0 thành công!")
    print(f"    - Căn hộ: {Apartment.query.count()}")
    print(f"    - Hộ gia đình: {Household.query.count()}")
    print(f"    - Nhân khẩu: {Resident.query.count()}")
    print(f"    - Tài khoản: {User.query.count()}")
    print(f"    - Khoản thu: {FeeType.query.count()}")
    print(f"    - Kỳ thu phí: {BillingPeriod.query.count()} | Phiếu thu: {Invoice.query.count()}")
    print(f"    - Giao dịch: {Payment.query.count()} | Phân bổ: {PaymentAllocation.query.count()} | Thông báo: {Notification.query.count()}")


def main() -> None:
    parser = argparse.ArgumentParser(description="Nạp dữ liệu mẫu cho BlueMoon v1.0")
    parser.add_argument(
        "--reset",
        action="store_true",
        help="Xóa toàn bộ bảng và nạp lại dữ liệu mẫu từ đầu.",
    )
    args = parser.parse_args()

    app = create_app()
    with app.app_context():
        seed_all(reset=args.reset)


if __name__ == "__main__":
    main()
