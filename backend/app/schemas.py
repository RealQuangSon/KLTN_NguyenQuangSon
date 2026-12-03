"""Public response contracts. Internal ledger and graph fields stay private."""
from datetime import datetime
from typing import Literal

from pydantic import Field, model_validator

from .models import Actor, CostResult, DraftProfile, Model, Profile, Room


RunStatus = Literal["generating", "generation_failed", "published", "invalidated",
                    "no_match", "needs_verification"]


class LoginResult(Model):
    access_token: str
    token_type: Literal["bearer"]
    expires_at: datetime
    actor: Actor


class LogoutResult(Model):
    status: Literal["logged_out"]


class ChatHistoryEntry(Model):
    session_id: str
    title: str
    turns: int
    started_at: str
    last_at: str


class ChatHistoryResult(Model):
    retention_days: int
    items: list[ChatHistoryEntry]


class ChatTranscriptMessage(Model):
    role: Literal["user", "assistant"]
    text: str
    created_at: str


class ChatTranscriptResult(Model):
    session_id: str
    retention_days: int
    messages: list[ChatTranscriptMessage]


class SessionResult(Model):
    session_id: str
    draft_revision: int
    draft: DraftProfile
    profile_version: int
    confirmed_profile: Profile | None
    active_run_id: str | None


class DraftResult(SessionResult):
    # Chip làm rõ (source="clarify") tự xác nhận + xếp hạng trong cùng yêu cầu: khi đó
    # status là trạng thái của run vừa tạo, không còn là "needs_clarification".
    status: Literal["needs_clarification", "generating", "generation_failed", "published",
                    "invalidated", "no_match", "needs_verification"]
    questions: list[str]
    # 18/11: sau khi bấm chip — câu trả lời thật (đã tìm / câu hỏi tiếp) và nút của
    # câu hỏi tiếp theo (hoặc nút nới khi không có căn); null khi chỉ lưu nháp.
    message: str | None = None
    clarification: dict | None = None


class Usage(Model):
    logical_calls: int = Field(ge=0)
    tokens: int | None = Field(ge=0)
    mode: str
    model: str | None = None
    context_utf8_upper_bound: int | None = None
    # Reported input/output split (AG-03); null when the provider only reports a total.
    input_tokens: int | None = Field(default=None, ge=0)
    output_tokens: int | None = Field(default=None, ge=0)


class MessageResult(SessionResult):
    intent: Literal["find_room", "calculate_cost", "simulate_finance", "human_support",
                    "landlord_handover", "handbook", "unknown"]
    # Khi lượt chat tự chạy vòng tìm, status là trạng thái của run vừa tạo.
    status: Literal["needs_clarification", "cost_estimate", "support_requested", "handbook_answer",
                    "simulation", "needs_results", "handover", "generating", "generation_failed",
                    "published", "invalidated", "no_match", "needs_verification"]
    questions: list[str] | None = None
    interpreter_mode: str | None = None
    cost: CostResult | None = None
    # Loan what-if answered by the finance agent from a deterministic tool (AG-02):
    # {room_id, room_title, scenario:{annual_rate, term_months, principal_vnd}, result}.
    simulation: dict | None = None
    ticket_id: str | None = None
    # AG-09: id hội thoại khi intent = landlord_handover (FE mở /tin-nhan đúng phòng).
    conversation_id: str | None = None
    message: str | None = None
    answers: list[dict] | None = None
    house_rules: list[str] | None = None
    disclaimer: str | None = None
    usage: Usage
    # AG-13: các bước tool vòng lặp agent đã chạy ("tool: mô tả", không PII) và
    # chế độ chạy ("loop" | "graph_fallback", chỉ có ở chế độ openai).
    steps: list[str] | None = None
    agent_mode: str | None = None
    # HN-13 multi-agent: các role agent đã chạy trong lượt (needs|finance|ranking);
    # lượt luật (fast path/graph) không chạy role nào → [], thiếu analyst → None.
    agents: list[str] | None = None
    # HN-13: phân tích đầu vào trước định tuyến {route, clarity, decided_by} —
    # không văn bản thô, không tiền; None khi HOMEMATCH_INPUT_ANALYST=off.
    input_analysis: dict | None = None
    # AG-02: true khi lượt này chứa mức tiền tuyệt đối/tương đối đã tính — FE chỉ
    # áp budget_hint vào trần khi thấy cờ này (chặn bug "nới thêm 1 triệu").
    budget_explicit: bool | None = None
    # AG-11: câu hỏi làm rõ kèm chip có patch cấu trúc; FE render TRÊN ĐẦU câu
    # trả lời, bấm chip gửi PATCH draft (source=clarify) rồi tự chạy vòng tìm.
    clarification: dict | None = None
    # WS-01: agent điều khiển workspace — view được chọn và payload kèm theo.
    # View lạ client tự bỏ qua (giữ view cũ); "keep" giữ nguyên; "clear" dọn workspace.
    view: Literal["map", "list", "detail", "gallery", "compare", "cost", "route", "nearby",
                  "area", "trust", "contract", "booking", "visit", "saved", "keep", "clear"] | None = None
    view_payload: dict | None = None
    # HN-13.2: giả định engine tự áp (bán kính, cách hiểu mức tiền…) diễn đạt
    # thành câu người đọc — FE hiển thị RIÊNG, không nối vào câu trả lời nữa.
    assumptions: list[str] | None = None
    # Mốc đã tra được (find_place) để FE ghim bản đồ; không chứa PII.
    anchor: dict | None = None
    # Tiêu chí server đang giữ (băng giá, loại, khu, tiện ích) để FE vẽ chip gỡ được.
    criteria: dict | None = None
    suggested_prompts: list[str] | None = None
    turn_id: str | None = None
    # Where this turn's content came from (user/deterministic-engine/interpreter + node).
    provenance: dict | None = None
    # Injection/privacy screening outcome for the turn (flag, patterns, redactions).
    guard: dict | None = None


class ResultsResult(Model):
    session_id: str
    run_id: str | None = None
    status: RunStatus | Literal["awaiting_confirmation"]
    profile_version: int | None = None
    # CA-05: dict thay vì Candidate để service.results() gắn source_images theo
    # room_id LÚC TRẢ RESPONSE (giống photos của tìm theo bộ lọc) mà không lưu
    # vào payload run đã xếp hạng hay eval/runs. Candidate không đổi.
    results: list[dict]
    # Soft, renter-driven relaxation next steps on no_match/needs_verification runs.
    suggestions: list[str] | None = None
    # Câu trả lời gợi ý ngắn cho khung chat, chọn theo trạng thái phiên (không LLM).
    suggested_prompts: list[str] | None = None
    # Deterministic-engine provenance for the ranking read (catalog/method/run status).
    provenance: dict | None = None
    # D-12: tổng số căn khớp (run chỉ giữ top 5), số căn đủ dữ liệu chi phí / ước tính,
    # và đường dẫn /tim-kiem cùng bộ lọc. null với run lịch sử không có số này.
    total_matches: int | None = None
    exact_cost_matches: int | None = None
    estimated_matches: int | None = None
    search_path: str | None = None
    # Aggregate hard-filter counts (scanned/kept/rejected/verification) cho ca
    # kho rỗng — chỉ số liệu tổng hợp, không chứa danh tính phòng nào.
    diagnostics_summary: dict | None = None
    # Các bước pipeline deterministic đã chạy thật của run này (minh bạch quy trình).
    steps: list[str] | None = None

    @model_validator(mode="after")
    def published_only(self):
        # Kết quả chỉ đi kèm run đã công bố (auto-publish, quyết định 05/11/2026).
        if self.status != "published" and self.results:
            raise ValueError("Unpublished recommendations cannot contain renter results")
        return self


class CompareResult(Model):
    run_id: str
    # CA-05: dict thay vì Candidate — items đến từ results() nên mang source_images
    # gắn lúc trả response.
    items: list[dict] = Field(min_length=2, max_length=3)
    # Deterministic pros/cons and a suggested pick within the confirmed budget.
    advice: dict | None = None


class RouteGeometry(Model):
    type: Literal["LineString"]
    # [[lng, lat], ...] theo GeoJSON.
    coordinates: list[list[float]] = Field(min_length=2)


class RouteOrigin(Model):
    latitude: float
    longitude: float
    location_accuracy: Literal["exact", "approximate"]
    uncertainty_m: float | None = None


class RouteAnchor(Model):
    """Điểm neo: nơi khách muốn ở gần, lấy từ hồ sơ đã xác nhận."""
    label: str
    latitude: float
    longitude: float
    max_distance_m: float
    uncertainty_m: float


class RouteResult(Model):
    """MP-01: đường đi từ căn tới điểm neo. `straight_line` = đường chim bay,
    `duration_s` null; `fallback_reason` nói vì sao không có đường thực tế."""
    run_id: str
    room_id: str
    travel: Literal["ride", "walk"]
    provider: Literal["goong", "osrm", "straight_line"]
    vehicle: Literal["motorbike", "car", "foot"] | None
    distance_m: int
    duration_s: int | None
    straight_line_m: int
    geometry: RouteGeometry
    origin: RouteOrigin
    anchor: RouteAnchor
    attribution: str | None
    fallback_reason: Literal["no_provider", "provider_error", "rate_limited", "no_consent"] | None


class RouteSummary(Model):
    """quãng đường/thời gian từ một căn tới điểm neo, không có đường vẽ.
    Cùng nghĩa các trường với `RouteResult`; attribution nằm ở mức session vì
    cả danh sách lấy bằng một lần gọi nguồn ngoài."""
    room_id: str
    travel: Literal["ride", "walk"]
    provider: Literal["goong", "osrm", "straight_line"]
    vehicle: Literal["motorbike", "car", "foot"] | None
    distance_m: int
    duration_s: int | None
    straight_line_m: int
    fallback_reason: Literal["no_provider", "provider_error", "rate_limited", "no_consent"] | None


class SessionRoutesResult(Model):
    """quãng đường/thời gian từ mọi căn trong kết quả đang hiển thị tới
    điểm neo; `skipped` là các căn chỉ biết khu vực/chưa có tọa độ. `run_id`
    null khi hồ sơ đã có điểm neo nhưng chưa có lượt tìm."""
    run_id: str | None
    travel: Literal["ride", "walk"]
    anchor: RouteAnchor
    items: list[RouteSummary]
    skipped: list[str]
    attribution: str | None


class RouteConsentResult(Model):
    """PUT /sessions/{id}/route-consent — trả lại trạng thái đồng ý vừa lưu
    (bộ nhớ tiến trình; khởi động lại thì về không đồng ý)."""
    allow: bool


class SimulationItem(Model):
    label: str
    cost: CostResult


class SimulationResult(Model):
    run_id: str
    room_id: str
    room_revision: int
    items: list[SimulationItem] = Field(min_length=1, max_length=3)


class LocationArea(Model):
    name: str
    aliases: list[str]


class LocationCity(Model):
    name: str
    aliases: list[str]
    areas: list[LocationArea]


class LocationsResult(Model):
    cities: list[LocationCity]


class StoredMemory(Model):
    fields: dict
    source_session: str
    updated_at: str
    preference_details: list[dict] = []


class MemoryResult(Model):
    consented: bool
    memory: StoredMemory | None


class ForgetResult(Model):
    status: str
    field: str | None = None


class ListingSearchResult(Model):
    total: int
    page: int
    page_size: int
    items: list[dict]
    notice: str


class RoomWithMedia(Room):
    """Room DTO extended with the media fields the service attaches on read
    paths (BE-06/BE-07). Never accepted as catalog input, never stored:
    RoomInput/CatalogStatus payloads keep the canonical Room schema."""
    # Listing photos in display order: [{id, url}].
    photos: list[dict] | None = None
    # Active landlord promotion: {text, valid_until} or null when none/expired.
    promotion: dict | None = None


class CatalogResult(Model):
    rooms: list[RoomWithMedia]
    catalog_version: str
    shared_catalog: bool


class RoomResult(Model):
    room: RoomWithMedia
    catalog_version: str


class ViewingResult(Model):
    id: str
    session_id: str | None = None
    run_id: str | None = None
    room_id: str
    requested_at: datetime
    # Vòng đời mở rộng requested → confirmed/declined/cancelled/
    # reschedule_proposed → completed/no_show.
    status: Literal["requested", "confirmed", "declined", "cancelled",
                    "reschedule_proposed", "completed", "no_show"]
    landlord_id: str | None = None
    mode: Literal["offline", "online"] = "offline"
    meeting_url: str | None = None
    # 04/12: bên dẫn xem đã mở phòng trực tuyến cho giờ hẹn hiện tại.
    meeting_open: bool = False
    # E-01/E-02: thông tin vòng đời; liên hệ khách chỉ mở cho đúng người đọc (R3).
    handler: Literal["landlord", "concierge"] | None = None
    time_slot: Literal["morning", "afternoon", "evening"] | None = None
    note: str | None = None
    proposed_at: datetime | None = None
    feedback_rating: int | None = None
    feedback_note: str | None = None
    lease_id: str | None = None
    # E-01: trạng thái hợp đồng gắn lịch xem; None khi chưa gắn hoặc chưa xác nhận.
    lease_status: str | None = None
    lease_visible: bool | None = None
    created_at: datetime | None = None
    updated_at: datetime | None = None
    contact_name: str | None = None
    contact_phone: str | None = None
    contact_shared: bool = False
    # B1 (15/11): tên phòng hiển thị (đã che địa chỉ), dự phòng mã phòng ở frontend.
    room_title: str | None = None


class SupportResult(Model):
    id: str
    session_id: str
    status: Literal["requested", "in_progress", "resolved"]
    assignee: str | None = None
    note: str | None = None
    created_at: datetime
    updated_at: datetime | None = None
    resolved_at: datetime | None = None


class SupportUpdate(Model):
    # Any current status may be replayed (idempotent no-op); the lifecycle
    # itself is enforced by SUPPORT_TRANSITIONS in the service layer.
    status: Literal["requested", "in_progress", "resolved"]
    note: str | None = Field(default=None, max_length=2000)


class MediaResult(Model):
    # One photo of a listing or maintenance ticket; url is always /media/{id}.
    id: str
    url: str
    content_type: str
    size_bytes: int
    position: int


class PromotionResult(Model):
    room_id: str
    text: str
    valid_until: str


class HealthResult(Model):
    status: Literal["ok"]
    prototype: bool
    storage: Literal["sqlite", "postgresql"]
    auth_mode: Literal["seed", "demo"]
    matching_method: Literal["B1", "P"]
    workers: Literal[1]
    # public=true khi HOMEMATCH_PUBLIC=true.
    public: bool
    # demo_login=true khi POST /auth/demo-login dùng được cho chính yêu cầu này
    # (auth seed, không public, gọi từ máy chạy API); frontend chỉ hiện nút
    # "Trải nghiệm nhanh" khi cờ này bật.
    demo_login: bool


class ReadyResult(Model):
    status: Literal["ready"]
    storage: Literal["sqlite", "postgresql"]
    schema_version: int
    checks: dict[str, Literal["ok"]]


class RequestMetric(Model):
    method: str
    route: str
    status: int
    count: int
    duration_seconds: float


class GenerationMetric(Model):
    status: str
    algorithm: str
    count: int
    duration_seconds: float


class CostMetric(Model):
    """Operator cost estimate for the reported token usage (BE-05).

    estimated_cost_vnd stays None when any needed price, fx rate or token
    split is missing; `missing` lists the offending keys.
    """

    estimated_cost_vnd: int | None
    price_effective_date: str | None
    missing: list[str] = Field(default_factory=list)
    basis: dict[str, dict[str, int]] = Field(default_factory=dict)


class MetricsResult(Model):
    scope: Literal["current_process"]
    requests: list[RequestMetric]
    generations: list[GenerationMetric]
    # Per-model usage lives under the nested "by_model" key (AG-03): a dict of
    # per-model counters, hence the two-level int|dict union.
    provider_usage: dict[str, int | dict[str, int | dict[str, int]]]
    semantic_usage: dict[str, int] = Field(default_factory=dict)
    # Null when HOMEMATCH_PROVIDER_PRICES_PATH is not configured.
    cost: CostMetric | None = None


class ErrorField(Model):
    loc: list[str | int]
    type: str


class ErrorDetail(Model):
    code: str
    message: str
    fields: list[ErrorField] | None = None


class ErrorResult(Model):
    error: ErrorDetail
    request_id: str | None


# --- W-01/W-02/W-03 additions: organizations, memberships, account lifecycle ---

MembershipRole = Literal["owner", "admin"]
AccountStatus = Literal["unverified", "active", "disabled"]
OrgStatus = Literal["active", "suspended", "archived"]
MembershipStatus = Literal["active", "revoked"]


class OrganizationResult(Model):
    id: str
    name: str
    status: OrgStatus
    revision: int
    created_at: datetime
    updated_at: datetime
    # The caller's membership role in this organization; "admin" for global admins.
    actor_role: str | None = None


class MembershipResult(Model):
    id: str
    organization_id: str
    user_id: str
    role: MembershipRole
    status: MembershipStatus
    revision: int
    created_at: datetime
    updated_at: datetime


class RegisterResult(Model):
    status: Literal["pending_verification"]
    user: Actor
    delivery: Literal["dev_stub_log_only"]


class VerifyResult(Model):
    status: Literal["verified"]


class PasswordResetRequestResult(Model):
    # Identical for known, unknown, seed and disabled accounts.
    status: Literal["reset_requested"]


class PasswordResetConfirmResult(Model):
    status: Literal["password_reset"]


class OrgMembershipSummary(Model):
    organization_id: str
    name: str
    role: MembershipRole
    status: MembershipStatus


class ProfileResult(Model):
    id: str
    role: str
    display_name: str | None
    email: str | None
    email_verified: bool | None
    status: AccountStatus
    contact_phone: str | None = None
    created_at: str | None = None
    consents: dict[str, bool]
    organizations: list[OrgMembershipSummary]


class SessionEntry(Model):
    token_id: str
    expires_at: datetime
    revoked: bool


class SessionRevokeResult(Model):
    status: Literal["revoked"]
