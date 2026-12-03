"""Live chat between a renter and a landlord, with smart handover from the AI.

Starting a conversation copies a handover context: the renter's confirmed needs
(never income, the exact ratio or loan terms), the room, and the recent AI chat
turns, all PII-masked. Messages are polled; delivery is in-app only. A landlord
only sees conversations about their own rooms.
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timezone
from uuid import uuid4

from .models import DomainError

# Đơn vị tiền theo sau một dãy số: dãy đó là số tiền, không phải SĐT/số tài khoản. Chỉ nhận
# đơn vị rõ ràng: "đ" phải đứng riêng (không phải "đ/c" = địa chỉ), không nhận "dong"/"k"/"tr"
# không dấu vì "0912345678 dong y" (đồng ý) hay "zalo 0903123456k" là SĐT thật.
_CURRENCY_AFTER = re.compile(r"\s*(?:₫|đồng\b(?!\s*ý)|vnd\b|vnđ|triệu|trieu\b|nghìn|ngàn|đ(?=$|[\s.,;:!?)/-](?!c\b)))", re.I)
# Đuôi số tiền là một cụm RIÊNG trong khớp: sau khoảng trắng, nhóm đầu không bắt đầu bằng 0
# ("05 30.000.000"); SĐT viết chấm "0912.345.678" không có đuôi như vậy.
_THOUSAND_TAIL = re.compile(r"\s[1-9]\d{0,2}(?:[.,]\d{3}){2,}$")
ACCOUNT_NUMBER = re.compile(r"(?<!\d)\d{9,16}(?!\d)")
EMAIL = re.compile(r"[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}")
# SĐT Việt Nam: di động = (0|+84|84) + đầu số 3/5/7/8/9 + 8 chữ số; bàn = (0|+84) + 2x + 8 chữ số.
# Cho phép dấu cách/chấm/gạch ngang giữa các chữ số. Đòi đầu số hợp lệ để "phòng 002 2.950.000 ₫"
# hay "phòng 05 3.000.000 ₫" không bị coi là SĐT (trước đây cả số tiền bị che).
PHONE = re.compile(r"(?<![\d.,])(?:\+84|84|0)[ .-]?(?:[35789](?:[ .-]?\d){8}|2\d(?:[ .-]?\d){8})(?![\d]|[.,]\d)")


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _phone_unless_money(match: re.Match) -> str:
    """SĐT hợp lệ luôn bị che; chỉ tha khi đuôi khớp là số tiền viết nhóm nghìn bằng chấm/phẩy
    ("phòng 05 30.000.000 ₫") VÀ theo sau là đơn vị tiền rõ ràng — chặt để không lọt SĐT thật."""
    value = match.group(0)
    if _THOUSAND_TAIL.search(value) and _CURRENCY_AFTER.match(match.string, match.end()):
        return value
    return "[SĐT đã che]"


def _account_unless_money(match: re.Match) -> str:
    """Dãy 9-16 chữ số liền là số tài khoản, trừ khi theo sau là đơn vị tiền ("1000000000 đ")."""
    if _CURRENCY_AFTER.match(match.string, match.end()):
        return match.group(0)
    return "[số đã che]"


def mask_pii(text: str) -> str:
    """Contact details and account-like numbers never reach logs, audit views or handover context."""
    text = EMAIL.sub("[email đã che]", text)
    text = PHONE.sub(_phone_unless_money, text)
    return ACCOUNT_NUMBER.sub(_account_unless_money, text)


def needs_summary(profile: dict | None) -> dict | None:
    if not profile:
        return None
    return {key: profile.get(key) for key in ("city", "area", "room_type", "min_bedrooms", "must_amenities",
                                              "preferences", "max_monthly_cost_vnd")
            if profile.get(key) not in (None, [])} | {"people": (profile.get("scenario") or {}).get("people")}


def start(repo, renter_id: str, landlord_id: str, room_id: str | None, session_id: str | None,
          context: dict) -> dict:
    existing = repo.db.execute("SELECT * FROM hm_conversations WHERE renter_id=? AND landlord_id=? AND "
                               + ("room_id=?" if room_id else "room_id IS NULL"),
                               (renter_id, landlord_id, *([room_id] if room_id else []))).fetchone()
    if existing:
        return dict(existing)
    now = utc_now()
    conversation_id = str(uuid4())
    with repo.db:
        repo.db.execute("INSERT INTO hm_conversations(id,renter_id,landlord_id,room_id,session_id,status,context_json,"
                        "created_at,last_message_at) VALUES(?,?,?,?,?,'open',?,?,?)",
                        (conversation_id, renter_id, landlord_id, room_id, session_id,
                         json.dumps(context, ensure_ascii=False), now, now))
        repo.db.execute("INSERT INTO hm_messages VALUES(?,?,?,?,?,?)",
                        (str(uuid4()), conversation_id, "system", "system",
                         "Khách chuyển từ trợ lý AI sang trò chuyện trực tiếp. Ngữ cảnh đã được chuyển kèm "
                         "(nhu cầu đã xác nhận, phòng quan tâm, các lượt chat gần nhất đã che thông tin liên hệ).",
                         now))
    return get(repo, conversation_id)


def get(repo, conversation_id: str) -> dict:
    row = repo.db.execute("SELECT * FROM hm_conversations WHERE id=?", (conversation_id,)).fetchone()
    if row is None:
        raise DomainError("not_found", "Không tìm thấy cuộc trò chuyện.", 404)
    return dict(row)


def authorize(conversation: dict, actor) -> str:
    """Returns the actor's side; anyone else gets the same 404 as a missing conversation."""
    if actor.role == "renter" and conversation["renter_id"] == actor.id:
        return "renter"
    if actor.role == "owner" and conversation["landlord_id"] == actor.id:
        return "landlord"
    raise DomainError("not_found", "Không tìm thấy cuộc trò chuyện.", 404)


def projection(repo, conversation: dict, side: str | None) -> dict:
    read_at = conversation.get(f"{side}_read_at") if side else None
    other = "owner" if side == "renter" else "renter"
    unread = repo.db.execute("SELECT COUNT(*) AS n FROM hm_messages WHERE conversation_id=? AND sender_role=? "
                             "AND created_at>?", (conversation["id"], other, read_at or "")).fetchone()["n"]
    # Cuộc trò chuyện chủ nhà chưa mở lần nào tính là 1 chưa đọc, kể cả khi mới
    # chỉ có dòng hệ thống: biểu tượng tin nhắn thay cho thông báo "khách muốn trao đổi".
    if side == "landlord" and not read_at and unread == 0:
        unread = 1
    return {**{key: conversation[key] for key in ("id", "renter_id", "landlord_id", "room_id", "session_id",
                                                 "status", "created_at", "last_message_at", "first_response_at")},
            "context": json.loads(conversation["context_json"]), "unread": unread}


def unread_total(repo, actor) -> int:
    """Tổng tin chưa đọc của một người (biểu tượng tin nhắn trên thanh đầu).
    Một câu SQL cho cả hộp thư, không đếm từng cuộc (Neon ~50–400 ms mỗi lượt)."""
    side, column, other = {"renter": ("renter", "renter_id", "owner"),
                           "owner": ("landlord", "landlord_id", "renter")}.get(actor.role, (None, None, None))
    if side is None:
        return 0
    messages_unread = repo.db.execute(
        f"SELECT COUNT(*) AS n FROM hm_messages m JOIN hm_conversations c ON m.conversation_id=c.id "
        f"WHERE c.{column}=? AND m.sender_role=? AND m.created_at>COALESCE(c.{side}_read_at,'')",
        (actor.id, other)).fetchone()["n"]
    if side != "landlord":
        return messages_unread
    fresh = repo.db.execute(
        "SELECT COUNT(*) AS n FROM hm_conversations c WHERE c.landlord_id=? AND c.landlord_read_at IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM hm_messages m WHERE m.conversation_id=c.id AND m.sender_role='renter')",
        (actor.id,)).fetchone()["n"]
    return messages_unread + fresh


def messages(repo, conversation_id: str, after: str | None = None) -> list[dict]:
    rows = repo.db.execute("SELECT id,sender_id,sender_role,body,created_at FROM hm_messages WHERE conversation_id=? "
                           "AND created_at>? ORDER BY created_at,id", (conversation_id, after or ""))
    return [dict(row) for row in rows]


def send(repo, conversation: dict, actor, side: str, body: str) -> dict:
    text = body.strip()
    if not text or len(text) > 2000:
        raise DomainError("invalid_message", "Tin nhắn cần có 1–2000 ký tự.", 422)
    if conversation["status"] != "open":
        raise DomainError("conversation_closed", "Cuộc trò chuyện đã đóng.", 409)
    now = utc_now()
    message = {"id": str(uuid4()), "sender_id": actor.id, "sender_role": actor.role, "body": text, "created_at": now}
    with repo.db:
        repo.db.execute("INSERT INTO hm_messages VALUES(?,?,?,?,?,?)",
                        (message["id"], conversation["id"], actor.id, actor.role, text, now))
        repo.db.execute(f"UPDATE hm_conversations SET last_message_at=?,{side}_read_at=? WHERE id=?",
                        (now, now, conversation["id"]))
        if side == "landlord" and not conversation["first_response_at"]:
            repo.db.execute("UPDATE hm_conversations SET first_response_at=? WHERE id=? AND first_response_at IS NULL",
                            (now, conversation["id"]))
    return message


def last_messages(repo, column: str, user_id: str) -> dict[str, dict]:
    """Tin cuối của mọi cuộc trò chuyện của một người, theo mã cuộc (dòng xem
    trước trong danh sách chat). Cùng nội dung người đó đã đọc được trong thread."""
    rows = repo.db.execute(
        f"SELECT m.conversation_id, m.sender_role, m.body, m.created_at FROM hm_messages m "
        f"JOIN hm_conversations c ON c.id=m.conversation_id WHERE c.{column}=? "
        "AND m.created_at=(SELECT MAX(x.created_at) FROM hm_messages x WHERE x.conversation_id=m.conversation_id) "
        "ORDER BY m.created_at, m.id", (user_id,))
    return {row["conversation_id"]: {"sender_role": row["sender_role"], "body": row["body"][:160],
                                     "created_at": row["created_at"]} for row in rows}


def mark_read(repo, conversation_id: str, side: str):
    with repo.db:
        repo.db.execute(f"UPDATE hm_conversations SET {side}_read_at=? WHERE id=?", (utc_now(), conversation_id))


def handover_report(repo) -> dict:
    """Landlord responsiveness for the admin console: response rate and median first-response time."""
    rows = [dict(row) for row in repo.db.execute("SELECT id,landlord_id,created_at,first_response_at,status "
                                                 "FROM hm_conversations ORDER BY created_at DESC")]
    by_landlord: dict[str, dict] = {}
    for row in rows:
        minutes = None
        if row["first_response_at"]:
            delta = datetime.fromisoformat(row["first_response_at"]) - datetime.fromisoformat(row["created_at"])
            minutes = round(delta.total_seconds() / 60, 1)
        row["response_minutes"] = minutes
        stats = by_landlord.setdefault(row["landlord_id"], {"landlord_id": row["landlord_id"], "conversations": 0,
                                                            "answered": 0, "minutes": []})
        stats["conversations"] += 1
        if minutes is not None:
            stats["answered"] += 1
            stats["minutes"].append(minutes)
    summary = []
    for stats in by_landlord.values():
        values = sorted(stats.pop("minutes"))
        stats["response_rate"] = round(stats["answered"] / stats["conversations"], 3)
        stats["median_response_minutes"] = values[len(values) // 2] if values else None
        summary.append(stats)
    return {"landlords": sorted(summary, key=lambda item: item["landlord_id"]), "conversations": rows}
