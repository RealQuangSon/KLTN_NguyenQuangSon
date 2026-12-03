import { useCallback, useEffect, useRef, useState } from "react";
import type { Api } from "../api";
import type { Role } from "../types";
import { Icon } from "./Shared";
import { INBOX_READ_EVENT } from "./MessagesButton";

// Chat kiểu Messenger cho người thuê và chủ nhà: bấm một cuộc trò chuyện (ở
// danh sách xổ xuống của nút tin nhắn, hoặc nút "Chat với chủ nhà") thì mở một
// cửa sổ nổi ở góc dưới, không rời trang đang xem. Trang /tin-nhan vẫn còn để
// xem đầy đủ (ngữ cảnh chuyển giao, nhu cầu của khách).
export const OPEN_CHAT_EVENT = "homematch:open-chat";
const STORE_KEY = "homematch.chatDock";
const POLL_MS = 5000;
const MAX_DESKTOP = 2;

export interface ChatConversation {
  id: string;
  renter_id: string;
  landlord_id: string;
  room_id: string | null;
  last_message_at: string;
  unread: number;
  last_message?: {
    sender_role: string;
    body: string;
    created_at: string;
  } | null;
  context: {
    room?: { id: string; title: string; area: string; city: string };
  };
}
interface ChatMessage {
  id: string;
  sender_id: string;
  sender_role: string;
  body: string;
  created_at: string;
}

/** Mở cửa sổ chat cho một cuộc trò chuyện từ bất kỳ đâu trong ứng dụng. */
export const openChat = (id: string) =>
  window.dispatchEvent(new CustomEvent(OPEN_CHAT_EVENT, { detail: id }));

export const chatPartner = (item: ChatConversation, role: Role) =>
  role === "owner" ? `Khách ${item.renter_id}` : `Chủ nhà ${item.landlord_id}`;

export const roomLine = (item: ChatConversation) =>
  item.context.room?.title.split(". ")[0] || "Trao đổi chung";

/** "vừa xong", "5 phút", "3 giờ", "2 ngày", rồi ngày tháng. */
export function relativeTime(iso: string, now = Date.now()) {
  const minutes = Math.floor((now - new Date(iso).getTime()) / 60000);
  if (minutes < 1) return "vừa xong";
  if (minutes < 60) return `${minutes} phút`;
  if (minutes < 60 * 24) return `${Math.floor(minutes / 60)} giờ`;
  if (minutes < 60 * 24 * 7) return `${Math.floor(minutes / 1440)} ngày`;
  return new Intl.DateTimeFormat("vi-VN", {
    day: "numeric",
    month: "numeric",
  }).format(new Date(iso));
}

export const mineRole = (role: Role) => (role === "owner" ? "owner" : "renter");

type Win = { id: string; minimized: boolean };
const readStore = (): Win[] => {
  try {
    const raw = JSON.parse(sessionStorage.getItem(STORE_KEY) || "[]");
    return Array.isArray(raw)
      ? raw.filter((w) => typeof w?.id === "string").slice(0, MAX_DESKTOP)
      : [];
  } catch {
    return [];
  }
};
const narrow = () =>
  typeof window.matchMedia === "function" &&
  window.matchMedia("(max-width: 720px)").matches;

export function ChatDock({
  api,
  role,
  onExpand,
  besideCopilot = false,
}: {
  api: Api;
  role: Role;
  onExpand: (id: string) => void;
  besideCopilot?: boolean;
}) {
  const [wins, setWins] = useState<Win[]>(readStore);
  useEffect(() => {
    sessionStorage.setItem(STORE_KEY, JSON.stringify(wins));
  }, [wins]);
  useEffect(() => {
    const onOpen = (event: Event) => {
      const id = (event as CustomEvent<string>).detail;
      if (!id) return;
      // Cửa sổ vừa mở đứng sát mép phải; điện thoại chỉ một cửa sổ.
      const limit = narrow() ? 1 : MAX_DESKTOP;
      setWins((current) =>
        [{ id, minimized: false }, ...current.filter((w) => w.id !== id)].slice(
          0,
          limit,
        ),
      );
    };
    window.addEventListener(OPEN_CHAT_EVENT, onOpen);
    return () => window.removeEventListener(OPEN_CHAT_EVENT, onOpen);
  }, []);
  if (!wins.length) return null;
  return (
    <div className={`chat-dock${besideCopilot ? " beside-copilot" : ""}`}>
      {wins.map((win) => (
        <ChatWindow
          key={win.id}
          api={api}
          role={role}
          id={win.id}
          minimized={win.minimized}
          onToggle={() =>
            setWins((current) =>
              current.map((w) =>
                w.id === win.id ? { ...w, minimized: !w.minimized } : w,
              ),
            )
          }
          onClose={() =>
            setWins((current) => current.filter((w) => w.id !== win.id))
          }
          onExpand={() => {
            setWins((current) => current.filter((w) => w.id !== win.id));
            onExpand(win.id);
          }}
        />
      ))}
    </div>
  );
}

function ChatWindow({
  api,
  role,
  id,
  minimized,
  onToggle,
  onClose,
  onExpand,
}: {
  api: Api;
  role: Role;
  id: string;
  minimized: boolean;
  onToggle: () => void;
  onClose: () => void;
  onExpand: () => void;
}) {
  const [conversation, setConversation] = useState<ChatConversation | null>(
    null,
  );
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const live = useRef(true);
  const list = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const load = useCallback(async () => {
    try {
      const thread = await api.get<{
        conversation: ChatConversation;
        messages: ChatMessage[];
      }>(`/conversations/${id}/messages`);
      if (!live.current) return;
      setConversation(thread.conversation);
      setMessages(thread.messages);
      // Mở thread là máy chủ đánh dấu đã đọc: nút tin nhắn đếm lại.
      window.dispatchEvent(new Event(INBOX_READ_EVENT));
    } catch (err) {
      if (live.current) setError((err as Error).message);
    }
  }, [api, id]);
  useEffect(() => {
    live.current = true;
    return () => {
      live.current = false;
    };
  }, []);
  useEffect(() => {
    // Thu nhỏ thì không đọc thread (đọc là đánh dấu đã đọc).
    if (minimized) return;
    void load();
    const timer = window.setInterval(() => void load(), POLL_MS);
    return () => window.clearInterval(timer);
  }, [load, minimized]);
  useEffect(() => {
    if (!minimized) input.current?.focus();
  }, [minimized]);
  useEffect(() => {
    const box = list.current;
    if (box) box.scrollTop = box.scrollHeight;
  }, [messages.length, minimized]);
  const send = async () => {
    const body = text.trim();
    if (!body || busy) return;
    setBusy(true);
    setError(null);
    try {
      const message = await api.post<ChatMessage>(
        `/conversations/${id}/messages`,
        { body },
      );
      setText("");
      setMessages((current) => (message?.id ? [...current, message] : current));
      void load();
    } catch (err) {
      setError((err as Error).message);
    } finally {
      setBusy(false);
      input.current?.focus();
    }
  };
  const name = conversation ? chatPartner(conversation, role) : "Tin nhắn";
  const mine = mineRole(role);
  return (
    <section
      className={`chat-window${minimized ? " is-minimized" : ""}`}
      role="dialog"
      aria-label={`Chat với ${name}`}
      onKeyDown={(event) => {
        if (event.key === "Escape") onClose();
      }}
    >
      <header className="chat-window-head">
        <button
          type="button"
          className="chat-window-title"
          onClick={onToggle}
          aria-expanded={!minimized}
          title={minimized ? "Mở lại" : "Thu nhỏ"}
        >
          <span className="chat-avatar" aria-hidden="true">
            <Icon name={role === "owner" ? "user" : "home"} size={16} />
          </span>
          <span className="chat-window-name">
            <strong>{name}</strong>
            {conversation && <small>{roomLine(conversation)}</small>}
          </span>
        </button>
        <button
          type="button"
          className="chat-window-icon"
          onClick={onExpand}
          aria-label="Mở trong trang Tin nhắn"
          title="Mở trong trang Tin nhắn"
        >
          <Icon name="expand" size={15} />
        </button>
        <button
          type="button"
          className="chat-window-icon"
          onClick={onClose}
          aria-label="Đóng cửa sổ chat"
          title="Đóng"
        >
          <Icon name="close" size={16} />
        </button>
      </header>
      {!minimized && (
        <>
          <div className="chat-window-body" ref={list} aria-live="polite">
            {!conversation && !error && (
              <p className="chat-window-note">Đang tải…</p>
            )}
            {messages.map((message) => (
              <div
                key={message.id}
                className={`chat-line ${message.sender_role === "system" ? "system" : message.sender_role === mine ? "mine" : "theirs"}`}
              >
                <p
                  title={new Intl.DateTimeFormat("vi-VN", {
                    timeStyle: "short",
                    dateStyle: "short",
                  }).format(new Date(message.created_at))}
                >
                  {message.body}
                </p>
              </div>
            ))}
          </div>
          {error && (
            <p className="chat-window-error" role="alert">
              {error}
            </p>
          )}
          <form
            className="chat-window-composer"
            onSubmit={(event) => {
              event.preventDefault();
              void send();
            }}
          >
            <label className="sr-only" htmlFor={`chat-input-${id}`}>
              Tin nhắn gửi {name}
            </label>
            <input
              id={`chat-input-${id}`}
              ref={input}
              value={text}
              maxLength={2000}
              placeholder="Aa"
              autoComplete="off"
              onChange={(event) => setText(event.target.value)}
            />
            <button
              type="submit"
              className="chat-window-send"
              disabled={busy || !text.trim()}
              aria-label="Gửi"
              title="Gửi"
            >
              <Icon name="send" size={17} />
            </button>
          </form>
        </>
      )}
    </section>
  );
}
