import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { Api } from "../api";
import { INBOX_READ_EVENT, MessagesButton } from "../components/MessagesButton";
import { OPEN_CHAT_EVENT } from "../components/ChatDock";

const minutesAgo = (n: number) =>
  new Date(Date.now() - n * 60 * 1000).toISOString();
const conversations = [
  {
    id: "c-new",
    renter_id: "renter",
    landlord_id: "owner2",
    room_id: "r1",
    last_message_at: minutesAgo(5),
    unread: 2,
    last_message: {
      sender_role: "owner",
      body: "Chiều nay xem được nhé",
      created_at: minutesAgo(5),
    },
    context: {
      room: {
        id: "r1",
        title: "Phòng gần chợ. Đang trống",
        area: "Q7",
        city: "TP.HCM",
      },
    },
  },
  {
    id: "c-old",
    renter_id: "renter",
    landlord_id: "owner1",
    room_id: "r2",
    last_message_at: minutesAgo(180),
    unread: 0,
    last_message: {
      sender_role: "renter",
      body: "Cảm ơn anh",
      created_at: minutesAgo(180),
    },
    context: {
      room: { id: "r2", title: "Studio Cầu Giấy", area: "", city: "Hà Nội" },
    },
  },
];

function mockApi(unread: number[] = [3, 0]) {
  const api = new Api("t");
  const get = vi
    .spyOn(api, "get")
    .mockImplementation(async (path) =>
      path === "/conversations"
        ? (conversations as never)
        : ({ unread: unread.shift() ?? 0 } as never),
    );
  return { api, get };
}

it("nút tin nhắn hiện số chưa đọc và đếm lại khi một thread vừa đọc", async () => {
  const { api, get } = mockApi();
  render(<MessagesButton api={api} active={false} onOpen={vi.fn()} />);
  const button = await screen.findByRole("button", {
    name: "Tin nhắn (3 chưa đọc)",
  });
  expect(button).toHaveTextContent("3");
  await act(async () => {
    window.dispatchEvent(new Event(INBOX_READ_EVENT));
  });
  expect(
    await screen.findByRole("button", { name: "Tin nhắn (0 chưa đọc)" }),
  ).toBeInTheDocument();
  expect(get).toHaveBeenCalledWith("/conversations/unread");
});

it("bấm icon hiện danh sách chat như Messenger: chưa đọc in đậm, bấm một cuộc mở cửa sổ chat", async () => {
  const { api } = mockApi();
  const onOpen = vi.fn();
  const opened: string[] = [];
  const onChat = (event: Event) =>
    opened.push((event as CustomEvent<string>).detail);
  window.addEventListener(OPEN_CHAT_EVENT, onChat);
  render(
    <MessagesButton api={api} role="renter" active={false} onOpen={onOpen} />,
  );
  const button = await screen.findByRole("button", { name: /^Tin nhắn/ });
  fireEvent.click(button);
  expect(button).toHaveAttribute("aria-expanded", "true");
  const panel = screen.getByRole("dialog", { name: "Đoạn chat" });
  const fresh = await within(panel).findByRole("button", {
    name: /Chủ nhà owner2, Phòng gần chợ, 2 chưa đọc: Chiều nay xem được nhé/,
  });
  expect(fresh).toHaveClass("is-unread");
  expect(fresh).toHaveTextContent("5 phút");
  // Tin của chính mình có tiền tố "Bạn:".
  expect(
    within(panel).getByRole("button", { name: /Bạn: Cảm ơn anh/ }),
  ).not.toHaveClass("is-unread");
  fireEvent.click(within(panel).getByRole("button", { name: "Chưa đọc" }));
  expect(within(panel).queryByText(/Cảm ơn anh/)).toBeNull();
  fireEvent.click(fresh);
  expect(opened).toEqual(["c-new"]);
  expect(screen.queryByRole("dialog", { name: "Đoạn chat" })).toBeNull();
  // "Xem tất cả" vẫn mở trang Tin nhắn đầy đủ.
  fireEvent.click(button);
  fireEvent.click(screen.getByRole("button", { name: "Xem tất cả" }));
  expect(onOpen).toHaveBeenCalled();
  window.removeEventListener(OPEN_CHAT_EVENT, onChat);
});

it("với admin, nút cạnh chuông mở Yêu cầu hỗ trợ và đếm yêu cầu chưa ai nhận", async () => {
  const api = new Api("t");
  const get = vi
    .spyOn(api, "get")
    .mockImplementation(async () => ({ support_waiting: 2 }) as never);
  const onOpen = vi.fn();
  render(<MessagesButton api={api} admin active={false} onOpen={onOpen} />);
  const button = await screen.findByRole("button", {
    name: "Yêu cầu hỗ trợ (2 đang chờ)",
  });
  fireEvent.click(button);
  expect(onOpen).toHaveBeenCalled();
  expect(get).toHaveBeenCalledWith("/admin/queue-counts");
  expect(get).not.toHaveBeenCalledWith("/conversations/unread");
});
