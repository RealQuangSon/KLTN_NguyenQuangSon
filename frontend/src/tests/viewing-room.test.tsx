import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { Api } from "../api";
import {
  NotificationBell,
  VIEWING_ROOM_EVENT,
} from "../components/NotificationBell";
import { ViewingList } from "../components/ViewingPanel";
import { RouterProvider } from "../router";
import type { Viewing } from "../types";

// 04/12: xem trực tuyến do chủ nhà mở phòng; khách chờ tới khi phòng mở và
// nhận thẻ nổi "Vào phòng ngay" ngay lúc đó.
const viewing = (meeting_open: boolean) =>
  ({
    id: "v1",
    room_id: "r1",
    room_title: "Phòng gần chợ",
    requested_at: "2026-12-06T12:00:00Z",
    status: "confirmed",
    mode: "online",
    handler: "landlord",
    meeting_url: "https://jitsi.riot.im/homematch-v1",
    meeting_open,
  }) as unknown as Viewing;

afterEach(() => vi.useRealTimers());

it("khách chờ chủ nhà mở phòng, phòng mở thì có nút vào ngay", () => {
  const { rerender } = render(<ViewingList items={[viewing(false)]} />, {
    wrapper: RouterProvider,
  });
  expect(
    screen.getByRole("button", { name: /Chờ chủ nhà mở phòng/ }),
  ).toBeDisabled();
  expect(
    screen.getByText(/Bạn nhận thông báo ngay lúc đó/),
  ).toBeInTheDocument();
  rerender(<ViewingList items={[viewing(true)]} />);
  expect(screen.getByRole("link", { name: /Vào phòng ngay/ })).toHaveAttribute(
    "href",
    "https://jitsi.riot.im/homematch-v1",
  );
});

it("chủ nhà thấy nút mở phòng và bấm thì gọi join", () => {
  const onJoin = vi.fn();
  render(<ViewingList items={[viewing(false)]} manager onJoin={onJoin} />, {
    wrapper: RouterProvider,
  });
  const open = screen.getByRole("link", { name: /Mở phòng xem trực tuyến/ });
  open.addEventListener("click", (event) => event.preventDefault());
  fireEvent.click(open);
  expect(onJoin).toHaveBeenCalledWith("v1");
});

it("chuông bật thẻ nổi khi chủ nhà mở phòng và báo danh sách đọc lại", async () => {
  const api = new Api("t");
  const note = {
    id: "n1",
    kind: "viewing_joined",
    title: "Chủ nhà đã mở phòng xem trực tuyến",
    body: "Phòng gần chợ · lịch 19:00 06/12: bấm để vào phòng ngay.",
    link: "https://jitsi.riot.im/homematch-0e6c7a4e-1111-4222-8333-944455556666",
    created_at: new Date().toISOString(),
    read_at: null,
  };
  vi.spyOn(api, "get").mockResolvedValue({ unread: 1, items: [note] } as never);
  const post = vi.spyOn(api, "post").mockResolvedValue({} as never);
  const opened = vi.spyOn(window, "open").mockReturnValue(null);
  const heard = vi.fn();
  window.addEventListener(VIEWING_ROOM_EVENT, heard);
  render(<NotificationBell api={api} onNavigate={() => {}} />);
  const toast = await screen.findByRole("alert");
  expect(toast).toHaveTextContent("Chủ nhà đã mở phòng xem trực tuyến");
  expect(heard).toHaveBeenCalledTimes(1);
  await act(async () => {
    fireEvent.click(screen.getByRole("button", { name: "Vào phòng ngay" }));
  });
  expect(opened).toHaveBeenCalledWith(note.link, "_blank", "noopener");
  expect(post).toHaveBeenCalledWith("/notifications/n1/read", {});
  expect(post).toHaveBeenCalledWith(
    "/viewings/0e6c7a4e-1111-4222-8333-944455556666/join",
    {},
  );
  expect(screen.queryByRole("alert")).toBeNull();
  window.removeEventListener(VIEWING_ROOM_EVENT, heard);
});
