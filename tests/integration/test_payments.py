"""Kiểm thử tích hợp phân hệ Thanh toán, Đóng góp & Đối soát 2 bước (UC15–UC19)."""

from datetime import timedelta
from io import BytesIO
import unittest

from app.models import (
    BillingPeriod,
    FEE_GROUP_MANDATORY,
    FEE_STATUS_OPEN,
    FeeType,
    Household,
    Invoice,
    Notification,
    NOTIF_VOLUNTARY,
    PAYMENT_CONFIRMED,
    PAYMENT_PENDING,
    PAYMENT_REJECTED,
    Payment,
    db,
)
from app.utils import today_vn
from tests.base import BlueMoonTestCase


class PaymentsIntegrationTest(BlueMoonTestCase):
    """Kiểm thử Cổng Cư dân (UC15–UC17) và Thu trực tiếp / Đối soát 2 bước BQT (UC18–UC19)."""

    def test_01_uc15_resident_pages_notif_links_and_v2_formula(self):
        """UC15: Mở các trang Cư dân sạch UCxx, kiểm tra link chi tiết thông báo & công thức v2.0 trên công nợ."""
        # Chốt kỳ 12/2026 hợp nhất để kiểm tra công thức v2.0 trên bảng kê công nợ
        self._login("bqt_admin")
        with self.app.app_context():
            mand_ids = [
                str(f.id)
                for f in FeeType.query.filter_by(fee_group=FEE_GROUP_MANDATORY, status="OPEN").all()
            ]
        token = self._get_csrf("/fees/billing-periods")
        self.client.post(
            "/fees/billing-periods/commit",
            data={
                "csrf_token": token,
                "month": "12",
                "year": "2026",
                "due_date": "2026-12-25",
                "fee_ids": mand_ids,
                "auto_notify": "1",
            },
            follow_redirects=True,
        )
        self._logout()

        self._login("cudan_12a05")
        for url in [
            "/payments/notifications",
            "/payments/obligations",
            "/payments/mandatory",
            "/payments/voluntary",
            "/payments/history",
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Lỗi mở {url}")
            self._assert_no_uc_labels(resp.get_data(as_text=True), url)

        obl_html = self.client.get("/payments/obligations").get_data(as_text=True)
        self.assertIn("period_id=", obl_html)
        self.assertIn("12/2026", obl_html)

        with self.app.app_context():
            hh = Household.query.filter_by(household_code="HK012A05").first()
            p12 = BillingPeriod.query.filter_by(period_code="2026-12").first()
            n12 = Notification.query.filter_by(household_id=hh.id, billing_period_id=p12.id).first()
            self.assertIsNotNone(n12)
            n12_id = n12.id
            p12_id = p12.id

        det = self.client.get(f"/payments/notifications/{n12_id}")
        self.assertEqual(det.status_code, 200)
        self.assertIn(f"period_id={p12_id}", det.get_data(as_text=True))

    def test_expired_voluntary_fund_is_muted_and_not_actionable(self):
        self._login("bqt_admin")
        with self.app.app_context():
            household = Household.query.filter_by(household_code="HK012A05").first()
            notification = Notification.query.filter_by(
                household_id=household.id,
                notif_type=NOTIF_VOLUNTARY,
            ).first()
            self.assertIsNotNone(notification)
            campaign = db.session.get(FeeType, notification.fee_type_id)
            campaign.status = FEE_STATUS_OPEN
            campaign.end_date = today_vn() - timedelta(days=1)
            notification_id = notification.id
            campaign_name = campaign.name
            notification_title = notification.title
            db.session.commit()

        categories_html = self.client.get("/fees/categories").get_data(as_text=True)
        row_start = categories_html.rfind("<tr", 0, categories_html.index(campaign_name))
        row_end = categories_html.find("</tr>", row_start)
        self.assertIn("table-secondary", categories_html[row_start:row_end])

        self._logout()
        self._login("cudan_12a05")
        notifications_html = self.client.get("/payments/notifications").get_data(as_text=True)
        title_index = notifications_html.index(notification_title)
        link_start = notifications_html.rfind("<a ", 0, title_index)
        link_end = notifications_html.find("</a>", title_index)
        self.assertIn("bg-body-secondary", notifications_html[link_start:link_end])

        detail_html = self.client.get(
            f"/payments/notifications/{notification_id}"
        ).get_data(as_text=True)
        self.assertIn("bg-body-secondary", detail_html)
        self.assertIn("Đợt đóng góp đã kết thúc", detail_html)
        self.assertNotIn("Đóng góp ngay", detail_html)

        obligations_html = self.client.get("/payments/obligations").get_data(as_text=True)
        campaign_row_start = obligations_html.rfind("<tr", 0, obligations_html.index(campaign_name))
        campaign_row_end = obligations_html.find("</tr>", campaign_row_start)
        self.assertIn("table-secondary", obligations_html[campaign_row_start:campaign_row_end])

    def test_02_uc16_uc17_online_payments_magic_bytes_and_proof_security(self):
        """UC16–UC17: Nộp phí bắt buộc PENDING (chưa trừ nợ), đóng góp có PNG hợp lệ & chặn tệp giả mạo."""
        self._login("cudan_12a05")
        with self.app.app_context():
            hh = Household.query.filter_by(household_code="HK012A05").first()
            p11 = BillingPeriod.query.filter_by(period_code="2026-11").first()
            inv = Invoice.query.filter_by(household_id=hh.id, billing_period_id=p11.id).first()
            inv_id = inv.id
            debt_before = inv.remaining_debt
            fund_id = FeeType.query.filter_by(code="DG2026_VNN").first().id

        # 1. Nộp phí bắt buộc trực tuyến -> PENDING, chưa trừ công nợ
        token = self._get_csrf("/payments/mandatory")
        res_m = self.client.post(
            "/payments/mandatory",
            data={
                "csrf_token": token,
                "invoice_ids": [str(inv_id)],
                "payment_method": "VIETQR",
                "amount": str(debt_before),
                "bank_ref_code": "FT263410088111",
                "transfer_time": "2026-12-07T20:00",
                "notes": "Nộp phí kỳ 11/2026",
            },
            follow_redirects=True,
        )
        self.assertIn("Chờ BQT xác nhận", res_m.get_data(as_text=True))
        with self.app.app_context():
            inv_after = db.session.get(Invoice, inv_id)
            self.assertEqual(inv_after.remaining_debt, debt_before)

        # 2. Đóng góp tự nguyện kèm tệp giả mạo (.jpg nhưng nội dung HTML) -> chặn & giữ dữ liệu form
        token = self._get_csrf("/payments/voluntary")
        fake_res = self.client.post(
            "/payments/voluntary",
            data={
                "csrf_token": token,
                "fee_type_id": str(fund_id),
                "amount": "200000",
                "payment_method": "VIETQR",
                "bank_ref_code": "FTFAKEPROOF01",
                "transfer_time": "2026-12-08T10:00",
                "notes": "Giữ nguyên ghi chú lỗi",
                "proof_file": (BytesIO(b"<html>fake</html>"), "fake.jpg"),
            },
            content_type="multipart/form-data",
        )
        fake_html = fake_res.get_data(as_text=True)
        self.assertIn("Nội dung tệp không khớp định dạng", fake_html)
        self.assertIn("FTFAKEPROOF01", fake_html)
        self.assertIn("Giữ nguyên ghi chú lỗi", fake_html)

        # 3. Đóng góp tự nguyện kèm PNG hợp lệ -> xem được qua /payments/proof/<id> với nosniff
        valid_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
        token = self._get_csrf("/payments/voluntary")
        ok_v = self.client.post(
            "/payments/voluntary",
            data={
                "csrf_token": token,
                "fee_type_id": str(fund_id),
                "amount": "250000",
                "payment_method": "VIETQR",
                "bank_ref_code": "FTVALIDPNG01",
                "transfer_time": "2026-12-08T10:05",
                "proof_file": (BytesIO(valid_png), "proof.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn("Chờ BQT xác nhận", ok_v.get_data(as_text=True))
        with self.app.app_context():
            pv = Payment.query.filter_by(bank_ref_code="FTVALIDPNG01").first()
            self.assertIsNotNone(pv)
            pv_id = pv.id

        proof_resp = self.client.get(f"/payments/proof/{pv_id}")
        self.assertEqual(proof_resp.status_code, 200)
        self.assertEqual(proof_resp.headers.get("X-Content-Type-Options"), "nosniff")

    def test_03_uc18_uc19_reconcile_approve_reject_receipt_and_direct_validation(self):
        """UC18–UC19: Duyệt, từ chối bắt buộc lý do, biên lai CONFIRMED/PENDING và validate thu trực tiếp."""
        # Tạo 1 giao dịch phí bắt buộc & 1 giao dịch tự nguyện chờ duyệt
        self._login("cudan_12a05")
        with self.app.app_context():
            hh = Household.query.filter_by(household_code="HK012A05").first()
            p11 = BillingPeriod.query.filter_by(period_code="2026-11").first()
            inv = Invoice.query.filter_by(household_id=hh.id, billing_period_id=p11.id).first()
            inv_id = inv.id
            inv_debt = inv.remaining_debt
            fund_id = FeeType.query.filter_by(code="DG2026_VNN").first().id

        token = self._get_csrf("/payments/mandatory")
        self.client.post(
            "/payments/mandatory",
            data={
                "csrf_token": token,
                "invoice_ids": [str(inv_id)],
                "payment_method": "VIETQR",
                "amount": str(inv_debt),
                "bank_ref_code": "FTRECMAND01",
                "transfer_time": "2026-12-07T20:00",
            },
            follow_redirects=True,
        )
        token = self._get_csrf("/payments/voluntary")
        self.client.post(
            "/payments/voluntary",
            data={
                "csrf_token": token,
                "fee_type_id": str(fund_id),
                "amount": "150000",
                "payment_method": "VIETQR",
                "bank_ref_code": "FTRECVOL01",
                "transfer_time": "2026-12-07T20:05",
            },
            follow_redirects=True,
        )
        self._logout()

        # BQT đối soát
        self._login("bqt_admin")
        with self.app.app_context():
            pm_id = Payment.query.filter_by(bank_ref_code="FTRECMAND01").first().id
            pv_id = Payment.query.filter_by(bank_ref_code="FTRECVOL01").first().id

        # 1. Admin mở biên lai chưa xác nhận không bị 403
        rc_pending = self.client.get(f"/payments/receipt/{pm_id}", follow_redirects=True)
        self.assertEqual(rc_pending.status_code, 200)
        self.assertIn("Chỉ các giao dịch đã được xác nhận", rc_pending.get_data(as_text=True))

        # 2. Từ chối giao dịch thiếu lý do bị chặn; có lý do chuyển REJECTED
        token = self._get_csrf("/payments/reconcile/voluntary")
        rej_empty = self.client.post(
            f"/payments/reconcile/voluntary/{pv_id}/reject",
            data={"csrf_token": token, "rejection_reason": ""},
            follow_redirects=True,
        )
        self.assertIn("lý do", rej_empty.get_data(as_text=True).lower())

        token = self._get_csrf("/payments/reconcile/voluntary")
        self.client.post(
            f"/payments/reconcile/voluntary/{pv_id}/reject",
            data={"csrf_token": token, "rejection_reason": "Không khớp sao kê ngân hàng"},
            follow_redirects=True,
        )
        with self.app.app_context():
            self.assertEqual(db.session.get(Payment, pv_id).status, PAYMENT_REJECTED)

        # 3. Phê duyệt giao dịch bắt buộc -> CONFIRMED & mở biên lai điện tử
        token = self._get_csrf("/payments/reconcile/mandatory")
        app_res = self.client.post(
            f"/payments/reconcile/mandatory/{pm_id}/approve",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertIn("Đã xác nhận giao dịch", app_res.get_data(as_text=True))
        with self.app.app_context():
            self.assertEqual(db.session.get(Payment, pm_id).status, PAYMENT_CONFIRMED)

        rc_ok = self.client.get(f"/payments/receipt/{pm_id}")
        self.assertEqual(rc_ok.status_code, 200)
        self.assertIn("ĐÃ XÁC NHẬN THU ĐỦ", rc_ok.get_data(as_text=True))

        # 4. Thu trực tiếp nhập số tiền "abc" báo lỗi tiếng Việt, không lộ invalid literal
        token = self._get_csrf("/payments/reconcile/mandatory")
        bad_amt = self.client.post(
            "/payments/reconcile/mandatory",
            data={
                "csrf_token": token,
                "invoice_id": str(inv_id),
                "amount": "abc",
                "payment_method": "CASH",
                "payment_date": today_vn().isoformat(),
            },
            follow_redirects=True,
        )
        bad_html = bad_amt.get_data(as_text=True)
        self.assertIn("số nguyên dương hợp lệ", bad_html)
        self.assertNotIn("invalid literal", bad_html)


if __name__ == "__main__":
    unittest.main()
