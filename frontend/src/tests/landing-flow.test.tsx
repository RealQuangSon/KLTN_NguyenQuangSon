import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import App from "../App";
import { Api } from "../api";
import { RenterWorkspace } from "../pages/RenterWorkspace";
import { session } from "./fixtures";
const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
const need = "Cần phòng gần trường, yên tĩnh, tầm 3 triệu";
it("carries the landing need through the login bounce into a fresh consultation", async () => {
  const posts: Array<{ url: string; body?: unknown }> = [];
  const get = vi.fn(async (url: string) => {
    if (url.endsWith("/auth/me")) return json({ id: "renter", role: "renter" });
    if (url.endsWith("/sessions/session-9/results"))
      return json({
        session_id: "session-9",
        status: "awaiting_confirmation",
        results: [],
      });
    return json([]);
  });
  const post = vi.fn(async (url: string, options?: RequestInit) => {
    const body = options?.body ? JSON.parse(String(options.body)) : undefined;
    posts.push({ url, body });
    if (url.endsWith("/auth/login"))
      return json({
        access_token: "token-r",
        token_type: "bearer",
        expires_at: "2099-01-01",
        actor: { id: "renter", role: "renter" },
      });
    if (url.endsWith("/sessions/session-9/messages"))
      return json({
        ...session("session-9"),
        message:
          "Bạn muốn tìm phòng ở khu vực nào và tổng ngân sách tháng là bao nhiêu?",
      });
    if (url.endsWith("/sessions")) return json(session("session-9"));
    return json({});
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, options?: RequestInit) =>
      (options?.method || "GET") === "GET" ? get(url) : post(url, options),
    ),
  );
  // Tab này từng đăng nhập: khoá phiên cũ vẫn còn, nhưng luồng từ trang chủ phải mở phiên mới.
  sessionStorage.setItem("homematch.session.renter", "old-session");
  render(<App />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Nhu cầu tìm phòng của bạn"), need);
  await user.click(screen.getByRole("button", { name: "Gửi nhu cầu" }));
  expect(screen.getByText(need)).toBeVisible();
  // Lượt công khai đầu tiên được trợ lý phản hồi ngay tại trang.
  expect(
    await screen.findByText(/Mình đã nhận câu này/, {}, { timeout: 2500 }),
  ).toBeVisible();
  // Từ lượt thứ hai, tiếp tục trò chuyện chuyển sang yêu cầu đăng nhập; phiên
  // sau đăng nhập nhận đủ mọi câu đã gõ ở trang chủ.
  const followUp = "Cho mình xem thêm phòng ở Hà Nội dưới 4 triệu";
  await user.type(screen.getByLabelText("Nhu cầu tìm phòng của bạn"), followUp);
  await user.click(screen.getByRole("button", { name: "Gửi nhu cầu" }));
  await screen.findByText(
    "Bạn vừa chia sẻ nhu cầu với trợ lý",
    {},
    { timeout: 2500 },
  );
  await user.type(screen.getByLabelText(/Tên đăng nhập/), "renter");
  await user.type(screen.getByLabelText(/Mật khẩu/), "test-password");
  await user.click(screen.getByRole("button", { name: "Đăng nhập" }));
  await screen.findByText(/tổng ngân sách tháng là bao nhiêu/);
  expect(posts.find((call) => call.url.endsWith("/sessions"))).toBeTruthy();
  expect(
    posts.find((call) => call.url.endsWith("/sessions/session-9/messages"))
      ?.body,
  ).toMatchObject({ text: `${need}\n${followUp}` });
  expect(sessionStorage.getItem("homematch.session.renter")).toBe("session-9");
}, 20000);
it("prefills the composer instead of auto-sending when a stored session exists", async () => {
  const api = new Api("test");
  const current = session("session-1");
  sessionStorage.setItem("homematch.session.renter", "session-1");
  vi.spyOn(api, "get").mockImplementation(async (path) =>
    path.endsWith("/results")
      ? ({
          session_id: "session-1",
          status: "awaiting_confirmation",
          results: [],
        } as never)
      : (current as never),
  );
  const post = vi.spyOn(api, "post").mockResolvedValue(current as never);
  render(
    <RenterWorkspace
      api={api}
      actor={{ id: "renter", role: "renter" }}
      tab="search"
      initialNeed={need}
      onNeedHandled={vi.fn()}
    />,
  );
  const input = await screen.findByLabelText("Nhu cầu của bạn");
  await waitFor(() => expect(input).toHaveValue(need));
  expect(post).not.toHaveBeenCalled();
}, 20000);
it("drops the pending landing need when a landlord signs in", async () => {
  const post = vi.fn(async (url: string) => {
    if (url.endsWith("/auth/login"))
      return json({
        access_token: "token-m",
        token_type: "bearer",
        expires_at: "2099-01-01",
        actor: { id: "owner2", role: "owner" },
      });
    return json({});
  });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, options?: RequestInit) => {
      if ((options?.method || "GET") === "GET") {
        if (url.endsWith("/auth/me"))
          return json({ id: "owner2", role: "owner" });
        if (url.endsWith("/landlord/rooms")) return json({ rooms: [] });
        return json([]);
      }
      return post(url);
    }),
  );
  render(<App />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Nhu cầu tìm phòng của bạn"), need);
  await user.click(screen.getByRole("button", { name: "Gửi nhu cầu" }));
  await screen.findByText(/Mình đã nhận câu này/, {}, { timeout: 2500 });
  await user.type(
    screen.getByLabelText("Nhu cầu tìm phòng của bạn"),
    "Cho mình xem phòng gần chỗ làm",
  );
  await user.click(screen.getByRole("button", { name: "Gửi nhu cầu" }));
  await screen.findByText(
    "Bạn vừa chia sẻ nhu cầu với trợ lý",
    {},
    { timeout: 2500 },
  );
  await user.type(screen.getByLabelText(/Tên đăng nhập/), "owner2");
  await user.type(screen.getByLabelText(/Mật khẩu/), "test-password");
  await user.click(screen.getByRole("button", { name: "Đăng nhập" }));
  await screen.findAllByText("Phòng & tin");
  expect(
    post.mock.calls.filter(([url]) => url.endsWith("/sessions")),
  ).toHaveLength(0);
}, 20000);
it("sends the landing need exactly once even when /sessions and /auth/me are slow", async () => {
  const posts: string[] = [];
  const delay = (ms: number) => new Promise((r) => setTimeout(r, ms));
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, options?: RequestInit) => {
      const method = options?.method || "GET";
      if (method === "GET") {
        if (url.endsWith("/auth/me")) {
          await delay(150);
          return json({ id: "renter", role: "renter" });
        }
        return json([]);
      }
      posts.push(url);
      if (url.endsWith("/auth/login"))
        return json({
          access_token: "token-r",
          token_type: "bearer",
          expires_at: "2099-01-01",
          actor: { id: "renter", role: "renter" },
        });
      if (url.endsWith("/sessions/session-9/messages"))
        return json({ ...session("session-9"), message: "Đã nhận câu hỏi." });
      if (url.endsWith("/sessions")) {
        await delay(300);
        return json(session("session-9"));
      }
      return json({});
    }),
  );
  render(<App />);
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Nhu cầu tìm phòng của bạn"), need);
  await user.click(screen.getByRole("button", { name: "Gửi nhu cầu" }));
  await screen.findByText(/Mình đã nhận câu này/, {}, { timeout: 2500 });
  const followUp = "Cho mình xem thêm phòng ở Hà Nội dưới 4 triệu";
  await user.type(screen.getByLabelText("Nhu cầu tìm phòng của bạn"), followUp);
  await user.click(screen.getByRole("button", { name: "Gửi nhu cầu" }));
  await screen.findByText(
    "Bạn vừa chia sẻ nhu cầu với trợ lý",
    {},
    { timeout: 2500 },
  );
  await user.type(screen.getByLabelText(/Tên đăng nhập/), "renter");
  await user.type(screen.getByLabelText(/Mật khẩu/), "test-password");
  await user.click(screen.getByRole("button", { name: "Đăng nhập" }));
  await screen.findByText(/Đã nhận câu hỏi/, {}, { timeout: 5000 });
  expect(posts.filter((u) => u.endsWith("/messages"))).toHaveLength(1);
  expect(posts.filter((u) => u.endsWith("/sessions"))).toHaveLength(1);
}, 20000);

it("sends a signed-in renter's homepage question straight into a new assistant chat", async () => {
  // 02/12: đã đăng nhập thì Enter ở trang chủ vào thẳng trợ lý và gửi câu,
  // kể cả khi đang có phiên cũ (phiên cũ vẫn nằm trong lịch sử).
  sessionStorage.setItem("homematch.token", "token-r");
  sessionStorage.setItem("homematch.session.renter", "old-session");
  window.history.replaceState(null, "", "/");
  const posts: Array<{ url: string; body: unknown }> = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, options?: RequestInit) => {
      const method = options?.method || "GET";
      if (method === "POST") {
        posts.push({
          url,
          body: options?.body ? JSON.parse(String(options.body)) : null,
        });
        if (url.endsWith("/sessions")) return json(session("new-session"));
        return json({
          ...session("new-session"),
          status: "needs_clarification",
        });
      }
      if (url.endsWith("/auth/me"))
        return json({ id: "renter", role: "renter" });
      if (url.endsWith("/sessions/new-session"))
        return json(session("new-session"));
      if (url.endsWith("/sessions"))
        return json({ retention_days: 90, items: [] });
      return json([]);
    }),
  );
  render(<App />);
  const user = userEvent.setup();
  const box = await screen.findByLabelText("Nhu cầu tìm phòng của bạn");
  await user.type(box, `${need}{Enter}`);
  await waitFor(() => expect(window.location.pathname).toBe("/tro-ly-ai"), {
    timeout: 4000,
  });
  await waitFor(
    () =>
      expect(
        posts.some(
          (post) =>
            post.url.includes("/sessions/new-session/messages") &&
            JSON.stringify(post.body).includes(need),
        ),
      ).toBe(true),
    { timeout: 6000 },
  );
  expect(screen.queryByText(/Mình đã nhận câu này/)).toBeNull();
}, 20000);
