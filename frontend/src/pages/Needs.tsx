import { useCallback, useEffect, useState } from "react";
import type { Api } from "../api";
import type {
  Actor,
  ChatHistory,
  ChatHistoryEntry,
  Draft,
  Profile,
  Results,
  Session,
} from "../types";
import { ProfileForm } from "../components/ProfileForm";
import {
  MemoryList,
  hasMemory,
  type MemoryState,
} from "../components/MemoryList";
import {
  EmptyState,
  ErrorNotice,
  Icon,
  PublishedResults,
} from "../components/Shared";
import { LoadingState } from "../components/LoadingState";
import { Redirect, useRouter } from "../router";

// "Nhu cầu của tôi" (02/12): trang riêng, không phải màn trợ lý. Trợ lý tự ghi nhu cầu
// từ cuộc trò chuyện; trang này hiện nhu cầu của cuộc trò chuyện gần nhất có nội dung
// để khách sửa tay hoặc xoá, cùng những gì trợ lý ghi nhớ giữa các phiên. Chưa có gì
// cả thì chuyển sang trợ lý để bắt đầu.

// Mọi trường nháp xoá được (máy chủ đưa về mặc định). Tiền chỉ xoá được, không ghi được.
const CLEAR_FIELDS = [
  "city",
  "area",
  "people",
  "preferences",
  "room_type",
  "bedrooms",
  "needs_destination",
  "soft_description",
  "destination",
  "budget_scope",
  "budget_hint_vnd",
  "budget_min_vnd",
  "monthly_budget_vnd",
  "budget_approx",
  "must_amenities",
  "prefer_cheapest",
  "needs_people",
  "destination_kind",
  "min_area_m2",
  "min_area_hard",
];
// Số cuộc trò chuyện gần nhất được xem để tìm nhu cầu (mỗi cái một request).
const LOOKBACK = 5;

export function hasNeeds(draft: Draft, confirmed: Profile | null) {
  return Boolean(
    confirmed ||
      draft.city ||
      draft.area ||
      draft.people ||
      draft.budget_hint_vnd ||
      draft.destination ||
      draft.room_type ||
      draft.soft_description ||
      draft.preferences.length > 0,
  );
}

// Chỉ nhận phản hồi có danh sách phòng (run lịch sử hoặc lỗi thì bỏ qua).
const asResults = (value: Results | null) =>
  value && Array.isArray(value.results) ? value : null;

const timeText = (value: string) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? ""
    : new Intl.DateTimeFormat("vi-VN", {
        dateStyle: "short",
        timeStyle: "short",
      }).format(date);
};

export function NeedsPage({ api, actor }: { api: Api; actor: Actor }) {
  const { navigate } = useRouter();
  const sessionKey = `homematch.session.${actor.id}`;
  // undefined = đang tải; null = không có cuộc trò chuyện nào có nhu cầu.
  const [found, setFound] = useState<
    { session: Session; entry: ChatHistoryEntry | null } | null | undefined
  >(undefined);
  const [memory, setMemory] = useState<MemoryState | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [notice, setNotice] = useState<string | null>(null);
  // Kết quả tìm phòng theo nhu cầu đã xác nhận, hiện ngay trên trang này.
  const [results, setResults] = useState<Results | null>(null);

  const loadMemory = useCallback(
    () => api.get<MemoryState>("/me/memory").catch(() => null),
    [api],
  );
  const load = useCallback(async () => {
    setError(null);
    const [history, remembered] = await Promise.all([
      api.get<ChatHistory>("/sessions").catch(() => null),
      loadMemory(),
    ]);
    setMemory(remembered);
    const items = history?.items ?? [];
    const current = sessionStorage.getItem(sessionKey);
    const ids = [
      ...new Set([
        ...(current ? [current] : []),
        ...items.map((item) => item.session_id),
      ]),
    ].slice(0, LOOKBACK);
    for (const id of ids) {
      try {
        const session = await api.get<Session>(`/sessions/${id}`);
        if (hasNeeds(session.draft, session.confirmed_profile)) {
          // Đã xác nhận trước đó: hiện luôn danh sách phòng của lần tìm gần nhất.
          if (session.confirmed_profile) {
            const last = asResults(
              await api
                .get<Results>(`/sessions/${id}/results`)
                .catch(() => null),
            );
            // Lần tìm cũ đã hết hiệu lực thì không hiện; bấm xác nhận để tìm lại.
            if (last && ["published", "no_match"].includes(last.status))
              setResults(last);
          }
          setFound({
            session,
            entry: items.find((item) => item.session_id === id) ?? null,
          });
          return;
        }
      } catch {
        // Phiên cũ đã hết hạn hoặc bị xoá: bỏ qua, xem phiên tiếp theo.
      }
    }
    setFound(null);
  }, [api, loadMemory, sessionKey]);
  useEffect(() => {
    void load();
  }, [load]);

  // Mở đúng cuộc trò chuyện này ở màn trợ lý (màn trợ lý khôi phục phiên từ sessionStorage).
  const openAssistant = (sessionId: string) => {
    sessionStorage.setItem(sessionKey, sessionId);
    navigate("/tro-ly-ai");
  };
  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    setError(null);
    setNotice(null);
    try {
      await action();
      return true;
    } catch (err) {
      setError((err as Error).message);
      return false;
    } finally {
      setBusy(false);
    }
  };

  if (found === undefined) return <LoadingState label="Đang tải nhu cầu…" />;
  // Chưa từng nêu nhu cầu và trợ lý chưa ghi nhớ gì: bắt đầu bằng trò chuyện.
  if (found === null && !hasMemory(memory)) return <Redirect to="/tro-ly-ai" />;

  const session = found?.session ?? null;
  return (
    <div className="needs-page">
      <div className="page-heading">
        <div>
          <span className="eyebrow">TÌM CHỖ Ở</span>
          <h1>Nhu cầu của tôi</h1>
          <p>
            Trợ lý tự ghi lại nhu cầu từ cuộc trò chuyện. Bạn sửa tay hoặc xoá ở
            đây, rồi xác nhận để tìm phòng.
          </p>
        </div>
        {session && (
          <button
            type="button"
            className="button small outline"
            onClick={() => openAssistant(session.session_id)}
          >
            <Icon name="sparkles" size={15} /> Mở cuộc trò chuyện
          </button>
        )}
      </div>
      <ErrorNotice error={error} onClose={() => setError(null)} />
      {notice && (
        <div className="notice success" role="status">
          <span>{notice}</span>
        </div>
      )}
      <div className="needs-split">
        <div className="needs-col">
          {session ? (
            <section className="panel">
              <div className="section-heading">
                <h2>Nhu cầu đang tìm</h2>
                {found?.entry && (
                  <span className="subtle">
                    Từ cuộc trò chuyện “{found.entry.title}” ·{" "}
                    {timeText(found.entry.last_at)}
                  </span>
                )}
              </div>
              <ProfileForm
                key={`${session.session_id}:${session.draft_revision}`}
                draft={session.draft}
                revision={session.draft_revision}
                confirmed={session.confirmed_profile}
                confirmedVersion={session.profile_version}
                busy={busy}
                onDirty={() => undefined}
                onSave={(values) =>
                  run(async () => {
                    const updated = await api.patch<Session>(
                      `/sessions/${session.session_id}/draft`,
                      {
                        expected_draft_revision: session.draft_revision,
                        set: values,
                        clear_fields: [],
                        remove_preferences: [],
                      },
                    );
                    setFound({ session: updated, entry: found?.entry ?? null });
                    setNotice("Đã lưu thay đổi nhu cầu.");
                  })
                }
                onConfirm={(profile) =>
                  run(async () => {
                    const sid = session.session_id;
                    const response = await api.post<Results>(
                      `/sessions/${sid}/confirm`,
                      {
                        expected_draft_revision: session.draft_revision,
                        profile,
                      },
                    );
                    // Ở lại trang này: hiện phòng phù hợp nhất ngay bên dưới.
                    const updated = await api.get<Session>(`/sessions/${sid}`);
                    sessionStorage.setItem(sessionKey, sid);
                    setFound({ session: updated, entry: found?.entry ?? null });
                    setResults(asResults(response));
                    // Màn hẹp xếp hai nửa chồng lên nhau: cuộn xuống kết quả.
                    if (window.innerWidth <= 1100)
                      requestAnimationFrame(() =>
                        document
                          .getElementById("needs-results")
                          ?.scrollIntoView({
                            behavior: "smooth",
                            block: "start",
                          }),
                      );
                  })
                }
              />
              <div className="needs-actions">
                <button
                  type="button"
                  className="button small outline"
                  disabled={busy}
                  onClick={() => {
                    if (
                      !window.confirm(
                        "Xoá toàn bộ nhu cầu trợ lý đã ghi trong cuộc trò chuyện này?",
                      )
                    )
                      return;
                    void run(async () => {
                      const cleared = await api.patch<Session>(
                        `/sessions/${session.session_id}/draft`,
                        {
                          expected_draft_revision: session.draft_revision,
                          set: {},
                          clear_fields: CLEAR_FIELDS,
                          remove_preferences: [],
                        },
                      );
                      setFound({
                        session: cleared,
                        entry: found?.entry ?? null,
                      });
                      setResults(null);
                      setNotice(
                        "Đã xoá nhu cầu. Bạn điền lại ở trên hoặc trò chuyện với trợ lý.",
                      );
                    });
                  }}
                >
                  Xoá nhu cầu này
                </button>
              </div>
            </section>
          ) : (
            <section className="panel">
              <h2>Chưa có nhu cầu đang tìm</h2>
              <p className="subtle">
                Kể cho trợ lý bạn muốn ở đâu, tầm bao nhiêu tiền; nhu cầu sẽ
                hiện ở đây để bạn sửa.
              </p>
              <button
                type="button"
                className="button small"
                onClick={() => navigate("/tro-ly-ai")}
              >
                <Icon name="sparkles" size={15} /> Hỏi trợ lý AI
              </button>
            </section>
          )}
          {memory?.consented && (
            <section className="panel">
              <h2>Trợ lý ghi nhớ giữa các lần trò chuyện</h2>
              <p className="subtle">
                Dùng để điền sẵn lần sau. Không gồm ngân sách, thu nhập hay điểm
                đến.
              </p>
              <MemoryList
                memory={memory}
                busy={busy}
                onDelete={(path) =>
                  void run(async () => {
                    await api.delete(path);
                    setMemory(await loadMemory());
                  })
                }
              />
            </section>
          )}
        </div>
        {/* Nửa phải: các căn phù hợp với nhu cầu đã xác nhận. Xác nhận ở nửa trái
          chạy lại vòng tìm và cập nhật nửa này, không chuyển sang màn trợ lý. */}
        <section className="panel needs-results" id="needs-results">
          <div className="section-heading">
            <h2>Phòng phù hợp nhất</h2>
            {results && <span className="subtle">Bấm thẻ để xem chi tiết</span>}
          </div>
          {results ? (
            <PublishedResults
              result={results}
              selected={[]}
              onOpenCard={(item) => navigate(`/tin/${item.room_id}`)}
            />
          ) : (
            <EmptyState
              title={session ? "Chưa có kết quả" : "Chưa có nhu cầu"}
              description={
                session
                  ? "Kiểm tra nhu cầu bên trái rồi bấm “Xác nhận & tìm phòng”, các căn phù hợp nhất sẽ hiện ở đây."
                  : "Khi trợ lý ghi được nhu cầu của bạn, các căn phù hợp sẽ hiện ở đây."
              }
              icon="home"
            />
          )}
        </section>
      </div>
    </div>
  );
}
