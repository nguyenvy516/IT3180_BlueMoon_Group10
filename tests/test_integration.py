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
                "fee_group": "VOLUNTARY",
                "name": "Quỹ đóng góp quá hạn test",
                "suggested_amount": "50000",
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

    def test_07_fees_module_validation_and_voluntary_auto_notification(self):
        """Kiểm thử toàn diện app/fees: bỏ mục Phí khác, kiểm tra validate danh mục/kỳ thu/thông báo & tự động gửi TB quỹ mới."""
        from datetime import timedelta
        from app.models import Notification
        from app.utils import today_vn

        self._login("bqt_admin")
        today = today_vn()
        end_d = (today + timedelta(days=20)).isoformat()

        # 1. Trang danh mục không còn bảng 'Nhóm Phí khác' và chặn thêm mới khoản phí bắt buộc/Phí khác
        cat_get = self.client.get("/fees/categories")
        self.assertEqual(cat_get.status_code, 200)
        cat_get_html = cat_get.get_data(as_text=True)
        self.assertNotIn("Nhóm Phí khác", cat_get_html)

        token = self._get_csrf("/fees/categories")
        res_block_other = self.client.post(
            "/fees/categories/create",
            data={
                "csrf_token": token,
                "fee_group": "MANDATORY",
                "mandatory_subtype": "OTHER",
                "name": "Phí trông giữ xe máy tháng 12",
                "unit_price": "120000",
                "start_date": today.isoformat(),
                "end_date": end_d,
            },
            follow_redirects=True,
        )
        self.assertEqual(res_block_other.status_code, 200)
        self.assertIn("chỉ hỗ trợ thêm mới đợt Đóng góp tự nguyện", res_block_other.get_data(as_text=True))
        with self.app.app_context():
            self.assertIsNone(FeeType.query.filter_by(name="Phí trông giữ xe máy tháng 12").first())

        # 2. Chặn mức gợi ý < 1.000 VNĐ và chặn trùng tên tiếng Việt không phân biệt hoa/thường
        token = self._get_csrf("/fees/categories")
        res_low_sug = self.client.post(
            "/fees/categories/create",
            data={
                "csrf_token": token,
                "fee_group": "VOLUNTARY",
                "name": "Quỹ mức gợi ý thấp",
                "suggested_amount": "500",
                "start_date": today.isoformat(),
                "end_date": end_d,
            },
            follow_redirects=True,
        )
        self.assertIn("tối thiểu là 1.000 VNĐ", res_low_sug.get_data(as_text=True))

        token = self._get_csrf("/fees/categories")
        res_dup_vn = self.client.post(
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
        self.assertIn("đã tồn tại trong danh mục đang mở", res_dup_vn.get_data(as_text=True))

        # 3. Chặn mở lại khoản thu đã hết hạn trong quá khứ (end_date < hôm nay)
        with self.app.app_context():
            closed_fund = FeeType.query.filter_by(code="DG2026_BL").first()
            closed_fund_id = closed_fund.id
            closed_end_iso = closed_fund.end_date.isoformat()
        token = self._get_csrf("/fees/categories")
        res_reopen_expired = self.client.post(
            f"/fees/categories/{closed_fund_id}/update",
            data={
                "csrf_token": token,
                "name": "Quỹ hỗ trợ đồng bào bão lũ 2026",
                "suggested_amount": "300000",
                "end_date": closed_end_iso,
                "status": "OPEN",
                "description": "Thử mở lại khi ngày kết thúc đã qua",
            },
            follow_redirects=True,
        )
        self.assertIn("Không thể để trạng thái", res_reopen_expired.get_data(as_text=True))

        # 4. Kiểm tra UC13: chặn tháng/năm = 0 (không tự fallback) và chặn chốt trùng kỳ 11/2026
        with self.app.app_context():
            mand_ids = [f.id for f in FeeType.query.filter_by(fee_group="MANDATORY", status="OPEN").all()]
            p_nov = BillingPeriod.query.filter_by(period_code="2026-11").first()
            p_nov_id = p_nov.id
            fund_vnn = FeeType.query.filter_by(code="DG2026_VNN").first()
            fund_vnn_id = fund_vnn.id
            fund_vnn_end = fund_vnn.end_date

        token = self._get_csrf("/fees/billing-periods")
        bad_month = self.client.post(
            "/fees/billing-periods",
            data={
                "csrf_token": token,
                "month": "0",
                "year": "2026",
                "due_date": "2026-12-20",
                "fee_ids": [str(x) for x in mand_ids],
            },
        )
        self.assertIn("không hợp lệ", bad_month.get_data(as_text=True))

        token = self._get_csrf("/fees/billing-periods")
        dup_period = self.client.post(
            "/fees/billing-periods/commit",
            data={
                "csrf_token": token,
                "month": "11",
                "year": "2026",
                "due_date": "2026-11-20",
                "fee_ids": [str(x) for x in mand_ids[:1]],
            },
            follow_redirects=True,
        )
        self.assertIn("đã được chốt trước đó", dup_period.get_data(as_text=True))

        # 5. Kiểm tra UC14: chặn source_type/target_scope sai và hạn nộp > ngày kết thúc quỹ
        token = self._get_csrf("/fees/notifications/send")
        bad_src = self.client.post(
            "/fees/notifications/send",
            data={
                "csrf_token": token,
                "source_type": "INVALID",
                "target_scope": "ALL",
                "due_date": end_d,
                "title": "Thông báo sai nguồn khoản thu",
                "bank_info": "STK 190388889999",
            },
            follow_redirects=True,
        )
        self.assertIn("Nguồn khoản thu thông báo không hợp lệ", bad_src.get_data(as_text=True))

        token = self._get_csrf("/fees/notifications/send")
        late_vol_due = self.client.post(
            "/fees/notifications/send",
            data={
                "csrf_token": token,
                "source_type": "VOLUNTARY",
                "fee_type_id": str(fund_vnn_id),
                "target_scope": "ALL",
                "due_date": (fund_vnn_end + timedelta(days=5)).isoformat(),
                "title": "Thông báo quỹ quá ngày kết thúc",
                "bank_info": "STK 190388889999",
            },
            follow_redirects=True,
        )
        self.assertIn("không được sau ngày kết thúc của đợt đóng góp", late_vol_due.get_data(as_text=True))

        # 6. Tạo mới Đóng góp tự nguyện hợp lệ -> tự động gửi thông báo riêng tới cư dân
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
            hh_12a05 = Household.query.filter_by(household_code="HK012A05").first()
            ft_vol = FeeType.query.filter_by(name="Quỹ Ủng hộ Trung thu 2026").first()
            self.assertIsNotNone(ft_vol)
            ft_vol_id = ft_vol.id
            notif_vol = Notification.query.filter_by(
                household_id=hh_12a05.id, fee_type_id=ft_vol_id
            ).first()
            self.assertIsNotNone(notif_vol)
            notif_vol_id = notif_vol.id

            notif_mand = Notification.query.filter_by(
                household_id=hh_12a05.id, billing_period_id=p_nov_id
            ).first()
            notif_mand_id = notif_mand.id if notif_mand else None

        # 7. Cư dân mở chi tiết thông báo -> bấm nút dẫn trực tiếp tới trang đóng góp / thanh toán đúng kỳ
        token = self._get_csrf("/dashboard")
        self.client.post("/auth/logout", data={"csrf_token": token})
        self._login("cudan_12a05")

        det_vol = self.client.get(f"/payments/notifications/{notif_vol_id}")
        self.assertEqual(det_vol.status_code, 200)
        self.assertIn(f"fee_type_id={ft_vol_id}", det_vol.get_data(as_text=True))

        vol_direct = self.client.get(f"/payments/voluntary?fee_type_id={ft_vol_id}")
        self.assertEqual(vol_direct.status_code, 200)
        self.assertIn("Quỹ Ủng hộ Trung thu 2026", vol_direct.get_data(as_text=True))

        if notif_mand_id:
            det_mand = self.client.get(f"/payments/notifications/{notif_mand_id}")
            self.assertEqual(det_mand.status_code, 200)
            self.assertIn(f"period_id={p_nov_id}", det_mand.get_data(as_text=True))
            pay_period = self.client.get(f"/payments/mandatory?period_id={p_nov_id}")
            self.assertEqual(pay_period.status_code, 200)

        # 8. Quay lại BQT kiểm thử nâng cấp UX: giữ dữ liệu modal khi lỗi, chốt kỳ + phát hành TB 1 bước,
        # nhắc nợ nhanh tại trang Lập kỳ/Danh mục, lọc & phân trang nhật ký thông báo
        token = self._get_csrf("/dashboard")
        self.client.post("/auth/logout", data={"csrf_token": token})
        self._login("bqt_admin")

        # 8a. BUG-ADM-08: Nhập sai khi tạo quỹ -> giữ dữ liệu đã nhập & tự mở lại modal kèm lỗi inline
        token = self._get_csrf("/fees/categories")
        bad_create = self.client.post(
            "/fees/categories/create",
            data={
                "csrf_token": token,
                "fee_group": "VOLUNTARY",
                "name": "Quỹ Giữ Dữ Liệu Form",
                "suggested_amount": "500",
                "start_date": today.isoformat(),
                "end_date": end_d,
                "description": "Mô tả phải được giữ nguyên",
            },
            follow_redirects=True,
        )
        bad_create_html = bad_create.get_data(as_text=True)
        self.assertIn("bsModal.show()", bad_create_html)
        self.assertIn("Quỹ Giữ Dữ Liệu Form", bad_create_html)
        self.assertIn("Mô tả phải được giữ nguyên", bad_create_html)
        self.assertIn("is-invalid", bad_create_html)

        # 8b. BUG-ADM-08: Nhập sai đơn giá khi sửa Phí dịch vụ -> giữ dữ liệu & mở lại đúng modal sửa
        with self.app.app_context():
            dv_fee = FeeType.query.filter_by(code="PHI_DV_CC").first()
            dv_id = dv_fee.id
        token = self._get_csrf("/fees/categories")
        bad_edit = self.client.post(
            f"/fees/categories/{dv_id}/update",
            data={
                "csrf_token": token,
                "name": "Phí dịch vụ chung cư",
                "unit_price": "99999",
                "end_date": "2027-12-31",
                "status": "OPEN",
                "description": "Ghi chú sửa thử",
            },
            follow_redirects=True,
        )
        bad_edit_html = bad_edit.get_data(as_text=True)
        self.assertIn(f"modalEditFee{dv_id}", bad_edit_html)
        self.assertIn("bsModal.show()", bad_edit_html)
        self.assertIn("2.500 đến 16.500", bad_edit_html)
        self.assertIn("Ghi chú sửa thử", bad_edit_html)

        # 8c. PROP-02 + PROP-03: Trang Lập kỳ hiển thị trạng thái quá hạn kỳ 11/2026 & hỗ trợ Chốt + Gửi TB 1 bước
        bp_get = self.client.get("/fees/billing-periods")
        self.assertEqual(bp_get.status_code, 200)
        bp_html = bp_get.get_data(as_text=True)
        self._assert_no_uc_labels(bp_html, "/fees/billing-periods")
        self.assertIn("Quá hạn", bp_html)

        token = self._get_csrf("/fees/billing-periods")
        commit_auto = self.client.post(
            "/fees/billing-periods/commit",
            data={
                "csrf_token": token,
                "month": "12",
                "year": "2026",
                "due_date": "2026-12-25",
                "fee_ids": [str(x) for x in mand_ids],
                "auto_notify": "1",
                "notif_note": "Cú pháp CK: [Căn hộ] TTP 122026",
            },
            follow_redirects=True,
        )
        commit_auto_html = commit_auto.get_data(as_text=True)
        self.assertEqual(commit_auto.status_code, 200)
        self.assertIn("đã tự động phát hành thông báo thu phí", commit_auto_html)
        self.assertIn("In / Lưu Phiếu báo phí PDF", commit_auto_html)

        with self.app.app_context():
            p12 = BillingPeriod.query.filter_by(period_code="2026-12").first()
            self.assertIsNotNone(p12)
            p12_notifs = Notification.query.filter_by(billing_period_id=p12.id).all()
            self.assertGreater(len(p12_notifs), 0)
            p12_batch = p12_notifs[0].batch_code
            p12_id = p12.id

        # 8d. BUG-ADM-04: In phiếu lọc theo batch_code + period_id & lọc nhật ký thông báo
        print_res = self.client.get(f"/fees/notifications/print/{p12_batch}?period_id={p12_id}")
        self.assertEqual(print_res.status_code, 200)
        self.assertIn("PHIẾU BÁO PHÍ", print_res.get_data(as_text=True))

        filter_notif = self.client.get("/fees/notifications/send?notif_type=VOLUNTARY&q=Trung+thu&page=1")
        self.assertEqual(filter_notif.status_code, 200)
        filter_html = filter_notif.get_data(as_text=True)
        self._assert_no_uc_labels(filter_html, "/fees/notifications/send")
        self.assertIn("Quỹ Ủng hộ Trung thu 2026", filter_html)

        # 8e. Gửi thông báo bị lỗi phải giữ nguyên tiêu đề & ghi chú đã soạn; chống Open Redirect ở next_url
        token = self._get_csrf("/fees/notifications/send")
        bad_notif = self.client.post(
            "/fees/notifications/send",
            data={
                "csrf_token": token,
                "source_type": "MANDATORY",
                "billing_period_id": str(p12_id),
                "target_scope": "ALL",
                "due_date": today.isoformat(),
                "title": "Tiêu đề phải được giữ lại",
                "bank_info": "STK 190388889999",
                "note": "Ghi chú hướng dẫn giữ nguyên",
                "next_url": "https://evil.example.com/phish",
            },
            follow_redirects=True,
        )
        bad_notif_html = bad_notif.get_data(as_text=True)
        self.assertIn("Tiêu đề phải được giữ lại", bad_notif_html)
        self.assertIn("Ghi chú hướng dẫn giữ nguyên", bad_notif_html)
        self.assertIn("Hạn nộp thông báo phải lớn hơn ngày hiện tại", bad_notif_html)

    def test_08_qa_audit_fixes(self):
        """Kiểm thử hồi quy toàn bộ các lỗi Critical/High/Medium đã khắc phục trong đợt rà soát QA."""
        from app.utils import today_vn

        self._login("bqt_admin")
        today = today_vn()

        # 1. Chặn nhập Tầng không có số (không tự fallback về Tầng 2) và tên chủ hộ chứa số/ký tự đặc biệt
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
        bad_head_name = self.client.post(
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
        self.assertIn("chỉ được chứa chữ cái", bad_head_name.get_data(as_text=True))

        # 2. Cho phép tái sử dụng email của tài khoản đã vô hiệu hóa (long.dt0802@gmail.com) khi cập nhật hộ
        with self.app.app_context():
            hh_0602 = Household.query.filter_by(household_code="HK00602").first()
            hh_0602_id = hh_0602.id
            hh_12a05 = Household.query.filter_by(household_code="HK012A05").first()
            hh_12a05_id = hh_12a05.id
            vacant_apt = Apartment.query.filter_by(apartment_number="12A06").first()
            vacant_apt_id = vacant_apt.id

        token = self._get_csrf("/residents/households")
        reuse_email = self.client.post(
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
        self.assertIn("Đã cập nhật hồ sơ hộ gia đình HK00602 thành công", reuse_email.get_data(as_text=True))

        # 3. Chặn ghi nhận Hộ chuyển đi với ngày trước ngày chuyển đến
        token = self._get_csrf("/residents/households")
        bad_moveout = self.client.post(
            f"/residents/households/{hh_0602_id}/change",
            data={
                "csrf_token": token,
                "change_type": "MOVE_OUT",
                "change_date": "2020-01-01",
                "destination_address": "Cầu Giấy, Hà Nội",
                "reason": "Chuyển công tác",
                "force_confirm": "1",
            },
            follow_redirects=True,
        )
        self.assertIn("Ngày chuyển đi không được nhỏ hơn Ngày chuyển đến", bad_moveout.get_data(as_text=True))

        # 4. Thêm thành viên 16 tuổi có CCCD và dân tộc Tày -> kiểm tra giữ nguyên dân tộc khi sửa & chặn làm Chủ hộ khi tách hộ
        dob_16 = (today - timedelta(days=365 * 16 + 30)).isoformat()
        token = self._get_csrf("/residents/members")
        add_m = self.client.post(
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
        self.assertIn("Đã thêm nhân khẩu Nguyễn Thanh Tùng", add_m.get_data(as_text=True))
        with self.app.app_context():
            minor_res = Resident.query.filter_by(cccd="001210009988").first()
            self.assertIsNotNone(minor_res)
            self.assertEqual(minor_res.ethnicity, "Tày")
            minor_id = minor_res.id

        # Kiểm tra trang members hiển thị input dân tộc cho nhân khẩu này & cập nhật giữ nguyên dân tộc
        mem_html = self.client.get(f"/residents/members?household_id={hh_12a05_id}").get_data(as_text=True)
        self.assertIn('name="ethnicity"', mem_html)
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

        # Chặn tách hộ khi Chủ hộ mới < 18 tuổi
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
                "reason": "Tách hộ thử nghiệm dưới 18 tuổi",
            },
            follow_redirects=True,
        )
        self.assertIn("phải từ đủ 18 tuổi trở lên", bad_split.get_data(as_text=True))

        # 5. Kiểm tra thu trực tiếp phí bắt buộc với số tiền không hợp lệ trả thông báo tiếng Việt rõ ràng
        with self.app.app_context():
            inv_12a05 = Invoice.query.filter_by(household_id=hh_12a05_id).first()
            inv_id = inv_12a05.id
        token = self._get_csrf("/payments/reconcile/mandatory")
        bad_amt = self.client.post(
            "/payments/reconcile/mandatory",
            data={
                "csrf_token": token,
                "invoice_id": str(inv_id),
                "amount": "abc",
                "payment_method": "CASH",
                "payment_date": today.isoformat(),
            },
            follow_redirects=True,
        )
        self.assertIn("số nguyên dương hợp lệ", bad_amt.get_data(as_text=True))
        self.assertNotIn("invalid literal", bad_amt.get_data(as_text=True))

        # 6. Kiểm tra báo cáo mandatory-stats chặn định dạng kỳ không hợp lệ
        bad_rep = self.client.get("/reports/mandatory-stats?from_period=abc&to_period=2026-12")
        self.assertEqual(bad_rep.status_code, 200)
        self.assertIn("không đúng định dạng hợp lệ", bad_rep.get_data(as_text=True))

        # 7. Kiểm tra trang obligations của Cư dân dẫn đúng period_id khi bấm Thanh toán ngay
        token = self._get_csrf("/dashboard")
        self.client.post("/auth/logout", data={"csrf_token": token})
        self._login("cudan_12a05")
        obl_html = self.client.get("/payments/obligations").get_data(as_text=True)
        self.assertIn("period_id=", obl_html)

        # 8. Kiểm tra nút Nhắc nợ (billing_periods) & Gửi nhắc (categories) không bị vỡ dấu ngoặc onclick và gửi được tới cư dân
        token = self._get_csrf("/dashboard")
        self.client.post("/auth/logout", data={"csrf_token": token})
        self._login("bqt_admin")

        bp_html = self.client.get("/fees/billing-periods").get_data(as_text=True)
        self.assertIn('onclick="openQuickPeriodNotifFromBtn(this)"', bp_html)
        self.assertNotIn('onclick="openQuickPeriodNotif(', bp_html)

        cat_html = self.client.get("/fees/categories").get_data(as_text=True)
        self.assertIn('onclick="openQuickVolNotifFromBtn(this)"', cat_html)
        self.assertNotIn('onclick="openQuickVolNotif(', cat_html)

        with self.app.app_context():
            p_nov = BillingPeriod.query.filter_by(period_code="2026-11").first()
            p_nov_id = p_nov.id

        token = self._get_csrf("/fees/billing-periods")
        remind_res = self.client.post(
            "/fees/notifications/send",
            data={
                "csrf_token": token,
                "source_type": "MANDATORY",
                "billing_period_id": str(p_nov_id),
                "next_url": "/fees/billing-periods",
                "target_scope": "DEBT_ONLY",
                "due_date": (today + timedelta(days=5)).isoformat(),
                "title": "Thông báo nhắc nộp phí quá hạn kỳ 11/2026",
                "bank_info": "STK: 190388889999 - Techcombank",
                "note": "Đề nghị quý hộ hoàn thành sớm.",
            },
            follow_redirects=True,
        )
        self.assertEqual(remind_res.status_code, 200)
        self.assertIn("Đã phát hành thông báo khoản thu thành công", remind_res.get_data(as_text=True))

        # Đăng nhập cư dân 12A05 (đang nợ kỳ 11/2026) -> phải nhận được thông báo nhắc nợ mới
        token = self._get_csrf("/dashboard")
        self.client.post("/auth/logout", data={"csrf_token": token})
        self._login("cudan_12a05")
        notif_html = self.client.get("/payments/notifications").get_data(as_text=True)
        self.assertIn("Thông báo nhắc nộp phí quá hạn kỳ 11/2026", notif_html)


if __name__ == "__main__":
    unittest.main()
