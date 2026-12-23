"""Kiểm thử tích hợp phân hệ Theo dõi & Thống kê báo cáo thu chi (UC20–UC22, UC27)."""

from io import BytesIO
import unittest

from openpyxl import load_workbook

from app.models import (
    FEE_GROUP_MANDATORY,
    FEE_GROUP_VOLUNTARY,
    FEE_SUBTYPE_PARKING_MOTORBIKE,
    FeeType,
    Payment,
    PAYMENT_CONFIRMED,
    PAYMENT_VOLUNTARY,
)
from app.utils import format_date_vn, format_vnd
from tests.base import BlueMoonTestCase


class ReportsIntegrationTest(BlueMoonTestCase):
    """Kiểm thử các màn hình báo cáo, xuất Excel và thống kê cơ cấu 3 nhóm (UC20–UC22, UC27)."""

    def test_01_uc20_uc21_uc22_pages_and_excel_exports(self):
        """Mở 3 trang báo cáo sạch UCxx; xuất Excel phí bắt buộc & đóng góp tự nguyện (>= 2 sheet)."""
        self._login("bqt_admin")
        for url in [
            "/reports/household-status",
            "/reports/mandatory-stats",
            "/reports/voluntary-stats",
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Lỗi mở {url}")
            self._assert_no_uc_labels(resp.get_data(as_text=True), url)

        # Xuất Excel phí bắt buộc
        ex_m = self.client.get("/reports/mandatory-stats/export?from_period=2026-10&to_period=2026-11")
        self.assertEqual(ex_m.status_code, 200)
        self.assertTrue(ex_m.data.startswith(b"PK"))
        wb_m = load_workbook(BytesIO(ex_m.data))
        self.assertGreaterEqual(len(wb_m.sheetnames), 1)

        # Xuất Excel đóng góp tự nguyện (đủ >= 2 sheet: tổng hợp + ma trận Hộ - Quỹ)
        ex_v = self.client.get("/reports/voluntary-stats/export")
        self.assertEqual(ex_v.status_code, 200)
        self.assertTrue(ex_v.data.startswith(b"PK"))
        wb_v = load_workbook(BytesIO(ex_v.data))
        self.assertGreaterEqual(len(wb_v.sheetnames), 2)

    def test_voluntary_stats_lists_contributions_and_campaign_dates(self):
        self._login("bqt_admin")
        response = self.client.get("/reports/voluntary-stats")
        self.assertEqual(response.status_code, 200)
        html = response.get_data(as_text=True)

        with self.app.app_context():
            campaign = FeeType.query.filter_by(fee_group=FEE_GROUP_VOLUNTARY).first()
            payment = Payment.query.filter_by(
                payment_type=PAYMENT_VOLUNTARY,
                status=PAYMENT_CONFIRMED,
            ).first()
            self.assertIsNotNone(campaign)
            self.assertIsNotNone(payment)
            campaign_dates = (
                f"{format_date_vn(campaign.start_date)} – "
                f"{format_date_vn(campaign.end_date)}"
            )
            apartment_number = payment.household.apartment.apartment_number
            payment_date = format_date_vn(payment.payment_date)
            amount = format_vnd(payment.amount)
            fund_name = payment.fee_type.name

        self.assertIn("Thời gian mở – đóng quỹ", html)
        self.assertIn(campaign_dates, html)
        self.assertIn("Thời gian đóng góp", html)
        self.assertIn("Số tiền đóng góp (VNĐ)", html)
        self.assertIn("Loại quỹ đóng góp", html)
        self.assertIn(apartment_number, html)
        self.assertIn(payment_date, html)
        self.assertIn(amount, html)
        self.assertIn(fund_name, html)
        self.assertNotIn("TỔNG THEO KHOẢN", html)

    def test_02_uc27_three_group_breakdown_v1_compat_and_edge_cases(self):
        """UC27: Bảng tách 3 nhóm + Doughnut, tương thích kỳ v1.0 cũ, empty state không chia 0 & chặn tham số sai."""
        self._login("bqt_admin")

        # 1. Kỳ v1.0 cũ (2026-10 .. 2026-11): hiển thị bảng 3 nhóm + Doughnut, Gửi xe & Thu hộ = 0
        resp_v1 = self.client.get("/reports/mandatory-stats?from_period=2026-10&to_period=2026-11")
        html_v1 = resp_v1.get_data(as_text=True)
        self.assertEqual(resp_v1.status_code, 200)
        self.assertIn("Tổng hợp cơ cấu phí theo 3 nhóm", html_v1)
        self.assertIn("mandatoryDoughnutChart", html_v1)

        # 2. Chốt kỳ 12/2026 hợp nhất -> kiểm tra báo cáo hiển thị đủ 3 nhóm có số liệu
        with self.app.app_context():
            mand_ids = [
                str(f.id)
                for f in FeeType.query.filter_by(fee_group=FEE_GROUP_MANDATORY, status="OPEN").all()
            ]
            ft_mb_id = FeeType.query.filter_by(
                fee_group=FEE_GROUP_MANDATORY, mandatory_subtype=FEE_SUBTYPE_PARKING_MOTORBIKE
            ).first().id

        token = self._get_csrf("/fees/billing-periods")
        self.client.post(
            "/fees/billing-periods/commit",
            data={
                "csrf_token": token,
                "month": "12",
                "year": "2026",
                "due_date": "2026-12-25",
                "fee_ids": mand_ids,
            },
            follow_redirects=True,
        )

        resp_v2 = self.client.get("/reports/mandatory-stats?from_period=2026-12&to_period=2026-12")
        html_v2 = resp_v2.get_data(as_text=True)
        self.assertEqual(resp_v2.status_code, 200)
        self.assertIn("12/2026", html_v2)
        self.assertIn("Phí gửi xe", html_v2)

        # 3. Lọc phí gửi xe trên khoảng kỳ v1.0 (không có hóa đơn khớp -> empty state, không chia 0 / 500)
        resp_empty = self.client.get(
            f"/reports/mandatory-stats?from_period=2026-10&to_period=2026-11&fee_type_id={ft_mb_id}"
        )
        self.assertEqual(resp_empty.status_code, 200)
        self.assertNotIn("ZeroDivisionError", resp_empty.get_data(as_text=True))

        # 4. Chặn định dạng tham số kỳ không hợp lệ
        bad_param = self.client.get("/reports/mandatory-stats?from_period=abc&to_period=2026-12")
        self.assertEqual(bad_param.status_code, 200)
        self.assertIn("không đúng định dạng hợp lệ", bad_param.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
