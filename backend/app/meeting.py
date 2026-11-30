"""Link phòng họp video cho lịch xem trực tuyến (Jitsi Meet).

HomeMatch không tự làm gọi video (D-07): mỗi lịch online có một phòng Jitsi
riêng tên `homematch-<mã lịch>`, hai bên mở cùng một link.

Từ 2023 máy chủ công khai meet.jit.si bắt người vào đầu tiên đăng nhập
(Google/GitHub/Facebook) mới mở được phòng, nên mặc định dùng máy chủ Jitsi
công khai không đòi đăng nhập. `HOMEMATCH_MEETING_BASE_URL` đổi máy chủ (ví dụ
máy chủ Jitsi tự dựng). Link được dựng lại lúc đọc từ mã lịch, nên đổi biến môi
trường thì cả lịch cũ cũng theo máy chủ mới.
"""
from __future__ import annotations

import os

DEFAULT_MEETING_BASE_URL = "https://jitsi.riot.im"


def meeting_base_url() -> str:
    value = (os.getenv("HOMEMATCH_MEETING_BASE_URL") or DEFAULT_MEETING_BASE_URL).strip().rstrip("/")
    if not value.startswith("https://") or len(value) <= len("https://"):
        raise ValueError("HOMEMATCH_MEETING_BASE_URL phải là địa chỉ https://, ví dụ https://jitsi.riot.im")
    return value


def meeting_url(viewing_id: str, mode: str | None) -> str | None:
    """Link phòng họp của một lịch; lịch xem trực tiếp không có link."""
    if mode != "online":
        return None
    return f"{meeting_base_url()}/homematch-{viewing_id}"
