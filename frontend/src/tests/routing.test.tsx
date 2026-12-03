import { act, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import App from "../App";
const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
const actor = (id: string, role: string) => ({ id, role });
function stubSession(
  jsonFetch: (url: string, options?: RequestInit) => Promise<Response>,
) {
  const calls: Array<{ url: string; method: string }> = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, options?: RequestInit) => {
      calls.push({ url, method: options?.method || "GET" });
      return jsonFetch(url, options);
    }),
  );
  return calls;
}
it("opens a renter deep link directly, navigates by links and returns via browser back", async () => {
  sessionStorage.setItem("homematch.token", "token-r");
  window.history.replaceState(null, "", "/nguoi-thue/lich-xem");
  const calls = stubSession(async (url) => {
    if (url.endsWith("/auth/me")) return json(actor("renter", "renter"));
    if (url.endsWith("/viewings")) return json([]);
    return json([]);
  });
  render(<App />);
  // Đủ thời gian cho boot gate /auth/me trước khi màn hình xuất hiện.
  await screen.findByRole(
    "heading",
    { name: "Lịch xem phòng" },
    { timeout: 4000 },
  );
  // Effect mount có thể chạy sau commit DOM, nên đợi đúng lời gọi dữ liệu
  // thay vì khẳng định ngay khi tiêu đề xuất hiện.
  await waitFor(
    () =>
      expect(calls.some((call) => call.url.endsWith("/viewings"))).toBe(true),
    { timeout: 4000 },
  );
  expect(
    screen.queryByRole("link", { name: "Khách tiềm năng" }),
  ).not.toBeInTheDocument();
  const user = userEvent.setup();
  // Trợ lý AI là màn riêng: không còn trong sidebar, mở bằng nút topbar.
  await user.click(screen.getByRole("button", { name: "Hỏi trợ lý AI" }));
  await waitFor(() => expect(window.location.pathname).toBe("/tro-ly-ai"));
  // Màn trợ lý mới: khung chào riêng (không còn hero/stepper của shell chuẩn).
  // Tiêu đề có <span> màu cam giữa câu nên dùng accessible name của heading.
  await screen.findByRole("heading", {
    name: "Bạn đang tìm một nơi ở như thế nào?",
  });
  await act(async () => {
    window.history.back();
  });
  await screen.findByRole(
    "heading",
    { name: "Lịch xem phòng" },
    { timeout: 4000 },
  );
  expect(window.location.pathname).toBe("/nguoi-thue/lich-xem");
}, 15000);
it("redirects an anonymous deep link into a protected area to the login page", async () => {
  window.history.replaceState(null, "", "/chu-nha/phong");
  stubSession(async () => json({}));
  render(<App />);
  await screen.findByText("Đăng nhập HomeMatch", {}, { timeout: 4000 });
  expect(window.location.pathname).toBe("/dang-nhap");
}, 15000);
it("blocks a renter from the landlord route with a truthful 403 screen instead of landlord data", async () => {
  sessionStorage.setItem("homematch.token", "token-r");
  window.history.replaceState(null, "", "/chu-nha/duyet-goi-y");
  const calls = stubSession(async (url) => {
    if (url.endsWith("/auth/me")) return json(actor("renter", "renter"));
    return json([]);
  });
  render(<App />);
  await screen.findByText(
    "Bạn không có quyền truy cập khu vực này",
    {},
    { timeout: 4000 },
  );
  expect(
    calls.filter((call) => call.url.includes("/landlord/recommendations")),
  ).toHaveLength(0);
  const user = userEvent.setup();
  await user.click(
    screen.getByRole("link", { name: /về không gian của bạn/i }),
  );
  await waitFor(() =>
    expect(window.location.pathname).toBe("/nguoi-thue/tong-quan"),
  );
});
it("opens the landlord portal on the landlord's own rooms with landlord-only navigation", async () => {
  sessionStorage.setItem("homematch.token", "token-o");
  window.history.replaceState(null, "", "/chu-nha/phong");
  const calls = stubSession(async (url) => {
    if (url.endsWith("/auth/me")) return json(actor("owner2", "owner"));
    if (url.endsWith("/landlord/rooms")) return json({ rooms: [] });
    return json([]);
  });
  render(<App />);
  await screen.findByRole(
    "heading",
    { name: "Phòng & tin đăng" },
    { timeout: 4000 },
  );
  // The heading renders before the rooms request is issued; wait for the call
  // instead of asserting in the same tick (flaky under a loaded full run).
  await waitFor(() =>
    expect(calls.some((call) => call.url.endsWith("/landlord/rooms"))).toBe(
      true,
    ),
  );
  // 04/12/2026: tin nhắn là trang riêng, mở bằng nút cạnh chuông, không nằm
  // trong sidebar nữa.
  expect(
    screen.queryByRole("link", { name: "Hộp thư" }),
  ).not.toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: /^Tin nhắn \(\d+ chưa đọc\)$/ }),
  ).toBeVisible();
  // 19/11/2026: trang Khách tiềm năng đã bỏ khỏi cổng chủ nhà.
  expect(
    screen.queryByRole("link", { name: "Khách tiềm năng" }),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByRole("link", { name: "Tìm phòng" }),
  ).not.toBeInTheDocument();
  const active = screen.getByRole("link", { name: "Phòng & tin" });
  expect(active).toHaveAttribute("href", "/chu-nha/phong");
  expect(active).toHaveAttribute("aria-current", "page");
}, 15000);
it("sends an old Khách tiềm năng deep link to the landlord overview", async () => {
  sessionStorage.setItem("homematch.token", "token-o");
  window.history.replaceState(null, "", "/chu-nha/khach-tiem-nang");
  const calls = stubSession(async (url) => {
    if (url.endsWith("/auth/me")) return json(actor("owner2", "owner"));
    if (url.endsWith("/landlord/analytics")) return json({ rooms: [] });
    if (url.endsWith("/landlord/dashboard")) return json({});
    return json([]);
  });
  render(<App />);
  await waitFor(
    () => expect(window.location.pathname).toBe("/chu-nha/tong-quan"),
    { timeout: 4000 },
  );
  expect(calls.filter((call) => call.url.includes("/leads"))).toHaveLength(0);
}, 15000);
it("opens the renter overview home with grouped navigation and the separate assistant entries", async () => {
  sessionStorage.setItem("homematch.token", "token-r");
  window.history.replaceState(null, "", "/nguoi-thue/tong-quan");
  stubSession(async (url) => {
    if (url.endsWith("/auth/me")) return json(actor("renter", "renter"));
    if (url.endsWith("/rooms/saved"))
      return json([
        {
          id: "room-1",
          room_id: "room-1",
          title: "Phòng Hai Bà Trưng",
          area: "Hai Bà Trưng",
          city: "Hà Nội",
          cost: { monthly_total_vnd: 4200000 },
        },
      ]);
    if (url.endsWith("/rooms/viewed"))
      return json([
        {
          id: "room-2",
          room_id: "room-2",
          title: "Studio Quận 7",
          area: "Quận 7",
          city: "TP.HCM",
          cost: { monthly_total_vnd: 6500000 },
        },
      ]);
    if (url.endsWith("/viewings"))
      return json([
        {
          id: "v-1",
          room_id: "room-2",
          requested_at: new Date(Date.now() + 86400000).toISOString(),
          status: "confirmed",
          mode: "online",
          time_slot: "morning",
        },
      ]);
    if (url.endsWith("/conversations"))
      return json([{ id: "c-1" }, { id: "c-2" }]);
    if (url.endsWith("/leases")) return json([]);
    return json([]);
  });
  render(<App />);
  await screen.findByRole(
    "heading",
    { name: "Xin chào, renter" },
    { timeout: 4000 },
  );
  // Sidebar nhóm theo cụm mục; trợ lý AI không còn là mục sidebar.
  const user = userEvent.setup();
  await user.click(
    screen.getByRole("button", { name: "Mở rộng thanh điều hướng" }),
  );
  expect(screen.getByText("TÌM CHỖ Ở")).toBeVisible();
  expect(screen.getByText("PHÒNG ĐANG THUÊ")).toBeVisible();
  expect(screen.getByRole("link", { name: "Nhu cầu của tôi" })).toBeVisible();
  expect(screen.getByRole("link", { name: "Lịch xem phòng" })).toBeVisible();
  expect(screen.getByRole("link", { name: "Chi phí sử dụng" })).toBeVisible();
  expect(
    screen.queryByRole("link", { name: "Trợ lý AI" }),
  ).not.toBeInTheDocument();
  // Trợ lý AI là màn riêng: mở bằng nút trên topbar.
  expect(screen.getByRole("button", { name: "Hỏi trợ lý AI" })).toBeVisible();
  // Chưa có phiên trợ lý: card nhu cầu nói thật trạng thái, không bịa nhu cầu.
  // Hai dòng dưới chỉ hiện sau khi dữ liệu tổng quan về xong (heading chào
  // hiện ngay từ trước đó), nên đợi phần tử thay vì lấy ngay.
  expect(
    await screen.findByText(/Chưa có nhu cầu nào/, {}, { timeout: 4000 }),
  ).toBeVisible();
  // Chưa có hợp đồng active: panel "Chưa kích hoạt" giải thích thay vì hiện số.
  // Panel này render cùng commit với dòng trên nên lấy ngay là đủ.
  expect(screen.getByText("Chưa kích hoạt")).toBeVisible();
}, 15000);
it("opens the viewed tab directly from the Phòng đã xem entry", async () => {
  sessionStorage.setItem("homematch.token", "token-r");
  window.history.replaceState(null, "", "/nguoi-thue/phong-da-xem");
  stubSession(async (url) => {
    if (url.endsWith("/auth/me")) return json(actor("renter", "renter"));
    return json([]);
  });
  render(<App />);
  await screen.findByRole(
    "heading",
    { name: "Căn đã lưu & đã xem" },
    { timeout: 4000 },
  );
  // Tiêu đề hiện ngay, nhưng hai nút tab và nội dung tab chỉ hiện sau khi
  // /rooms/saved + /rooms/viewed về xong (Saved ẩn tab trong lúc tải), nên
  // đợi đúng nút cần kiểm thay vì lấy ngay sau tiêu đề.
  expect(
    await screen.findByRole(
      "button",
      { name: "Phòng đã xem" },
      { timeout: 4000 },
    ),
  ).toHaveAttribute("aria-pressed", "true");
  expect(
    screen.getByText(
      "Chưa mở chi tiết căn nào. Lịch sử xem chỉ ghi khi bạn đăng nhập.",
    ),
  ).toBeVisible();
  expect(
    screen.queryByText(
      "Chưa có căn nào. Bấm “Lưu” trên thẻ phòng trong khung đề xuất để giữ lại đây.",
    ),
  ).not.toBeInTheDocument();
}, 15000);
it("shows the honest not-activated usage page instead of invented numbers", async () => {
  sessionStorage.setItem("homematch.token", "token-r");
  window.history.replaceState(null, "", "/nguoi-thue/chi-phi");
  stubSession(async (url) => {
    if (url.endsWith("/auth/me")) return json(actor("renter", "renter"));
    return json({});
  });
  render(<App />);
  await screen.findByRole(
    "heading",
    { name: "Chi phí sử dụng" },
    { timeout: 4000 },
  );
  expect(screen.getByText("Chưa kích hoạt")).toBeVisible();
}, 15000);
it("hides the assistant entries on the assistant screen itself", async () => {
  sessionStorage.setItem("homematch.token", "token-r");
  window.history.replaceState(null, "", "/tro-ly-ai");
  stubSession(async (url) => {
    if (url.endsWith("/auth/me")) return json(actor("renter", "renter"));
    return json({});
  });
  render(<App />);
  await screen.findByRole(
    "heading",
    { name: "Bạn đang tìm một nơi ở như thế nào?" },
    { timeout: 4000 },
  );
  expect(window.location.pathname).toBe("/tro-ly-ai");
  expect(
    screen.queryByRole("button", { name: "Hỏi trợ lý AI" }),
  ).not.toBeInTheDocument();
}, 15000);
const fillRegisterForm = async () => {
  const user = userEvent.setup();
  await user.type(screen.getByLabelText(/^Họ và tên/), "Nguyễn Văn A");
  await user.type(screen.getByLabelText(/^Email/), "nguyen-a@example.com");
  await user.type(screen.getByLabelText(/^Tên đăng nhập/), "nguyen-a");
  await user.type(screen.getByLabelText(/^Mật khẩu/), "mat-khau-dai-10");
  await user.type(
    screen.getByLabelText(/^Nhập lại mật khẩu/),
    "mat-khau-dai-10",
  );
  return user;
};
it("validates the registration form locally before any network request", async () => {
  window.history.replaceState(null, "", "/dang-ky");
  const calls = stubSession(async () => json({}));
  render(<App />);
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Đăng ký" }));
  expect(await screen.findByText("Vui lòng nhập họ và tên.")).toBeVisible();
  expect(screen.getByText("Vui lòng nhập email hợp lệ.")).toBeVisible();
  expect(screen.getByText("Tên đăng nhập cần ít nhất 3 ký tự.")).toBeVisible();
  expect(screen.getByText("Mật khẩu cần ít nhất 10 ký tự.")).toBeVisible();
  expect(calls).toHaveLength(0);
  // Sau submit lỗi, label chứa thêm câu báo lỗi nên đối chiếu bằng đầu nhãn.
  await user.type(screen.getByLabelText(/^Họ và tên/), "Nguyễn Văn A");
  await user.type(screen.getByLabelText(/^Email/), "khong-hop-le");
  await user.type(screen.getByLabelText(/^Tên đăng nhập/), "nguyen-a");
  await user.type(screen.getByLabelText(/^Mật khẩu/), "mat-khau-dai-10");
  await user.type(screen.getByLabelText(/^Nhập lại mật khẩu/), "khac-ra");
  await user.click(screen.getByRole("button", { name: "Đăng ký" }));
  expect(screen.getByText("Vui lòng nhập email hợp lệ.")).toBeVisible();
  expect(screen.getByText("Mật khẩu nhập lại chưa khớp.")).toBeVisible();
  expect(calls).toHaveLength(0);
}, 15000);
it("shows the server-provided message when registration fails instead of faking success", async () => {
  window.history.replaceState(null, "", "/dang-ky");
  const calls = stubSession(async (url, options) => {
    if ((options?.method || "GET") === "POST" && url.endsWith("/auth/register"))
      return json(
        { error: { code: "not_found", message: "Không tìm thấy" } },
        404,
      );
    return json({});
  });
  render(<App />);
  const user = await fillRegisterForm();
  await user.click(screen.getByRole("button", { name: "Đăng ký" }));
  // FE-01: mọi lỗi hiện đúng message máy chủ trả về, không còn câu báo cũ.
  await screen.findByText("Không tìm thấy", {}, { timeout: 4000 });
  // Gọi đúng đường gốc 0.4.0, không còn giả định namespace /v1.
  expect(calls.some((call) => call.url.endsWith("/api/auth/register"))).toBe(
    true,
  );
  expect(screen.queryByRole("status")).not.toBeInTheDocument();
}, 15000);
it("shows the network notice when the server cannot be reached during registration", async () => {
  window.history.replaceState(null, "", "/dang-ky");
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => {
      throw new TypeError("fetch failed");
    }),
  );
  render(<App />);
  const user = await fillRegisterForm();
  await user.click(screen.getByRole("button", { name: "Đăng ký" }));
  await screen.findByText("Không kết nối được máy chủ", {}, { timeout: 4000 });
}, 15000);
it("shows only the server-provided outcome when registration succeeds", async () => {
  window.history.replaceState(null, "", "/dang-ky");
  stubSession(async (url, options) => {
    if ((options?.method || "GET") === "POST" && url.endsWith("/auth/register"))
      return json({
        status: "pending_verification",
        message: "Đã ghi nhận đăng ký; chờ xác minh theo quy trình máy chủ.",
      });
    return json({});
  });
  render(<App />);
  const user = await fillRegisterForm();
  await user.click(screen.getByRole("button", { name: "Đăng ký" }));
  await screen.findByText(
    "Đã ghi nhận đăng ký; chờ xác minh theo quy trình máy chủ.",
    {},
    { timeout: 4000 },
  );
  // Không tự đăng nhập và không điều hướng vào workspace sau đăng ký.
  expect(
    screen.queryByRole("button", { name: "Đăng xuất" }),
  ).not.toBeInTheDocument();
}, 15000);
it("describes the pending-verification state from the 0.4.0 DTO when the server sends no message", async () => {
  window.history.replaceState(null, "", "/dang-ky");
  stubSession(async (url, options) => {
    if ((options?.method || "GET") === "POST" && url.endsWith("/auth/register"))
      return json({
        status: "pending_verification",
        user: { id: "nguyen-a", role: "renter" },
        delivery: "dev_stub_log_only",
      });
    return json({});
  });
  render(<App />);
  const user = await fillRegisterForm();
  await user.click(screen.getByRole("button", { name: "Đăng ký" }));
  await screen.findByText(/đang chờ xác minh email/, {}, { timeout: 4000 });
  expect(
    screen.queryByRole("button", { name: "Đăng xuất" }),
  ).not.toBeInTheDocument();
}, 15000);
