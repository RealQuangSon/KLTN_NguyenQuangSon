import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Api } from "../api";
import { ChatDock, openChat, relativeTime } from "../components/ChatDock";

const thread = (id: string, landlord: string, extra: unknown[] = []) => ({
  conversation: {
    id,
    renter_id: "renter",
    landlord_id: landlord,
    room_id: "r1",
    last_message_at: "2026-12-04T01:00:00Z",
    unread: 0,
    context: {
      room: {
        id: "r1",
        title: "Phòng gần chợ. Đang trống",
        area: "Q7",
        city: "TP.HCM",
      },
    },
  },
  messages: [
    {
      id: `${id}-m1`,
      sender_id: "system",
      sender_role: "system",
      body: "Khách bắt đầu trò chuyện.",
      created_at: "2026-12-04T01:00:00Z",
    },
    {
      id: `${id}-m2`,
      sender_id: landlord,
      sender_role: "owner",
      body: "Chào bạn",
      created_at: "2026-12-04T01:01:00Z",
    },
    ...extra,
  ],
});

afterEach(() => sessionStorage.clear());

function setup() {
  const api = new Api("t");
  const sent: unknown[] = [];
  vi.spyOn(api, "get").mockImplementation(async (path) => {
    const id = path.split("/")[2];
    return thread(id, id === "c1" ? "owner2" : "owner1", sent) as never;
  });
  const post = vi.spyOn(api, "post").mockImplementation(async (_path, body) => {
    const message = {
      id: `sent-${sent.length}`,
      sender_id: "renter",
      sender_role: "renter",
      body: (body as { body: string }).body,
      created_at: "2026-12-04T01:02:00Z",
    };
    sent.push(message);
    return message as never;
  });
  const onExpand = vi.fn();
  render(<ChatDock api={api} role="renter" onExpand={onExpand} />);
  return { post, onExpand };
}

it("openChat mở cửa sổ nổi, hiện tin hai bên và gửi được tin mới", async () => {
  const { post } = setup();
  expect(screen.queryByRole("dialog")).toBeNull();
  act(() => openChat("c1"));
  const win = await screen.findByRole("dialog", {
    name: "Chat với Chủ nhà owner2",
  });
  expect(await within(win).findByText("Chào bạn")).toBeInTheDocument();
  expect(within(win).getByText("Phòng gần chợ")).toBeInTheDocument();
  expect(within(win).getByText("Chào bạn").closest(".chat-line")).toHaveClass(
    "theirs",
  );
  const input = within(win).getByLabelText("Tin nhắn gửi Chủ nhà owner2");
  fireEvent.change(input, { target: { value: "Mai em qua xem nhé" } });
  fireEvent.submit(input.closest("form")!);
  expect(
    await within(win).findByText("Mai em qua xem nhé"),
  ).toBeInTheDocument();
  expect(post).toHaveBeenCalledWith("/conversations/c1/messages", {
    body: "Mai em qua xem nhé",
  });
  expect(
    within(win).getByText("Mai em qua xem nhé").closest(".chat-line"),
  ).toHaveClass("mine");
});

it("tối đa hai cửa sổ, thu nhỏ, đóng và mở rộng sang trang Tin nhắn", async () => {
  const { onExpand } = setup();
  act(() => openChat("c1"));
  act(() => openChat("c2"));
  act(() => openChat("c3"));
  await screen.findAllByRole("dialog", { name: /Chủ nhà owner1/ });
  expect(screen.getAllByRole("dialog")).toHaveLength(2);
  const win = screen.getAllByRole("dialog")[0];
  const title = within(win).getByRole("button", { expanded: true });
  fireEvent.click(title);
  expect(within(win).queryByRole("textbox")).toBeNull();
  fireEvent.click(within(win).getByRole("button", { expanded: false }));
  expect(within(win).getByRole("textbox")).toBeInTheDocument();
  fireEvent.click(
    within(win).getByRole("button", { name: "Mở trong trang Tin nhắn" }),
  );
  expect(onExpand).toHaveBeenCalledWith("c3");
  fireEvent.click(
    screen.getAllByRole("button", { name: "Đóng cửa sổ chat" })[0],
  );
  expect(screen.queryAllByRole("dialog")).toHaveLength(0);
});

it("thời gian tương đối gọn như Messenger", () => {
  const now = Date.parse("2026-12-04T10:00:00Z");
  expect(relativeTime("2026-12-04T09:59:40Z", now)).toBe("vừa xong");
  expect(relativeTime("2026-12-04T09:55:00Z", now)).toBe("5 phút");
  expect(relativeTime("2026-12-04T07:00:00Z", now)).toBe("3 giờ");
  expect(relativeTime("2026-12-02T10:00:00Z", now)).toBe("2 ngày");
});
