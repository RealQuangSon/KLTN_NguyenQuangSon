from __future__ import annotations

import calendar
import json
from urllib.parse import urlencode
import hashlib
import os
import re
import sqlite3
import time
from uuid import uuid4
from datetime import date, datetime, timedelta, timezone
from uuid import uuid4
from pathlib import Path
from threading import RLock
from typing import TypedDict
from pydantic import ValidationError

os.environ.setdefault("LANGGRAPH_STRICT_MSGPACK", "true")

from langgraph.checkpoint.sqlite import SqliteSaver
from langgraph.graph import END, START, StateGraph

from .agent_budget import SessionTurnBudget
from .agent_capability import Resource, require, require_session_role
from .agent_guard import (PROVIDER_FALLBACK_CODES, mention_room_id,
                          provider_fallback_reply, quarantine_reply, redact, redact_tree,
                          resolve_model_room_ref, resolve_room_reference, screen_injection,
                          viewing_intent,
                          viewing_prep_missing_room_reply)
from .agent_provenance import stamp
from .agent_loop import (apply_explicit_budget, SUMMARY_SYSTEM_PROMPT, SAFE_REPLY, confirm_data, confirm_template, fast_path_reply,
                         no_match_scope, relax_option_count, run_turn as run_agent_turn, SPECIFIC_ROOM_REFERENCE,
                         _relaxation_clarification)
from .agents import ToolBox
from . import advisor, auth, automation, conversations, copilot, geocode, handbook, input_analyst, listings, media, memory, notifications, pms, promotions, routes_map, trust
from .catalog import Catalog, StoredCatalog
from .catalog import distance_m as catalog_distance_m
from .costs import estimate_cost, estimate_with_affordability, income_housing_levels
from .interpreter import (DemoInterpreter, OpenAIInterpreter, Interpreter, budget_hint, fixed_intent,
                          income_amount, income_question, income_without_budget, make_interpreter, redact, relative_budget,
                          rent_budget_hint, strip_income, NEAR_PLACE)
from .meeting import meeting_url
from .locations import MERGED_INTO_HCM, address_line, city_for_area, find_unsupported_city, resolve_place
from .models import (AMENITY_KEYS, Actor, CatalogStatus, CostRequest, Destination,
                     DomainError, DraftPatch, DraftProfile, Profile, RoomInput, RoomUpdate, Scenario,
                     SimulationRequest, redact_destination)
from .repository import Repository, run_status_for
from .organizations import record_audit
from .operations import Metrics

# HN-08 (sửa lỗi do eval bắt được): đồng bộ với AMENITY_KEYS (LF-04 đủ 19 khóa) —
# trước đây graph chỉ nhận 9 khóa cũ nên làm rơi wifi/elevator/kitchen/loft…
AMENITIES = set(AMENITY_KEYS)


CHAT_RETENTION_DAYS = int(os.getenv("HOMEMATCH_CHAT_RETENTION_DAYS", "90"))

# Value written to the legacy hm_sessions.manager_id column (NOT NULL since v1,
# so the column stays). It backs no permission decision: sessions are authorized
# per record via owner_id (renter) and room ownership (landlord). Fixed value is
# a demo rule; production would use a trusted assignment table.
LEGACY_ASSIGNEE = "unassigned"

# Vòng đời lịch xem — nguồn duy nhất của các chuyển trạng thái
# hợp lệ. {from: {to: vai trò được phép}}. Vai trò: "renter" (người thuê),
# "handler" (chủ nhà với tin của chủ nhà, admin với tin điều phối).
VIEWING_TRANSITIONS: dict[str, dict[str, str]] = {
    # Sửa lỗi 3 (08/11): confirmed → reschedule_proposed CHỈ bên xử lý (người
    # thuê không tự dời lịch rồi tự duyệt); renter đổi giờ lịch confirmed đi
    # đường riêng về requested (chờ bên xử lý xác nhận lại); accept trên
    # reschedule_proposed chỉ renter và chỉ khi đề xuất do bên xử lý tạo.
    "requested": {"confirmed": "handler", "declined": "handler",
                  "reschedule_proposed": "handler", "cancelled": "renter"},
    "reschedule_proposed": {"confirmed": "renter", "cancelled": "renter",
                            "requested": "renter"},
    "confirmed": {"completed": "handler", "no_show": "handler",
                  "cancelled": "renter", "reschedule_proposed": "handler",
                  "requested": "renter"},
}
VIEWING_STATUSES = ("requested", "confirmed", "declined", "cancelled",
                    "reschedule_proposed", "completed", "no_show")
TIME_SLOTS = ("morning", "afternoon", "evening")
VN_TZ = timezone(timedelta(hours=7))


def _time_slot_for(moment: str | datetime) -> str:
    """Khung giờ (giờ Việt Nam, UTC+7) của một thời điểm có múi giờ."""
    value = datetime.fromisoformat(moment) if isinstance(moment, str) else moment
    hour = value.astimezone(timezone(timedelta(hours=7))).hour
    return "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"


# E-05: lý do báo cáo tin — danh sách cố định, câu chữ tự viết.
REPORT_REASONS = ("scam_suspect", "already_rented", "wrong_info", "duplicate",
                  "contact_missing", "other")

# Lifecycle of handoff support tickets (hm_support), mirroring the PMS
# TICKET_TRANSITIONS pattern. Reopening a resolved ticket is allowed.
SUPPORT_TRANSITIONS = {
    "requested": frozenset({"in_progress", "resolved"}),
    "in_progress": frozenset({"resolved"}),
    "resolved": frozenset({"in_progress"}),
}

# Loan what-if card labels (AG-02); used by the graph finance node and the
# finance agent's simulate_loan tool.
SIMULATION_LABEL = "Mô phỏng vay qua chat"
LOAN_BAND_VI = {"phu_hop": "trong mức khuyến nghị", "can_nhac": "cần cân nhắc",
                "vuot": "vượt mức khuyến nghị", "chua_ro": "chưa rõ"}


class ChatState(TypedDict, total=False):
    session_id: str
    actor: Actor
    text: str
    intent: str | None
    extraction: dict
    budget_hint: int | None
    # AG-02: tiền tương đối parse từ câu GỐC (trước redact) — key phải khai
    # báo trong schema, LangGraph mới giữ lại khi invoke.
    relative_budget: dict | None
    # UX-01/03: khoảng tiền, diện tích, "rẻ nhất" đọc từ câu gốc (chỉ số liệu, không
    # giữ nguyên văn vì state có thể vào checkpoint).
    needs_extras: dict | None
    cost_input: dict | None
    response: dict
    provenance: dict
    toolbox: ToolBox


class RecommendationState(TypedDict, total=False):
    run_id: str
    items: list[dict]
    diagnostics: dict


class HomeMatchService:
    """Single-process MVP. API permissions live here, outside the LLM and graph."""

    def __init__(self, db_path: str | Path = ".local/homematch.sqlite",
                 catalog: Catalog | None = None, interpreter: Interpreter | None = None):
        self.lock = RLock()
        # Kiểm chứng tin cache theo catalog.version.
        self._trust = trust.TrustChecker()
        # MP-01: chỉ đường căn → điểm neo (cache/hạn mức trong process).
        self.router = routes_map.Router.from_env()
        # LOC-001: tra địa danh ngoài danh mục (HOMEMATCH_GEOCODER; test đặt off).
        self.geocoder = geocode.Geocoder.from_env()
        self.metrics = Metrics()
        self.repo = None
        self.checkpoint_connection = None
        self.matching_method = os.getenv("HOMEMATCH_MATCHING_METHOD", "B1")
        if self.matching_method not in {"B1", "P"}:
            raise ValueError("HOMEMATCH_MATCHING_METHOD must be B1 or P")
        # Bên xử lý lịch xem tin cào: concierge (mặc định, admin điều phối) hoặc
        # landlord (demo: giao cho tài khoản chủ nhà demo gắn với tin, owner1/owner2).
        self.crawled_viewing_handler = os.getenv("HOMEMATCH_CRAWLED_VIEWING_HANDLER", "concierge").strip().lower()
        if self.crawled_viewing_handler not in {"concierge", "landlord"}:
            raise ValueError("HOMEMATCH_CRAWLED_VIEWING_HANDLER must be concierge or landlord")
        try:
            self._initialize(db_path, catalog, interpreter)
        except Exception:
            self.close()
            raise

    def _initialize(self, db_path: str | Path, catalog: Catalog | None, interpreter: Interpreter | None):
        self.repo = Repository(db_path)
        if self.repo.db.postgres:
            from psycopg.rows import dict_row
            from langgraph.checkpoint.postgres import PostgresSaver
            from psycopg_pool import ConnectionPool
            # A checked pool, not one long-lived session: hosted PostgreSQL (Neon
            # scale-to-zero) drops idle sessions, and the pool replaces them on checkout.
            self.checkpoint_connection = ConnectionPool(
                str(db_path), min_size=1, max_size=2, open=True, check=ConnectionPool.check_connection,
                kwargs={"autocommit": True, "row_factory": dict_row, "prepare_threshold": 0})
            self.checkpointer = PostgresSaver(self.checkpoint_connection)
        else:
            checkpoint_path = str(db_path) + ".checkpoints.sqlite" if str(db_path) != ":memory:" else ":memory:"
            self.checkpoint_connection = sqlite3.connect(checkpoint_path, check_same_thread=False)
            self.checkpointer = SqliteSaver(self.checkpoint_connection)
        self.checkpointer.setup()
        initial_path = os.getenv("HOMEMATCH_CATALOG_PATH")
        self.catalog = catalog or StoredCatalog(self.repo, Catalog(Path(initial_path)) if initial_path else None)
        embedding_mode = os.getenv("HOMEMATCH_EMBEDDING_MODE", "disabled")
        if embedding_mode not in {"disabled", "openai"}:
            raise ValueError("HOMEMATCH_EMBEDDING_MODE must be disabled or openai")
        if embedding_mode == "openai" and not self.repo.db.postgres:
            raise ValueError("Live embeddings require PostgreSQL/pgvector")
        if embedding_mode == "openai":
            from .semantic import OpenAIEmbeddings, PostgresSemantic
            self.catalog.semantic_scorer = PostgresSemantic(self.repo, self.catalog, OpenAIEmbeddings(
                dimensions=int(os.getenv("HOMEMATCH_EMBEDDING_DIMENSIONS", "1536")),
                on_usage=self.metrics.embedding_usage),
                on_lookup=self.metrics.semantic_query)
            self.catalog.alpha = float(os.getenv("HOMEMATCH_SEMANTIC_ALPHA", ".3"))
            if not 0 <= self.catalog.alpha <= 1:
                raise ValueError("HOMEMATCH_SEMANTIC_ALPHA must be in [0,1]")
        self.interpreter = interpreter or make_interpreter()
        # HN-06: ngân sách theo LƯỢT CHAT cần AI + trần chi phí USD của phiên.
        try:
            budget_limit = int(os.getenv("HOMEMATCH_SESSION_TURN_BUDGET", "60"))
        except ValueError:
            raise ValueError("HOMEMATCH_SESSION_TURN_BUDGET must be an integer") from None
        try:
            cost_cap = float(os.getenv("HOMEMATCH_SESSION_COST_CAP_USD", "0.05"))
        except ValueError:
            raise ValueError("HOMEMATCH_SESSION_COST_CAP_USD must be a number") from None
        self.budget = SessionTurnBudget(budget_limit, cost_cap)
        # HN-05: bản ghi lượt đang chạy (dưới service.lock nên an toàn);
        # hm_agent_turns/hm_agent_steps là bản ghi bền, bộ này chỉ gom step trong lượt.
        self._turn_recording: dict | None = None
        # In-memory diagnostics of the last chat turn / result read per session.
        # Redacted at write time; never persisted and never returned to the model.
        self._traces: dict[str, dict] = {}
        # WS-01: ngữ cảnh workspace hiện tại của từng phiên (ephemeral, một worker).
        self._workspace: dict[str, dict] = {}
        # HN-13.2: câu hỏi làm rõ đang chờ khách trả lời (field + câu hỏi + chip)
        # — bộ nhớ tiến trình; mất khi khởi động lại chỉ làm analyst thiếu ngữ
        # cảnh câu hỏi chờ, không gây lỗi (test riêng).
        self._pending_clarification: dict[str, dict] = {}
        # LOC-001: điểm find_place đã tra trong phiên (place_id → điểm + câu hỏi gốc đã
        # bỏ PII) để update_needs(destination_place_id) ghi đúng tọa độ đó; mất khi
        # khởi động lại thì model gọi find_place lại.
        self._resolved_places: dict[str, dict[str, dict]] = {}
        # đồng ý gửi tọa độ điểm neo thiết bị (đã làm tròn 3 chữ số) ra
        # dịch vụ chỉ đường ngoài của từng phiên — bộ nhớ tiến trình giống
        # _pending_clarification. Mất khi khởi động lại thì coi như KHÔNG đồng ý
        # (mặc định an toàn: chỉ chim bay, không gọi nguồn ngoài).
        self._route_consent: dict[str, bool] = {}
        self.chat_graph = self._build_chat_graph()
        self.recommendation_graph = self._build_recommendation_graph()

    def close(self):
        if self.checkpoint_connection is not None:
            self.checkpoint_connection.close()
        if self.repo is not None:
            self.repo.close()

    def checkpoint_probe(self) -> None:
        """Readiness check on the checkpoint store (SQLite connection or PostgreSQL pool)."""
        query = "SELECT 1 FROM checkpoints LIMIT 1"
        if self.repo.db.postgres:
            with self.checkpoint_connection.connection() as connection:
                connection.execute(query).fetchone()
        else:
            self.checkpoint_connection.execute(query).fetchone()

    @staticmethod
    def _role(actor: Actor, role: str):
        if actor.role != role:
            raise DomainError("forbidden", "Vai trò không được phép thực hiện thao tác này.", 403)

    def _session_for(self, session_id: str, actor: Actor, role: str) -> dict:
        session = self.repo.session(session_id)
        require_session_role(session, actor, role)
        return session

    def _fresh(self, run: dict) -> bool:
        session = self.repo.session(run["session_id"])
        if (run["status"] == "invalidated" or session["profile_version"] != run["profile_version"]
                or session["active_run_id"] != run["id"]
                or (self.catalog.version != run["catalog_version"] and not self._still_current(run))):
            self.repo.invalidate(run["id"])
            return False
        return True

    def _still_current(self, run: dict) -> bool:
        """D-11: kho đổi chỉ làm hỏng danh sách khi xếp hạng lại cho ra danh sách khác.

        Kho nhiều chủ nhà đổi liên tục; một phòng không liên quan không được xóa kết
        quả của người thuê. So toàn bộ nội dung từng căn (thứ tự, revision, giá, phí,
        lý do) nên căn đang hiện đổi gì cũng hết hiệu lực. Run chưa xong không được xét.
        """
        if run["status"] not in ("published", "no_match", "needs_verification"):
            return False
        version = self.catalog.version
        items, diagnostics = self._match_with_fallback(Profile.model_validate_json(run["profile_json"]),
                                                       self.catalog.match)
        if run_status_for(items, diagnostics) != run["status"]:
            return False
        if [item.model_dump(mode="json") for item in items] != (run["items"] or []):
            return False
        refreshed = redact_tree({**(run["diagnostics"] or {}), "rejected": diagnostics["rejected"],
                                 "verification": diagnostics["verification"],
                                 **{key: diagnostics[key] for key in (
                                     "total_matches", "exact_cost_matches", "estimated_matches")
                                    if key in diagnostics}})
        self.repo.revalidate_run(run["id"], run["catalog_version"], version, refreshed)
        run.update(catalog_version=version, diagnostics=refreshed)
        return True

    def _match_with_fallback(self, profile: Profile, match) -> tuple[list, dict]:
        """Chạy phương pháp đã cấu hình; P không dùng được thì về B1 và ghi rõ nhãn."""
        try:
            return match(profile, self.matching_method)
        except DomainError as error:
            if error.code != "semantic_unavailable":
                raise
        items, diagnostics = match(profile, "B1")
        diagnostics.update(algorithm="B1_fallback", semantic_status="unavailable")
        return items, diagnostics

    @staticmethod
    def _session_projection(session: dict) -> dict:
        return {"session_id": session["id"], "draft_revision": session["draft_revision"],
                "draft": json.loads(session["draft_json"]), "profile_version": session["profile_version"],
                "confirmed_profile": json.loads(session["profile_json"]) if session["profile_json"] else None,
                "active_run_id": session["active_run_id"]}

    def create_session(self, actor: Actor) -> dict:
        with self.lock:
            require("session:create", actor)
            # The needs agent may prefill from consented memory; fields stay `inferred`.
            toolbox = ToolBox()
            remembered = toolbox.call("needs", "read_memory", memory.recall, self.repo, actor.id)
            draft = memory.prefill(DraftProfile(), remembered) if remembered else None
            # Fixed assignment is a demo rule; production uses a trusted assignment table.
            return self._session_projection(self.repo.create_session(actor.id, LEGACY_ASSIGNEE, draft))

    def session(self, session_id: str, actor: Actor) -> dict:
        with self.lock:
            require("session:read", actor)
            return self._session_projection(self._session_for(session_id, actor, "renter"))

    def chat_history(self, actor: Actor, limit: int = 30) -> dict:
        """Danh sách cuộc trò chuyện AI của người thuê, dựng từ bản ghi đã che PII (không cần bảng mới)."""
        with self.lock:
            require("session:read", actor)
            self._role(actor, "renter")
            cutoff = (datetime.now(timezone.utc) - timedelta(days=CHAT_RETENTION_DAYS)).isoformat()
            rows = self.repo.db.execute(
                "SELECT t.session_id AS session_id,"
                "SUM(CASE WHEN t.speaker='user' THEN 1 ELSE 0 END) AS turns,"
                "MIN(t.created_at) AS started_at,MAX(t.created_at) AS last_at,"
                "(SELECT f.text FROM hm_chat_transcripts f WHERE f.session_id=t.session_id AND f.user_id=? "
                "AND f.speaker='user' AND f.created_at>=? ORDER BY f.created_at LIMIT 1) AS first_text "
                "FROM hm_chat_transcripts t JOIN hm_sessions s ON s.id=t.session_id "
                "WHERE s.owner_id=? AND t.user_id=? AND t.created_at>=? "
                "GROUP BY t.session_id ORDER BY last_at DESC LIMIT ?",
                (actor.id, cutoff, actor.id, actor.id, cutoff, limit))
            items = []
            for row in rows:
                title = " ".join((row["first_text"] or "").split())
                if len(title) > 80:
                    title = title[:80].rstrip() + "…"
                items.append({"session_id": row["session_id"], "title": title or "Cuộc trò chuyện",
                              "turns": int(row["turns"] or 0), "started_at": row["started_at"],
                              "last_at": row["last_at"]})
            return {"retention_days": CHAT_RETENTION_DAYS, "items": items}

    def chat_transcript(self, actor: Actor, session_id: str) -> dict:
        """Nội dung một cuộc trò chuyện cũ của chính người thuê (đã che PII, không kèm intent/agent)."""
        with self.lock:
            require("session:read", actor)
            self._session_for(session_id, actor, "renter")
            cutoff = (datetime.now(timezone.utc) - timedelta(days=CHAT_RETENTION_DAYS)).isoformat()
            rows = self.repo.db.execute(
                "SELECT speaker,text,created_at FROM hm_chat_transcripts WHERE session_id=? AND user_id=? "
                "AND created_at>=? ORDER BY created_at,speaker DESC", (session_id, actor.id, cutoff))
            return {"session_id": session_id, "retention_days": CHAT_RETENTION_DAYS,
                    "messages": [{"role": row["speaker"], "text": row["text"], "created_at": row["created_at"]}
                                 for row in rows]}

    def message(self, session_id: str, actor: Actor, text: str, cost_input: CostRequest | None = None,
                emit=None, workspace: dict | None = None, turn_id: str | None = None) -> dict:
        """Retry cùng khóa trả lại lượt đã hoàn tất; quyền luôn kiểm trước cache.

        Một transaction bao toàn bộ thay đổi nghiệp vụ và cache; checkpoint không
        phải nguồn quyết định quyền hay công bố. Chỉ chạy một API worker.
        """
        turn_id = turn_id or str(uuid4())
        uuid_key = re.fullmatch(r"[0-9a-fA-F]{8}(?:-[0-9a-fA-F]{4}){3}-[0-9a-fA-F]{12}", turn_id)
        if (not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", turn_id)
                or (not uuid_key and redact(turn_id) != turn_id)):
            raise DomainError("invalid_turn_id", "Mã lượt không hợp lệ.", 422)
        request_hash = hashlib.sha256(json.dumps(
            {"text": text, "workspace": workspace,
             "cost_input": cost_input.model_dump(mode="json") if cost_input else None},
            sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        with self.lock:
            session = self._session_for(session_id, actor, "renter")
            require("chat:message", actor, Resource.for_session(session))
            with self.repo.guard():
                previous = self.repo.db.execute(
                    "SELECT * FROM hm_agent_requests WHERE session_id=? AND turn_id=?",
                    (session_id, turn_id)).fetchone()
                if previous:
                    if previous["request_hash"] != request_hash:
                        raise DomainError("idempotency_conflict", "Mã lượt đã dùng cho nội dung khác.", 409)
                    if (previous["result_revision"] != session["draft_revision"]
                            or previous["catalog_version"] != self.catalog.version):
                        raise DomainError("stale_turn", "Nhu cầu hoặc kho đã đổi; hãy gửi một lượt mới.", 409)
                    return {**self.session(session_id, actor), **json.loads(previous["response_json"])}
                result = self._message_once(session_id, actor, text, cost_input, emit, workspace, turn_id)
                # Không nhân bản hồ sơ/thu nhập vào cache lượt; chỉ lưu phản hồi đã che PII.
                envelope = {key: value for key, value in result.items()
                            if key not in self._session_projection(session)}
                from .agent_tools import public_result
                envelope = public_result(envelope, for_renter=True)
                self.repo.db.execute("INSERT INTO hm_agent_requests VALUES(?,?,?,?,?,?,?)",
                    (session_id, turn_id, request_hash, json.dumps(envelope, ensure_ascii=False),
                     result["draft_revision"], self.catalog.version, conversations.utc_now()))
                projection = {**self.session(session_id, actor), **envelope}
            # HN-04: tóm tắt hội thoại cập nhật mỗi 4 lượt — chạy NGOÀI transaction
            # của lượt (không giữ khóa DB khi gọi LLM); best-effort, lỗi bỏ qua.
            self._refresh_conversation_summary(session_id)
            return projection

    def _message_once(self, session_id: str, actor: Actor, text: str, cost_input: CostRequest | None = None,
                      emit=None, workspace: dict | None = None, turn_id: str | None = None) -> dict:
        """Một lượt chat. `emit` (WS-02) nhận từng sự kiện bước ngay khi chạy:
        {"name", "kind": router|tool|guardrail|system, "detail"} — không PII."""
        with self.lock:
            session = self._session_for(session_id, actor, "renter")
            require("chat:message", actor, Resource.for_session(session))
            if not text.strip() or len(text) > 2000:
                raise DomainError("invalid_message", "Tin nhắn cần có 1–2000 ký tự.", 422)
            if workspace is not None:
                # WS-01: ngữ cảnh workspace FE gửi lên (view, căn chọn, ≤30 căn đang
                # hiện, ≤4 căn đang chú ý) — giữ trong bộ nhớ tiến trình để hiểu
                # "căn này"/"căn thứ 2"; không bao giờ vào DTO chủ nhà hay prompt thu nhập.
                self._workspace[session_id] = {
                    "view": workspace.get("view"),
                    "selected_room_id": workspace.get("selected_room_id"),
                    "visible_room_ids": list(workspace.get("visible_room_ids") or [])[:30],
                    "focus_room_ids": list(workspace.get("focus_room_ids") or [])[:4],
                }
            scan = screen_injection(text)
            explicit_route = fixed_intent(text)
            usage = {"logical_calls": 0, "tokens": None, "mode": self.interpreter.mode}
            provider_error = None
            # mốc ĐẦU lượt — câu báo "chưa dùng được chỗ
            # của khách" chỉ xuất hiện ở lượt có lý do (vừa đổi destination_kind
            # sang current/personal, hoặc vừa công bố run ĐẦU TIÊN của phiên).
            kind_at_start = DraftProfile.model_validate_json(session["draft_json"]).destination_kind
            run_at_start = session["active_run_id"]
            confirmed_at_start = bool(session["profile_json"])
            # HN-13.3.6 (lỗi lộ qua đo: fast_path "calls=4" trong 1,8 s): last_usage
            # của lượt TRƯỚC còn nằm trên interpreter — reset đầu mỗi lượt để
            # usage/trace/metrics không bị nhân số của lượt cũ.
            if self.interpreter.mode == "openai":
                self.interpreter.last_usage = {"logical_calls": 0, "tokens": None}
            # HN-05: mở bản ghi lượt; các điểm xảy ra sự kiện gọi _record_step,
            # ghi bền vào hm_agent_turns/hm_agent_steps ở cuối lượt.
            self._turn_recording = {"turn_id": turn_id, "started_at": conversations.utc_now(),
                                    "t0": time.monotonic(), "steps": []}
            try:
                if scan.flagged and explicit_route is None:
                    # Quarantined: the assistant path never sees this text and the
                    # draft is left untouched. Flagged text on an explicit
                    # deterministic route (cost/support) still runs the engine,
                    # which never reads the message body.
                    if emit is not None:
                        emit({"name": "guardrail", "kind": "guardrail",
                              "detail": "Tin nhắn có dấu hiệu chèn lệnh — cách ly khỏi trợ lý"})
                    response, provenance = quarantine_reply(scan), stamp("deterministic-engine", "injection_quarantine")
                elif explicit_route is None and viewing_intent(text):
                    response, provenance = self._prepare_viewing(session, actor, text)
                elif explicit_route is None and income_question(text):
                    # 18/11: "lương X thì nên thuê bao nhiêu?" — trả lời tất định (0 LLM,
                    # số lương không vào prompt hay nháp), không đọc lương thành trần thuê.
                    response, provenance = self._income_advice_reply(session_id, text)
                elif (explicit_route is None and income_without_budget(text)
                        and self._draft(session_id).budget_hint_vnd is None
                        and not find_unsupported_city(text) and not NEAR_PLACE.search(text)):
                    # 30/11: nêu thu nhập + nơi thuê, chưa nêu mức thuê — ghi nơi/số người
                    # vào nháp rồi trả cùng ngưỡng tham khảo kèm nút (0 LLM). Câu có điểm
                    # đến ("gần HUST") vẫn để vòng lặp tra địa điểm như fast path.
                    self._record_place_from_text(session_id, text)
                    response, provenance = self._income_advice_reply(session_id, text)
                    draft = self._draft(session_id)
                    if draft.area or draft.city:
                        where = ", ".join(item for item in (draft.area, draft.city) if item)
                        response["message"] = f"Mình ghi nhận bạn tìm phòng ở {where}. " + response["message"]
                elif explicit_route is None and find_unsupported_city(text):
                    # 29/11: khách nêu thành phố ngoài vùng phục vụ (Nha Trang, Đà Nẵng…) —
                    # trả lời tất định, không để model đổi sang TP.HCM rồi công bố phòng.
                    response, provenance = self._out_of_coverage_reply(session_id, text)
                elif isinstance(self.interpreter, OpenAIInterpreter):
                    # HN-01 đường tắt tất định + HN-13 multi-agent. HOMEMATCH_INPUT_ANALYST=off
                    # giữ nguyên hành vi một vòng lặp cũ (test cũ, cassette không đổi);
                    # jev|rules thì analyst định tuyến needs|finance|ranking|other:
                    # - human_support/landlord_handover/handbook hoặc có cost_input →
                    #   graph luật ngay (đường explicit cũ);
                    # - simulate_finance/calculate_cost KHÔNG cost_input: đã có kết quả →
                    #   agent tài chính, chưa có → graph như cũ (Jev không bị tốn lượt);
                    # - route ranking: đã có kết quả → agent xếp hạng, chưa có → agent nhu cầu;
                    # - route needs/other: clarity=reason → thẳng agent nhu cầu (bỏ qua
                    #   fast path — câu luật "hiểu đủ" không được chặn model); clear → thử
                    #   fast path trước, không được thì agent nhu cầu.
                    # Mọi đường đều không chết giữa chừng.
                    # Lỗi 3a (15/11): câu hỏi về MỘT CĂN cụ thể ("căn đầu tiên tính ra
                    # bao nhiêu…") khi phiên CHƯA có kết quả → trả lời tất định: nói rõ
                    # chưa có danh sách, giữ chip câu hỏi đang treo; KHÔNG vào vòng LLM
                    # (trước đây model tự tìm + công bố, bỏ quên câu hỏi của khách).
                    has_results = bool(self.results(session_id, actor)["results"])
                    if explicit_route is None and not has_results \
                            and SPECIFIC_ROOM_REFERENCE.search(text):
                        response, provenance = self._room_reference_without_results_reply(session_id)
                        input_analysis = None
                    elif input_analyst.analyst_mode() == "off":
                        fast = (self._explicit_fast_path(session, actor, text, explicit_route,
                                                         cost_input)
                                if explicit_route else
                                fast_path_reply(self, session, actor, text, emit=emit, turn_id=turn_id))
                        if fast is not None:
                            response, provenance = fast
                        else:
                            response, provenance, provider_error = self._agent_loop_turn(
                                session, actor, text, explicit_route, cost_input,
                                emit=emit, turn_id=turn_id, role="needs", attach_agents=False)
                    else:
                        input_analysis: dict | None = None
                        explicit_kept = (explicit_route in {"human_support", "landlord_handover",
                                                            "handbook"} or cost_input is not None)
                        if explicit_kept:
                            response, provenance = self._explicit_fast_path(session, actor, text,
                                                                            explicit_route, cost_input)
                            input_analysis = {"route": "finance" if cost_input is not None else "other",
                                              "clarity": "clear", "decided_by": "rules",
                                              # mọi đường input_analysis
                                              # cùng hình một khóa place_ref (giá trị luật).
                                              "place_ref": input_analyst.rules_place_ref(text)}
                        else:
                            if explicit_route in {"simulate_finance", "calculate_cost"}:
                                # Ý định rõ đã xác định route — luật quyết, không tốn lượt Jev.
                                input_analysis = {"route": "finance", "clarity": "clear",
                                                  "decided_by": "rules",
                                                  "place_ref": input_analyst.rules_place_ref(text)}
                                if not has_results:
                                    response, provenance = self._explicit_fast_path(
                                        session, actor, text, explicit_route, cost_input)
                                else:
                                    response, provenance, provider_error = self._agent_loop_turn(
                                        session, actor, text, explicit_route, cost_input,
                                        emit=emit, turn_id=turn_id, role="finance")
                            else:
                                # Lỗi 5 (15/11): fast path chạy TRƯỚC analyst — câu
                                # luật hiểu trọn vẹn đi đường tắt 0 Jev/0 LLM (đo live
                                # 15/11: 27,7 s vì vòng lặp nuốt câu này). Câu luật
                                # không hiểu đủ → analyst định tuyến như cũ.
                                fast = fast_path_reply(self, session, actor, text,
                                                       emit=emit, turn_id=turn_id)
                                if fast is not None:
                                    response, provenance = fast
                                else:
                                    input_analysis = input_analyst.analyze(
                                        self, session, text, has_results=has_results,
                                        phase=self._agent_phase(session_id), emit=emit)
                                    route = input_analysis["route"]
                                    if route in {"needs", "other", "finance", "ranking"} \
                                            and not has_results:
                                        # HN-13.2: chưa có kết quả mà câu KHÔNG phải ý định
                                        # vay/tính chi phí rõ (đã xử lý ở nhánh explicit) →
                                        # agent nhu cầu đọc mức tiền từ câu khách, không
                                        # về graph (trước đây trả needs_results/hỏi lại).
                                        role = "needs"
                                    else:
                                        # finance đã có kết quả · ranking đã có kết quả ·
                                        # needs/other mơ hồ (clarity=reason)
                                        role = {"finance": "finance", "ranking": "ranking"}.get(route, "needs")
                                    if role is not None:
                                        # chỉ quyết định place_ref của Jev (đủ xác
                                        # suất) mới thắng luật; fallback về luật thì None.
                                        place_ref = (input_analysis.get("place_ref")
                                                     if input_analysis.get("decided_by") == "jev" else None)
                                        response, provenance, provider_error = self._agent_loop_turn(
                                            session, actor, text, explicit_route, cost_input,
                                            emit=emit, turn_id=turn_id, role=role,
                                            place_ref=place_ref)
                        if input_analysis is not None:
                            # HN-13: input_analysis kèm mọi đường khi analyst bật;
                            # agents do _agent_loop_turn gắn [role], các đường luật
                            # thì [] (fast path có bàn giao xếp hạng → ["ranking"]).
                            response = {**response, "input_analysis": input_analysis}
                            if "agents" not in response:
                                response["agents"] = ["ranking"] \
                                    if (provenance or {}).get("handover_calls") else []
                else:
                    if emit is not None:
                        emit({"name": "route", "kind": "router",
                              "detail": "Định tuyến theo luật và agent chuyên trách"})
                    response, provenance = self._chat_turn(session, actor, text, explicit_route, cost_input)
                    if emit is not None:
                        emit({"name": str(response.get("intent") or "graph"), "kind": "system",
                              "detail": "Hệ thống tự bổ sung: trả lời theo nhánh tất định"})
            except DomainError as error:
                if error.code not in PROVIDER_FALLBACK_CODES:
                    raise
                # Provider failure/timeout: deterministic guided-form fallback with
                # the taxonomy code kept visible; never a fabricated extraction.
                provider_error = error.code
                response, provenance = provider_fallback_reply(error.code), stamp("deterministic-engine", "provider_fallback")
            finally:
                # HN-13: lượt agent giờ có thể chạy cả qua explicit route (finance) —
                # cập nhật usage khi vòng lặp agent hoặc graph interview đã gọi LLM.
                if (self.interpreter.mode == "openai"
                        and (explicit_route is None
                             or (provenance or {}).get("node") in {"agent_loop", "interview"})):
                    usage.update(self.interpreter.last_usage)
                self.metrics.provider_usage(usage)
            guard = {"injection_flagged": scan.flagged, "patterns": scan.patterns,
                     "provider_error": provider_error,
                     "budget": {"turns_used": self.budget.used(session_id),
                                "turn_limit": self.budget.turn_limit,
                                "spent_usd": self.budget.spent_usd(session_id)}}
            # HN-13.2: câu hỏi đang chờ = chip của lượt này. Lượt không hỏi lại
            # (khách nói sang việc khác hoặc trả lời xong) → xoá pending; tin bị
            # cách ly không phải trả lời nên giữ nguyên. Mất khi restart chỉ làm
            # analyst thiếu ngữ cảnh, không lỗi (test riêng).
            clarification = response.get("clarification") or {}
            if clarification.get("question") and (clarification.get("options") or []):
                self._pending_clarification[session_id] = {
                    "field": clarification.get("field"),
                    "question": clarification.get("question")}
            elif not scan.flagged:
                self._pending_clarification.pop(session_id, None)
            self._traces.setdefault(session_id, {})["chat"] = {
                "provenance": provenance, "guard": guard,
                "input_redacted": redact(text),
            }
            self._write_agent_turn_record(session_id, actor, response, usage, provider_error,
                                          provenance)
            # Câu trả lời "chưa có danh sách" chỉ NHẮC LẠI câu hỏi đang treo, không phải
            # câu hỏi mới: không đếm và không để giới hạn câu hỏi tự xác nhận hồ sơ
            # (đo live 15/11: lượt này bị biến thành một lượt tìm, câu của khách bị bỏ).
            # Câu tư vấn mức thuê theo lương TRẢ LỜI câu hỏi của khách, kèm chip mức tiền
            # để đi tiếp — không phải câu phỏng vấn nên cũng không đếm.
            if (provenance or {}).get("outcome") not in {"no_results_yet", "income_advice"}:
                self._limit_clarification_response(session_id, response)
            self._append_own_place_notice(session_id, response, kind_at_start=kind_at_start,
                                          run_at_start=run_at_start,
                                          confirmed_at_start=confirmed_at_start)
            self._store_transcript(session_id, actor.id, text, response, provenance, scan.flagged)
            return {**self.session(session_id, actor), **response, "turn_id": turn_id, "usage": usage,
                    "provenance": provenance, "guard": guard}

    def _append_own_place_notice(self, session_id: str, response: dict, *,
                                 kind_at_start: str | None, run_at_start,
                                 confirmed_at_start: bool) -> None:
        """câu báo "chưa dùng được chỗ của khách" chỉ
        xuất hiện ở lượt CÓ LÝ DO — (a) lượt vừa công bố run ĐẦU TIÊN của phiên
        (chưa có hồ sơ đã xác nhận ở đầu lượt) với kết quả published/no_match,
        hoặc (b) lượt vừa đổi destination_kind sang current/personal. Các lượt
        sau đó — kể cả re-rank vì khách thêm ý khác ("rẻ nhất") — không lặp lại.
        Nối vào cuối message (kể cả khi message đã có chữ của agent); mỗi message
        chứa câu này nhiều nhất một lần. Đặt cuối `_message_once` để phủ mọi
        đường ra câu chốt (demo graph, vòng agent, graph fallback)."""
        draft = self._draft(session_id)
        if draft.destination is not None or draft.destination_kind not in {"current", "personal"}:
            return
        if (response.get("clarification") or {}).get("field") == "destination":
            return  # lượt đang hỏi đúng điểm neo — không lặp lại
        run_created = (self.repo.session(session_id)["active_run_id"] or None) != (run_at_start or None)
        if not (draft.destination_kind != kind_at_start
                or (run_created and not confirmed_at_start
                    and response.get("status") in {"published", "no_match"})):
            return
        session = self.repo.session(session_id)
        confirmed = Profile.model_validate_json(session["profile_json"]) if session["profile_json"] else None
        area = draft.area or (confirmed.area if confirmed else None)
        city = draft.city or (confirmed.city if confirmed else None)
        if area:
            sentence = (f"Mình chưa biết chính xác chỗ đó nên đang tìm trong {area}; "
                        "gõ tên trường, công ty hoặc địa chỉ để mình tìm quanh đó.")
        elif city:
            sentence = (f"Mình chưa biết vị trí của bạn nên đang tìm trong cả {city}; "
                        "gõ tên trường, công ty hoặc địa chỉ để mình tìm quanh đó.")
        else:
            return
        message = response.get("message") or ""
        if sentence in message:
            return  # mỗi message chứa câu báo nhiều nhất một lần
        response["message"] = f"{message} {sentence}".strip() if message else sentence

    def _explicit_fast_path(self, session: dict, actor: Actor, text: str,
                            explicit_route: str, cost_input: CostRequest | None):
        """HN-01: ý định rõ đi graph luật ngay, không vòng LLM — các nhánh này không
        cần trích xuất của model. HN-13 thu hẹp phạm vi: chỉ human_support,
        landlord_handover, handbook và message có cost_input đi đường này;
        simulate_finance/calculate_cost không cost_input được định tuyến sang agent
        tài chính/graph ở caller. Lỗi provider hiếm hoi của graph vẫn trả biểu mẫu
        có nhãn mã."""
        try:
            response, provenance = self._chat_graph_turn(session, actor, text,
                                                         explicit_route, cost_input, spend=False)
        except DomainError as error:
            if error.code not in PROVIDER_FALLBACK_CODES:
                raise
            response = provider_fallback_reply(error.code)
            provenance = stamp("deterministic-engine", "provider_fallback")
        return {**response, "agent_mode": "fast_path"}, provenance

    def _agent_loop_turn(self, session: dict, actor: Actor, text: str,
                         explicit_route: str | None, cost_input: CostRequest | None,
                         *, emit, turn_id: str | None, role: str,
                         attach_agents: bool = True,
                         place_ref: str | None = None) -> tuple[dict, dict, str | None]:
        """HN-13: vòng lặp agent với role chuyên trách; model lỗi/hết phiên → rơi
        về graph cũ (graph_fallback), không bao giờ chết giữa chừng. Trả thêm mã
        lỗi provider (nếu có) cho guard của lượt. `attach_agents=False` dùng cho
        nhánh off — DTO giữ đúng hình một vòng lặp cũ, không thêm trường nào.
        `place_ref` (Jev quyết, chỉ truyền khi decided_by=="jev") thắng
        luật khi đọc destination_kind từ câu khách."""
        try:
            response, provenance = run_agent_turn(self, session, actor, text,
                                                  emit=emit, turn_id=turn_id, role=role,
                                                  place_ref=place_ref)
            return ({**response, "agents": [role]} if attach_agents else response), provenance, None
        except DomainError as error:
            if error.code not in PROVIDER_FALLBACK_CODES:
                raise  # budget_exceeded đi thẳng 429 thân thiện (HN-06)
            try:
                response, provenance = self._chat_graph_turn(session, actor, text,
                                                             explicit_route, cost_input, spend=False)
            except DomainError as inner:
                if inner.code not in PROVIDER_FALLBACK_CODES:
                    raise
                # Graph cũ cũng lỗi provider → trả biểu mẫu có nhãn mã.
                response = provider_fallback_reply(inner.code)
                provenance = stamp("deterministic-engine", "provider_fallback")
            if not attach_agents:
                return {**response, "agent_mode": "graph_fallback"}, provenance, error.code
            return {**response, "agent_mode": "graph_fallback", "agents": []}, provenance, error.code

    def _store_transcript(self, session_id: str, user_id: str, text: str, response: dict, provenance: dict,
                          flagged: bool):
        """PII-masked transcript for admin audit and handover; kept CHAT_RETENTION_DAYS days."""
        reply = (response.get("message") or " ".join(response.get("questions") or [])
                 or "; ".join(entry["title"] for entry in response.get("answers") or [])
                 or response.get("status", ""))
        now = conversations.utc_now()
        with self.repo.db:
            for speaker, value in (("user", text), ("assistant", reply)):
                self.repo.db.execute("INSERT INTO hm_chat_transcripts VALUES(?,?,?,?,?,?,?,?)",
                                     (str(uuid4()), session_id, user_id, speaker,
                                      conversations.mask_pii(value)[:2000], response.get("intent"),
                                      "quarantine" if flagged else provenance.get("agent"), now))

    def purge_transcripts(self) -> int:
        cutoff = (datetime.now(timezone.utc) - timedelta(days=CHAT_RETENTION_DAYS)).isoformat()
        with self.repo.db:
            self.repo.db.execute("DELETE FROM hm_agent_requests WHERE created_at<?", (cutoff,))
            self.repo.db.execute("DELETE FROM hm_agent_tool_calls WHERE created_at<?", (cutoff,))
            # HN-05: trace lượt agent cũng theo retention hội thoại.
            self.repo.db.execute("DELETE FROM hm_agent_steps WHERE turn_row_id IN "
                                 "(SELECT id FROM hm_agent_turns WHERE started_at<?)", (cutoff,))
            self.repo.db.execute("DELETE FROM hm_agent_turns WHERE started_at<?", (cutoff,))
            return self.repo.db.execute("DELETE FROM hm_chat_transcripts WHERE created_at<?", (cutoff,)).rowcount

    def _chat_turn(self, session: dict, actor: Actor, text: str, explicit_route: str | None,
                   cost_input: CostRequest | None) -> tuple[dict, dict]:
        """Graph cũ (demo mode); agent loop đã chiếm nhánh openai ở message()."""
        return self._chat_graph_turn(session, actor, text, explicit_route, cost_input, spend=True)

    def _chat_graph_turn(self, session: dict, actor: Actor, text: str, explicit_route: str | None,
                         cost_input: CostRequest | None, spend: bool = True) -> tuple[dict, dict]:
        if explicit_route is None and spend:
            # One AI chat turn per extraction turn (HN-06); attempts count even
            # when the provider fails.
            self.budget.ensure_turn(session["id"])
        state = self.chat_graph.invoke({"session_id": session["id"], "actor": actor, "text": redact(text),
            "intent": explicit_route, "budget_hint": rent_budget_hint(text),
            # AG-02: parse tiền tương đối từ câu GỐC (trước redact — placeholder
            # đã tách số nên không đọc được trên state["text"]).
            "relative_budget": relative_budget(text),
            "needs_extras": self._parse_text_needs(text), "toolbox": ToolBox(),
            "cost_input": cost_input.model_dump(mode="json") if cost_input else None})
        return dict(state["response"]), dict(state.get("provenance") or {})

    def _prepare_viewing(self, session: dict, actor: Actor, text: str) -> tuple[dict, dict]:
        """Chat-side preparation only: validates the room is approved/current for
        this session before anything is created. The viewing itself is still
        created by the explicit request_viewing form action with time + key."""
        require("viewing:prepare", actor, Resource.for_session(session))
        result = self.results(session["id"], actor)
        room_id = resolve_room_reference(text, result["results"])
        if room_id is None:
            if mention_room_id(text):
                raise DomainError("not_visible", "Phòng chưa thuộc kết quả hiện tại.", 403)
            return (viewing_prep_missing_room_reply(has_results=bool(result["results"])),
                    stamp("deterministic-engine", "viewing_prepare", outcome="missing_room_reference"))
        # Lỗi 2c (15/11): trả TÊN phòng (qua mask_address như đầu ra công khai)
        # thay vì mã phòng — mã "chotot-<số>" bị mask_pii coi là SĐT và khách thấy
        # "chotot-[số đã che]". Mã phòng không bao giờ vào câu trả lời nữa.
        room = next((item for item in self.catalog.rooms() if item.id == room_id), None)
        from .listings import mask_address
        display = "căn bạn chọn"
        if room is not None:
            display = mask_address(room.title.split(". ")[0], room.street) or display
        reply = {"intent": "find_room", "status": "needs_clarification",
                 "questions": [f"{display} đang trong gợi ý hiện tại của bạn. Chọn giờ muốn xem rồi "
                               "gửi biểu mẫu yêu cầu lịch xem; chat không tự giữ phòng."],
                 "message": f"Đã kiểm tra {display} đủ điều kiện đặt lịch; mình chưa tạo lịch xem. "
                            "Bạn chọn giờ rồi gửi biểu mẫu yêu cầu xem nhé — mình đã mở sẵn căn đó bên cạnh.",
                 "view": "detail", "view_payload": {"room_id": room_id}}
        return reply, stamp("deterministic-engine", "viewing_prepare", room_id=room_id,
                            run_id=result["run_id"], outcome="prepared")

    def _income_advice_reply(self, session_id: str, text: str) -> tuple[dict, dict]:
        """18/11: khách nêu số tiền kiếm được và hỏi nên thuê mức nào. Trả ngưỡng tham
        khảo do costs.income_housing_levels tính (≤30% phù hợp, ≤40% cân nhắc) cùng
        chip "Tổng tháng dưới X" — khách bấm mới thành trần. Không ghi nháp/hồ sơ,
        không gọi LLM, câu trả lời không nhắc lại số tiền khách kiếm được."""
        from . import clarify as clarify_layer
        from .clarify import _budget_level_label
        levels = income_housing_levels(income_amount(text))
        safe, upper = levels["phu_hop"], levels["can_nhac"]
        message = ("Mình không lấy khoản bạn kiếm được làm trần tiền thuê. Theo quy tắc tham khảo "
                   "(không phải chuẩn bắt buộc), tổng chi phí nhà mỗi tháng — tiền thuê cộng điện, "
                   f"nước và các phí — nên ở mức 30% khoản đó trở xuống, tức dưới {_budget_level_label(safe)}; "
                   f"từ 30% đến 40% (tới {_budget_level_label(upper)}) là cần cân nhắc; trên 40% dễ thiếu "
                   "cho các chi tiêu khác. Bạn chọn một mức bên dưới hoặc tự nêu mức tổng tháng muốn tìm.")
        question = "Bạn muốn tìm phòng với mức tổng tháng nào?"
        options = clarify_layer.income_budget_options(self, session_id, [safe, upper])
        clarification = {"id": "clarify-budget_cap", "field": "budget_cap", "question": question,
                         "reason": None, "question_source": "rules", "options": options,
                         "decided_by": "rules"} if options else None
        response = {"intent": "find_room", "status": "needs_clarification", "message": message,
                    "questions": [question], "clarification": clarification, "agents": []}
        return response, stamp("deterministic-engine", "income_advice", outcome="income_advice")

    def _record_place_from_text(self, session_id: str, text: str) -> None:
        """Ghi thành phố/quận/loại phòng/số người đọc TẤT ĐỊNH từ câu (không tiền, không
        thu nhập) ở trạng thái inferred — dùng cho nhánh trả lời tất định không qua LLM."""
        from .locations import city_for_area
        extraction = DemoInterpreter().extract(strip_income(text))
        patch = {key: value for key in ("city", "area", "room_type", "bedrooms", "people")
                 for value in [getattr(extraction, key, None)] if value}
        if not patch.get("city") and patch.get("area"):
            city = city_for_area(str(patch["area"]))
            if city:
                patch["city"] = city
        if patch:
            self._apply_agent_patch(session_id, patch)

    def _out_of_coverage_reply(self, session_id: str, text: str) -> tuple[dict, dict]:
        """29/11: thành phố ngoài vùng phục vụ → nói rõ chỉ có TP.HCM và Hà Nội, kèm nút
        chọn thành phố khi nháp chưa có. Không ghi nháp, không tìm, không công bố, 0 LLM."""
        name = find_unsupported_city(text)
        question = "Bạn muốn tìm ở TP.HCM hay Hà Nội?"
        if name in MERGED_INTO_HCM:
            # Từ 01/07/2025 Bình Dương và Bà Rịa - Vũng Tàu thuộc TP.HCM: không nói là "ngoài TP.HCM".
            message = (f"Từ 01/07/2025 khu {name} cũ đã thuộc TP.HCM, nhưng HomeMatch mới có phòng ở "
                       f"TP.HCM cũ và Hà Nội, chưa có tin ở khu {name}. {question}")
        else:
            message = f"HomeMatch hiện chỉ có phòng ở TP.HCM và Hà Nội, chưa có tin ở {name}. {question}"
        clarification = None
        try:
            from . import clarify as clarify_layer
            built = clarify_layer.build_clarification(self, session_id, field="city")
            clarification = clarify_layer.to_dto(built, "rules", question=question) if built else None
        except Exception:
            clarification = None
        response = {"intent": "find_room", "status": "needs_clarification", "message": message,
                    "questions": [question] if clarification else None,
                    "clarification": clarification, "agents": []}
        return response, stamp("deterministic-engine", "out_of_coverage", outcome="out_of_coverage")

    def _room_reference_without_results_reply(self, session_id: str) -> tuple[dict, dict]:
        """Lỗi 3a (15/11): khách hỏi về "căn đầu tiên/căn này" khi phiên CHƯA có kết
        quả — trả lời tất định (0 lần gọi LLM, không xác nhận hồ sơ, không tìm):
        nói rõ chưa có danh sách và GIỮ chip của câu hỏi đang treo."""
        pending = self._pending_clarification.get(session_id)
        message = ("Mình chưa có danh sách phòng nào trong phiên này nên chưa tính chi tiết cho căn nào "
                   "được. Bạn trả lời câu mình đang hỏi bên dưới (hoặc bổ sung nhu cầu) rồi mình tìm đã nhé.")
        questions = [pending["question"]] if pending and pending.get("question") else None
        clarification = None
        if pending and pending.get("field"):
            from . import clarify as clarify_layer
            try:
                built = clarify_layer.build_clarification(self, session_id, field=pending["field"])
                clarification = clarify_layer.to_dto(built, "rules") if built else None
            except Exception:
                clarification = None
        response = {"intent": "find_room", "status": "needs_clarification",
                    "message": message, "questions": questions,
                    "clarification": clarification, "agents": []}
        return response, stamp("deterministic-engine", "room_reference",
                               outcome="no_results_yet")

    # --- AG-13: helpers cho vòng lặp agent ---

    def _draft(self, session_id: str) -> DraftProfile:
        return DraftProfile.model_validate_json(self.repo.session(session_id)["draft_json"])

    def _apply_agent_patch(self, session_id: str, patch: dict) -> list[str]:
        """Ghi nháp từ tool update_needs: chỉ trường nhu cầu được cấp, trạng thái
        `inferred` với evidence `agent:rN`. Tiền/quyền bị chặn ở lớp tool."""
        with self.repo.guard():
            session = self.repo.session(session_id)
            draft = DraftProfile.model_validate_json(session["draft_json"])
            allowed = {"city", "area", "people", "room_type", "bedrooms", "preferences",
                       "needs_destination", "soft_description", "destination"}
            touched = {key for key in set(patch) & allowed if getattr(draft, key) != patch[key]}
            if not touched:
                return []
            for key, value in patch.items():
                if key in touched:
                    setattr(draft, key, value)
            evidence = f"agent:r{session['draft_revision'] + 1}"
            for key in touched:
                draft.field_status[key] = "inferred"
                draft.evidence_ref[key] = evidence
            updated = DraftProfile.model_validate(draft.model_dump())
            self.repo.update_draft(session_id, updated, session["draft_revision"])
        return sorted(touched)

    def _apply_chat_budget_hint(self, session_id: str, hint: int, expected_revision: int,
                                scope: str | None = None):
        """Mức tiền trong câu khách (rent_budget_hint) ghi tất định vào nháp,
        trạng thái inferred — bất biến: chỉ là gợi ý, chưa phải trần. HN-13.2:
        cách hiểu mức tiền ("tiền thuê"/"tổng tháng") cũng đọc tất định từ cùng
        câu (kể cả câu chip khách bấm gửi), chỉ áp khi scope chưa có giá trị."""
        with self.repo.guard():
            session = self.repo.session(session_id)
            draft = DraftProfile.model_validate_json(session["draft_json"])
            draft.budget_hint_vnd = hint
            draft.field_status["budget_hint"] = "inferred"
            draft.evidence_ref["budget_hint"] = f"agent:r{expected_revision + 1}"
            if scope and draft.budget_scope is None:
                draft.budget_scope = scope
                draft.field_status["budget_scope"] = "inferred"
                draft.evidence_ref["budget_scope"] = f"agent:r{expected_revision + 1}"
            self.repo.update_draft(session_id, DraftProfile.model_validate(draft.model_dump()),
                                   expected_revision)

    def _apply_chat_extras(self, session_id: str, text: str, place_ref: str | None = None) -> bool:
        """UX-01/03: cận dưới tiền thuê ("3 đến 4 triệu"), diện tích mong muốn và
        "rẻ nhất" đọc TẤT ĐỊNH từ câu khách (model không ghi), trạng thái inferred.
        `place_ref` là quyết định của Jev ("current"/"personal"/"named"/
        "none"), thắng luật khi ghi destination_kind cho chỗ khách nhắc. Trả True
        nếu nháp có đổi."""
        with self.repo.guard():
            session = self.repo.session(session_id)
            draft = DraftProfile.model_validate_json(session["draft_json"])
            extras = self._parse_text_needs(text, place_ref)
            if extras.get("must") or extras.get("drop"):
                self._seed_must(session, draft)
            touched = self._text_needs_into_draft(draft, extras, place_ref)
            if not touched:
                return False
            evidence = f"chat:r{session['draft_revision'] + 1}"
            for key in touched:
                draft.field_status[key] = "inferred"
                draft.evidence_ref[key] = evidence
            self.repo.update_draft(session_id, DraftProfile.model_validate(draft.model_dump()),
                                   session["draft_revision"])
        return True

    @staticmethod
    def _seed_must(session: dict, draft: DraftProfile, removed: set[str] | None = None) -> set[str]:
        """Nháp chưa giữ tiện ích bắt buộc nào nhưng hồ sơ đã xác nhận có (vd. chọn ở
        form) → chép sang nháp trước khi chat thêm/bỏ, để nháp là nguồn chính. Bỏ
        `removed` khỏi danh sách; trả các trường nháp vừa đổi."""
        if not draft.must_amenities and session["profile_json"]:
            draft.must_amenities = list(Profile.model_validate_json(session["profile_json"]).must_amenities)
        if removed and set(draft.must_amenities) & removed:
            draft.must_amenities = [item for item in draft.must_amenities if item not in removed]
            return {"must_amenities"}
        return set()

    @staticmethod
    def _parse_text_needs(text: str, place_ref: str | None = None) -> dict:
        from .interpreter import (area_m2_hint, budget_approx_hint, budget_range, budget_scope_hint,
                                  destination_kind_hint, dropped_amenities_hint, must_amenities_hint,
                                  people_hint, wants_cheapest)
        from .locations import city_for_area, find_area, find_city
        people, people_unclear = people_hint(text)
        kind = destination_kind_hint(text)
        # place_ref do Jev quyết (đủ xác suất) thắng luật — current/personal
        # dùng luôn (kể cả câu luật không bắt được, ví dụ "đi bộ ra chỗ tôi");
        # named/none bỏ kết quả current/personal của luật, school/hospital/transit
        # của luật giữ nguyên.
        if place_ref in {"current", "personal"}:
            kind = place_ref
        elif place_ref in {"named", "none"} and kind in {"current", "personal"}:
            kind = None
        from .locations import stated_area, ward_city
        return {"city": find_city(text) or city_for_area(find_area(text)) or ward_city(text),
                "district": stated_area(text),
                "range": budget_range(text), "area": area_m2_hint(text), "cheapest": wants_cheapest(text),
                "approx": budget_approx_hint(text),
                "scope": budget_scope_hint(text),
                "people": people, "people_unclear": people_unclear,
                "destination_kind": kind,
                "must": must_amenities_hint(text), "drop": dropped_amenities_hint(text)}

    @staticmethod
    def _text_needs_into_draft(draft: DraftProfile, extras: dict | None,
                               place_ref: str | None = None) -> set[str]:
        touched: set[str] = set()
        extras = extras or {}
        if place_ref in {"current", "personal"}:
            extras = {**extras, "destination_kind": place_ref}
        elif place_ref in {"named", "none"} and extras.get("destination_kind") in {"current", "personal"}:
            extras = {**extras, "destination_kind": None}
        # Đo live 18/11: "phòng gần bệnh viện ở TP.HCM, tổng tháng 5 triệu" — model hỏi
        # điểm đến trước khi ghi thành phố, hệ thống đổi câu hỏi sang "thành phố nào?"
        # dù khách đã nói. Thành phố khách nêu (đúng MỘT thành phố, hoặc quận chỉ thuộc
        # một thành phố) được ghi tất định — chỉ điền khi nháp CHƯA có, không ghi đè
        # (đổi thành phố giữa chừng vẫn do model/khách xử lý cùng quận).
        if extras.get("city") and draft.city is None:
            draft.city = extras["city"]
            touched.add("city")
        # 30/11 (đo live L mt-01): "tìm phòng Cầu Giấy" mà model chỉ hỏi mức tiền — trước
        # đây ghim thành phố từ quận nhưng bỏ chính quận. Quận nêu rõ (stated_area: một
        # quận, không phủ định) thuộc thành phố của nháp thì ghi luôn khi nháp chưa có quận.
        district = extras.get("district")
        if district and draft.area is None and draft.city and city_for_area(district) == draft.city:
            draft.area = district
            touched.add("area")
        span = extras.get("range")
        if span and (draft.budget_min_vnd, draft.budget_hint_vnd) != tuple(span):
            draft.budget_min_vnd, draft.budget_hint_vnd = span
            touched |= {"budget_min", "budget_hint"}
        area = extras.get("area")
        if area and (draft.min_area_m2, draft.min_area_hard) != (area["value"], area["hard"]):
            draft.min_area_m2, draft.min_area_hard = area["value"], area["hard"]
            touched.add("min_area")
        if extras.get("scope") and draft.budget_scope is None:
            draft.budget_scope = extras["scope"]
            touched.add("budget_scope")
        if extras.get("cheapest") and not draft.prefer_cheapest:
            draft.prefer_cheapest = True
            touched.add("prefer_cheapest")
        approx = extras.get("approx")
        if approx is not None and draft.budget_approx != approx:
            draft.budget_approx = approx
            touched.add("budget_approx")
        # 18/11: số người đọc tất định ("hai người", "2 vợ chồng"); cụm ở chung không
        # số ("mấy đứa bạn") bật needs_people để hỏi kèm nút thay vì mặc định 1 người.
        people = extras.get("people")
        if people is not None:
            if draft.people != people:
                draft.people = people
                touched.add("people")
            if draft.needs_people:
                draft.needs_people = False
                touched.add("needs_people")
        elif extras.get("people_unclear") and draft.people is None and not draft.needs_people:
            draft.needs_people = True
            touched.add("needs_people")
        # 18/11: "gần trường/bệnh viện/bến xe" chưa có điểm đến → nhớ loại để hỏi đúng loại.
        kind = extras.get("destination_kind")
        if kind and not draft.destination and (draft.destination_kind != kind or not draft.needs_destination):
            draft.destination_kind = kind
            draft.needs_destination = True
            touched |= {"destination_kind", "needs_destination"}
        # 19/11 (r06): "bắt buộc có máy lạnh" → tiện ích bắt buộc (lọc cứng), bỏ khỏi
        # ưu tiên mềm. Chỉ cộng thêm; bỏ yêu cầu đi qua remove_preferences.
        drop = set(extras.get("drop") or [])
        if drop & set(draft.must_amenities):
            draft.must_amenities = [item for item in draft.must_amenities if item not in drop]
            touched.add("must_amenities")
        must = [name for name in extras.get("must") or []
                if name not in draft.must_amenities and name not in drop]
        if must:
            draft.must_amenities = [*draft.must_amenities, *must]
            touched.add("must_amenities")
            if set(must) & set(draft.preferences):
                draft.preferences = [item for item in draft.preferences if item not in must]
                touched.add("preferences")
        return touched

    def _confirmed_profile(self, session_id: str) -> Profile:
        session = self.repo.session(session_id)
        if not session["profile_json"]:
            raise DomainError("no_profile", "Chưa có hồ sơ đã xác nhận.", 409)
        return Profile.model_validate_json(session["profile_json"])

    def _profile_from_draft(self, session_id: str, session_row: dict | None = None,
                            *, legacy_caps: bool = False) -> Profile | None:
        """Hồ sơ từ nháp (chưa ghi gì): lần đầu dùng mức tiền nháp làm trần như
        auto-confirm ở FE; sau khi đã xác nhận chỉ áp trường nháp có bằng chứng
        (chat/agent/form), KHÔNG đổi trần tiền — tiền chỉ là gợi ý tới khi khách
        xác nhận qua form. None khi chưa đủ dữ liệu tối thiểu. `session_row` cho
        phép clarify dựng hồ sơ tạm với biến thể nháp không ghi."""
        session = session_row or self.repo.session(session_id)
        draft = DraftProfile.model_validate_json(session["draft_json"])
        scenario = Scenario(people=draft.people or 1, vehicles=1, electricity_kwh="140",
                            water_m3="3", moving_vnd=300_000, setup_vnd=200_000)
        if not session["profile_json"]:
            if not draft.city or draft.budget_hint_vnd is None:
                return None
            # AG-11: budget_scope "rent" → hint là trần THUÊ (max_rent_vnd), trần
            # tổng tạm bằng hint (thận trọng, không bịa hệ số phí); total/None →
            # hint là trần tổng tháng (hành vi cũ).
            # UX-01 (Q1, 12/11): mức tiền không nói rõ phạm vi hiểu là TIỀN THUÊ; chỉ
            # "tổng tháng/tổng chi phí" mới lọc theo tổng. Tiền thuê → không đặt
            # trần tổng (None), tổng tháng chỉ hiện dạng ước tính.
            if legacy_caps:
                # Chỉ để clarify đếm tác động (hiệu chỉnh gold HN-08): scope chưa nêu = trần
                # tổng; "rent" giữ thêm trần tổng bằng hint như trước.
                rent_cap = draft.budget_hint_vnd if draft.budget_scope == "rent" else None
                monthly_cap = draft.budget_hint_vnd
            elif draft.budget_scope == "total":
                rent_cap, monthly_cap = None, draft.budget_hint_vnd
            elif draft.budget_scope == "rent":
                rent_cap, monthly_cap = draft.budget_hint_vnd, None
            else:
                # Lỗi 1 (15/11): cách hiểu mức tiền chưa rõ → tìm theo cách CHẶT hơn
                # (cả tiền thuê lẫn tổng tháng đều không vượt mức khách nêu) để không
                # bao giờ công bố căn vượt trần theo MỘT trong hai cách hiểu; chip
                # budget_scope vẫn mời khách nới sang "chỉ trần tiền thuê".
                rent_cap, monthly_cap = draft.budget_hint_vnd, draft.budget_hint_vnd
            rent_floor = draft.budget_min_vnd if rent_cap is not None else None
            return Profile(city=draft.city, area=draft.area, room_type=draft.room_type or "room",
                           min_bedrooms=draft.bedrooms if (draft.room_type == "apartment" and draft.bedrooms) else None,
                           max_monthly_cost_vnd=monthly_cap, max_rent_vnd=rent_cap, min_rent_vnd=rent_floor,
                           min_area_m2=draft.min_area_m2, min_area_hard=draft.min_area_hard,
                           prefer_cheapest=draft.prefer_cheapest, budget_approx=draft.budget_approx,
                           scenario=scenario, must_amenities=list(draft.must_amenities),
                           preferences=[item for item in draft.preferences if item not in draft.must_amenities],
                           destination=draft.destination,
                           soft_description=draft.soft_description,
                           accept_estimated_data=draft.accept_estimated_data)
        base = Profile.model_validate_json(session["profile_json"])
        evidence = draft.evidence_ref
        updates: dict = {}
        if evidence.get("city") and draft.city:
            updates["city"] = draft.city
        if evidence.get("area"):
            updates["area"] = draft.area
        if evidence.get("room_type") and draft.room_type:
            updates["room_type"] = draft.room_type
            updates["min_bedrooms"] = draft.bedrooms if (
                draft.room_type == "apartment" and evidence.get("bedrooms")) else None
        scenario_update = {}
        if evidence.get("people") and draft.people:
            scenario_update["people"] = draft.people
        must = list(base.must_amenities)
        if evidence.get("must_amenities"):
            # Nháp là nguồn chính: lần đầu chat chạm tới tiện ích bắt buộc, nháp đã được
            # gieo từ hồ sơ (_seed_must) nên "bỏ máy giặt" thực sự bỏ được.
            must = list(draft.must_amenities)
            updates["must_amenities"] = must
        if evidence.get("preferences") or evidence.get("must_amenities"):
            updates["preferences"] = [item for item in draft.preferences if item not in must]
        if evidence.get("destination"):
            updates["destination"] = draft.destination
        if evidence.get("accept_estimated_data") and draft.accept_estimated_data:
            updates["accept_estimated_data"] = True
        if evidence.get("soft_description"):
            updates["soft_description"] = draft.soft_description
        if scenario_update:
            updates["scenario"] = base.scenario.model_copy(update=scenario_update)
        # AG-11: chip đổi budget_scope trên hồ sơ đã xác nhận. UX-01: một mức tiền
        # chỉ thuộc MỘT phạm vi, nên đổi sang phạm vi này thì bỏ trần phạm vi kia.
        if evidence.get("budget_scope") and draft.budget_scope == "rent" and draft.budget_hint_vnd:
            updates["max_rent_vnd"] = draft.budget_hint_vnd
            updates["max_monthly_cost_vnd"] = None
            updates["min_rent_vnd"] = draft.budget_min_vnd
        elif evidence.get("budget_scope") and draft.budget_scope == "total" and draft.budget_hint_vnd:
            updates["max_monthly_cost_vnd"] = draft.budget_hint_vnd
            updates["max_rent_vnd"] = None
            updates["min_rent_vnd"] = None
        if evidence.get("budget_min") and base.max_rent_vnd is not None and not updates.get("max_monthly_cost_vnd"):
            updates["min_rent_vnd"] = draft.budget_min_vnd
        if evidence.get("min_area"):
            updates["min_area_m2"] = draft.min_area_m2
            updates["min_area_hard"] = draft.min_area_hard
        if evidence.get("prefer_cheapest"):
            updates["prefer_cheapest"] = draft.prefer_cheapest
        if evidence.get("budget_approx"):
            updates["budget_approx"] = draft.budget_approx
        return base.model_copy(update=updates) if updates else base

    def room_reference_in(self, ref: str, visible: dict) -> str | None:
        """AG-05: resolver đầy đủ trong agent_guard, bó trong danh sách đang có.
        room_ref do model viết nên chấp nhận cả dạng trần ("3", "thứ ba", "đầu tiên")."""
        return resolve_model_room_ref(ref, [{"room_id": room_id} for room_id in visible])

    def _strip_money_for_decision(self, context: dict) -> dict:
        """Ngữ cảnh gửi Jev: không tiền tuyệt đối, không thu nhập (PLAN AG-11)."""
        from .decisions import decision_context
        return decision_context(context)

    def _apply_clarification_choice(self, session_id: str, best: dict):
        """Tự chấp nhận cách hiểu phổ biến nhất (p_max ≥ ngưỡng): áp vào nháp ở
        trạng thái inferred kèm nhãn clarify:auto — khách vẫn sửa được.
        HN-13.2: field ASK_ONLY (city/budget_cap/destination) KHÔNG bao giờ tự áp —
        khách chưa nói gì về chúng, chip tồn tại để khách chọn."""
        interpretation = best["interpretation"]
        from .clarify import ASK_ONLY_FIELDS, canonical_field
        if canonical_field(interpretation.get("field", "")) in ASK_ONLY_FIELDS or interpretation.get("ask_only"):
            # 18/11: số người khi khách đã nói ở chung cũng chỉ khách chọn (ask_only).
            return None
        # Lỗi 1 (15/11): cách hiểu mức tiền CHƯA RÕ không được tự chấp nhận theo
        # cách LỎNG ("chỉ trần tiền thuê") — tự chấp nhận khi p_max cao chỉ hợp lệ
        # cho cách hiểu CHẶT (trần tổng tháng), còn cách hiểu lỏng phải do khách
        # bấm chip chọn; nếu không thì phạm vi "cả hai cách hiểu" bị phá.
        if canonical_field(interpretation.get("field", "")) == "budget_scope" \
                and interpretation.get("scope") == "rent":
            return None
        session = self.repo.session(session_id)
        draft = self._draft(session_id)
        field = {"destination_radius": "destination", "budget_scope": "budget"}.get(
            interpretation["field"], interpretation["field"])
        key = "budget_scope" if field == "budget" else field
        value = (interpretation.get("radius_m") if field == "destination" else
                 interpretation.get("scope") if field == "budget" else interpretation.get("value"))
        current = (draft.destination.max_distance_m if field == "destination" and draft.destination
                   else getattr(draft, key, None))
        if draft.field_status.get(key) == "confirmed" and value != current:
            return None
        if session["profile_json"]:
            base = Profile.model_validate_json(session["profile_json"])
            if (field == "destination" and base.destination and value > base.destination.max_distance_m
                    or field in {"area", "room_type"} and getattr(base, field) and value != getattr(base, field)
                    or field == "people" and value < base.scenario.people
                    or field == "budget" and draft.budget_hint_vnd
                    and (base.max_monthly_cost_vnd is not None and draft.budget_hint_vnd > base.max_monthly_cost_vnd
                         or interpretation.get("scope") == "rent" and base.max_rent_vnd is not None
                         and draft.budget_hint_vnd > base.max_rent_vnd)):
                return None
        evidence = f"clarify:auto-r{session['draft_revision'] + 1}"
        if field == "destination" and draft.destination:
            draft.destination = draft.destination.model_copy(
                update={"max_distance_m": interpretation["radius_m"]})
            draft.field_status["destination"] = "inferred"
            draft.evidence_ref["destination"] = evidence
        elif field == "budget":
            draft.budget_scope = interpretation["scope"]
            draft.field_status["budget_scope"] = "inferred"
            draft.evidence_ref["budget_scope"] = evidence
        elif field in {"area", "room_type", "people"}:
            setattr(draft, field, value)
            draft.field_status[field] = "inferred"
            draft.evidence_ref[field] = evidence
        else:
            return None
        self.repo.update_draft(session_id, DraftProfile.model_validate(draft.model_dump()),
                               session["draft_revision"])
        return best["label"]

    def _clarification_payload(self, session_id: str, field: str | None = None,
                               decision_cache: dict | None = None) -> dict | None:
        """AG-11: dựng lựa chọn từ kho thật, Jev/luật quyết định hỏi hay tự chấp nhận."""
        from . import clarify as clarify_layer, decisions as decisions_layer
        clarification = clarify_layer.build_clarification(self, session_id, field=field)
        if clarification is None:
            return None
        context = self._strip_money_for_decision(self._agent_context(self.repo.session(session_id)))
        mode = "rules" if self.interpreter.mode != "openai" else None
        cache_key = hashlib.sha256(json.dumps([clarification, context], sort_keys=True,
                                              ensure_ascii=False).encode()).hexdigest()
        cached = decision_cache.get(cache_key) if decision_cache is not None else None
        if cached is None:
            decision, best, decided_by, error = decisions_layer.decide(clarification, context, mode=mode)
            if decision_cache is not None:
                decision_cache[cache_key] = (decision, best, decided_by, error, clarification)
        else:
            decision, best, decided_by, error, clarification = cached
        self._record_step("decision", clarification.get("field") or "clarify", True,
                          f"quyết định={decision}; decided_by={decided_by}"
                          + (f"; lỗi provider={error}" if error else ""))
        if decision == "accept" and best is not None:
            label = self._apply_clarification_choice(session_id, best)
            if label is not None:
                # HN-13.2: giả định là CÂU NGƯỜI ĐỌC, không phải nhãn chip có số.
                return {"assumed": clarify_layer.assumption_sentence(best) or clarify_layer.option_label(best),
                        "field": clarification["field"],
                        "decided_by": decided_by}
        return clarify_layer.to_dto(clarification, decided_by)

    def _agent_phase(self, session_id: str) -> str:
        """HN-11: pha agent suy từ trạng thái phiên (không LLM): interview khi
        chưa có kết quả published; results khi đã published; transaction khi đã
        có lịch xem hoặc hội thoại chủ nhà mở từ phiên này."""
        row = self.repo.db.execute(
            "SELECT 1 FROM hm_runs WHERE session_id=? AND published_at IS NOT NULL LIMIT 1",
            (session_id,)).fetchone()
        if not row:
            return "interview"
        viewing = self.repo.db.execute(
            "SELECT 1 FROM hm_viewings WHERE session_id=? LIMIT 1", (session_id,)).fetchone()
        conversation = self.repo.db.execute(
            "SELECT 1 FROM hm_conversations WHERE session_id=? LIMIT 1", (session_id,)).fetchone()
        return "transaction" if (viewing or conversation) else "results"

    def _can_ask_clarification(self, session_id: str) -> bool:
        published = self.repo.db.execute(
            "SELECT 1 FROM hm_runs WHERE session_id=? AND published_at IS NOT NULL LIMIT 1",
            (session_id,)).fetchone()
        return bool(published or self.repo.session(session_id)["clarification_questions"] < 2)

    def _limit_clarification_response(self, session_id: str, response: dict) -> None:
        """Chỉ đếm câu hỏi đã gửi, trong transaction của lượt nên retry không tăng đôi."""
        dto = response.get("clarification") or {}
        questions = response.get("questions") or []
        message = response.get("message") or ""
        actual_questions = [question for question in questions if "?" in question]
        question = dto.get("question") or (actual_questions[0] if actual_questions else
                                            message if "?" in message else None)
        if not question:
            return
        if dto.get("field") in {"relax", "conflict"}:
            # Nút nới điều kiện (no_match) và nút gỡ xung đột là lựa chọn hệ thống đưa ra
            # sau một lần tìm/ghi, không phải câu phỏng vấn: không tính vào giới hạn hỏi
            # và không bị giới hạn đó thay bằng một lượt tự xác nhận.
            return
        if dto.get("field") in {"people", "destination"}:
            from .clarify import blocking_destination, blocking_people
            draft = self._draft(session_id)
            if (dto["field"] == "people" and blocking_people(draft)
                    or dto["field"] == "destination" and blocking_destination(draft)):
                # 18/11: khách TỰ nói ở chung / "gần trường" mà chưa rõ — câu hỏi này làm
                # rõ lời khách, không phải phỏng vấn thêm: không đếm, không bị giới hạn
                # thay bằng lượt tìm theo mặc định (1 người / bỏ điểm đến).
                return
        if not self._can_ask_clarification(session_id):
            # HN-13.3.3: hết quyền hỏi NHƯNG hồ sơ đã đủ dữ liệu tối thiểu → CHẠY TÌM
            # luôn (deterministic), không đẩy khách sang form. Chỉ form khi chưa đủ.
            profile = self._profile_from_draft(session_id)
            if profile is not None:
                try:
                    fresh = self.repo.session(session_id)
                    result = self.confirm(session_id, Actor(id=self.repo.session(session_id)["owner_id"],
                                                             role="renter"),
                                           profile, fresh["draft_revision"])
                    scope = (no_match_scope(self, session_id, profile, fresh["profile_json"])
                             if result["status"] != "published" else None)
                    response.update(clarification=None, questions=None,
                        message=confirm_template(confirm_data(result, profile, scope)),
                        status=result["status"],
                        suggested_prompts=self._suggested_prompts(session_id),
                        criteria=self._criteria_projection(session_id))
                    self._record_step("guard", "limit_confirm", True,
                                      "Hết ngân sách câu hỏi nhưng nhu cầu đủ — đã chạy tìm trực tiếp")
                    return
                except DomainError:
                    pass  # lỗi nghiệp vụ (CAS…) → giữ nhánh form bên dưới
            response.update(clarification=None, questions=None,
                message="Mình cần thêm thông tin để tìm chính xác. Bạn điền các mục còn thiếu trong “Nhu cầu của tôi” rồi xác nhận nhé.")
            return
        if dto.get("question"):
            if dto["question"].count("?") > 1:
                dto["question"] = dto["question"].split("?", 1)[0] + "?"
            response["questions"] = [dto["question"]]
            if "?" in message and dto["question"] not in message:
                response["message"] = dto["question"]
        elif actual_questions:
            # Các dòng lựa chọn/giải thích không phải câu hỏi vẫn được giữ.
            response["questions"] = [question.split("?", 1)[0] + "?" if question.count("?") > 1 else question] + [
                value for value in questions if "?" not in value]
            if "?" in message and not message.startswith(response["questions"][0]):
                response["message"] = response["questions"][0]
        if (response.get("message") or "").count("?") > 1:
            response["message"] = message.split("?", 1)[0] + "?"
        self.repo.db.execute(
            "UPDATE hm_sessions SET clarification_questions=clarification_questions+1 WHERE id=?", (session_id,))

    def _suggested_prompts(self, session_id: str) -> list[str]:
        """HN-13.2: có câu hỏi đang chờ → KHÔNG chip trạng thái (chỉ chip của câu
        đó, FE render từ clarification). awaiting_confirmation → chip động từ kho
        (điểm mốc thật + mức tiền từ phân bố, tối đa 4, đều là chip chữ); các
        trạng thái khác giữ chip published hiện có."""
        pending = self._pending_clarification.get(session_id)
        if pending:
            return []
        try:
            owner = self.repo.session(session_id)["owner_id"]
            results = self.results(session_id, Actor(id=owner, role="renter"))
        except DomainError:
            return []
        if results["status"] == "awaiting_confirmation":
            from .clarify import state_chips
            return state_chips(self, session_id)
        return results.get("suggested_prompts") or []

    @staticmethod
    def _next_prompts(session: dict, status: str, diagnostics: dict | None = None) -> list[str]:
        """Câu trả lời gợi ý tất định theo điều agent đang chờ (không LLM, không số lạ từ kho).
        Mỗi câu là tin nhắn người thuê gửi được ngay; không câu nào tự đổi điều kiện cứng.
        HN-13.2: chip chờ xác nhận (thành phố/mức tiền cố định) bỏ — thay bằng chip
        động từ kho ở _suggested_prompts (state_chips)."""
        draft = DraftProfile.model_validate_json(session["draft_json"])
        if status == "published":
            prompts = ["Đặt lịch xem căn đầu tiên", "Tính tổng chi phí căn đầu tiên"]
            # UX-09: ưu tiên điều người thuê vừa nêu mà danh sách chưa chắc đáp ứng.
            wanted = re.search(r"(\d{2,3})\s*(?:m2|m²|mét vuông)", draft.soft_description or "", re.IGNORECASE)
            prompts.append(f"Chỉ xem căn từ {wanted.group(1)} m²" if wanted else "So sánh hai căn đầu")
            return prompts
        if status in ("no_match", "needs_verification"):
            prompts = []
            if draft.budget_hint_vnd:
                prompts.append("Nới ngân sách thêm 1 triệu")
            prompts.append("Đổi khu vực khác")
            return prompts
        return []

    def _criteria_projection(self, session_id: str) -> dict:
        """WS-01: tiêu chí server đang giữ — không thu nhập; số tiền là gợi ý nháp."""
        draft = self._draft(session_id)
        return {"city": draft.city, "area": draft.area, "room_type": draft.room_type,
                "budget_hint_vnd": draft.budget_hint_vnd,
                "destination": draft.destination.label if draft.destination else None}

    def _agent_context(self, session: dict) -> dict:
        """Ngữ cảnh lượt agent: nháp + hồ sơ đã xác nhận (bỏ thu nhập) + 6 lượt
        chat gần nhất đã PII-mask tại lúc ghi. Không bao gồm thu nhập."""
        draft = DraftProfile.model_validate_json(session["draft_json"])
        confirmed = json.loads(session["profile_json"]) if session["profile_json"] else None
        if confirmed:
            confirmed.pop("monthly_income_vnd", None)
        rows = self.repo.db.execute(
            "SELECT speaker,text FROM hm_chat_transcripts WHERE session_id=? "
            "ORDER BY created_at DESC LIMIT 6", (session["id"],)).fetchall()
        return {"draft": draft.model_dump(mode="json"),
                "confirmed_profile": confirmed,
                "recent_chat": [f"{row['speaker']}: {row['text']}" for row in reversed(rows)],
                "notes": "Mức tiền đã ghi là gợi ý trần tổng tháng do khách nêu; "
                         "điểm đến chỉ đặt qua update_needs sau khi find_place tra được."}

    def _record_step(self, kind: str, name, ok: bool, summary: str, duration_ms: int = 0) -> None:
        """HN-05: gom một sự kiện của lượt đang chạy (llm|tool|guard|decision).
        Summary do nguồn đã redact cung cấp (registry summarize, chuỗi tĩnh)."""
        recording = self._turn_recording
        if recording is None or len(recording["steps"]) >= 40:
            return  # không có lượt đang chạy (Jev ngữ cảnh) hoặc quá 40 bước
        recording["steps"].append({"kind": kind, "name": str(name)[:60], "ok": bool(ok),
                                   "summary": str(summary)[:200], "duration_ms": int(duration_ms)})

    def _write_agent_turn_record(self, session_id: str, actor: Actor, response: dict,
                                 usage: dict, provider_error: str | None,
                                 provenance: dict | None = None) -> None:
        """HN-05: ghi 1 dòng hm_agent_turns + N dòng hm_agent_steps cho lượt vừa chạy.
        Không lưu prompt hay câu trả lời thô — transcript đã PII-mask nằm ở
        hm_chat_transcripts với retention riêng. Chạy trong transaction của lượt."""
        recording = self._turn_recording or {}
        clarification = response.get("clarification") or {}
        if provider_error:
            outcome = "error"
        elif response.get("intent") == "landlord_handover":
            outcome = "handover"
        elif clarification.get("question") or response.get("questions"):
            outcome = "asked"
        elif response.get("message") == SAFE_REPLY:
            outcome = "safe_reply"
        else:
            outcome = "answered"
        turn_id = recording.get("turn_id") or str(uuid4())
        try:
            self.repo.db.execute(
                "INSERT INTO hm_agent_turns(turn_id,session_id,user_id,started_at,duration_ms,"
                "agent_mode,model,llm_calls,input_tokens,output_tokens,cost_usd,decided_by,"
                "outcome,error_code,phase) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (turn_id, session_id, actor.id, recording.get("started_at") or conversations.utc_now(),
                 int((time.monotonic() - recording["t0"]) * 1000) if recording.get("t0") else 0,
                 response.get("agent_mode"), getattr(self.interpreter, "model", None)
                 if self.interpreter.mode == "openai" else None,
                 int(usage.get("logical_calls") or 0), usage.get("input_tokens"),
                 usage.get("output_tokens"),
                 (provenance or {}).get("cost_usd"),
                 clarification.get("decided_by"), outcome, provider_error,
                 (provenance or {}).get("phase")))
            # psycopg has no lastrowid; the UNIQUE(session_id, turn_id) key works on both backends.
            turn_row_id = self.repo.db.execute("SELECT id FROM hm_agent_turns WHERE session_id=? AND turn_id=?",
                                               (session_id, turn_id)).fetchone()["id"]
            for seq, step in enumerate(recording.get("steps") or [], 1):
                self.repo.db.execute(
                    "INSERT INTO hm_agent_steps(turn_row_id,seq,kind,name,duration_ms,ok,summary) "
                    "VALUES(?,?,?,?,?,?,?)",
                    (turn_row_id, seq, step["kind"], step["name"], step.get("duration_ms", 0),
                     1 if step.get("ok", True) else 0, step.get("summary", "")))
        finally:
            self._turn_recording = None

    def _turn_context(self, session: dict, actor: Actor) -> dict:
        """HN-04: ngữ cảnh đầy đủ một lượt agent — nháp + hồ sơ (không thu nhập),
        workspace (view, căn chọn, ≤30 căn dạng gọn), top 5 kết quả hiện tại,
        bộ nhớ sở thích (chỉ khi khách đồng ý), tóm tắt hội thoại. Không tiền
        tuyệt đối ngoài trần khách nêu; không bao giờ có monthly_income_vnd.
        tọa độ điểm neo từ thiết bị không đi vào model (build_context,
        build_engine_grounding đều đọc từ đây) — chỉ còn nhãn/nguồn/bán kính."""
        context = self._agent_context(session)
        context["draft"] = redact_destination(context["draft"])
        context["confirmed_profile"] = redact_destination(context["confirmed_profile"])
        context["memory"] = memory.recall(self.repo, session["owner_id"])
        row = self.repo.db.execute("SELECT summary_json FROM hm_sessions WHERE id=?",
                                   (session["id"],)).fetchone()
        if row and row["summary_json"]:
            try:
                summary = json.loads(row["summary_json"])
                context["summary"] = summary.get("text")
            except (ValueError, TypeError):
                context["summary"] = None
        workspace = self._workspace.get(session["id"]) or {}
        draft = self._draft(session["id"])
        destination = draft.destination
        rooms_by_id = {room.id: room for room in self.catalog.rooms()}

        def _distance(room_id: str):
            if not destination:
                return None
            room = rooms_by_id.get(room_id)
            distance = catalog_distance_m(room, destination) if room else None
            return int(distance) if distance is not None else None

        entries: list[dict] = []
        results = self.results(session["id"], actor)["results"]
        by_id = {item["room_id"]: item for item in results}
        for room_id in (workspace.get("visible_room_ids") or [])[:30]:
            item = by_id.get(room_id)
            if item is not None:
                entry = {"room_id": item["room_id"], "title": item["title"],
                         "monthly_total_vnd": (item.get("cost") or {}).get("monthly_total_vnd")}
            else:
                room = rooms_by_id.get(room_id)
                if room is None or not room.published:
                    continue
                entry = {"room_id": room.id, "title": room.title.split(". ")[0],
                         "rent_vnd": room.quote.rent_vnd}
            entry["distance_m"] = _distance(room_id)
            entries.append(entry)
        context["workspace"] = {"view": workspace.get("view"),
                                "selected_room_id": workspace.get("selected_room_id"),
                                "rooms": entries}
        context["current_results"] = [
            {"room_id": item["room_id"], "title": item["title"],
             "monthly_total_vnd": (item.get("cost") or {}).get("monthly_total_vnd"),
             "distance_m": _distance(item["room_id"])}
            for item in results[:5]]
        return context

    def _refresh_conversation_summary(self, session_id: str) -> None:
        """HN-04: tóm tắt hội thoại (≤ ~600 token) cập nhật mỗi 4 lượt bằng một
        lần gọi LLM rẻ không tools, lưu `hm_sessions.summary_json`. Văn bản tóm
        tắt đi qua redact hai lần (vào và ra) — không tiền, SĐT, email, thu nhập.
        Best-effort: mọi lỗi chỉ bỏ qua, không bao giờ làm hỏng lượt đã xong."""
        if self.interpreter.mode != "openai":
            return
        try:
            count = self.repo.db.execute(
                "SELECT COUNT(*) AS c FROM hm_agent_requests WHERE session_id=?",
                (session_id,)).fetchone()["c"]
            if count == 0 or count % 4 != 0:
                return
            rows = self.repo.db.execute(
                "SELECT speaker,text FROM hm_chat_transcripts WHERE session_id=? "
                "ORDER BY created_at DESC LIMIT 12", (session_id,)).fetchall()
            transcript = redact("\n".join(f"{row['speaker']}: {row['text']}"
                                          for row in reversed(rows)))[:4000]
            completion = self.interpreter.client.chat.completions.create(
                model=self.interpreter.model,
                messages=[{"role": "system", "content": SUMMARY_SYSTEM_PROMPT},
                          {"role": "user", "content": transcript}],
                max_completion_tokens=300)
            text = redact((completion.choices[0].message.content or "").strip())[:1200]
            if text:
                with self.repo.db:
                    self.repo.db.execute("UPDATE hm_sessions SET summary_json=? WHERE id=?",
                        (json.dumps({"text": text, "turns": count}, ensure_ascii=False), session_id))
        except Exception:
            return  # tóm tắt là tối ưu; lỗi provider không được phá lượt chat

    def agent_trace(self, session_id: str, actor: Actor) -> dict:
        """HN-05: chẩn đoán lượt gần nhất đọc từ bảng bền (hm_agent_turns/steps);
        chỉ chủ phiên. Không có prompt/câu trả lời thô ở đây."""
        with self.lock:
            require("results:read", actor)
            session = self._session_for(session_id, actor, "renter")
            turn = self.repo.db.execute(
                "SELECT * FROM hm_agent_turns WHERE session_id=? ORDER BY started_at DESC LIMIT 1",
                (session["id"],)).fetchone()
            chat = None
            if turn:
                steps = [dict(row) for row in self.repo.db.execute(
                    "SELECT seq,kind,name,duration_ms,ok,summary FROM hm_agent_steps "
                    "WHERE turn_row_id=? ORDER BY seq", (turn["id"],))]
                chat = {**dict(turn), "steps": steps}
            return {"chat": chat,
                    "results": (self._traces.get(session["id"]) or {}).get("results")}

    def confirm(self, session_id: str, actor: Actor, profile: Profile, expected_revision: int) -> dict:
        with self.lock:
            # HN-13.2: có run mới → câu hỏi đang chờ hết hiệu lực.
            self._pending_clarification.pop(session_id, None)
            with self.repo.guard():
                session = self._session_for(session_id, actor, "renter")
                require("profile:confirm", actor, Resource.for_session(session))
                unknown = set(profile.must_amenities + profile.preferences) - AMENITIES
                if unknown:
                    raise DomainError("invalid_amenity", "Chọn tiện ích trong từ điển được hỗ trợ.", 422)
                if len(profile.preferences) != len(set(profile.preferences)) or len(profile.must_amenities) != len(set(profile.must_amenities)):
                    raise DomainError("invalid_amenity", "Tiện ích không được lặp lại.", 422)
                offered = DraftProfile.model_validate_json(session["draft_json"]).preferences
                session = self.repo.confirm_profile(session_id, expected_revision, profile)
                run = self.repo.create_run(session, self.catalog.version)
            # Remember non-financial preferences only when the renter consented.
            if memory.consented(self.repo, actor.id):
                catalog = self.catalog.rooms()
                saved_ids = set(self.repo.saved_room_ids(actor.id))
                saved = memory.saved_signals([room for room in catalog if room.id in saved_ids], catalog)
                memory.remember(self.repo, actor.id, session_id, profile, offered, saved)
            # The ledger must commit before the independently persisted graph starts.
            self._generate(run["id"])
            return self.results(session_id, actor)

    def _auto_confirm(self, session_id: str, actor: Actor, budget_hint: int | None = None) -> dict | None:
        """UX-02 (12/11): lượt chat/chip đủ dữ liệu (thành phố + mức tiền) thì BACKEND tự
        xác nhận hồ sơ từ nháp và xếp hạng ngay trong cùng lượt — frontend không dựng hồ
        sơ nữa. Đã có hồ sơ: chỉ áp trường nháp có bằng chứng; mức tiền chỉ đổi khi lượt
        này vừa đọc mức tiền tường minh (`budget_hint`). Không có gì đổi hoặc chưa đủ dữ
        liệu thì trả None; lỗi xung đột (409) cũng None để lượt sau thử lại."""
        try:
            from .clarify import blocking_field
            if blocking_field(self, session_id):
                # 18/11: khách nói ở chung / "gần trường" mà chưa rõ → hỏi trước, không
                # tự tìm theo mặc định 1 người hay bỏ mất điểm đến.
                return None
            profile = self._profile_from_draft(session_id)
            if profile is None:
                return None
            session = self.repo.session(session_id)
            if session["profile_json"]:
                base = Profile.model_validate_json(session["profile_json"])
                profile = apply_explicit_budget(self, session_id, profile, budget_hint)
                if profile.model_dump() == base.model_dump():
                    return None
            return self.confirm(session_id, actor, profile, session["draft_revision"])
        except DomainError:
            return None

    def _generate(self, run_id: str):
        start = time.monotonic()
        try:
            self.recommendation_graph.invoke({"run_id": run_id}, self._config(run_id))
        except Exception:
            with self.repo.guard():
                self.repo.fail_generation(run_id)
        finally:
            run = self.repo.run(run_id)
            self.metrics.generation(run["status"], run["diagnostics"].get("algorithm", "unavailable"),
                                    time.monotonic() - start)

    def patch_draft(self, session_id: str, actor: Actor, patch: DraftPatch) -> dict:
        result = self._patch_draft(session_id, actor, patch)
        # UX-02: chip làm rõ → tự xác nhận và xếp hạng ngay (form "Nhu cầu của tôi" vẫn
        # chỉ ghi nháp, hồ sơ chốt khi người thuê bấm lưu → /confirm).
        if getattr(patch, "source", "form") == "clarify":
            return self._after_clarify_patch(session_id, actor, result)
        return result

    def _after_clarify_patch(self, session_id: str, actor: Actor, result: dict) -> dict:
        """18/11: sau khi khách bấm chip — đủ dữ liệu thì tìm và trả câu kết quả thật;
        còn thiếu (thành phố, mức tiền, số người khi khách nói ở chung, "gần trường"
        chưa nêu tên) thì hỏi tiếp ĐÚNG thứ đó kèm nút. Trước đây giao diện luôn báo
        "đã tìm lại" dù chưa tìm, và câu hỏi tiếp theo không có nút."""
        from . import clarify as clarify_layer
        with self.lock, self.repo.guard():
            previous_profile_json = self.repo.session(session_id)["profile_json"]
            confirmed = self._auto_confirm(session_id, actor)
            if confirmed is not None:
                profile = self._confirmed_profile(session_id)
                relax, scope = None, None
                if confirmed["status"] != "published":
                    scope = no_match_scope(self, session_id, profile, previous_profile_json)
                    try:
                        relax = _relaxation_clarification(self, session_id, profile)
                    except Exception:
                        relax = None
                message = confirm_template(confirm_data(confirmed, profile, scope, relax_option_count(relax)))
                return {**self.session(session_id, actor), "status": confirmed["status"], "questions": [],
                        "message": message, "clarification": relax}
            draft = self._draft(session_id)
            missing = ("city" if not draft.city
                       else "budget_cap" if self._profile_from_draft(session_id) is None
                       else clarify_layer.blocking_field(self, session_id))
            if missing is None:
                # Lựa chọn trùng điều kiện đã tìm: nói thật, không báo "đã tìm lại".
                message = ("Lựa chọn này không đổi điều kiện tìm nên danh sách hiện tại vẫn đúng."
                           if previous_profile_json else (result.get("questions") or [None])[0])
                return {**result, "message": message, "clarification": None}
            payload = self._clarification_payload(session_id, field=missing)
            if payload and payload.get("question") and payload.get("options"):
                question = payload["question"]
                self._pending_clarification[session_id] = {"field": payload.get("field"), "question": question}
            else:
                payload = None
                question = (result.get("questions") or [clarify_layer.question_for(missing)])[0]
            return {**self.session(session_id, actor), "status": "needs_clarification",
                    "questions": [question], "message": question, "clarification": payload}

    def _city_service_areas(self) -> dict[str, tuple[float, float, float, float]]:
        """khung bao từng thành phố từ các căn đang `published` có tọa độ
        trong catalog, nới thêm 0,05° mỗi phía — (min_lat, max_lat, min_lng,
        max_lng). Tính lại mỗi lần gọi, không cache ở module."""
        areas: dict[str, tuple[float, float, float, float]] = {}
        for room in self.catalog.rooms():
            if not room.published or room.latitude is None or room.longitude is None:
                continue
            box = areas.get(room.city)
            areas[room.city] = ((room.latitude, room.latitude, room.longitude, room.longitude) if box is None
                                else (min(box[0], room.latitude), max(box[1], room.latitude),
                                      min(box[2], room.longitude), max(box[3], room.longitude)))
        pad = 0.05
        return {city: (box[0] - pad, box[1] + pad, box[2] - pad, box[3] + pad)
                for city, box in areas.items()}

    @staticmethod
    def _cities_containing(latitude: float, longitude: float,
                           areas: dict[str, tuple[float, float, float, float]]) -> set[str]:
        """Các thành phố có khung bao chứa vị trí; khung chồng lấn (hai phố gần
        nhau trong kho nhỏ) do caller xử lý theo nháp."""
        return {city for city, box in areas.items()
                if box[0] <= latitude <= box[1] and box[2] <= longitude <= box[3]}

    def set_device_destination(self, session_id: str, actor: Actor, latitude: float,
                               longitude: float, accuracy_m: float, allow_routing: bool,
                               expected_draft_revision: int) -> dict:
        """đặt điểm neo từ vị trí hiện tại của thiết bị — endpoint riêng,
        patch_draft từ chối destination.source="device". Tọa độ được làm tròn 3
        chữ số (~100 m) TRƯỚC khi kiểm tra hay lưu; không log tọa độ. Ghi xong chạy
        đúng đường chip làm rõ (_after_clarify_patch: tự xác nhận, xếp hạng, trả
        message/clarification). Đồng ý chỉ đường lưu trong process — khởi động lại
        thì về KHÔNG đồng ý."""
        from .clarify import DESTINATION_RADIUS_M
        latitude, longitude = round(latitude, 3), round(longitude, 3)
        with self.lock, self.repo.guard():
            session = self._session_for(session_id, actor, "renter")
            require("draft:patch", actor, Resource.for_session(session))
            if accuracy_m > 2000:
                raise DomainError("location_imprecise",
                                  "Vị trí trên máy chưa đủ chính xác. Bạn gõ tên trường, công ty "
                                  "hoặc địa chỉ nhé.", 422)
            areas = self._city_service_areas()
            containing = self._cities_containing(latitude, longitude, areas)
            draft = self._draft(session_id)
            if draft.city:
                if draft.city not in containing:
                    if containing:
                        raise DomainError("outside_city",
                                          f"Phiên này đang tìm phòng ở {draft.city} còn vị trí hiện tại "
                                          "của bạn ở nơi khác. Bạn gõ tên nơi muốn ở gần nhé.", 422)
                    raise DomainError("outside_service_area",
                                      "Vị trí hiện tại của bạn nằm ngoài Hà Nội và TP.HCM. "
                                      "Bạn gõ tên nơi muốn ở gần nhé.", 422)
                city = draft.city
            elif not containing:
                raise DomainError("outside_service_area",
                                  "Vị trí hiện tại của bạn nằm ngoài Hà Nội và TP.HCM. "
                                  "Bạn gõ tên nơi muốn ở gần nhé.", 422)
            else:
                # Khung bao hai thành phố chồng lấn thì lấy thành phố có tâm khung
                # gần vị trí nhất (tất định), đồng tên break tie.
                def _center_distance(name: str) -> tuple[float, str]:
                    box = areas[name]
                    return (routes_map.haversine_m(latitude, longitude,
                                                   (box[0] + box[1]) / 2, (box[2] + box[3]) / 2), name)
                city = min(containing, key=_center_distance)
            evidence = f"clarify:r{expected_draft_revision + 1}"
            draft.destination = Destination(label="Vị trí hiện tại của bạn", latitude=latitude,
                                            longitude=longitude, uncertainty_m=max(accuracy_m, 100),
                                            max_distance_m=DESTINATION_RADIUS_M, source="device")
            draft.field_status["destination"] = "confirmed"
            draft.evidence_ref["destination"] = evidence
            draft.needs_destination = False
            if not draft.city:
                draft.city = city
                draft.field_status["city"] = "inferred"
                draft.evidence_ref["city"] = evidence
            self.repo.update_draft(session_id, DraftProfile.model_validate(draft.model_dump()),
                                   expected_draft_revision)
            self._route_consent[session_id] = bool(allow_routing)
            result = {**self.session(session_id, actor), "status": "needs_clarification",
                      "questions": self._questions(session_id)}
        return self._after_clarify_patch(session_id, actor, result)

    def set_route_consent(self, session_id: str, actor: Actor, allow: bool) -> dict:
        """đổi đồng ý gửi tọa độ (đã làm tròn) ra dịch vụ chỉ đường ngoài.
        Chỉ người thuê chủ phiên; không đổi nháp/hồ sơ, không chạy lại tìm kiếm."""
        with self.lock:
            session = self._session_for(session_id, actor, "renter")
            require("session:read", actor, Resource.for_session(session))
            self._route_consent[session_id] = bool(allow)
            return {"allow": bool(allow)}

    def _patch_draft(self, session_id: str, actor: Actor, patch: DraftPatch) -> dict:
        with self.lock, self.repo.guard():
            session = self._session_for(session_id, actor, "renter")
            require("draft:patch", actor, Resource.for_session(session))
            # HN-13.2: khách bấm chip / ghi nháp → câu hỏi đang chờ được trả lời.
            self._pending_clarification.pop(session_id, None)
            fields = {"city", "area", "people", "preferences", "room_type", "bedrooms",
                      "needs_destination", "accept_estimated_data", "soft_description", "destination",
                      "budget_scope", "destination_radius_m"}
            # 02/12: trang "Nhu cầu của tôi" xoá được cả mức tiền trợ lý đọc từ câu khách. Các
            # trường tiền chỉ XOÁ được (về None), không bao giờ GHI qua patch: số tiền vẫn
            # chỉ đọc tất định từ câu của chính khách.
            clear_only = {"budget_hint_vnd", "budget_min_vnd", "monthly_budget_vnd", "budget_approx",
                          "must_amenities", "prefer_cheapest", "needs_people", "destination_kind", "min_area_m2",
                          "min_area_hard"}
            if set(patch.set) - fields or set(patch.clear_fields) - fields - clear_only:
                raise DomainError("invalid_patch", "Chỉ sửa trường nhu cầu nháp được hỗ trợ.", 422)
            if "budget_scope" in patch.set and patch.set["budget_scope"] not in {"rent", "total"}:
                raise DomainError("invalid_patch", "budget_scope chỉ là rent hoặc total.", 422)
            # điểm neo từ vị trí thiết bị chỉ đặt qua endpoint riêng
            # (set_device_destination — có làm tròn, kiểm vùng, hỏi đồng ý);
            # đường patch form/clarify không được mượn để ghi tọa độ tùy ý.
            destination_patch = patch.set.get("destination")
            if ((isinstance(destination_patch, dict) and destination_patch.get("source") == "device")
                    or (isinstance(destination_patch, Destination) and destination_patch.source == "device")):
                raise DomainError("invalid_patch",
                                  "Điểm neo từ vị trí thiết bị chỉ đặt qua nút “Dùng vị trí hiện tại”.", 422)
            # AG-11: chip bán kính điểm đến — key ảo dịch thành max_distance_m của
            # destination hiện có (không tạo destination khi chưa có).
            radius = patch.set.pop("destination_radius_m", None)
            values = json.loads(session["draft_json"])
            if radius is not None:
                if not values.get("destination"):
                    raise DomainError("invalid_patch", "Chưa có điểm đến để đổi bán kính.", 422)
                if not isinstance(radius, int) or not 500 <= radius <= 20000:
                    raise DomainError("invalid_patch", "Bán kính cần 500–20000 m.", 422)
                values["destination"]["max_distance_m"] = radius
                touched_radius = True
            else:
                touched_radius = False
            values.update(patch.set)
            if patch.set.get("people"):
                # 18/11: khách đã chọn/nhập số người → câu "ở chung mấy người" đã xong.
                values["needs_people"] = False
            for field in patch.clear_fields:
                values[field] = DraftProfile.model_fields[field].get_default(call_default_factory=True)
            if not isinstance(values["preferences"], list) or not all(isinstance(item, str) for item in values["preferences"]):
                raise DomainError("invalid_patch", "preferences cần là danh sách tiện ích.", 422)
            try:
                draft = DraftProfile.model_validate(values)
            except ValidationError:
                raise DomainError("invalid_patch", "Trường nhu cầu chưa hợp lệ.", 422) from None
            if set(draft.preferences + patch.remove_preferences) - AMENITIES:
                raise DomainError("invalid_amenity", "Chọn tiện ích trong từ điển được hỗ trợ.", 422)
            draft.preferences = [item for item in draft.preferences if item not in patch.remove_preferences]
            touched = set(patch.set) | ({"preferences"} if patch.remove_preferences else set())
            touched |= self._seed_must(session, draft, set(patch.remove_preferences))
            # AG-11: chip làm rõ gửi evidence `clarify:rN` và trạng thái confirmed;
            # FE thấy tiền tố clarify: là lượt vừa chọn cách hiểu → tự chạy vòng tìm.
            source_prefix = "clarify" if getattr(patch, "source", "form") == "clarify" else "form"
            evidence = f"{source_prefix}:r{patch.expected_draft_revision + 1}"
            if touched_radius:
                draft.field_status["destination"] = "confirmed"
                draft.evidence_ref["destination"] = evidence
            for field in patch.clear_fields:
                if field in clear_only:
                    # Trường không theo dõi trạng thái (tiền, cờ phụ): chỉ bỏ dấu vết cũ.
                    draft.field_status.pop(field, None)
                else:
                    draft.field_status[field] = "unknown"
                draft.evidence_ref.pop(field, None)
            for field in touched:
                # Explicit form input is confirmed; an emptied value goes back to unknown.
                if field in {"needs_destination", "accept_estimated_data"} or getattr(draft, field):
                    draft.field_status[field] = "confirmed"
                    draft.evidence_ref[field] = evidence
                else:
                    draft.field_status[field] = "unknown"
                    if source_prefix == "clarify" and field in {"area", "destination"}:
                        # Nút "nới khu vực"/"bỏ điểm đến" XÓA có chủ đích: giữ bằng chứng để
                        # hồ sơ đã xác nhận cũng bỏ ràng buộc đó (thiếu bằng chứng thì
                        # _profile_from_draft giữ nguyên khu cũ và nút không có tác dụng).
                        draft.evidence_ref[field] = evidence
                    else:
                        draft.evidence_ref.pop(field, None)
            draft = DraftProfile.model_validate(draft.model_dump())
            self.repo.update_draft(session_id, draft, patch.expected_draft_revision)
            return {**self.session(session_id, actor), "status": "needs_clarification", "questions": self._questions(session_id)}

    def _questions(self, session_id: str, has_changes: bool = True) -> list[str]:
        session = self.repo.session(session_id)
        draft = DraftProfile.model_validate_json(session["draft_json"])
        confirmed = json.loads(session["profile_json"]) if session["profile_json"] else {}
        questions = []
        # Không thẩm vấn. Số người/xe mặc định 1/1; mức tiền nói không rõ phạm vi
        # được hiểu là trần TIỀN THUÊ (khách nói "tổng tháng"/"gồm điện nước" thì
        # mới là tổng); điểm đến chưa rõ thì tạm xếp theo khu vực. Chỉ hỏi điều
        # chặn vòng tìm: chưa biết thành phố, chưa có mức tiền, hoặc điểm đến/số
        # người đã nhắc nhưng chưa rõ và kho dựng được nút (blocking_field).
        from . import clarify as clarify_layer
        if not draft.city and not draft.area:
            questions.append("Bạn muốn thuê tại thành phố nào?")
        elif self._profile_from_draft(session_id) is None:
            # 18/11: có nơi nhưng chưa có mức tiền thì CHƯA chạy tìm — hỏi mức tiền,
            # không hứa "kết quả sẽ tự hiện" (bấm chip thành phố trước đây nói vậy).
            questions.append(clarify_layer.question_for("budget_cap"))
        elif (blocked := clarify_layer.blocking_field(self, session_id)):
            questions.append(clarify_layer.KIND_QUESTIONS[draft.destination_kind]
                             if blocked == "destination" else "Bạn ở chung tổng cộng mấy người?")
        if not questions:
            notes = []
            if draft.needs_destination:
                notes.append("chưa rõ điểm đến nên tạm xếp theo khu vực — nhắn rõ tên trường/cơ sở để xếp gần hơn")
            if draft.budget_hint_vnd:
                notes.append("mức tiền nhắc được hiểu là tiền thuê (nói “tổng tháng” nếu bạn muốn lọc theo tổng), mặc định 1 người 1 xe")
            tail = ("; ".join(notes) + " — sai thì sửa trong \"Nhu cầu của tôi\"") if notes else "bạn có thể nhắn thêm tiện ích muốn ưu tiên"
            # AG-03: chỉ hứa run mới khi lượt vừa ĐỔI nhu cầu; nhu cầu không đổi
            # thì nói thật là danh sách hiện tại vẫn đúng.
            outcome = ("Kết quả sẽ tự hiện ở khung bên phải trong chốc lát." if has_changes
                       else "Danh sách hiện tại vẫn đúng với nhu cầu của bạn.")
            questions.append(f"Mình chạy tìm theo nhu cầu đã nắm ({tail}). {outcome}")
        return questions[:2]

    def results(self, session_id: str, actor: Actor) -> dict:
        with self.lock, self.repo.guard():
            session = self._session_for(session_id, actor, "renter")
            require("results:read", actor, Resource.for_session(session))
            if session["active_run_id"] is None:
                # HN-13.2: chip chờ xác nhận là chip ĐỘNG từ kho (state_chips).
                from .clarify import state_chips
                return {"session_id": session_id, "status": "awaiting_confirmation", "results": [],
                        "suggested_prompts": state_chips(self, session_id)}
            run = self.repo.run(session["active_run_id"])
            if not self._fresh(run):
                run = self.repo.run(run["id"])
            # Deliberately construct a small DTO: never return raw state/draft.
            visible = [dict(item) for item in run["items"]] if run["status"] == "published" else []
            if visible:
                # Ảnh và video gắn theo room_id LÚC TRẢ
                # RESPONSE (giống cách gắn photos của tìm theo bộ lọc), không lưu
                # vào payload run đã xếp hạng và không đi vào eval/runs.
                media_by_room = {room.id: {"source_images": room.source_images,
                                           "source_videos": room.source_videos}
                                 for room in self.catalog.rooms()}
                for item in visible:
                    media = media_by_room.get(item["room_id"], {})
                    item["source_images"] = media.get("source_images", [])
                    item["source_videos"] = media.get("source_videos", [])
            provenance = stamp("deterministic-engine", "rank", catalog_version=self.catalog.version,
                               matching_method=self.matching_method, run_status=run["status"])
            self._traces.setdefault(session_id, {})["results"] = {
                "provenance": provenance,
                "run_id": run["id"], "status": run["status"],
                "visible_room_ids": [item["room_id"] for item in visible]}
            return {"session_id": session_id, "run_id": run["id"], "status": run["status"],
                    "profile_version": run["profile_version"], "results": visible,
                    "provenance": provenance,
                    "suggested_prompts": self._next_prompts(session, run["status"], run.get("diagnostics")),
                    **self._match_totals(run),
                    **self._transparency(run, visible),
                    **({"suggestions": self._relaxation_suggestions(run)}
                       if run["status"] in ("no_match", "needs_verification") else {})}

    @staticmethod
    def _match_totals(run: dict) -> dict:
        """D-12: run giữ top 5 nhưng phải nói thật tổng số căn khớp, số căn có đủ dữ
        liệu chi phí / số căn ước tính, và đường dẫn /tim-kiem cùng bộ lọc (null khi
        run cũ không có số này)."""
        diagnostics = run.get("diagnostics") or {}
        total = diagnostics.get("total_matches")
        link = None
        if run.get("profile_json"):
            profile = Profile.model_validate_json(run["profile_json"])
            params = {"city": profile.city, "area": profile.area, "room_type": profile.room_type,
                      "max_rent": profile.max_rent_vnd, "max_monthly": profile.max_monthly_cost_vnd,
                      "people": profile.scenario.people}
            link = "/tim-kiem?" + urlencode({key: value for key, value in params.items() if value})
        return {"total_matches": total,
                "exact_cost_matches": diagnostics.get("exact_cost_matches"),
                "estimated_matches": diagnostics.get("estimated_matches"),
                "search_path": link if total is not None else None}

    def _transparency(self, run: dict, visible: list) -> dict:
        """Số liệu tổng hợp và các bước pipeline đã chạy thật của run — minh bạch
        quy trình. Chỉ aggregate: không lộ danh tính
        phòng nào chưa được công bố."""
        diagnostics = run.get("diagnostics") or {}
        rejected = {key: value for key, value in (diagnostics.get("rejected") or {}).items() if value}
        verification = {key: value for key, value in (diagnostics.get("verification") or {}).items() if value}
        kept = diagnostics.get("total_matches")
        if kept is None:
            kept = len(visible) if run["status"] == "published" else len(run.get("items") or [])
        scanned = kept + sum(rejected.values()) + sum(verification.values())
        summary = {"scanned": scanned, "kept": kept, "rejected": rejected, "verification": verification}
        filter_line = f"Lọc điều kiện cứng — loại {sum(rejected.values())} tin"
        estimated = diagnostics.get("estimated_matches")
        if estimated:
            filter_line += (f"; {estimated} căn có tổng tháng ước tính "
                            "(phí thiếu theo giả định chuẩn, có nhãn)")
        elif verification:
            filter_line += f"; {sum(verification.values())} tin chờ xác minh số liệu (run cũ)"
        status_tail = {
            "generating": "Đang xếp hạng theo nhu cầu đã xác nhận",
            "published": "Đã xếp hạng xong và hiện kết quả cho bạn",
            "no_match": "Không còn căn nào khớp — bạn có thể nới một tiêu chí để tìm lại",
            "needs_verification": "Giữ danh sách vì còn dữ liệu chưa xác minh",
            "invalidated": "Danh sách hết hiệu lực — xác nhận hồ sơ để chạy vòng mới",
            "generation_failed": "Tạo gợi ý bị gián đoạn — có thể chạy lại",
        }.get(run["status"], "")
        steps = [f"Quét {scanned} tin trong kho", filter_line,
                 f"Xếp hạng theo phương pháp {self.matching_method} của engine deterministic"]
        if status_tail:
            steps.append(status_tail)
        return {"diagnostics_summary": summary, "steps": steps}

    @staticmethod
    def _relaxation_suggestions(run: dict) -> list[str]:
        """Soft, renter-driven next steps on empty results; never auto-relaxes hard constraints."""
        suggestions: list[str] = []
        profile = Profile.model_validate_json(run["profile_json"]) if run.get("profile_json") else None
        diagnostics = run.get("diagnostics") or {}
        rejected, verification = diagnostics.get("rejected", {}), diagnostics.get("verification", {})
        if profile:
            if profile.area and (rejected.get("area") or rejected.get("city")):
                suggestions.append("Mở rộng khu vực: bỏ giới hạn quận hoặc xem quận lân cận trong cùng thành phố.")
            if rejected.get("required_amenity"):
                suggestions.append("Xem lại tiện ích bắt buộc: chuyển tiện ích ít quan trọng xuống mức 'ưu tiên' để không loại phòng.")
            if profile.destination and (rejected.get("distance") or verification.get("distance_boundary")
                                        or verification.get("location")):
                suggestions.append("Tăng bán kính tối đa quanh điểm đến, hoặc tạm bỏ yêu cầu gần điểm đến.")
            if sum(rejected.get(key, 0) for key in ("rent_budget", "monthly_budget", "initial_budget",
                                                     "loan_principal", "loan_burden")):
                suggestions.append("Có phòng bị loại vì vượt trần đã xác nhận; chỉ bạn được nâng trần tổng tháng/tiền vào ở, hệ thống không tự nới.")
        if any(verification.values()):
            # Chỉ còn ở run lịch sử (trước D-12): xác nhận lại để xem các tin đó kèm nhãn ước tính.
            suggestions.append("Lần tìm cũ này từng giữ một số tin thiếu dữ liệu; xác nhận lại hồ sơ để xem chúng kèm nhãn ước tính.")
        return suggestions[:4]

    def rerun(self, session_id: str, actor: Actor) -> dict:
        """Người thuê chạy lại vòng tìm của phiên mình khi run hiện tại bị gián
        đoạn. Run mới không kế thừa gì từ run cũ ngoài hồ sơ đã xác nhận."""
        with self.lock:
            with self.repo.guard():
                session = self._session_for(session_id, actor, "renter")
                require("results:rerun", actor, Resource.for_session(session))
                if session["active_run_id"] is None:
                    raise DomainError("no_run", "Chưa có vòng tìm nào; hãy xác nhận hồ sơ trước.", 409)
                run = self.repo.run(session["active_run_id"])
                if run["status"] not in {"generating", "generation_failed"}:
                    raise DomainError("retry_conflict", "Chỉ chạy lại vòng tìm đang lỗi hoặc bị treo.", 409)
                if session["profile_version"] != run["profile_version"]:
                    raise DomainError("stale_profile", "Hãy xác nhận nhu cầu mới trước khi chạy lại.")
                self.repo.invalidate(run["id"])
                new = self.repo.create_run(session, self.catalog.version)
            self._generate(new["id"])
            return self.results(session_id, actor)

    def retry(self, run_id: str, actor: Actor) -> dict:
        """Admin-only recovery: regenerate the current failed run of a session."""
        with self.lock:
            with self.repo.guard():
                require("run:retry", actor)
                self._role(actor, "admin")
                run = self.repo.run(run_id)
                session = self.repo.session(run["session_id"])
                if run["status"] not in {"generating", "generation_failed"} or session["active_run_id"] != run_id:
                    raise DomainError("retry_conflict", "Chỉ tạo lại bản hiện tại đang lỗi generation.")
                if session["profile_version"] != run["profile_version"]:
                    raise DomainError("stale_profile", "Hãy xác nhận nhu cầu mới trước khi tạo lại.")
                self.repo.invalidate(run_id)
                new = self.repo.create_run(session, self.catalog.version)
            self._generate(new["id"])
            return self._admin_projection(self.repo.run(new["id"]))

    def _admin_projection(self, run: dict) -> dict:
        """Admin/ops view of a whole run: income and the exact affordability ratio stay hidden."""
        items = [
            {**item, "cost": {**item["cost"], "affordability": {**item["cost"]["affordability"], "housing_ratio": None}}}
            if (item.get("cost") or {}).get("affordability") else item for item in run["items"]]
        return {"run_id": run["id"], "session_id": run["session_id"], "status": run["status"],
                "profile_version": run["profile_version"], "catalog_version": run["catalog_version"],
                "items": items, "diagnostics": run["diagnostics"]}

    def failed_runs(self, actor: Actor) -> list[dict]:
        with self.lock, self.repo.guard():
            require("run:retry", actor)
            self._role(actor, "admin")
            rows = self.repo.db.execute("SELECT id FROM hm_runs WHERE status IN ('generating','generation_failed')")
            return [self._admin_projection(self.repo.run(row["id"])) for row in rows]

    @staticmethod
    def _client_room(data: dict) -> dict:
        """C1b/CA-05: đầu ra model_dump của Room không bao giờ mang poster_name —
        tên người đăng chỉ trả qua khối contact của listing cho người đã đăng nhập.
        Không dùng Field(exclude=True) vì model_dump_json còn dùng để lưu hm_rooms
        và tính catalog_version."""
        data.pop("poster_name", None)
        return data

    def rooms(self, actor: Actor) -> dict:
        with self.lock, self.repo.guard():
            require("catalog:read", actor)
            rooms = self.catalog.rooms()
            if actor.role == "owner":
                rooms = [room for room in rooms if room.landlord == actor.id]
            data = [self._client_room(room.model_dump(mode="json")) for room in rooms]
            photos, promos = media.photos_by_owner(self.repo, "room"), promotions.active_by_room(self.repo)
            for item in data:
                item["photos"] = photos.get(item["id"], [])
                item["promotion"] = promos.get(item["id"])
            return {"rooms": data, "catalog_version": self.catalog.version,
                    "shared_catalog": actor.role == "admin"}

    def _writable_catalog(self) -> StoredCatalog:
        if not isinstance(self.catalog, StoredCatalog):
            raise DomainError("catalog_readonly", "Catalog JSON thử nghiệm chỉ đọc.", 409)
        return self.catalog

    def _require_landlord_approved(self, actor: Actor, publishing: bool):
        """BE-03: a pending/rejected landlord may draft and edit listings but
        never publish one until an admin approves the account."""
        if publishing and actor.role == "owner" and \
                auth.landlord_status(self.repo, actor.id, actor.role) != "approved":
            raise DomainError("landlord_not_approved",
                              "Tài khoản chủ nhà đang chờ quản trị viên duyệt; chưa công khai tin được.", 403)

    def change_room_status(self, room_id: str, actor: Actor, request: CatalogStatus) -> dict:
        with self.lock:
            require("catalog:write", actor)
            self._require_landlord_approved(actor, request.published is True)
            landlord = actor.id if actor.role == "owner" else None
            result = self._writable_catalog().change_status(room_id, request, landlord)
            self._sync_room_change(result["previous"], result["room"])
            return {"room": self._client_room(result["room"]), "catalog_version": result["catalog_version"]}

    def create_room(self, actor: Actor, data: RoomInput) -> dict:
        with self.lock:
            require("catalog:write", actor)
            self._role(actor, "owner")
            # RoomInput.published defaults to False: an unapproved landlord who
            # omits the field still creates a draft listing; only an explicit
            # publish request is rejected (decision recorded in BE-03 report).
            self._require_landlord_approved(actor, data.published)
            result = self._writable_catalog().create_room(actor.id, data)
            return {"room": self._client_room(result["room"]),
                    "catalog_version": result["catalog_version"]}

    def update_room(self, room_id: str, actor: Actor, data: RoomUpdate) -> dict:
        with self.lock:
            require("catalog:write", actor)
            self._role(actor, "owner")
            # RoomUpdate replaces the full payload, so data.published is the
            # resulting publication state of the listing.
            self._require_landlord_approved(actor, data.published)
            result = self._writable_catalog().update_room(room_id, actor.id, data)
            self._sync_room_change(result["previous"], result["room"])
            return {"room": self._client_room(result["room"]), "catalog_version": result["catalog_version"]}

    # --- Admin: landlord account review (BE-03) ---

    def landlord_applications(self, actor: Actor, status: str = "pending") -> list[dict]:
        with self.lock:
            require("account:review_landlord", actor)
            return auth.landlord_applications(self.repo, status)

    def approve_landlord(self, actor: Actor, user_id: str) -> dict:
        with self.lock:
            require("account:review_landlord", actor)
            return auth.review_landlord(self.repo, actor, user_id, "approved")

    def reject_landlord(self, actor: Actor, user_id: str, reason: str) -> dict:
        with self.lock:
            require("account:review_landlord", actor)
            return auth.review_landlord(self.repo, actor, user_id, "rejected", reason)

    def _sync_room_change(self, previous: dict, current: dict):
        """Real-time status sync: tell renters who engaged with a room about status or price changes."""
        changes = []
        if previous.get("occupancy") != current.get("occupancy") or previous.get("available") != current.get("available"):
            state = current.get("occupancy") or ("vacant" if current.get("available") else "unavailable")
            changes.append({"vacant": "đã trống trở lại", "deposited": "đã có người cọc", "rented": "đã cho thuê",
                            "unavailable": "tạm không cho thuê"}.get(state, "đổi tình trạng"))
        if previous.get("published") and not current.get("published"):
            changes.append("đã ẩn tin")
        if previous["quote"]["rent_vnd"] != current["quote"]["rent_vnd"]:
            changes.append(f"đổi giá thuê từ {previous['quote']['rent_vnd']:,} thành {current['quote']['rent_vnd']:,} đ"
                           .replace(",", "."))
        elif previous["quote"] != current["quote"]:
            changes.append("cập nhật bảng phí/chính sách")
        if not changes:
            return
        since = (datetime.now(timezone.utc) - timedelta(days=30)).isoformat()
        users = {row["user_id"] for row in self.repo.db.execute(
            "SELECT DISTINCT user_id FROM hm_room_views WHERE room_id=? AND user_id IS NOT NULL AND viewed_at>=?",
            (current["id"], since))}
        users |= {row["owner_id"] for row in self.repo.db.execute(
            "SELECT DISTINCT owner_id FROM hm_viewings WHERE room_id=?", (current["id"],))}
        users |= {row["renter_id"] for row in self.repo.db.execute(
            "SELECT DISTINCT renter_id FROM hm_conversations WHERE room_id=?", (current["id"],))}
        title = current["title"].split(". ")[0]
        for user in sorted(users):
            notifications.notify(self.repo, user, "room_changed", "Phòng bạn quan tâm có thay đổi",
                                 f"{title}: " + "; ".join(changes) + ".",
                                 f"room-change:{current['id']}:{current['revision']}:{user}", "/tim-kiem")

    # --- Notifications and automation ---

    def notifications(self, actor: Actor) -> dict:
        with self.lock:
            return notifications.list_for(self.repo, actor.id)

    def read_notifications(self, actor: Actor, notification_id: str | None = None) -> dict:
        with self.lock:
            notifications.mark_read(self.repo, actor.id, notification_id)
            return notifications.list_for(self.repo, actor.id)

    def run_jobs(self, now: datetime | None = None) -> dict:
        with self.lock:
            return automation.run_due(self, now)

    def job_runs(self, actor: Actor) -> list[dict]:
        with self.lock:
            self._role(actor, "admin")
            rows = self.repo.db.execute("SELECT * FROM hm_job_runs ORDER BY started_at DESC LIMIT 20")
            return [{**dict(row), "summary": json.loads(row["summary_json"]) if row["summary_json"] else None}
                    for row in rows]

    def compare(self, session_id: str, actor: Actor, room_ids: list[str]) -> dict:
        with self.lock, self.repo.guard():
            require("compare:run", actor)
            if not 2 <= len(room_ids) <= 3 or len(room_ids) != len(set(room_ids)):
                raise DomainError("invalid_comparison", "Chọn 2–3 phòng khác nhau.", 422)
            visible = self.results(session_id, actor)
            by_id = {item["room_id"]: item for item in visible["results"]}
            if not set(room_ids).issubset(by_id):
                raise DomainError("not_visible", "Chỉ so sánh các phòng trong kết quả hiện tại.", 403)
            items = [by_id[key] for key in room_ids]
            profile = Profile.model_validate_json(self.repo.session(session_id)["profile_json"])
            amenities = {room.id: room.amenities for room in self.catalog.rooms() if room.id in room_ids}
            advice = advisor.advise([{**item, "amenities": amenities.get(item["room_id"])} for item in items],
                                    budget=profile.max_monthly_cost_vnd, preferences=profile.preferences)
            return {"run_id": visible["run_id"], "items": items, "advice": advice}

    def room_route(self, session_id: str, actor: Actor, room_id: str, travel: str = "ride") -> dict:
        """MP-01: đường đi từ một căn trong kết quả hiện tại tới điểm neo (điểm đến
        của hồ sơ đã xác nhận). Điểm neo lấy ở máy chủ, không nhận tọa độ tùy ý từ
        client, để endpoint không thành proxy chỉ đường miễn phí. Nguồn chỉ đường
        ngoài được gọi SAU khi nhả service.lock: một request chậm không chặn API."""
        if travel not in routes_map.TRAVELS:
            raise DomainError("invalid_request", "Chế độ đi chỉ nhận ride (đi xe) hoặc walk (đi bộ).", 422)
        with self.lock, self.repo.guard():
            visible = self.results(session_id, actor)
            item = next((entry for entry in visible["results"] if entry["room_id"] == room_id), None)
            if item is None:
                raise DomainError("not_visible", "Chỉ xem đường đi tới căn trong kết quả hiện tại.", 403)
            anchor = Profile.model_validate_json(self.repo.session(session_id)["profile_json"]).destination
            if anchor is None:
                raise DomainError("no_destination",
                                  "Hồ sơ chưa có điểm neo (nơi bạn muốn ở gần); thêm điểm đến để xem đường đi.", 422)
            latitude, longitude = item.get("latitude"), item.get("longitude")
            if item.get("location_accuracy") == "area_only" or latitude is None or longitude is None:
                raise DomainError("no_location", "Tin chỉ biết khu vực, chưa vẽ được đường đi.", 422)
            origin = {"latitude": latitude, "longitude": longitude,
                      "location_accuracy": item.get("location_accuracy") or "approximate",
                      "uncertainty_m": item.get("uncertainty_m")}
            run_id = visible["run_id"]
            # điểm neo từ thiết bị mà khách chưa đồng ý → không gửi tọa độ
            # ra ngoài, chỉ đường chim bay (fallback_reason="no_consent").
            external = not (anchor.source == "device"
                            and self._route_consent.get(session_id) is not True)
        route = self.router.route((latitude, longitude), (anchor.latitude, anchor.longitude),
                                  travel, actor.id, external=external)
        return {"run_id": run_id, "room_id": room_id, **route, "origin": origin,
                "anchor": {"label": anchor.label, "latitude": anchor.latitude,
                           "longitude": anchor.longitude, "max_distance_m": anchor.max_distance_m,
                           "uncertainty_m": anchor.uncertainty_m}}

    def session_routes(self, session_id: str, actor: Actor, travel: str = "ride") -> dict:
        """quãng đường và thời gian từ mọi căn trong kết quả đang hiển thị
        tới điểm neo, bằng một lần gọi ma trận tới nguồn chỉ đường (không trả đường
        vẽ). Căn chỉ biết khu vực (`area_only`) hoặc thiếu tọa độ nằm trong `skipped`.
        Nguồn ngoài được gọi SAU khi nhả service.lock, như room_route."""
        if travel not in routes_map.TRAVELS:
            raise DomainError("invalid_request", "Chế độ đi chỉ nhận ride (đi xe) hoặc walk (đi bộ).", 422)
        with self.lock, self.repo.guard():
            visible = self.results(session_id, actor)
            profile_json = self.repo.session(session_id)["profile_json"]
            anchor = (Profile.model_validate_json(profile_json).destination
                      if profile_json else None)
            if anchor is None:
                raise DomainError("no_destination",
                                  "Hồ sơ chưa có điểm neo (nơi bạn muốn ở gần); thêm điểm đến để xem đường đi.", 422)
            origins: list[tuple[str, tuple[float, float]]] = []
            skipped: list[str] = []
            for item in visible["results"]:
                latitude, longitude = item.get("latitude"), item.get("longitude")
                if item.get("location_accuracy") == "area_only" or latitude is None or longitude is None:
                    skipped.append(item["room_id"])
                else:
                    origins.append((item["room_id"], (latitude, longitude)))
            run_id = visible.get("run_id")
            anchor_dto = {"label": anchor.label, "latitude": anchor.latitude,
                          "longitude": anchor.longitude, "max_distance_m": anchor.max_distance_m,
                          "uncertainty_m": anchor.uncertainty_m}
            # như room_route — thiết bị + chưa đồng ý thì không gọi ngoài.
            external = not (anchor.source == "device"
                            and self._route_consent.get(session_id) is not True)
        if run_id is None:
            # QA vòng 1: hồ sơ đã có điểm neo nhưng chưa có lượt tìm (repository ghi
            # profile_json trước khi có run, hoặc run hỏng giữa chừng) — trả 200 rỗng,
            # không gọi nguồn ngoài.
            return {"run_id": None, "travel": travel, "anchor": anchor_dto,
                    "items": [], "skipped": [], "attribution": None}
        matrix = self.router.matrix(origins, (anchor.latitude, anchor.longitude), travel, actor.id,
                                    external=external)
        items = [{"room_id": room_id, **matrix["items"][room_id]} for room_id, _ in origins]
        return {"run_id": run_id, "travel": travel, "anchor": anchor_dto, "items": items,
                "skipped": skipped, "attribution": matrix["attribution"]}

    # --- Tenant portal: filter search, listing detail, listing compare, direct viewing, handbook ---

    def search_listings(self, query: "listings.ListingQuery") -> dict:
        with self.lock:
            result = listings.search(self.catalog.rooms(), query)
            photos, promos = media.photos_by_owner(self.repo, "room"), promotions.active_by_room(self.repo)
            for item in result["items"]:
                item["photos"] = photos.get(item["id"], [])
                item["promotion"] = promos.get(item["id"])
            return result

    def _published_room(self, room_id: str):
        room = next((room for room in self.catalog.rooms() if room.id == room_id), None)
        if room is None or not room.published:
            raise DomainError("not_found", "Không tìm thấy tin.", 404)
        return room

    def listing(self, room_id: str, actor: Actor | None = None, people: int = 1) -> dict:
        with self.lock:
            room = self._published_room(room_id)
            # Views feed landlord analytics and the renter re-engagement job; anonymous views carry no user.
            self.repo.record_view(room.id, actor.id if actor and actor.role == "renter" else None)
            # Kiểm chứng tin + giá mỗi m² + chỗ ở tương tự —
            # deterministic, KHÔNG vào xếp hạng (R4). Cache nhóm theo catalog.version.
            self._trust.refresh(self.catalog.rooms(), self.catalog.version,
                                set(self.repo.confirmed_report_room_ids()))
            checks = self._trust.for_room(room)
            specs = trust.listing_checks(room, self._trust.groups)
            similar = [{"id": other.id, "title": other.title, "area": other.area,
                        "city": other.city, "rent_vnd": other.quote.rent_vnd,
                        "area_m2": other.area_m2, "source": other.source}
                       for other in trust.similar_rooms(room, self.catalog.rooms())]
            return {**listings.listing_card(room, people), "house_rules": room.house_rules,
                    "landlord_id": room.landlord, "photos": media.photos(self.repo, "room", room.id),
                    "promotion": promotions.active(self.repo, room.id),
                    "contact": self._listing_contact(room, actor),
                    "trust": {**checks, **specs, "notice": trust.TRUST_NOTICE},
                    "similar_rooms": similar}

    def _listing_contact(self, room, actor: Actor | None) -> dict:
        """How a renter reaches the poster. Crawled listings point to the original
        post: their landlord_id is a demo account, so its phone must not be shown
        as the real poster's. Own listings show the landlord-entered phone to
        signed-in users only, so the public page cannot be scraped for it.
        CA-04/C1b: with a crawled listing, the poster's display name goes here and
        nowhere else — signed-in renters only; anonymous visitors get null."""
        if room.source.startswith(listings.CRAWLED_SOURCE_PREFIXES):
            url = room.source if room.source.startswith("https://") else None
            return {"kind": "external", "original_url": url, "phone": None, "phone_requires_login": False,
                    "poster_name": room.poster_name if actor else None}
        phone = auth.landlord_phone(self.repo, room.landlord) if room.landlord else None
        return {"kind": "landlord", "original_url": None, "phone": phone if actor else None,
                "phone_requires_login": bool(phone) and actor is None, "poster_name": None}

    # --- Danh sách cá nhân của người thuê: căn đã lưu / căn đã xem ---

    def _personal_cards(self, actor: Actor, room_ids: list[str]) -> list[dict]:
        cards = []
        for room_id in room_ids:
            try:
                room = self._published_room(room_id)
            except DomainError:
                # Tin đã bị ẩn/gỡ: bỏ khỏi danh sách hiển thị, không xoá mẫu lưu.
                continue
            cards.append({**listings.listing_card(room, 1), "room_id": room.id})
        return cards

    def saved_rooms(self, actor: Actor) -> list[dict]:
        with self.lock, self.repo.guard():
            require("saved:read", actor)
            return self._personal_cards(actor, self.repo.saved_room_ids(actor.id))

    def viewed_rooms(self, actor: Actor) -> list[dict]:
        with self.lock, self.repo.guard():
            require("viewed:read", actor)
            return self._personal_cards(actor, self.repo.viewed_room_ids(actor.id))

    def set_room_saved(self, actor: Actor, room_id: str, saved: bool) -> dict:
        with self.lock, self.repo.guard():
            require("saved:write", actor)
            room = self._published_room(room_id)
            if saved:
                self.repo.save_room(actor.id, room.id)
            else:
                self.repo.unsave_room(actor.id, room.id)
            return {"room_id": room.id, "saved": saved}

    def compare_listings(self, room_ids: list[str], people: int = 1, budget: int | None = None,
                         preferences: list[str] | None = None) -> dict:
        with self.lock:
            if not 2 <= len(room_ids) <= 3 or len(room_ids) != len(set(room_ids)):
                raise DomainError("invalid_comparison", "Chọn 2–3 phòng khác nhau.", 422)
            rooms = [self._published_room(room_id) for room_id in room_ids]
            items = [listings.listing_card(room, people) for room in rooms]
            return {"items": items, "advice": advisor.advise(items, budget=budget, preferences=preferences)}

    def _resolve_viewing_handler(self, room) -> tuple[str, str | None]:
        """E-02: tin cào (source thuộc CRAWLED_SOURCE_PREFIXES) do điều phối viên
        xử lý — handler='concierge', landlord_id NULL; tin chủ nhà giữ nguyên.
        HOMEMATCH_CRAWLED_VIEWING_HANDLER=landlord (demo) giao lịch tin cào cho
        tài khoản chủ nhà demo của tin (room.landlord), như tin chủ nhà."""
        if room.source.startswith(listings.CRAWLED_SOURCE_PREFIXES) \
                and self.crawled_viewing_handler == "concierge":
            return "concierge", None
        return "landlord", room.landlord

    def request_listing_viewing(self, actor: Actor, room_id: str, requested_at: datetime,
                                idempotency_key: str, mode: str = "offline", *,
                                contact: dict | None = None, time_slot: str | None = None,
                                note: str | None = None) -> dict:
        """Book straight from a published listing (filter search), without an AI shortlist.
        contact là tham số keyword để giữ các lời gọi vị trí
        hiện có; tin cào vào hàng đợi điều phối (handler='concierge')."""
        with self.lock, self.repo.guard():
            require("viewing:request", actor)
            if not 1 <= len(idempotency_key) <= 100:
                raise DomainError("invalid_key", "Mã yêu cầu cần có 1–100 ký tự.", 422)
            if mode not in {"offline", "online"}:
                raise DomainError("invalid_mode", "Hình thức xem là offline hoặc online.", 422)
            if requested_at.tzinfo is None or requested_at <= datetime.now(timezone.utc):
                raise DomainError("invalid_time", "Chọn thời điểm tương lai có múi giờ.", 422)
            if time_slot is not None and time_slot not in TIME_SLOTS:
                raise DomainError("invalid_time_slot", "Khung giờ phải là morning, afternoon hoặc evening.", 422)
            room = self._published_room(room_id)
            if room.available is False:
                raise DomainError("not_available", "Phòng đã cọc hoặc đã thuê.", 409)
            handler, landlord_id = self._resolve_viewing_handler(room)
            viewing = self.repo.create_direct_viewing(
                actor.id, room.id, landlord_id,
                requested_at.astimezone(timezone.utc).isoformat(),
                idempotency_key, mode, contact=contact, handler=handler,
                time_slot=time_slot, note=note)
            self._notify_viewing_requested(viewing)
            return self._viewing_projection(viewing, actor)

    def handbook_answer(self, question: str, room_id: str | None = None) -> dict:
        with self.lock:
            if not question.strip() or len(question) > 1000:
                raise DomainError("invalid_message", "Câu hỏi cần có 1–1000 ký tự.", 422)
            rules = self._published_room(room_id).house_rules if room_id else None
            return handbook.answer(redact(question), rules)

    def estimate_pool_counts(self, profile: Profile) -> tuple[int, int]:
        """(tổng căn khớp, trong đó số căn có tổng tháng ƯỚC TÍNH) trên CÙNG hồ sơ —
        nguồn duy nhất cho search_rooms/confirm/chip. D-12: không còn "held"; tin thiếu
        phí/sức chứa vào danh sách ngay kèm nhãn, nên chỉ đếm để nói thật."""
        items, _ = self.catalog.rank(profile, self.matching_method)
        estimated = sum(1 for item in items if any(v.startswith("fee_assumed") for v in item.verification))
        return len(items), estimated

    def estimate_only_lowest_rent(self, profile: Profile) -> int | None:
        """Giá thuê THẤP NHẤT ĐÃ BIẾT trong số căn có tổng tháng ước tính (giá thuê,
        chưa phải tổng tháng) — để trả lời 'phòng nào rẻ nhất' trong phạm vi dữ liệu thật."""
        items, _ = self.catalog.rank(profile, self.matching_method)
        rooms_by_id = {room.id: room for room in self.catalog.rooms()}
        rents = [rooms_by_id[item.room_id].quote.rent_vnd for item in items
                 if any(v.startswith("fee_assumed") for v in item.verification)
                 and rooms_by_id.get(item.room_id) is not None
                 and rooms_by_id[item.room_id].quote.rent_vnd is not None]
        return min(rents) if rents else None

    def _run_held_count(self, run_id: str | None) -> int:
        """Số tin bị GIỮ chờ xác minh (thiếu bảng phí/sức chứa) của run — đếm bằng
        code từ diagnostics, dùng để trả lời trung thực 'còn tin nhưng thiếu dữ liệu'
        thay vì 'không có phòng' (HN-13.3)."""
        if not run_id:
            return 0
        try:
            run = self.repo.run(run_id)
        except Exception:
            return 0
        verification = (run.get("diagnostics") or {}).get("verification") or {}
        return sum(count for count in verification.values() if count)

    def _simulate_item(self, room, profile: Profile, *, scenario, cost_split: str, loan) -> dict:
        """One what-if cost for a room — the single calculation shared by
        HomeMatchService.simulate and the chat finance agent (AG-02). The loan
        principal stays the deterministic shortfall; no default rate is invented."""
        cost = estimate_with_affordability(
            room.quote, scenario, available_cash_vnd=profile.max_initial_cash_vnd,
            monthly_income_vnd=profile.monthly_income_vnd, cost_split=cost_split, loan=loan)
        return cost.model_dump(mode="json")

    def simulate(self, session_id: str, actor: Actor, request: SimulationRequest) -> dict:
        """What-if finance for one approved room; never changes the confirmed profile or the run."""
        with self.lock, self.repo.guard():
            require("compare:run", actor)
            visible = self.results(session_id, actor)
            if request.room_id not in {item["room_id"] for item in visible["results"]}:
                raise DomainError("not_visible", "Chỉ mô phỏng phòng trong kết quả hiện tại.", 403)
            session = self.repo.session(session_id)
            profile = Profile.model_validate_json(session["profile_json"])
            room = next(room for room in self.catalog.rooms() if room.id == request.room_id)
            items = []
            for option in request.scenarios:
                scenario = option.scenario or profile.scenario
                loan = option.loan if "loan" in option.model_fields_set else profile.loan
                items.append({"label": option.label,
                              "cost": self._simulate_item(room, profile, scenario=scenario,
                                                          cost_split=option.cost_split or profile.cost_split,
                                                          loan=loan)})
            return {"run_id": visible["run_id"], "room_id": room.id, "room_revision": room.revision,
                    "items": items}

    def _finance_simulation(self, session_id: str, actor: Actor, text: str,
                            toolbox: ToolBox) -> dict:
        """Loan what-if từ câu khách (AG-02), trả payload phản hồi
        {status, message, questions?, simulation?}. Dùng chung cho graph luật và
        tool simulate_loan của agent tài chính (HN-13): gọi self.results() giữ
        service.lock nên CHỈ chạy ở thread chính (tool khai báo writes=True).
        Mọi số trong câu trả lời đến từ engine tài chính; thiếu lãi/kỳ hạn thì
        hỏi, không mặc định. Hồ sơ đã xác nhận và run không đổi."""
        from .costs import estimate_loan
        from .interpreter import merge_loan_terms, parse_loan_terms
        session = self.repo.session(session_id)
        visible = self.results(session_id, actor)

        def reply(**payload):
            return payload

        if not visible["results"]:
            return reply(status="needs_results",
                         message="Bạn cần có danh sách phòng trong kết quả hiện tại trước khi mô phỏng vay.")
        parsed = parse_loan_terms(text)
        profile = Profile.model_validate_json(session["profile_json"])
        if parsed["term_months"] is not None and parsed["term_months"] > 36:
            return reply(status="needs_clarification",
                         questions=[f"Hiện mô phỏng được khoản vay từ 1 đến 36 tháng; bạn chọn lại kỳ hạn "
                                    f"(câu vừa nêu {parsed['term_months']} tháng)."])
        loan = merge_loan_terms(profile.loan, parsed)
        if loan is None:
            # No confirmed loan and the text lacks a number: ask, never default a rate.
            if parsed["annual_rate"] is None:
                return reply(status="needs_clarification",
                             questions=["Bạn muốn vay với lãi suất bao nhiêu %/năm? Ví dụ: "
                                        "“nếu vay 12 tháng lãi 12% thì sao”."],
                             message="Cần mức lãi suất để mô phỏng khoản vay.")
            return reply(status="needs_clarification",
                         questions=["Bạn muốn vay trong bao nhiêu tháng (1–36 tháng)?"])
        visible_by_id = {item["room_id"]: item for item in visible["results"]}
        mentioned = resolve_room_reference(text, visible["results"])
        if mentioned is None and mention_room_id(text):
            raise DomainError("not_visible", "Chỉ mô phỏng phòng trong kết quả hiện tại.", 403)
        item = visible_by_id.get(mentioned) or visible["results"][0]
        room = next(room for room in self.catalog.rooms() if room.id == item["room_id"])
        cost = toolbox.call("finance", "simulate_scenarios", self._simulate_item, room, profile,
                            scenario=profile.scenario, cost_split=profile.cost_split, loan=loan)
        affordability = cost.get("affordability") or {}
        estimate = affordability.get("loan")
        # HN-13.3-A3: khách nêu GỐC vay ("vay 10 triệu") → thẻ phải có gốc đó, do
        # costs.estimate_loan tính (không để model tự tính, không mất số qua redact —
        # parse trên câu GỐC trước khi placeholder tách tiền).
        user_principal = (parse_loan_terms(text) or {}).get("principal_vnd")
        if user_principal:
            est = estimate_loan(user_principal, loan)
            estimate = est.model_dump(mode="json")
            estimate["principal_source"] = "theo số tiền bạn nêu"
            # Thẻ mô phỏng trên FE đọc affordability.loan: khách nêu gốc thì thẻ phải hiện
            # đúng khoản trả góp/tổng lãi do costs.estimate_loan tính (không còn "Không vay").
            affordability = dict(cost.get("affordability") or {})
            affordability["loan"] = {key: value for key, value in estimate.items() if key != "principal_source"}
            cost["affordability"] = affordability
        if estimate is not None:
            rate_percent = float(loan.annual_rate * 100)
            burden = affordability.get("burden_vnd")
            burden_text = (f"Tổng chi phí tháng có trả góp: {copilot._money(burden)}" if burden is not None
                           else "Tổng chi phí tháng chưa đủ dữ liệu vì còn thiếu phí")
            message = (f"Mô phỏng cho {item['title'].split('. ')[0]} ({item['room_id']}): cần vay "
                       f"{copilot._money(estimate['principal_vnd'])} trong {estimate['term_months']} tháng, "
                       f"lãi {rate_percent:g}%/năm, trả góp {copilot._money(estimate['installment_vnd'])}/tháng "
                       f"(tổng lãi {copilot._money(estimate['total_interest_vnd'])}). {burden_text} "
                       f"({LOAN_BAND_VI[affordability['band']]}).")
        else:
            monthly = cost.get("monthly_total_vnd")
            message = (f"Mô phỏng cho {item['title'].split('. ')[0]} ({item['room_id']}): với số tiền mặt bạn có, không phát "
                       "sinh khoản vay"
                       + (f"; tổng chi phí tháng {copilot._money(monthly)}." if monthly is not None
                          else "; chưa đủ dữ liệu phí để tính tổng tháng."))
        return reply(status="simulation", message=message,
                     simulation={"room_id": item["room_id"], "room_title": item["title"],
                                 "scenario": {"annual_rate": float(loan.annual_rate * 100),
                                              "term_months": loan.term_months,
                                              "principal_vnd": estimate["principal_vnd"] if estimate else None},
                                 "loan": ({key: estimate[key] for key in (
                                               "principal_vnd", "term_months", "installment_vnd",
                                               "total_interest_vnd", "principal_source") if key in estimate}
                                          if estimate else None),
                                 "result": {"label": SIMULATION_LABEL, "cost": cost}})

    def request_viewing(self, session_id: str, actor: Actor, room_id: str,
                        requested_at: datetime, idempotency_key: str, mode: str = "offline", *,
                        contact: dict | None = None, time_slot: str | None = None,
                        note: str | None = None) -> dict:
        with self.lock, self.repo.guard():
            session = self._session_for(session_id, actor, "renter")
            require("viewing:request", actor, Resource.for_session(session))
            if not 1 <= len(idempotency_key) <= 100:
                raise DomainError("invalid_key", "Mã yêu cầu cần có 1–100 ký tự.", 422)
            if requested_at.tzinfo is None or requested_at <= datetime.now(timezone.utc):
                raise DomainError("invalid_time", "Chọn thời điểm tương lai có múi giờ.", 422)
            if mode not in {"offline", "online"}:
                raise DomainError("invalid_mode", "Hình thức xem là offline hoặc online.", 422)
            if time_slot is not None and time_slot not in TIME_SLOTS:
                raise DomainError("invalid_time_slot", "Khung giờ phải là morning, afternoon hoặc evening.", 422)
            result = self.results(session_id, actor)
            visible = {item["room_id"]: item for item in result["results"]}
            if room_id not in visible:
                raise DomainError("not_visible", "Phòng chưa thuộc bản gợi ý hiện tại.", 403)
            room = next((room for room in self.catalog.rooms() if room.id == room_id), None)
            if room is None:
                raise DomainError("not_found", "Không tìm thấy phòng.", 404)
            handler, landlord_id = self._resolve_viewing_handler(room)
            viewing = self.repo.create_viewing(session, result["run_id"], room_id,
                                               requested_at.astimezone(timezone.utc).isoformat(), idempotency_key,
                                               landlord_id, mode, contact=contact, handler=handler,
                                               time_slot=time_slot, note=note)
            self._notify_viewing_requested(viewing)
            return self._viewing_projection(viewing, actor)

    # --- E-01/E-02: vòng đời lịch xem và điều phối tin cào ---

    def _viewing_handler_role(self, viewing: dict) -> str:
        """Bên xử lý của lịch: chủ nhà của tin hoặc admin điều phối (concierge).
        Chỉ dùng để chọn role kiểm quyền trong VIEWING_TRANSITIONS."""
        return "admin" if viewing.get("handler") == "concierge" else "owner"

    def _is_viewing_handler(self, viewing: dict, actor: Actor) -> bool:
        """Lỗi 1 (08/11): xác định bên xử lý theo BẢN GHI, không theo vai trò —
        chủ nhà khác phải bị chặn trên lịch ngoài tin của mình. Lịch landlord:
        owner đúng landlord_id; lịch concierge: admin có capability riêng."""
        if viewing.get("handler") == "concierge":
            try:
                require("viewing:concierge", actor)
            except DomainError:
                return False
            return actor.role == "admin"
        return actor.role == "owner" and actor.id == viewing.get("landlord_id")

    def viewing_contact_of(self, viewing: dict, actor: Actor) -> dict:
        """R3: tên/SĐT khách — chủ nhà thấy khi lịch từ confirmed; điều phối
        (admin) xem qua route riêng có audit; người thuê luôn thấy liên hệ của
        chính mình. Mọi đường khác trả None."""
        if not viewing.get("contact_name") and not viewing.get("contact_phone"):
            return {"contact_name": None, "contact_phone": None}
        if actor.id == viewing.get("owner_id"):
            return {"contact_name": viewing.get("contact_name"),
                    "contact_phone": viewing.get("contact_phone")}
        if viewing.get("handler") == "landlord" and self._is_viewing_handler(viewing, actor) \
                and viewing["status"] in {"confirmed", "completed", "no_show"}:
            return {"contact_name": viewing.get("contact_name"),
                    "contact_phone": viewing.get("contact_phone")}
        # Sửa lỗi 2 (R3): admin KHÔNG nhận liên hệ qua projection nào — chỉ qua
        # route xem SĐT riêng (/admin/viewings/{id}/contact) có record_audit.
        return {"contact_name": None, "contact_phone": None}

    def _room_titles(self, room_ids) -> dict[str, str]:
        """room_id → tên phòng hiển thị; tra THEO LÔ từ catalog trong bộ nhớ
        (B1: danh sách lịch/hợp đồng/hóa đơn không truy vấn từng dòng). Tên tin
        cào đi qua mask_address như các đầu ra công khai khác."""
        from .listings import mask_address
        rooms = {room.id: room for room in self.catalog.rooms()}
        out: dict[str, str] = {}
        for room_id in set(room_ids):
            room = rooms.get(room_id)
            if room is not None:
                out[room_id] = mask_address(room.title, room.street)
        return out

    def _viewing_projection(self, viewing: dict, actor: Actor | None = None,
                            room_titles: dict[str, str] | None = None) -> dict:
        """Chiếu lịch xem theo vai người đọc (E-01.7): liên hệ khách chỉ mở cho
        chủ nhà từ confirmed trở đi và cho chính người thuê; hàng đợi admin không
        trả tên/SĐT — route xem SĐT riêng mới trả và mỗi lần xem đều audit."""
        keys = ("id", "session_id", "run_id", "room_id", "requested_at", "status",
                "landlord_id", "mode", "meeting_url", "handler", "time_slot",
                "note", "proposed_at", "feedback_rating", "feedback_note",
                "lease_id", "created_at", "updated_at", "lease_status", "lease_visible")
        data = {key: viewing.get(key) for key in keys}
        data["meeting_open"] = self._meeting_open(viewing)
        # Dựng lại link từ mã lịch: đổi HOMEMATCH_MEETING_BASE_URL thì lịch cũ cũng theo.
        data["meeting_url"] = meeting_url(viewing["id"], viewing.get("mode"))
        contact = self.viewing_contact_of(viewing, actor) if actor is not None             else {"contact_name": None, "contact_phone": None}
        data.update(contact)
        data["contact_shared"] = bool(data["contact_name"] or data["contact_phone"])
        # B1 (15/11): tên phòng hiển thị, fallback mã phòng ở frontend.
        data["room_title"] = (room_titles or self._room_titles([data["room_id"]])).get(data["room_id"])
        return data

    def respond_viewing(self, viewing_id: str, actor: Actor, status: str) -> dict:
        """Đường cũ của chủ nhà (giữ cho test hiện có): chuyển qua vòng đời mới."""
        with self.lock, self.repo.guard():
            require("viewing:respond", actor)
            viewing = self.repo.viewing(viewing_id)
            # Lỗi 1 (08/11): bên xử lý theo BẢN GHI — owner khác bị 403.
            if not self._is_viewing_handler(viewing, actor):
                raise DomainError("forbidden", "Bạn không có quyền xem phiên này.", 403)
            if status not in {"confirmed", "declined"}:
                raise DomainError("invalid_status", "Phản hồi phải là confirmed hoặc declined.", 422)
            self._check_stale_for_confirm(viewing)
            updated = self._transition_viewing(viewing, status, actor,
                                               reason="landlord respond")
            if updated is None:
                if viewing["status"] == status:
                    return self._viewing_projection(viewing, actor)
                raise DomainError("viewing_conflict", "Lịch xem đã ở trạng thái khác.", 409)
            notifications.notify(self.repo, updated["owner_id"], "viewing_" + status,
                                 "Lịch xem đã được xác nhận" if status == "confirmed" else "Chủ nhà chưa nhận lịch xem",
                                 f"Phòng {updated['room_id']}: "
                                 + ("chủ nhà đã xác nhận lịch xem." if status == "confirmed"
                                    else "chủ nhà chưa nhận thời gian này, bạn có thể chọn giờ khác."),
                                 f"viewing:{viewing_id}:{status}", "/nguoi-thue/lich-xem", email=True)
            return self._viewing_projection(updated, actor)

    def _check_stale_for_confirm(self, viewing: dict) -> None:
        """E-01.6: giữ kiểm tra stale_viewing cho MỌI đường đi tới confirmed."""
        if viewing.get("run_id") and not self._fresh(self.repo.run(viewing["run_id"])):
            raise DomainError("stale_viewing", "Kho phòng hoặc nhu cầu đã đổi; cần kiểm tra lại trước khi hẹn.")
        if not viewing.get("run_id"):
            room = next((room for room in self.catalog.rooms() if room.id == viewing["room_id"]), None)
            if room is None or not room.published or room.available is False:
                raise DomainError("stale_viewing", "Tin đã ẩn hoặc phòng không còn trống.")

    def _transition_viewing(self, viewing: dict, to_status: str, actor: Actor,
                            reason: str | None = None, proposed_at: str | None = None,
                            extra: dict | None = None,
                            old_requested_at: str | None = None) -> dict | None:
        handler_role = self._viewing_handler_role(viewing)
        allowed_role = VIEWING_TRANSITIONS.get(viewing["status"], {}).get(to_status)
        if allowed_role is None:
            raise DomainError("viewing_conflict",
                              f"Không chuyển được lịch xem từ {viewing['status']} sang {to_status}.", 409)
        # Lỗi 1 (08/11): vai trong bảng chỉ định NHÓM; quyền thật kiểm theo bản
        # ghi qua _is_viewing_handler — owner khác không thể thay chủ nhà.
        if allowed_role == "handler" and not self._is_viewing_handler(viewing, actor):
            raise DomainError("forbidden", "Chỉ bên xử lý lịch được thao tác này.", 403)
        if allowed_role == "renter" and actor.id != viewing["owner_id"]:
            raise DomainError("forbidden", "Chỉ người thuê được thao tác này.", 403)
        return self.repo.transition_viewing(viewing["id"], viewing["status"], to_status,
                                            actor.id, actor.role, reason, proposed_at, extra,
                                            old_requested_at=old_requested_at)

    def viewing_action(self, viewing_id: str, actor: Actor, action: str,
                       reason: str | None = None, proposed_at: datetime | None = None,
                       time_slot: str | None = None) -> dict:
        """E-01.3/4: route hành động chung cho khách và bên xử lý. Lặp cùng
        chuyển trạng thái (lịch đã ở trạng thái đích) trả kết quả hiện có."""
        with self.lock, self.repo.guard():
            require("viewing:read", actor)
            viewing = self.repo.viewing(viewing_id)
            handler_role = self._viewing_handler_role(viewing)
            if actor.id != viewing["owner_id"] and actor.role != handler_role:
                raise DomainError("forbidden", "Bạn không có quyền thao tác lịch này.", 403)
            target = {"cancel": "cancelled", "accept": "confirmed", "choose_time": "requested",
                      "propose": "reschedule_proposed", "confirm": "confirmed",
                      "decline": "declined", "complete": "completed", "no_show": "no_show"}.get(action)
            if target is None:
                raise DomainError("invalid_action", "Hành động không hợp lệ.", 422)
            # HN-13.3-A: vai trò kiểm TRƯỚC trạng thái — renter thử hành động
            # handler-only (complete/no_show) phải 403, không 409 (e2e error-branch).
            if action in {"complete", "no_show"} and actor.id == viewing["owner_id"] \
                    and actor.role != handler_role:
                raise DomainError("forbidden", "Chỉ bên xử lý lịch được thao tác này.", 403)
            # Lỗi 1 (08/11): mọi hành động handler-only khác (propose/confirm/
            # decline) cũng 403 trước trạng thái — chủ nhà khác không đụng lịch.
            if action in {"propose", "confirm", "decline", "complete", "no_show"} \
                    and not self._is_viewing_handler(viewing, actor):
                raise DomainError("forbidden", "Chỉ bên xử lý lịch được thao tác này.", 403)
            if time_slot is not None and time_slot not in TIME_SLOTS:
                raise DomainError("invalid_time_slot", "Khung giờ phải là morning, afternoon hoặc evening.", 422)
            proposed_iso = None
            if target == "reschedule_proposed":
                if proposed_at is None or proposed_at.tzinfo is None                         or proposed_at <= datetime.now(timezone.utc):
                    raise DomainError("invalid_time", "Chọn thời điểm tương lai có múi giờ.", 422)
                proposed_iso = proposed_at.astimezone(timezone.utc).isoformat()
            if target == "confirmed" and action == "accept":
                # Lỗi 3: chỉ accept khi đề xuất đến từ bên xử lý (propose luôn
                # đặt proposed_at); lỗi 4: requested_at = giờ đề xuất.
                if not viewing.get("proposed_at"):
                    raise DomainError("viewing_conflict",
                                      "Không có giờ đề xuất của bên xử lý để đồng ý.", 409)
            if target == "confirmed":
                # stale_viewing cho MỌI đường tới confirmed, kể cả khách đồng ý giờ mới.
                self._check_stale_for_confirm(viewing)
            if viewing["status"] == target:
                # E-01.5: gọi lại đúng trạng thái đích hiện tại → kết quả cũ,
                # không ghi thêm event.
                return self._viewing_projection(viewing, actor)
            reason_text = conversations.mask_pii(reason.strip()) if reason and reason.strip() else None
            extra = {}
            old_requested_at = viewing.get("requested_at")
            if action == "accept" and viewing.get("proposed_at"):
                # Lỗi 4: accept — giờ thật trở thành giờ đề xuất.
                extra["requested_at"] = viewing["proposed_at"]
                extra["proposed_at"] = None
                # Khung giờ đi theo giờ mới, nếu không nhãn cũ ("Chiều") sẽ lệch
                # với giờ đã đồng ý (18:00).
                extra["time_slot"] = _time_slot_for(viewing["proposed_at"])
            if action == "choose_time":
                # Lỗi 4: khách chọn giờ mới — cập nhật requested_at, xóa đề xuất.
                if proposed_at is None or proposed_at.tzinfo is None                         or proposed_at <= datetime.now(timezone.utc):
                    raise DomainError("invalid_time", "Chọn thời điểm tương lai có múi giờ.", 422)
                extra["requested_at"] = proposed_at.astimezone(timezone.utc).isoformat()
                extra["proposed_at"] = None
                if time_slot:
                    extra["time_slot"] = time_slot
            updated = self._transition_viewing(viewing, target, actor, reason_text,
                                               proposed_iso, extra or None,
                                               old_requested_at=old_requested_at)
            if updated is None:
                raise DomainError("viewing_conflict", "Lịch xem đã ở trạng thái khác.", 409)
            if viewing["status"] == "confirmed":
                # Rời trạng thái đã xác nhận (xem xong, hủy, đổi giờ…): thẻ "vào
                # phòng ngay" của lịch này không còn đúng nên không bật lên nữa.
                notifications.retire_by_prefix(self.repo, f"viewing_join:{viewing['id']}:")
            self._notify_viewing_action(viewing, updated, actor, action)
            return self._viewing_projection(updated, actor)

    def _notify_viewing_action(self, viewing: dict, updated: dict, actor: Actor, action: str) -> None:
        handler_role = self._viewing_handler_role(viewing)
        actor_is_renter = actor.id == viewing["owner_id"]
        if actor_is_renter:
            recipient, link = (viewing["landlord_id"], "/chu-nha/lich-xem")                 if viewing.get("landlord_id") else (None, None)
            if recipient is None:
                return  # concierge: không tự động báo cho ai (E-02.1)
            messages = {
                "cancel": ("Khách đã hủy lịch xem", "Khách đã hủy lịch xem phòng này."),
                "accept": ("Khách đồng ý giờ đề xuất", "Khách đã đồng ý giờ đề xuất."),
                "choose_time": ("Khách chọn giờ khác", "Khách đã chọn lại khung giờ mong muốn."),
                "feedback": ("Khách gửi phản hồi sau khi xem", "Khách đã gửi đánh giá sau buổi xem."),
            }
        else:
            recipient, link = viewing["owner_id"], "/nguoi-thue/lich-xem"
            messages = {
                "confirm": ("Lịch xem đã được xác nhận", "Lịch xem của bạn đã được xác nhận."),
                "propose": ("Có đề xuất giờ mới", "Bên xem phòng đề xuất giờ khác; hãy xem và xác nhận."),
                "decline": ("Lịch xem chưa được nhận", "Thời gian bạn chọn chưa được nhận."),
                "complete": ("Buổi xem đã hoàn tất", "Buổi xem đã hoàn tất; bạn có thể gửi phản hồi."),
                "no_show": ("Buổi xem không diễn ra", "Buổi xem được đánh dấu không diễn ra."),
            }
        title, body = messages.get(action, (None, None))
        if not title:
            return
        # Tên phòng thay cho mã (mã chỉ dùng khi catalog không còn phòng).
        room = self._room_titles([updated["room_id"]]).get(updated["room_id"])
        label = room.split(". ")[0] if room else f"Phòng {updated['room_id']}"
        notifications.notify(self.repo, recipient, "viewing_" + action, title,
                             f"{label}: {body}",
                             f"viewing:{updated['id']}:{updated['status']}", link)

    @staticmethod
    def _meeting_open(viewing: dict) -> bool:
        """Phòng họp đang mở khi bên dẫn xem đã mở cho đúng giờ hẹn hiện tại."""
        return (viewing.get("status") == "confirmed"
                and bool(viewing.get("meeting_opened_for"))
                and viewing.get("meeting_opened_for") == viewing.get("requested_at"))

    def join_viewing_meeting(self, viewing_id: str, actor: Actor) -> dict:
        """Xem trực tuyến (04/12): bên dẫn xem (chủ nhà, hoặc admin điều phối với
        tin cào) chủ động MỞ phòng; khách nhận thông báo ngay, không phụ thuộc
        giờ hẹn. Khách chỉ vào được sau khi phòng mở; khách vào thì bên dẫn xem
        được báo. Mỗi bên báo một lần cho mỗi giờ hẹn. HomeMatch không biết ai
        thật sự đang ở trong phòng Jitsi (D-07): đây chỉ là việc bấm nút."""
        with self.lock:
            require("viewing:read", actor)
            viewing = self.repo.viewing(viewing_id)
            concierge = viewing.get("handler") == "concierge"
            is_renter = actor.id == viewing["owner_id"]
            is_host = self._is_viewing_handler(viewing, actor)
            if not (is_renter or is_host):
                raise DomainError("forbidden", "Bạn không có quyền thao tác lịch này.", 403)
            url = meeting_url(viewing["id"], viewing.get("mode"))
            if url is None:
                raise DomainError("viewing_not_online", "Lịch này xem trực tiếp, không có phòng trực tuyến.", 409)
            if viewing["status"] != "confirmed":
                raise DomainError("viewing_conflict", "Chỉ lịch đã xác nhận mới vào phòng được.", 409)
            if is_host:
                if not self._meeting_open(viewing):
                    with self.repo.db:
                        self.repo.db.execute("UPDATE hm_viewings SET meeting_opened_for=? WHERE id=?",
                                             (viewing["requested_at"], viewing["id"]))
                recipients = [viewing["owner_id"]]
                title = ("Bên điều phối HomeMatch đã mở phòng xem trực tuyến" if concierge
                         else "Chủ nhà đã mở phòng xem trực tuyến")
                body_tail = "bấm để vào phòng ngay."
            else:
                if not self._meeting_open(viewing):
                    who = "Bên điều phối" if concierge else "Chủ nhà"
                    raise DomainError("meeting_not_open",
                                      f"{who} chưa mở phòng. Bạn sẽ nhận thông báo ngay khi phòng mở.", 409)
                recipients = ([row["id"] for row in self.repo.db.execute(
                    "SELECT id FROM hm_users WHERE role='admin' ORDER BY id")]
                    if concierge else [viewing.get("landlord_id")])
                title = "Khách đã vào phòng xem trực tuyến"
                body_tail = "bấm để vào phòng cùng."
            start = datetime.fromisoformat(viewing["requested_at"].replace("Z", "+00:00"))
            if start.tzinfo is None:
                start = start.replace(tzinfo=timezone.utc)
            room = self._room_titles([viewing["room_id"]]).get(viewing["room_id"]) or viewing["room_id"]
            local = start.astimezone(VN_TZ).strftime("%H:%M %d/%m")
            side = "renter" if is_renter else "host"
            notified = False
            for recipient in filter(None, recipients):
                # Khóa chống trùng theo từng người nhận: nhiều admin cùng nhận được.
                notified = notifications.notify(
                    self.repo, recipient, "viewing_joined", title,
                    f"{room.split('. ')[0]} · lịch {local}: {body_tail}",
                    f"viewing_join:{viewing['id']}:{side}:{viewing['requested_at']}:{recipient}",
                    url) or notified
            return {"meeting_url": url, "meeting_open": True, "notified": notified}

    def viewing_feedback(self, viewing_id: str, actor: Actor, rating: int,
                         note: str | None = None) -> dict:
        """E-01.3: phản hồi sau khi xem — chỉ người thuê, chỉ lịch completed."""
        with self.lock, self.repo.guard():
            require("viewing:read", actor)
            viewing = self.repo.viewing(viewing_id)
            if actor.id != viewing["owner_id"]:
                raise DomainError("forbidden", "Chỉ người thuê gửi phản hồi.", 403)
            if viewing["status"] != "completed":
                raise DomainError("viewing_conflict", "Chỉ lịch đã hoàn tất mới gửi được phản hồi.", 409)
            if not 1 <= rating <= 5:
                raise DomainError("invalid_rating", "Đánh giá cần từ 1 đến 5.", 422)
            note_text = conversations.mask_pii(note.strip()) if note and note.strip() else None
            self.repo.set_viewing_feedback(viewing_id, rating, note_text)
            self._notify_viewing_action(viewing, viewing, actor, "feedback")
            return self._viewing_projection(self.repo.viewing(viewing_id), actor)

    def viewing_full_address(self, viewing_id: str, actor: Actor) -> dict:
        """E-03: bản địa chỉ đầy đủ cho khách của lịch confirmed/completed/no_show;
        tin điều phối thì admin cũng xem được. Đường công khai chỉ có bản đã che."""
        with self.lock, self.repo.guard():
            require("viewing:read", actor)
            viewing = self.repo.viewing(viewing_id)
            if viewing["status"] not in {"confirmed", "completed", "no_show"}:
                raise DomainError("viewing_conflict", "Địa chỉ đầy đủ mở sau khi lịch được xác nhận.", 409)
            if actor.id != viewing["owner_id"] and actor.role != self._viewing_handler_role(viewing):
                raise DomainError("forbidden", "Bạn không có quyền xem địa chỉ này.", 403)
            room = next((room for room in self.catalog.rooms() if room.id == viewing["room_id"]), None)
            if room is None:
                raise DomainError("not_found", "Không tìm thấy phòng.", 404)
            return {"room_id": room.id, "street": room.street,
                    "ward": room.ward, "ward_2025": room.ward_2025,
                    "area": room.area, "city": room.city,
                    "notice": "Địa chỉ có thể còn sót trong mô tả; đây là che tự động."}

    # --- E-05: báo cáo tin đăng ---

    def report_listing(self, actor: Actor, room_id: str, reason: str, note: str | None = None) -> dict:
        with self.lock, self.repo.guard():
            require("report:create", actor)
            if reason not in REPORT_REASONS:
                raise DomainError("invalid_reason", "Lý do báo cáo không nằm trong danh sách.", 422)
            room = self._published_room(room_id)
            note_text = conversations.mask_pii(note.strip()) if note and note.strip() else None
            report = self.repo.create_listing_report(room.id, actor.id, reason, note_text)
            return {key: report.get(key) for key in ("id", "room_id", "reason", "note", "status", "created_at")}

    def listing_reports_admin(self, actor: Actor, status: str = "pending") -> list[dict]:
        with self.lock:
            require("report:review", actor)
            if status not in {"pending", "confirmed", "dismissed"}:
                raise DomainError("invalid_status", "Trạng thái báo cáo không hợp lệ.", 422)
            return [dict(row) for row in self.repo.listing_reports_by_status(status)]

    def decide_listing_report(self, actor: Actor, report_id: str, decision: str) -> dict:
        with self.lock, self.repo.guard():
            require("report:review", actor)
            if decision not in {"confirmed", "dismissed"}:
                raise DomainError("invalid_decision", "Quyết định phải là confirmed hoặc dismissed.", 422)
            report = self.repo.listing_report(report_id)
            if report is None:
                raise DomainError("not_found", "Không tìm thấy báo cáo.", 404)
            # Không ẩn tin tự động theo số báo cáo (E-05.3): quyết định chỉ ghi trạng thái.
            report = self.repo.decide_listing_report(report_id, decision, actor.id)
            return {key: report.get(key) for key in ("id", "room_id", "status", "decided_at", "decided_by")}

    def admin_queue_counts(self, actor: Actor) -> dict:
        """Số việc đang chờ admin, cho hàng thẻ đầu Admin Console và số trên nút
        "Yêu cầu hỗ trợ" cạnh chuông. Một câu SQL (Neon mỗi lượt ~50–400 ms)."""
        with self.lock:
            require("support:list", actor)
            row = self.repo.db.execute(
                "SELECT "
                "(SELECT COUNT(*) FROM hm_support WHERE status='requested') AS support_waiting, "
                "(SELECT COUNT(*) FROM hm_support WHERE status IN ('requested','in_progress')) AS support_open, "
                "(SELECT COUNT(*) FROM hm_account_profiles p JOIN hm_users u ON u.id=p.user_id "
                " WHERE u.role='owner' AND p.landlord_status='pending') AS landlord_applications, "
                "(SELECT COUNT(*) FROM hm_listing_reports WHERE status='pending') AS listing_reports, "
                "(SELECT COUNT(*) FROM hm_viewings WHERE handler='concierge' AND status='requested') "
                " AS concierge_pending").fetchone()
            return {key: int(row[key] or 0) for key in (
                "support_waiting", "support_open", "landlord_applications",
                "listing_reports", "concierge_pending")}

    # --- E-02: hàng đợi điều phối ---

    def admin_viewings(self, actor: Actor) -> list[dict]:
        with self.lock:
            require("viewing:concierge", actor)
            rows = self.repo.viewings_concierge_queue()
            # Hàng đợi admin KHÔNG trả tên hay SĐT (R3).
            out = [{key: row.get(key) for key in ("id", "room_id", "requested_at", "status",
                                                  "time_slot", "note", "proposed_at", "mode",
                                                  "handler", "created_at", "updated_at",
                                                  "feedback_rating", "feedback_note")}
                   for row in rows]
            for item, row in zip(out, rows):
                # Admin dẫn buổi xem trực tuyến của tin cào: cần link phòng họp như chủ nhà.
                item["meeting_url"] = meeting_url(item["id"], item.get("mode"))
                item["meeting_open"] = self._meeting_open(row)
            # A1 (15/11): link tin gốc lấy từ `source` của phòng (mã phòng KHÔNG
            # phải mã tin) — tra theo lô từ catalog, không truy vấn từng dòng.
            sources = {room.id: room.source for room in self.catalog.rooms()}
            # B1 (15/11): tên phòng hiển thị cho hàng đợi điều phối.
            room_titles = self._room_titles({item["room_id"] for item in out})
            for item in out:
                item["source_url"] = listings.crawled_source_url(sources.get(item["room_id"]))
                item["room_title"] = room_titles.get(item["room_id"])
            return out

    def admin_viewing_contact(self, viewing_id: str, actor: Actor) -> dict:
        """Route xem SĐT khách của lịch điều phối — admin duy nhất, audit mỗi lần."""
        with self.lock, self.repo.guard():
            require("viewing:concierge", actor)
            viewing = self.repo.viewing(viewing_id)
            if viewing.get("handler") != "concierge":
                raise DomainError("not_found", "Không phải lịch điều phối.", 404)
            record_audit(self.repo, actor, "viewing.contact_revealed", "viewing", viewing_id)
            return {"viewing_id": viewing_id,
                    "contact_name": viewing.get("contact_name"),
                    "contact_phone": viewing.get("contact_phone"),
                    "notice": "Mỗi lần xem liên hệ đều được ghi nhật ký kiểm duyệt."}

    def viewing_history(self, viewing_id: str, actor: Actor) -> list[dict]:
        with self.lock:
            require("viewing:read", actor)
            viewing = self.repo.viewing(viewing_id)
            if actor.id != viewing["owner_id"] and actor.role != self._viewing_handler_role(viewing):
                raise DomainError("forbidden", "Bạn không có quyền xem phiên này.", 403)
            return [{key: event.get(key) for key in ("actor_id", "actor_role", "from_status",
                                                     "to_status", "reason", "requested_at", "created_at")}
                    for event in self.repo.viewing_events(viewing_id)]

    def viewings(self, actor: Actor) -> list[dict]:
        with self.lock:
            require("viewing:read", actor)
            items = self.repo.viewings(actor.id, actor.role)
            room_titles = self._room_titles({item["room_id"] for item in items})
            return [self._viewing_projection(item, actor, room_titles) for item in items]

    def viewing(self, viewing_id: str, actor: Actor) -> dict:
        with self.lock:
            item = self.repo.viewing(viewing_id)
            require("viewing:read", actor)
            # Lỗi 1 (08/11): quyền theo bản ghi — owner khác 403; admin chỉ với
            # lịch concierge và qua _is_viewing_handler.
            if actor.role == "admin":
                if item.get("handler") != "concierge" or not self._is_viewing_handler(item, actor):
                    raise DomainError("forbidden", "Bạn không có quyền xem phiên này.", 403)
            elif actor.role == "owner":
                if not self._is_viewing_handler(item, actor):
                    raise DomainError("forbidden", "Bạn không có quyền xem phiên này.", 403)
            elif actor.role != "renter" or item["owner_id"] != actor.id:
                raise DomainError("forbidden", "Bạn không có quyền xem phiên này.", 403)
            return self._viewing_projection(item, actor)

    def _notify_viewing_requested(self, viewing: dict):
        if viewing.get("handler") == "concierge":
            # E-02.1: lịch điều phối KHÔNG báo tài khoản owner.
            return
        notifications.notify(self.repo, viewing["landlord_id"], "viewing_requested", "Yêu cầu xem phòng mới",
                             f"Khách muốn xem phòng {viewing['room_id']} "
                             + ("trực tuyến." if viewing["mode"] == "online" else "trực tiếp."),
                             f"viewing:{viewing['id']}:requested", "/chu-nha/lich-xem", email=True)

    @staticmethod
    def _support_projection(ticket: dict) -> dict:
        return {key: ticket.get(key) for key in ("id", "session_id", "status", "assignee",
                                                 "note", "created_at", "updated_at", "resolved_at")}

    def support_tickets(self, actor: Actor, status: str | None = None) -> list[dict]:
        with self.lock:
            require("support:list", actor)
            # Platform-level handoff tickets; landlord conversations replace them for room questions.
            return [self._support_projection(ticket) for ticket in self.repo.support_tickets(status)]

    def update_support_ticket(self, actor: Actor, ticket_id: str, update) -> dict:
        """BE-04: admin lifecycle transition for one handoff support ticket."""
        with self.lock:
            require("support:manage", actor)
            ticket = self.repo.support_ticket(ticket_id)
            if ticket is None:
                raise DomainError("not_found", "Không tìm thấy ticket hỗ trợ.", 404)
            target = update.status
            if target == ticket["status"]:
                # Replaying the current status is idempotent: no write, no notification.
                return self._support_projection(ticket)
            if target not in SUPPORT_TRANSITIONS[ticket["status"]]:
                raise DomainError("ticket_state",
                                  f"Không chuyển được ticket từ {ticket['status']} sang {target}.", 409)
            note = update.note.strip() if update.note else None
            if target == "resolved" and not note:
                raise DomainError("note_required",
                                  "Cần ghi chú xử lý khi đánh dấu ticket đã giải quyết.", 422)
            now = datetime.now(timezone.utc).isoformat()
            updates = {"status": target, "updated_at": now}
            if target == "in_progress":
                updates["assignee"] = actor.id
                updates["resolved_at"] = None
            if note:
                updates["note"] = note
            if target == "resolved":
                updates["resolved_at"] = now
            ticket = self.repo.update_support(ticket_id, updates)
            # The renter who owns the session is notified once per status (dedup key).
            session = self.repo.session(ticket["session_id"])
            notifications.notify(self.repo, session["owner_id"], "support_update",
                                 "Cập nhật yêu cầu gặp nhân viên",
                                 "Nhân viên đã tiếp nhận yêu cầu của bạn và sẽ liên hệ sớm."
                                 if target == "in_progress" else
                                 "Yêu cầu gặp nhân viên của bạn đã được xử lý xong.",
                                 f"support:{ticket_id}:{target}", "/tro-ly-ai")
            return self._support_projection(ticket)

    # --- Live chat with landlords and smart handover ---

    def start_conversation(self, actor: Actor, room_id: str, session_id: str | None = None) -> dict:
        with self.lock:
            self._role(actor, "renter")
            room = self._published_room(room_id)
            context = {"room": {"id": room.id, "title": room.title.split(". ")[0], "area": room.area,
                                "city": room.city, "rent_vnd": room.quote.rent_vnd}}
            if session_id:
                session = self._session_for(session_id, actor, "renter")
                profile = json.loads(session["profile_json"]) if session["profile_json"] else None
                context["needs"] = conversations.needs_summary(profile)
                if session["active_run_id"]:
                    run = self.repo.run(session["active_run_id"])
                    item = next((item for item in run["items"] if item["room_id"] == room.id), None)
                    affordability = ((item or {}).get("cost") or {}).get("affordability") or {}
                    # The landlord gets the band only, like in review: never income or the exact ratio.
                    context["affordability_band"] = affordability.get("band")
                rows = self.repo.db.execute("SELECT speaker,text FROM hm_chat_transcripts WHERE session_id=? "
                                            "ORDER BY created_at DESC LIMIT 6", (session_id,)).fetchall()
                context["recent_ai_chat"] = [dict(row) for row in reversed(rows)]
            # Chủ nhà thấy cuộc trò chuyện mới qua biểu tượng tin nhắn (tính là chưa
            # đọc tới khi mở), không qua chuông thông báo.
            conversation = conversations.start(self.repo, actor.id, room.landlord, room.id, session_id, context)
            return conversations.projection(self.repo, conversation, "renter")

    def conversations(self, actor: Actor) -> list[dict]:
        with self.lock:
            column, side = {"renter": ("renter_id", "renter"), "owner": ("landlord_id", "landlord")}.get(
                actor.role, (None, None))
            if column is None:
                raise DomainError("forbidden", "Vai trò không được phép thực hiện thao tác này.", 403)
            rows = self.repo.db.execute(f"SELECT * FROM hm_conversations WHERE {column}=? "
                                        "ORDER BY last_message_at DESC", (actor.id,))
            items = [conversations.projection(self.repo, dict(row), side) for row in rows]
            # Danh sách kiểu Messenger cần dòng xem trước: tin cuối mỗi cuộc, một câu SQL.
            latest = conversations.last_messages(self.repo, column, actor.id)
            for item in items:
                item["last_message"] = latest.get(item["id"])
            return items

    def conversation_messages(self, actor: Actor, conversation_id: str, after: str | None = None) -> dict:
        with self.lock:
            conversation = conversations.get(self.repo, conversation_id)
            side = conversations.authorize(conversation, actor)
            items = conversations.messages(self.repo, conversation_id, after)
            conversations.mark_read(self.repo, conversation_id, side)
            return {"conversation": conversations.projection(self.repo, conversations.get(self.repo, conversation_id),
                                                             side), "messages": items}

    def send_conversation_message(self, actor: Actor, conversation_id: str, body: str) -> dict:
        with self.lock:
            conversation = conversations.get(self.repo, conversation_id)
            side = conversations.authorize(conversation, actor)
            # Tin nhắn mới hiện ở biểu tượng tin nhắn (unread), không thành thông báo.
            return conversations.send(self.repo, conversation, actor, side, body)

    def conversations_unread(self, actor: Actor) -> dict:
        with self.lock:
            return {"unread": conversations.unread_total(self.repo, actor)}

    # --- Landlord PMS: leases, billing, maintenance, CRM, dashboard ---

    def _owner(self, actor: Actor):
        self._role(actor, "owner")

    def _set_occupancy(self, room_id: str, occupancy: str):
        catalog = self._writable_catalog()
        room = catalog.room(room_id)
        if room.occupancy != occupancy:
            result = catalog.change_status(room_id, CatalogStatus(expected_revision=room.revision,
                                                                  occupancy=occupancy))
            self._sync_room_change(result["previous"], result["room"])

    def leases(self, actor: Actor) -> list[dict]:
        with self.lock:
            items = pms.leases(self.repo, actor)
            # B1 (15/11): bảng hợp đồng hiện tên phòng (theo lô), chỉ dùng mã khi thiếu tên.
            room_titles = self._room_titles({item["room_id"] for item in items})
            return [{**item, "room_title": room_titles.get(item["room_id"])} for item in items]

    def lease(self, actor: Actor, lease_id: str) -> dict:
        with self.lock:
            return pms.lease_for(self.repo, lease_id, actor)

    def create_lease(self, actor: Actor, data: "pms.LeaseInput") -> dict:
        with self.lock:
            self._owner(actor)
            room = self._writable_catalog().room(data.room_id)
            return pms.create_lease(self.repo, room, actor.id, data)

    def update_lease(self, actor: Actor, lease_id: str, data: "pms.LeaseInput") -> dict:
        with self.lock:
            self._owner(actor)
            return pms.update_lease(self.repo, pms.lease_for(self.repo, lease_id, actor), data)

    def send_lease(self, actor: Actor, lease_id: str) -> dict:
        with self.lock:
            self._owner(actor)
            item = pms.set_lease_status(self.repo, pms.lease_for(self.repo, lease_id, actor), "sent", ("draft",))
            notifications.notify(self.repo, item["renter_id"], "lease_sent", "Chủ nhà gửi hợp đồng thuê",
                                 f"Hợp đồng phòng {item['room_id']} (phiên bản {item['version']}) chờ bạn xem và chấp thuận.",
                                 f"lease:{item['id']}:v{item['version']}:sent", "/nguoi-thue/hop-dong", email=True)
            return item

    def accept_lease(self, actor: Actor, lease_id: str, expected_version: int) -> dict:
        with self.lock:
            self._role(actor, "renter")
            item = pms.lease_for(self.repo, lease_id, actor)
            if item["version"] != expected_version:
                raise DomainError("lease_version", "Hợp đồng đã được sửa; hãy đọc lại phiên bản mới.", 409)
            item = pms.set_lease_status(self.repo, item, "accepted", ("sent",),
                                        renter_accepted_version=expected_version)
            notifications.notify(self.repo, item["landlord_id"], "lease_accepted", "Khách đã chấp thuận hợp đồng",
                                 f"Hợp đồng phòng {item['room_id']} đã được chấp thuận, có thể kích hoạt.",
                                 f"lease:{item['id']}:v{item['version']}:accepted", "/chu-nha/hop-dong")
            return item

    def activate_lease(self, actor: Actor, lease_id: str) -> dict:
        with self.lock:
            self._owner(actor)
            item = pms.lease_for(self.repo, lease_id, actor)
            if item["renter_accepted_version"] != item["version"]:
                raise DomainError("lease_not_accepted", "Khách chưa chấp thuận đúng phiên bản hiện tại.", 409)
            item = pms.set_lease_status(self.repo, item, "active", ("accepted",))
            if item["renewal_of"]:
                previous = pms.lease(self.repo, item["renewal_of"])
                if previous["status"] == "active":
                    pms.set_lease_status(self.repo, previous, "ended", ("active",), ended_at=pms.utc_now())
            self._set_occupancy(item["room_id"], "rented")
            notifications.notify(self.repo, item["renter_id"], "lease_active", "Hợp đồng đã có hiệu lực",
                                 f"Hợp đồng phòng {item['room_id']} có hiệu lực từ {item['start_date']}.",
                                 f"lease:{item['id']}:active", "/nguoi-thue/hop-dong", email=True)
            return item

    def renew_lease(self, actor: Actor, lease_id: str, data: "pms.LeaseRenewal") -> dict:
        with self.lock:
            self._owner(actor)
            item = pms.lease_for(self.repo, lease_id, actor)
            if item["status"] != "active":
                raise DomainError("lease_state", "Chỉ gia hạn hợp đồng đang hiệu lực.", 409)
            room = self._writable_catalog().room(item["room_id"])
            renewal = pms.LeaseInput(renter_id=item["renter_id"], room_id=item["room_id"],
                                     start_date=item["end_date"], end_date=data.end_date,
                                     rent_vnd=data.rent_vnd or item["rent_vnd"], deposit_vnd=item["deposit_vnd"],
                                     payment_day=item["payment_day"], occupants=item["occupants"],
                                     vehicles=item["vehicles"], terms=item["terms"])
            return pms.create_lease(self.repo, room, actor.id, renewal, renewal_of=item["id"])

    def terminate_lease(self, actor: Actor, lease_id: str, data: "pms.LeaseTermination") -> dict:
        with self.lock:
            self._owner(actor)
            item = pms.lease_for(self.repo, lease_id, actor)
            item = pms.set_lease_status(self.repo, item, "terminated", ("active", "accepted", "sent", "draft"),
                                        end_date=data.end_date.isoformat(), ended_at=pms.utc_now(),
                                        settlement_note=data.settlement_note)
            active = self.repo.db.execute("SELECT 1 FROM hm_leases WHERE room_id=? AND status='active'",
                                          (item["room_id"],)).fetchone()
            if not active:
                self._set_occupancy(item["room_id"], "vacant")
            notifications.notify(self.repo, item["renter_id"], "lease_terminated", "Hợp đồng đã thanh lý",
                                 f"Hợp đồng phòng {item['room_id']} kết thúc ngày {item['end_date']}. "
                                 f"Ghi chú quyết toán: {item['settlement_note']}",
                                 f"lease:{item['id']}:terminated", "/nguoi-thue/hop-dong", email=True)
            return item

    def lease_document(self, actor: Actor, lease_id: str) -> dict:
        with self.lock:
            item = pms.lease_for(self.repo, lease_id, actor)
            title, address = item["room_id"], None
            if isinstance(self.catalog, StoredCatalog):
                room = self.catalog.room(item["room_id"])
                title = room.title.split(". ")[0]
                address = address_line(room.street, room.ward, room.ward_2025, room.area, room.city)
            viewing = self.repo.db.execute(
                "SELECT contact_name,contact_phone FROM hm_viewings WHERE lease_id=? "
                "ORDER BY updated_at DESC LIMIT 1", (item["id"],)).fetchone()
            landlord, renter = self._lease_parties(item["landlord_id"], item["renter_id"], viewing)
            return {"html": pms.lease_document(item, title, address, landlord, renter)}

    def _lease_parties(self, landlord_id: str, renter_id: str, viewing=None) -> tuple[dict, dict]:
        """Tự điền thông tin hai bên đã có trong hệ thống: tên hiển thị và SĐT
        của hồ sơ tài khoản; bên thuê bổ sung bằng tên/SĐT đã để lại ở lịch xem
        dẫn tới hợp đồng. Thiếu gì thì để None (văn bản in dòng chấm), không điền
        mã tài khoản."""
        parties = {row["user_id"]: {"name": row["display_name"], "phone": row["contact_phone"]}
                   for row in self.repo.db.execute(
                       "SELECT user_id,display_name,contact_phone FROM hm_account_profiles "
                       "WHERE user_id IN (?,?)", (landlord_id, renter_id))}
        landlord = {"name": None, "phone": None, **(parties.get(landlord_id) or {})}
        renter = {"name": None, "phone": None, **(parties.get(renter_id) or {})}
        if viewing is not None:
            renter["name"] = renter["name"] or viewing["contact_name"]
            renter["phone"] = viewing["contact_phone"] or renter["phone"]
        return landlord, renter

    def lease_draft(self, actor: Actor, viewing_id: str) -> dict:
        """Mẫu soạn hợp đồng từ một lịch xem đã hoàn tất: thông tin hai bên, phòng
        (giá, cọc, phí theo tin) và giá trị điền sẵn. Chỉ đọc, không tạo gì; chủ nhà
        sửa rồi gửi POST /landlord/leases như cũ. Phí/cọc tin không ghi thì None."""
        with self.lock:
            self._owner(actor)
            viewing = self.repo.viewing(viewing_id)
            if viewing.get("handler") == "concierge" or not self._is_viewing_handler(viewing, actor):
                raise DomainError("forbidden", "Bạn không có quyền với lịch xem này.", 403)
            if viewing["status"] != "completed":
                raise DomainError("viewing_not_completed", "Chỉ lịch xem đã hoàn tất mới tạo được hợp đồng.", 409)
            if viewing.get("lease_id"):
                raise DomainError("lease_exists", "Lịch xem này đã có hợp đồng.", 409)
            room = self._writable_catalog().room(viewing["room_id"])
            landlord, renter = self._lease_parties(actor.id, viewing["owner_id"], viewing)
            quote = room.quote
            start = max(date.today() + timedelta(days=1), room.available_from or date.min)
            months = quote.min_lease_months or 12
            # Hết hạn = cùng ngày sau N tháng trừ 1 ngày, để văn bản ghi đúng "N tháng".
            month_index = start.month - 1 + months
            year, month = start.year + month_index // 12, month_index % 12 + 1
            end = date(year, month, min(start.day, calendar.monthrange(year, month)[1])) - timedelta(days=1)
            terms = pms.DEFAULT_TERMS
            if room.house_rules:
                terms += f"\n5. Nội quy nhà: {room.house_rules.strip()}"
            return {
                "viewing_id": viewing["id"],
                "renter_id": viewing["owner_id"],
                "landlord": landlord,
                "renter": renter,
                "room": {
                    "id": room.id, "title": room.title.split(". ")[0],
                    "address": address_line(room.street, room.ward, room.ward_2025, room.area, room.city),
                    "capacity": room.capacity, "area_m2": room.area_m2,
                    "rent_vnd": quote.rent_vnd or None, "deposit_vnd": quote.deposit_vnd,
                    "payment_cycle_months": quote.payment_cycle_months,
                    "min_lease_months": quote.min_lease_months,
                    "available_from": room.available_from.isoformat() if room.available_from else None,
                    "fees": [{"name": fee.name, "mode": fee.mode, "included_in_rent": fee.included_in_rent,
                              "amount_vnd": int(fee.amount_vnd) if fee.amount_vnd is not None else None}
                             for fee in quote.fees],
                },
                "defaults": {
                    "start_date": start.isoformat(), "end_date": end.isoformat(),
                    "rent_vnd": quote.rent_vnd or None, "deposit_vnd": quote.deposit_vnd,
                    "payment_day": 5, "occupants": 1, "vehicles": 1, "terms": terms,
                },
            }

    def record_reading(self, actor: Actor, lease_id: str, data: "pms.ReadingInput") -> dict:
        with self.lock:
            self._owner(actor)
            return pms.record_reading(self.repo, pms.lease_for(self.repo, lease_id, actor), data, actor.id)

    def issue_invoice(self, actor: Actor, lease_id: str, data: "pms.InvoiceInput") -> dict:
        with self.lock:
            self._owner(actor)
            item = pms.issue_invoice(self.repo, pms.lease_for(self.repo, lease_id, actor), data)
            notifications.notify(self.repo, item["renter_id"], "invoice_issued", f"Hóa đơn kỳ {item['period']}",
                                 f"Tổng {pms.money(item['total_vnd'])}, hạn thanh toán {item['due_date']}.",
                                 f"invoice:{item['id']}:issued", "/nguoi-thue/hoa-don", email=True)
            return item

    def invoices(self, actor: Actor) -> list[dict]:
        with self.lock:
            items = pms.invoices(self.repo, actor)
            # B1 (15/11): bảng hóa đơn hiện tên phòng (theo lô), chỉ dùng mã khi thiếu tên.
            room_titles = self._room_titles({item["room_id"] for item in items})
            return [{**item, "room_title": room_titles.get(item["room_id"])} for item in items]

    def invoice_detail(self, actor: Actor, invoice_id: str) -> dict:
        with self.lock:
            item = pms.invoice_for(self.repo, invoice_id, actor)
            return {**item, "payments": pms.payments(self.repo, invoice_id)}

    def invoice_document(self, actor: Actor, invoice_id: str, receipt_no: str | None = None) -> dict:
        with self.lock:
            item = pms.invoice_for(self.repo, invoice_id, actor)
            if receipt_no:
                payment = next((p for p in pms.payments(self.repo, invoice_id) if p["receipt_no"] == receipt_no), None)
                if payment is None:
                    raise DomainError("not_found", "Không tìm thấy biên lai.", 404)
                return {"html": pms.receipt_document(item, payment)}
            title = self.catalog.room(item["room_id"]).title.split(". ")[0] \
                if isinstance(self.catalog, StoredCatalog) else item["room_id"]
            return {"html": pms.invoice_document(item, title)}

    def record_payment(self, actor: Actor, invoice_id: str, data: "pms.PaymentInput") -> dict:
        with self.lock:
            self._owner(actor)
            item = pms.invoice_for(self.repo, invoice_id, actor)
            payment = pms.record_payment(self.repo, item, data, actor.id)
            self._notify_receipt(item, payment)
            return payment

    def _notify_receipt(self, item: dict, payment: dict):
        notifications.notify(self.repo, item["renter_id"], "payment_received", "Chủ nhà đã xác nhận nhận tiền",
                             f"Biên lai {payment['receipt_no']}: {pms.money(payment['amount_vnd'])} cho kỳ {item['period']}.",
                             f"payment:{payment['id']}", "/nguoi-thue/hoa-don", email=True)

    def claim_payment(self, actor: Actor, invoice_id: str, data: "pms.ClaimInput") -> dict:
        with self.lock:
            self._role(actor, "renter")
            item = pms.invoice_for(self.repo, invoice_id, actor)
            claim = pms.claim_payment(self.repo, item, actor.id, data)
            notifications.notify(self.repo, item["landlord_id"], "payment_claimed", "Khách báo đã chuyển tiền",
                                 f"Kỳ {item['period']}: {pms.money(data.amount_vnd)}. Kiểm tra tài khoản rồi xác nhận.",
                                 f"claim:{claim['id']}", "/chu-nha/hoa-don")
            return claim

    def payment_claims(self, actor: Actor) -> list[dict]:
        with self.lock:
            return pms.claims(self.repo, actor)

    def decide_claim(self, actor: Actor, claim_id: str, confirm: bool) -> dict:
        """Reconciliation: a renter's 'đã chuyển' becomes a payment only when the landlord confirms receipt."""
        with self.lock:
            self._owner(actor)
            claim = next((c for c in pms.claims(self.repo, actor) if c["id"] == claim_id), None)
            if claim is None:
                raise DomainError("not_found", "Không tìm thấy báo chuyển tiền.", 404)
            if claim["status"] != "pending":
                raise DomainError("claim_decided", "Báo chuyển tiền đã được xử lý.", 409)
            item = pms.invoice_for(self.repo, claim["invoice_id"], actor)
            payment = None
            if confirm:
                payment = pms.record_payment(self.repo, item, pms.PaymentInput(
                    amount_vnd=min(claim["amount_vnd"], item["balance_vnd"]), method="transfer",
                    reference=claim["reference"]), actor.id, claim_id)
                self._notify_receipt(item, payment)
            else:
                notifications.notify(self.repo, claim["renter_id"], "payment_claim_rejected",
                                     "Chủ nhà chưa nhận được khoản chuyển",
                                     f"Kỳ {item['period']}: chủ nhà chưa thấy khoản {pms.money(claim['amount_vnd'])}; "
                                     "vui lòng kiểm tra lại.", f"claim:{claim_id}:rejected", "/nguoi-thue/hoa-don")
            with self.repo.db:
                self.repo.db.execute("UPDATE hm_payment_claims SET status=?,decided_at=? WHERE id=?",
                                     ("confirmed" if confirm else "rejected", pms.utc_now(), claim_id))
            return {"claim_id": claim_id, "status": "confirmed" if confirm else "rejected", "payment": payment}

    def billing_summary(self, actor: Actor) -> dict:
        with self.lock:
            self._owner(actor)
            return pms.billing_summary(self.repo, actor.id)

    def tickets(self, actor: Actor) -> list[dict]:
        with self.lock:
            items = pms.tickets(self.repo, actor)
            for item in items:
                item["photos"] = media.photos(self.repo, "maintenance", item["id"])
            return items

    def create_ticket(self, actor: Actor, data: "pms.TicketInput") -> dict:
        with self.lock:
            self._role(actor, "renter")
            room = self._writable_catalog().room(data.room_id)
            item = pms.create_ticket(self.repo, room, actor.id, data)
            notifications.notify(self.repo, item["landlord_id"],
                                 "maintenance_urgent" if item["priority"] == "urgent" else "maintenance",
                                 ("KHẨN: " if item["priority"] == "urgent" else "") + "Yêu cầu sửa chữa mới",
                                 f"Phòng {item['room_id']}: {item['title']}", f"ticket:{item['id']}:submitted",
                                 "/chu-nha/sua-chua", email=item["priority"] == "urgent")
            return item

    def update_ticket(self, actor: Actor, ticket_id: str, data: "pms.TicketUpdate") -> dict:
        with self.lock:
            item = pms.ticket(self.repo, ticket_id)
            if not ((actor.role == "owner" and item["landlord_id"] == actor.id)
                    or (actor.role == "renter" and item["renter_id"] == actor.id)):
                raise DomainError("not_found", "Không tìm thấy yêu cầu sửa chữa.", 404)
            updated = pms.update_ticket(self.repo, item, actor, data)
            recipient = updated["renter_id"] if actor.role == "owner" else updated["landlord_id"]
            notifications.notify(self.repo, recipient, "maintenance_update", "Cập nhật yêu cầu sửa chữa",
                                 f"{updated['title']}: {updated['status']}"
                                 + (f" · {data.note}" if data.note else ""),
                                 f"ticket:{ticket_id}:{len(updated['timeline'])}",
                                 "/nguoi-thue/sua-chua" if actor.role == "owner" else "/chu-nha/sua-chua")
            return updated

    def landlord_dashboard(self, actor: Actor) -> dict:
        with self.lock:
            self._owner(actor)
            return pms.dashboard(self.repo, self.catalog.rooms(), actor.id)

    def landlord_analytics(self, actor: Actor) -> dict:
        with self.lock:
            self._owner(actor)
            return pms.analytics(self.repo, self.catalog.rooms(), actor.id)

    # --- Landlord AI co-pilot ---

    def _own_room(self, actor: Actor, room_id: str):
        self._owner(actor)
        room = self._writable_catalog().room(room_id)
        if room.landlord != actor.id:
            raise DomainError("not_found", "Không tìm thấy phòng.", 404)
        return room

    def marketing_post(self, actor: Actor, room_id: str, channel: str) -> dict:
        with self.lock:
            room = self._own_room(actor, room_id)
            base = os.getenv("HOMEMATCH_PUBLIC_BASE_URL", "http://127.0.0.1:5173").rstrip("/")
            return copilot.marketing_post(self.catalog.rooms(), room, channel, f"{base}/tin/{room.id}")

    def price_advice(self, actor: Actor, room_id: str) -> dict:
        with self.lock:
            return copilot.price_advice(self.catalog.rooms(), self._own_room(actor, room_id))

    def landlord_assistant(self, actor: Actor, question: str) -> dict:
        with self.lock:
            self._owner(actor)
            if not question.strip() or len(question) > 1000:
                raise DomainError("invalid_message", "Câu hỏi cần có 1–1000 ký tự.", 422)
            rooms = self.catalog.rooms()
            return copilot.assistant(self.repo, rooms, actor.id, redact(question),
                                     pms.dashboard(self.repo, rooms, actor.id))

    def landlord_vacancy(self, actor: Actor, room_id: str | None = None, limit: int = 6) -> list[dict]:
        """Báo cáo phòng trống của chính chủ nhà (tất định). Không có room_id thì chỉ xét `limit` phòng
        trống ít được xem nhất — kho vài nghìn phòng mà xét hết sẽ giữ khóa service hàng chục phút."""
        with self.lock:
            self._owner(actor)
            rooms = self.catalog.rooms()
            own = [room for room in rooms if room.landlord == actor.id and (room_id is None or room.id == room_id)]
            if room_id is None:
                views = {row["room_id"]: row["views"] for row in pms.analytics(self.repo, rooms, actor.id)["rooms"]}
                vacant = [room for room in own
                          if room.occupancy not in ("rented", "deposited") and room.available is not False]
                own = sorted(vacant, key=lambda room: views.get(room.id, 0))[:max(1, limit)]
            return copilot.vacancy_report(self.repo, rooms, own, limit=max(1, limit))

    def landlord_agent_turn(self, actor: Actor, message: str, history: list[dict] | None = None) -> dict:
        """Một lượt hỏi agent chủ nhà. Agent chỉ đọc và gợi ý (không có tool ghi). OpenAI mode chạy
        vòng lặp tool; demo mode hoặc lỗi nhà cung cấp rơi về trợ lý theo luật, không ném 500."""
        from . import landlord_agent
        self._owner(actor)
        text = message.strip()
        if not text or len(text) > 1000:
            raise DomainError("invalid_message", "Câu hỏi cần có 1–1000 ký tự.", 422)
        landlord_agent.check_rate(actor.id)
        if getattr(self.interpreter, "mode", "") != "openai":
            return landlord_agent.rules_turn(self, actor, text)
        try:
            return landlord_agent.run_turn(self, actor, text, history)
        except DomainError as error:
            if error.code != "ai_unavailable":
                raise
            result = landlord_agent.rules_turn(self, actor, text)
            result["agent_mode"] = "rules_fallback"
            return result

    # --- Listing and maintenance media (BE-06) ---

    def upload_room_media(self, actor: Actor, room_id: str, upload) -> tuple[dict, bool]:
        with self.lock:
            room = self._own_room(actor, room_id)
            return media.store(self.repo, "room", room.id, actor.id, upload.file)

    def delete_room_media(self, actor: Actor, room_id: str, media_id: str) -> None:
        with self.lock:
            self._own_room(actor, room_id)
            record = media.get(self.repo, media_id)
            if record["owner_kind"] != "room" or record["owner_id"] != room_id:
                raise DomainError("not_found", "Không tìm thấy ảnh.", 404)
            media.delete(self.repo, media_id)

    def reorder_room_media(self, actor: Actor, room_id: str, media_ids: list[str]) -> list[dict]:
        with self.lock:
            room = self._own_room(actor, room_id)
            return media.reorder(self.repo, "room", room.id, media_ids)

    def upload_maintenance_media(self, actor: Actor, ticket_id: str, upload) -> tuple[dict, bool]:
        """Photos of a maintenance ticket: the renter of the active lease or the room's landlord."""
        with self.lock:
            row = self.repo.db.execute("SELECT * FROM hm_maintenance WHERE id=?", (ticket_id,)).fetchone()
            if row is None:
                raise DomainError("not_found", "Không tìm thấy yêu cầu sửa chữa.", 404)
            ticket = dict(row)
            renter_allowed = (
                actor.role == "renter" and ticket["renter_id"] == actor.id
                and self.repo.db.execute("SELECT 1 FROM hm_leases WHERE room_id=? AND renter_id=? AND status='active'",
                                         (ticket["room_id"], actor.id)).fetchone() is not None)
            if ticket["landlord_id"] != actor.id and not renter_allowed:
                raise DomainError("not_found", "Không tìm thấy yêu cầu sửa chữa.", 404)
            return media.store(self.repo, "maintenance", ticket["id"], actor.id, upload.file)

    def media_file(self, media_id: str, actor: Actor | None) -> tuple[dict, str]:
        """Visibility of one media file: public listing photos need no token,
        non-public listing photos stay landlord-only, maintenance photos stay
        between the two parties; everyone else gets the same 404 as a missing file.
        Returns (record, cache_scope) with cache_scope "public" or "private"."""
        with self.lock:
            record = media.get(self.repo, media_id)
            if record["owner_kind"] == "room":
                room = next((room for room in self.catalog.rooms() if room.id == record["owner_id"]), None)
                if room is None:
                    raise DomainError("not_found", "Không tìm thấy ảnh.", 404)
                if room.published:
                    return record, "public"
                if actor is None or actor.role != "owner" or room.landlord != actor.id:
                    raise DomainError("not_found", "Không tìm thấy ảnh.", 404)
                return record, "private"
            ticket = pms.ticket(self.repo, record["owner_id"])  # 404 for a missing ticket
            if actor is None or actor.id not in (ticket["renter_id"], ticket["landlord_id"]):
                raise DomainError("not_found", "Không tìm thấy ảnh.", 404)
            return record, "private"

    # --- Landlord promotion per listing (BE-07) ---

    def set_promotion(self, actor: Actor, room_id: str, data) -> dict:
        with self.lock:
            room = self._own_room(actor, room_id)
            return promotions.set_promotion(self.repo, room.id, actor.id, data.text, data.valid_until)

    def delete_promotion(self, actor: Actor, room_id: str) -> None:
        with self.lock:
            room = self._own_room(actor, room_id)
            promotions.delete_promotion(self.repo, room.id)

    # --- Admin console ---

    def admin_transcripts(self, actor: Actor, limit: int = 50) -> list[dict]:
        with self.lock:
            self._role(actor, "admin")
            self.purge_transcripts()
            rows = self.repo.db.execute("SELECT session_id,user_id,COUNT(*) AS turns,MIN(created_at) AS started_at,"
                                        "MAX(created_at) AS last_at,SUM(CASE WHEN agent='quarantine' THEN 1 ELSE 0 END) "
                                        "AS flagged FROM hm_chat_transcripts GROUP BY session_id,user_id "
                                        "ORDER BY last_at DESC LIMIT ?", (limit,))
            return [dict(row) for row in rows]

    def admin_transcript(self, actor: Actor, session_id: str) -> dict:
        with self.lock:
            self._role(actor, "admin")
            rows = [dict(row) for row in self.repo.db.execute(
                "SELECT speaker,text,intent,agent,created_at FROM hm_chat_transcripts WHERE session_id=? "
                "ORDER BY created_at,speaker DESC", (session_id,))]
            if not rows:
                raise DomainError("not_found", "Không có hội thoại cho phiên này.", 404)
            # Every admin read of a transcript is itself audited.
            with self.repo.db:
                record_audit(self.repo, actor, "transcript.viewed", "session", session_id)
            return {"session_id": session_id, "retention_days": CHAT_RETENTION_DAYS, "turns": rows}

    def admin_handovers(self, actor: Actor) -> dict:
        with self.lock:
            self._role(actor, "admin")
            return conversations.handover_report(self.repo)

    def admin_agent_turns(self, actor: Actor, limit: int = 100) -> dict:
        """HN-05: lượt agent gần nhất + tổng hợp (p50/p95, tỉ lệ fallback,
        chi phí) tính trên cửa sổ dữ liệu trả về. Mỗi lần đọc được audit."""
        with self.lock:
            self._role(actor, "admin")
            limit = max(1, min(int(limit), 500))
            rows = [dict(row) for row in self.repo.db.execute(
                "SELECT turn_id,session_id,user_id,started_at,duration_ms,agent_mode,model,"
                "llm_calls,input_tokens,output_tokens,cost_usd,decided_by,outcome,error_code "
                "FROM hm_agent_turns ORDER BY started_at DESC LIMIT ?", (limit,))]
            with self.repo.db:
                record_audit(self.repo, actor, "agent_turns.viewed", "system", "agent-turns")
            durations = sorted(row["duration_ms"] for row in rows)

            def percentile(fraction: float):
                if not durations:
                    return None
                return durations[min(len(durations) - 1, int(len(durations) * fraction))]

            fallbacks = sum(1 for row in rows if row["agent_mode"] == "graph_fallback")
            total_cost = sum(row["cost_usd"] or 0.0 for row in rows)
            days = {row["started_at"][:10] for row in rows}
            return {"turns": rows, "count": len(rows),
                    "p50_ms": percentile(0.5), "p95_ms": percentile(0.95),
                    "fallback_ratio": round(fallbacks / len(rows), 4) if rows else None,
                    "cost_usd": round(total_cost, 6),
                    "cost_usd_per_day": round(total_cost / max(1, len(days)), 6)}

    def admin_users(self, actor: Actor) -> list[dict]:
        with self.lock:
            self._role(actor, "admin")
            rows = self.repo.db.execute("SELECT u.id,u.role,p.status,p.display_name,p.email_verified "
                                        "FROM hm_users u LEFT JOIN hm_account_profiles p ON p.user_id=u.id ORDER BY u.id")
            return [{**dict(row), "status": row["status"] or "active"} for row in rows]

    @staticmethod
    def _config(run_id: str) -> dict:
        return {"configurable": {"thread_id": f"recommendation:{run_id}"}}

    def _build_chat_graph(self):
        # Graph-only import (AG-02): the finance room-id pattern stays with the
        # guard; loan parsing lives in _finance_simulation now.

        def route(state: ChatState):
            # Supervisor: explicit cost/support intents route without any model call;
            # otherwise the needs agent's extraction decides the intent.
            if state.get("intent"):
                return {}
            if isinstance(self.interpreter, (DemoInterpreter, OpenAIInterpreter)):
                draft = json.loads(self.repo.session(state["session_id"])["draft_json"])
                extracted = state["toolbox"].call("needs", "extract_needs", self.interpreter.extract,
                                                  state["text"], draft)
            else:
                extracted = state["toolbox"].call("needs", "extract_needs", self.interpreter.extract, state["text"])
            # Model output is data: redacted before it enters graph state and
            # stripped of any privilege semantics (Extraction schema has none).
            return {"intent": extracted.intent, "provenance": stamp(
                        "interpreter", "route", interpreter_mode=self.interpreter.mode),
                    "extraction": redact_tree(extracted.model_dump(mode="json"))}

        def interview(state: ChatState):
            session = self.repo.session(state["session_id"])
            require("chat:message", state["actor"], Resource.for_session(session))
            draft = DraftProfile.model_validate_json(session["draft_json"])
            extracted = state.get("extraction", {})
            touched = set()
            for key in ("city", "area", "people", "room_type", "bedrooms"):
                if extracted.get(key) is not None:
                    setattr(draft, key, extracted[key])
                    touched.add(key)
            if not draft.city and draft.area:
                # A named district pins its single city deterministically; this is
                # alias resolution, never a default when nothing was named.
                pinned = city_for_area(draft.area)
                if pinned:
                    draft.city = pinned
                    touched.add("city")
            added = set(extracted.get("preferences", [])) & AMENITIES
            removed = set(extracted.get("remove_preferences", [])) & AMENITIES
            if added or removed:
                draft.preferences = sorted((set(draft.preferences) | added) - removed)
                touched.add("preferences")
            extras = state.get("needs_extras") or {}
            if removed or extras.get("must") or extras.get("drop"):
                touched |= self._seed_must(session, draft, removed)
            if extracted.get("soft_description"):
                # Free text never carries contacts or money into the draft.
                draft.soft_description = redact(extracted["soft_description"])
                touched.add("soft_description")
            if extracted.get("destination_text"):
                # AG-01: tra danh mục điểm mốc tĩnh (không gọi API trả phí) → điểm
                # đến có tọa độ, xếp hạng theo khoảng cách ở vòng tìm tiếp theo.
                place = resolve_place(extracted["destination_text"], draft.city)
                if place:
                    draft.destination = Destination(
                        label=place["label"], latitude=place["latitude"], longitude=place["longitude"],
                        uncertainty_m=place["uncertainty_m"], max_distance_m=3000)
                    draft.needs_destination = False
                    touched.add("destination")
                    if not draft.city and place.get("city"):
                        # Điểm mốc của danh mục ("gần NEU") thuộc đúng một thành phố: ghim
                        # như quận ở trên, để không hỏi lại thành phố khách đã ngầm nói.
                        draft.city = place["city"]
                        touched.add("city")
            if extracted.get("needs_destination"):
                draft.needs_destination = True
                touched.add("needs_destination")
            # D-12: không còn bật "chấp nhận dữ liệu ước tính" qua chat — tin thiếu
            # dữ liệu hiện ngay kèm nhãn; cờ chỉ còn để đọc hồ sơ cũ.
            # Cờ chỉ True khi lượt này THỰC SỰ áp được một mức tiền (tuyệt đối
            # hoặc tương đối đã tính) — FE chỉ được đưa hint vào trần khi thấy cờ.
            budget_explicit = False
            needs_budget_baseline = False
            # AG-02: tiền TƯƠNG ĐỐI ưu tiên trước số tuyệt đối trong cùng câu —
            # "nới thêm 1 triệu" KHÔNG được đọc thành trần 1 triệu. Parse từ câu
            # GỐC (state["relative_budget"], state["text"] đã redact mất số);
            # cộng/trừ vào mức cũ đã nêu, chưa có mức cũ thì hỏi lại, không đoán.
            touched |= self._text_needs_into_draft(draft, state.get("needs_extras"))
            change = state.get("relative_budget")
            if change:
                # Câu nới/giảm: chỉ áp khi có mức cũ hoặc là mức mới rõ ("xuống N");
                # chưa có mức cũ thì hỏi lại — tuyệt đối không dùng số trong câu
                # làm trần (chính là bug "nới thêm 1 triệu" đọc thành trần 1 triệu).
                if change["direction"] == "set" or draft.budget_hint_vnd:
                    if change["direction"] == "set":
                        draft.budget_hint_vnd = change["amount_vnd"]
                    else:
                        delta = change["amount_vnd"] * (1 if change["direction"] == "up" else -1)
                        draft.budget_hint_vnd = max(1, draft.budget_hint_vnd + delta)
                    touched.add("budget_hint")
                    budget_explicit = True
                else:
                    needs_budget_baseline = True
            elif state.get("budget_hint"):
                draft.budget_hint_vnd = state["budget_hint"]
                touched.add("budget_hint")
                budget_explicit = True
            # Revalidate model output before saving. A hint never becomes a confirmed budget.
            draft = DraftProfile.model_validate(draft.model_dump())
            evidence = f"chat:r{session['draft_revision'] + 1}"
            for field in touched:
                draft.field_status[field] = "inferred"
                draft.evidence_ref[field] = evidence
            state["toolbox"].call("needs", "update_draft", self.repo.update_draft,
                                  session["id"], draft, session["draft_revision"])
            questions = self._questions(session["id"], has_changes=bool(touched))
            if needs_budget_baseline:
                # Không có mức cũ để nới/giảm: hỏi rõ, không đoán (AG-02).
                questions = ["Mình chưa nắm mức tổng tháng hiện tại của bạn; cho mình biết mức muốn áp "
                             "(ví dụ “tổng tháng 4,5 triệu”) rồi mình nới/giảm theo."]
            # AG-11: tối đa 1 câu làm rõ/lượt; tự chấp nhận khi p_max đủ cao thì
            # nói rõ giả định thay vì hỏi.
            clarification = None
            if not needs_budget_baseline:
                payload = self._clarification_payload(session["id"])
                if payload and payload.get("assumed"):
                    questions.append(f"Mình đang hiểu: {payload['assumed']} — sai thì bấm sửa.")
                    questions = questions[-2:]
                elif payload:
                    # Chip làm rõ render TRÊN ĐẦU câu trả lời ở FE; câu hỏi thường
                    # vẫn giữ nguyên bên dưới (không thay thế).
                    clarification = payload
            response = {"intent": "find_room", "status": "needs_clarification",
                        "interpreter_mode": self.interpreter.mode, "questions": questions,
                        "clarification": clarification,
                        "budget_explicit": budget_explicit or None}
            # UX-02: đủ dữ liệu thì xác nhận + xếp hạng NGAY trong lượt này (không chờ
            # frontend); còn câu hỏi làm rõ đang chờ thì không tự chạy.
            if not needs_budget_baseline and clarification is None:
                previous_profile_json = self.repo.session(session["id"])["profile_json"]
                auto = self._auto_confirm(
                    session["id"], state["actor"],
                    self._draft(session["id"]).budget_hint_vnd if budget_explicit else None)
                if auto is not None:
                    confirmed = self._confirmed_profile(session["id"])
                    scope = (no_match_scope(self, session["id"], confirmed, previous_profile_json,
                                            state["text"])
                             if auto["status"] != "published" else None)
                    response.update(status=auto["status"], questions=None,
                                    message=confirm_template(confirm_data(auto, confirmed, scope)))
            return {"response": response,
                    "provenance": stamp("interpreter", "interview", interpreter_mode=self.interpreter.mode,
                                        **state["toolbox"].summary("needs"))}

        def simulate_finance(state: ChatState):
            """Loan what-if node (AG-02): toàn logic nằm ở _finance_simulation để
            tool simulate_loan của agent tài chính dùng lại đúng một bản."""
            payload = self._finance_simulation(state["session_id"], state["actor"],
                                               state["text"], state["toolbox"])
            return {"response": {"intent": "simulate_finance", **payload},
                    "provenance": stamp("deterministic-engine", "finance",
                                        **state["toolbox"].summary("finance"))}

        def finance(state: ChatState):
            require("chat:message", state["actor"])
            if state.get("intent") == "simulate_finance":
                return simulate_finance(state)
            if state.get("cost_input") is None:
                return {"response": {"intent": "calculate_cost", "status": "needs_clarification",
                        "questions": ["Cần bảng giá/phí, tiền cọc, số tháng trả trước và kịch bản sử dụng để tính chi phí."]},
                        "provenance": stamp("deterministic-engine", "finance", **state["toolbox"].summary("finance"))}
            request = CostRequest.model_validate(state["cost_input"])
            tool = "assess_affordability" if request.affordability else "calculate_cost"
            cost = state["toolbox"].call("finance", tool, estimate_cost, request)
            return {"response": {"intent": "calculate_cost", "status": "cost_estimate",
                                 "cost": cost.model_dump(mode="json")},
                    "provenance": stamp("deterministic-engine", "finance", **state["toolbox"].summary("finance"))}

        def support(state: ChatState):
            session = self.repo.session(state["session_id"])
            # Handoff is a deterministic preparation on the assigned session; it
            # never claims a manager is connected and never contacts anyone.
            require("support:handoff", state["actor"], Resource.for_session(session))
            ticket = state["toolbox"].call("support", "request_support", self.repo.request_support, session)
            return {"response": {"intent": "human_support", "status": "support_requested",
                    "ticket_id": ticket["id"],
                    "message": "Đã lưu yêu cầu hỗ trợ, đang chờ quản trị viên tiếp nhận. Muốn hỏi chủ nhà về một "
                               "phòng, bấm “Chat với chủ nhà” ở phòng đó để chuyển kèm ngữ cảnh."},
                    "provenance": stamp("deterministic-engine", "support", **state["toolbox"].summary("support"))}

        def handover(state: ChatState):
            """AG-09: handover sang chủ nhà của một căn trong kết quả hiện tại.
            Ngữ cảnh chuyển kèm chỉ gồm band tài chính, không bao giờ thu nhập;
            không rõ căn → hỏi lại kèm danh sách căn đang hiển thị."""
            session = self.repo.session(state["session_id"])
            require("support:handoff", state["actor"], Resource.for_session(session))
            visible = self.results(state["session_id"], state["actor"])["results"]
            room_id = resolve_room_reference(state["text"], visible)
            if room_id is None:
                if mention_room_id(state["text"]):
                    raise DomainError("not_visible", "Chỉ mở hội thoại cho căn trong kết quả hiện tại.", 403)
                options = [f"Căn {index + 1}: {item['title'].split('. ')[0]} ({item['room_id']})"
                           for index, item in enumerate(visible[:5])]
                return {"response": {"intent": "landlord_handover", "status": "needs_clarification",
                                     "questions": (["Bạn muốn chat với chủ nhà của căn nào?"] + options) or None},
                        "provenance": stamp("deterministic-engine", "handover",
                                            outcome="missing_room_reference")}
            conversation = state["toolbox"].call("support", "open_conversation", self.start_conversation,
                                                 state["actor"], room_id, state["session_id"])
            return {"response": {"intent": "landlord_handover", "status": "handover",
                                 "conversation_id": conversation["id"],
                                 "message": f"Đã mở hội thoại với chủ nhà căn {room_id}; "
                                            "ngữ cảnh đã được chuyển kèm (chỉ băng tài chính, không thu nhập)."},
                    "provenance": stamp("deterministic-engine", "handover", room_id=room_id)}

        def handbook_node(state: ChatState):
            # Retrieval only: platform entries and, when a listing is named, that landlord's house rules.
            visible = self.results(state["session_id"], state["actor"])["results"]
            room_id = resolve_room_reference(state["text"], visible)
            room = next((room for room in self.catalog.rooms() if room.id == room_id), None) if room_id else None
            found = state["toolbox"].call("handbook", "search_handbook", handbook.answer, state["text"],
                                          room.house_rules if room else None)
            return {"response": {"intent": "handbook", "status": "handbook_answer",
                                 "answers": found["answers"], "house_rules": found["house_rules"],
                                 "disclaimer": found["disclaimer"],
                                 "message": None if found["found"] else
                                 "Chưa tìm thấy mục phù hợp trong cẩm nang; bạn có thể hỏi chủ nhà qua live chat."},
                    "provenance": stamp("deterministic-engine", "handbook", **state["toolbox"].summary("handbook"))}

        graph = StateGraph(ChatState)
        graph.add_node("route", route)
        graph.add_node("handbook", handbook_node)
        graph.add_node("interview", interview)
        graph.add_node("finance", finance)
        graph.add_node("support", support)
        graph.add_node("handover", handover)
        graph.add_edge(START, "route")
        graph.add_conditional_edges("route", lambda state: state["intent"],
            {"find_room": "interview", "unknown": "interview", "calculate_cost": "finance",
             "simulate_finance": "finance", "human_support": "support",
             "landlord_handover": "handover", "handbook": "handbook"})
        for node in ("interview", "finance", "support", "handover", "handbook"):
            graph.add_edge(node, END)
        # Raw chat history is not checkpointed in this scaffold.
        return graph.compile()

    def _build_recommendation_graph(self):
        def rank(state: RecommendationState):
            with self.repo.guard():
                return rank_current(state)

        def rank_current(state: RecommendationState):
            run = self.repo.run(state["run_id"])
            if not self._fresh(run):
                return {"items": [], "diagnostics": {"rejected": {}, "verification": {}}}
            profile = Profile.model_validate_json(run["profile_json"])
            toolbox = ToolBox()
            # D-12: hoàn lại top_limit — run giữ 5 căn xếp đầu, tổng số khớp nằm ở
            # diagnostics["total_matches"] để nói thật.
            items, diagnostics = self._match_with_fallback(
                profile, lambda *args: toolbox.call("ranking", "match_catalog", self.catalog.match, *args))
            diagnostics["agent"] = toolbox.summary("ranking")
            diagnostics["catalog_version"] = run["catalog_version"]
            diagnostics["requested_method"] = self.matching_method
            # Diagnostics bound for the ledger/checkpoint never carry chat PII.
            return {"items": [item.model_dump(mode="json") for item in items],
                    "diagnostics": redact_tree(diagnostics)}

        def save_draft(state: RecommendationState):
            with self.repo.guard():
                run = self.repo.run(state["run_id"])
                if self._fresh(run):
                    self.repo.set_draft(run["id"], state["items"], state["diagnostics"])
            return {}

        def publish(state: RecommendationState):
            # Quyết định 05/11/2026: kết quả tới khách ngay khi xếp hạng xong.
            # Quyết định 19/11/2026: bỏ khách tiềm năng — publish không báo gì cho chủ nhà;
            # chủ nhà biết có khách khi người thuê nhắn tin hoặc đặt lịch xem.
            with self.repo.guard():
                run = self.repo.run(state["run_id"])
                if not self._fresh(run) or run["status"] != "published":
                    return {}
                self.repo.mark_published(run["id"])
                session = self.repo.session(run["session_id"])
                notifications.notify(self.repo, session["owner_id"], "rooms_ready",
                                     "Danh sách phòng phù hợp đã sẵn sàng",
                                     f"{len(run['items'])} căn khớp nhu cầu đã hiện trong trợ lý AI của bạn.",
                                     f"run:{run['id']}:ready", "/tro-ly-ai")
            return {}

        graph = StateGraph(RecommendationState)
        graph.add_node("rank", rank)
        graph.add_node("save_draft", save_draft)
        graph.add_node("publish", publish)
        graph.add_edge(START, "rank")
        graph.add_edge("rank", "save_draft")
        graph.add_edge("save_draft", "publish")
        graph.add_edge("publish", END)
        return graph.compile(checkpointer=self.checkpointer)
