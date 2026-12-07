# Nhật ký Triển khai & Review Code — BlueMoon v1.0 (`IT3180_BlueMoon_Group10-main`)

Tài liệu này ghi nhận chi tiết từng phần đã tích hợp vào khung dự án GitHub để thuận tiện cho việc review code theo từng phân hệ và kiểm thử trước khi đẩy lên GitHub.

> **Tiêu chuẩn giao diện đã áp dụng:** Toàn bộ các trang mới và trang chỉnh sửa đã loại bỏ hoàn toàn các nhãn kỹ thuật (`UC01`..`UC22`, `★`, `TV1`..`TV5`, `placeholder`) trên nút bấm, tiêu đề và thanh điều hướng; sử dụng thống nhất hệ thống Bootstrap 5.3 + `macros.html` + quy chuẩn căn lề (`num-col`, `text-col`, `center-col`) và CSRF token của khung dự án.

---

## Phần 1 — Phân hệ Xác thực & Tài khoản cá nhân (`app/modules/auth/`)

- **Tệp chỉnh sửa**:
  - `app/modules/auth/routes.py`
  - `app/templates/auth/register.html`
  - `app/templates/auth/profile.html`
- **Các tính năng đã hoàn thiện**:
  - **Đăng nhập (`POST /auth/login`)**: Bổ sung so khớp tên đăng nhập không phân biệt chữ hoa/thường (`func.lower`), giữ nguyên giới hạn 5 lần/15 phút (`Flask-Limiter`) và kiểm tra hiệu lực cư trú `user.is_valid_session_user()`.
  - **Tự đăng ký tài khoản cư dân (`GET/POST /auth/register`)**: Kiểm tra đầy đủ định dạng CCCD 12 số, SĐT 10 số bắt đầu bằng `0`, Email, Tên đăng nhập, Mật khẩu mạnh; tự động đối chiếu Số căn hộ → Hộ `ACTIVE` → chưa có tài khoản Cư dân hoạt động → khớp CCCD của nhân khẩu `PERMANENT`/`TEMPORARY_ABSENCE`; kế thừa Họ tên chuẩn từ hồ sơ nhân khẩu, kích hoạt ngay và đồng bộ liên hệ qua `sync_contact_info()`.
  - **Quản lý thông tin cá nhân & Đổi mật khẩu (`GET/POST /auth/profile`, `GET/POST /auth/change-password`)**: Khóa chỉ đọc trường định danh (Tên đăng nhập, Vai trò; Cư dân khóa thêm Họ tên, CCCD, Số căn hộ & Mã hộ); cập nhật SĐT/Email đồng bộ *Single Source of Truth* sang `Resident` và `Household`; đổi mật khẩu xác minh mật khẩu cũ, yêu cầu mật khẩu mới khác mật khẩu cũ và băm `bcrypt`.

---

## Phần 2 — Phân hệ Quản lý Hộ gia đình, Căn hộ & Nhân khẩu (`app/modules/residents/`)

- **Tệp chỉnh sửa / bổ sung**:
  - `app/modules/residents/routes.py`
  - `app/templates/residents/households.html`
  - `app/templates/residents/members.html`
  - `app/templates/residents/temporary.html`
  - `app/templates/residents/search.html`
  - `app/templates/residents/my_household.html`
- **Các tính năng đã hoàn thiện**:
  - **Hộ gia đình & Căn hộ (`/residents/households`, `/create`, `/<id>/update`, `/<id>/change`)**:
    - Tìm kiếm, lọc trạng thái (`ACTIVE`/`MOVED_OUT`), hiển thị danh sách căn hộ đang `VACANT`.
    - Thêm mới căn hộ/hộ khẩu kèm Chủ hộ ban đầu (ràng buộc tối đa 01 hộ đang cư trú / căn hộ, diện tích > 0).
    - Cập nhật tầng, diện tích m², ngày chuyển đến, liên hệ (đồng bộ SSOT).
    - Ghi nhận 3 loại biến động cấp hộ có lưu vết `HouseholdHistory`:
      1. *Hộ chuyển đi*: Kiểm tra công nợ tồn đọng trước khi chuyển, xóa mềm hộ & nhân khẩu, giải phóng căn hộ về `VACANT`, tự động vô hiệu hóa tài khoản Cư dân liên kết (`is_active=False`, `deactivated_at`).
      2. *Đổi chủ hộ*: Kiểm tra Chủ hộ mới ≥ 18 tuổi & có CCCD, cập nhật nguyên tử cờ `is_head` không vi phạm partial unique index `uq_one_head_per_household`.
      3. *Tách hộ*: Tách nhân khẩu phụ sang căn hộ đang `VACANT`, khởi tạo hộ mới, vô hiệu hóa tài khoản Cư dân cũ nếu người đứng tên tách sang hộ mới (tương thích SQLite trigger).
  - **Nhân khẩu & Biến động (`/residents/members`, `/create`, `/<id>/update`, `/<id>/change`)**:
    - Tiếp nhận nhân khẩu mới (bắt buộc CCCD 12 số đối với người ≥ 14 tuổi, trẻ nhỏ < 14 tuổi có thể bổ sung sau).
    - Cập nhật thông tin định danh & đồng bộ SSOT.
    - Ghi nhận giảm nhân khẩu (*Chuyển đi nơi khác* / *Qua đời*) theo cơ chế xóa mềm; tự động chặn nếu nhân khẩu đang là Chủ hộ và hướng dẫn thao tác *Đổi chủ hộ* hoặc *Hộ chuyển đi*.
  - **Tạm trú & Tạm vắng (`/residents/temporary`, `/create`, `/<id>/extend`, `/<id>/end`)**:
    - Khai báo Tạm trú (cho công dân nơi khác), Khai báo Tạm vắng (cho nhân khẩu thường trú), Gia hạn thời gian hiệu lực và Xác nhận kết thúc gọi `rec.end_record()`.
  - **Tra cứu đa tiêu chí & Xuất Excel/PDF (`/residents/search`, `/residents/export`)**:
    - Hỗ trợ 2 chế độ (*Theo Nhân khẩu* / *Theo Hộ gia đình*), lọc từ khóa, tầng, trạng thái cư trú, giới tính, khoảng tuổi, khoảng ngày biến động; xuất tệp Excel `.xlsx` bằng `create_styled_workbook` và hỗ trợ In/Lưu PDF.
  - **Thông tin hộ gia đình — Cổng Cư dân (`/residents/my-household`)**:
    - Chế độ chỉ đọc (Read-only), cô lập dữ liệu tuyệt đối theo `g.current_user.household_id`.

---

## Phần 3 — Phân hệ Quản lý Khoản thu & Thông báo thu phí (`app/modules/fees/`)

- **Tệp chỉnh sửa / bổ sung**:
  - `app/modules/fees/routes.py`
  - `app/templates/fees/categories.html`
  - `app/templates/fees/billing_periods.html`
  - `app/templates/fees/send_notifications.html`
  - `app/templates/fees/print_notices.html`
- **Các tính năng đã hoàn thiện**:
  - **Danh mục khoản thu (`/fees/categories`, `/create`, `/<id>/update`, `/<id>/delete`)**:
    - Tách rõ nhóm *Phí bắt buộc* (kiểm soát khung Phí dịch vụ `2.500 – 16.500 đ/m²/tháng`, Phí quản lý `≥ 7.000 đ/m²/tháng`) và *Đóng góp tự nguyện*.
    - Bảo toàn lịch sử: chặn xóa vật lý nếu khoản thu đã phát sinh `InvoiceItem`/`Payment`/`Notification`, hướng dẫn chuyển sang trạng thái `Đã đóng`.
  - **Lập & Chốt kỳ phí bắt buộc (`/fees/billing-periods`, `/commit`)**:
    - Kiểm tra chống chốt trùng kỳ (`period_code`), tự động tính `Diện tích (m²) × Đơn giá`, tổng hợp nợ kỳ trước (`previous_debt_snapshot`), bảng xem trước chi tiết và chốt kỳ nguyên tử khóa đơn giá vào `InvoiceItem`.
  - **Gửi thông báo khoản thu & In phiếu báo phí (`/fees/notifications/send`, `/print/<batch_code>`)**:
    - Hỗ trợ chọn nguồn *Kỳ phí bắt buộc đã chốt* hoặc *Đợt quỹ tự nguyện đang mở*; 3 phạm vi nhận (*Tất cả hộ đang cư trú*, *Chỉ các hộ còn nợ phí*, *Chọn thủ công*); tự động cá nhân hóa nội dung từng hộ kèm trang in phiếu báo phí chuẩn PDF.

---

## Phần 4 — Phân hệ Thanh toán, Đóng góp & Đối soát 2 bước (`app/modules/payments/`)

- **Tệp chỉnh sửa / bổ sung**:
  - `app/modules/payments/routes.py`
  - `app/templates/payments/obligations.html`
  - `app/templates/payments/pay_mandatory.html`
  - `app/templates/payments/contribute_voluntary.html`
  - `app/templates/payments/history.html`
  - `app/templates/payments/receipt.html`
  - `app/templates/payments/reconcile_mandatory.html`
  - `app/templates/payments/reconcile_voluntary.html`
- **Các tính năng đã hoàn thiện**:
  - **Cổng Cư dân**:
    - Giữ nguyên luồng Thông báo In-app chạy sẵn và bổ sung đầy đủ **Khoản thu & Công nợ** (bảng kê chi tiết từng kỳ + danh sách quỹ tự nguyện).
    - **Thanh toán phí bắt buộc (`/payments/mandatory`)**: Chọn 1 hoặc nhiều kỳ còn `available_debt > 0`, nộp đủ hoặc 1 phần, mã **VietQR** động tự cập nhật theo số tiền & kỳ chọn, tải ảnh minh chứng (≤ 5 MB), khởi tạo giao dịch `PENDING` qua `create_mandatory_payment()` (chưa trừ công nợ cho đến khi BQT duyệt).
    - **Đóng góp tự nguyện (`/payments/voluntary`)**: Chọn quỹ `is_effective_open`, nhập số tiền tùy tâm `≥ 1.000 đ`, mã **VietQR** động, tải minh chứng, hỗ trợ ủng hộ nhiều lần.
    - **Lịch sử đóng tiền & Biên lai điện tử (`/payments/history`, `/payments/receipt/<id>`)**: Lọc khoảng ngày/loại/trạng thái, xem lý do từ chối nếu `REJECTED`, in biên lai chỉ đọc cho giao dịch `CONFIRMED` (cô lập chặt bằng `ensure_household_access`).
  - **Ban Quản Trị**:
    - **Thu & Đối soát phí bắt buộc (`/payments/reconcile/mandatory`)**: Tra cứu công nợ trực tiếp kèm cảnh báo tránh thu trùng nếu có giao dịch đang chờ duyệt; thu tiền mặt/CK sinh ngay `BL-YYYYMM-nnnn`; đối soát danh sách `PENDING` để Phê duyệt (trừ công nợ & sinh biên lai) hoặc Từ chối kèm lý do bắt buộc.
    - **Thu & Đối soát quỹ tự nguyện (`/payments/reconcile/voluntary`)**: Thu trực tiếp tại văn phòng (`BLDG-YYYYMM-nnnn`) và đối soát giao dịch đóng góp trực tuyến.

---

## Phần 5 — Phân hệ Theo dõi & Thống kê báo cáo thu chi (`app/modules/reports/`)

- **Tệp chỉnh sửa / bổ sung**:
  - `app/modules/reports/routes.py`
  - `app/templates/reports/household_status.html`
  - `app/templates/reports/mandatory_stats.html`
  - `app/templates/reports/voluntary_stats.html`
- **Các tính năng đã hoàn thiện**:
  - **Trạng thái đóng phí các hộ (`/reports/household-status`)**: Lọc theo Kỳ thu, Số căn hộ, Trạng thái đóng phí, Quỹ tự nguyện; hiển thị 4 KPI trạng thái, bảng tổng hợp và modal chi tiết từng hộ.
  - **Thống kê phí bắt buộc (`/reports/mandatory-stats`, `/export`)**: Lọc khoảng `Từ kỳ` – `Đến kỳ` và `Loại phí` (sử dụng `invoice.allocated_paid_by_fee_type()`); biểu đồ **Chart.js** so sánh Phải thu vs Đã thu và cơ cấu theo loại phí; modal danh sách hộ còn nợ sắp xếp nợ giảm dần; xuất Excel `.xlsx` & In PDF.
  - **Thống kê đóng góp tự nguyện & Ma trận Hộ – Quỹ (`/reports/voluntary-stats`, `/export`)**: Chọn 1 hoặc nhiều quỹ, lọc khoảng ngày; Bảng 1 tổng hợp theo quỹ (`Số hộ tham gia`, `Tổng tiền`, `Tỷ lệ tham gia %`, `Bình quân/hộ`); Bảng 2 **Ma trận Hộ gia đình – Quỹ đóng góp** (để trống ô nếu hộ không tham gia, tổng theo hộ & tổng theo khoản); xuất tệp Excel 2 sheet (`TongHopTheoQuy` + `MaTranHo_Quy`) và In PDF công khai.
