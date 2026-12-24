"""Kiểm thử tích hợp phân hệ Thu hộ Điện – Nước – Internet (UC25)."""

from io import BytesIO
import unittest

from openpyxl import load_workbook

from app.models import (
    FEE_GROUP_MANDATORY,
    FeeType,
    HOUSEHOLD_ACTIVE,
    Household,
    UTILITY_ELECTRICITY,
    UTILITY_INTERNET,
    UTILITY_WATER,
    UtilityBill,
    db,
)
from tests.base import BlueMoonTestCase


class UtilitiesIntegrationTest(BlueMoonTestCase):
    """Kiểm thử tải mẫu Excel, lưu ma trận, Import All-or-Nothing và khóa tự động HTTP 409 (UC25)."""

    def test_01_download_template_xlsx(self):
        """Tải tệp Excel mẫu (/utilities/bills/template-xlsx) trả tệp .xlsx hợp lệ đủ 7 cột."""
        self._login("bqt_admin")
        page = self.client.get("/utilities/bills?period=2027-01")
        self.assertEqual(page.status_code, 200)
        self._assert_no_uc_labels(page.get_data(as_text=True), "/utilities/bills")

        resp = self.client.get("/utilities/bills/template-xlsx?period=2027-01")
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.data.startswith(b"PK"))

        wb = load_workbook(BytesIO(resp.data))
        ws = wb.active
        headers = [ws.cell(row=3, column=c).value for c in range(1, 8)]
        self.assertEqual(
            headers,
            [
                "Số căn hộ",
                "Mã hộ khẩu",
                "Chủ hộ",
                "Tiền điện (VNĐ)",
                "Tiền nước (VNĐ)",
                "Tiền Internet (VNĐ)",
                "Ghi chú",
            ],
        )

    def test_02_save_matrix_direct_and_clear_to_missing(self):
        """Lưu ma trận trực tiếp: ghi số liệu, giữ trạng thái Chưa nhập cho 0/0/0 và xóa trắng về Chưa nhập."""
        self._login("bqt_admin")
        period_code = "2027-02"

        with self.app.app_context():
            active_hhs = Household.query.filter_by(status=HOUSEHOLD_ACTIVE).all()
            hh_a = next(h for h in active_hhs if h.household_code == "HK012A05")
            hh_b = next(h for h in active_hhs if h.household_code == "HK00601")
            hh_a_id, hh_b_id = hh_a.id, hh_b.id
            all_ids = [h.id for h in active_hhs]

        # 1. Lưu kỳ 2027-02: chỉ nhập hộ A (có số lẻ), hộ B để 0/0/0 không ghi chú
        token = self._get_csrf(f"/utilities/bills?period={period_code}")
        form_data = {"csrf_token": token, "period_code": period_code}
        for hid in all_ids:
            if hid == hh_a_id:
                form_data[f"electricity_{hid}"] = "425350"
                form_data[f"water_{hid}"] = "112500"
                form_data[f"internet_{hid}"] = "220000"
                form_data[f"notes_{hid}"] = "Theo thông báo EVN tháng 02"
            else:
                form_data[f"electricity_{hid}"] = "0"
                form_data[f"water_{hid}"] = "0"
                form_data[f"internet_{hid}"] = "0"
                form_data[f"notes_{hid}"] = ""

        res = self.client.post("/utilities/bills/save", data=form_data, follow_redirects=True)
        self.assertEqual(res.status_code, 200)
        with self.app.app_context():
            bills_a = {
                b.utility_type: b
                for b in UtilityBill.query.filter_by(period_code=period_code, household_id=hh_a_id).all()
            }
            self.assertEqual(bills_a[UTILITY_ELECTRICITY].amount, 425350)
            self.assertEqual(bills_a[UTILITY_WATER].amount, 112500)
            self.assertEqual(bills_a[UTILITY_INTERNET].amount, 220000)
            self.assertEqual(bills_a[UTILITY_ELECTRICITY].notes, "Theo thông báo EVN tháng 02")
            # Hộ B không sinh dòng rỗng
            self.assertEqual(
                UtilityBill.query.filter_by(period_code=period_code, household_id=hh_b_id).count(),
                0,
            )

        # 2. Xóa trắng hộ A về 0/0/0 không ghi chú -> quay lại trạng thái Chưa nhập
        token = self._get_csrf(f"/utilities/bills?period={period_code}")
        form_clear = {"csrf_token": token, "period_code": period_code}
        for hid in all_ids:
            form_clear[f"electricity_{hid}"] = "0"
            form_clear[f"water_{hid}"] = "0"
            form_clear[f"internet_{hid}"] = "0"
            form_clear[f"notes_{hid}"] = ""
        self.client.post("/utilities/bills/save", data=form_clear, follow_redirects=True)
        with self.app.app_context():
            self.assertEqual(
                UtilityBill.query.filter_by(period_code=period_code, household_id=hh_a_id).count(),
                0,
            )

    def test_03_import_excel_all_or_nothing_and_header_validation(self):
        """Import Excel All-or-Nothing: hợp lệ ghi đủ, 1 dòng lỗi rollback 100%, sai tiêu đề bị chặn."""
        self._login("bqt_admin")
        period_code = "2027-02"
        tpl_bytes = self.client.get(f"/utilities/bills/template-xlsx?period={period_code}").data

        # 1. File hợp lệ
        wb_ok = load_workbook(BytesIO(tpl_bytes))
        ws_ok = wb_ok.active
        ws_ok.cell(row=4, column=4, value=510000)
        ws_ok.cell(row=4, column=5, value=145000)
        ws_ok.cell(row=4, column=6, value=220000)
        ws_ok.cell(row=4, column=7, value="Import hợp lệ")
        buf_ok = BytesIO()
        wb_ok.save(buf_ok)
        buf_ok.seek(0)

        token = self._get_csrf(f"/utilities/bills?period={period_code}")
        res_ok = self.client.post(
            "/utilities/bills/import",
            data={
                "csrf_token": token,
                "period_code": period_code,
                "excel_file": (buf_ok, "thu_ho_ok.xlsx"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertEqual(res_ok.status_code, 200)
        self.assertIn("Import thành công", res_ok.get_data(as_text=True))

        # 2. File có 1 dòng lỗi (số tiền âm ở dòng 5) xen kẽ dòng 4 hợp lệ -> rollback toàn bộ
        wb_bad = load_workbook(BytesIO(tpl_bytes))
        ws_bad = wb_bad.active
        ws_bad.cell(row=4, column=4, value=999000)
        ws_bad.cell(row=5, column=4, value=-50000)
        buf_bad = BytesIO()
        wb_bad.save(buf_bad)
        buf_bad.seek(0)

        token = self._get_csrf(f"/utilities/bills?period={period_code}")
        res_bad = self.client.post(
            "/utilities/bills/import",
            data={
                "csrf_token": token,
                "period_code": period_code,
                "excel_file": (buf_bad, "thu_ho_bad.xlsx"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        bad_html = res_bad.get_data(as_text=True)
        self.assertIn("Dòng 5", bad_html)
        with self.app.app_context():
            # Dòng 4 không bị ghi đè thành 999000 (vẫn là 510000)
            elec_vals = [
                b.amount
                for b in UtilityBill.query.filter_by(
                    period_code=period_code, utility_type=UTILITY_ELECTRICITY
                ).all()
            ]
            self.assertNotIn(999000, elec_vals)
            self.assertIn(510000, elec_vals)

        # 3. File sai cấu trúc cột tiêu đề dòng 3 -> từ chối
        wb_hdr = load_workbook(BytesIO(tpl_bytes))
        ws_hdr = wb_hdr.active
        ws_hdr.cell(row=3, column=4, value="Sai tiêu đề")
        buf_hdr = BytesIO()
        wb_hdr.save(buf_hdr)
        buf_hdr.seek(0)

        token = self._get_csrf(f"/utilities/bills?period={period_code}")
        res_hdr = self.client.post(
            "/utilities/bills/import",
            data={
                "csrf_token": token,
                "period_code": period_code,
                "excel_file": (buf_hdr, "thu_ho_hdr.xlsx"),
            },
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn("không khớp", res_hdr.get_data(as_text=True).lower())

    def test_04_auto_lock_http_409_after_period_finalized(self):
        """Sau khi chốt kỳ 12/2026 ở UC26, /utilities/bills chuyển chỉ xem và POST save/import trả HTTP 409."""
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
            },
            follow_redirects=True,
        )

        locked_page = self.client.get("/utilities/bills?period=2026-12")
        self.assertEqual(locked_page.status_code, 200)
        self.assertIn("Kỳ đã chốt phí — chỉ xem", locked_page.get_data(as_text=True))

        token = self._get_csrf("/utilities/bills?period=2026-12")
        res_save = self.client.post(
            "/utilities/bills/save",
            data={"csrf_token": token, "period_code": "2026-12"},
        )
        self.assertEqual(res_save.status_code, 409)

        tpl_bytes = self.client.get("/utilities/bills/template-xlsx?period=2026-12").data
        res_imp = self.client.post(
            "/utilities/bills/import",
            data={
                "csrf_token": token,
                "period_code": "2026-12",
                "excel_file": (BytesIO(tpl_bytes), "locked.xlsx"),
            },
            content_type="multipart/form-data",
        )
        self.assertEqual(res_imp.status_code, 409)


if __name__ == "__main__":
    unittest.main()
