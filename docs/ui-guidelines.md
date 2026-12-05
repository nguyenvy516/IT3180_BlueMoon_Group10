# Quy chuẩn UI/UX dùng chung — BlueMoon v1.0

Tài liệu chuẩn hóa giao diện Clean SaaS (Nielsen Heuristics + WCAG AA) cho cả 5 thành viên phát triển đồng bộ `UC01`–`UC22`.

---

## 1. Bảng màu & Phân cấp nút bấm (Tối đa 01 nút chính/màn hình)

| Thành phần | Giá trị / Class | Mục đích sử dụng |
| :--- | :--- | :--- |
| Nền trang / Card | `#F8FAFC` / `#FFFFFF` (viền `#E2E8F0`, bo `12px`) | Giao diện sáng, dịu mắt |
| Màu chủ đạo | Navy `#1E3A8A` (Sidebar) · Blue `#2563EB` | Nhấn mạnh thương hiệu & điều hướng |
| **Hành động chính** | `btn-primary` | Lưu, Chốt kỳ, Gửi thanh toán (đặt góc trên phải theo trục F/Z) |
| **Hành động phụ** | `btn-outline-secondary` | Hủy, Quay lại, Đặt lại bộ lọc, In phiếu |
| **Xác nhận tài chính** | `btn-success` | Phê duyệt / Xác nhận đã nhận tiền (`UC18`, `UC19`) |
| **Cảnh báo / Từ chối** | `btn-outline-danger` hoặc `btn-danger` | Từ chối giao dịch, Hộ chuyển đi, Đăng xuất |

---

## 2. Thư viện Macro chuẩn (`app/templates/macros.html`)

```jinja
{% from "macros.html" import render_kpi_card, render_status_badge, render_field, render_empty_state, render_stepper, render_table_toolbar %}

{# 1. Thẻ KPI (hỗ trợ thanh tiến độ mảnh) #}
{{ render_kpi_card("Thực thu kỳ 11/2026", total|vnd ~ " đ", subtitle="...", icon="bi-cash-stack", tone="success", progress=42.4) }}

{# 2. Soft Badge trạng thái (tự dịch enum sang tiếng Việt) #}
{{ render_status_badge(invoice.status) }}

{# 3. Ô nhập liệu chống lỗi (có dấu *, hint định dạng, giữ giá trị & báo lỗi đỏ) #}
{{ render_field("cccd", "Số CCCD", value=form.cccd, errors=errors, required=True, hint="Đúng 12 chữ số") }}

{# 4. Khung trống đồng bộ icon với Sidebar #}
{{ render_empty_state("Chưa có dữ liệu", "Mô tả hướng dẫn...", icon="bi-house-door") }}

{# 5. Thanh tiến trình nhiều bước (UC13, UC16...) #}
{{ render_stepper(["Chọn kỳ thu", "Xem trước công nợ", "Chốt kỳ"], current_step=2) }}

{# 6. Thanh tìm kiếm & bộ lọc kèm nút Đặt lại bộ lọc một chạm #}
{% call render_table_toolbar(url_for("residents.households"), search_value=q, reset_url=url_for("residents.households"), has_filters=has_filters) %}
  <div class="col-6 col-md-3">
    <label for="f-status" class="form-label small fw-medium mb-1">Trạng thái</label>
    <select id="f-status" name="status" class="form-select form-select-sm">...</select>
  </div>
{% endcall %}
```

---

## 3. Quy chuẩn bảng dữ liệu, Breadcrumb & Tương tác

- **Bọc bảng trong `.table-responsive`** để không tràn ngang trên mobile (`375px`).
- **3 class căn lề bắt buộc theo SRS:**
  - `.num-col`: Số lượng, diện tích (`|area`), tiền tệ VNĐ (`|vnd`), tỷ lệ `%` (`|pct`).
  - `.center-col`: Cột `STT`, ngày tháng (`|date_vn`, `|datetime_vn`), nút thao tác.
  - `.text-col`: Họ tên, địa chỉ, mô tả.
- **Breadcrumb động:** Khai báo `{% block breadcrumb %}` ở đầu mỗi trang con (`Trang tổng quan > Nhóm > Trang hiện tại`).
- **Modal xác nhận dùng chung (`data-confirm-*`):** Gắn lên `<form>` hoặc nút thao tác quan trọng (Chốt kỳ, Hộ chuyển đi, Từ chối giao dịch):
  ```html
  <form method="post" action="..."
        data-confirm-title="Xác nhận chốt kỳ thu"
        data-confirm-message="Sau khi chốt, phiếu công nợ sẽ tạo cho toàn bộ hộ đang cư trú."
        data-confirm-btn="Xác nhận chốt"
        data-confirm-variant="primary">
  ```
- **Chống bấm đúp & Cảnh báo rời trang:**
  - Mọi `<form>` tự động khóa nút submit và hiện spinner `Đang xử lý...` khi gửi (thêm `data-no-loading` cho form lọc `GET`).
  - Biểu mẫu nhập liệu dài gắn class `.track-dirty` để cảnh báo nếu rời trang khi chưa lưu (nút Hủy dùng `data-reset-dirty`).
- **Thông báo Toast (`flash(msg, category)`):** `success`/`info` tự ẩn sau 4 giây; `warning`/`danger` giữ lại tới khi người dùng bấm đóng.

---

## 4. Checklist nhanh trước khi tạo Pull Request

1. Route đã gắn đúng `@bqt_required` hoặc `@resident_required` + `ensure_household_access()`?
2. Mọi `<form method="post">` đã có `csrf_token()` và dùng `render_field` giữ lại dữ liệu khi có lỗi?
3. Bảng dữ liệu đã bọc `.table-responsive` và dùng đúng `.num-col` / `.center-col` / `.text-col`?
4. Đã kiểm tra không tràn ngang ở màn hình `375px` và `1366×768`, đủ `aria-label` cho nút chỉ có icon?
