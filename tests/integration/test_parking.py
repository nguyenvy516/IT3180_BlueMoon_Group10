"""Kiểm thử tích hợp phân hệ Phương tiện gửi xe (UC23–UC24)."""

import unittest

from app.models import (
    FEE_GROUP_MANDATORY,
    FEE_SUBTYPE_PARKING_CAR,
    FEE_SUBTYPE_PARKING_MOTORBIKE,
    FeeType,
    Household,
    Invoice,
    VEHICLE_ACTIVE,
    VEHICLE_INACTIVE,
    VEHICLE_TYPE_CAR,
    VEHICLE_TYPE_MOTORBIKE,
    Vehicle,
    db,
)
from tests.base import BlueMoonTestCase


class ParkingIntegrationTest(BlueMoonTestCase):
    """Kiểm thử phân quyền, CRUD phương tiện (UC23), cập nhật nhanh đơn giá và tra cứu Cư dân (UC24)."""

    def test_01_rbac_two_way_enforcement(self):
        """Phân quyền 2 chiều: Cư dân bị chặn 403 trên route BQT; BQT bị chặn 403 trên /parking/my-vehicles."""
        self._login("cudan_12a05")
        self.assertEqual(self.client.get("/parking/vehicles").status_code, 403)

        token = self._get_csrf("/parking/my-vehicles")
        with self.app.app_context():
            veh = Vehicle.query.filter_by(status=VEHICLE_ACTIVE).first()
            veh_id = veh.id
            hh_id = veh.household_id

        self.assertEqual(
            self.client.post(
                "/parking/vehicles/create",
                data={
                    "csrf_token": token,
                    "household_id": str(hh_id),
                    "vehicle_type": VEHICLE_TYPE_MOTORBIKE,
                    "license_plate": "29X1-999.99",
                },
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/parking/vehicles/{veh_id}/update",
                data={
                    "csrf_token": token,
                    "vehicle_type": VEHICLE_TYPE_MOTORBIKE,
                    "license_plate": "29X1-888.88",
                },
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                f"/parking/vehicles/{veh_id}/cancel",
                data={"csrf_token": token},
            ).status_code,
            403,
        )
        self.assertEqual(
            self.client.post(
                "/parking/rates/update",
                data={
                    "csrf_token": token,
                    "motorbike_rate": "80000",
                    "car_rate": "1300000",
                },
            ).status_code,
            403,
        )

        self._logout()
        self._login("bqt_admin")
        self.assertEqual(self.client.get("/parking/my-vehicles").status_code, 403)

    def test_02_uc23_crud_filter_soft_delete_and_plate_reuse(self):
        """UC23: Thêm/sửa/lọc phương tiện, chống trùng ACTIVE, soft-delete INACTIVE & tái sử dụng biển số."""
        self._login("bqt_admin")
        page = self.client.get("/parking/vehicles")
        self.assertEqual(page.status_code, 200)
        self._assert_no_uc_labels(page.get_data(as_text=True), "/parking/vehicles")

        with self.app.app_context():
            hh_12a05 = Household.query.filter_by(household_code="HK012A05").first()
            hh_0601 = Household.query.filter_by(household_code="HK00601").first()
            hh_12a05_id = hh_12a05.id
            hh_0601_id = hh_0601.id

        # 1. Thêm mới xe máy hợp lệ (nhập thường -> chuẩn hóa in hoa)
        token = self._get_csrf("/parking/vehicles")
        res_add = self.client.post(
            "/parking/vehicles/create",
            data={
                "csrf_token": token,
                "household_id": str(hh_12a05_id),
                "vehicle_type": VEHICLE_TYPE_MOTORBIKE,
                "license_plate": "29k1-777.88",
                "registered_date": "2026-12-01",
                "notes": "Honda Vision Đỏ",
            },
            follow_redirects=True,
        )
        self.assertEqual(res_add.status_code, 200)
        self.assertIn("29K1-777.88", res_add.get_data(as_text=True))

        with self.app.app_context():
            veh = Vehicle.query.filter_by(license_plate="29K1-777.88").first()
            self.assertIsNotNone(veh)
            self.assertEqual(veh.status, VEHICLE_ACTIVE)
            veh_id = veh.id

        # 2. Chặn trùng biển số ACTIVE không phân biệt hoa/thường
        token = self._get_csrf("/parking/vehicles")
        res_dup = self.client.post(
            "/parking/vehicles/create",
            data={
                "csrf_token": token,
                "household_id": str(hh_0601_id),
                "vehicle_type": VEHICLE_TYPE_MOTORBIKE,
                "license_plate": "29k1-777.88",
            },
            follow_redirects=True,
        )
        self.assertIn("đã được đăng ký đang hoạt động", res_dup.get_data(as_text=True))

        # 3. Chỉnh sửa loại xe, biển số, ghi chú cho xe ACTIVE
        token = self._get_csrf("/parking/vehicles")
        res_upd = self.client.post(
            f"/parking/vehicles/{veh_id}/update",
            data={
                "csrf_token": token,
                "vehicle_type": VEHICLE_TYPE_CAR,
                "license_plate": "30k-777.88",
                "notes": "Đổi sang ô tô Mazda CX-5",
            },
            follow_redirects=True,
        )
        self.assertEqual(res_upd.status_code, 200)
        with self.app.app_context():
            veh = db.session.get(Vehicle, veh_id)
            self.assertEqual(veh.vehicle_type, VEHICLE_TYPE_CAR)
            self.assertEqual(veh.license_plate, "30K-777.88")
            self.assertEqual(veh.notes, "Đổi sang ô tô Mazda CX-5")

        # 4. Lọc kết hợp theo hộ gia đình, loại xe, trạng thái và từ khóa
        flt = self.client.get(
            f"/parking/vehicles?household_id={hh_12a05_id}&vehicle_type=CAR&status=ACTIVE&q=30K-777.88"
        )
        flt_html = flt.get_data(as_text=True)
        self.assertEqual(flt.status_code, 200)
        self.assertIn("30K-777.88", flt_html)

        # 5. Hủy gửi -> soft-delete sang INACTIVE + gán cancelled_date
        token = self._get_csrf("/parking/vehicles")
        res_cancel = self.client.post(
            f"/parking/vehicles/{veh_id}/cancel",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        self.assertEqual(res_cancel.status_code, 200)
        with self.app.app_context():
            veh = db.session.get(Vehicle, veh_id)
            self.assertEqual(veh.status, VEHICLE_INACTIVE)
            self.assertIsNotNone(veh.cancelled_date)

        # 6. Chặn chỉnh sửa xe đã INACTIVE
        token = self._get_csrf("/parking/vehicles")
        res_edit_inactive = self.client.post(
            f"/parking/vehicles/{veh_id}/update",
            data={
                "csrf_token": token,
                "vehicle_type": VEHICLE_TYPE_CAR,
                "license_plate": "30K-777.99",
                "notes": "Thử sửa xe đã hủy",
            },
            follow_redirects=True,
        )
        self.assertIn("không thể chỉnh sửa", res_edit_inactive.get_data(as_text=True))

        # 7. Cho phép đăng ký lại biển số đã INACTIVE cho hộ khác
        token = self._get_csrf("/parking/vehicles")
        res_reuse = self.client.post(
            "/parking/vehicles/create",
            data={
                "csrf_token": token,
                "household_id": str(hh_0601_id),
                "vehicle_type": VEHICLE_TYPE_CAR,
                "license_plate": "30K-777.88",
                "notes": "Chủ mới căn 0601 mua lại",
            },
            follow_redirects=True,
        )
        self.assertEqual(res_reuse.status_code, 200)
        with self.app.app_context():
            active_rows = Vehicle.query.filter_by(
                license_plate="30K-777.88", status=VEHICLE_ACTIVE
            ).all()
            self.assertEqual(len(active_rows), 1)
            self.assertEqual(active_rows[0].household_id, hh_0601_id)

    def test_03_quick_update_parking_rates_ssot_sync(self):
        """Cập nhật nhanh đơn giá gửi xe tại /parking/rates/update đồng bộ SSOT sang FeeType & chặn giá <= 0."""
        self._login("bqt_admin")
        token = self._get_csrf("/parking/vehicles")

        # Chặn đơn giá <= 0
        bad = self.client.post(
            "/parking/rates/update",
            data={"csrf_token": token, "motorbike_rate": "0", "car_rate": "1200000"},
            follow_redirects=True,
        )
        self.assertIn("số nguyên dương lớn hơn 0", bad.get_data(as_text=True))

        # Cập nhật hợp lệ
        token = self._get_csrf("/parking/vehicles")
        ok = self.client.post(
            "/parking/rates/update",
            data={"csrf_token": token, "motorbike_rate": "85000", "car_rate": "1350000"},
            follow_redirects=True,
        )
        self.assertIn("Đã cập nhật đơn giá gửi xe thành công", ok.get_data(as_text=True))
        with self.app.app_context():
            ft_mb = FeeType.query.filter_by(
                fee_group=FEE_GROUP_MANDATORY, mandatory_subtype=FEE_SUBTYPE_PARKING_MOTORBIKE
            ).first()
            ft_car = FeeType.query.filter_by(
                fee_group=FEE_GROUP_MANDATORY, mandatory_subtype=FEE_SUBTYPE_PARKING_CAR
            ).first()
            self.assertEqual(ft_mb.unit_price, 85000)
            self.assertEqual(ft_car.unit_price, 1350000)

    def test_04_uc24_resident_isolation_and_dynamic_estimate(self):
        """UC24: Cô lập tuyệt đối theo hộ đăng nhập & dự phí cập nhật động không lưu hóa đơn nháp."""
        with self.app.app_context():
            hh_12a05 = Household.query.filter_by(household_code="HK012A05").first()
            hh_0601 = Household.query.filter_by(household_code="HK00601").first()
            hh_0601_id = hh_0601.id
            other_plate = (
                Vehicle.query.filter_by(household_id=hh_0601.id, status=VEHICLE_ACTIVE)
                .first()
                .license_plate
            )
            own_active = Vehicle.query.filter_by(
                household_id=hh_12a05.id, status=VEHICLE_ACTIVE
            ).all()
            self.assertGreater(len(own_active), 0)
            inv_count_before = Invoice.query.count()
            cancel_veh_id = own_active[0].id

        # Cư dân 12A05 truy cập với ?household_id= của hộ khác -> vẫn chỉ thấy xe hộ mình
        self._login("cudan_12a05")
        resp = self.client.get(f"/parking/my-vehicles?household_id={hh_0601_id}")
        html = resp.get_data(as_text=True)
        self.assertEqual(resp.status_code, 200)
        self._assert_no_uc_labels(html, "/parking/my-vehicles")
        self.assertIn("HK012A05", html)
        self.assertNotIn(other_plate, html)

        # BQT đổi đơn giá và hủy 1 xe của hộ 12A05 -> dự phí UC24 tự cập nhật, không tăng Invoice
        self._logout()
        self._login("bqt_admin")
        token = self._get_csrf("/parking/vehicles")
        self.client.post(
            "/parking/rates/update",
            data={"csrf_token": token, "motorbike_rate": "100000", "car_rate": "1500000"},
            follow_redirects=True,
        )
        token = self._get_csrf("/parking/vehicles")
        self.client.post(
            f"/parking/vehicles/{cancel_veh_id}/cancel",
            data={"csrf_token": token},
            follow_redirects=True,
        )

        self._logout()
        self._login("cudan_12a05")
        resp2 = self.client.get("/parking/my-vehicles")
        html2 = resp2.get_data(as_text=True)
        self.assertEqual(resp2.status_code, 200)
        self.assertIn("100.000", html2)
        self.assertIn("1.500.000", html2)
        self.assertIn("text-decoration-line-through", html2)
        with self.app.app_context():
            self.assertEqual(Invoice.query.count(), inv_count_before)


if __name__ == "__main__":
    unittest.main()
