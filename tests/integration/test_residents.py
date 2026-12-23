"""Kiểm thử tích hợp phân hệ Hộ gia đình, Căn hộ & Nhân khẩu (UC05–UC11)."""

from datetime import date, timedelta
import unittest

from app.models import (
    APT_OCCUPIED,
    APT_VACANT,
    Apartment,
    HOUSEHOLD_ACTIVE,
    Household,
    RESIDENCE_MOVED_OUT,
    RESIDENCE_TEMPORARY_RESIDENCE,
    Resident,
    TEMP_STATUS_ACTIVE,
    TemporaryResidence,
    User,
    db,
)
from app.utils import today_vn
from tests.base import BlueMoonTestCase


class ResidentsIntegrationTest(BlueMoonTestCase):
    """Kiểm thử quản lý căn hộ trống, hộ gia đình, biến động, nhân khẩu, tạm trú/vắng và tra cứu (UC05–UC11)."""

    def test_01_bqt_pages_export_and_uc11_resident_isolation(self):
        """Mở 4 trang BQT sạch UCxx, xuất Excel nhân khẩu hợp lệ, UC11 chỉ đọc & Cư dân bị 403 trang BQT."""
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

        xlsx = self.client.get("/residents/export?mode=resident")
        self.assertEqual(xlsx.status_code, 200)
        self.assertTrue(xlsx.data.startswith(b"PK"))

        self._logout()
        self._login("cudan_12a05")
        my_hh = self.client.get("/residents/my-household")
        self.assertEqual(my_hh.status_code, 200)
        html = my_hh.get_data(as_text=True)
        self.assertIn("HK012A05", html)
        self._assert_no_uc_labels(html, "/residents/my-household")
        self.assertEqual(self.client.get("/residents/households").status_code, 403)
        self.assertEqual(self.client.get("/residents/members").status_code, 403)

    def test_household_group_borders_on_resident_lists(self):
        self._login("bqt_admin")
        for url in ("/residents/members", "/residents/search?mode=resident"):
            response = self.client.get(url)
            self.assertEqual(response.status_code, 200)
            html = response.get_data(as_text=True)
            self.assertIn("bm-household-group-start", html)
            self.assertIn("bm-household-group-end", html)

    def test_02_uc05_vacant_apartment_and_assign_household_later(self):
        """UC05: Tạo căn hộ trống VACANT, lọc VACANT, cập nhật diện tích/loại và gán hộ gia đình sau."""
        self._login("bqt_admin")
        today = today_vn()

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

        vac_page = self.client.get("/residents/households?status=VACANT")
        vac_html = vac_page.get_data(as_text=True)
        self.assertEqual(vac_page.status_code, 200)
        self.assertIn("1801", vac_html)
        self.assertIn("Thêm hộ vào căn", vac_html)
        self.assertNotIn("HK012A05", vac_html)

        token = self._get_csrf("/residents/households")
        upd_apt = self.client.post(
            f"/residents/apartments/{apt_id}/update",
            data={
                "csrf_token": token,
                "floor": "Tầng 18",
                "area_sqm": "95,0",
                "apartment_type": "PENTHOUSE",
                "notes": "Căn góc Đông Nam",
            },
            follow_redirects=True,
        )
        self.assertIn("Đã cập nhật thông tin căn hộ 1801", upd_apt.get_data(as_text=True))

        token = self._get_csrf("/residents/households")
        assign = self.client.post(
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
        self.assertIn("Đã thêm mới hộ gia đình HK01801", assign.get_data(as_text=True))
        with self.app.app_context():
            apt = db.session.get(Apartment, apt_id)
            self.assertEqual(apt.status, APT_OCCUPIED)
            self.assertEqual(apt.active_household.household_code, "HK01801")

    def test_03_uc06_uc07_uc08_household_changes_and_member_rules(self):
        """UC06–UC08: Trẻ < 14 không cần CCCD, >= 14 bắt buộc CCCD, cấm giảm Chủ hộ, kiểm tra MOVE_OUT/SPLIT/CHANGE_HEAD."""
        self._login("bqt_admin")
        today = today_vn()

        with self.app.app_context():
            hh_12a05 = Household.query.filter_by(household_code="HK012A05").first()
            hh_0602 = Household.query.filter_by(household_code="HK00602").first()
            vacant_apt = Apartment.query.filter_by(apartment_number="12A06").first()
            head_12a05 = hh_12a05.head_resident
            adult_non_head = next(
                r for r in hh_12a05.residents if not r.is_head and r.cccd and r.residence_status == "PERMANENT"
            )
            hh_12a05_id = hh_12a05.id
            hh_0602_id = hh_0602.id
            vacant_apt_id = vacant_apt.id
            head_12a05_id = head_12a05.id
            adult_nh_id = adult_non_head.id

        # 1. Trẻ < 14 tuổi được để trống CCCD
        dob_child = (today - timedelta(days=365 * 6)).isoformat()
        token = self._get_csrf("/residents/members")
        add_child = self.client.post(
            "/residents/members/create",
            data={
                "csrf_token": token,
                "household_id": str(hh_12a05_id),
                "full_name": "Nguyễn Bé An",
                "date_of_birth": dob_child,
                "gender": "FEMALE",
                "cccd": "",
                "relationship_to_head": "Con",
            },
            follow_redirects=True,
        )
        self.assertIn("Đã thêm nhân khẩu Nguyễn Bé An", add_child.get_data(as_text=True))

        # 2. Người >= 14 tuổi thiếu CCCD bị chặn
        dob_16 = (today - timedelta(days=365 * 16 + 30)).isoformat()
        token = self._get_csrf("/residents/members")
        add_no_cccd = self.client.post(
            "/residents/members/create",
            data={
                "csrf_token": token,
                "household_id": str(hh_12a05_id),
                "full_name": "Nguyễn Thiếu CCCD",
                "date_of_birth": dob_16,
                "gender": "MALE",
                "cccd": "",
                "relationship_to_head": "Con",
            },
            follow_redirects=True,
        )
        self.assertIn("bắt buộc phải có Số CCCD", add_no_cccd.get_data(as_text=True))

        # 3. Thêm nhân khẩu 16 tuổi có CCCD -> chặn làm Chủ hộ khi tách hộ (SPLIT)
        token = self._get_csrf("/residents/members")
        self.client.post(
            "/residents/members/create",
            data={
                "csrf_token": token,
                "household_id": str(hh_12a05_id),
                "full_name": "Nguyễn Minh Quân",
                "date_of_birth": dob_16,
                "gender": "MALE",
                "cccd": "001210008877",
                "relationship_to_head": "Con",
            },
            follow_redirects=True,
        )
        with self.app.app_context():
            minor_id = Resident.query.filter_by(cccd="001210008877").first().id

        # 4. Cấm giảm trực tiếp Chủ hộ (UC08)
        token = self._get_csrf("/residents/members")
        del_head = self.client.post(
            f"/residents/members/{head_12a05_id}/change",
            data={
                "csrf_token": token,
                "change_type": "MOVE_OUT",
                "change_date": today.isoformat(),
                "reason": "Thử giảm trực tiếp chủ hộ",
            },
            follow_redirects=True,
        )
        self.assertIn("Chủ hộ", del_head.get_data(as_text=True))

        # 5. Chặn ngày chuyển đi < ngày chuyển đến (MOVE_OUT)
        token = self._get_csrf("/residents/households")
        bad_mo = self.client.post(
            f"/residents/households/{hh_0602_id}/change",
            data={
                "csrf_token": token,
                "change_type": "MOVE_OUT",
                "change_date": "2020-01-01",
                "destination_address": "Cầu Giấy",
                "reason": "Chuyển công tác",
                "force_confirm": "1",
            },
            follow_redirects=True,
        )
        self.assertIn("Ngày chuyển đi không được nhỏ hơn Ngày chuyển đến", bad_mo.get_data(as_text=True))

        # 6. Chặn tách hộ khi Chủ hộ mới < 18 tuổi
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

        # 7. Đổi chủ hộ hợp lệ (CHANGE_HEAD)
        token = self._get_csrf("/residents/households")
        chg_head = self.client.post(
            f"/residents/households/{hh_12a05_id}/change",
            data={
                "csrf_token": token,
                "change_type": "CHANGE_HEAD",
                "change_date": today.isoformat(),
                "new_head_id": str(adult_nh_id),
                "old_head_relation": "Chồng",
                "reason": "Đổi chủ hộ theo thống nhất gia đình",
            },
            follow_redirects=True,
        )
        self.assertEqual(chg_head.status_code, 200)
        with self.app.app_context():
            self.assertTrue(db.session.get(Resident, adult_nh_id).is_head)
            self.assertFalse(db.session.get(Resident, head_12a05_id).is_head)

    def test_04_uc09_uc10_temporary_lifecycle_and_multicriteria_search(self):
        """UC09 & UC10: Tạm trú/tạm vắng (quá khứ, gia hạn, kết thúc, tái sử dụng, lazy-sync) & tra cứu đa tiêu chí."""
        self._login("bqt_admin")
        today = date.today()
        tomorrow = today + timedelta(days=1)
        next_week = today + timedelta(days=7)
        yesterday = today - timedelta(days=1)

        with self.app.app_context():
            hh_12a05_id = Household.query.filter_by(household_code="HK012A05").first().id
            bqt_id = User.query.filter_by(username="bqt_admin").first().id
            nam = Resident.query.filter_by(cccd="001095008812").first()
            nam_id = nam.id
            nam_rec_id = (
                TemporaryResidence.query.filter_by(resident_id=nam_id, status=TEMP_STATUS_ACTIVE)
                .first()
                .id
            )

        # 1. Chặn tạo hồ sơ ngày kết thúc quá khứ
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

        # 2. Đăng ký tạm trú trẻ < 14 tuổi không cần CCCD & kiểm tra UC10 tra cứu
        token = self._get_csrf("/residents/temporary")
        self.client.post(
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
        search_hh = self.client.get("/residents/search?mode=household&residence_status=TEMPORARY_RESIDENCE")
        self.assertIn("HK012A05", search_hh.get_data(as_text=True))
        self.assertNotIn("HK00802", search_hh.get_data(as_text=True))

        search_chg = self.client.get(
            f"/residents/search?mode=resident&change_from={today.isoformat()}&change_to={today.isoformat()}"
        )
        self.assertIn("Bé Minh Anh", search_chg.get_data(as_text=True))

        # 3. Gia hạn (> hạn cũ), kết thúc & tái đăng ký không nhân bản Resident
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

        token = self._get_csrf("/residents/temporary")
        self.client.post(
            f"/residents/temporary/{nam_rec_id}/end",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        with self.app.app_context():
            nam_after = db.session.get(Resident, nam_id)
            self.assertEqual(nam_after.residence_status, RESIDENCE_MOVED_OUT)
            self.assertEqual(nam_after.updated_by, bqt_id)

        token = self._get_csrf("/residents/temporary")
        self.client.post(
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
                "permanent_address_or_destination": "Hà Đông",
            },
            follow_redirects=True,
        )
        with self.app.app_context():
            rows = Resident.query.filter_by(cccd="001095008812").all()
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0].residence_status, RESIDENCE_TEMPORARY_RESIDENCE)
            rec = TemporaryResidence.query.filter_by(resident_id=nam_id, status=TEMP_STATUS_ACTIVE).first()
            rec.start_date = today - timedelta(days=10)
            rec.end_date = yesterday
            db.session.commit()

        # 4. Lazy-sync khi vào Dashboard BQT
        self.client.get("/dashboard")
        with self.app.app_context():
            self.assertEqual(db.session.get(Resident, nam_id).residence_status, RESIDENCE_MOVED_OUT)


if __name__ == "__main__":
    unittest.main()
