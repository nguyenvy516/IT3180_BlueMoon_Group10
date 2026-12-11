# Sơ đồ Quan hệ Cơ sở Dữ liệu (ERD) — BlueMoon v1.0

Tài liệu này phản ánh **chính xác 100%** lược đồ 14 bảng chuẩn hóa (Phương án A) trong [`app/models.py`](../app/models.py) của hệ thống **Quản lý Thu phí và Cư dân Chung cư BlueMoon v1.0** (SQLite `instance/bluemoon.db` với `PRAGMA foreign_keys=ON` và `PRAGMA journal_mode=WAL`).

---

## 1. Biểu đồ thực thể – liên kết (Mermaid `erDiagram`)

```mermaid
erDiagram
    apartments ||--o{ households : "has (max 1 ACTIVE)"
    households ||--|{ residents : "contains (1 is_head)"
    households ||--o{ users : "linked to (max 1 active RESIDENT)"
    residents |o--o{ users : "registers (max 1 active RESIDENT)"
    households ||--o{ household_histories : "logs changes"
    households |o--o{ household_histories : "split into (new_household_id)"
    residents |o--o{ household_histories : "old/new head"
    households ||--o{ resident_histories : "logs member events"
    residents ||--o{ resident_histories : "has history"
    households ||--o{ temporary_residences : "hosts/tracks"
    residents ||--o{ temporary_residences : "temp record"
    billing_periods ||--o{ invoices : "generates"
    households ||--o{ invoices : "owes"
    invoices ||--|{ invoice_items : "contains snapshot items"
    fee_types ||--o{ invoice_items : "referenced by"
    households ||--o{ payments : "submits/pays"
    fee_types |o--o{ payments : "voluntary campaign"
    payments ||--o{ payment_allocations : "allocates mandatory"
    invoices ||--o{ payment_allocations : "settled by"
    households ||--o{ notifications : "receives"
    billing_periods |o--o{ notifications : "period notice"
    fee_types |o--o{ notifications : "campaign notice"
    users ||--o{ payments : "submitted_by"
    users |o--o{ payments : "confirmed_by"
    users ||--o{ billing_periods : "created_by"
    users ||--o{ notifications : "created_by"
    users ||--o{ household_histories : "recorded_by"
    users ||--o{ resident_histories : "recorded_by"
    users ||--o{ temporary_residences : "recorded_by"

    users {
        INTEGER id PK
        VARCHAR username UK "VARCHAR(50) NOT NULL"
        VARCHAR password_hash "VARCHAR(255) NOT NULL (bcrypt cost tu 10 tro len)"
        VARCHAR role "VARCHAR(20) NOT NULL: BQT | RESIDENT"
        VARCHAR full_name "VARCHAR(100) NOT NULL"
        VARCHAR phone "VARCHAR(10) NOT NULL"
        VARCHAR email UK "VARCHAR(100) NOT NULL"
        INTEGER household_id FK "NULLABLE -> households.id (RESTRICT)"
        INTEGER resident_id FK "NULLABLE -> residents.id (RESTRICT)"
        BOOLEAN is_active "NOT NULL DEFAULT 1"
        DATETIME deactivated_at "NULLABLE"
        VARCHAR deactivation_reason "VARCHAR(255) NULLABLE"
        DATETIME last_login_at "NULLABLE"
        DATETIME created_at "NOT NULL"
        DATETIME updated_at "NOT NULL"
    }

    apartments {
        INTEGER id PK
        VARCHAR apartment_number UK "VARCHAR(20) NOT NULL"
        VARCHAR floor "VARCHAR(20) NOT NULL"
        INTEGER floor_number "NOT NULL (tu 1 den 30)"
        NUMERIC area_sqm "NUMERIC(8,2) NOT NULL (so duong)"
        VARCHAR apartment_type "VARCHAR(20) NOT NULL: STANDARD | PENTHOUSE"
        VARCHAR notes "VARCHAR(255) NULLABLE"
        BOOLEAN is_deleted "NOT NULL DEFAULT 0"
        INTEGER created_by FK "NULLABLE -> users.id (SET NULL)"
        INTEGER updated_by FK "NULLABLE -> users.id (SET NULL)"
        DATETIME created_at "NOT NULL"
        DATETIME updated_at "NOT NULL"
    }

    households {
        INTEGER id PK
        VARCHAR household_code UK "VARCHAR(30) NOT NULL"
        INTEGER apartment_id FK "NOT NULL -> apartments.id (RESTRICT)"
        DATE move_in_date "NOT NULL"
        DATE move_out_date "NULLABLE (bat buoc khi MOVED_OUT)"
        VARCHAR contact_phone "VARCHAR(10) NOT NULL"
        VARCHAR contact_email "VARCHAR(100) NOT NULL"
        VARCHAR status "VARCHAR(20) NOT NULL: ACTIVE | MOVED_OUT"
        VARCHAR notes "VARCHAR(255) NULLABLE"
        INTEGER created_by FK "NULLABLE -> users.id (SET NULL)"
        INTEGER updated_by FK "NULLABLE -> users.id (SET NULL)"
        DATETIME created_at "NOT NULL"
        DATETIME updated_at "NOT NULL"
    }

    residents {
        INTEGER id PK
        INTEGER household_id FK "NOT NULL -> households.id (RESTRICT)"
        VARCHAR full_name "VARCHAR(100) NOT NULL"
        DATE date_of_birth "NOT NULL (bat buoc cho moi nhan khau)"
        VARCHAR gender "VARCHAR(10) NOT NULL: MALE | FEMALE"
        VARCHAR cccd UK "VARCHAR(12) NULLABLE (tre duoi 14 tuoi)"
        VARCHAR relationship_to_head "VARCHAR(50) NOT NULL"
        BOOLEAN is_head "NOT NULL DEFAULT 0"
        VARCHAR phone "VARCHAR(10) NULLABLE"
        VARCHAR email "VARCHAR(100) NULLABLE"
        VARCHAR hometown "VARCHAR(150) NULLABLE"
        VARCHAR ethnicity "VARCHAR(50) NULLABLE"
        VARCHAR occupation "VARCHAR(100) NULLABLE"
        VARCHAR residence_status "VARCHAR(30) NOT NULL"
        INTEGER created_by FK "NULLABLE -> users.id (SET NULL)"
        INTEGER updated_by FK "NULLABLE -> users.id (SET NULL)"
        DATETIME created_at "NOT NULL"
        DATETIME updated_at "NOT NULL"
    }

    household_histories {
        INTEGER id PK
        VARCHAR change_code UK "VARCHAR(30) NOT NULL (BDH...)"
        INTEGER household_id FK "NOT NULL -> households.id (RESTRICT)"
        VARCHAR change_type "VARCHAR(30) NOT NULL: MOVE_OUT | CHANGE_HEAD | SPLIT"
        DATE change_date "NOT NULL"
        VARCHAR reason "VARCHAR(255) NOT NULL"
        VARCHAR destination_address "VARCHAR(255) NULLABLE"
        INTEGER old_head_id FK "NULLABLE -> residents.id (SET NULL)"
        INTEGER new_head_id FK "NULLABLE -> residents.id (SET NULL)"
        INTEGER new_household_id FK "NULLABLE -> households.id (SET NULL)"
        VARCHAR details "VARCHAR(500) NULLABLE"
        INTEGER recorded_by FK "NOT NULL -> users.id (RESTRICT)"
        DATETIME created_at "NOT NULL"
    }

    resident_histories {
        INTEGER id PK
        VARCHAR change_code UK "VARCHAR(30) NOT NULL (BDN...)"
        INTEGER resident_id FK "NOT NULL -> residents.id (RESTRICT)"
        INTEGER household_id FK "NOT NULL -> households.id (RESTRICT)"
        VARCHAR change_type "VARCHAR(30) NOT NULL: ADD | MOVE_OUT | DECEASED | SPLIT"
        DATE change_date "NOT NULL"
        VARCHAR destination_or_reason "VARCHAR(255) NOT NULL"
        INTEGER recorded_by FK "NOT NULL -> users.id (RESTRICT)"
        DATETIME created_at "NOT NULL"
    }

    temporary_residences {
        INTEGER id PK
        VARCHAR record_code UK "VARCHAR(30) NOT NULL (TT.../TV...)"
        VARCHAR record_type "VARCHAR(30) NOT NULL: TEMPORARY_RESIDENCE | TEMPORARY_ABSENCE"
        INTEGER household_id FK "NOT NULL -> households.id (RESTRICT)"
        INTEGER resident_id FK "NOT NULL -> residents.id (RESTRICT)"
        VARCHAR permanent_address_or_destination "VARCHAR(255) NOT NULL"
        DATE start_date "NOT NULL"
        DATE end_date "NOT NULL (tu start_date tro di)"
        VARCHAR reason "VARCHAR(255) NULLABLE"
        VARCHAR status "VARCHAR(20) NOT NULL: ACTIVE | ENDED"
        INTEGER recorded_by FK "NOT NULL -> users.id (RESTRICT)"
        DATETIME created_at "NOT NULL"
        DATETIME updated_at "NOT NULL"
    }

    fee_types {
        INTEGER id PK
        VARCHAR code UK "VARCHAR(30) NOT NULL"
        VARCHAR name "VARCHAR(150) NOT NULL"
        VARCHAR fee_group "VARCHAR(20) NOT NULL: MANDATORY | VOLUNTARY"
        VARCHAR mandatory_subtype "VARCHAR(20) NULLABLE: SERVICE | MANAGEMENT | OTHER"
        INTEGER unit_price "NULLABLE (so duong, VND/m2/thang)"
        INTEGER suggested_amount "NULLABLE (so duong, VND)"
        DATE start_date "NOT NULL"
        DATE end_date "NOT NULL (tu start_date tro di)"
        VARCHAR status "VARCHAR(20) NOT NULL: OPEN | CLOSED"
        VARCHAR description "VARCHAR(500) NULLABLE"
        INTEGER created_by FK "NULLABLE -> users.id (SET NULL)"
        INTEGER updated_by FK "NULLABLE -> users.id (SET NULL)"
        DATETIME created_at "NOT NULL"
        DATETIME updated_at "NOT NULL"
    }

    billing_periods {
        INTEGER id PK
        VARCHAR period_code UK "VARCHAR(7) NOT NULL (YYYY-MM)"
        INTEGER month "NOT NULL (tu 1 den 12)"
        INTEGER year "NOT NULL (tu 2020 den 2100)"
        DATE due_date "NOT NULL"
        VARCHAR status "VARCHAR(20) NOT NULL: FINALIZED"
        VARCHAR notes "VARCHAR(255) NULLABLE"
        INTEGER created_by FK "NOT NULL -> users.id (RESTRICT)"
        DATETIME created_at "NOT NULL"
        DATETIME updated_at "NOT NULL"
    }

    invoices {
        INTEGER id PK
        INTEGER billing_period_id FK "NOT NULL -> billing_periods.id (RESTRICT)"
        INTEGER household_id FK "NOT NULL -> households.id (RESTRICT)"
        INTEGER previous_debt_snapshot "NOT NULL DEFAULT 0 (chi hien thi tham chieu)"
        INTEGER created_by FK "NULLABLE -> users.id (SET NULL)"
        DATETIME created_at "NOT NULL"
        DATETIME updated_at "NOT NULL"
    }

    invoice_items {
        INTEGER id PK
        INTEGER invoice_id FK "NOT NULL -> invoices.id (RESTRICT)"
        INTEGER fee_type_id FK "NOT NULL -> fee_types.id (RESTRICT)"
        VARCHAR fee_name_snapshot "VARCHAR(150) NOT NULL"
        NUMERIC area_sqm_snapshot "NUMERIC(8,2) NOT NULL"
        INTEGER unit_price_snapshot "NOT NULL"
        INTEGER amount "NOT NULL (khong am)"
    }

    payments {
        INTEGER id PK
        VARCHAR transaction_code UK "VARCHAR(30) NOT NULL (GD-/GDDG-)"
        VARCHAR receipt_code UK "VARCHAR(30) NULLABLE (BL-/BLDG-)"
        INTEGER household_id FK "NOT NULL -> households.id (RESTRICT)"
        VARCHAR payment_type "VARCHAR(20) NOT NULL: MANDATORY | VOLUNTARY"
        VARCHAR channel "VARCHAR(20) NOT NULL: ONLINE | DIRECT"
        INTEGER fee_type_id FK "NULLABLE -> fee_types.id (RESTRICT)"
        INTEGER amount "NOT NULL (so duong)"
        VARCHAR payment_method "VARCHAR(30) NOT NULL: CASH | BANK_TRANSFER | VIETQR"
        VARCHAR bank_ref_code UK "VARCHAR(50) NULLABLE"
        DATETIME transfer_time "NULLABLE"
        DATE payment_date "NOT NULL"
        VARCHAR proof_file "VARCHAR(255) NULLABLE"
        VARCHAR notes "VARCHAR(255) NULLABLE"
        VARCHAR status "VARCHAR(20) NOT NULL: PENDING | CONFIRMED | REJECTED"
        VARCHAR rejection_reason "VARCHAR(255) NULLABLE"
        INTEGER submitted_by FK "NOT NULL -> users.id (RESTRICT)"
        INTEGER confirmed_by FK "NULLABLE -> users.id (SET NULL)"
        DATETIME confirmed_at "NULLABLE"
        DATETIME created_at "NOT NULL"
        DATETIME updated_at "NOT NULL"
    }

    payment_allocations {
        INTEGER id PK
        INTEGER payment_id FK "NOT NULL -> payments.id (RESTRICT)"
        INTEGER invoice_id FK "NOT NULL -> invoices.id (RESTRICT)"
        INTEGER allocated_amount "NOT NULL (so duong)"
        DATETIME created_at "NOT NULL"
    }

    notifications {
        INTEGER id PK
        VARCHAR notif_code UK "VARCHAR(30) NOT NULL (TB...)"
        VARCHAR batch_code "VARCHAR(30) NULLABLE (BATCH-...)"
        INTEGER household_id FK "NOT NULL -> households.id (RESTRICT)"
        VARCHAR notif_type "VARCHAR(20) NOT NULL: MANDATORY | VOLUNTARY"
        INTEGER billing_period_id FK "NULLABLE -> billing_periods.id (RESTRICT)"
        INTEGER fee_type_id FK "NULLABLE -> fee_types.id (RESTRICT)"
        VARCHAR title "VARCHAR(200) NOT NULL"
        TEXT content "NOT NULL"
        DATE due_date "NULLABLE"
        VARCHAR bank_info "VARCHAR(250) NULLABLE"
        BOOLEAN is_read "NOT NULL DEFAULT 0"
        DATETIME read_at "NULLABLE"
        INTEGER created_by FK "NOT NULL -> users.id (RESTRICT)"
        DATETIME created_at "NOT NULL"
    }
```

> **Thiết kế không vòng lặp khóa ngoại (Zero Circular FK):** Bảng `households` **không** lưu cột vật lý `head_resident_id`; Chủ hộ đại diện được xác định nhất quán qua cờ `residents.is_head = True` kèm chỉ mục duy nhất cục bộ `uq_one_head_per_household` và thuộc tính `@property Household.head_resident`.

---

## 2. Bảng ánh xạ 14 bảng CSDL sang 05 phân hệ (`UC01`–`UC22`)

| STT | Tên bảng SQLite | Model Python | Phân hệ chính | Các Use Case liên quan & Vai trò nghiệp vụ |
| :-: | :--- | :--- | :--- | :--- |
| 1 | `users` | `User` | `auth` (TV1) | `UC01`–`UC04`: Xác thực phiên, đăng ký cư dân, đổi mật khẩu, đồng bộ liên hệ & khóa tự động khi hộ rời đi |
| 2 | `apartments` | `Apartment` | `residents` (TV2) | `UC05`, `UC06`, `UC11`, `UC13`: Danh mục căn hộ, diện tích sở hữu `area_sqm`, `@hybrid_property status` |
| 3 | `households` | `Household` | `residents` (TV2) | `UC05`, `UC06`, `UC10`, `UC11`, `UC13`–`UC22`: Sổ hộ khẩu gắn căn hộ, gốc cô lập dữ liệu Cư dân |
| 4 | `residents` | `Resident` | `residents` (TV2) | `UC02`, `UC07`–`UC11`: Nhân khẩu thường trú, tạm trú, tạm vắng (bắt buộc `date_of_birth` & `gender`; CCCD bắt buộc từ đủ 14 tuổi) |
| 5 | `household_histories` | `HouseholdHistory` | `residents` (TV2) | `UC06`, `UC10`: Nhật ký bất biến các biến động cấp hộ (`MOVE_OUT`, `CHANGE_HEAD`, `SPLIT`) |
| 6 | `resident_histories` | `ResidentHistory` | `residents` (TV2) | `UC06`–`UC08`, `UC10`: Nhật ký biến động nhân khẩu (`ADD`, `MOVE_OUT`, `DECEASED`, `SPLIT`) |
| 7 | `temporary_residences` | `TemporaryResidence` | `residents` (TV2) | `UC09`, `UC10`, `UC11`: Hồ sơ đăng ký tạm trú / khai báo tạm vắng có thời hạn |
| 8 | `fee_types` | `FeeType` | `fees` (TV3) | `UC12`, `UC13`, `UC17`, `UC19`, `UC21`, `UC22`: Danh mục phí bắt buộc & các đợt quỹ tự nguyện |
| 9 | `billing_periods` | `BillingPeriod` | `fees` (TV3) | `UC13`, `UC14`, `UC20`, `UC21`: Kỳ thu phí bắt buộc hằng tháng (`YYYY-MM` / `MM/YYYY`) |
| 10 | `invoices` | `Invoice` | `fees` / `payments` / `reports` | `UC13`, `UC15`, `UC16`, `UC18`, `UC20`, `UC21`: Phiếu phải thu theo hộ – kỳ (lược bỏ cột suy diễn) |
| 11 | `invoice_items` | `InvoiceItem` | `fees` / `reports` | `UC13`, `UC15`, `UC21`: Dòng chi tiết từng loại phí bắt buộc đã chốt cứng đơn giá trong kỳ |
| 12 | `payments` | `Payment` | `payments` (TV4) / `reports` | `UC15`–`UC22`: Giao dịch nộp phí bắt buộc & đóng góp tự nguyện theo đối soát 2 bước |
| 13 | `payment_allocations` | `PaymentAllocation` | `payments` (TV4) | `UC16`, `UC18`: Bảng phân bổ 1 giao dịch phí bắt buộc cho 1 hoặc nhiều kỳ hóa đơn (`invoices`) |
| 14 | `notifications` | `Notification` | `fees` (TV3) / `payments` (TV4) | `UC14`, `UC15`: Thông báo khoản thu In-app theo đợt `batch_code` gắn theo `household_id` |

---

## 3. SQL VIEW `v_invoice_summary` & Các `@hybrid_property`

Để tránh dư thừa dữ liệu và chống lệch số liệu giữa hóa đơn và giao dịch thanh toán, bảng `invoices` không lưu các cột tổng hợp. Thay vào đó:

- **SQL VIEW `v_invoice_summary`** (tự động tạo qua sự kiện `after_create` khi `db.create_all()`) sử dụng **03 truy vấn con độc lập (scalar subqueries)** nhằm triệt tiêu 100% lỗi nhân tích Descartes khi nối đồng thời `invoice_items` và `payment_allocations`:
  - `area_sqm_snapshot`: `COALESCE(MAX(invoice_items.area_sqm_snapshot), 0)`
  - `total_amount`: `COALESCE(SUM(invoice_items.amount), 0)` (chỉ tính phí kỳ hiện tại, không cộng `previous_debt_snapshot`)
  - `paid_amount`: tổng `payment_allocations.allocated_amount` của các giao dịch `payments.status = 'CONFIRMED'`
  - `pending_amount`: tổng `payment_allocations.allocated_amount` của các giao dịch `payments.status = 'PENDING'`
  - `due_date`: lấy trực tiếp từ `billing_periods.due_date`
  - `remaining_debt`: `MAX(0, total_amount - paid_amount)`
  - `available_debt`: `MAX(0, total_amount - paid_amount - pending_amount)`
  - `status` theo đúng thứ tự ưu tiên:
    1. `'PAID'` khi `total_amount > 0` và `paid_amount >= total_amount`
    2. `'PENDING'` khi `paid_amount < total_amount` và `pending_amount > 0`
    3. `'PARTIAL'` khi `paid_amount > 0` và `paid_amount < total_amount` và `pending_amount = 0`
    4. `'UNPAID'` trong các trường hợp còn lại.
- **Trên ORM (`app/models.py`):**
  - `Invoice` cài đặt `@hybrid_property` + `.expression` cho toàn bộ 8 thuộc tính trên, giúp truy vấn `Invoice.query.filter(Invoice.status == 'UNPAID')` chạy mượt ở cả Python lẫn SQL.
  - `Apartment.status` là `@hybrid_property` kiểm tra tồn tại hộ `ACTIVE` (`OCCUPIED` / `VACANT`).
  - `FeeType.is_effective_open` (`status == 'OPEN' AND end_date >= date.today()`) và `TemporaryResidence.is_effective_active` (`status == 'ACTIVE' AND end_date >= date.today()`).

---

## 4. SQLite `TRIGGER` bảo vệ toàn vẹn liên bảng

Hệ thống tự động cài đặt 06 Trigger SQLite qua `after_create`:

| Tên Trigger | Bảng & Sự kiện | Mục đích bảo vệ |
| :--- | :--- | :--- |
| `trg_payment_allocations_validate_insert` | `payment_allocations` (`BEFORE INSERT`) | Chặn phân bổ nếu giao dịch không phải `MANDATORY`, chặn phân bổ chéo hộ gia đình (`payments.household_id != invoices.household_id`), và chặn thu lố vượt `total_amount` với giao dịch `CONFIRMED`. |
| `trg_payment_allocations_validate_update` | `payment_allocations` (`BEFORE UPDATE`) | Thực thi đầy đủ các chốt chặn tương tự khi cập nhật dòng phân bổ. |
| `trg_payments_validate_confirm_overpay` | `payments` (`BEFORE UPDATE OF status`) | Chặn phê duyệt (`PENDING` → `CONFIRMED`) tại `UC18` nếu tổng tiền đã xác nhận sau khi cộng thêm vượt quá `total_amount` của bất kỳ hóa đơn nào trong `payment_allocations`. |
| `trg_users_validate_resident_household_insert` | `users` (`BEFORE INSERT`) | Ép tài khoản `RESIDENT` mới tạo phải có `users.household_id == residents.household_id`. |
| `trg_users_validate_resident_household_update` | `users` (`BEFORE UPDATE`) | Giữ nhất quán `users.household_id == residents.household_id` đối với tài khoản đang hoạt động (`is_active = 1`) hoặc khi thay đổi liên kết. |
| `trg_residents_block_split_active_user` | `residents` (`BEFORE UPDATE OF household_id`) | Tại `UC06` Tách hộ: bắt buộc vô hiệu hóa (`is_active = 0`) tài khoản Cư dân cũ trước khi chuyển nhân khẩu sang hộ mới, nhờ đó giữ nguyên lịch sử kiểm toán hộ cũ mà không kẹt khóa ngoại. |

---

## 5. Tổng hợp `CheckConstraint`, Partial Unique Indexes & B-Tree Indexes

### 5.1. Ràng buộc kiểm tra miền giá trị (`CheckConstraint`)
- **`users`:** `ck_users_role`, `ck_users_role_links` (`BQT` không gắn hộ/nhân khẩu; `RESIDENT` bắt buộc gắn cả `household_id` và `resident_id`), `ck_users_active_deactivated_pair` (`is_active = 0` phải có `deactivated_at`).
- **`households`:** `ck_households_status`, `ck_households_move_out_pair` (`ACTIVE` thì `move_out_date IS NULL`; `MOVED_OUT` phải có `move_out_date`).
- **`residents`:** `ck_residents_gender`, `ck_residents_status`, `ck_residents_temp_not_head` (khách `TEMPORARY_RESIDENCE` không thể làm Chủ hộ).
- **`billing_periods`:** `ck_billing_periods_month`, `ck_billing_periods_year`, `ck_billing_periods_code_format` (`period_code = printf('%04d-%02d', year, month)`).
- **`payments`:** `ck_payments_fee_type_by_group` (`VOLUNTARY` bắt buộc có `fee_type_id`, `MANDATORY` phải `NULL`), `ck_payments_confirmed_audit` (`CONFIRMED` bắt buộc có `receipt_code`, `confirmed_by`, `confirmed_at`), `ck_payments_rejected_audit` (`REJECTED` bắt buộc có `rejection_reason` khác rỗng, `confirmed_by`, `confirmed_at`), `ck_payments_online_fields` (`ONLINE` bắt buộc có `bank_ref_code`, `transfer_time`, phương thức `BANK_TRANSFER` hoặc `VIETQR`).
- **`notifications`:** `ck_notifications_read_pair` (`is_read = 1` phải có `read_at`), `ck_notifications_source_by_type` (`MANDATORY` gắn `billing_period_id`; `VOLUNTARY` gắn `fee_type_id`).

### 5.2. Partial Unique Indexes (`sqlite_where`) & Unique Constraints
| Tên Index / Constraint | Bảng (`Cột`) | Điều kiện / Quy tắc |
| :--- | :--- | :--- |
| `uq_active_household_per_apartment` | `households (apartment_id)` | `status = 'ACTIVE'` |
| `uq_one_head_per_household` | `residents (household_id)` | `is_head = 1 AND residence_status IN ('PERMANENT', 'TEMPORARY_ABSENCE')` |
| `uq_active_resident_cccd` | `residents (cccd)` | `cccd IS NOT NULL AND residence_status IN ('PERMANENT', 'TEMPORARY_RESIDENCE', 'TEMPORARY_ABSENCE')` |
| `uq_active_resident_account_per_household` | `users (household_id)` | `role = 'RESIDENT' AND is_active = 1 AND household_id IS NOT NULL` |
| `uq_active_resident_account_per_resident` | `users (resident_id)` | `role = 'RESIDENT' AND is_active = 1 AND resident_id IS NOT NULL` |
| `uq_open_fee_name_per_group` | `fee_types (fee_group, name)` | `status = 'OPEN'` |
| `uq_payments_bank_ref_not_null` | `payments (bank_ref_code)` | `bank_ref_code IS NOT NULL` |
| `uq_payments_receipt_not_null` | `payments (receipt_code)` | `receipt_code IS NOT NULL` |
| `uq_residents_id_household` | `residents (id, household_id)` | `UniqueConstraint` khóa định danh cặp nhân khẩu – hộ |
| `uq_billing_period_year_month`, `uq_invoice_period_household`, `uq_invoice_item_fee`, `uq_payment_allocation_pair` | `billing_periods`, `invoices`, `invoice_items`, `payment_allocations` | `UniqueConstraint` chống chốt trùng kỳ thu và phân bổ trùng |

### 5.3. B-Tree Indexes phục vụ tra cứu & báo cáo hiệu năng cao
- `households (apartment_id, status)` · `residents (household_id, residence_status)`
- `invoices (billing_period_id)` · `invoices (household_id)`
- `payment_allocations (payment_id)` · `payment_allocations (invoice_id)`
- `payments (household_id, status)` · `payments (payment_type, status)`
- `notifications (household_id, is_read)` · `notifications (batch_code)`

---

## 6. Quy ước nghiệp vụ liên phân hệ quan trọng

1. **Tái sử dụng `resident_id` khi đăng ký Tạm trú (`UC09`) & hiển thị `UC11`:**
   - Khi một nhân khẩu đang `PERMANENT` tại căn hộ A đến lưu trú tạm trú có thời hạn tại căn hộ B trong cùng chung cư BlueMoon, `UC09` tạo bản ghi `TemporaryResidence (record_type='TEMPORARY_RESIDENCE', household_id=B, resident_id=r.id)` mà **không** nhân bản dòng `Resident` gây trùng `cccd`.
   - Thuộc tính `Household.active_members` tự động hợp nhất nhân khẩu gốc của hộ với các khách tạm trú còn hiệu lực trong `hosted_temp_records` (khử trùng theo `resident.id`), giúp `UC11` và sĩ số hộ luôn chính xác.
   - Khi kết thúc hồ sơ tạm trú/tạm vắng, gọi `temp_record.end_record()` để cập nhật nguyên tử trạng thái hồ sơ và tự trả `TEMPORARY_ABSENCE` về `PERMANENT` (hoặc `TEMPORARY_RESIDENCE` vãng lai về `MOVED_OUT`).
2. **Phân bổ số tiền thực thu theo loại phí cho báo cáo `UC21`:**
   - Vì một giao dịch `Payment` có thể thanh toán một phần hóa đơn gồm nhiều loại phí bắt buộc (`Phí dịch vụ`, `Phí quản lý`), `UC21` gọi trực tiếp `invoice.allocated_paid_by_fee_type()` để chia `paid_amount` theo tỷ trọng từng `InvoiceItem` và dồn phần chênh lệch làm tròn vào khoản cuối, đảm bảo tổng các loại phí khớp từng đồng với `invoice.paid_amount`.
