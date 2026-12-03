import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { Api } from "../api";
import { AdminWorkspace } from "../pages/AdminWorkspace";
import { RouterProvider } from "../router";

// Admin có cùng những thứ các vai khác vừa có: hàng thẻ số liệu sáng màu khi
// có việc, lọc lịch trực tuyến, và bấm vào phòng họp thì khách được báo.
const soon = new Date(Date.now() + 10 * 60 * 1000).toISOString();
const queue = [
  {
    id: "v-online",
    room_id: "chotot-1",
    room_title: "Phòng gần chợ",
    requested_at: soon,
    status: "confirmed",
    mode: "online",
    meeting_url: "https://jitsi.riot.im/homematch-v-online",
    handler: "concierge",
    source_url: null,
  },
  {
    id: "v-offline",
    room_id: "chotot-2",
    room_title: "Phòng cạnh công viên",
    requested_at: soon,
    status: "requested",
    mode: "offline",
    meeting_url: null,
    handler: "concierge",
    source_url: null,
  },
];
const counts = {
  support_waiting: 1,
  support_open: 2,
  landlord_applications: 0,
  listing_reports: 3,
  concierge_pending: 1,
};

function setup() {
  const api = new Api("t");
  vi.spyOn(api, "get").mockImplementation(async (path) =>
    path === "/admin/viewings"
      ? (queue as never)
      : path === "/admin/queue-counts"
        ? (counts as never)
        : ({} as never),
  );
  const post = vi.spyOn(api, "post").mockResolvedValue({} as never);
  render(<AdminWorkspace api={api} section="dieu-phoi" />, {
    wrapper: RouterProvider,
  });
  return { post };
}

it("hàng thẻ việc đang chờ: số > 0 sáng màu, thẻ là liên kết tới đúng mục", async () => {
  setup();
  const stats = screen.getByRole("navigation", { name: "Việc đang chờ" });
  const support = await within(stats).findByRole("link", {
    name: /Yêu cầu hỗ trợ chưa xong\s*2/,
  });
  expect(support).toHaveAttribute("href", "/quan-tri/ho-tro");
  expect(support).toHaveClass("is-active");
  const applications = within(stats).getByRole("link", {
    name: /Hồ sơ chủ nhà chờ duyệt\s*0/,
  });
  expect(applications).not.toHaveClass("is-active");
  expect(
    within(stats).getByRole("link", { name: /Lịch điều phối chờ xác nhận/ }),
  ).toHaveAttribute("aria-current", "page");
});

it("lọc Trực tuyến chỉ còn lịch online; vào phòng họp thì gọi join để báo khách", async () => {
  const { post } = setup();
  expect(
    (await screen.findAllByText("Phòng cạnh công viên")).length,
  ).toBeGreaterThan(0);
  fireEvent.click(screen.getByRole("button", { name: "Trực tuyến" }));
  expect(screen.queryAllByText("Phòng cạnh công viên")).toHaveLength(0);
  const join = screen.getByRole("link", { name: /Vào phòng xem trực tuyến/ });
  expect(join).toHaveAttribute(
    "title",
    "Khách sẽ nhận thông báo khi bạn vào phòng",
  );
  join.addEventListener("click", (event) => event.preventDefault());
  fireEvent.click(join);
  expect(post).toHaveBeenCalledWith("/viewings/v-online/join", {});
});
