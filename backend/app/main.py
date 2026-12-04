from contextlib import asynccontextmanager
from datetime import datetime, timezone
import os
import json
import logging
import threading
import time
from typing import Annotated, Callable, Literal
from uuid import uuid4

from fastapi import Depends, FastAPI, Query, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from fastapi.middleware.cors import CORSMiddleware
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException
from pydantic import Field

from .cost_metrics import estimate_cost_vnd, load_prices
from .costs import estimate_cost
from .locations import AREA_ALIASES, CITY_ALIASES
from .listings import ListingQuery
from .models import (Actor, CatalogStatus, ConfirmRequest, CostRequest, CostResult, DeviceDestinationRequest,
                     DomainError, DraftPatch, LandlordRejectRequest, MediaOrderRequest, MeResult, MembershipGrant,
                     Model, OrganizationCreate, ProfilePatch, PromotionInput, RegisterRequest,
                     RouteConsentRequest, RoomInput, RoomUpdate, SimulationRequest, VerifyRequest,
                     PasswordResetRequest, PasswordResetConfirm)
from . import media, memory, organizations, pms
from .auth import (SEED_PASSWORD, SEED_USERS, DevDeliveryStub, SeedAuth, account_profile,
                   confirm_password_reset, landlord_status, list_sessions, normalize_phone,
                   register_account, request_password_reset, revoke_session, update_account_profile,
                   verify_account)
from .service import HomeMatchService
from .migrations import SCHEMA_VERSION, schema_version
from .schemas import (CatalogResult, ChatHistoryResult, ChatTranscriptResult, CompareResult, DraftResult, ErrorResult, HealthResult,
                      ForgetResult, ListingSearchResult, LocationsResult, LoginResult, MediaResult, MemoryResult,
                      LogoutResult, MembershipResult, MessageResult, MetricsResult,
                      OrganizationResult, PasswordResetConfirmResult, PasswordResetRequestResult,
                      ProfileResult, PromotionResult, ReadyResult, RegisterResult,
                      ResultsResult, RoomResult, RouteConsentResult, RouteResult, SessionEntry, SessionRevokeResult,
                      SessionResult, SessionRoutesResult, SimulationResult, SupportResult, SupportUpdate,
                      VerifyResult, ViewingResult)

logger = logging.getLogger("homematch.api")

# Demo credentials, deliberately published for localhost Swagger walkthroughs.
# Explicit localhost demonstration mode; normal mode uses seeded opaque-token auth.
DEMO_TOKENS = {
    "demo-renter": Actor(id="renter", role="renter"),
    "demo-owner1": Actor(id="owner1", role="owner"),
    "demo-owner2": Actor(id="owner2", role="owner"),
    "demo-admin": Actor(id="admin", role="admin"),
}
bearer = HTTPBearer(auto_error=False)


def require_delivery_available(request: Request):
    """Verification delivery is a dev stub; in public mode it must not pretend."""
    if getattr(request.app.state, "public", False):
        raise DomainError("delivery_unavailable",
                          "Chưa tích hợp nhà cung cấp email; tính năng xác minh đang tắt.", 503)


class LoginRequest(Model):
    username: str = Field(min_length=1, max_length=100)
    password: str = Field(min_length=1, max_length=200)


class DemoLoginRequest(Model):
    username: str = Field(min_length=1, max_length=100)


class WorkspaceContext(Model):
    """WS-01: ngữ cảnh workspace FE gửi kèm mỗi lượt chat — căn đang chọn, ≤30
    căn đang hiển thị, ≤4 căn đang chú ý. Chỉ để agent tham chiếu 'căn này'."""
    view: str | None = Field(default=None, max_length=20)
    selected_room_id: str | None = Field(default=None, max_length=100)
    visible_room_ids: list[str] = Field(default_factory=list, max_length=30)
    focus_room_ids: list[str] = Field(default_factory=list, max_length=4)


class MessageRequest(Model):
    text: str = Field(min_length=1, max_length=2000)
    turn_id: str | None = Field(default=None, min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    cost_input: CostRequest | None = None
    workspace: WorkspaceContext | None = None


class CompareRequest(Model):
    room_ids: list[str] = Field(min_length=2, max_length=3)


class ViewingRequest(Model):
    room_id: str
    requested_at: datetime
    idempotency_key: str = Field(min_length=1, max_length=100)
    mode: Literal["offline", "online"] = "offline"
    # Liên hệ là tùy chọn ở đường phiên (service keyword); route
    # đặt lịch từ tin đăng mới bắt buộc contact + consent.
    contact_name: str | None = Field(default=None, min_length=2, max_length=80)
    contact_phone: str | None = Field(default=None, min_length=8, max_length=20)
    contact_consent: bool = False
    time_slot: Literal["morning", "afternoon", "evening"] | None = None
    note: str | None = Field(default=None, max_length=500)


class ListingCompareRequest(Model):
    room_ids: list[str] = Field(min_length=2, max_length=3)
    people: int = Field(default=1, ge=1, le=20)
    budget: int | None = Field(default=None, ge=0)
    preferences: list[str] = Field(default_factory=list, max_length=9)


class ListingViewingRequest(Model):
    requested_at: datetime
    idempotency_key: str = Field(min_length=1, max_length=100)
    mode: Literal["offline", "online"] = "offline"
    # Đặt lịch bắt buộc để lại liên hệ và đồng ý chia sẻ
    # (route bắt buộc; tầng service vẫn cho phép lời gọi cũ không có contact).
    contact_name: str | None = Field(default=None, min_length=2, max_length=80)
    contact_phone: str | None = Field(default=None, min_length=8, max_length=20)
    contact_consent: bool = False
    time_slot: Literal["morning", "afternoon", "evening"] | None = None
    note: str | None = Field(default=None, max_length=500)


class ViewingActionRequest(Model):
    action: Literal["cancel", "accept", "choose_time", "propose", "confirm",
                    "decline", "complete", "no_show"]
    reason: str | None = Field(default=None, max_length=300)
    proposed_at: datetime | None = None
    time_slot: Literal["morning", "afternoon", "evening"] | None = None
    # choose_time — khách chọn giờ mới thay giờ đề xuất.
    requested_at: datetime | None = None


class ViewingFeedbackRequest(Model):
    rating: int = Field(ge=1, le=5, strict=True)
    note: str | None = Field(default=None, max_length=500)


class ListingReportRequest(Model):
    reason: Literal["scam_suspect", "already_rented", "wrong_info", "duplicate",
                    "contact_missing", "other"]
    note: str | None = Field(default=None, max_length=500)


class ListingReportDecision(Model):
    decision: Literal["confirmed", "dismissed"]


class MarketingRequest(Model):
    channel: Literal["facebook", "zalo", "forum"]


class AssistantQuestion(Model):
    question: str = Field(min_length=1, max_length=1000)


class AgentHistoryItem(Model):
    role: Literal["user", "assistant"]
    text: str = Field(max_length=2000)


class LandlordAgentInput(Model):
    message: str = Field(min_length=1, max_length=1000)
    # Lịch sử gần nhất do trình duyệt giữ; máy chủ không lưu hội thoại chủ nhà.
    history: list[AgentHistoryItem] = Field(default_factory=list, max_length=8)


class LeaseAcceptance(Model):
    expected_version: int = Field(ge=1)


class ConversationStart(Model):
    room_id: str = Field(min_length=1, max_length=100)
    session_id: str | None = Field(default=None, max_length=100)


class ConversationMessage(Model):
    body: str = Field(min_length=1, max_length=2000)


class HandbookQuestion(Model):
    question: str = Field(min_length=1, max_length=1000)
    room_id: str | None = Field(default=None, max_length=100)


class ViewingResponse(Model):
    status: Literal["confirmed", "declined"]


def create_app(service_factory: Callable[[], HomeMatchService] | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.auth_mode = os.getenv("HOMEMATCH_AUTH_MODE", "seed")
        if app.state.auth_mode not in {"seed", "demo"}:
            raise ValueError("HOMEMATCH_AUTH_MODE must be seed or demo")
        public_value = os.getenv("HOMEMATCH_PUBLIC", "false").lower()
        if public_value not in {"true", "false"}:
            raise ValueError("HOMEMATCH_PUBLIC must be true or false")
        public = public_value == "true"
        storage = os.getenv("HOMEMATCH_DATABASE_URL") or os.getenv("HOMEMATCH_DB_PATH", ".local/homematch.sqlite")
        if public:
            configured = all(len(os.getenv("HOMEMATCH_PASSWORD_" + username.upper().replace("-", "_"), "")) >= 16
                             and os.getenv("HOMEMATCH_PASSWORD_" + username.upper().replace("-", "_")) != SEED_PASSWORD
                             for username, _ in SEED_USERS)
            if app.state.auth_mode != "seed" or not storage.startswith(("postgresql://", "postgres://")) or not configured:
                raise ValueError("Public mode requires PostgreSQL, seed auth and explicit seed credentials")
            if "*" in os.getenv("HOMEMATCH_CORS_ORIGINS", ""):
                raise ValueError("Public mode requires explicit CORS origins")
        ttl = int(os.getenv("HOMEMATCH_TOKEN_TTL_SECONDS", "3600"))
        if not 60 <= ttl <= 86400:
            raise ValueError("Token TTL must be between 60 and 86400 seconds")
        app.state.service = (service_factory or (lambda: HomeMatchService(
            storage)))()
        try:
            app.state.public = public
            app.state.delivery = DevDeliveryStub()
            app.state.auth = SeedAuth(app.state.service.repo, app.state.service.lock,
                                      ttl, public=public)
            # Automation engine: reminders, lead re-engagement, retention purge. 0 disables the thread.
            interval = int(os.getenv("HOMEMATCH_JOBS_INTERVAL_SECONDS", "300"))
            stop = threading.Event()
            worker = None
            if interval > 0:
                def loop():
                    while not stop.wait(interval):
                        try:
                            app.state.service.run_jobs()
                        except Exception:
                            logger.exception("automation_jobs_failed")
                worker = threading.Thread(target=loop, name="homematch-jobs", daemon=True)
                worker.start()
            yield
        finally:
            if "stop" in locals():
                stop.set()
                if worker is not None:
                    worker.join(timeout=5)
            app.state.service.close()

    errors = {status: {"model": ErrorResult} for status in (401, 403, 404, 405, 409, 422, 500, 503)}
    app = FastAPI(title="HomeMatch phòng trọ – MVP prototype", version="0.4.0", lifespan=lifespan,
                  responses=errors)
    origins = os.getenv("HOMEMATCH_CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    app.add_middleware(CORSMiddleware, allow_origins=origins,
                       allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
                       allow_headers=["Authorization", "Content-Type"], expose_headers=["X-Request-ID"])

    local_peers = {"127.0.0.1", "::1"}
    if service_factory is not None:
        local_peers.add("testclient")  # In-process fixtures, never trusted from HTTP headers.

    def local_request(request: Request) -> bool:
        peer = request.client.host if request.client else None
        return peer in local_peers and request.url.hostname in {"127.0.0.1", "localhost", "testserver"}

    def demo_login_allowed(request: Request) -> bool:
        return (getattr(app.state, "auth_mode", None) == "seed" and not getattr(app.state, "public", False)
                and local_request(request))

    @app.middleware("http")
    async def request_metadata(request: Request, call_next):
        request.state.request_id = str(uuid4())
        start = time.monotonic()
        if getattr(app.state, "auth_mode", None) == "demo" and not local_request(request):
            response = JSONResponse(status_code=403, content={"error": {"code": "demo_local_only", "message": "Demo token chỉ dùng localhost."},
                "request_id": request.state.request_id})
        else:
            try:
                response = await call_next(request)
            except Exception:
                response = await unexpected_error(request, None)
        elapsed = time.monotonic() - start
        response.headers["X-Request-ID"] = request.state.request_id
        response.headers["Server-Timing"] = f"app;dur={elapsed * 1000:.1f}"
        route = getattr(request.scope.get("route"), "path", "<unmatched>")
        method = request.method if request.method in {"GET", "POST", "PATCH", "PUT", "DELETE", "HEAD", "OPTIONS"} else "OTHER"
        if hasattr(app.state, "service"):
            app.state.service.metrics.request(method, route, response.status_code, elapsed)
        logger.info("request_id=%s method=%s route=%s status=%d duration_ms=%.1f",
                    request.state.request_id, method, route, response.status_code, elapsed * 1000)
        return response

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        return JSONResponse(status_code=exc.http_status, content={"error": {"code": exc.code, "message": str(exc)},
                            "request_id": getattr(request.state, "request_id", None)},
                            headers={"WWW-Authenticate": "Bearer"} if exc.http_status == 401 else None)

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        code, message = {404: ("not_found", "Không tìm thấy tài nguyên."),
                         405: ("method_not_allowed", "Phương thức không được hỗ trợ.")}.get(
                             exc.status_code, ("http_error", "Không thể hoàn tất yêu cầu."))
        return JSONResponse(status_code=exc.status_code, headers=exc.headers,
                            content={"error": {"code": code, "message": message},
                                     "request_id": request.state.request_id})

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        return JSONResponse(status_code=422, content={"error": {"code": "invalid_request", "message": "Dữ liệu đầu vào chưa hợp lệ.",
            "fields": [{"loc": list(item["loc"]), "type": item["type"]} for item in exc.errors()]},
            "request_id": getattr(request.state, "request_id", None)})

    @app.exception_handler(Exception)
    async def unexpected_error(request: Request, exc: Exception):
        logger.exception("unexpected_error_on_%s", request.url.path)
        return JSONResponse(status_code=500, content={"error": {"code": "internal_error", "message": "Không thể hoàn tất yêu cầu."},
            "request_id": getattr(request.state, "request_id", None)})

    def current_actor(request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]) -> Actor:
        if credentials is None:
            raise DomainError("unauthorized", "Cần đăng nhập để thực hiện thao tác này.", 401)
        if request.app.state.auth_mode == "demo":
            actor = DEMO_TOKENS.get(credentials.credentials)
            if actor is None:
                raise DomainError("unauthorized", "Token demo không hợp lệ.", 401)
            return actor
        return request.app.state.auth.actor(credentials.credentials)

    def service(request: Request) -> HomeMatchService:
        return request.app.state.service

    def optional_actor(request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]
                       ) -> Actor | None:
        # Public pages work anonymously; a valid token only attributes the view to the renter.
        if credentials is None:
            return None
        try:
            return current_actor(request, credentials)
        except DomainError:
            return None

    ActorDep = Annotated[Actor, Depends(current_actor)]
    OptionalActorDep = Annotated[Actor | None, Depends(optional_actor)]
    ServiceDep = Annotated[HomeMatchService, Depends(service)]

    @app.get("/health", response_model=HealthResult)
    def health(request: Request):
        try:
            with app.state.service.lock:
                app.state.service.repo.db.execute("SELECT 1").fetchone()
        except Exception:
            raise DomainError("storage_unavailable", "Kho dữ liệu tạm thời không khả dụng.", 503) from None
        return {"status": "ok", "prototype": True, "storage": "postgresql" if app.state.service.repo.db.postgres else "sqlite",
                "auth_mode": app.state.auth_mode, "matching_method": app.state.service.matching_method, "workers": 1,
                "public": bool(getattr(app.state, "public", False)), "demo_login": demo_login_allowed(request)}

    @app.get("/ready", response_model=ReadyResult)
    def ready():
        agent = app.state.service
        try:
            with agent.lock:
                if schema_version(agent.repo.db) != SCHEMA_VERSION or not agent.catalog.version:
                    raise ValueError("Schema or catalog is not ready")
                agent.checkpoint_probe()
        except Exception:
            raise DomainError("not_ready", "Backend chưa sẵn sàng; cần kiểm tra dữ liệu và checkpoint.", 503) from None
        return {"status": "ready", "storage": "postgresql" if agent.repo.db.postgres else "sqlite",
                "schema_version": SCHEMA_VERSION, "checks": {"ledger": "ok", "catalog": "ok", "checkpoints": "ok"}}

    @app.get("/admin/metrics", response_model=MetricsResult)
    def metrics(actor: ActorDep, agent: ServiceDep):
        agent._role(actor, "admin")
        snapshot = agent.metrics.snapshot()
        # No price file configured -> cost stays null; never an unlabelled guess.
        prices = load_prices(os.getenv("HOMEMATCH_PROVIDER_PRICES_PATH"))
        snapshot["cost"] = estimate_cost_vnd(snapshot["provider_usage"], prices) if prices is not None else None
        return snapshot

    @app.post("/auth/login", response_model=LoginResult)
    def login(body: LoginRequest):
        return app.state.auth.login(body.username, body.password)

    @app.post("/auth/demo-login", response_model=LoginResult)
    def demo_login(body: DemoLoginRequest, request: Request):
        # Nút "Trải nghiệm nhanh": vào tài khoản dùng thử không cần mật khẩu, nên
        # frontend không phải giữ mật khẩu nào. Chỉ seed, không public, gọi từ
        # chính máy chạy API; ngoài điều kiện đó route coi như không tồn tại.
        if not demo_login_allowed(request):
            raise HTTPException(status_code=404)
        return app.state.auth.demo_login(body.username)

    @app.get("/auth/me", response_model=MeResult)
    def me(actor: ActorDep, agent: ServiceDep):
        return MeResult(id=actor.id, role=actor.role,
                        landlord_status=landlord_status(agent.repo, actor.id, actor.role))

    @app.post("/auth/logout", response_model=LogoutResult)
    def logout(actor: ActorDep, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
        if credentials is not None:
            app.state.auth.logout(credentials.credentials)
        return {"status": "logged_out"}

    @app.post("/sessions", status_code=201, response_model=SessionResult)
    def create_session(actor: ActorDep, agent: ServiceDep):
        return agent.create_session(actor)

    @app.get("/sessions", response_model=ChatHistoryResult)
    def chat_history(actor: ActorDep, agent: ServiceDep, limit: Annotated[int, Query(ge=1, le=100)] = 30):
        return agent.chat_history(actor, limit)

    @app.get("/sessions/{session_id}/transcript", response_model=ChatTranscriptResult)
    def chat_transcript(session_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.chat_transcript(actor, session_id)

    @app.get("/sessions/{session_id}", response_model=SessionResult)
    def get_session(session_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.session(session_id, actor)

    @app.patch("/sessions/{session_id}/draft", response_model=DraftResult)
    def patch_draft(session_id: str, body: DraftPatch, actor: ActorDep, agent: ServiceDep):
        return agent.patch_draft(session_id, actor, body)

    @app.put("/sessions/{session_id}/destination/device", response_model=DraftResult)
    def set_device_destination(session_id: str, body: DeviceDestinationRequest,
                               actor: ActorDep, agent: ServiceDep):
        """đặt điểm neo từ vị trí hiện tại của thiết bị. Server làm tròn
        3 chữ số, kiểm độ chính xác/vùng phục vụ, ghi đồng ý chỉ đường rồi chạy
        đúng đường chip làm rõ (tự xác nhận và xếp hạng trong cùng yêu cầu)."""
        return agent.set_device_destination(session_id, actor, body.latitude, body.longitude,
                                            body.accuracy_m, body.allow_routing,
                                            body.expected_draft_revision)

    @app.put("/sessions/{session_id}/route-consent", response_model=RouteConsentResult)
    def set_route_consent(session_id: str, body: RouteConsentRequest,
                          actor: ActorDep, agent: ServiceDep):
        """đổi đồng ý gửi tọa độ điểm neo (đã làm tròn) ra dịch vụ chỉ
        đường ngoài; không đổi nháp/hồ sơ, không chạy lại tìm kiếm."""
        return agent.set_route_consent(session_id, actor, body.allow)

    @app.post("/sessions/{session_id}/messages", response_model=MessageResult, response_model_exclude_unset=True)
    def message(session_id: str, body: MessageRequest, actor: ActorDep, agent: ServiceDep):
        return agent.message(session_id, actor, body.text, body.cost_input,
                             turn_id=body.turn_id,
                             workspace=body.workspace.model_dump() if body.workspace else None)

    @app.post("/sessions/{session_id}/messages/stream", responses={200: {"content": {
        "application/x-ndjson": {"schema": {"type": "string",
                                            "description": "NDJSON: step* rồi done|error"}}}}})
    def message_stream(session_id: str, body: MessageRequest, actor: ActorDep, agent: ServiceDep):
        """WS-02 + HN-10: stream NDJSON các bước xử lý — {"type":"step",…} phát
        ngay khi chạy; sau bước tool, câu trả lời stream từng đoạn chữ
        {"type":"delta","text":…}, vi phạm hậu kiểm thì {"type":"replace","text":…};
        dòng cuối {"type":"done","data":<MessageResult>} (hoặc {"type":"error"}).
        Timeout lượt 60 s ở phía đọc; client thử lại tối đa 2 lần khi đứt."""
        import queue as _queue

        def generate():
            events: _queue.Queue = _queue.Queue()

            def worker():
                try:
                    def _emit(event):
                        # HN-10: sự kiện delta/replace (stream câu trả lời) giữ
                        # nguyên type riêng; các sự kiện còn lại là step.
                        kind = event.get("type") if event.get("type") in {"delta", "replace"} else "step"
                        events.put((kind, event))

                    result = agent.message(session_id, actor, body.text, body.cost_input,
                                           turn_id=body.turn_id,
                                           emit=_emit,
                                           workspace=body.workspace.model_dump() if body.workspace else None)
                    events.put(("done", result))
                except DomainError as error:
                    events.put(("error", {"code": error.code, "message": str(error)}))
                except Exception:
                    logger.exception("message_stream_failed")
                    events.put(("error", {"code": "internal_error",
                                          "message": "Không thể hoàn tất yêu cầu."}))

            threading.Thread(target=worker, name="homematch-turn", daemon=True).start()
            while True:
                try:
                    kind, payload = events.get(timeout=60)
                except _queue.Empty:
                    yield json.dumps({"type": "error", "error": {
                        "code": "turn_timeout", "message": "Lượt xử lý quá 60 giây; hãy thử lại."}},
                        ensure_ascii=False) + "\n"
                    break
                if kind in {"delta", "replace"}:
                    # HN-10: {"type":"delta","text":…} và {"type":"replace","text":…}.
                    line = json.dumps({"type": kind, "text": payload.get("text", "")},
                                      ensure_ascii=False) + "\n"
                else:
                    key = "data" if kind == "done" else "step" if kind == "step" else "error"
                    line = json.dumps({"type": kind, key: payload},
                                      ensure_ascii=False) + "\n"
                yield line
                if kind in {"done", "error"}:
                    break

        return StreamingResponse(generate(), media_type="application/x-ndjson")

    @app.post("/sessions/{session_id}/confirm", response_model=ResultsResult, response_model_exclude_unset=True)
    def confirm(session_id: str, body: ConfirmRequest, actor: ActorDep, agent: ServiceDep):
        return agent.confirm(session_id, actor, body.profile, body.expected_draft_revision)

    @app.get("/sessions/{session_id}/results", response_model=ResultsResult, response_model_exclude_unset=True)
    def results(session_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.results(session_id, actor)

    @app.post("/sessions/{session_id}/rerun", response_model=ResultsResult, response_model_exclude_unset=True)
    def rerun(session_id: str, actor: ActorDep, agent: ServiceDep):
        """Chạy lại vòng tìm của phiên khi run hiện tại lỗi/gián đoạn (AG-00)."""
        return agent.rerun(session_id, actor)

    @app.post("/sessions/{session_id}/compare", response_model=CompareResult)
    def compare(session_id: str, body: CompareRequest, actor: ActorDep, agent: ServiceDep):
        return agent.compare(session_id, actor, body.room_ids)

    @app.get("/sessions/{session_id}/rooms/{room_id}/route", response_model=RouteResult)
    def room_route(session_id: str, room_id: str, actor: ActorDep, agent: ServiceDep,
                   travel: Literal["ride", "walk"] = "ride"):
        """MP-01: đường đi từ một căn trong kết quả tới điểm neo của hồ sơ đã xác nhận."""
        return agent.room_route(session_id, actor, room_id, travel)

    @app.get("/sessions/{session_id}/routes", response_model=SessionRoutesResult)
    def session_routes(session_id: str, actor: ActorDep, agent: ServiceDep,
                       travel: Literal["ride", "walk"] = "ride"):
        """quãng đường/thời gian từ mọi căn trong kết quả tới điểm neo,
        bằng một lần gọi ma trận tới nguồn chỉ đường (không trả đường vẽ)."""
        return agent.session_routes(session_id, actor, travel)

    @app.post("/costs/estimate", response_model=CostResult)
    def cost(body: CostRequest, actor: ActorDep):
        return estimate_cost(body)

    @app.get("/locations", response_model=LocationsResult)
    def locations():
        return {"cities": [{"name": city, "aliases": list(CITY_ALIASES[city]),
                            "areas": [{"name": area, "aliases": list(aliases)}
                                      for area, aliases in AREA_ALIASES[city].items()]}
                           for city in CITY_ALIASES]}

    # --- Tenant portal: public filter search, listing detail/compare, direct viewing, handbook ---

    @app.get("/listings", response_model=ListingSearchResult)
    def search_listings(agent: ServiceDep, query: Annotated[ListingQuery, Query()]):
        return agent.search_listings(query)

    @app.get("/listings/{room_id}", response_model=dict)
    def listing_detail(room_id: str, agent: ServiceDep, actor: OptionalActorDep, people: int = 1):
        if not 1 <= people <= 20:
            raise DomainError("invalid_request", "Số người từ 1 đến 20.", 422)
        return agent.listing(room_id, actor, people)

    @app.post("/listings/compare", response_model=dict)
    def compare_listings(body: ListingCompareRequest, agent: ServiceDep):
        return agent.compare_listings(body.room_ids, body.people, body.budget, body.preferences)

    @app.post("/listings/{room_id}/viewings", status_code=201, response_model=ViewingResult)
    def listing_viewing(room_id: str, body: ListingViewingRequest, actor: ActorDep, agent: ServiceDep):
        # Route BẮT BUỘC contact_name, contact_phone (chuẩn
        # hóa qua normalize_phone) và contact_consent=true.
        if not body.contact_name or not body.contact_phone:
            raise DomainError("contact_required", "Cần điền họ tên và số điện thoại để đặt lịch.", 422)
        if body.contact_consent is not True:
            raise DomainError("consent_required", "Cần đồng ý chia sẻ liên hệ để đặt lịch.", 422)
        phone = normalize_phone(body.contact_phone)
        contact = {"contact_name": body.contact_name.strip(), "contact_phone": phone,
                   "contact_consent_at": datetime.now(timezone.utc).isoformat()}
        result = agent.request_listing_viewing(actor, room_id, body.requested_at, body.idempotency_key,
                                               body.mode, contact=contact, time_slot=body.time_slot,
                                               note=body.note)
        return JSONResponse(status_code=201, content=json.loads(json.dumps(result, ensure_ascii=False, default=str)))

    # --- Danh sách cá nhân người thuê: căn đã lưu / căn đã xem (trang cá nhân) ---

    @app.get("/rooms/saved", response_model=list[dict])
    def saved_rooms(actor: ActorDep, agent: ServiceDep):
        return agent.saved_rooms(actor)

    @app.put("/rooms/{room_id}/save", response_model=dict)
    def save_room(room_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.set_room_saved(actor, room_id, True)

    @app.delete("/rooms/{room_id}/save", response_model=dict)
    def unsave_room(room_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.set_room_saved(actor, room_id, False)

    @app.get("/rooms/viewed", response_model=list[dict])
    def viewed_rooms(actor: ActorDep, agent: ServiceDep):
        return agent.viewed_rooms(actor)

    # --- BE-06: media files (public listing photos need no token) ---

    @app.get("/media/{media_id}", response_class=FileResponse)
    def get_media(media_id: str, agent: ServiceDep, actor: OptionalActorDep):
        record, cache = agent.media_file(media_id, actor)
        path = media.file_path(record)
        if not path.exists():
            raise DomainError("not_found", "Không tìm thấy tệp ảnh.", 404)
        return FileResponse(path, media_type=record["content_type"], headers={
            "Cache-Control": "public, max-age=300" if cache == "public" else "private, max-age=300"})

    @app.get("/handbook", response_model=list[dict])
    def handbook_entries():
        from .handbook import entries
        return entries()

    @app.post("/handbook/ask", response_model=dict)
    def handbook_ask(body: HandbookQuestion, agent: ServiceDep):
        return agent.handbook_answer(body.question, body.room_id)

    @app.post("/sessions/{session_id}/simulate", response_model=SimulationResult)
    def simulate(session_id: str, body: SimulationRequest, actor: ActorDep, agent: ServiceDep):
        return agent.simulate(session_id, actor, body)

    # --- Landlord portal: own listings, viewings, PMS (bỏ duyệt gợi ý 05/11/2026) ---

    @app.get("/landlord/rooms", response_model=CatalogResult)
    def rooms(actor: ActorDep, agent: ServiceDep):
        return agent.rooms(actor)

    @app.post("/landlord/rooms", status_code=201, response_model=RoomResult)
    def create_room(body: RoomInput, actor: ActorDep, agent: ServiceDep):
        return agent.create_room(actor, body)

    @app.get("/landlord/rooms/{room_id}", response_model=RoomResult)
    def room(room_id: str, actor: ActorDep, agent: ServiceDep):
        catalog = agent.rooms(actor)
        found = next((room for room in catalog["rooms"] if room["id"] == room_id), None)
        if found is None:
            raise DomainError("not_found", "Không tìm thấy phòng.", 404)
        return {"room": found, "catalog_version": catalog["catalog_version"]}

    @app.put("/landlord/rooms/{room_id}", response_model=RoomResult)
    def update_room(room_id: str, body: RoomUpdate, actor: ActorDep, agent: ServiceDep):
        return agent.update_room(room_id, actor, body)

    @app.patch("/landlord/rooms/{room_id}/status", response_model=RoomResult)
    def room_status(room_id: str, body: CatalogStatus, actor: ActorDep, agent: ServiceDep):
        return agent.change_room_status(room_id, actor, body)

    # --- BE-06: landlord listing photos ---

    @app.post("/landlord/rooms/{room_id}/media", status_code=201, response_model=MediaResult)
    def upload_room_media(room_id: str, file: UploadFile, actor: ActorDep, agent: ServiceDep):
        record, created = agent.upload_room_media(actor, room_id, file)
        # A duplicate upload (same content for the same room) returns the existing photo.
        return JSONResponse(status_code=201 if created else 200, content=record)

    @app.delete("/landlord/rooms/{room_id}/media/{media_id}", status_code=204)
    def delete_room_media(room_id: str, media_id: str, actor: ActorDep, agent: ServiceDep):
        agent.delete_room_media(actor, room_id, media_id)

    @app.patch("/landlord/rooms/{room_id}/media/order", response_model=list[MediaResult])
    def reorder_room_media(room_id: str, body: MediaOrderRequest, actor: ActorDep, agent: ServiceDep):
        return agent.reorder_room_media(actor, room_id, body.media_ids)

    # --- BE-07: landlord promotion per listing ---

    @app.put("/landlord/rooms/{room_id}/promotion", response_model=PromotionResult)
    def set_promotion(room_id: str, body: PromotionInput, actor: ActorDep, agent: ServiceDep):
        return agent.set_promotion(actor, room_id, body)

    @app.delete("/landlord/rooms/{room_id}/promotion", status_code=204)
    def delete_promotion(room_id: str, actor: ActorDep, agent: ServiceDep):
        agent.delete_promotion(actor, room_id)

    @app.get("/landlord/viewings/{viewing_id}/lease-draft", response_model=dict)
    def lease_draft(viewing_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.lease_draft(actor, viewing_id)

    @app.post("/landlord/viewings/{viewing_id}/respond", response_model=ViewingResult)
    def respond_viewing(viewing_id: str, body: ViewingResponse, actor: ActorDep, agent: ServiceDep):
        return agent.respond_viewing(viewing_id, actor, body.status)

    # --- Vòng đời lịch xem và điều phối ---

    @app.post("/viewings/{viewing_id}/actions", response_model=ViewingResult)
    def viewing_action(viewing_id: str, body: ViewingActionRequest, actor: ActorDep, agent: ServiceDep):
        return agent.viewing_action(viewing_id, actor, body.action, reason=body.reason,
                                    proposed_at=body.requested_at or body.proposed_at,
                                    time_slot=body.time_slot)

    @app.post("/viewings/{viewing_id}/join", response_model=dict)
    def join_viewing_meeting(viewing_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.join_viewing_meeting(viewing_id, actor)

    @app.post("/viewings/{viewing_id}/feedback", response_model=ViewingResult)
    def viewing_feedback(viewing_id: str, body: ViewingFeedbackRequest, actor: ActorDep, agent: ServiceDep):
        return agent.viewing_feedback(viewing_id, actor, body.rating, body.note)

    @app.get("/viewings/{viewing_id}/events", response_model=list[dict])
    def viewing_events(viewing_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.viewing_history(viewing_id, actor)

    @app.get("/viewings/{viewing_id}/address", response_model=dict)
    def viewing_full_address(viewing_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.viewing_full_address(viewing_id, actor)

    @app.get("/admin/queue-counts", response_model=dict)
    def admin_queue_counts(actor: ActorDep, agent: ServiceDep):
        agent._role(actor, "admin")
        return agent.admin_queue_counts(actor)

    @app.get("/admin/viewings", response_model=list[dict])
    def admin_viewings(actor: ActorDep, agent: ServiceDep):
        agent._role(actor, "admin")
        return agent.admin_viewings(actor)

    @app.get("/admin/viewings/{viewing_id}/contact", response_model=dict)
    def admin_viewing_contact(viewing_id: str, actor: ActorDep, agent: ServiceDep):
        # Route xem SĐT riêng — audit mỗi lần gọi (E-02/R3).
        agent._role(actor, "admin")
        return agent.admin_viewing_contact(viewing_id, actor)

    # --- Báo cáo tin đăng ---

    @app.post("/listings/{room_id}/reports", status_code=201, response_model=dict)
    def report_listing(room_id: str, body: ListingReportRequest, actor: ActorDep, agent: ServiceDep):
        report = agent.report_listing(actor, room_id, body.reason, body.note)
        return JSONResponse(status_code=201, content=report)

    @app.get("/admin/listing-reports", response_model=list[dict])
    def listing_reports_admin(actor: ActorDep, agent: ServiceDep):
        agent._role(actor, "admin")
        return agent.listing_reports_admin(actor)

    @app.post("/admin/listing-reports/{report_id}/decide", response_model=dict)
    def decide_listing_report(report_id: str, body: ListingReportDecision, actor: ActorDep, agent: ServiceDep):
        agent._role(actor, "admin")
        return agent.decide_listing_report(actor, report_id, body.decision)

    # --- Live chat and smart handover ---

    @app.post("/conversations", status_code=201, response_model=dict)
    def start_conversation(body: ConversationStart, actor: ActorDep, agent: ServiceDep):
        return agent.start_conversation(actor, body.room_id, body.session_id)

    @app.get("/conversations/unread", response_model=dict)
    def conversations_unread(actor: ActorDep, agent: ServiceDep):
        return agent.conversations_unread(actor)

    @app.get("/conversations", response_model=list[dict])
    def list_conversations(actor: ActorDep, agent: ServiceDep):
        return agent.conversations(actor)

    @app.get("/conversations/{conversation_id}/messages", response_model=dict)
    def conversation_messages(conversation_id: str, actor: ActorDep, agent: ServiceDep, after: str | None = None):
        return agent.conversation_messages(actor, conversation_id, after)

    @app.post("/conversations/{conversation_id}/messages", status_code=201, response_model=dict)
    def send_message(conversation_id: str, body: ConversationMessage, actor: ActorDep, agent: ServiceDep):
        return agent.send_conversation_message(actor, conversation_id, body.body)

    # --- Landlord PMS (leases, billing, maintenance, dashboard) ---

    @app.get("/landlord/dashboard", response_model=dict)
    def landlord_dashboard(actor: ActorDep, agent: ServiceDep):
        return agent.landlord_dashboard(actor)

    @app.get("/landlord/analytics", response_model=dict)
    def landlord_analytics(actor: ActorDep, agent: ServiceDep):
        return agent.landlord_analytics(actor)

    @app.post("/landlord/leases", status_code=201, response_model=dict)
    def create_lease(body: pms.LeaseInput, actor: ActorDep, agent: ServiceDep):
        return agent.create_lease(actor, body)

    @app.put("/landlord/leases/{lease_id}", response_model=dict)
    def update_lease(lease_id: str, body: pms.LeaseInput, actor: ActorDep, agent: ServiceDep):
        return agent.update_lease(actor, lease_id, body)

    @app.post("/landlord/leases/{lease_id}/send", response_model=dict)
    def send_lease(lease_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.send_lease(actor, lease_id)

    @app.post("/landlord/leases/{lease_id}/activate", response_model=dict)
    def activate_lease(lease_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.activate_lease(actor, lease_id)

    @app.post("/landlord/leases/{lease_id}/renew", status_code=201, response_model=dict)
    def renew_lease(lease_id: str, body: pms.LeaseRenewal, actor: ActorDep, agent: ServiceDep):
        return agent.renew_lease(actor, lease_id, body)

    @app.post("/landlord/leases/{lease_id}/terminate", response_model=dict)
    def terminate_lease(lease_id: str, body: pms.LeaseTermination, actor: ActorDep, agent: ServiceDep):
        return agent.terminate_lease(actor, lease_id, body)

    @app.post("/landlord/leases/{lease_id}/readings", status_code=201, response_model=dict)
    def record_reading(lease_id: str, body: pms.ReadingInput, actor: ActorDep, agent: ServiceDep):
        return agent.record_reading(actor, lease_id, body)

    @app.post("/landlord/leases/{lease_id}/invoices", status_code=201, response_model=dict)
    def issue_invoice(lease_id: str, body: pms.InvoiceInput, actor: ActorDep, agent: ServiceDep):
        return agent.issue_invoice(actor, lease_id, body)

    @app.get("/landlord/billing/summary", response_model=dict)
    def billing_summary(actor: ActorDep, agent: ServiceDep):
        return agent.billing_summary(actor)

    @app.post("/landlord/invoices/{invoice_id}/payments", status_code=201, response_model=dict)
    def record_payment(invoice_id: str, body: pms.PaymentInput, actor: ActorDep, agent: ServiceDep):
        return agent.record_payment(actor, invoice_id, body)

    @app.post("/landlord/payment-claims/{claim_id}/{decision}", response_model=dict)
    def decide_claim(claim_id: str, decision: Literal["confirm", "reject"], actor: ActorDep, agent: ServiceDep):
        return agent.decide_claim(actor, claim_id, decision == "confirm")

    @app.post("/landlord/rooms/{room_id}/marketing", response_model=dict)
    def marketing_post(room_id: str, body: MarketingRequest, actor: ActorDep, agent: ServiceDep):
        return agent.marketing_post(actor, room_id, body.channel)

    @app.get("/landlord/rooms/{room_id}/price-advice", response_model=dict)
    def price_advice(room_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.price_advice(actor, room_id)

    @app.post("/landlord/agent", response_model=dict)
    def landlord_agent(body: LandlordAgentInput, actor: ActorDep, agent: ServiceDep):
        return agent.landlord_agent_turn(actor, body.message, [item.model_dump() for item in body.history])

    @app.post("/landlord/assistant", response_model=dict)
    def landlord_assistant(body: AssistantQuestion, actor: ActorDep, agent: ServiceDep):
        return agent.landlord_assistant(actor, body.question)

    @app.get("/leases", response_model=list[dict])
    def list_leases(actor: ActorDep, agent: ServiceDep):
        return agent.leases(actor)

    @app.get("/leases/{lease_id}", response_model=dict)
    def get_lease(lease_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.lease(actor, lease_id)

    @app.get("/leases/{lease_id}/document", response_model=dict)
    def lease_document(lease_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.lease_document(actor, lease_id)

    @app.post("/leases/{lease_id}/accept", response_model=dict)
    def accept_lease(lease_id: str, body: LeaseAcceptance, actor: ActorDep, agent: ServiceDep):
        return agent.accept_lease(actor, lease_id, body.expected_version)

    @app.get("/invoices", response_model=list[dict])
    def list_invoices(actor: ActorDep, agent: ServiceDep):
        return agent.invoices(actor)

    @app.get("/invoices/{invoice_id}", response_model=dict)
    def get_invoice(invoice_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.invoice_detail(actor, invoice_id)

    @app.get("/invoices/{invoice_id}/document", response_model=dict)
    def invoice_document(invoice_id: str, actor: ActorDep, agent: ServiceDep, receipt_no: str | None = None):
        return agent.invoice_document(actor, invoice_id, receipt_no)

    @app.post("/invoices/{invoice_id}/claims", status_code=201, response_model=dict)
    def claim_payment(invoice_id: str, body: pms.ClaimInput, actor: ActorDep, agent: ServiceDep):
        return agent.claim_payment(actor, invoice_id, body)

    @app.get("/payment-claims", response_model=list[dict])
    def payment_claims(actor: ActorDep, agent: ServiceDep):
        return agent.payment_claims(actor)

    @app.get("/maintenance", response_model=list[dict])
    def maintenance(actor: ActorDep, agent: ServiceDep):
        return agent.tickets(actor)

    @app.post("/maintenance", status_code=201, response_model=dict)
    def create_ticket(body: pms.TicketInput, actor: ActorDep, agent: ServiceDep):
        return agent.create_ticket(actor, body)

    @app.patch("/maintenance/{ticket_id}", response_model=dict)
    def update_ticket(ticket_id: str, body: pms.TicketUpdate, actor: ActorDep, agent: ServiceDep):
        return agent.update_ticket(actor, ticket_id, body)

    @app.post("/maintenance/{ticket_id}/media", status_code=201, response_model=MediaResult)
    def upload_maintenance_media(ticket_id: str, file: UploadFile, actor: ActorDep, agent: ServiceDep):
        record, created = agent.upload_maintenance_media(actor, ticket_id, file)
        return JSONResponse(status_code=201 if created else 200, content=record)

    # --- Notifications and automation ---

    @app.get("/notifications", response_model=dict)
    def notifications(actor: ActorDep, agent: ServiceDep):
        return agent.notifications(actor)

    @app.post("/notifications/read", response_model=dict)
    def read_all_notifications(actor: ActorDep, agent: ServiceDep):
        return agent.read_notifications(actor)

    @app.post("/notifications/{notification_id}/read", response_model=dict)
    def read_notification(notification_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.read_notifications(actor, notification_id)

    @app.post("/admin/jobs/run", response_model=dict)
    def run_jobs(actor: ActorDep, agent: ServiceDep):
        agent._role(actor, "admin")
        return agent.run_jobs()

    @app.get("/admin/jobs", response_model=list[dict])
    def job_runs(actor: ActorDep, agent: ServiceDep):
        return agent.job_runs(actor)

    # --- Admin console ---

    @app.get("/admin/transcripts", response_model=list[dict])
    def admin_transcripts(actor: ActorDep, agent: ServiceDep):
        return agent.admin_transcripts(actor)

    @app.get("/admin/transcripts/{session_id}", response_model=dict)
    def admin_transcript(session_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.admin_transcript(actor, session_id)

    @app.get("/admin/agent-turns", response_model=dict)
    def admin_agent_turns(actor: ActorDep, agent: ServiceDep, limit: int = 100):
        # HN-05: lượt agent + p50/p95 + tỉ lệ fallback + chi phí (đã audit trong service).
        return agent.admin_agent_turns(actor, limit)

    @app.get("/admin/handovers", response_model=dict)
    def admin_handovers(actor: ActorDep, agent: ServiceDep):
        return agent.admin_handovers(actor)

    @app.get("/admin/users", response_model=list[dict])
    def admin_users(actor: ActorDep, agent: ServiceDep):
        return agent.admin_users(actor)

    @app.patch("/admin/rooms/{room_id}/status", response_model=RoomResult)
    def admin_room_status(room_id: str, body: CatalogStatus, actor: ActorDep, agent: ServiceDep):
        agent._role(actor, "admin")
        return agent.change_room_status(room_id, actor, body)

    @app.get("/admin/rooms", response_model=CatalogResult)
    def admin_rooms(actor: ActorDep, agent: ServiceDep):
        agent._role(actor, "admin")
        return agent.rooms(actor)

    @app.get("/admin/failed-runs", response_model=list[dict])
    def failed_runs(actor: ActorDep, agent: ServiceDep):
        return agent.failed_runs(actor)

    @app.post("/admin/failed-runs/{run_id}/retry", response_model=dict)
    def retry_failed_run(run_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.retry(run_id, actor)

    # --- BE-03: landlord self-signup review ---

    @app.get("/admin/landlord-applications", response_model=list[dict])
    def landlord_applications(actor: ActorDep, agent: ServiceDep,
                              status: Literal["pending", "approved", "rejected"] = "pending"):
        return agent.landlord_applications(actor, status)

    @app.post("/admin/landlord-applications/{user_id}/approve", response_model=dict)
    def approve_landlord(user_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.approve_landlord(actor, user_id)

    @app.post("/admin/landlord-applications/{user_id}/reject", response_model=dict)
    def reject_landlord(user_id: str, body: LandlordRejectRequest, actor: ActorDep, agent: ServiceDep):
        return agent.reject_landlord(actor, user_id, body.reason)

    @app.post("/sessions/{session_id}/viewings", status_code=201, response_model=ViewingResult)
    def request_viewing(session_id: str, body: ViewingRequest, actor: ActorDep, agent: ServiceDep):
        # Đặt lịch từ kết quả của trợ lý: form gửi kèm liên hệ như đặt từ tin đăng, nên
        # phải chuyển xuống service (trước đây bị bỏ rơi → chủ nhà không có SĐT khách).
        # Liên hệ vẫn tùy chọn ở đường này; đã gửi thì bắt buộc có đồng ý chia sẻ.
        contact = None
        if body.contact_name or body.contact_phone:
            if not body.contact_name or not body.contact_phone:
                raise DomainError("contact_required", "Cần điền họ tên và số điện thoại để đặt lịch.", 422)
            if body.contact_consent is not True:
                raise DomainError("consent_required", "Cần đồng ý chia sẻ liên hệ để đặt lịch.", 422)
            contact = {"contact_name": body.contact_name.strip(),
                       "contact_phone": normalize_phone(body.contact_phone),
                       "contact_consent_at": datetime.now(timezone.utc).isoformat()}
        return agent.request_viewing(session_id, actor, body.room_id, body.requested_at, body.idempotency_key,
                                     body.mode, contact=contact, time_slot=body.time_slot, note=body.note)

    @app.get("/viewings", response_model=list[ViewingResult])
    def viewings(actor: ActorDep, agent: ServiceDep):
        return agent.viewings(actor)

    @app.get("/viewings/{viewing_id}", response_model=ViewingResult)
    def viewing(viewing_id: str, actor: ActorDep, agent: ServiceDep):
        return agent.viewing(viewing_id, actor)

    @app.get("/support-tickets", response_model=list[SupportResult])
    def support(actor: ActorDep, agent: ServiceDep):
        return agent.support_tickets(actor)

    # --- BE-04: handoff support ticket lifecycle (admin) ---

    @app.get("/admin/support-tickets", response_model=list[SupportResult])
    def admin_support_tickets(actor: ActorDep, agent: ServiceDep,
                              status: Literal["requested", "in_progress", "resolved"] | None = None):
        return agent.support_tickets(actor, status)

    @app.patch("/admin/support-tickets/{ticket_id}", response_model=SupportResult)
    def admin_update_support_ticket(ticket_id: str, body: SupportUpdate, actor: ActorDep, agent: ServiceDep):
        return agent.update_support_ticket(actor, ticket_id, body)

    # --- W-01/W-02: organizations, memberships (server-side roles only) ---

    @app.get("/organizations", response_model=list[OrganizationResult])
    def organization_list(actor: ActorDep, agent: ServiceDep):
        return organizations.list_organizations(agent.repo, actor)

    @app.post("/organizations", status_code=201, response_model=OrganizationResult)
    def organization_create(body: OrganizationCreate, actor: ActorDep, agent: ServiceDep):
        return organizations.create_organization(agent.repo, actor, body.name)

    @app.get("/organizations/{org_id}/memberships", response_model=list[MembershipResult])
    def membership_list(org_id: str, actor: ActorDep, agent: ServiceDep):
        return organizations.list_memberships(agent.repo, actor, org_id)

    @app.post("/organizations/{org_id}/memberships", status_code=201, response_model=MembershipResult)
    def membership_grant(org_id: str, body: MembershipGrant, actor: ActorDep, agent: ServiceDep):
        return organizations.grant_membership(agent.repo, actor, org_id, body.user_id, body.role)

    @app.delete("/organizations/{org_id}/memberships/{membership_id}", response_model=MembershipResult)
    def membership_revoke(org_id: str, membership_id: str, actor: ActorDep, agent: ServiceDep):
        return organizations.revoke_membership(agent.repo, actor, org_id, membership_id)

    # --- W-03: registration, verification, password reset (dev stub delivery) ---

    @app.post("/auth/register", status_code=201, response_model=RegisterResult)
    def register(body: RegisterRequest, request: Request, agent: ServiceDep):
        require_delivery_available(request)
        return register_account(agent.repo, body.username, body.password, body.email,
                                body.display_name, delivery=request.app.state.delivery,
                                account_type=body.account_type)

    @app.post("/auth/verify", response_model=VerifyResult)
    def verify(body: VerifyRequest, agent: ServiceDep):
        return verify_account(agent.repo, body.username, body.token)

    @app.post("/auth/password-reset/request", response_model=PasswordResetRequestResult)
    def password_reset_request(body: PasswordResetRequest, request: Request, agent: ServiceDep):
        require_delivery_available(request)
        # Same response for known, unknown, seed and disabled accounts.
        return request_password_reset(agent.repo, body.username,
                                      delivery=request.app.state.delivery)

    @app.post("/auth/password-reset/confirm", response_model=PasswordResetConfirmResult)
    def password_reset_confirm(body: PasswordResetConfirm, agent: ServiceDep):
        return confirm_password_reset(agent.repo, body.username, body.token, body.new_password,
                                      delivery=None)

    # --- W-03: profile, consents and session management ---

    @app.get("/me/profile", response_model=ProfileResult)
    def my_profile(actor: ActorDep, agent: ServiceDep):
        return account_profile(agent.repo, actor.id)

    @app.patch("/me/profile", response_model=ProfileResult)
    def patch_my_profile(body: ProfilePatch, request: Request, actor: ActorDep, agent: ServiceDep):
        updates = body.model_dump(exclude_unset=True)
        if "email" in updates:
            require_delivery_available(request)
        result = update_account_profile(agent.repo, actor.id, updates,
                                        delivery=request.app.state.delivery)
        if (updates.get("consents") or {}).get("remember_sessions") is False:
            # Withdrawing the consent erases the stored memory, not just hides it.
            memory.forget(agent.repo, actor.id)
        return result

    @app.get("/me/memory", response_model=MemoryResult)
    def my_memory(actor: ActorDep, agent: ServiceDep):
        with agent.lock:
            remembered = memory.recall(agent.repo, actor.id)
            return {"consented": memory.consented(agent.repo, actor.id), "memory": remembered}

    @app.delete("/me/memory", response_model=ForgetResult)
    def forget_memory(actor: ActorDep, agent: ServiceDep):
        with agent.lock:
            return memory.forget(agent.repo, actor.id)

    @app.delete("/me/memory/preferences/{key}", response_model=ForgetResult)
    def forget_memory_preference(key: str, actor: ActorDep, agent: ServiceDep):
        if key not in memory.AMENITIES:
            raise DomainError("invalid_memory_field", "Tiện ích không được hỗ trợ.", 422)
        with agent.lock:
            return memory.forget_preference(agent.repo, actor.id, key)

    @app.delete("/me/memory/{field}", response_model=ForgetResult)
    def forget_memory_field(field: str, actor: ActorDep, agent: ServiceDep):
        if field not in memory.REMEMBERED_FIELDS:
            raise DomainError("invalid_memory_field", "Trường ghi nhớ không được hỗ trợ.", 422)
        with agent.lock:
            return memory.forget(agent.repo, actor.id, field)

    @app.get("/me/sessions", response_model=list[SessionEntry])
    def my_sessions(actor: ActorDep, agent: ServiceDep):
        return list_sessions(agent.repo, actor.id)

    @app.delete("/me/sessions/{token_id}", response_model=SessionRevokeResult)
    def revoke_my_session(token_id: str, actor: ActorDep, agent: ServiceDep):
        return revoke_session(agent.repo, actor.id, token_id)

    # WS-02: FastAPI mặc định gắn application/json rỗng cho StreamingResponse —
    # ghi đè bằng hợp đồng NDJSON thật để openapi.json không "ăn gian" schema.
    def openapi_with_stream_contract():
        if not app.openapi_schema:
            from fastapi.openapi.utils import get_openapi
            app.openapi_schema = get_openapi(
                title=app.title, version=app.version, description=app.description,
                routes=app.routes)
            operation = app.openapi_schema["paths"]["/sessions/{session_id}/messages/stream"]["post"]
            operation["responses"]["200"] = {
                "description": "NDJSON stream: step* rồi done|error",
                "content": {"application/x-ndjson": {"schema": {"type": "string"}}}}
        return app.openapi_schema

    app.openapi = openapi_with_stream_contract  # type: ignore[method-assign]
    return app


app = create_app()
