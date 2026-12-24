"""Kiểm thử phi chức năng: NFR-006 (Toàn vẹn), NFR-007 (ACID/Rollback), NFR-011 (Unicode/Khả dụng) & NFR-012 (Mở rộng v2.0)."""

from datetime import date
from io import BytesIO
import unittest

from openpyxl import load_workbook
from sqlalchemy.exc import IntegrityError

from app.models import (
    CALC_METHOD_PER_SQM,
    CALC_METHOD_PER_VEHICLE,
    CALC_METHOD_UTILITY_BILL,
    FEE_GROUP_MANDATORY,
    FeeType,
    Household,
    UTILITY_ELECTRICITY,
    UtilityBill,
    VEHICLE_ACTIVE,
    VEHICLE_TYPE_MOTORBIKE,
    Vehicle,
    db,
)
from tests.base import BlueMoonTestCase


class ReliabilityAndUsabilityNFRTest(BlueMoonTestCase):
    """Kiểm thử toàn vẹn dữ liệu, ACID/Rollback, tiếng Việt UTF-8 và khả năng mở rộng tương thích ngược v2.0."""

    def test_01_nfr006_db_integrity_negative_amount_and_unique_plate(self):
        """NFR-006: Chặn số tiền âm (CHECK) và biển số xe trùng không phân biệt hoa/thường ở tầng CSDL."""
        with self.app.app_context():
            hh = Household.query.filter_by(household_code="HK012A05").first()

            # 1. CHECK constraint chặn số tiền thu hộ âm
            db.session.add(
                UtilityBill(
                    period_code="2027-03",
                    household_id=hh.id,
                    utility_type=UTILITY_ELECTRICITY,
                    amount=-1000,
                )
            )
            with self.assertRaises(IntegrityError):
                db.session.commit()
            db.session.rollback()

            # 2. Partial Unique Index chặn trùng biển số ACTIVE không phân biệt hoa/thường
            existing = Vehicle.query.filter_by(status=VEHICLE_ACTIVE).first()
            db.session.add(
                Vehicle(
                    household_id=hh.id,
                    vehicle_type=VEHICLE_TYPE_MOTORBIKE,
                    license_plate=existing.license_plate.lower(),
                    registered_date=date(2026, 12, 1),
                    status=VEHICLE_ACTIVE,
                )
            )
            with self.assertRaises(IntegrityError):
                db.session.commit()
            db.session.rollback()

    def test_02_nfr007_health_pragmas_and_excel_import_atomic_rollback(self):
        """NFR-007: /health bật foreign_keys=1 & journal_mode=wal; Import Excel lỗi rollback toàn bộ."""
        h = self.client.get("/health")
        self.assertEqual(h.status_code, 200)
        data = h.get_json()
        self.assertEqual(data.get("foreign_keys"), 1)
        self.assertEqual(str(data.get("journal_mode")).lower(), "wal")

        self._login("bqt_admin")
        period_code = "2027-04"
        tpl = self.client.get(f"/utilities/bills/template-xlsx?period={period_code}").data
        wb = load_workbook(BytesIO(tpl))
        ws = wb.active
        ws.cell(row=4, column=4, value=300000)
        ws.cell(row=5, column=4, value=-99999)
        buf = BytesIO()
        wb.save(buf)
        buf.seek(0)

        token = self._get_csrf(f"/utilities/bills?period={period_code}")
        self.client.post(
            "/utilities/bills/import",
            data={"csrf_token": token, "period_code": period_code, "excel_file": (buf, "rollback.xlsx")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        with self.app.app_context():
            self.assertEqual(UtilityBill.query.filter_by(period_code=period_code).count(), 0)

    def test_03_nfr011_vietnamese_utf8_and_no_raw_python_errors(self):
        """NFR-011: Các màn hình chính khai báo utf-8, hiển thị đúng tiếng Việt và không lộ traceback/invalid literal."""
        self._login("bqt_admin")
        for url in [
            "/dashboard",
            "/parking/vehicles",
            "/utilities/bills",
            "/fees/categories",
            "/reports/mandatory-stats",
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200)
            self.assertIn("utf-8", resp.content_type.lower())
            html = resp.get_data(as_text=True)
            self.assertIn("Quản lý", html)
            self.assertNotIn("Traceback (most recent call last)", html)
            self.assertNotIn("invalid literal", html)

    def test_04_nfr012_v2_extensibility_and_v1_backward_compatibility(self):
        """NFR-012: Đủ 3 phương pháp tính phí bắt buộc v2.0 & kỳ v1.0 cũ (2026-10, 2026-11) hiển thị ổn định."""
        with self.app.app_context():
            methods = {
                ft.calc_method
                for ft in FeeType.query.filter_by(fee_group=FEE_GROUP_MANDATORY).all()
            }
            self.assertTrue(
                {CALC_METHOD_PER_SQM, CALC_METHOD_PER_VEHICLE, CALC_METHOD_UTILITY_BILL}.issubset(methods)
            )

        self._login("bqt_admin")
        rep = self.client.get("/reports/mandatory-stats?from_period=2026-10&to_period=2026-11")
        html = rep.get_data(as_text=True)
        self.assertEqual(rep.status_code, 200)
        self.assertIn("10/2026", html)
        self.assertIn("11/2026", html)


if __name__ == "__main__":
    unittest.main()
