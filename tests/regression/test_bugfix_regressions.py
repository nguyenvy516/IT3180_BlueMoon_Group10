"""Kiểm thử hồi quy xác minh các lỗi đã khắc phục (ánh xạ Báo cáo lỗi Chương 8)."""

from datetime import datetime, timedelta
import unittest

from app.models import (
    Apartment,
    BillingPeriod,
    FEE_GROUP_MANDATORY,
    FeeType,
    Household,
    Invoice,
    PAYMENT_PENDING,
    Payment,
    Resident,
    db,
)
from app.utils import format_datetime_vn, today_vn
from tests.base import BlueMoonTestCase


class BugfixRegressionTest(BlueMoonTestCase):
    """Kiểm thử hồi quy: múi giờ & lập kỳ, rà soát QA hộ khẩu/nhân khẩu/nhắc nợ và đồng bộ KPI chờ duyệt."""

    def test_01_timezone_preview_no_typeerror_and_admin_pending_receipt(self):
        """Nhóm 1: Quy đổi UTC+7, Xem trước kỳ 12/2026 không TypeError & Admin mở biên lai chưa duyệt không 403."""
        self.assertEqual(format_datetime_vn(datetime(2026, 12, 10, 1, 0)), "10/12/2026 08:00")

        self._login("bqt_admin")
        with self.app.app_context():
            mand_ids = [
                str(f.id)
                for f in FeeType.query.filter_by(fee_group=FEE_GROUP_MANDATORY, status="OPEN").all()
            ]
            pending_pay = Payment.query.filter_by(status=PAYMENT_PENDING).first()
            pending_pay_id = pending_pay.id if pending_pay else None

        token = self._get_csrf("/fees/billing-periods")
        prev = self.client.post(
            "/fees/billing-periods",
            data={
                "csrf_token": token,
                "month": "12",
                "year": "2026",
                "due_date": "2026-12-20",
                "fee_ids": mand_ids,
            },
        )
        self.assertEqual(prev.status_code, 200)
        self.assertIn("Bảng xem trước kỳ 12/2026", prev.get_data(as_text=True))

        if pending_pay_id:
            rc = self.client.get(f"/payments/receipt/{pending_pay_id}", follow_redirects=True)
            self.assertEqual(rc.status_code, 200)
            self.assertIn("Chỉ các giao dịch đã được xác nhận", rc.get_data(as_text=True))

    def test_02_qa_audit_residents_ethnicity_split_and_debt_reminder(self):
        """Nhóm 2: Tầng không số, tên chủ hộ rác, tái dùng email, ngày chuyển đi, dân tộc Tày, tách hộ <18 & nhắc nợ."""
        self._login("bqt_admin")
        today = today_vn()

        # 1. Chặn nhập tầng không có số & tên chủ hộ chứa số/ký tự đặc biệt
        token = self._get_csrf("/residents/households")
        bad_floor = self.client.post(
            "/residents/households/create",
            data={
                "csrf_token": token,
                "apartment_number": "1901",
                "floor": "Tầng trệt",
                "area_sqm": "80",
                "apartment_type": "STANDARD",
                "vacant_only": "1",
            },
            follow_redirects=True,
        )
        self.assertIn("Tầng căn hộ phải ghi rõ số tầng", bad_floor.get_data(as_text=True))

        token = self._get_csrf("/residents/households")
        bad_name = self.client.post(
            "/residents/households/create",
            data={
                "csrf_token": token,
                "apartment_number": "1902",
                "floor": "Tầng 19",
                "area_sqm": "80",
                "apartment_type": "STANDARD",
                "household_code": "HK01902",
                "move_in_date": today.isoformat(),
                "contact_phone": "0988111222",
                "contact_email": "test1902@gmail.com",
                "head_full_name": "Nguyễn 123!",
                "head_cccd": "001088009911",
                "head_dob": "1988-05-10",
                "head_gender": "MALE",
            },
            follow_redirects=True,
        )
        self.assertIn("chỉ được chứa chữ cái", bad_name.get_data(as_text=True))

        # 2. Tái sử dụng email tài khoản đã vô hiệu hóa & chặn ngày chuyển đi < ngày đến
        with self.app.app_context():
            hh_0602_id = Household.query.filter_by(household_code="HK00602").first().id
            hh_12a05_id = Household.query.filter_by(household_code="HK012A05").first().id
            vacant_apt_id = Apartment.query.filter_by(apartment_number="12A06").first().id
            p_nov_id = BillingPeriod.query.filter_by(period_code="2026-11").first().id

        token = self._get_csrf("/residents/households")
        reuse = self.client.post(
            f"/residents/households/{hh_0602_id}/update",
            data={
                "csrf_token": token,
                "floor": "Tầng 6",
                "area_sqm": "74,5",
                "move_in_date": "2023-08-12",
                "contact_phone": "0904111333",
                "contact_email": "long.dt0802@gmail.com",
            },
            follow_redirects=True,
        )
        self.assertIn("Đã cập nhật hồ sơ hộ gia đình HK00602 thành công", reuse.get_data(as_text=True))

        token = self._get_csrf("/residents/households")
        bad_mo = self.client.post(
            f"/residents/households/{hh_0602_id}/change",
            data={
                "csrf_token": token,
                "change_type": "MOVE_OUT",
                "change_date": "2020-01-01",
                "destination_address": "Cầu Giấy",
                "reason": "Chuyển đi",
                "force_confirm": "1",
            },
            follow_redirects=True,
        )
        self.assertIn("Ngày chuyển đi không được nhỏ hơn Ngày chuyển đến", bad_mo.get_data(as_text=True))

        # 3. Giữ nguyên dân tộc Tày khi cập nhật & chặn tách hộ chủ hộ < 18 tuổi
        dob_16 = (today - timedelta(days=365 * 16 + 30)).isoformat()
        token = self._get_csrf("/residents/members")
        self.client.post(
            "/residents/members/create",
            data={
                "csrf_token": token,
                "household_id": str(hh_12a05_id),
                "full_name": "Nguyễn Thanh Tùng",
                "date_of_birth": dob_16,
                "gender": "MALE",
                "cccd": "001210009988",
                "relationship_to_head": "Con",
                "ethnicity": "Tày",
            },
            follow_redirects=True,
        )
        with self.app.app_context():
            minor_id = Resident.query.filter_by(cccd="001210009988").first().id

        token = self._get_csrf("/residents/members")
        self.client.post(
            f"/residents/members/{minor_id}/update",
            data={
                "csrf_token": token,
                "full_name": "Nguyễn Thanh Tùng",
                "date_of_birth": dob_16,
                "gender": "MALE",
                "cccd": "001210009988",
                "relationship_to_head": "Con",
                "ethnicity": "Tày",
            },
            follow_redirects=True,
        )
        with self.app.app_context():
            self.assertEqual(db.session.get(Resident, minor_id).ethnicity, "Tày")

        token = self._get_csrf("/residents/households")
        bad_split = self.client.post(
            f"/residents/households/{hh_12a05_id}/change",
            data={
                "csrf_token": token,
                "change_type": "SPLIT",
                "change_date": today.isoformat(),
                "split_member_ids": [str(minor_id)],
                "target_apartment_id": str(vacant_apt_id),
                "new_household_code": "HK012A06",
                "split_head_id": str(minor_id),
                "reason": "Tách hộ dưới 18 tuổi",
            },
            follow_redirects=True,
        )
        self.assertIn("phải từ đủ 18 tuổi trở lên", bad_split.get_data(as_text=True))

        # 4. Nhắc nợ từ trang lập kỳ -> cư dân đang nợ nhận được thông báo
        token = self._get_csrf("/fees/billing-periods")
        rem = self.client.post(
            "/fees/notifications/send",
            data={
                "csrf_token": token,
                "source_type": "MANDATORY",
                "billing_period_id": str(p_nov_id),
                "next_url": "/fees/billing-periods",
                "target_scope": "DEBT_ONLY",
                "due_date": (today + timedelta(days=5)).isoformat(),
                "title": "Nhắc nợ hồi quy kỳ 11/2026",
                "bank_info": "STK: 190388889999 - Techcombank",
            },
            follow_redirects=True,
        )
        self.assertIn("Đã phát hành thông báo khoản thu thành công", rem.get_data(as_text=True))
        self._logout()
        self._login("cudan_12a05")
        self.assertIn("Nhắc nợ hồi quy kỳ 11/2026", self.client.get("/payments/notifications").get_data(as_text=True))

    def test_03_pending_kpi_sync_six_scenarios(self):
        """Nhóm 3: Đồng bộ KPI 'Đang chờ BQT xác nhận' (0 GD, nhiều GD tự nguyện, gộp bắt buộc+tự nguyện, duyệt/từ chối)."""
        self._login("cudan_12a05")
        with self.app.app_context():
            hh = Household.query.filter_by(household_code="HK012A05").first()
            # Xóa giao dịch PENDING mẫu của HK012A05 để kiểm thử sạch từ mốc 0 đ
            for old_p in Payment.query.filter_by(household_id=hh.id, status=PAYMENT_PENDING).all():
                db.session.delete(old_p)
            db.session.commit()
            p11 = BillingPeriod.query.filter_by(period_code="2026-11").first()
            inv = Invoice.query.filter_by(household_id=hh.id, billing_period_id=p11.id).first()
            inv_id = inv.id
            fund_id = FeeType.query.filter_by(code="DG2026_VNN").first().id

        # TH1: 0 giao dịch chờ duyệt -> KPI = 0 trên cả /dashboard và /payments/obligations
        self.assertIn("0 đ", self.client.get("/payments/obligations").get_data(as_text=True))

        # TH2: 2 giao dịch đóng góp tự nguyện chờ duyệt (100.000 + 250.000 = 350.000 đ)
        for idx, amt in enumerate(["100000", "250000"], start=1):
            token = self._get_csrf("/payments/voluntary")
            self.client.post(
                "/payments/voluntary",
                data={
                    "csrf_token": token,
                    "fee_type_id": str(fund_id),
                    "amount": amt,
                    "payment_method": "VIETQR",
                    "bank_ref_code": f"FTKPIVOL{idx}",
                    "transfer_time": f"2026-12-09T10:0{idx}",
                },
                follow_redirects=True,
            )
        self.assertIn("350.000", self.client.get("/dashboard").get_data(as_text=True))
        self.assertIn("350.000 đ", self.client.get("/payments/obligations").get_data(as_text=True))

        # TH3: Thêm 1 giao dịch phí bắt buộc chờ duyệt (200.000 đ) -> tổng 550.000 đ không tính trùng
        token = self._get_csrf("/payments/mandatory")
        self.client.post(
            "/payments/mandatory",
            data={
                "csrf_token": token,
                "invoice_ids": [str(inv_id)],
                "payment_method": "VIETQR",
                "amount": "200000",
                "bank_ref_code": "FTKPIMAND1",
                "transfer_time": "2026-12-09T10:15",
            },
            follow_redirects=True,
        )
        self.assertIn("550.000", self.client.get("/dashboard").get_data(as_text=True))
        self.assertIn("550.000 đ", self.client.get("/payments/obligations").get_data(as_text=True))
        self._logout()

        # TH4–TH6: BQT duyệt/từ chối từng giao dịch -> KPI giảm tương ứng và về 0 đ khi xử lý hết
        self._login("bqt_admin")
        with self.app.app_context():
            pv1_id = Payment.query.filter_by(bank_ref_code="FTKPIVOL1").first().id
            pv2_id = Payment.query.filter_by(bank_ref_code="FTKPIVOL2").first().id
            pm1_id = Payment.query.filter_by(bank_ref_code="FTKPIMAND1").first().id

        token = self._get_csrf("/payments/reconcile/voluntary")
        self.client.post(f"/payments/reconcile/voluntary/{pv1_id}/approve", data={"csrf_token": token}, follow_redirects=True)
        self._logout()
        self._login("cudan_12a05")
        self.assertIn("450.000", self.client.get("/dashboard").get_data(as_text=True))
        self.assertIn("450.000 đ", self.client.get("/payments/obligations").get_data(as_text=True))
        self._logout()

        self._login("bqt_admin")
        token = self._get_csrf("/payments/reconcile/voluntary")
        self.client.post(
            f"/payments/reconcile/voluntary/{pv2_id}/reject",
            data={"csrf_token": token, "rejection_reason": "Sai mã giao dịch"},
            follow_redirects=True,
        )
        token = self._get_csrf("/payments/reconcile/mandatory")
        self.client.post(f"/payments/reconcile/mandatory/{pm1_id}/approve", data={"csrf_token": token}, follow_redirects=True)
        self._logout()

        self._login("cudan_12a05")
        self.assertIn("0 đ", self.client.get("/payments/obligations").get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
