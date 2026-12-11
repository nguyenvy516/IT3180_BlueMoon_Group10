"""Cấu hình trung tâm của ứng dụng BlueMoon v1.0."""

import os
from datetime import timedelta
from dotenv import load_dotenv

BASE_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
load_dotenv(os.path.join(BASE_DIR, ".env"))


class Config:
    """Cấu hình mặc định nạp từ biến môi trường và quy chuẩn SRS BlueMoon v1.0."""

    BASE_DIR = BASE_DIR
    INSTANCE_DIR = os.path.join(BASE_DIR, "instance")
    DEFAULT_DB_PATH = os.path.join(INSTANCE_DIR, "bluemoon.db")

    SECRET_KEY = os.getenv("SECRET_KEY", "bluemoon-dev-secret-change-in-prod")
    SQLALCHEMY_DATABASE_URI = (
        os.getenv("DATABASE_URL") or f"sqlite:///{DEFAULT_DB_PATH}"
    )
    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Phiên làm việc tự động hết hạn sau 30 phút không thao tác (SRS Mục 4.1)
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = "Lax"
    SESSION_TIMEOUT_MINUTES = max(1, int(os.getenv("SESSION_TIMEOUT_MINUTES", "30")))
    PERMANENT_SESSION_LIFETIME = timedelta(minutes=SESSION_TIMEOUT_MINUTES)

    # Băm mật khẩu bcrypt cost factor >= 10 (SRS Mục 4.1)
    BCRYPT_LOG_ROUNDS = max(10, int(os.getenv("BCRYPT_LOG_ROUNDS", "12")))

    # Tải lên ảnh minh chứng chuyển khoản (JPG, JPEG, PNG, PDF; tối đa 5 MB)
    # Lưu ngoài thư mục static để bắt buộc kiểm tra phân quyền (BQT / đúng chủ hộ)
    UPLOAD_FOLDER = os.path.join(INSTANCE_DIR, "uploads")
    MAX_UPLOAD_MB = max(1, int(os.getenv("MAX_UPLOAD_MB", "5")))
    MAX_CONTENT_LENGTH = MAX_UPLOAD_MB * 1024 * 1024
    ALLOWED_UPLOAD_EXTENSIONS = {"jpg", "jpeg", "png", "pdf"}

    # Tài khoản nhận phí của Ban quản trị (dùng cho thông báo & VietQR)
    BQT_BANK_ID = os.getenv("BQT_BANK_ID", "TCB")
    BQT_BANK_NAME = os.getenv("BQT_BANK_NAME", "Techcombank")
    BQT_ACCOUNT_NO = os.getenv("BQT_ACCOUNT_NO", "190388889999")
    BQT_ACCOUNT_NAME = os.getenv("BQT_ACCOUNT_NAME", "BAN QUAN TRI CHUNG CU BLUEMOON")

    # Giới hạn tần suất đăng nhập chống dò mật khẩu (Flask-Limiter)
    RATELIMIT_STORAGE_URI = "memory://"
    RATELIMIT_HEADERS_ENABLED = True
