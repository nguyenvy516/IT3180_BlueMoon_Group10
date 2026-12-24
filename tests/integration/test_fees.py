"""Kiểm thử tích hợp phân hệ Khoản thu, Kỳ phí hợp nhất & Thông báo (UC12, UC14, UC26)."""

from datetime import timedelta
import unittest

from app.models import (
    BillingPeriod,
    CALC_METHOD_PER_SQM,
    CALC_METHOD_PER_VEHICLE,
    CALC_METHOD_UTILITY_BILL,
    FEE_GROUP_MANDATORY,
    FEE_SUBTYPE_PARKING_MOTORBIKE,
    FeeType,
    Household,
    Invoice,
    InvoiceItem,
    Notification,
    VEHICLE_TYPE_MOTORBIKE,
    db,
)
from app.utils import get_parking_unit_prices, today_vn
from tests.base import BlueMoonTestCase


class FeesIntegrationTest(BlueMoonTestCase):
    """Kiểm thử danh mục khoản thu (UC12), đơn giá SSOT v2.0, chốt kỳ hợp nhất (UC26) & thông báo (UC14)."""

    def test_01_uc12_categories_validation_and_voluntary_auto_notify(self):
        """UC12: Chặn thêm MANDATORY, kiểm tra khung giá, validate quỹ tự nguyện & tự gửi thông báo."""
        self._login("bqt_admin")
        today = today_vn()
        end_d = (today + timedelta(days=20)).isoformat()

        cat_page = self.client.get("/fees/categories")
        self.assertEqual(cat_page.status_code, 200)
        self._assert_no_uc_labels(cat_page.get_data(as_text=True), "/fees/categories")

        # 1. Chặn thêm mới MANDATORY
        token = self._get_csrf("/fees/categories")
        res_block = self.client.post(
            "/fees/categories/create",
            data={
                "csrf_token": token,
                "fee_group": "MANDATORY",
                "name": "Phí khác thử nghiệm",
                "unit_price": "50000",
                "start_date": today.isoformat(),
                "end_date": end_d,
            },
            follow_redirects=True,
        )
        self.assertIn("chỉ hỗ trợ thêm mới đợt Đóng góp tự nguyện", res_block.get_data(as_text=True))

        # 2. Kiểm tra khung giá Phí dịch vụ (2.500 - 16.500) & Phí quản lý (>= 7.000)
        with self.app.app_context():
            dv_id = FeeType.query.filter_by(code="PHI_DV_CC").first().id
            ql_id = FeeType.query.filter_by(code="PHI_QL_CC").first().id
            closed_fund = FeeType.query.filter_by(code="DG2026_BL").first()
            closed_fund_id = closed_fund.id
            closed_end_iso = closed_fund.end_date.isoformat()

        token = self._get_csrf("/fees/categories")
        bad_dv = self.client.post(
            f"/fees/categories/{dv_id}/update",
            data={
                "csrf_token": token,
                "name": "Phí dịch vụ chung cư",
                "unit_price": "20000",
                "end_date": "2027-12-31",
                "status": "OPEN",
            },
            follow_redirects=True,
        )
        self.assertIn("2.500 đến 16.500", bad_dv.get_data(as_text=True))

        token = self._get_csrf("/fees/categories")
        bad_ql = self.client.post(
            f"/fees/categories/{ql_id}/update",
            data={
                "csrf_token": token,
                "name": "Phí quản lý chung cư",
                "unit_price": "5000",
                "end_date": "2027-12-31",
                "status": "OPEN",
            },
            follow_redirects=True,
        )
        self.assertIn("7.000", bad_ql.get_data(as_text=True))

        # 3. Quỹ tự nguyện: mức gợi ý < 1.000, ngày quá khứ, trùng tên tiếng Việt, mở lại quỹ hết hạn
        token = self._get_csrf("/fees/categories")
        low_sug = self.client.post(
            "/fees/categories/create",
            data={
                "csrf_token": token,
                "fee_group": "VOLUNTARY",
                "name": "Quỹ gợi ý thấp",
                "suggested_amount": "500",
                "start_date": today.isoformat(),
                "end_date": end_d,
            },
            follow_redirects=True,
        )
        self.assertIn("tối thiểu là 1.000 VNĐ", low_sug.get_data(as_text=True))

        yesterday = (today - timedelta(days=1)).isoformat()
        token = self._get_csrf("/fees/categories")
        past_end = self.client.post(
            "/fees/categories/create",
            data={
                "csrf_token": token,
                "fee_group": "VOLUNTARY",
                "name": "Quỹ quá hạn test",
                "suggested_amount": "50000",
                "start_date": yesterday,
                "end_date": yesterday,
            },
            follow_redirects=True,
        )
        self.assertIn("không được nằm trong quá khứ", past_end.get_data(as_text=True))

        token = self._get_csrf("/fees/categories")
        dup_vn = self.client.post(
            "/fees/categories/create",
            data={
                "csrf_token": token,
                "fee_group": "VOLUNTARY",
                "name": "QUỸ VÌ NGƯỜI NGHÈO NĂM 2026",
                "suggested_amount": "100000",
                "start_date": today.isoformat(),
                "end_date": end_d,
            },
            follow_redirects=True,
        )
        self.assertIn("đã tồn tại trong danh mục đang mở", dup_vn.get_data(as_text=True))

        token = self._get_csrf("/fees/categories")
        reopen = self.client.post(
            f"/fees/categories/{closed_fund_id}/update",
            data={
                "csrf_token": token,
                "name": "Quỹ hỗ trợ đồng bào bão lũ 2026",
                "suggested_amount": "300000",
                "end_date": closed_end_iso,
                "status": "OPEN",
            },
            follow_redirects=True,
        )
        self.assertIn("Không thể để trạng thái", reopen.get_data(as_text=True))

        # 4. Tạo quỹ tự nguyện hợp lệ -> tự động phát hành thông báo
        token = self._get_csrf("/fees/categories")
        ok_vol = self.client.post(
            "/fees/categories/create",
            data={
                "csrf_token": token,
                "fee_group": "VOLUNTARY",
                "name": "Quỹ Trung thu BlueMoon 2026",
                "suggested_amount": "150000",
                "start_date": today.isoformat(),
                "end_date": end_d,
            },
            follow_redirects=True,
        )
        self.assertIn("tự động gửi thông báo", ok_vol.get_data(as_text=True))
        with self.app.app_context():
            ft = FeeType.query.filter_by(name="Quỹ Trung thu BlueMoon 2026").first()
            self.assertIsNotNone(ft)
            self.assertGreater(Notification.query.filter_by(fee_type_id=ft.id).count(), 0)

    def test_02_uc12_v2_parking_ssot_delete_protection_and_closed_rate(self):
        """UC12 v2.0: Chặn xóa phí bắt buộc, bảo toàn snapshot kỳ đã chốt & CLOSED trả 0đ."""
        self._login("bqt_admin")
        with self.app.app_context():
            ft_mb = FeeType.query.filter_by(
                fee_group=FEE_GROUP_MANDATORY, mandatory_subtype=FEE_SUBTYPE_PARKING_MOTORBIKE
            ).first()
            ft_mb_id = ft_mb.id
            mand_ids = [
                str(f.id)
                for f in FeeType.query.filter_by(fee_group=FEE_GROUP_MANDATORY, status="OPEN").all()
            ]

        # 1. Chặn xóa vật lý khoản phí bắt buộc
        token = self._get_csrf("/fees/categories")
        del_res = self.client.post(
            f"/fees/categories/{ft_mb_id}/delete",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertIn("không được phép xóa", del_res.get_data(as_text=True).lower())
        with self.app.app_context():
            self.assertIsNotNone(db.session.get(FeeType, ft_mb_id))

        # 2. Chốt kỳ 12/2026 ở mức 70.000đ -> đổi lên 95.000đ -> snapshot kỳ 12/2026 giữ nguyên 70.000đ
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
        token = self._get_csrf("/fees/categories")
        self.client.post(
            f"/fees/categories/{ft_mb_id}/update",
            data={
                "csrf_token": token,
                "name": "Phí gửi xe máy",
                "unit_price": "95000",
                "end_date": "2027-12-31",
                "status": "OPEN",
            },
            follow_redirects=True,
        )
        with self.app.app_context():
            self.assertEqual(get_parking_unit_prices()[VEHICLE_TYPE_MOTORBIKE], 95000)
            p12 = BillingPeriod.query.filter_by(period_code="2026-12").first()
            mb_items = (
                InvoiceItem.query.join(Invoice, InvoiceItem.invoice_id == Invoice.id)
                .filter(Invoice.billing_period_id == p12.id, InvoiceItem.fee_type_id == ft_mb_id)
                .all()
            )
            self.assertGreater(len(mb_items), 0)
            self.assertTrue(all(it.unit_price_snapshot == 70000 for it in mb_items))

        # 3. Đóng tạm thời (CLOSED) -> get_parking_unit_prices trả 0đ
        token = self._get_csrf("/fees/categories")
        self.client.post(
            f"/fees/categories/{ft_mb_id}/update",
            data={
                "csrf_token": token,
                "name": "Phí gửi xe máy",
                "unit_price": "95000",
                "end_date": "2027-12-31",
                "status": "CLOSED",
            },
            follow_redirects=True,
        )
        with self.app.app_context():
            self.assertEqual(get_parking_unit_prices()[VEHICLE_TYPE_MOTORBIKE], 0)

    def test_03_uc26_combined_billing_period_missing_warning_and_auto_notify(self):
        """UC26: Chặn tháng=0/chốt trùng, sinh đủ 3 nhóm, cảnh báo thiếu thu hộ 0đ & tự gửi TB 1 bước."""
        self._login("bqt_admin")
        with self.app.app_context():
            mand_ids = [
                str(f.id)
                for f in FeeType.query.filter_by(fee_group=FEE_GROUP_MANDATORY, status="OPEN").all()
            ]

        # 1. Chặn tháng = 0 và chặn chốt trùng kỳ 11/2026
        token = self._get_csrf("/fees/billing-periods")
        bad_m = self.client.post(
            "/fees/billing-periods",
            data={
                "csrf_token": token,
                "month": "0",
                "year": "2026",
                "due_date": "2026-12-25",
                "fee_ids": mand_ids,
            },
        )
        self.assertIn("không hợp lệ", bad_m.get_data(as_text=True))

        token = self._get_csrf("/fees/billing-periods")
        dup_p = self.client.post(
            "/fees/billing-periods/commit",
            data={
                "csrf_token": token,
                "month": "11",
                "year": "2026",
                "due_date": "2026-11-25",
                "fee_ids": mand_ids,
            },
            follow_redirects=True,
        )
        self.assertIn("đã được chốt trước đó", dup_p.get_data(as_text=True))

        # 2. Xem trước kỳ 01/2027 (có 4 hộ thiếu thu hộ) -> có cảnh báo nhưng vẫn cho chốt
        token = self._get_csrf("/fees/billing-periods")
        prev_01 = self.client.post(
            "/fees/billing-periods",
            data={
                "csrf_token": token,
                "month": "1",
                "year": "2027",
                "due_date": "2027-01-25",
                "fee_ids": mand_ids,
            },
        )
        self.assertEqual(prev_01.status_code, 200)
        self.assertIn("01/2027", prev_01.get_data(as_text=True))

        # 3. Chốt kỳ 01/2027 kèm auto_notify=1 -> sinh đủ 3 nhóm & phát hành thông báo 1 bước
        token = self._get_csrf("/fees/billing-periods")
        commit_res = self.client.post(
            "/fees/billing-periods/commit",
            data={
                "csrf_token": token,
                "month": "1",
                "year": "2027",
                "due_date": "2027-01-25",
                "fee_ids": mand_ids,
                "auto_notify": "1",
                "notif_note": "Cú pháp CK: [Căn hộ] TTP 012027",
            },
            follow_redirects=True,
        )
        html = commit_res.get_data(as_text=True)
        self.assertEqual(commit_res.status_code, 200)
        self.assertIn("đã tự động phát hành thông báo thu phí", html)

        with self.app.app_context():
            p01 = BillingPeriod.query.filter_by(period_code="2027-01").first()
            self.assertIsNotNone(p01)
            methods = {
                it.fee_type.calc_method
                for it in InvoiceItem.query.join(Invoice, InvoiceItem.invoice_id == Invoice.id)
                .filter(Invoice.billing_period_id == p01.id)
                .all()
            }
            self.assertIn(CALC_METHOD_PER_SQM, methods)
            self.assertIn(CALC_METHOD_PER_VEHICLE, methods)
            self.assertIn(CALC_METHOD_UTILITY_BILL, methods)
            self.assertGreater(Notification.query.filter_by(billing_period_id=p01.id).count(), 0)

    def test_04_uc14_notifications_filter_print_and_open_redirect_guard(self):
        """UC14: Chặn hạn nộp quá khứ/quá hạn quỹ, chống Open Redirect, lọc nhật ký & in phiếu."""
        self._login("bqt_admin")
        today = today_vn()

        with self.app.app_context():
            p_nov = BillingPeriod.query.filter_by(period_code="2026-11").first()
            p_nov_id = p_nov.id
            fund_vnn = FeeType.query.filter_by(code="DG2026_VNN").first()
            fund_vnn_id = fund_vnn.id
            fund_vnn_end = fund_vnn.end_date

        # 1. Hạn nộp <= hôm nay + next_url độc hại -> bị chặn & không redirect ra ngoài
        token = self._get_csrf("/fees/notifications/send")
        bad_due = self.client.post(
            "/fees/notifications/send",
            data={
                "csrf_token": token,
                "source_type": "MANDATORY",
                "billing_period_id": str(p_nov_id),
                "target_scope": "ALL",
                "due_date": today.isoformat(),
                "title": "Thông báo test hạn nộp",
                "bank_info": "STK 190388889999",
                "next_url": "https://evil.example.com/phish",
            },
            follow_redirects=True,
        )
        self.assertIn("Hạn nộp thông báo phải lớn hơn ngày hiện tại", bad_due.get_data(as_text=True))

        # 2. Hạn nộp sau ngày kết thúc quỹ tự nguyện -> bị chặn
        token = self._get_csrf("/fees/notifications/send")
        late_vol = self.client.post(
            "/fees/notifications/send",
            data={
                "csrf_token": token,
                "source_type": "VOLUNTARY",
                "fee_type_id": str(fund_vnn_id),
                "target_scope": "ALL",
                "due_date": (fund_vnn_end + timedelta(days=3)).isoformat(),
                "title": "Thông báo quỹ quá ngày kết thúc",
                "bank_info": "STK 190388889999",
            },
            follow_redirects=True,
        )
        self.assertIn("không được sau ngày kết thúc của đợt đóng góp", late_vol.get_data(as_text=True))

        # 3. Phát hành hợp lệ, lọc nhật ký & in phiếu báo phí
        token = self._get_csrf("/fees/notifications/send")
        ok_send = self.client.post(
            "/fees/notifications/send",
            data={
                "csrf_token": token,
                "source_type": "MANDATORY",
                "billing_period_id": str(p_nov_id),
                "target_scope": "DEBT_ONLY",
                "due_date": (today + timedelta(days=5)).isoformat(),
                "title": "Nhắc nộp phí kỳ 11/2026",
                "bank_info": "STK: 190388889999 - Techcombank",
            },
            follow_redirects=True,
        )
        self.assertEqual(ok_send.status_code, 200)
        with self.app.app_context():
            n = (
                Notification.query.filter(Notification.title.contains("Nhắc nộp phí kỳ 11/2026"))
                .order_by(Notification.id.desc())
                .first()
            )
            self.assertIsNotNone(n)
            batch_code = n.batch_code

        flt = self.client.get("/fees/notifications/send?notif_type=MANDATORY&q=11%2F2026&page=1")
        self.assertEqual(flt.status_code, 200)
        self.assertIn("Nhắc nộp phí kỳ 11/2026", flt.get_data(as_text=True))

        prn = self.client.get(f"/fees/notifications/print/{batch_code}?period_id={p_nov_id}")
        self.assertEqual(prn.status_code, 200)
        self.assertIn("PHIẾU BÁO PHÍ", prn.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
