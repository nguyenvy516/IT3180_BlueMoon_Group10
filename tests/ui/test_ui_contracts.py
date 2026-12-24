"""Kiểm thử hợp đồng giao diện HTML cho toàn bộ các trang BQT và Cư dân BlueMoon v2.0."""

from datetime import timedelta
import re
import unittest

from app.models import BillingPeriod, FeeType
from app.utils import today_vn
from tests.base import BlueMoonTestCase


class UIContractTest(BlueMoonTestCase):
    """Kiểm tra sạch nhãn UCxx, đầy đủ CSRF token trong POST form, bảo toàn modal lỗi & điều hướng Header."""

    _POST_FORM_RE = re.compile(
        r'<form\b[^>]*method=["\']post["\'][^>]*>(.*?)</form>',
        re.IGNORECASE | re.DOTALL,
    )

    def _assert_all_post_forms_have_csrf(self, html: str, route_label: str) -> None:
        for idx, match in enumerate(self._POST_FORM_RE.finditer(html), start=1):
            body = match.group(1)
            self.assertIn(
                'name="csrf_token"',
                body,
                f"Form POST #{idx} trên {route_label} thiếu trường name=\"csrf_token\"",
            )

    def test_01_scan_all_bqt_and_resident_routes_uc_labels_and_csrf(self):
        """Quét toàn bộ các trang GET của BQT & Cư dân: HTTP 200, sạch nhãn UCxx & mọi form POST có CSRF."""
        # 1. Trang công khai (Khách)
        for url in ["/", "/auth/login", "/auth/register"]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Lỗi mở {url}")
            html = resp.get_data(as_text=True)
            self._assert_no_uc_labels(html, url)
            self._assert_all_post_forms_have_csrf(html, url)

        # 2. Toàn bộ các trang GET của BQT (17 route)
        self._login("bqt_admin")
        bqt_routes = [
            "/dashboard",
            "/auth/profile",
            "/auth/change-password",
            "/residents/households",
            "/residents/members",
            "/residents/temporary",
            "/residents/search",
            "/parking/vehicles",
            "/utilities/bills",
            "/fees/categories",
            "/fees/billing-periods",
            "/fees/notifications/send",
            "/payments/reconcile/mandatory",
            "/payments/reconcile/voluntary",
            "/reports/household-status",
            "/reports/mandatory-stats",
            "/reports/voluntary-stats",
        ]
        for url in bqt_routes:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"BQT lỗi mở {url}")
            html = resp.get_data(as_text=True)
            self._assert_no_uc_labels(html, url)
            self._assert_all_post_forms_have_csrf(html, url)

        self._logout()

        # 3. Toàn bộ các trang GET của Cư dân (10 route)
        self._login("cudan_12a05")
        resident_routes = [
            "/dashboard",
            "/auth/profile",
            "/auth/change-password",
            "/residents/my-household",
            "/parking/my-vehicles",
            "/payments/notifications",
            "/payments/obligations",
            "/payments/mandatory",
            "/payments/voluntary",
            "/payments/history",
        ]
        for url in resident_routes:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Cư dân lỗi mở {url}")
            html = resp.get_data(as_text=True)
            self._assert_no_uc_labels(html, url)
            self._assert_all_post_forms_have_csrf(html, url)

    def test_02_preserve_form_data_and_reopen_modals_on_validation_error(self):
        """Bảo toàn dữ liệu, hiển thị .is-invalid & gọi bsModal.show() khi nhập sai trên 4 biểu mẫu/modal."""
        self._login("bqt_admin")
        today = today_vn()
        end_d = (today + timedelta(days=20)).isoformat()

        # 1. Modal thêm hộ gia đình
        token = self._get_csrf("/residents/households")
        bad_hh = self.client.post(
            "/residents/households/create",
            data={
                "csrf_token": token,
                "apartment_number": "1802",
                "floor": "Tầng 18",
                "area_sqm": "88,5",
                "apartment_type": "STANDARD",
                "household_code": "HK01802",
                "move_in_date": today.isoformat(),
                "contact_phone": "0988777666",
                "contact_email": "valid1802@gmail.com",
                "head_full_name": "A",
                "head_cccd": "12345",
                "head_dob": (today - timedelta(days=365 * 10)).isoformat(),
                "head_gender": "MALE",
                "head_hometown": "Hải Phòng",
            },
            follow_redirects=True,
        ).get_data(as_text=True)
        self.assertIn("bsModal.show()", bad_hh)
        self.assertIn("is-invalid", bad_hh)
        self.assertIn('value="1802"', bad_hh)
        self.assertIn('value="valid1802@gmail.com"', bad_hh)

        # 2. Modal tạo quỹ tự nguyện mới
        token = self._get_csrf("/fees/categories")
        bad_vol = self.client.post(
            "/fees/categories/create",
            data={
                "csrf_token": token,
                "fee_group": "VOLUNTARY",
                "name": "Quỹ Giữ Form UI",
                "suggested_amount": "500",
                "start_date": today.isoformat(),
                "end_date": end_d,
                "description": "Mô tả cần giữ nguyên",
            },
            follow_redirects=True,
        ).get_data(as_text=True)
        self.assertIn("bsModal.show()", bad_vol)
        self.assertIn("is-invalid", bad_vol)
        self.assertIn("Quỹ Giữ Form UI", bad_vol)
        self.assertIn("Mô tả cần giữ nguyên", bad_vol)

        # 3. Modal sửa đơn giá Phí dịch vụ
        with self.app.app_context():
            dv_id = FeeType.query.filter_by(code="PHI_DV_CC").first().id
            p_nov_id = BillingPeriod.query.filter_by(period_code="2026-11").first().id

        token = self._get_csrf("/fees/categories")
        bad_edit = self.client.post(
            f"/fees/categories/{dv_id}/update",
            data={
                "csrf_token": token,
                "name": "Phí dịch vụ chung cư",
                "unit_price": "99999",
                "end_date": "2027-12-31",
                "status": "OPEN",
                "description": "Ghi chú sửa giữ nguyên",
            },
            follow_redirects=True,
        ).get_data(as_text=True)
        self.assertIn(f"modalEditFee{dv_id}", bad_edit)
        self.assertIn("bsModal.show()", bad_edit)
        self.assertIn("Ghi chú sửa giữ nguyên", bad_edit)

        # 4. Biểu mẫu gửi thông báo
        token = self._get_csrf("/fees/notifications/send")
        bad_notif = self.client.post(
            "/fees/notifications/send",
            data={
                "csrf_token": token,
                "source_type": "MANDATORY",
                "billing_period_id": str(p_nov_id),
                "target_scope": "ALL",
                "due_date": today.isoformat(),
                "title": "Tiêu đề thông báo giữ nguyên",
                "bank_info": "STK 190388889999",
                "note": "Ghi chú hướng dẫn giữ nguyên",
            },
            follow_redirects=True,
        ).get_data(as_text=True)
        self.assertIn("Tiêu đề thông báo giữ nguyên", bad_notif)
        self.assertIn("Ghi chú hướng dẫn giữ nguyên", bad_notif)
        self.assertIn("is-invalid", bad_notif)

    def test_03_account_split_header_nav_and_v2_ui_controls(self):
        """Tách trang hồ sơ & đổi mật khẩu, kiểm tra điều hướng Header, nút nhắc nợ an toàn & tiện ích UI v2."""
        self._login("bqt_admin")

        prof_html = self.client.get("/auth/profile").get_data(as_text=True)
        pw_html = self.client.get("/auth/change-password").get_data(as_text=True)
        self.assertIn('name="phone"', prof_html)
        self.assertNotIn('name="current_password"', prof_html)
        self.assertIn('name="current_password"', pw_html)
        self.assertNotIn('name="email"', pw_html)

        # Logo trỏ về /, menu Tổng quan trỏ về /dashboard
        dash_html = self.client.get("/dashboard").get_data(as_text=True)
        self.assertIn('href="/"', dash_html)
        self.assertIn('href="/dashboard"', dash_html)

        # Nút nhắc nợ dùng openQuick*FromBtn(this) an toàn
        bp_html = self.client.get("/fees/billing-periods").get_data(as_text=True)
        self.assertIn('onclick="openQuickPeriodNotifFromBtn(this)"', bp_html)
        self.assertNotIn('onclick="openQuickPeriodNotif(', bp_html)

        cat_html = self.client.get("/fees/categories").get_data(as_text=True)
        self.assertIn('onclick="openQuickVolNotifFromBtn(this)"', cat_html)
        self.assertNotIn('onclick="openQuickVolNotif(', cat_html)
        self.assertIn("Sửa đơn giá", cat_html)

        # Các tiện ích UI v2 mới bổ sung
        park_html = self.client.get("/parking/vehicles").get_data(as_text=True)
        self.assertIn("modalEditParkingRates", park_html)

        util_html = self.client.get("/utilities/bills?period=2026-12").get_data(as_text=True)
        self.assertIn('id="utilitySearchApt"', util_html)
        self.assertIn('step="1"', util_html)


if __name__ == "__main__":
    unittest.main()
