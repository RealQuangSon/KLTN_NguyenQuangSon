import { useCallback, useEffect, useRef, useState } from "react";
import type { Api } from "../api";
import { Icon } from "./Shared";
// Thông báo trong ứng dụng: nhắc lịch, bên kia đã vào phòng xem trực tuyến, danh
// sách phòng sẵn sàng, phòng đổi trạng thái/giá, gợi ý tương đương. Tin nhắn KHÔNG
// đi qua đây (nút tin nhắn riêng, MessagesButton). Đọc lại mỗi 30 giây.
// Nút nằm trên topbar (placement "topbar", bảng mở dạng dropdown dưới nút) hoặc
// chân thanh điều hướng (mặc định, bảng mở cạnh nút theo đáy nút); đóng khi bấm
// ra ngoài hoặc nhấn Esc.
// 04/12: thông báo "đã mở phòng / đã vào phòng xem trực tuyến" còn bật lên
// thành một thẻ nổi có nút vào phòng, vì người nhận đang chờ đúng lúc đó; chuông
// cũng phát sự kiện VIEWING_ROOM_EVENT để danh sách lịch tự đọc lại.
export const VIEWING_ROOM_EVENT = "homematch:viewing-room";
const ROOM_KIND = "viewing_joined";
// Thẻ nổi chỉ hiện cho thông báo chưa đọc còn mới (mở trang sau 2 giờ thì thôi).
const ROOM_FRESH_MS = 2 * 60 * 60 * 1000;
interface Item {
  id: string;
  kind: string;
  title: string;
  body: string;
  link: string | null;
  created_at: string;
  read_at: string | null;
}
const POLL_MS = 15000;
export function NotificationBell({
  api,
  onNavigate,
  placement = "sidebar",
}: {
  api: Api;
  onNavigate: (path: string) => void;
  placement?: "sidebar" | "topbar";
}) {
  const [state, setState] = useState<{ unread: number; items: Item[] }>({
    unread: 0,
    items: [],
  });
  const [open, setOpen] = useState(false);
  const [toast, setToast] = useState<Item | null>(null);
  const seen = useRef<Set<string>>(new Set());
  const [anchorBottom, setAnchorBottom] = useState(16);
  const live = useRef(true);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const load = useCallback(async () => {
    try {
      const data = await api.get<{ unread?: number; items?: Item[] }>(
        "/notifications",
      );
      if (!live.current) return;
      const items = data.items ?? [];
      setState({ unread: data.unread ?? 0, items });
      const fresh = items.filter(
        (item) =>
          item.kind === ROOM_KIND &&
          !item.read_at &&
          !seen.current.has(item.id) &&
          Date.now() - Date.parse(item.created_at) < ROOM_FRESH_MS,
      );
      items.forEach((item) => seen.current.add(item.id));
      if (fresh.length) {
        setToast(fresh[0]);
        window.dispatchEvent(new CustomEvent(VIEWING_ROOM_EVENT));
      }
    } catch {
      // Thông báo là phụ trợ: lỗi đọc không chặn màn chính.
    }
  }, [api]);
  useEffect(() => {
    live.current = true;
    void load();
    const timer = window.setInterval(() => void load(), POLL_MS);
    return () => {
      live.current = false;
      window.clearInterval(timer);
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
  const toggle = () => {
    // Chỉ cần khoảng cách tới đáy màn khi bảng neo theo đáy (chế độ sidebar).
    if (placement === "sidebar" && !open && button.current) {
      const rect = button.current.getBoundingClientRect();
      setAnchorBottom(Math.max(12, window.innerHeight - rect.bottom));
    }
    setOpen(!open);
  };
  const markAll = async () => {
    try {
      const data = await api.post<{ unread: number; items: Item[] }>(
        "/notifications/read",
        {},
      );
      setState({ unread: data.unread ?? 0, items: data.items ?? [] });
    } catch {
      /* giữ trạng thái hiện tại */
    }
  };
  const joinFromToast = (item: Item) => {
    setToast(null);
    void api.post(`/notifications/${item.id}/read`, {}).catch(() => {});
    if (item.link?.startsWith("https://"))
      window.open(item.link, "_blank", "noopener");
    // Khách vào từ thẻ nổi thì chủ nhà cũng được báo như bấm trên thẻ lịch.
    const viewingId = item.link?.match(/homematch-([0-9a-f-]{36})$/)?.[1];
    if (viewingId)
      void api.post(`/viewings/${viewingId}/join`, {}).catch(() => {});
  };
  return (
    <div className="notification-bell" ref={root}>
      {toast && (
        <div className="room-toast" role="alert">
          <span className="room-toast-icon">
            <Icon name="video" size={18} />
          </span>
          <div className="room-toast-text">
            <strong>{toast.title}</strong>
            <span>{toast.body}</span>
          </div>
          <div className="room-toast-actions">
            <button
              type="button"
              className="button small"
              onClick={() => joinFromToast(toast)}
            >
              Vào phòng ngay
            </button>
            <button
              type="button"
              className="text-button"
              onClick={() => setToast(null)}
            >
              Để sau
            </button>
          </div>
        </div>
      )}
      <button
        ref={button}
        type="button"
        className={open ? "nav-link nav-bell open" : "nav-link nav-bell"}
        aria-label={`Thông báo (${state.unread} chưa đọc)`}
        aria-expanded={open}
        onClick={toggle}
      >
        <Icon name="bell" size={20} />
        <span className="nav-label">Thông báo</span>
        {state.unread > 0 && <span className="bell-count">{state.unread}</span>}
      </button>
      {open && (
        <div
          className={
            placement === "topbar"
              ? "notification-panel"
              : "notification-panel side"
          }
          role="dialog"
          aria-label="Thông báo"
          style={
            placement === "sidebar"
              ? ({
                  "--anchor-bottom": `${anchorBottom}px`,
                } as React.CSSProperties)
              : undefined
          }
        >
          <div className="section-heading">
            <strong>Thông báo</strong>
            <button className="text-button" onClick={() => void markAll()}>
              Đánh dấu đã đọc
            </button>
          </div>
          {state.items.length === 0 ? (
            <p className="subtle">Chưa có thông báo.</p>
          ) : (
            <ul>
              {state.items.map((item) => (
                <li key={item.id} className={item.read_at ? "" : "unread"}>
                  <button
                    className="text-button"
                    onClick={() => {
                      setOpen(false);
                      void api
                        .post(`/notifications/${item.id}/read`, {})
                        .catch(() => {});
                      // Link ngoài (phòng họp xem trực tuyến) mở tab mới;
                      // link trong ứng dụng đi qua router.
                      if (item.link?.startsWith("https://"))
                        window.open(item.link, "_blank", "noopener");
                      else if (item.link) onNavigate(item.link);
                    }}
                  >
                    <strong>{item.title}</strong>
                    <span>{item.body}</span>
                    <small>
                      {new Intl.DateTimeFormat("vi-VN", {
                        dateStyle: "short",
                        timeStyle: "short",
                      }).format(new Date(item.created_at))}
                    </small>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
