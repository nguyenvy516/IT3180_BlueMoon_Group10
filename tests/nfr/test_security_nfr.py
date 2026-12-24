"""Kiểm thử phi chức năng Bảo mật: NFR-001, NFR-002, NFR-003 và SRS Mục 4.1."""

from datetime import datetime, timezone
from io import BytesIO
import unittest

from app.models import (
    FeeType,
    Household,
    Notification,
    PAYMENT_CONFIRMED,
    Payment,
    User,
)
from tests.base import BlueMoonTestCase


class SecurityNFRTest(BlueMoonTestCase):
    """Kiểm thử xác thực, băm bcrypt, chống dò mật khẩu, RBAC/IDOR, CSRF, timeout phiên & tải tệp."""

    def test_01_nfr001_auth_required_and_logout_revocation(self):
        """NFR-001: Khách chưa đăng nhập bị chuyển hướng 302 về /auth/login; sau logout bị từ chối vào /dashboard."""
        for url in [
            "/dashboard",
            "/residents/households",
            "/parking/vehicles",
            "/utilities/bills",
            "/fees/categories",
            "/payments/obligations",
            "/reports/mandatory-stats",
        ]:
            resp = self.client.get(url, follow_redirects=False)
            self.assertEqual(resp.status_code, 302, f"Route {url} phải chuyển hướng khi chưa đăng nhập")
            self.assertIn("/auth/login", resp.headers.get("Location", ""))

        self._login("bqt_admin")
        self.assertEqual(self.client.get("/dashboard").status_code, 200)
        self._logout()
        after_out = self.client.get("/dashboard", follow_redirects=False)
        self.assertEqual(after_out.status_code, 302)
        self.assertIn("/auth/login", after_out.headers.get("Location", ""))

    def test_02_nfr002_bcrypt_cost_no_enumeration_and_5_fail_lockout(self):
        """NFR-002: Mật khẩu băm bcrypt cost >= 10, không lộ tài khoản hết hiệu lực & khóa sau 5 lần sai liên tiếp."""
        with self.app.app_context():
            users = User.query.all()
            self.assertGreater(len(users), 0)
            for u in users:
                self.assertTrue(u.password_hash.startswith("$2"), f"User {u.username} không băm bcrypt")
                cost = int(u.password_hash.split("$")[2])
                self.assertGreaterEqual(cost, 10)
                self.assertNotIn("BlueMoon@2026", u.password_hash)

        # Chống Account Enumeration: nhập sai mật khẩu cho tài khoản hết hiệu lực không lộ trạng thái hết hiệu lực
        enum_res = self._login("cudan_0802_old", "SaiMatKhau@123")
        enum_html = enum_res.get_data(as_text=True)
        self.assertIn("Tên đăng nhập hoặc mật khẩu không chính xác", enum_html)
        self.assertNotIn("hết hiệu lực", enum_html)

        # Khóa tạm 15 phút sau 5 lần sai liên tiếp trên cùng cặp (username, IP)
        for _ in range(5):
            self._login("bqt_ketoan", "WrongPass@999")
        locked_res = self._login("bqt_ketoan", "BlueMoon@2026")
        self.assertIn("tạm thời bị khóa", locked_res.get_data(as_text=True))

    def test_03_nfr003_rbac_two_way_and_cross_household_idor(self):
        """NFR-003: Phân quyền 2 chiều 403 & chặn Cư dân hộ khác xem chứng từ, biên lai, thông báo, xe."""
        # Tạo 1 giao dịch có ảnh chứng từ hợp lệ của hộ 12A05
        self._login("cudan_12a05")
        with self.app.app_context():
            fund_id = FeeType.query.filter_by(code="DG2026_VNN").first().id
            hh_12a05 = Household.query.filter_by(household_code="HK012A05").first()
            hh_0601 = Household.query.filter_by(household_code="HK00601").first()
            notif_12a05 = Notification.query.filter_by(household_id=hh_12a05.id).first()
            notif_12a05_id = notif_12a05.id if notif_12a05 else None
            conf_pay_12a05 = Payment.query.filter_by(
                household_id=hh_12a05.id, status=PAYMENT_CONFIRMED
            ).first()
            conf_pay_12a05_id = conf_pay_12a05.id if conf_pay_12a05 else None
            hh_0601_id = hh_0601.id

        valid_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
        token = self._get_csrf("/payments/voluntary")
        self.client.post(
            "/payments/voluntary",
            data={
                "csrf_token": token,
                "fee_type_id": str(fund_id),
                "amount": "120000",
                "payment_method": "VIETQR",
                "bank_ref_code": "FTSECIDOR01",
                "transfer_time": "2026-12-09T10:00",
                "proof_file": (BytesIO(valid_png), "idor.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        with self.app.app_context():
            proof_pay_id = Payment.query.filter_by(bank_ref_code="FTSECIDOR01").first().id

        # Cư dân bị chặn 403 trên mọi route BQT
        for bqt_url in [
            "/residents/households",
            "/parking/vehicles",
            "/utilities/bills",
            "/fees/categories",
            "/fees/billing-periods",
            "/payments/reconcile/mandatory",
            "/reports/mandatory-stats",
        ]:
            self.assertEqual(self.client.get(bqt_url).status_code, 403, f"Cư dân phải bị 403 ở {bqt_url}")

        # Chuyển sang Cư dân hộ 0601 -> bị chặn 403 khi truy cập tài nguyên hộ 12A05
        self._logout()
        self._login("cudan_0601")
        self.assertEqual(self.client.get(f"/payments/proof/{proof_pay_id}").status_code, 403)
        if conf_pay_12a05_id:
            self.assertEqual(self.client.get(f"/payments/receipt/{conf_pay_12a05_id}").status_code, 403)
        if notif_12a05_id:
            self.assertEqual(self.client.get(f"/payments/notifications/{notif_12a05_id}").status_code, 403)
        my_veh = self.client.get(f"/parking/my-vehicles?household_id={hh_0601_id}")
        self.assertEqual(my_veh.status_code, 200)
        self.assertNotIn("HK012A05", my_veh.get_data(as_text=True))

        # BQT bị chặn 403 trên route riêng Cư dân
        self._logout()
        self._login("bqt_admin")
        for res_url in [
            "/residents/my-household",
            "/parking/my-vehicles",
            "/payments/obligations",
            "/payments/mandatory",
            "/payments/voluntary",
            "/payments/history",
        ]:
            self.assertEqual(self.client.get(res_url).status_code, 403, f"BQT phải bị 403 ở {res_url}")

    def test_04_srs41_csrf_session_timeout_open_redirect_and_upload_limits(self):
        """SRS 4.1: Chặn CSRF (400), timeout > 30 phút, Open Redirect, tệp giả magic bytes & tệp > 5 MB."""
        # 1. Thiếu / sai CSRF trả HTTP 400 (AJAX) hoặc chặn chuyển hướng (form thường)
        self._login("bqt_admin")
        self.assertEqual(
            self.client.post(
                "/auth/logout",
                data={"csrf_token": "invalid-token"},
                headers={"X-Requested-With": "XMLHttpRequest"},
            ).status_code,
            400,
        )

        # 2. Phiên tự hết hạn sau > 30 phút không thao tác
        with self.client.session_transaction() as sess:
            sess["last_activity"] = int(datetime.now(timezone.utc).timestamp()) - (31 * 60)
        expired_resp = self.client.get("/dashboard", follow_redirects=False)
        self.assertEqual(expired_resp.status_code, 302)
        self.assertIn("/auth/login", expired_resp.headers.get("Location", ""))

        # 3. Chặn Open Redirect ở tham số next của /auth/login
        token = self._get_csrf("/auth/login")
        redir_resp = self.client.post(
            "/auth/login",
            data={
                "csrf_token": token,
                "username": "cudan_12a05",
                "password": "BlueMoon@2026",
                "next": "https://evil.example.com/steal",
            },
            follow_redirects=False,
        )
        self.assertEqual(redir_resp.status_code, 302)
        self.assertNotIn("evil.example.com", redir_resp.headers.get("Location", ""))

        # 4. Chặn tệp giả mạo magic bytes & tệp vượt 5 MB
        with self.app.app_context():
            fund_id = FeeType.query.filter_by(code="DG2026_VNN").first().id

        token = self._get_csrf("/payments/voluntary")
        fake_res = self.client.post(
            "/payments/voluntary",
            data={
                "csrf_token": token,
                "fee_type_id": str(fund_id),
                "amount": "100000",
                "payment_method": "VIETQR",
                "bank_ref_code": "FTSECFAKE01",
                "transfer_time": "2026-12-09T10:00",
                "proof_file": (BytesIO(b"<script>alert(1)</script>"), "xss.png"),
            },
            content_type="multipart/form-data",
        )
        self.assertIn("Nội dung tệp không khớp định dạng", fake_res.get_data(as_text=True))

        oversize_png = b"\x89PNG\r\n\x1a\n" + (b"\x00" * (5 * 1024 * 1024 + 1024))
        token = self._get_csrf("/payments/voluntary")
        big_res = self.client.post(
            "/payments/voluntary",
            data={
                "csrf_token": token,
                "fee_type_id": str(fund_id),
                "amount": "100000",
                "payment_method": "VIETQR",
                "bank_ref_code": "FTSECBIG01",
                "transfer_time": "2026-12-09T10:00",
                "proof_file": (BytesIO(oversize_png), "huge.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=False,
        )
        self.assertIn(big_res.status_code, (302, 413))


class RateLimitSecurityNFRTest(BlueMoonTestCase):
    """Kiểm thử lớp Rate-Limit IP (NFR-002): trả HTTP 429 khi vượt ngưỡng đăng nhập/đăng ký."""

    config_overrides = {"RATELIMIT_ENABLED": True}

    def test_rate_limit_register_returns_429(self):
        """Gửi POST /auth/register vượt ngưỡng 10 lần/15 phút theo IP phải trả HTTP 429."""
        token = self._get_csrf("/auth/register")
        statuses = []
        for i in range(12):
            resp = self.client.post(
                "/auth/register",
                data={
                    "csrf_token": token,
                    "apartment_number": "9999",
                    "cccd": "001099000001",
                    "phone": "0912345678",
                    "email": f"rl{i}@gmail.com",
                    "username": f"rl_user_{i}",
                    "password": "Test@2026",
                    "confirm_password": "Test@2026",
                },
            )
            statuses.append(resp.status_code)
            if resp.status_code == 429:
                break
        self.assertIn(429, statuses)


if __name__ == "__main__":
    unittest.main()
