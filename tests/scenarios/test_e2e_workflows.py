"""Kịch bản kiểm thử liên chức năng đầu-cuối (End-to-End) BlueMoon v2.0."""

from datetime import timedelta
from io import BytesIO
import unittest

from openpyxl import load_workbook

from app.models import (
    APT_VACANT,
    Apartment,
    BillingPeriod,
    FEE_GROUP_MANDATORY,
    FEE_SUBTYPE_PARKING_MOTORBIKE,
    FeeType,
    Household,
    Invoice,
    InvoiceItem,
    PAYMENT_CONFIRMED,
    PAYMENT_PENDING,
    PAYMENT_REJECTED,
    Payment,
    VEHICLE_ACTIVE,
    VEHICLE_INACTIVE,
    VEHICLE_TYPE_MOTORBIKE,
    Vehicle,
    db,
)
from app.utils import today_vn
from tests.base import BlueMoonTestCase


class EndToEndWorkflowTest(BlueMoonTestCase):
    """5 kịch bản liên chức năng đầu-cuối bao phủ toàn bộ vòng đời dữ liệu BlueMoon v2.0."""

    def test_scenario_01_new_resident_full_lifecycle(self):
        """KB01: Tạo căn trống -> Gán hộ (UC05) -> Tự đăng ký (UC02) -> Đăng nhập -> SSOT (UC03) -> Đổi MK -> Đăng nhập lại."""
        self._login("bqt_admin")
        today = today_vn()

        # 1. Tạo căn hộ trống 2501
        token = self._get_csrf("/residents/households")
        self.client.post(
            "/residents/households/create",
            data={
                "csrf_token": token,
                "apartment_number": "2501",
                "floor": "Tầng 25",
                "area_sqm": "88,0",
                "apartment_type": "STANDARD",
                "vacant_only": "1",
            },
            follow_redirects=True,
        )

        # 2. Gán hộ HK02501 vào căn 2501
        token = self._get_csrf("/residents/households")
        self.client.post(
            "/residents/households/create",
            data={
                "csrf_token": token,
                "apartment_number": "2501",
                "floor": "Tầng 25",
                "area_sqm": "88,0",
                "apartment_type": "STANDARD",
                "household_code": "HK02501",
                "move_in_date": today.isoformat(),
                "contact_phone": "0988250100",
                "contact_email": "chuho2501@gmail.com",
                "head_full_name": "Lê Quang Huy",
                "head_cccd": "001090002501",
                "head_dob": "1990-05-15",
                "head_gender": "MALE",
                "head_hometown": "Hà Nội",
            },
            follow_redirects=True,
        )
        self._logout()

        # 3. Cư dân tự đăng ký tài khoản (UC02)
        token = self._get_csrf("/auth/register")
        reg = self.client.post(
            "/auth/register",
            data={
                "csrf_token": token,
                "apartment_number": "2501",
                "cccd": "001090002501",
                "phone": "0988250101",
                "email": "huy.2501@gmail.com",
                "username": "cudan_2501",
                "password": "Huy@2026",
                "confirm_password": "Huy@2026",
            },
            follow_redirects=True,
        )
        self.assertIn("Đăng ký và kích hoạt tài khoản thành công", reg.get_data(as_text=True))

        # 4. Đăng nhập & cập nhật hồ sơ kiểm tra đồng bộ SSOT
        login_res = self._login("cudan_2501", "Huy@2026")
        self.assertIn("Lê Quang Huy", login_res.get_data(as_text=True))

        token = self._get_csrf("/auth/profile")
        self.client.post(
            "/auth/profile",
            data={"csrf_token": token, "phone": "0988250199", "email": "huy.ssot2501@gmail.com"},
            follow_redirects=True,
        )
        with self.app.app_context():
            hh = Household.query.filter_by(household_code="HK02501").first()
            self.assertEqual(hh.contact_phone, "0988250199")
            self.assertEqual(hh.contact_email, "huy.ssot2501@gmail.com")

        # 5. Đổi mật khẩu -> Đăng xuất -> Đăng nhập bằng mật khẩu mới
        token = self._get_csrf("/auth/change-password")
        pw_res = self.client.post(
            "/auth/change-password",
            data={
                "csrf_token": token,
                "current_password": "Huy@2026",
                "new_password": "HuyNew@2026",
                "confirm_new_password": "HuyNew@2026",
            },
            follow_redirects=True,
        )
        self.assertIn("Đổi mật khẩu thành công", pw_res.get_data(as_text=True))
        self._logout()

        relogin = self._login("cudan_2501", "HuyNew@2026")
        self.assertIn("Lê Quang Huy", relogin.get_data(as_text=True))

    def test_scenario_02_combined_v2_financial_cycle(self):
        """KB02: Thêm xe (UC23) -> Import thu hộ (UC25) -> Chốt kỳ + TB (UC26) -> Khóa 409 -> Nộp VietQR -> Duyệt -> Biên lai -> Thống kê (UC27)."""
        self._login("bqt_admin")
        with self.app.app_context():
            hh_12a05 = Household.query.filter_by(household_code="HK012A05").first()
            hh_12a05_id = hh_12a05.id
            mand_ids = [
                str(f.id)
                for f in FeeType.query.filter_by(fee_group=FEE_GROUP_MANDATORY, status="OPEN").all()
            ]

        # 1. Thêm phương tiện mới cho căn 12A05
        token = self._get_csrf("/parking/vehicles")
        self.client.post(
            "/parking/vehicles/create",
            data={
                "csrf_token": token,
                "household_id": str(hh_12a05_id),
                "vehicle_type": VEHICLE_TYPE_MOTORBIKE,
                "license_plate": "29E2-555.66",
                "registered_date": "2026-12-01",
                "notes": "Xe E2E test",
            },
            follow_redirects=True,
        )

        # 2. Import thu hộ Điện/Nước/Internet kỳ 12/2026 từ mẫu Excel
        tpl_bytes = self.client.get("/utilities/bills/template-xlsx?period=2026-12").data
        wb = load_workbook(BytesIO(tpl_bytes))
        ws = wb.active
        ws.cell(row=4, column=4, value=480000)
        ws.cell(row=4, column=5, value=120000)
        ws.cell(row=4, column=6, value=250000)
        buf = BytesIO()
        wb.save(buf)
        buf.seek(0)
        token = self._get_csrf("/utilities/bills?period=2026-12")
        self.client.post(
            "/utilities/bills/import",
            data={"csrf_token": token, "period_code": "2026-12", "excel_file": (buf, "e2e_12.xlsx")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )

        # 3. Chốt kỳ hợp nhất 12/2026 kèm tự phát hành thông báo -> UC25 tự khóa HTTP 409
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
        token = self._get_csrf("/utilities/bills?period=2026-12")
        self.assertEqual(
            self.client.post(
                "/utilities/bills/save",
                data={"csrf_token": token, "period_code": "2026-12"},
            ).status_code,
            409,
        )
        self._logout()

        # 4. Cư dân 12A05 nộp phí kỳ 12/2026 qua VietQR
        self._login("cudan_12a05")
        with self.app.app_context():
            p12 = BillingPeriod.query.filter_by(period_code="2026-12").first()
            inv12 = Invoice.query.filter_by(billing_period_id=p12.id, household_id=hh_12a05_id).first()
            inv12_id = inv12.id
            inv12_amt = inv12.total_amount

        token = self._get_csrf("/payments/mandatory")
        self.client.post(
            "/payments/mandatory",
            data={
                "csrf_token": token,
                "invoice_ids": [str(inv12_id)],
                "payment_method": "VIETQR",
                "amount": str(inv12_amt),
                "bank_ref_code": "FTE2EV2122026",
                "transfer_time": "2026-12-10T09:00",
            },
            follow_redirects=True,
        )
        self._logout()

        # 5. BQT phê duyệt -> Biên lai -> Thống kê 3 nhóm & xuất Excel (UC27)
        self._login("bqt_admin")
        with self.app.app_context():
            pm_id = Payment.query.filter_by(bank_ref_code="FTE2EV2122026").first().id

        token = self._get_csrf("/payments/reconcile/mandatory")
        self.client.post(
            f"/payments/reconcile/mandatory/{pm_id}/approve",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        rc = self.client.get(f"/payments/receipt/{pm_id}")
        self.assertEqual(rc.status_code, 200)
        self.assertIn("ĐÃ XÁC NHẬN THU ĐỦ", rc.get_data(as_text=True))

        st = self.client.get("/reports/mandatory-stats?from_period=2026-12&to_period=2026-12")
        self.assertEqual(st.status_code, 200)
        self.assertIn("mandatoryDoughnutChart", st.get_data(as_text=True))

        ex = self.client.get("/reports/mandatory-stats/export?from_period=2026-12&to_period=2026-12")
        self.assertEqual(ex.status_code, 200)
        self.assertTrue(ex.data.startswith(b"PK"))

    def test_scenario_03_voluntary_fund_cycle_and_kpi_updates(self):
        """KB03: Tạo quỹ tự gửi TB -> Cư dân ủng hộ 2 lần -> BQT duyệt 1 & từ chối 1 -> KPI & Excel ma trận."""
        self._login("bqt_admin")
        today = today_vn()
        token = self._get_csrf("/fees/categories")
        self.client.post(
            "/fees/categories/create",
            data={
                "csrf_token": token,
                "fee_group": "VOLUNTARY",
                "name": "Quỹ Khuyến học E2E 2026",
                "suggested_amount": "200000",
                "start_date": today.isoformat(),
                "end_date": (today + timedelta(days=30)).isoformat(),
            },
            follow_redirects=True,
        )
        with self.app.app_context():
            ft_id = FeeType.query.filter_by(name="Quỹ Khuyến học E2E 2026").first().id
        self._logout()

        # Cư dân 1501 (không có giao dịch pending cũ) ủng hộ 2 lần
        self._login("cudan_1501")
        for idx, amt in enumerate(["200000", "300000"], start=1):
            token = self._get_csrf("/payments/voluntary")
            self.client.post(
                "/payments/voluntary",
                data={
                    "csrf_token": token,
                    "fee_type_id": str(ft_id),
                    "amount": amt,
                    "payment_method": "VIETQR",
                    "bank_ref_code": f"FTE2EVOL1501{idx}",
                    "transfer_time": f"2026-12-10T10:0{idx}",
                },
                follow_redirects=True,
            )

        dash_pending = self.client.get("/dashboard").get_data(as_text=True)
        self.assertIn("500.000", dash_pending)
        self._logout()

        # BQT duyệt giao dịch 1, từ chối giao dịch 2
        self._login("bqt_admin")
        with self.app.app_context():
            p1_id = Payment.query.filter_by(bank_ref_code="FTE2EVOL15011").first().id
            p2_id = Payment.query.filter_by(bank_ref_code="FTE2EVOL15012").first().id

        token = self._get_csrf("/payments/reconcile/voluntary")
        self.client.post(
            f"/payments/reconcile/voluntary/{p1_id}/approve",
            data={"csrf_token": token},
            follow_redirects=True,
        )
        token = self._get_csrf("/payments/reconcile/voluntary")
        self.client.post(
            f"/payments/reconcile/voluntary/{p2_id}/reject",
            data={"csrf_token": token, "rejection_reason": "Trùng lệnh chuyển khoản"},
            follow_redirects=True,
        )
        with self.app.app_context():
            self.assertEqual(db.session.get(Payment, p1_id).status, PAYMENT_CONFIRMED)
            self.assertEqual(db.session.get(Payment, p2_id).status, PAYMENT_REJECTED)

        ex_v = self.client.get("/reports/voluntary-stats/export")
        self.assertEqual(ex_v.status_code, 200)
        wb = load_workbook(BytesIO(ex_v.data))
        self.assertGreaterEqual(len(wb.sheetnames), 2)

    def test_scenario_04_parking_rate_change_preserves_independent_snapshots(self):
        """KB04: Đổi đơn giá xe máy -> Cư dân thấy ngay -> Chốt 12/2026 -> Đổi giá lần 2 -> Chốt 01/2027 -> Snapshot độc lập."""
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

        # Đổi lần 1: 80.000đ -> Chốt kỳ 12/2026
        token = self._get_csrf("/fees/categories")
        self.client.post(
            f"/fees/categories/{ft_mb_id}/update",
            data={
                "csrf_token": token,
                "name": "Phí gửi xe máy",
                "unit_price": "80000",
                "end_date": "2027-12-31",
                "status": "OPEN",
            },
            follow_redirects=True,
        )
        self._logout()
        self._login("cudan_12a05")
        self.assertIn("80.000", self.client.get("/parking/my-vehicles").get_data(as_text=True))
        self._logout()

        self._login("bqt_admin")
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

        # Đổi lần 2: 110.000đ -> Chốt kỳ 01/2027
        token = self._get_csrf("/fees/categories")
        self.client.post(
            f"/fees/categories/{ft_mb_id}/update",
            data={
                "csrf_token": token,
                "name": "Phí gửi xe máy",
                "unit_price": "110000",
                "end_date": "2027-12-31",
                "status": "OPEN",
            },
            follow_redirects=True,
        )
        token = self._get_csrf("/fees/billing-periods")
        self.client.post(
            "/fees/billing-periods/commit",
            data={
                "csrf_token": token,
                "month": "1",
                "year": "2027",
                "due_date": "2027-01-25",
                "fee_ids": mand_ids,
            },
            follow_redirects=True,
        )

        with self.app.app_context():
            p12 = BillingPeriod.query.filter_by(period_code="2026-12").first()
            p01 = BillingPeriod.query.filter_by(period_code="2027-01").first()
            snap_12 = {
                it.unit_price_snapshot
                for it in InvoiceItem.query.join(Invoice, InvoiceItem.invoice_id == Invoice.id)
                .filter(Invoice.billing_period_id == p12.id, InvoiceItem.fee_type_id == ft_mb_id)
                .all()
            }
            snap_01 = {
                it.unit_price_snapshot
                for it in InvoiceItem.query.join(Invoice, InvoiceItem.invoice_id == Invoice.id)
                .filter(Invoice.billing_period_id == p01.id, InvoiceItem.fee_type_id == ft_mb_id)
                .all()
            }
            self.assertEqual(snap_12, {80000})
            self.assertEqual(snap_01, {110000})

    def test_scenario_05_household_move_out_deactivates_vehicles_account_and_reuses_plate(self):
        """KB05: Hộ chuyển đi -> Căn về VACANT, Trigger hủy xe INACTIVE, khóa tài khoản cũ & tái dùng biển số."""
        self._login("bqt_admin")
        today = today_vn()
        with self.app.app_context():
            hh_1501 = Household.query.filter_by(household_code="HK01501").first()
            hh_0601 = Household.query.filter_by(household_code="HK00601").first()
            hh_1501_id = hh_1501.id
            hh_0601_id = hh_0601.id
            apt_1501_id = hh_1501.apartment_id
            active_vehs = Vehicle.query.filter_by(household_id=hh_1501_id, status=VEHICLE_ACTIVE).all()
            self.assertGreater(len(active_vehs), 0)
            reused_plate = active_vehs[0].license_plate

        token = self._get_csrf("/residents/households")
        self.client.post(
            f"/residents/households/{hh_1501_id}/change",
            data={
                "csrf_token": token,
                "change_type": "MOVE_OUT",
                "change_date": today.isoformat(),
                "destination_address": "Long Biên, Hà Nội",
                "reason": "Chuyển sang nhà mới",
                "force_confirm": "1",
            },
            follow_redirects=True,
        )

        with self.app.app_context():
            self.assertEqual(db.session.get(Apartment, apt_1501_id).status, APT_VACANT)
            still_active = Vehicle.query.filter_by(household_id=hh_1501_id, status=VEHICLE_ACTIVE).count()
            self.assertEqual(still_active, 0)
            inactive_cnt = Vehicle.query.filter_by(household_id=hh_1501_id, status=VEHICLE_INACTIVE).count()
            self.assertGreaterEqual(inactive_cnt, 1)

        # Đăng ký lại biển số đó cho hộ 0601
        token = self._get_csrf("/parking/vehicles")
        self.client.post(
            "/parking/vehicles/create",
            data={
                "csrf_token": token,
                "household_id": str(hh_0601_id),
                "vehicle_type": VEHICLE_TYPE_MOTORBIKE,
                "license_plate": reused_plate,
                "notes": "Tái sử dụng biển số sau khi hộ cũ chuyển đi",
            },
            follow_redirects=True,
        )
        with self.app.app_context():
            v_new = Vehicle.query.filter_by(license_plate=reused_plate, status=VEHICLE_ACTIVE).first()
            self.assertIsNotNone(v_new)
            self.assertEqual(v_new.household_id, hh_0601_id)

        # Tài khoản cư dân cũ bị khóa đăng nhập
        self._logout()
        bad_login = self._login("cudan_1501", "BlueMoon@2026")
        self.assertIn("hết hiệu lực", bad_login.get_data(as_text=True))


if __name__ == "__main__":
    unittest.main()
