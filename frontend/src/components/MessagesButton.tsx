import { useCallback, useEffect, useRef, useState } from "react";
import type { Api } from "../api";
import type { Role } from "../types";
import { Icon } from "./Shared";
import {
  chatPartner,
  mineRole,
  openChat,
  relativeTime,
  roomLine,
  type ChatConversation,
} from "./ChatDock";

// Nút tin nhắn cạnh chuông thông báo, kiểu Messenger: bấm hiện danh sách cuộc
// trò chuyện (chưa đọc in đậm, có chấm), bấm một cuộc thì mở cửa sổ chat nổi ở
// góc dưới; "Xem tất cả" mở trang /tin-nhan. Số trên nút là tin chưa đọc (cuộc
// trò chuyện chủ nhà chưa mở lần nào cũng tính), đọc lại mỗi 30 giây và ngay
// khi một thread vừa đọc xong (sự kiện INBOX_READ_EVENT). Tin nhắn không đi qua
// chuông.
// Admin không đọc chat riêng giữa khách và chủ nhà, nên với admin nút này mở
// hàng "Yêu cầu hỗ trợ" (khách nhờ người thật) và đếm yêu cầu chưa ai nhận.
export const INBOX_READ_EVENT = "homematch:inbox-read";
const POLL_MS = 30000;

export function MessagesButton({
  api,
  active,
  onOpen,
  admin = false,
  role = "renter",
}: {
  api: Api;
  active: boolean;
  onOpen: () => void;
  admin?: boolean;
  role?: Role;
}) {
  const [unread, setUnread] = useState(0);
  const [open, setOpen] = useState(false);
  const live = useRef(true);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const load = useCallback(async () => {
    try {
      if (admin) {
        const data = await api.get<{ support_waiting?: number }>(
          "/admin/queue-counts",
        );
        if (live.current) setUnread(data.support_waiting ?? 0);
      } else {
        const data = await api.get<{ unread?: number }>(
          "/conversations/unread",
        );
        if (live.current) setUnread(data.unread ?? 0);
      }
    } catch {
      // Phụ trợ như chuông: lỗi đọc không chặn màn chính.
    }
  }, [api, admin]);
  useEffect(() => {
    live.current = true;
    void load();
    const timer = window.setInterval(() => void load(), POLL_MS);
    const onRead = () => void load();
    window.addEventListener(INBOX_READ_EVENT, onRead);
    return () => {
      live.current = false;
      window.clearInterval(timer);
      window.removeEventListener(INBOX_READ_EVENT, onRead);
    };
  }, [load]);
  useEffect(() => {
    if (!open) return;
    const onPointer = (event: MouseEvent) => {
      if (!root.current?.contains(event.target as Node)) setOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setOpen(false);
      button.current?.focus();
    };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);
  const label = admin
    ? `Yêu cầu hỗ trợ (${unread} đang chờ)`
    : `Tin nhắn (${unread} chưa đọc)`;
  return (
    <div className="notification-bell messages-menu" ref={root}>
      <button
        ref={button}
        type="button"
        className={`nav-link nav-bell nav-messages${active || open ? " open" : ""}`}
        aria-label={label}
        aria-current={active ? "page" : undefined}
        aria-expanded={admin ? undefined : open}
        aria-haspopup={admin ? undefined : "dialog"}
        title={admin ? "Yêu cầu hỗ trợ" : "Tin nhắn"}
        onClick={admin ? onOpen : () => setOpen((value) => !value)}
      >
        <Icon name="chat" size={20} />
        <span className="nav-label">{admin ? "Hỗ trợ" : "Tin nhắn"}</span>
        {unread > 0 && (
          <span className="bell-count">{unread > 99 ? "99+" : unread}</span>
        )}
      </button>
      {open && !admin && (
        <ChatList
          api={api}
          role={role}
          onPick={(id) => {
            setOpen(false);
            openChat(id);
          }}
          onSeeAll={() => {
            setOpen(false);
            onOpen();
          }}
        />
      )}
    </div>
  );
}

function ChatList({
  api,
  role,
  onPick,
  onSeeAll,
}: {
  api: Api;
  role: Role;
  onPick: (id: string) => void;
  onSeeAll: () => void;
}) {
  const [items, setItems] = useState<ChatConversation[] | null>(null);
  const [onlyUnread, setOnlyUnread] = useState(false);
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    let alive = true;
    api
      .get<ChatConversation[]>("/conversations")
      .then((list) => alive && setItems(list))
      .catch(() => alive && setFailed(true));
    return () => {
      alive = false;
    };
  }, [api]);
  const mine = mineRole(role);
  const shown = (items ?? []).filter((item) => !onlyUnread || item.unread > 0);
  return (
    <div
      className="notification-panel chat-list-panel"
      role="dialog"
      aria-label="Đoạn chat"
    >
      <div className="chat-list-head">
        <strong>Đoạn chat</strong>
        <button type="button" className="text-button" onClick={onSeeAll}>
          Xem tất cả
        </button>
      </div>
      <div
        className="segmented chat-list-filter"
        role="group"
        aria-label="Lọc đoạn chat"
      >
        <button
          type="button"
          className={onlyUnread ? "choice" : "choice active"}
          aria-pressed={!onlyUnread}
          onClick={() => setOnlyUnread(false)}
        >
          Tất cả
        </button>
        <button
          type="button"
          className={onlyUnread ? "choice active" : "choice"}
          aria-pressed={onlyUnread}
          onClick={() => setOnlyUnread(true)}
        >
          Chưa đọc
        </button>
      </div>
      {failed ? (
        <p className="subtle">Chưa tải được danh sách chat.</p>
      ) : items === null ? (
        <p className="subtle">Đang tải…</p>
      ) : shown.length === 0 ? (
        <p className="subtle">
          {onlyUnread
            ? "Không có đoạn chat chưa đọc."
            : role === "owner"
              ? "Chưa có khách nào nhắn tin."
              : "Chưa có đoạn chat. Bấm “Chat với chủ nhà” ở một phòng để bắt đầu."}
        </p>
      ) : (
        <ul className="chat-list">
          {shown.map((item) => {
            const last = item.last_message;
            const preview = last
              ? `${last.sender_role === mine ? "Bạn: " : ""}${last.body}`
              : "Chưa có tin nhắn";
            const fresh = item.unread > 0;
            return (
              <li key={item.id}>
                <button
                  type="button"
                  className={`chat-list-item${fresh ? " is-unread" : ""}`}
                  onClick={() => onPick(item.id)}
                  aria-label={`${chatPartner(item, role)}, ${roomLine(item)}${fresh ? `, ${item.unread} chưa đọc` : ""}: ${preview}`}
                >
                  <span className="chat-avatar" aria-hidden="true">
                    <Icon name={role === "owner" ? "user" : "home"} size={18} />
                  </span>
                  <span className="chat-list-text">
                    <span className="chat-list-top">
                      <strong>{chatPartner(item, role)}</strong>
                      <small>
                        {relativeTime(last?.created_at ?? item.last_message_at)}
                      </small>
                    </span>
                    <span className="chat-list-room">{roomLine(item)}</span>
                    <span className="chat-list-preview">{preview}</span>
                  </span>
                  {fresh && (
                    <span className="chat-list-dot" aria-hidden="true" />
                  )}
                </button>
              </li>
            );
          })}
        </ul>
      )}
    </div>
  );
}
