"""Kiểm thử phi chức năng Hiệu năng: NFR-004 (<= 2.000 ms) và NFR-005 (<= 5.000 ms)."""

from datetime import date, timedelta
import os
import re
import tempfile
import time
import unittest

from app import create_app
from app.models import (
    Apartment,
    BillingPeriod,
    CHANNEL_DIRECT,
    FEE_GROUP_MANDATORY,
    FeeType,
    HOUSEHOLD_ACTIVE,
    Household,
    Invoice,
    InvoiceItem,
    METHOD_BANK_TRANSFER,
    PAYMENT_CONFIRMED,
    PAYMENT_MANDATORY,
    Payment,
    PaymentAllocation,
    PERIOD_STATUS_FINALIZED,
    RESIDENCE_PERMANENT,
    Resident,
    UTILITY_ELECTRICITY,
    UTILITY_INTERNET,
    UTILITY_WATER,
    User,
    UtilityBill,
    VEHICLE_ACTIVE,
    VEHICLE_TYPE_CAR,
    VEHICLE_TYPE_MOTORBIKE,
    Vehicle,
    db,
    utc_now,
)
from app.modules.auth.routes import _failed_login_tracker
from database.seed import seed_all
from tests.base import TestConfig


class PerformanceNFRTest(unittest.TestCase):
    """Đo hiệu năng thực tế trên tập dữ liệu giả lập ~100 căn hộ, ~350 nhân khẩu, ~125 xe và 6 kỳ phí."""

    @classmethod
    def setUpClass(cls) -> None:
        super().setUpClass()
        _failed_login_tracker.clear()
        cls.tmpdir = tempfile.TemporaryDirectory()
        db_path = os.path.join(cls.tmpdir.name, "perf_bluemoon.db")
        uploads_path = os.path.join(cls.tmpdir.name, "uploads")

        class _PerfConfig(TestConfig):
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_path}"
            INSTANCE_DIR = cls.tmpdir.name
            UPLOAD_FOLDER = uploads_path

        cls.app = create_app(_PerfConfig)
        cls.measurements: list[tuple[str, str, float, int]] = []

        with cls.app.app_context():
            seed_all(reset=True)
            cls._populate_large_dataset()

    @classmethod
    def tearDownClass(cls) -> None:
        if cls.measurements:
            print("\n[Số đo hiệu năng — 100 căn hộ / ~355 nhân khẩu / ~125 xe / 6 kỳ phí]")
            print(f"{'Mã NFR':<9} | {'Thao tác':<44} | {'Đo được':>9} | {'Ngưỡng':>9}")
            print("-" * 80)
            for nfr_code, label, ms, limit_ms in cls.measurements:
                print(f"{nfr_code:<9} | {label:<44} | {ms:>6.1f} ms | <= {limit_ms:>4} ms")
        _failed_login_tracker.clear()
        with cls.app.app_context():
            db.session.remove()
            db.engine.dispose()
        cls.tmpdir.cleanup()
        super().tearDownClass()

    @classmethod
    def _populate_large_dataset(cls) -> None:
        """Bổ sung dữ liệu đạt quy mô ~100 căn hộ (95 ACTIVE + 5 VACANT), ~355 nhân khẩu, ~125 xe, 6 kỳ phí."""
        bqt = User.query.filter_by(username="bqt_admin").first()
        dv = FeeType.query.filter_by(code="PHI_DV_CC").first()
        ql = FeeType.query.filter_by(code="PHI_QL_CC").first()

        existing_apts = Apartment.query.count()
        existing_active_hhs = Household.query.filter_by(status=HOUSEHOLD_ACTIVE).count()
        need_active = max(0, 95 - existing_active_hhs)
        need_vacant = max(0, 100 - existing_apts - need_active)

        new_households: list[Household] = []
        seq = 1
        for i in range(need_active):
            floor_num = 2 + (i % 28)
            apt_num = f"{floor_num:02d}{20 + (i // 28):02d}"
            apt = Apartment(
                apartment_number=apt_num,
                floor=f"Tầng {floor_num}",
                floor_number=floor_num,
                area_sqm=75.0 + (i % 5) * 10.0,
                apartment_type="STANDARD",
            )
            db.session.add(apt)
            db.session.flush()

            hh = Household(
                household_code=f"HKP{seq:04d}",
                apartment_id=apt.id,
                move_in_date=date(2024, 1, 15),
                contact_phone=f"097{seq:07d}",
                contact_email=f"perf_hh_{seq}@bluemoon.vn",
                status=HOUSEHOLD_ACTIVE,
                created_by=bqt.id,
            )
            db.session.add(hh)
            db.session.flush()
            new_households.append(hh)

            # 3–4 nhân khẩu / hộ (~355 nhân khẩu tổng)
            members_per_hh = 4 if (i % 2 == 0) else 3
            for m_idx in range(members_per_hh):
                cccd_num = f"0010{80 + m_idx}{seq:06d}"[:12] if m_idx < 3 else None
                db.session.add(
                    Resident(
                        household_id=hh.id,
                        full_name=f"Nguyễn Văn Hiệu {seq}_{m_idx}",
                        date_of_birth=date(1985 + m_idx * 8, 5, 10) if m_idx < 3 else date(2019, 6, 1),
                        gender="MALE" if m_idx % 2 == 0 else "FEMALE",
                        cccd=cccd_num,
                        relationship_to_head="Chủ hộ" if m_idx == 0 else ("Vợ" if m_idx == 1 else "Con"),
                        is_head=(m_idx == 0),
                        residence_status=RESIDENCE_PERMANENT,
                        created_by=bqt.id,
                    )
                )

            # ~125 phương tiện ACTIVE
            db.session.add(
                Vehicle(
                    household_id=hh.id,
                    vehicle_type=VEHICLE_TYPE_MOTORBIKE,
                    license_plate=f"29P{floor_num % 10}-{seq:03d}.{i % 90 + 10}",
                    registered_date=date(2025, 1, 1),
                    status=VEHICLE_ACTIVE,
                )
            )
            if i % 3 == 0:
                db.session.add(
                    Vehicle(
                        household_id=hh.id,
                        vehicle_type=VEHICLE_TYPE_CAR,
                        license_plate=f"30P-{seq:03d}.{i % 90 + 10}",
                        registered_date=date(2025, 2, 1),
                        status=VEHICLE_ACTIVE,
                    )
                )
            seq += 1

        for v_idx in range(need_vacant):
            db.session.add(
                Apartment(
                    apartment_number=f"29{50 + v_idx:02d}",
                    floor="Tầng 29",
                    floor_number=29,
                    area_sqm=90.0,
                    apartment_type="STANDARD",
                )
            )
        db.session.flush()

        # Bổ sung 4 kỳ đã chốt 2026-06 .. 2026-09 (cộng với 2026-10, 2026-11 sẵn có = 6 kỳ)
        all_active_hhs = Household.query.filter_by(status=HOUSEHOLD_ACTIVE).all()
        pay_seq = 500
        for m in (6, 7, 8, 9):
            pcode = f"2026-{m:02d}"
            bp = BillingPeriod(
                period_code=pcode,
                month=m,
                year=2026,
                due_date=date(2026, m, 20),
                status=PERIOD_STATUS_FINALIZED,
                created_by=bqt.id,
            )
            db.session.add(bp)
            db.session.flush()
            for hh in all_active_hhs:
                area = float(hh.apartment.area_sqm)
                amt_dv = int(round(area * dv.unit_price))
                amt_ql = int(round(area * ql.unit_price))
                inv = Invoice(
                    billing_period_id=bp.id,
                    household_id=hh.id,
                    previous_debt_snapshot=0,
                    created_by=bqt.id,
                )
                db.session.add(inv)
                db.session.flush()
                db.session.add(
                    InvoiceItem(
                        invoice_id=inv.id,
                        fee_type_id=dv.id,
                        fee_name_snapshot=dv.name,
                        area_sqm_snapshot=area,
                        unit_price_snapshot=dv.unit_price,
                        amount=amt_dv,
                    )
                )
                db.session.add(
                    InvoiceItem(
                        invoice_id=inv.id,
                        fee_type_id=ql.id,
                        fee_name_snapshot=ql.name,
                        area_sqm_snapshot=area,
                        unit_price_snapshot=ql.unit_price,
                        amount=amt_ql,
                    )
                )
                pay_seq += 1
                pm = Payment(
                    transaction_code=f"GDPERF2026{m:02d}_{pay_seq:04d}",
                    receipt_code=f"BLPERF2026{m:02d}_{pay_seq:04d}",
                    household_id=hh.id,
                    payment_type=PAYMENT_MANDATORY,
                    channel=CHANNEL_DIRECT,
                    payment_method=METHOD_BANK_TRANSFER,
                    amount=amt_dv + amt_ql,
                    payment_date=date(2026, m, 12),
                    status=PAYMENT_CONFIRMED,
                    submitted_by=bqt.id,
                    confirmed_by=bqt.id,
                    confirmed_at=utc_now(),
                )
                db.session.add(pm)
                db.session.flush()
                db.session.add(
                    PaymentAllocation(
                        payment_id=pm.id,
                        invoice_id=inv.id,
                        allocated_amount=amt_dv + amt_ql,
                    )
                )

        # Dữ liệu thu hộ đầy đủ cho kỳ chưa chốt 2026-12
        existing_u = {
            (u.household_id, u.utility_type)
            for u in UtilityBill.query.filter_by(period_code="2026-12").all()
        }
        for idx, hh in enumerate(all_active_hhs):
            for utype, amt in [
                (UTILITY_ELECTRICITY, 350000 + (idx % 5) * 40000),
                (UTILITY_WATER, 95000 + (idx % 4) * 15000),
                (UTILITY_INTERNET, 220000),
            ]:
                if (hh.id, utype) not in existing_u:
                    db.session.add(
                        UtilityBill(
                            period_code="2026-12",
                            household_id=hh.id,
                            utility_type=utype,
                            amount=amt,
                        )
                    )

        db.session.commit()

    def _get_csrf(self, client, url: str = "/auth/login") -> str:
        html = client.get(url).get_data(as_text=True)
        m = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
        if not m:
            m = re.search(r'name="csrf-token"\s+content="([^"]+)"', html)
        self.assertIsNotNone(m)
        return m.group(1)

    def _measure(self, nfr_code: str, label: str, limit_ms: int, fn):
        t0 = time.perf_counter()
        res = fn()
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        self.measurements.append((nfr_code, label, elapsed_ms, limit_ms))
        self.assertLessEqual(
            elapsed_ms,
            limit_ms,
            f"{nfr_code} ({label}) mất {elapsed_ms:.1f} ms > ngưỡng {limit_ms} ms",
        )
        return res

    def test_01_nfr004_standard_operations_under_2000ms(self):
        """NFR-004: 6 thao tác tra cứu/hiển thị chuẩn <= 2.000 ms trên quy mô 100 căn hộ."""
        client = self.app.test_client()
        token = self._get_csrf(client, "/auth/login")

        r1 = self._measure(
            "NFR-004",
            "Đăng nhập BQT (UC01)",
            2000,
            lambda: client.post(
                "/auth/login",
                data={"csrf_token": token, "username": "bqt_admin", "password": "BlueMoon@2026"},
                follow_redirects=True,
            ),
        )
        self.assertEqual(r1.status_code, 200)

        for label, url in [
            ("Tải Dashboard BQT", "/dashboard"),
            ("Danh sách hộ gia đình (UC05)", "/residents/households"),
            ("Tra cứu nhân khẩu (UC10)", "/residents/search?mode=resident"),
            ("Trạng thái đóng phí (UC20)", "/reports/household-status"),
        ]:
            r = self._measure("NFR-004", label, 2000, lambda u=url: client.get(u))
            self.assertEqual(r.status_code, 200)

        # Cư dân xem công nợ (UC15)
        res_client = self.app.test_client()
        rtoken = self._get_csrf(res_client, "/auth/login")
        res_client.post(
            "/auth/login",
            data={"csrf_token": rtoken, "username": "cudan_12a05", "password": "BlueMoon@2026"},
            follow_redirects=True,
        )
        r_obl = self._measure(
            "NFR-004", "Công nợ cư dân (UC15)", 2000, lambda: res_client.get("/payments/obligations")
        )
        self.assertEqual(r_obl.status_code, 200)

    def test_02_nfr005_heavy_billing_reports_and_exports_under_5000ms(self):
        """NFR-005: 6 thao tác nặng (xem trước/chốt kỳ 95 hộ, thống kê 3 nhóm, xuất 3 Excel) <= 5.000 ms."""
        client = self.app.test_client()
        token = self._get_csrf(client, "/auth/login")
        client.post(
            "/auth/login",
            data={"csrf_token": token, "username": "bqt_admin", "password": "BlueMoon@2026"},
            follow_redirects=True,
        )

        with self.app.app_context():
            mand_ids = [
                str(f.id)
                for f in FeeType.query.filter_by(fee_group=FEE_GROUP_MANDATORY, status="OPEN").all()
            ]

        bp_token = self._get_csrf(client, "/fees/billing-periods")
        r_prev = self._measure(
            "NFR-005",
            "Xem trước kỳ hợp nhất 12/2026 (UC26)",
            5000,
            lambda: client.post(
                "/fees/billing-periods",
                data={
                    "csrf_token": bp_token,
                    "month": "12",
                    "year": "2026",
                    "due_date": "2026-12-25",
                    "fee_ids": mand_ids,
                },
            ),
        )
        self.assertEqual(r_prev.status_code, 200)

        r_commit = self._measure(
            "NFR-005",
            "Chốt kỳ hợp nhất 12/2026 cho 95 hộ (UC26)",
            5000,
            lambda: client.post(
                "/fees/billing-periods/commit",
                data={
                    "csrf_token": bp_token,
                    "month": "12",
                    "year": "2026",
                    "due_date": "2026-12-25",
                    "fee_ids": mand_ids,
                },
                follow_redirects=True,
            ),
        )
        self.assertEqual(r_commit.status_code, 200)

        for label, url in [
            ("Thống kê phí bắt buộc 3 nhóm (UC27)", "/reports/mandatory-stats?from_period=2026-06&to_period=2026-12"),
            ("Xuất Excel thống kê phí bắt buộc", "/reports/mandatory-stats/export?from_period=2026-06&to_period=2026-12"),
            ("Xuất Excel ma trận đóng góp tự nguyện", "/reports/voluntary-stats/export"),
            ("Xuất Excel danh sách nhân khẩu", "/residents/export?mode=resident"),
        ]:
            r = self._measure("NFR-005", label, 5000, lambda u=url: client.get(u))
            self.assertEqual(r.status_code, 200)


if __name__ == "__main__":
    unittest.main()
