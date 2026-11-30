#!/bin/sh
# Khởi tạo schema + catalog (idempotent), đồng bộ mật khẩu 4 tài khoản seed từ biến
# HOMEMATCH_PASSWORD_*, rồi chạy API. Public mode từ chối khởi động nếu mật khẩu yếu.
set -eu
python -m backend.manage setup
python -m backend.manage seed-users --rotate-passwords
exec python -m uvicorn backend.app.main:app --host 0.0.0.0 --port "${PORT:-8000}" \
    --workers 1 --proxy-headers --forwarded-allow-ips="*" --no-access-log --log-config backend/logging.json
