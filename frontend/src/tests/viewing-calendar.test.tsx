import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import { initialDay, ViewingCalendar } from "../components/ViewingCalendar";
import type { Viewing } from "../types";

const viewing = (id: string, requested_at: string, status = "requested") =>
  ({
    id,
    room_id: `room-${id}`,
    room_title: `Phòng ${id}`,
    requested_at,
    status,
    mode: "offline",
  }) as unknown as Viewing;

const items = [
  viewing("a", "2026-12-03T03:00:00Z", "confirmed"),
  viewing("b", "2026-12-03T08:00:00Z"),
  viewing("c", "2026-12-10T03:00:00Z", "completed"),
];
const renderDay = (day: Viewing[]) => (
  <ul aria-label="chi tiết">
    {day.map((v) => (
      <li key={v.id}>{v.room_title}</li>
    ))}
  </ul>
);

it("ngày mở sẵn là ngày gần nhất từ hôm nay có lịch, rồi tới ngày quá khứ", () => {
  const now = new Date(2026, 11, 5);
  expect(initialDay(items, now)).toBe("2026-12-10");
  expect(initialDay(items, new Date(2026, 11, 20))).toBe("2026-12-10");
  expect(initialDay([], now)).toBe("2026-12-05");
});

it("lưới tháng hiện số lịch mỗi ngày và bấm ngày thì đổi danh sách chi tiết", () => {
  render(<ViewingCalendar items={items} renderDay={renderDay} />);
  expect(screen.getByText("3 lịch xem trong tháng")).toBeInTheDocument();
  const dec3 = screen.getByRole("button", { name: /3 tháng 12.*2 lịch xem/ });
  fireEvent.click(dec3);
  expect(dec3).toHaveAttribute("aria-pressed", "true");
  const list = screen.getByRole("list", { name: "chi tiết" });
  expect(list.textContent).toContain("Phòng a");
  expect(list.textContent).toContain("Phòng b");
  fireEvent.click(screen.getByRole("button", { name: /11 tháng 12/ }));
  expect(screen.getByText(/chưa có lịch xem nào/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Tháng sau" }));
  expect(screen.getByText("0 lịch xem trong tháng")).toBeInTheDocument();
});

it("không có lịch nào thì để trang cha hiện trạng thái trống", () => {
  render(<ViewingCalendar items={[]} renderDay={() => <p>Trống trơn</p>} />);
  expect(screen.getByText("Trống trơn")).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: "Tháng sau" })).toBeNull();
});

it("bấm tên tháng mở ô chọn tháng, nhảy thẳng tới tháng xa và chọn ngày có lịch", () => {
  const far = [...items, viewing("d", "2027-08-20T03:00:00Z", "confirmed")];
  render(<ViewingCalendar items={far} renderDay={renderDay} />);
  fireEvent.click(
    screen.getByRole("button", { name: /bấm để chọn tháng khác/ }),
  );
  const dialog = screen.getByRole("dialog", { name: "Chọn tháng" });
  expect(dialog).toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: "Tháng 12 năm 2026: 3 lịch xem" }),
  ).toHaveAttribute("aria-pressed", "true");
  fireEvent.click(screen.getByRole("button", { name: "Năm sau" }));
  fireEvent.click(
    screen.getByRole("button", { name: "Tháng 8 năm 2027: 1 lịch xem" }),
  );
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(screen.getByText("1 lịch xem trong tháng")).toBeInTheDocument();
  expect(
    screen.getByRole("button", { name: /20 tháng 8.*1 lịch xem/ }),
  ).toHaveAttribute("aria-pressed", "true");
  expect(screen.getByRole("list", { name: "chi tiết" }).textContent).toContain(
    "Phòng d",
  );
});

it("Escape đóng ô chọn tháng", () => {
  render(<ViewingCalendar items={items} renderDay={renderDay} />);
  fireEvent.click(
    screen.getByRole("button", { name: /bấm để chọn tháng khác/ }),
  );
  fireEvent.keyDown(document, { key: "Escape" });
  expect(screen.queryByRole("dialog")).toBeNull();
});
