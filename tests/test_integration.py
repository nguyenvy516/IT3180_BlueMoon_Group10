"""Bộ kiểm thử tích hợp toàn diện 5 phân hệ BlueMoon v1.0 & kiểm tra sạch nhãn UI."""

from datetime import date, timedelta
import os
import re
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from app import create_app
from app.config import Config
from app.models import (
    APT_OCCUPIED,
    APT_VACANT,
    Apartment,
    BillingPeriod,
    FeeType,
    Household,
    Invoice,
    PAYMENT_CONFIRMED,
    PAYMENT_MANDATORY,
    PAYMENT_PENDING,
    PAYMENT_VOLUNTARY,
    Payment,
    RESIDENCE_MOVED_OUT,
    RESIDENCE_PERMANENT,
    RESIDENCE_TEMPORARY_ABSENCE,
    RESIDENCE_TEMPORARY_RESIDENCE,
    Resident,
    TEMP_STATUS_ACTIVE,
    TEMP_STATUS_ENDED,
    TemporaryResidence,
    User,
    db,
)
from database.seed import seed_all


class TestConfig(Config):
    TESTING = True
    RATELIMIT_ENABLED = False
    BCRYPT_LOG_ROUNDS = 10


class BlueMoonGroup10IntegrationTest(unittest.TestCase):
    def setUp(self):
        self.tmpdir = tempfile.TemporaryDirectory()
        db_path = os.path.join(self.tmpdir.name, "test_bm.db")

        class _Cfg(TestConfig):
            SQLALCHEMY_DATABASE_URI = f"sqlite:///{db_path}"
            INSTANCE_DIR = self.tmpdir.name
            UPLOAD_FOLDER = os.path.join(self.tmpdir.name, "uploads")

        self.app = create_app(_Cfg)
        with self.app.app_context():
            seed_all(reset=True)
        self.client = self.app.test_client()

    def tearDown(self):
        with self.app.app_context():
            db.session.remove()
            db.engine.dispose()
        self.tmpdir.cleanup()

    def _get_csrf(self, url="/auth/login") -> str:
        resp = self.client.get(url)
        html = resp.get_data(as_text=True)
        m = re.search(r'name="csrf_token"\s+value="([^"]+)"', html)
        if not m:
            m = re.search(r'name="csrf-token"\s+content="([^"]+)"', html)
        self.assertIsNotNone(m, f"Không tìm thấy CSRF token trên {url}")
        return m.group(1)

    def _login(self, username: str, password: str = "BlueMoon@2026"):
        token = self._get_csrf("/auth/login")
        return self.client.post(
            "/auth/login",
            data={"csrf_token": token, "username": username, "password": password},
            follow_redirects=True,
        )

    def _assert_no_uc_labels(self, html: str, route_label: str):
        # Đảm bảo giao diện frontend không chứa nhãn UC01..UC22 hay dấu sao ★
        found = re.findall(r"\bUC\d{2}\b", html)
        self.assertEqual(found, [], f"Phát hiện nhãn kỹ thuật {found} trên giao diện {route_label}")

    def test_01_auth_register_profile_and_password(self):
        """Phần 1: Tự đăng ký căn hộ 0602, đăng nhập, cập nhật SSOT & đổi mật khẩu."""
        token = self._get_csrf("/auth/register")
        reg_page = self.client.get("/auth/register").get_data(as_text=True)
        self._assert_no_uc_labels(reg_page, "/auth/register")

        res = self.client.post(
            "/auth/register",
            data={
                "csrf_token": token,
                "apartment_number": "0602",
                "cccd": "001088004411",
                "phone": "0911888999",
                "email": "tuan.reg0602@gmail.com",
                "username": "cudan_0602",
                "password": "Tuan@2026",
                "confirm_password": "Tuan@2026",
            },
            follow_redirects=True,
        )
        self.assertEqual(res.status_code, 200)
        self.assertIn("Đăng ký và kích hoạt tài khoản thành công", res.get_data(as_text=True))

        # Đăng nhập tài khoản vừa kích hoạt
        login_res = self._login("cudan_0602", "Tuan@2026")
        self.assertIn("Phạm Minh Tuấn", login_res.get_data(as_text=True))

        # Cập nhật hồ sơ đồng bộ SSOT
        prof_page = self.client.get("/auth/profile").get_data(as_text=True)
        self._assert_no_uc_labels(prof_page, "/auth/profile")
        token = self._get_csrf("/auth/profile")
        upd = self.client.post(
            "/auth/profile",
            data={"csrf_token": token, "phone": "0912000111", "email": "tuan.ssot@gmail.com"},
            follow_redirects=True,
        )
        self.assertIn("Cập nhật thông tin cá nhân thành công", upd.get_data(as_text=True))

        # Kiểm tra đồng bộ sang Household
        with self.app.app_context():
            hh = Household.query.filter_by(household_code="HK00602").first()
            self.assertEqual(hh.contact_phone, "0912000111")
            self.assertEqual(hh.contact_email, "tuan.ssot@gmail.com")

        # Đổi mật khẩu
        token = self._get_csrf("/auth/profile")
        pw_res = self.client.post(
            "/auth/change-password",
            data={
                "csrf_token": token,
                "current_password": "Tuan@2026",
                "new_password": "TuanNew@2026",
                "confirm_new_password": "TuanNew@2026",
            },
            follow_redirects=True,
        )
        self.assertIn("Đổi mật khẩu thành công", pw_res.get_data(as_text=True))

    def test_02_residents_all_pages_and_export(self):
        """Phần 2: Quản lý hộ gia đình, nhân khẩu, tạm trú/vắng, tra cứu & xuất Excel."""
        self._login("bqt_admin")
        for url in [
            "/residents/households",
            "/residents/members",
            "/residents/temporary",
            "/residents/search",
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Lỗi mở {url}")
            self._assert_no_uc_labels(resp.get_data(as_text=True), url)

        # Xuất Excel danh sách nhân khẩu
        xlsx = self.client.get("/residents/export?mode=resident")
        self.assertEqual(xlsx.status_code, 200)
        self.assertTrue(xlsx.data.startswith(b"PK"))

        # Kiểm tra trang thông tin hộ gia đình chỉ đọc của Cư dân
        token = self._get_csrf("/dashboard")
        self.client.post("/auth/logout", data={"csrf_token": token})
        self._login("cudan_12a05")
        my_hh = self.client.get("/residents/my-household")
        self.assertEqual(my_hh.status_code, 200)
        html = my_hh.get_data(as_text=True)
        self.assertIn("HK012A05", html)
        self._assert_no_uc_labels(html, "/residents/my-household")
        # Cô lập quyền: Cư dân không truy cập được màn hình BQT
        self.assertEqual(self.client.get("/residents/households").status_code, 403)

    def test_03_fees_payments_reconciliation_and_reports(self):
        """Phần 3, 4 & 5: Danh mục khoản thu -> Chốt kỳ 12/2026 -> Thông báo -> Nộp trực tuyến -> Đối soát -> Báo cáo."""
        self._login("bqt_admin")

        # Kiểm tra trang Phần 3 & Phần 5 sạch nhãn UC
        for url in [
            "/fees/categories",
            "/fees/billing-periods",
            "/fees/notifications/send",
            "/payments/reconcile/mandatory",
            "/payments/reconcile/voluntary",
            "/reports/household-status",
            "/reports/mandatory-stats",
            "/reports/voluntary-stats",
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Lỗi mở {url}")
            self._assert_no_uc_labels(resp.get_data(as_text=True), url)

        # Chốt kỳ phí bắt buộc 12/2026
        with self.app.app_context():
            mand_ids = [f.id for f in FeeType.query.filter_by(fee_group="MANDATORY", status="OPEN").all()]
        token = self._get_csrf("/fees/billing-periods")
        commit_res = self.client.post(
            "/fees/billing-periods/commit",
            data={
                "csrf_token": token,
                "month": "12",
                "year": "2026",
                "due_date": "2026-12-15",
                "fee_ids": [str(x) for x in mand_ids],
            },
            follow_redirects=True,
        )
        self.assertEqual(commit_res.status_code, 200)
        self.assertIn("12/2026", commit_res.get_data(as_text=True))

        # Gửi thông báo kỳ 12/2026
        with self.app.app_context():
            p12 = BillingPeriod.query.filter_by(period_code="2026-12").first()
            self.assertIsNotNone(p12)
            p12_id = p12.id
        token = self._get_csrf("/fees/notifications/send")
        notif_res = self.client.post(
            "/fees/notifications/send",
            data={
                "csrf_token": token,
                "source_type": "MANDATORY",
                "billing_period_id": str(p12_id),
                "target_scope": "ALL",
                "due_date": "2026-12-15",
                "title": "Thông báo nộp phí tháng 12/2026",
                "bank_info": "STK: 190388889999 - Techcombank",
            },
            follow_redirects=True,
        )
        self.assertIn("Phát hành thông báo", notif_res.get_data(as_text=True))

        # Chuyển sang Cư dân 12A05: kiểm tra màn hình thanh toán & gửi nộp phí 12/2026 + ủng hộ quỹ
        token = self._get_csrf("/dashboard")
        self.client.post("/auth/logout", data={"csrf_token": token})
        self._login("cudan_12a05")

        for url in [
            "/payments/obligations",
            "/payments/mandatory",
            "/payments/voluntary",
            "/payments/history",
        ]:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 200, f"Lỗi mở {url}")
            self._assert_no_uc_labels(resp.get_data(as_text=True), url)

        with self.app.app_context():
            hh_12a05 = Household.query.filter_by(household_code="HK012A05").first()
            inv_12 = Invoice.query.filter_by(billing_period_id=p12_id, household_id=hh_12a05.id).first()
            inv_12_id = inv_12.id
            inv_12_amt = inv_12.total_amount
            fund_vnn = FeeType.query.filter_by(code="DG2026_VNN").first()
            fund_vnn_id = fund_vnn.id

        token = self._get_csrf("/payments/mandatory")
        pay_res = self.client.post(
            "/payments/mandatory",
            data={
                "csrf_token": token,
                "invoice_ids": [str(inv_12_id)],
                "payment_method": "VIETQR",
                "amount": str(inv_12_amt),
                "bank_ref_code": "FT263410088888",
                "transfer_time": "2026-12-07T20:00",
                "notes": "Căn 12A05 nộp đủ phí kỳ 12/2026",
            },
            follow_redirects=True,
        )
        self.assertIn("Chờ BQT xác nhận", pay_res.get_data(as_text=True))

        token = self._get_csrf("/payments/voluntary")
        vol_res = self.client.post(
            "/payments/voluntary",
            data={
                "csrf_token": token,
                "fee_type_id": str(fund_vnn_id),
                "amount": "350000",
                "payment_method": "VIETQR",
                "bank_ref_code": "FT263410099999",
                "transfer_time": "2026-12-07T20:05",
                "notes": "Ủng hộ thêm Quỹ vì người nghèo",
            },
            follow_redirects=True,
        )
        self.assertIn("Cảm ơn hộ gia đình", vol_res.get_data(as_text=True))

        # Quay lại BQT đối soát phê duyệt cả 2 giao dịch & xuất báo cáo Excel UC21 + UC22
        token = self._get_csrf("/dashboard")
        self.client.post("/auth/logout", data={"csrf_token": token})
        self._login("bqt_admin")

        with self.app.app_context():
            pm = Payment.query.filter_by(bank_ref_code="FT263410088888").first()
            pv = Payment.query.filter_by(bank_ref_code="FT263410099999").first()
            pm_id, pv_id = pm.id, pv.id

        token = self._get_csrf("/payments/reconcile/mandatory")
        app_m = self.client.post(
            f"/payments/reconcile/mandatory/{pm_id}/approve",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertIn("Đã xác nhận giao dịch", app_m.get_data(as_text=True))

        token = self._get_csrf("/payments/reconcile/voluntary")
        app_v = self.client.post(
            f"/payments/reconcile/voluntary/{pv_id}/approve",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertIn("Đã xác nhận đóng góp", app_v.get_data(as_text=True))

        # Kiểm tra Biên lai điện tử
        rc_page = self.client.get(f"/payments/receipt/{pm_id}")
        self.assertEqual(rc_page.status_code, 200)
        self.assertIn("ĐÃ XÁC NHẬN THU ĐỦ", rc_page.get_data(as_text=True))

        # Kiểm tra Xuất Excel Thống kê phí bắt buộc & Ma trận đóng góp 2 sheet
        ex1 = self.client.get("/reports/mandatory-stats/export?from_period=2026-10&to_period=2026-12")
        self.assertEqual(ex1.status_code, 200)
        self.assertTrue(ex1.data.startswith(b"PK"))

        ex2 = self.client.get("/reports/voluntary-stats/export")
        self.assertEqual(ex2.status_code, 200)
        self.assertTrue(ex2.data.startswith(b"PK"))

    def test_04_temporary_records_lifecycle_and_search(self):
        """Kiểm thử toàn diện UC09 (tạo, gia hạn, kết thúc, tái sử dụng, tự hết hạn), UC07 & UC10."""
        self._login("bqt_admin")
        today = date.today()
        tomorrow = today + timedelta(days=1)
        next_week = today + timedelta(days=7)
        yesterday = today - timedelta(days=1)

        with self.app.app_context():
            hh_12a05 = Household.query.filter_by(household_code="HK012A05").first()
            hh_12a05_id = hh_12a05.id
            bqt_user = User.query.filter_by(username="bqt_admin").first()
            bqt_id = bqt_user.id
            nam = Resident.query.filter_by(cccd="001095008812").first()
            self.assertIsNotNone(nam)
            self.assertIsNotNone(nam.date_of_birth)
            self.assertEqual(nam.gender, "MALE")
            nam_id = nam.id
            nam_rec_id = (
                TemporaryResidence.query.filter_by(
                    resident_id=nam_id, status=TEMP_STATUS_ACTIVE
                )
                .first()
                .id
            )

        # 1. Chặn tạo hồ sơ với ngày kết thúc trong quá khứ
        token = self._get_csrf("/residents/temporary")
        bad_past = self.client.post(
            "/residents/temporary/create",
            data={
                "csrf_token": token,
                "record_type": "TEMPORARY_RESIDENCE",
                "household_id": str(hh_12a05_id),
                "full_name": "Khách Quá Hạn",
                "date_of_birth": "1992-01-01",
                "gender": "MALE",
                "cccd": "001092009999",
                "start_date": (today - timedelta(days=5)).isoformat(),
                "end_date": yesterday.isoformat(),
                "permanent_address_or_destination": "Nam Định",
            },
            follow_redirects=True,
        )
        self.assertIn("không được nhỏ hơn ngày hiện tại", bad_past.get_data(as_text=True))

        # 2. Đăng ký tạm trú cho trẻ < 14 tuổi không cần CCCD
        token = self._get_csrf("/residents/temporary")
        child_res = self.client.post(
            "/residents/temporary/create",
            data={
                "csrf_token": token,
                "record_type": "TEMPORARY_RESIDENCE",
                "household_id": str(hh_12a05_id),
                "full_name": "Bé Minh Anh",
                "date_of_birth": (today - timedelta(days=365 * 5)).isoformat(),
                "gender": "FEMALE",
                "cccd": "",
                "start_date": today.isoformat(),
                "end_date": next_week.isoformat(),
                "permanent_address_or_destination": "Hải Phòng",
            },
            follow_redirects=True,
        )
        self.assertIn("Đã khai báo tạm trú", child_res.get_data(as_text=True))

        # 3. UC10: Lọc chế độ Hộ gia đình theo TEMPORARY_RESIDENCE trả về hộ ACTIVE (không phải MOVED_OUT)
        search_hh = self.client.get("/residents/search?mode=household&residence_status=TEMPORARY_RESIDENCE")
        search_hh_html = search_hh.get_data(as_text=True)
        self.assertIn("HK012A05", search_hh_html)
        self.assertNotIn("HK00802", search_hh_html)

        # 4. UC10: Lọc biến động trong ngày hôm nay phải thấy Bé Minh Anh vừa tạo ở UC09
        search_chg = self.client.get(
            f"/residents/search?mode=resident&change_from={today.isoformat()}&change_to={today.isoformat()}"
        )
        self.assertIn("Bé Minh Anh", search_chg.get_data(as_text=True))

        # 5. UC07: Không cho phép xóa trắng CCCD của khách tạm trú >= 14 tuổi (Lê Hoàng Nam)
        token = self._get_csrf("/residents/members")
        upd_bad = self.client.post(
            f"/residents/members/{nam_id}/update",
            data={
                "csrf_token": token,
                "full_name": "Lê Hoàng Nam",
                "date_of_birth": "1995-05-12",
                "gender": "MALE",
                "cccd": "",
                "relationship_to_head": "Khách tạm trú",
            },
            follow_redirects=True,
        )
        self.assertIn("bắt buộc có Số CCCD", upd_bad.get_data(as_text=True))

        # 6. UC09: Gia hạn hồ sơ (chặn ngày <= cũ, chấp nhận ngày > cũ)
        token = self._get_csrf("/residents/temporary")
        ext_bad = self.client.post(
            f"/residents/temporary/{nam_rec_id}/extend",
            data={"csrf_token": token, "end_date": today.isoformat()},
            follow_redirects=True,
        )
        self.assertIn("phải lớn hơn ngày hết hạn hiện tại", ext_bad.get_data(as_text=True))

        token = self._get_csrf("/residents/temporary")
        ext_ok = self.client.post(
            f"/residents/temporary/{nam_rec_id}/extend",
            data={"csrf_token": token, "end_date": (today + timedelta(days=400)).isoformat()},
            follow_redirects=True,
        )
        self.assertIn("Đã gia hạn hồ sơ", ext_ok.get_data(as_text=True))

        # 7. UC09: Kết thúc hồ sơ Lê Hoàng Nam -> cập nhật updated_by & MOVED_OUT; đăng ký lại -> tái sử dụng resident_id
        token = self._get_csrf("/residents/temporary")
        end_ok = self.client.post(
            f"/residents/temporary/{nam_rec_id}/end",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertIn("Đã xác nhận kết thúc hồ sơ", end_ok.get_data(as_text=True))
        with self.app.app_context():
            nam_after = db.session.get(Resident, nam_id)
            self.assertEqual(nam_after.residence_status, RESIDENCE_MOVED_OUT)
            self.assertEqual(nam_after.updated_by, bqt_id)

        token = self._get_csrf("/residents/temporary")
        re_reg = self.client.post(
            "/residents/temporary/create",
            data={
                "csrf_token": token,
                "record_type": "TEMPORARY_RESIDENCE",
                "household_id": str(hh_12a05_id),
                "full_name": "Lê Hoàng Nam",
                "date_of_birth": "1995-05-12",
                "gender": "MALE",
                "cccd": "001095008812",
                "start_date": today.isoformat(),
                "end_date": tomorrow.isoformat(),
                "permanent_address_or_destination": "Hà Đông, Hà Nội",
            },
            follow_redirects=True,
        )
        self.assertIn("Đã khai báo tạm trú", re_reg.get_data(as_text=True))
        with self.app.app_context():
            nam_rows = Resident.query.filter_by(cccd="001095008812").all()
            self.assertEqual(len(nam_rows), 1, "Không được nhân bản dòng Resident khi tái đăng ký tạm trú")
            self.assertEqual(nam_rows[0].id, nam_id)
            self.assertEqual(nam_rows[0].residence_status, RESIDENCE_TEMPORARY_RESIDENCE)

        # 8. Lazy-sync: giả lập hồ sơ quá hạn (end_date < hôm nay) -> tự động chuyển ENDED & đồng bộ residence_status
        with self.app.app_context():
            active_nam_rec = TemporaryResidence.query.filter_by(
                resident_id=nam_id, status=TEMP_STATUS_ACTIVE
            ).first()
            active_nam_rec.start_date = today - timedelta(days=10)
            active_nam_rec.end_date = yesterday
            db.session.commit()

        # Mở Dashboard BQT sẽ tự động lazy-sync
        dash = self.client.get("/dashboard")
        self.assertEqual(dash.status_code, 200)
        with self.app.app_context():
            nam_synced = db.session.get(Resident, nam_id)
            self.assertEqual(nam_synced.residence_status, RESIDENCE_MOVED_OUT)
            still_active = TemporaryResidence.query.filter_by(
                resident_id=nam_id, status=TEMP_STATUS_ACTIVE
            ).count()
            self.assertEqual(still_active, 0)

    def test_05_bugfix_regressions(self):
        """Kiểm thử hồi quy toàn bộ các lỗi User & Admin vừa khắc phục (trừ Nhân khẩu)."""
        from datetime import datetime, timedelta
        from io import BytesIO
        from app.models import Payment, PAYMENT_PENDING, User
        from app.utils import format_datetime_vn, today_vn

        # 1. Múi giờ VN (UTC+7): 01:00 UTC phải hiển thị 08:00 giờ VN
        self.assertEqual(format_datetime_vn(datetime(2026, 12, 10, 1, 0)), "10/12/2026 08:00")

        # 2. Đăng nhập BQT: Tính phí & Xem trước kỳ 12/2026 không được crash TypeError
        self._login("bqt_admin")
        with self.app.app_context():
            mand_ids = [f.id for f in FeeType.query.filter_by(fee_group="MANDATORY", status="OPEN").all()]
            pending_pay = Payment.query.filter_by(status=PAYMENT_PENDING).first()
            pending_pay_id = pending_pay.id if pending_pay else None
        token = self._get_csrf("/fees/billing-periods")
        prev_res = self.client.post(
            "/fees/billing-periods",
            data={
                "csrf_token": token,
                "month": "12",
                "year": "2026",
                "due_date": "2026-12-20",
                "fee_ids": [str(x) for x in mand_ids],
            },
        )
        self.assertEqual(prev_res.status_code, 200)
        self.assertIn("Bảng xem trước kỳ 12/2026", prev_res.get_data(as_text=True))

        # 3. Chặn tạo khoản thu có ngày kết thúc trong quá khứ
        yesterday = (today_vn() - timedelta(days=1)).isoformat()
        token = self._get_csrf("/fees/categories")
        past_fee = self.client.post(
            "/fees/categories/create",
            data={
                "csrf_token": token,
                "fee_group": "MANDATORY",
                "name": "Phí dịch vụ đột xuất test",
                "unit_price": "5000",
                "start_date": yesterday,
                "end_date": yesterday,
            },
            follow_redirects=True,
        )
        self.assertIn("không được nằm trong quá khứ", past_fee.get_data(as_text=True))

        # 4. Chặn gửi thông báo có hạn nộp <= ngày hôm nay
        token = self._get_csrf("/fees/notifications/send")
        past_due = self.client.post(
            "/fees/notifications/send",
            data={
                "csrf_token": token,
                "source_type": "MANDATORY",
                "billing_period_id": "1",
                "target_scope": "ALL",
                "due_date": today_vn().isoformat(),
                "title": "Thông báo test hạn quá khứ",
                "bank_info": "STK 190388889999",
            },
            follow_redirects=True,
        )
        self.assertIn("Hạn nộp thông báo phải lớn hơn ngày hiện tại", past_due.get_data(as_text=True))

        # 5. Admin mở biên lai giao dịch chưa xác nhận không bị 403 Forbidden
        if pending_pay_id:
            rc_res = self.client.get(f"/payments/receipt/{pending_pay_id}", follow_redirects=True)
            self.assertEqual(rc_res.status_code, 200)
            self.assertIn("Chỉ các giao dịch đã được xác nhận", rc_res.get_data(as_text=True))

        # 6. Validate profile BQT: chặn Họ tên dính ký tự rác & báo lỗi thiếu SĐT/Email rõ ràng
        token = self._get_csrf("/auth/profile")
        bad_prof = self.client.post(
            "/auth/profile",
            data={"csrf_token": token, "full_name": "A  !@#", "phone": "", "email": ""},
        )
        prof_html = bad_prof.get_data(as_text=True)
        self.assertIn("chỉ được chứa chữ cái", prof_html)
        self.assertIn("Vui lòng nhập Số điện thoại", prof_html)
        self.assertIn("Vui lòng nhập địa chỉ Email", prof_html)

        # 7. Đăng xuất BQT & kiểm tra Cư dân: upload chứng từ giả mạo bị chặn, chứng từ hợp lệ chỉ chủ hộ/BQT xem được
        token = self._get_csrf("/dashboard")
        self.client.post("/auth/logout", data={"csrf_token": token})
        self._login("cudan_12a05")

        token = self._get_csrf("/payments/voluntary")
        with self.app.app_context():
            fund_id = FeeType.query.filter_by(code="DG2026_VNN").first().id

        # 7a. Tệp giả mạo .jpg (magic bytes là HTML) phải bị từ chối & giữ nguyên form_data
        fake_res = self.client.post(
            "/payments/voluntary",
            data={
                "csrf_token": token,
                "fee_type_id": str(fund_id),
                "amount": "150000",
                "payment_method": "VIETQR",
                "bank_ref_code": "FTREGTEST001",
                "transfer_time": "2026-12-09T10:00",
                "notes": "Giữ lại ghi chú khi lỗi",
                "proof_file": (BytesIO(b"<html>bad</html>"), "fake.jpg"),
            },
            content_type="multipart/form-data",
        )
        fake_html = fake_res.get_data(as_text=True)
        self.assertIn("Nội dung tệp không khớp định dạng", fake_html)
        self.assertIn("FTREGTEST001", fake_html)
        self.assertIn("Giữ lại ghi chú khi lỗi", fake_html)

        # 7b. Tệp PNG hợp lệ lưu ngoài static và kiểm soát quyền truy cập qua /payments/proof/<id>
        valid_png = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
        ok_res = self.client.post(
            "/payments/voluntary",
            data={
                "csrf_token": token,
                "fee_type_id": str(fund_id),
                "amount": "150000",
                "payment_method": "VIETQR",
                "bank_ref_code": "FTREGTEST002",
                "transfer_time": "2026-12-09T10:00",
                "proof_file": (BytesIO(valid_png), "receipt.png"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn("Chờ BQT xác nhận", ok_res.get_data(as_text=True))
        with self.app.app_context():
            pay_proof = Payment.query.filter_by(bank_ref_code="FTREGTEST002").first()
            self.assertIsNotNone(pay_proof)
            self.assertTrue(pay_proof.proof_file.startswith("proofs/"))
            pay_proof_id = pay_proof.id

        # Chủ hộ xem được chứng từ với X-Content-Type-Options: nosniff
        own_proof = self.client.get(f"/payments/proof/{pay_proof_id}")
        self.assertEqual(own_proof.status_code, 200)
        self.assertEqual(own_proof.headers.get("X-Content-Type-Options"), "nosniff")

        # Cư dân khác bị chặn 403
        token = self._get_csrf("/dashboard")
        self.client.post("/auth/logout", data={"csrf_token": token})
        self._login("cudan_0601")
        other_proof = self.client.get(f"/payments/proof/{pay_proof_id}")
        self.assertEqual(other_proof.status_code, 403)

    def test_06_create_vacant_apartment_and_assign_household_later(self):
        """Kiểm thử thêm căn hộ trống không cần thông tin hộ, sửa căn hộ trống và gán hộ sau."""
        self._login("bqt_admin")
        today = date.today()

        # 1. Thêm mới căn hộ trống 1801 (để trống toàn bộ thông tin hộ gia đình)
        token = self._get_csrf("/residents/households")
        res_vac = self.client.post(
            "/residents/households/create",
            data={
                "csrf_token": token,
                "apartment_number": "1801",
                "floor": "Tầng 18",
                "area_sqm": "92,5",
                "apartment_type": "STANDARD",
                "vacant_only": "1",
            },
            follow_redirects=True,
        )
        self.assertIn("Đã thêm mới căn hộ trống 1801", res_vac.get_data(as_text=True))

        with self.app.app_context():
            apt = Apartment.query.filter_by(apartment_number="1801").first()
            self.assertIsNotNone(apt)
            self.assertEqual(apt.status, APT_VACANT)
            apt_id = apt.id

        # 2. Lọc theo trạng thái Căn hộ trống phải hiển thị 1801 và nút Thêm hộ vào căn
        vac_page = self.client.get("/residents/households?status=VACANT")
        vac_html = vac_page.get_data(as_text=True)
        self.assertEqual(vac_page.status_code, 200)
        self.assertIn("1801", vac_html)
        self.assertIn("Thêm hộ vào căn", vac_html)
        self.assertNotIn("HK012A05", vac_html)

        # 3. Cập nhật thông tin căn hộ trống (đổi diện tích lên 95,0 m² & loại Penthouse)
        token = self._get_csrf("/residents/households")
        upd_apt = self.client.post(
            f"/residents/apartments/{apt_id}/update",
            data={
                "csrf_token": token,
                "floor": "Tầng 18",
                "area_sqm": "95,0",
                "apartment_type": "PENTHOUSE",
                "notes": "Căn góc hướng Đông Nam",
            },
            follow_redirects=True,
        )
        self.assertIn("Đã cập nhật thông tin căn hộ 1801", upd_apt.get_data(as_text=True))
        with self.app.app_context():
            apt = db.session.get(Apartment, apt_id)
            self.assertEqual(float(apt.area_sqm), 95.0)
            self.assertEqual(apt.apartment_type, "PENTHOUSE")

        # 4. Sau này có hộ chuyển đến -> gán hộ HK01801 vào căn 1801
        token = self._get_csrf("/residents/households")
        assign_hh = self.client.post(
            "/residents/households/create",
            data={
                "csrf_token": token,
                "apartment_number": "1801",
                "floor": "Tầng 18",
                "area_sqm": "95,0",
                "apartment_type": "PENTHOUSE",
                "household_code": "HK01801",
                "move_in_date": today.isoformat(),
                "contact_phone": "0988123456",
                "contact_email": "chuho1801@gmail.com",
                "head_full_name": "Trần Quốc Bảo",
                "head_cccd": "001089001801",
                "head_dob": "1989-08-20",
                "head_gender": "MALE",
                "head_hometown": "Hà Nội",
            },
            follow_redirects=True,
        )
        self.assertIn("Đã thêm mới hộ gia đình HK01801", assign_hh.get_data(as_text=True))
        with self.app.app_context():
            apt = db.session.get(Apartment, apt_id)
            self.assertEqual(apt.status, APT_OCCUPIED)
            self.assertIsNotNone(apt.active_household)
            self.assertEqual(apt.active_household.household_code, "HK01801")

        # 5. Nhập sai một vài trường -> giữ nguyên giá trị đã nhập đúng, tự mở lại modal & báo lỗi đỏ dưới từng ô sai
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
        )
        bad_html = bad_hh.get_data(as_text=True)
        self.assertEqual(bad_hh.status_code, 200)
        # Tự mở lại modal
        self.assertIn("bsModal.show()", bad_html)
        # Giữ nguyên các trường đã nhập đúng
        self.assertIn('value="1802"', bad_html)
        self.assertIn('value="0988777666"', bad_html)
        self.assertIn('value="valid1802@gmail.com"', bad_html)
        self.assertIn('value="Hải Phòng"', bad_html)
        # Hiển thị thông báo lỗi inline đúng dưới các trường sai
        self.assertIn("Họ và tên Chủ hộ phải từ 2–100 ký tự.", bad_html)
        self.assertIn("Số CCCD phải gồm đúng 12 chữ số.", bad_html)
        self.assertIn("Chủ hộ phải từ đủ 18 tuổi trở lên.", bad_html)

    def test_07_other_fee_table_and_auto_notification(self):
        """Kiểm thử bảng 3 Phí khác (VNĐ/hộ/tháng), tự động gửi thông báo riêng & nút thanh toán trực tiếp."""
        from datetime import timedelta
        from app.models import InvoiceItem, Notification
        from app.utils import today_vn

        self._login("bqt_admin")
        today = today_vn()
        end_d = (today + timedelta(days=20)).isoformat()

        # 1. Tạo mới Phí khác (120.000 VNĐ/hộ/tháng, không nhân diện tích)
        token = self._get_csrf("/fees/categories")
        res_other = self.client.post(
            "/fees/categories/create",
            data={
                "csrf_token": token,
                "fee_group": "MANDATORY",
                "mandatory_subtype": "OTHER",
                "name": "Phí trông giữ xe máy tháng 12",
                "unit_price": "120000",
                "start_date": today.isoformat(),
                "end_date": end_d,
                "description": "Phí gửi xe cố định mỗi hộ gia đình",
            },
            follow_redirects=True,
        )
        cat_html = res_other.get_data(as_text=True)
        self.assertEqual(res_other.status_code, 200)
        self.assertIn("Nhóm Phí khác (VNĐ/hộ/tháng)", cat_html)
        self.assertIn("Phí trông giữ xe máy tháng 12", cat_html)
        self.assertIn("tự động gửi thông báo", cat_html)

        with self.app.app_context():
            ft_other = FeeType.query.filter_by(name="Phí trông giữ xe máy tháng 12").first()
            self.assertIsNotNone(ft_other)
            self.assertEqual(ft_other.mandatory_subtype, "OTHER")
            ft_other_id = ft_other.id

            # Kiểm tra số tiền trên phiếu thu bằng đúng 120.000 (không nhân diện tích)
            items = InvoiceItem.query.filter_by(fee_type_id=ft_other_id).all()
            self.assertGreater(len(items), 0)
            for it in items:
                self.assertEqual(it.amount, 120000)

            # Kiểm tra thông báo tự động chỉ chứa thông tin khoản thu mới, không chứa phí cũ
            hh_12a05 = Household.query.filter_by(household_code="HK012A05").first()
            notif_other = Notification.query.filter_by(
                household_id=hh_12a05.id, fee_type_id=ft_other_id
            ).first()
            self.assertIsNotNone(notif_other)
            self.assertIn("Phí trông giữ xe máy tháng 12", notif_other.content)
            self.assertIn("120.000 VNĐ/hộ/tháng", notif_other.content)
            self.assertNotIn("Phí dịch vụ chung cư", notif_other.content)
            self.assertNotIn("Phí quản lý chung cư", notif_other.content)
            notif_other_id = notif_other.id

        # 2. Tạo mới Đóng góp tự nguyện -> tự động gửi thông báo riêng
        token = self._get_csrf("/fees/categories")
        res_vol = self.client.post(
            "/fees/categories/create",
            data={
                "csrf_token": token,
                "fee_group": "VOLUNTARY",
                "name": "Quỹ Ủng hộ Trung thu 2026",
                "suggested_amount": "200000",
                "start_date": today.isoformat(),
                "end_date": end_d,
                "description": "Tổ chức Trung thu cho các cháu thiếu nhi",
            },
            follow_redirects=True,
        )
        self.assertIn("tự động gửi thông báo", res_vol.get_data(as_text=True))
        with self.app.app_context():
            ft_vol = FeeType.query.filter_by(name="Quỹ Ủng hộ Trung thu 2026").first()
            self.assertIsNotNone(ft_vol)
            ft_vol_id = ft_vol.id
            notif_vol = Notification.query.filter_by(
                household_id=hh_12a05.id, fee_type_id=ft_vol_id
            ).first()
            self.assertIsNotNone(notif_vol)
            notif_vol_id = notif_vol.id

        # 3. Cư dân mở chi tiết thông báo -> bấm nút dẫn trực tiếp tới trang thanh toán đúng khoản thu
        token = self._get_csrf("/dashboard")
        self.client.post("/auth/logout", data={"csrf_token": token})
        self._login("cudan_12a05")

        det_other = self.client.get(f"/payments/notifications/{notif_other_id}")
        self.assertEqual(det_other.status_code, 200)
        det_other_html = det_other.get_data(as_text=True)
        self.assertIn(f"fee_type_id={ft_other_id}", det_other_html)
        self.assertIn("Thanh toán khoản thu này ngay", det_other_html)

        pay_direct = self.client.get(f"/payments/mandatory?fee_type_id={ft_other_id}")
        self.assertEqual(pay_direct.status_code, 200)
        pay_direct_html = pay_direct.get_data(as_text=True)
        self.assertIn("Phí trông giữ xe máy tháng 12", pay_direct_html)
        self.assertIn('value="120000"', pay_direct_html)

        det_vol = self.client.get(f"/payments/notifications/{notif_vol_id}")
        self.assertEqual(det_vol.status_code, 200)
        self.assertIn(f"fee_type_id={ft_vol_id}", det_vol.get_data(as_text=True))

        vol_direct = self.client.get(f"/payments/voluntary?fee_type_id={ft_vol_id}")
        self.assertEqual(vol_direct.status_code, 200)
        self.assertIn("Quỹ Ủng hộ Trung thu 2026", vol_direct.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
