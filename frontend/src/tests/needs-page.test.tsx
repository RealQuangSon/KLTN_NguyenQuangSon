import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import App from "../App";
import { room, session } from "./fixtures";
// 02/12: "Nhu cầu của tôi" là trang riêng. Chưa có nhu cầu nào thì chuyển sang trợ lý;
// có rồi thì hiện nhu cầu trợ lý đã ghi để sửa tay hoặc xoá.
const json = (data: unknown, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });
const renter = { id: "renter", role: "renter" };
function stub(handler: (url: string, init?: RequestInit) => Response | null) {
  const calls: Array<{ url: string; method: string; body?: unknown }> = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({
        url,
        method: init?.method || "GET",
        body: init?.body ? JSON.parse(String(init.body)) : undefined,
      });
      if (url.endsWith("/auth/me")) return json(renter);
      return handler(url, init) ?? json({});
    }),
  );
  return calls;
}
const history = {
  retention_days: 90,
  items: [
    {
      session_id: "session-1",
      title: "phòng Quận 7 tầm 3,5 triệu",
      turns: 3,
      started_at: "2026-12-01T08:00:00Z",
      last_at: "2026-12-01T08:05:00Z",
    },
  ],
};

it("sends a renter with no needs yet to the assistant", async () => {
  sessionStorage.setItem("homematch.token", "token-r");
  window.history.replaceState(null, "", "/nguoi-thue/nhu-cau");
  stub((url) => {
    if (url.endsWith("/sessions"))
      return json({ retention_days: 90, items: [] });
    if (url.endsWith("/me/memory"))
      return json({ consented: true, memory: null });
    return null;
  });
  render(<App />);
  await waitFor(() => expect(window.location.pathname).toBe("/tro-ly-ai"), {
    timeout: 4000,
  });
}, 15000);

it("shows the needs from chat history on its own page, editable and deletable", async () => {
  sessionStorage.setItem("homematch.token", "token-r");
  window.history.replaceState(null, "", "/nguoi-thue/nhu-cau");
  const calls = stub((url, init) => {
    if (url.endsWith("/sessions")) return json(history);
    if (url.endsWith("/me/memory"))
      return json({
        consented: true,
        memory: {
          fields: { city: "TP.HCM", room_type: "studio" },
          source_session: "session-1",
          updated_at: "2026-12-01T08:05:00Z",
        },
      });
    if (url.endsWith("/sessions/session-1/draft") && init?.method === "PATCH")
      return json({
        ...session(),
        draft_revision: 2,
        draft: {
          city: null,
          area: null,
          people: null,
          preferences: [],
          budget_hint_vnd: null,
          needs_destination: false,
        },
        confirmed_profile: null,
      });
    if (url.endsWith("/sessions/session-1")) return json(session());
    return null;
  });
  vi.spyOn(window, "confirm").mockReturnValue(true);
  render(<App />);
  expect(
    await screen.findByRole(
      "heading",
      { name: "Nhu cầu của tôi" },
      { timeout: 4000 },
    ),
  ).toBeVisible();
  // Trang riêng, không phải màn trợ lý.
  expect(window.location.pathname).toBe("/nguoi-thue/nhu-cau");
  expect(
    screen.getByText(/Từ cuộc trò chuyện “phòng Quận 7 tầm 3,5 triệu”/),
  ).toBeVisible();
  expect(
    screen.getByText("Trợ lý ghi nhớ giữa các lần trò chuyện"),
  ).toBeVisible();
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Xoá nhu cầu này" }));
  await screen.findByText(/Đã xoá nhu cầu/);
  const patch = calls.find((call) => call.method === "PATCH");
  expect(patch?.body).toMatchObject({
    expected_draft_revision: 1,
    set: {},
  });
  expect((patch?.body as { clear_fields: string[] }).clear_fields).toEqual(
    expect.arrayContaining(["city", "area", "budget_hint_vnd", "destination"]),
  );
}, 15000);

it("confirming needs shows the best rooms right on the needs page", async () => {
  sessionStorage.setItem("homematch.token", "token-r");
  window.history.replaceState(null, "", "/nguoi-thue/nhu-cau");
  const published = {
    session_id: "session-1",
    run_id: "run-1",
    status: "published",
    profile_version: 2,
    results: [room("room-a"), room("room-b")],
    total_matches: 2,
  };
  const calls = stub((url, init) => {
    if (url.endsWith("/sessions")) return json(history);
    if (url.endsWith("/me/memory"))
      return json({ consented: false, memory: null });
    if (url.endsWith("/sessions/session-1/results"))
      return json({ ...published, status: "invalidated", results: [] });
    if (url.endsWith("/sessions/session-1/confirm") && init?.method === "POST")
      return json(published);
    if (url.endsWith("/sessions/session-1")) return json(session());
    return null;
  });
  render(<App />);
  const user = userEvent.setup();
  await user.click(
    await screen.findByRole(
      "button",
      { name: /Xác nhận & tìm phòng/ },
      { timeout: 4000 },
    ),
  );
  expect(
    await screen.findByRole("heading", { name: "Phòng phù hợp nhất" }),
  ).toBeVisible();
  expect(screen.getByText("Phòng riêng room-a")).toBeVisible();
  // Ở lại trang nhu cầu, không nhảy sang màn trợ lý.
  expect(window.location.pathname).toBe("/nguoi-thue/nhu-cau");
  expect(
    calls.some(
      (call) => call.method === "POST" && call.url.endsWith("/confirm"),
    ),
  ).toBe(true);
}, 15000);
