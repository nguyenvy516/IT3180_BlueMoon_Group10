# Phần mềm Quản lý Thu phí và Cư dân Chung cư BlueMoon (v2.0)

**Môn học:** Nhập môn Công nghệ phần mềm (IT3180) — **Nhóm 10**  
**Tài liệu đặc tả v1.0:** [`docs/SRS_BlueMoon_v1.0_Nhom10_HoanChinh.docx`](docs/SRS_BlueMoon_v1.0_Nhom10_HoanChinh.docx)  
**Nhật ký thay đổi v2.0 so với v1.0:** [`docs/CHANGELOG_v2.md`](docs/CHANGELOG_v2.md) · [`docs/v2-initiation-and-tasks.md`](docs/v2-initiation-and-tasks.md)  
**Tài liệu kiến trúc & UI:** [`docs/database-erd.md`](docs/database-erd.md) · [`docs/ui-guidelines.md`](docs/ui-guidelines.md)

Hệ thống đã hoàn thiện **22 Use Case v1.0 (`UC01`–`UC22`)** và tích hợp đầy đủ **BlueMoon v2.0 (`UC23`–`UC27` cùng mở rộng cấu hình đơn giá `UC12`)** trên kiến trúc CSDL 16 bảng, 12 SQLite Trigger cho **Quản lý phương tiện gửi xe** & **Thu hộ Điện – Nước – Internet**.

---

## 1. Công nghệ sử dụng

- **Backend:** Python 3.11+ · `Flask` · `Flask-SQLAlchemy` · `bcrypt` (cost ≥ 10) · `Flask-Limiter` · `openpyxl` · `python-dotenv`
- **Database:** SQLite (`instance/bluemoon.db`), tự động bật `PRAGMA foreign_keys=ON` và `PRAGMA journal_mode=WAL` trên mọi kết nối
- **Lược đồ SQLite cũ:** Khi khởi động, ứng dụng tự bổ sung các cột v2 còn thiếu trong `fee_types` và `invoice_items`; dữ liệu hóa đơn hiện có được giữ nguyên.
- **Frontend:** Jinja2 Templates · Bootstrap 5.3.3 (CDN) · Bootstrap Icons (CDN) · Chart.js 4.4 (CDN) · Google Fonts `Be Vietnam Pro` · Vanilla JavaScript (`app/static/js/main.js`)
- **In phiếu / Báo cáo:** CSS `@media print` tối ưu tiếng Việt (`BlueMoon.printReport()`) và xuất Excel `.xlsx` qua `openpyxl` (`create_styled_workbook`)
- **VietQR:** Sinh URL mã QR động chuẩn `img.vietqr.io` qua `build_vietqr_url()`

---

## 2. Hướng dẫn cài đặt & chạy trên Windows (PowerShell)

```powershell
# 1. Tạo và kích hoạt môi trường ảo (khuyến nghị)
python -m venv .venv
.\.venv\Scripts\Activate.ps1

# 2. Cài đặt thư viện
pip install -r requirements.txt

# 3. Tạo file cấu hình môi trường (tùy chọn)
Copy-Item .env.example .env

# 4. Nạp dữ liệu mẫu vào instance/bluemoon.db
python database/seed.py --reset

# 5. Khởi chạy máy chủ phát triển
python run.py
```

Truy cập trình duyệt tại:
- Ứng dụng chính: `http://127.0.0.1:5000`
- Kiểm tra sức khỏe hệ thống & SQLite PRAGMA: `http://127.0.0.1:5000/health`

---

## 3. Tài khoản mẫu dùng thử (Mật khẩu chung: `BlueMoon@2026`)

| Tên đăng nhập | Vai trò | Căn hộ / Hộ khẩu | Ghi chú kiểm thử |
| :--- | :--- | :--- | :--- |
| `bqt_admin` | Ban quản trị | Toàn tòa nhà | Toàn quyền quản trị dữ liệu dân cư & tài chính |
| `bqt_ketoan` | Ban quản trị | Toàn tòa nhà | Kế toán BQT |
| `cudan_12a05` | Cư dân | `12A05` (`HK012A05`) | Có **2 thông báo chưa đọc**, dư nợ kỳ 11/2026 (`598.500 đ`) |
| `cudan_0601` | Cư dân | `0601` (`HK00601`) | Có giao dịch đang chờ BQT xác nhận |
| `cudan_1501` | Cư dân | `1501` (`HK01501`) | Đã hoàn thành kỳ 11/2026 |
| `cudan_0802_old` | Cư dân (Hết hiệu lực) | `0802` (`HK00802`) | Hộ đã chuyển đi — dùng kiểm tra chặn đăng nhập |

> Các hộ đang cư trú khác (`0602`, `0801`, `12A01`, `1502`, `2001`, `3001`) chưa có tài khoản đại diện, sẵn sàng để **TV1** kiểm thử chức năng Tự đăng ký tài khoản cư dân (`UC02`).

---

## 4. Phân công 05 nhánh & phân hệ (UC01–UC22)

| Thành viên | Blueprint (`app/modules/...`) | Phạm vi Use Case | Trạng thái khởi tạo |
| :--- | :--- | :--- | :--- |
| **TV1** | `auth` (`/auth`) | `UC01`–`UC04` | Đăng nhập (`UC01`) & Đăng xuất (`UC04`) đã chạy sẵn; mở rộng `UC02`, `UC03` |
| **TV2** | `residents` (`/residents`) | `UC05`–`UC11` | Đã có 5 route khung + cô lập hộ gia đình cho `UC11` |
| **TV3** | `fees` (`/fees`) | `UC12`–`UC14` | Đã có 3 route khung (`categories`, `billing-periods`, `notifications/send`) |
| **TV4** | `payments` (`/payments`) | `UC15`–`UC19` | Khung Thông báo In-app & badge đỏ `unread_notif_count` đã chạy sẵn; mở rộng `UC15`–`UC19` |
| **TV5** | `reports` (`/reports`) | `UC20`–`UC22` | Đã có 3 route khung (`household-status`, `mandatory-stats`, `voluntary-stats`) |

### BlueMoon v2.0 — Đã hoàn thiện (Phí gửi xe & Thu hộ Điện – Nước – Internet)
- **Phân hệ mới & nâng cấp:**
  - `parking`: `/parking/vehicles` (`UC23` — CRUD & soft-delete phương tiện gửi xe), `/parking/my-vehicles` (`UC24` — tra cứu xe & dự phí động theo hộ).
  - `utilities`: `/utilities/bills` & `/utilities/bills/template-xlsx` (`UC25` — ma trận nhập liệu JS live, Import `.xlsx` All-or-Nothing, tự động khóa chỉ xem sau khi chốt kỳ).
  - `fees`: `/fees/categories` (mở rộng `UC12` sửa đơn giá gửi xe tập trung & chặn xóa phí bắt buộc), `/fees/billing-periods` (`UC26` — lập kỳ phí hợp nhất 3 nhóm, cảnh báo nhẹ thiếu thu hộ).
  - `reports`: `/reports/mandatory-stats` (`UC27` — bảng tổng hợp & biểu đồ cơ cấu tách 3 nhóm Vận hành / Gửi xe / Thu hộ).
- **Tài liệu & Kiểm thử v2.0:** Xem [`docs/CHANGELOG_v2.md`](docs/CHANGELOG_v2.md), [`docs/v2-initiation-and-tasks.md`](docs/v2-initiation-and-tasks.md) và [`docs/database-erd.md`](docs/database-erd.md). Chạy kiểm thử đầy đủ bằng:
  ```powershell
  .\.venv\Scripts\python.exe -m unittest tests/test_integration.py tests/test_v2_skeleton.py tests/test_v2_features.py -v
  ```

---

## 5. Quy ước lập trình dùng chung cho cả nhóm

1. **Phân quyền & Cô lập dữ liệu (`app/decorators.py`):**
   - Route dành cho Ban quản trị: gắn `@bqt_required`.
   - Route dành cho Cư dân: gắn `@resident_required`, truy vấn theo `get_current_household_id()`.
   - Khi xem chi tiết một bản ghi theo ID (hóa đơn, giao dịch, thông báo): luôn gọi `ensure_household_access(record.household_id)` để chặn truy xuất chéo hộ gia đình (HTTP `403`).
2. **Bảo mật CSRF & Phiên:**
   - Mọi `<form method="post">` bắt buộc có `<input type="hidden" name="csrf_token" value="{{ csrf_token() }}">`.
   - Mọi request AJAX (`POST`/`PUT`/`PATCH`/`DELETE`) dùng `BlueMoon.fetchJSON(url, options)` để tự gắn header `X-CSRFToken`.
   - Phiên tự hết hạn sau `SESSION_TIMEOUT_MINUTES` (mặc định 30 phút) không thao tác.
3. **Macros, UI/UX & Định dạng ([docs/ui-guidelines.md](docs/ui-guidelines.md), `app/templates/macros.html`, `app/utils.py`):**
   - Dùng bộ 6 macro chuẩn: `render_kpi_card`, `render_status_badge`, `render_field`, `render_empty_state`, `render_stepper`, `render_table_toolbar`.
   - Dùng các Jinja2 filter: `|vnd`, `|area`, `|pct`, `|date_vn`, `|datetime_vn`, `|period_vn`, `|status_label`.
   - Dùng đúng 3 class căn lề bảng chuẩn SRS: `.center-col` (STT, ngày tháng, thao tác), `.num-col` (số lượng, diện tích, VNĐ), `.text-col` (văn bản) và bọc bảng trong `.table-responsive`.
   - Xem chi tiết quy chuẩn nút bấm, `data-confirm-*`, `.track-dirty` và Toast tại [docs/ui-guidelines.md](docs/ui-guidelines.md).
4. **Quy tắc CSDL, Chuẩn hóa & Helper nghiệp vụ (`app/models.py`, `app/utils.py`):**
   - Tuyệt đối không xóa vật lý hồ sơ cư dân, hộ khẩu, danh mục đã phát sinh thu phí và giao dịch tài chính (xóa mềm qua `status` và khóa ngoại `RESTRICT`).
   - Toàn bộ enum lưu mã tiếng Anh viết hoa; nhãn tiếng Việt tập trung trong `STATUS_LABELS`.
   - Mọi nhân khẩu (thường trú, tạm trú lẫn tạm vắng) đều bắt buộc có `date_of_birth` và `gender`; Số CCCD chỉ bắt buộc với người từ đủ 14 tuổi trở lên (trẻ dưới 14 tuổi được phép để trống). Riêng khách `TEMPORARY_RESIDENCE` **không** được phép đăng ký tài khoản cư dân (`UC02` chỉ chấp nhận `PERMANENT` hoặc `TEMPORARY_ABSENCE`).
   - Bảng `invoices` và `apartments` đã loại bỏ cột suy diễn; khi truy xuất hoặc lọc trong `UC13`–`UC22`, dùng trực tiếp `@hybrid_property` trên `Invoice` (`total_amount`, `paid_amount`, `pending_amount`, `remaining_debt`, `available_debt`, `due_date`, `area_sqm_snapshot`, `status`) / `Apartment.status` hoặc truy vấn SQL `VIEW` `v_invoice_summary`.
   - Dùng các helper dùng chung chuẩn ACID: `create_mandatory_payment()` (`UC16`/`UC18`), `invoice.allocated_paid_by_fee_type()` (`UC21`), `FeeType.is_effective_open` (`UC12`/`UC17`/`UC19`), `TemporaryResidence.is_effective_active` & `temp_record.end_record()` (`UC09`), và `sync_contact_info()` (SSOT cho `UC03`/`UC05`/`UC07`).
   - Xem chi tiết ERD, SQL `VIEW`, 12 `TRIGGER` SQLite và toàn bộ ràng buộc tại [docs/database-erd.md](docs/database-erd.md).
