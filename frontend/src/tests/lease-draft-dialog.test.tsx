import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { expect, it, vi } from "vitest";
import { Api } from "../api";
import {
  LeaseDraftDialog,
  leaseEndDate,
  type LeaseDraft,
} from "../components/LeaseDraftDialog";
import { ViewingList } from "../components/ViewingPanel";
import type { Viewing } from "../types";

const draft: LeaseDraft = {
  viewing_id: "v-1",
  renter_id: "renter",
  landlord: { name: null, phone: "0911000222" },
  renter: { name: "Nguyễn Văn A", phone: "0901234567" },
  room: {
    id: "chotot-1",
    title: "Phòng trọ Quận 7",
    address: "Phường Tân Hưng (Quận 7 cũ), TP.HCM",
    capacity: 2,
    area_m2: 20,
    rent_vnd: 3_500_000,
    deposit_vnd: null,
    payment_cycle_months: null,
    min_lease_months: 6,
    available_from: null,
    fees: [
      { name: "electricity", amount_vnd: 3500, mode: "kwh", included_in_rent: false },
      { name: "water", amount_vnd: null, mode: "m3", included_in_rent: false },
      { name: "parking", amount_vnd: 0, mode: "fixed", included_in_rent: true },
    ],
  },
  defaults: {
    start_date: "2026-12-10",
    end_date: "2027-06-09",
    rent_vnd: 3_500_000,
    deposit_vnd: null,
    payment_day: 5,
    occupants: 1,
    vehicles: 1,
    terms: "1. Điều khoản mẫu.",
  },
};

it("computes the lease end as N months minus one day, clamping short months", () => {
  expect(leaseEndDate("2026-12-10", 12)).toBe("2027-12-09");
  expect(leaseEndDate("2026-12-10", 6)).toBe("2027-06-09");
  expect(leaseEndDate("2027-01-31", 1)).toBe("2027-02-27");
  expect(leaseEndDate("2026-03-01", 3)).toBe("2026-05-31");
});

it("prefills both parties, the room and the terms, then creates, previews and sends", async () => {
  const api = new Api("t");
  const get = vi.spyOn(api, "get").mockImplementation(async (path) =>
    path.endsWith("/lease-draft")
      ? (draft as never)
      : ({ html: "<p>HỢP ĐỒNG THUÊ PHÒNG</p>" } as never),
  );
  const post = vi
    .spyOn(api, "post")
    .mockImplementation(async (path) =>
      path === "/landlord/leases" ? ({ id: "lease-9" } as never) : ({} as never),
    );
  const done = vi.fn();
  const user = userEvent.setup();
  render(
    <LeaseDraftDialog
      api={api}
      viewingId="v-1"
      onClose={vi.fn()}
      onDone={done}
    />,
  );
  await screen.findByText("Nguyễn Văn A");
  expect(get).toHaveBeenCalledWith("/landlord/viewings/v-1/lease-draft");
  expect(screen.getByText("0901234567")).toBeInTheDocument();
  // Bên cho thuê thiếu tên → nói rõ, không điền mã tài khoản.
  expect(screen.getByText("Chưa có tên")).toBeInTheDocument();
  expect(screen.getByText(/Phường Tân Hưng/)).toBeInTheDocument();
  expect(screen.getByText("Nước: tin chưa ghi")).toBeInTheDocument();
  expect(screen.getByText("Giữ xe: đã gồm trong giá thuê")).toBeInTheDocument();
  expect(screen.getByLabelText("Ngày bắt đầu")).toHaveValue("2026-12-10");
  expect(screen.getByLabelText("Giá thuê (₫/tháng)")).toHaveValue(3_500_000);
  // Cọc tin không ghi → ô trống để chủ nhà nhập, không tự đặt số.
  const deposit = screen.getByLabelText("Tiền cọc (₫)");
  expect(deposit).toHaveValue(null);
  expect(screen.getByRole("button", { name: "6 tháng" })).toHaveAttribute(
    "aria-pressed",
    "true",
  );
  await user.click(screen.getByRole("button", { name: "12 tháng" }));
  expect(screen.getByLabelText("Ngày kết thúc")).toHaveValue("2027-12-09");
  await user.type(deposit, "3500000");
  await user.click(
    screen.getByRole("button", { name: "Tạo bản nháp và xem văn bản" }),
  );
  await screen.findByTitle("Văn bản hợp đồng");
  expect(post).toHaveBeenCalledWith("/landlord/leases", {
    room_id: "chotot-1",
    viewing_id: "v-1",
    start_date: "2026-12-10",
    end_date: "2027-12-09",
    rent_vnd: 3_500_000,
    deposit_vnd: 3_500_000,
    payment_day: 5,
    occupants: 1,
    vehicles: 1,
    terms: "1. Điều khoản mẫu.",
  });
  expect(get).toHaveBeenCalledWith("/leases/lease-9/document");
  await user.click(screen.getByRole("button", { name: /Gửi khách chấp thuận/ }));
  await waitFor(() => expect(done).toHaveBeenCalledWith("lease-9", true));
  expect(post).toHaveBeenCalledWith("/landlord/leases/lease-9/send", {});
});

it("shows the server reason when the viewing already has a lease", async () => {
  const api = new Api("t");
  const { ApiError } = await import("../api");
  vi.spyOn(api, "get").mockRejectedValue(
    new ApiError(409, "lease_exists", "Lịch xem này đã có hợp đồng."),
  );
  render(
    <LeaseDraftDialog api={api} viewingId="v-1" onClose={vi.fn()} onDone={vi.fn()} />,
  );
  expect(await screen.findByText(/đã có hợp đồng/)).toBeInTheDocument();
});

it("the create-lease button opens the dialog callback instead of navigating", async () => {
  const onCreateLease = vi.fn();
  const row = {
    id: "v-own",
    room_id: "room-9",
    requested_at: "2026-11-10T01:00:00Z",
    mode: "offline",
    status: "completed",
    handler: "landlord",
    lease_id: null,
  } as unknown as Viewing;
  render(
    <ViewingList items={[row]} manager onAction={vi.fn()} onCreateLease={onCreateLease} />,
  );
  await userEvent.click(screen.getByRole("button", { name: "Tạo hợp đồng" }));
  expect(onCreateLease).toHaveBeenCalledWith(row);
});
