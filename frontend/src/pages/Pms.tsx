import { useCallback, useEffect, useMemo, useState } from "react";
import type { Api } from "../api";
import type { Photo, Room } from "../types";
import {
  EmptyState,
  ErrorNotice,
  Icon,
  money,
  roomTitle,
} from "../components/Shared";
import { DocumentViewer } from "../components/DocumentViewer";
import { Pager, usePager } from "../components/Pager";
// Quản lý vận hành (PMS): hợp đồng, hóa đơn/công nợ, sửa chữa, tổng quan và
// báo cáo. Mọi con số do máy chủ tính; giao diện chỉ hiển thị và gửi thao tác
// có kiểm tra quyền ở máy chủ.
type Side = "landlord" | "renter";
interface Lease {
  id: string;
  landlord_id: string;
  renter_id: string;
  room_id: string;
  // B1 (15/11): tên phòng do máy chủ trả (đã che địa chỉ); thiếu thì dùng mã.
  room_title?: string | null;
  start_date: string;
  end_date: string;
  rent_vnd: number;
  deposit_vnd: number;
  payment_day: number;
  occupants: number;
  vehicles: number;
  status: string;
  version: number;
  renter_accepted_version: number | null;
  renewal_of: string | null;
  settlement_note: string | null;
}
interface InvoiceLine {
  label: string;
  quantity: string;
  unit_price: string;
  amount_vnd: number;
}
interface Invoice {
  id: string;
  lease_id: string;
  period: string;
  total_vnd: number;
  paid_vnd: number;
  balance_vnd: number;
  payment_status: "unpaid" | "partially_paid" | "paid";
  overdue: boolean;
  due_date: string;
  room_id: string;
  renter_id: string;
  // B1 (15/11): tên phòng do máy chủ trả (đã che địa chỉ); thiếu thì dùng mã.
  room_title?: string | null;
  lines: InvoiceLine[];
  payments?: { receipt_no: string; amount_vnd: number; recorded_at: string }[];
}
interface Claim {
  id: string;
  invoice_id: string;
  amount_vnd: number;
  reference: string | null;
  status: string;
  period: string;
  room_id: string;
}
interface Ticket {
  id: string;
  room_id: string;
  renter_id: string;
  title: string;
  description: string;
  priority: string;
  status: string;
  assignee: string | null;
  cost_vnd: number | null;
  timeline: { at: string; by: string; status: string; note: string | null }[];
  // FE-05: ảnh sự cố (tối đa 5), xem cần token nên tải dạng blob.
  photos?: Photo[];
}
const leaseStatus: Record<string, string> = {
  draft: "Bản nháp",
  sent: "Đã gửi khách",
  accepted: "Khách đã chấp thuận",
  active: "Đang hiệu lực",
  ended: "Đã kết thúc",
  terminated: "Đã thanh lý",
};
const payStatus: Record<string, string> = {
  unpaid: "Chưa thanh toán",
  partially_paid: "Thanh toán một phần",
  paid: "Đã thanh toán",
};
const ticketStatus: Record<string, string> = {
  submitted: "Mới gửi",
  assigned: "Đã phân công",
  in_progress: "Đang xử lý",
  resolved: "Đã xử lý, chờ xác nhận",
  closed: "Đã đóng",
  reopened: "Mở lại",
};
function useLoad<T>(load: () => Promise<T>, initial: T) {
  const [data, setData] = useState<T>(initial);
  const [error, setError] = useState<string | null>(null);
  const refresh = useCallback(async () => {
    setError(null);
    try {
      setData(await load());
    } catch (err) {
      setError((err as Error).message);
    }
  }, [load]);
  useEffect(() => {
    void refresh();
  }, [refresh]);
  const act = async (action: () => Promise<unknown>) => {
    setError(null);
    try {
      await action();
      await refresh();
    } catch (err) {
      setError((err as Error).message);
    }
  };
  return { data, error, setError, refresh, act };
}
function Heading({
  eyebrow,
  title,
  text,
}: {
  eyebrow: string;
  title: string;
  text: string;
}) {
  return (
    <div className="page-heading">
      <div>
        <span className="eyebrow">{eyebrow}</span>
        <h1>{title}</h1>
        <p>{text}</p>
      </div>
    </div>
  );
}
// ------------------------------------------------------------ dashboard
export function LandlordDashboard({ api }: { api: Api }) {
  const load = useCallback(
    async () => ({
      dashboard: await api.get<Record<string, number | string | null>>(
        "/landlord/dashboard",
      ),
      analytics: await api.get<{
        rooms: {
          room_id: string;
          title: string;
          views: number;
          viewings_requested: number;
          leases_won: number;
          revenue_vnd: number;
          view_to_viewing: number | null;
          viewing_to_lease: number | null;
        }[];
      }>("/landlord/analytics"),
    }),
    [api],
  );
  const { data, error, setError } = useLoad(
    load,
    null as null | Awaited<ReturnType<typeof load>>,
  );
  const d = data?.dashboard;
  const pagedRooms = usePager(data?.analytics.rooms ?? []);
  const pct = (value: number | null | undefined) =>
    value == null ? "—" : `${Math.round(value * 100)}%`;
  return (
    <>
      <Heading
        eyebrow="BẢNG ĐIỀU KHIỂN"
        title="Sức khỏe vận hành"
        text="Tỷ lệ lấp đầy, doanh thu thực thu, công nợ và hiệu quả từng phòng, tính từ dữ liệu trong hệ thống."
      />
      <ErrorNotice error={error} onClose={() => setError(null)} />
      {d && (
        <div className="stat-grid">
          {(
            [
              // Số thứ tư: giá trị để tô màu chủ đạo khi lớn hơn 0; null = luôn xám
              // (tỷ lệ và bộ ba trống/cọc/thuê không có nghĩa "có việc").
              [
                "Tỷ lệ lấp đầy",
                pct(d.occupancy_rate as number | null),
                "home",
                null,
              ],
              [
                "Phòng trống / đã cọc / đã thuê",
                `${d.vacant} / ${d.deposited} / ${d.rented}`,
                "grid",
                null,
              ],
              [
                `Thực thu ${d.month}`,
                money(d.revenue_month_vnd as number),
                "check",
                d.revenue_month_vnd,
              ],
              [
                "Công nợ tồn đọng",
                money(d.outstanding_vnd as number),
                "clock",
                d.outstanding_vnd,
              ],
              [
                "Hóa đơn quá hạn",
                String(d.overdue_invoices),
                "shield",
                d.overdue_invoices,
              ],
              [
                "Lịch xem 7 ngày tới",
                String(d.upcoming_viewings),
                "calendar",
                d.upcoming_viewings,
              ],
              [
                "Sự cố đang mở",
                String(d.open_tickets),
                "refresh",
                d.open_tickets,
              ],
              [
                "Hợp đồng hết hạn 30 ngày",
                String(d.leases_ending_30d),
                "compare",
                d.leases_ending_30d,
              ],
            ] as [string, string, string, unknown][]
          ).map(([label, value, icon, count]) => (
            <div
              className={`stat-card${Number(count) > 0 ? " is-active" : ""}`}
              key={label}
            >
              <span className="stat-icon">
                <Icon name={icon} size={20} />
              </span>
              <div>
                <span>{label}</span>
                <strong>{value}</strong>
              </div>
            </div>
          ))}
        </div>
      )}
      <section className="panel">
        <h2>Báo cáo & phân tích theo phòng</h2>
        <div className="table-scroll">
          <table>
            <thead>
              <tr>
                <th>Phòng</th>
                <th>Lượt xem</th>
                <th>Yêu cầu xem</th>
                <th>Xem → hẹn</th>
                <th>Hẹn → thuê</th>
                <th>Đã thuê</th>
                <th>Doanh thu</th>
              </tr>
            </thead>
            <tbody>
              {pagedRooms.items.map((row) => (
                <tr key={row.room_id}>
                  <td>{row.title}</td>
                  <td>{row.views}</td>
                  <td>{row.viewings_requested}</td>
                  <td>{pct(row.view_to_viewing)}</td>
                  <td>{pct(row.viewing_to_lease)}</td>
                  <td>{row.leases_won}</td>
                  <td>{money(row.revenue_vnd)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <Pager unit="phòng" {...pagedRooms.pagerProps} />
      </section>
    </>
  );
}
// ------------------------------------------------------------ leases
export function LeasesPage({ api, side }: { api: Api; side: Side }) {
  const load = useCallback(async () => {
    const leases = await api.get<Lease[]>("/leases");
    const rooms =
      side === "landlord"
        ? (await api.get<{ rooms: Room[] }>("/landlord/rooms")).rooms
        : [];
    return { leases, rooms };
  }, [api, side]);
  const { data, error, setError, act } = useLoad(load, {
    leases: [] as Lease[],
    rooms: [] as Room[],
  });
  const pagedLeases = usePager(data.leases);
  const [doc, setDoc] = useState<{ title: string; html: string } | null>(null);
  // E-08: mở từ lịch xem đã hoàn tất (?viewing=…&room=…) → điền sẵn phòng, máy chủ
  // lấy người thuê từ lịch; chủ nhà không phải gõ mã tài khoản.
  const fromViewing = useMemo(() => {
    if (side !== "landlord") return null;
    const params = new URLSearchParams(window.location.search);
    const viewing = params.get("viewing");
    const room = params.get("room");
    return viewing && room ? { viewing, room } : null;
  }, [side]);
  const [form, setForm] = useState({
    renter_id: "",
    room_id: fromViewing?.room ?? "",
    start_date: "",
    end_date: "",
    occupants: "1",
    vehicles: "1",
  });
  const show = (lease: Lease) =>
    act(async () => {
      const result = await api.get<{ html: string }>(
        `/leases/${lease.id}/document`,
      );
      setDoc({ title: `Hợp đồng ${lease.room_id}`, html: result.html });
    });
  return (
    <>
      <Heading
        eyebrow="HỢP ĐỒNG"
        title={
          side === "landlord" ? "Hợp đồng & khách thuê" : "Hợp đồng của tôi"
        }
        text={
          side === "landlord"
            ? "Soạn hợp đồng → gửi khách chấp thuận đúng phiên bản → kích hoạt (phòng chuyển sang đã thuê) → gia hạn hoặc thanh lý."
            : "Đọc kỹ và chấp thuận đúng phiên bản chủ nhà gửi. Chấp thuận trong ứng dụng không thay thế chữ ký số có giá trị pháp lý."
        }
      />
      <ErrorNotice error={error} onClose={() => setError(null)} />
      {side === "landlord" && (
        <form
          className="panel inline-form"
          aria-label="Tạo hợp đồng"
          onSubmit={(e) => {
            e.preventDefault();
            void act(async () => {
              await api.post("/landlord/leases", {
                ...form,
                renter_id: fromViewing ? undefined : form.renter_id,
                viewing_id: fromViewing?.viewing,
                occupants: Number(form.occupants),
                vehicles: Number(form.vehicles),
              });
              // Tạo xong thì bỏ tham số lịch xem để form không tạo trùng lần nữa.
              if (fromViewing)
                window.history.replaceState(null, "", window.location.pathname);
            });
          }}
        >
          {fromViewing ? (
            <p className="input-hint">
              Soạn hợp đồng cho khách của lịch xem đã hoàn tất. Người thuê được
              lấy từ lịch xem, bạn chỉ cần chọn thời hạn.
            </p>
          ) : (
            <label>
              Người thuê (tài khoản)
              <input
                required
                value={form.renter_id}
                onChange={(e) =>
                  setForm({ ...form, renter_id: e.target.value })
                }
              />
            </label>
          )}
          <label>
            Phòng
            <select
              required
              value={form.room_id}
              onChange={(e) => setForm({ ...form, room_id: e.target.value })}
            >
              <option value="">Chọn phòng</option>
              {data.rooms.map((room) => (
                <option key={room.id} value={room.id}>
                  {roomTitle(room.title)}
                </option>
              ))}
            </select>
          </label>
          <label>
            Bắt đầu
            <input
              type="date"
              required
              value={form.start_date}
              onChange={(e) => setForm({ ...form, start_date: e.target.value })}
            />
          </label>
          <label>
            Kết thúc
            <input
              type="date"
              required
              value={form.end_date}
              onChange={(e) => setForm({ ...form, end_date: e.target.value })}
            />
          </label>
          <label>
            Số người
            <input
              type="number"
              min={1}
              value={form.occupants}
              onChange={(e) => setForm({ ...form, occupants: e.target.value })}
            />
          </label>
          <label>
            Số xe
            <input
              type="number"
              min={0}
              value={form.vehicles}
              onChange={(e) => setForm({ ...form, vehicles: e.target.value })}
            />
          </label>
          <button className="button">Soạn hợp đồng</button>
        </form>
      )}
      <section className="panel">
        {!data.leases.length ? (
          <EmptyState
            title="Chưa có hợp đồng"
            description="Hợp đồng sẽ xuất hiện tại đây."
            icon="compare"
          />
        ) : (
          <div className="table-scroll">
            <table>
              <thead>
                <tr>
                  <th>Phòng</th>
                  <th>{side === "landlord" ? "Người thuê" : "Chủ nhà"}</th>
                  <th>Thời hạn</th>
                  <th>Giá thuê / cọc</th>
                  <th>Trạng thái</th>
                  <th>Thao tác</th>
                </tr>
              </thead>
              <tbody>
                {pagedLeases.items.map((lease) => (
                  <tr key={lease.id}>
                    <td>
                      {lease.room_title
                        ? roomTitle(lease.room_title)
                        : lease.room_id}
                      {lease.renewal_of && <small>Gia hạn</small>}
                    </td>
                    <td>
                      {side === "landlord"
                        ? lease.renter_id
                        : lease.landlord_id}
                    </td>
                    <td className="nowrap-cell">
                      {lease.start_date} → {lease.end_date}
                    </td>
                    <td className="nowrap-cell">
                      {money(lease.rent_vnd)} / {money(lease.deposit_vnd)}
                    </td>
                    <td>
                      {leaseStatus[lease.status] || lease.status} · v
                      {lease.version}
                    </td>
                    <td className="inline-actions">
                      <button
                        className="text-button"
                        onClick={() => void show(lease)}
                      >
                        Xem văn bản
                      </button>
                      {side === "landlord" && lease.status === "draft" && (
                        <button
                          className="text-button"
                          onClick={() =>
                            void act(() =>
                              api.post(`/landlord/leases/${lease.id}/send`, {}),
                            )
                          }
                        >
                          Gửi khách
                        </button>
                      )}
                      {side === "landlord" && lease.status === "accepted" && (
                        <button
                          className="text-button"
                          onClick={() =>
                            void act(() =>
                              api.post(
                                `/landlord/leases/${lease.id}/activate`,
                                {},
                              ),
                            )
                          }
                        >
                          Kích hoạt
                        </button>
                      )}
                      {side === "landlord" && lease.status === "active" && (
                        <>
                          <button
                            className="text-button"
                            onClick={() => {
                              const end = new Date(lease.end_date);
                              end.setMonth(end.getMonth() + 6);
                              void act(() =>
                                api.post(`/landlord/leases/${lease.id}/renew`, {
                                  end_date: end.toISOString().slice(0, 10),
                                }),
                              );
                            }}
                          >
                            Gia hạn 6 tháng
                          </button>
                          <button
                            className="text-button"
                            onClick={() =>
                              void act(() =>
                                api.post(
                                  `/landlord/leases/${lease.id}/terminate`,
                                  {
                                    end_date: new Date()
                                      .toISOString()
                                      .slice(0, 10),
                                    settlement_note:
                                      "Thanh lý theo thỏa thuận; quyết toán cọc theo biên bản bàn giao.",
                                  },
                                ),
                              )
                            }
                          >
                            Thanh lý
                          </button>
                        </>
                      )}
                      {side === "renter" && lease.status === "sent" && (
                        <button
                          className="button small"
                          onClick={() =>
                            void act(() =>
                              api.post(`/leases/${lease.id}/accept`, {
                                expected_version: lease.version,
                              }),
                            )
                          }
                        >
                          Chấp thuận phiên bản {lease.version}
                        </button>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <Pager unit="hợp đồng" {...pagedLeases.pagerProps} />
          </div>
        )}
      </section>
      {doc && (
        <DocumentViewer
          title={doc.title}
          html={doc.html}
          onClose={() => setDoc(null)}
        />
      )}
    </>
  );
}
// ------------------------------------------------------------ billing
// 04/12: màn hóa đơn sắp theo việc cần làm. Trên cùng là bốn con số (còn phải
// thu, quá hạn, chờ xác nhận, đã thu), rồi khoản khách báo đã chuyển, rồi danh
// sách hóa đơn lọc theo tình trạng, cuối cùng là lập hóa đơn tháng mới. Mọi
// tiền do máy chủ tính; giao diện chỉ cộng để hiển thị.
interface BillingPeriod {
  period: string;
  billed_vnd: number;
  collected_vnd: number;
  outstanding_vnd: number;
  overdue_invoices: number;
}
type InvoiceFilter = "all" | "open" | "overdue" | "paid";
const monthLabel = (period: string) => {
  const [year, month] = period.split("-");
  return month ? `Tháng ${Number(month)}/${year}` : period;
};
const dateLabel = (value: string) => {
  const [year, month, day] = value.slice(0, 10).split("-");
  return day ? `${day}/${month}/${year}` : value;
};
function invoiceState(invoice: Invoice) {
  if (invoice.payment_status === "paid")
    return { tone: "paid", label: payStatus.paid };
  if (invoice.overdue) return { tone: "overdue", label: "Quá hạn" };
  if (invoice.payment_status === "partially_paid")
    return { tone: "partial", label: payStatus.partially_paid };
  return { tone: "unpaid", label: payStatus.unpaid };
}
export function BillingPage({ api, side }: { api: Api; side: Side }) {
  const landlord = side === "landlord";
  const load = useCallback(async () => {
    const [invoices, claims] = await Promise.all([
      api.get<Invoice[]>("/invoices"),
      api.get<Claim[]>("/payment-claims"),
    ]);
    const leases = landlord
      ? (await api.get<Lease[]>("/leases")).filter((l) => l.status === "active")
      : [];
    const summary = landlord
      ? await api.get<{ periods: BillingPeriod[] }>("/landlord/billing/summary")
      : { periods: [] };
    return { invoices, claims, leases, summary };
  }, [api, landlord]);
  const { data, error, setError, act } = useLoad(load, {
    invoices: [] as Invoice[],
    claims: [] as Claim[],
    leases: [] as Lease[],
    summary: { periods: [] } as { periods: BillingPeriod[] },
  });
  const [filter, setFilter] = useState<InvoiceFilter>("all");
  const [notice, setNotice] = useState<string | null>(null);
  const [confirmCash, setConfirmCash] = useState<string | null>(null);
  const [doc, setDoc] = useState<{ title: string; html: string } | null>(null);
  const [period, setPeriod] = useState(new Date().toISOString().slice(0, 7));
  const [reading, setReading] = useState<
    Record<
      string,
      { e_start: string; e_end: string; w_start: string; w_end: string }
    >
  >({});
  const pending = data.claims.filter((claim) => claim.status === "pending");
  const invoiceById = new Map(data.invoices.map((item) => [item.id, item]));
  const claimed = new Set(pending.map((claim) => claim.invoice_id));
  const counts = {
    all: data.invoices.length,
    open: data.invoices.filter((item) => item.balance_vnd > 0).length,
    overdue: data.invoices.filter(
      (item) => item.overdue && item.balance_vnd > 0,
    ).length,
    paid: data.invoices.filter((item) => item.payment_status === "paid").length,
  };
  const shown = data.invoices.filter((item) =>
    filter === "open"
      ? item.balance_vnd > 0
      : filter === "overdue"
        ? item.overdue && item.balance_vnd > 0
        : filter === "paid"
          ? item.payment_status === "paid"
          : true,
  );
  const pagedInvoices = usePager(shown);
  const sum = (items: number[]) => items.reduce((a, b) => a + b, 0);
  const owed = sum(data.invoices.map((item) => item.balance_vnd));
  const overdueOwed = sum(
    data.invoices
      .filter((item) => item.overdue)
      .map((item) => item.balance_vnd),
  );
  const collected = sum(data.invoices.map((item) => item.paid_vnd));
  const pendingAmount = sum(pending.map((claim) => claim.amount_vnd));
  const roomName = (item: { room_title?: string | null; room_id: string }) =>
    item.room_title ? roomTitle(item.room_title) : item.room_id;
  const run = (action: () => Promise<unknown>, done: string) =>
    act(async () => {
      setNotice(null);
      await action();
      setNotice(done);
    });
  const open = (invoice: Invoice, receipt?: string) =>
    act(async () => {
      const result = await api.get<{ html: string }>(
        `/invoices/${invoice.id}/document${receipt ? `?receipt_no=${encodeURIComponent(receipt)}` : ""}`,
      );
      setDoc({
        title: receipt
          ? `Biên lai ${receipt}`
          : `Hóa đơn ${monthLabel(invoice.period).toLowerCase()}`,
        html: result.html,
      });
    });
  const openDetail = (invoice: Invoice) =>
    act(async () => {
      const detail = await api.get<Invoice>(`/invoices/${invoice.id}`);
      const last = detail.payments?.[detail.payments.length - 1];
      if (last) await open(detail, last.receipt_no);
    });
  const num = (value: string) => (value === "" ? null : value);
  const filters: [InvoiceFilter, string][] = [
    ["all", "Tất cả"],
    ["open", "Còn nợ"],
    ["overdue", "Quá hạn"],
    ["paid", "Đã thu đủ"],
  ];
  return (
    <>
      <Heading
        eyebrow="TÀI CHÍNH & CÔNG NỢ"
        title={landlord ? "Hóa đơn & công nợ" : "Hóa đơn của tôi"}
        text={
          landlord
            ? "Xem ai còn nợ, xác nhận tiền khách đã chuyển và lập hóa đơn tháng mới. Hóa đơn đã phát hành thì không sửa được."
            : "Bấm “Báo đã chuyển” sau khi chuyển khoản. Hóa đơn chỉ thành “Đã thanh toán” khi chủ nhà xác nhận đã nhận tiền, lúc đó bạn có biên lai."
        }
      />
      <ErrorNotice error={error} onClose={() => setError(null)} />
      {notice && (
        <div className="notice success billing-notice" role="status">
          <Icon name="check" size={16} />
          <span>{notice}</span>
          <button
            type="button"
            className="text-button"
            onClick={() => setNotice(null)}
          >
            Đóng
          </button>
        </div>
      )}
      <div className="billing-stats">
        <div className={`billing-stat${owed > 0 ? " is-owed" : ""}`}>
          <span>{landlord ? "Còn phải thu" : "Còn phải trả"}</span>
          <strong>{money(owed)}</strong>
          <small>{counts.open} hóa đơn chưa thu đủ</small>
        </div>
        <div className={`billing-stat${overdueOwed > 0 ? " is-overdue" : ""}`}>
          <span>Đã quá hạn</span>
          <strong>{money(overdueOwed)}</strong>
          <small>
            {counts.overdue
              ? `${counts.overdue} hóa đơn trễ hạn`
              : "Không có hóa đơn trễ"}
          </small>
        </div>
        <div className={`billing-stat${pending.length ? " is-waiting" : ""}`}>
          <span>{landlord ? "Chờ bạn xác nhận" : "Đang chờ chủ nhà"}</span>
          <strong>{money(pendingAmount)}</strong>
          <small>{pending.length} lần khách báo đã chuyển</small>
        </div>
        <div className="billing-stat is-collected">
          <span>{landlord ? "Đã thu" : "Đã trả"}</span>
          <strong>{money(collected)}</strong>
          <small>{counts.paid} hóa đơn đã thu đủ</small>
        </div>
      </div>
      {pending.length > 0 && (
        <section className="panel billing-claims">
          <div className="billing-section-head">
            <h2>
              {landlord
                ? "Khách báo đã chuyển tiền"
                : "Báo chuyển tiền đang chờ"}
            </h2>
            <span className="badge">{pending.length}</span>
          </div>
          <p className="subtle">
            {landlord
              ? "Mở tài khoản ngân hàng kiểm tra trước. Bấm “Đã nhận” thì khoản tiền được ghi vào hóa đơn và khách nhận biên lai; chưa thấy tiền thì bấm “Chưa thấy tiền”."
              : "Chủ nhà đang kiểm tra tài khoản. Khi họ xác nhận, hóa đơn sẽ trừ số tiền này."}
          </p>
          <ul className="claim-list">
            {pending.map((claim) => {
              const invoice = invoiceById.get(claim.invoice_id);
              return (
                <li className="claim-card" key={claim.id}>
                  <div className="claim-main">
                    <strong className="claim-amount">
                      {money(claim.amount_vnd)}
                    </strong>
                    <span>
                      Hóa đơn {monthLabel(claim.period).toLowerCase()} ·{" "}
                      {invoice ? roomName(invoice) : claim.room_id}
                    </span>
                    <small>
                      Nội dung chuyển khoản:{" "}
                      {claim.reference || "khách không ghi"}
                      {invoice &&
                        ` · hóa đơn còn nợ ${money(invoice.balance_vnd)}`}
                    </small>
                  </div>
                  {landlord && (
                    <div className="claim-actions">
                      <button
                        className="button small"
                        onClick={() =>
                          void run(
                            () =>
                              api.post(
                                `/landlord/payment-claims/${claim.id}/confirm`,
                                {},
                              ),
                            `Đã ghi nhận ${money(claim.amount_vnd)} vào hóa đơn ${monthLabel(claim.period).toLowerCase()}.`,
                          )
                        }
                      >
                        Đã nhận
                      </button>
                      <button
                        className="button small outline"
                        onClick={() =>
                          void run(
                            () =>
                              api.post(
                                `/landlord/payment-claims/${claim.id}/reject`,
                                {},
                              ),
                            "Đã báo khách là chưa thấy tiền.",
                          )
                        }
                      >
                        Chưa thấy tiền
                      </button>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
        </section>
      )}
      <section className="panel">
        <div className="billing-section-head">
          <h2>Danh sách hóa đơn</h2>
        </div>
        {!data.invoices.length ? (
          <EmptyState
            title="Chưa có hóa đơn"
            description={
              landlord
                ? "Lập hóa đơn tháng đầu tiên ở phần “Lập hóa đơn tháng mới” bên dưới."
                : "Hóa đơn hằng tháng của chủ nhà sẽ hiện ở đây."
            }
            icon="clock"
          />
        ) : (
          <>
            <div
              className="billing-filters"
              role="group"
              aria-label="Lọc hóa đơn"
            >
              {filters.map(([key, label]) => (
                <button
                  key={key}
                  type="button"
                  className={`billing-filter${filter === key ? " active" : ""}`}
                  aria-pressed={filter === key}
                  onClick={() => setFilter(key)}
                >
                  {label} <span>{counts[key]}</span>
                </button>
              ))}
            </div>
            {!shown.length ? (
              <p className="subtle billing-empty">
                Không có hóa đơn nào ở mục này.
              </p>
            ) : (
              <ul className="invoice-list">
                {pagedInvoices.items.map((invoice) => {
                  const state = invoiceState(invoice);
                  const paidShare = invoice.total_vnd
                    ? Math.min(
                        100,
                        (invoice.paid_vnd / invoice.total_vnd) * 100,
                      )
                    : 0;
                  return (
                    <li
                      key={invoice.id}
                      className={`invoice-row tone-${state.tone}`}
                    >
                      <div className="invoice-who">
                        <strong>{monthLabel(invoice.period)}</strong>
                        <span>{roomName(invoice)}</span>
                      </div>
                      <div className="invoice-money">
                        <div className="invoice-money-line">
                          <span>
                            Đã thu {money(invoice.paid_vnd)} /{" "}
                            {money(invoice.total_vnd)}
                          </span>
                        </div>
                        <div
                          className="invoice-progress"
                          role="progressbar"
                          aria-label={`Đã thu ${Math.round(paidShare)}%`}
                          aria-valuenow={Math.round(paidShare)}
                          aria-valuemin={0}
                          aria-valuemax={100}
                        >
                          <i style={{ width: `${paidShare}%` }} />
                        </div>
                        {invoice.balance_vnd > 0 ? (
                          <strong className="invoice-balance">
                            Còn {money(invoice.balance_vnd)}
                          </strong>
                        ) : (
                          <strong className="invoice-balance is-done">
                            Đã thu đủ
                          </strong>
                        )}
                      </div>
                      <div className="invoice-status">
                        <span className={`invoice-pill tone-${state.tone}`}>
                          {state.label}
                        </span>
                        <small>Hạn {dateLabel(invoice.due_date)}</small>
                        {claimed.has(invoice.id) && (
                          <small className="invoice-claimed">
                            Khách báo đã chuyển
                          </small>
                        )}
                      </div>
                      <div className="invoice-actions">
                        {confirmCash === invoice.id ? (
                          <div className="cash-confirm" role="group">
                            <span>
                              Ghi nhận đã thu tiền mặt{" "}
                              {money(invoice.balance_vnd)}? Không hoàn tác được.
                            </span>
                            <button
                              className="button small"
                              onClick={() => {
                                setConfirmCash(null);
                                void run(
                                  () =>
                                    api.post(
                                      `/landlord/invoices/${invoice.id}/payments`,
                                      {
                                        amount_vnd: invoice.balance_vnd,
                                        method: "cash",
                                      },
                                    ),
                                  `Đã ghi nhận ${money(invoice.balance_vnd)} tiền mặt cho ${monthLabel(invoice.period).toLowerCase()}.`,
                                );
                              }}
                            >
                              Xác nhận đã thu
                            </button>
                            <button
                              className="button small outline"
                              onClick={() => setConfirmCash(null)}
                            >
                              Hủy
                            </button>
                          </div>
                        ) : (
                          <>
                            {invoice.balance_vnd > 0 && landlord && (
                              <button
                                className="button small outline"
                                onClick={() => setConfirmCash(invoice.id)}
                              >
                                Thu tiền mặt
                              </button>
                            )}
                            {invoice.balance_vnd > 0 && !landlord && (
                              <button
                                className="button small"
                                disabled={claimed.has(invoice.id)}
                                onClick={() =>
                                  void run(
                                    () =>
                                      api.post(
                                        `/invoices/${invoice.id}/claims`,
                                        {
                                          amount_vnd: invoice.balance_vnd,
                                          reference: `Chuyển khoản kỳ ${invoice.period}`,
                                        },
                                      ),
                                    "Đã báo chủ nhà. Hóa đơn đổi trạng thái khi chủ nhà xác nhận đã nhận tiền.",
                                  )
                                }
                              >
                                Báo đã chuyển {money(invoice.balance_vnd)}
                              </button>
                            )}
                            <button
                              className="text-button"
                              onClick={() => void open(invoice)}
                            >
                              Xem hóa đơn
                            </button>
                            {invoice.paid_vnd > 0 && (
                              <button
                                className="text-button"
                                onClick={() => void openDetail(invoice)}
                              >
                                Biên lai
                              </button>
                            )}
                          </>
                        )}
                      </div>
                    </li>
                  );
                })}
              </ul>
            )}
            <Pager unit="hóa đơn" {...pagedInvoices.pagerProps} />
          </>
        )}
        {landlord && data.summary.periods.length > 0 && (
          <details className="billing-periods">
            <summary>Tổng hợp theo tháng</summary>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th>Tháng</th>
                    <th>Phải thu</th>
                    <th>Đã thu</th>
                    <th>Còn nợ</th>
                    <th>Hóa đơn quá hạn</th>
                  </tr>
                </thead>
                <tbody>
                  {data.summary.periods.map((row) => (
                    <tr key={row.period}>
                      <td>{monthLabel(row.period)}</td>
                      <td>{money(row.billed_vnd)}</td>
                      <td>{money(row.collected_vnd)}</td>
                      <td>{money(row.outstanding_vnd)}</td>
                      <td>{row.overdue_invoices}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        )}
      </section>
      {landlord && (
        <section className="panel billing-create">
          <div className="billing-section-head">
            <h2>Lập hóa đơn tháng mới</h2>
            <label className="period-field">
              Tháng
              <input
                type="month"
                value={period}
                onChange={(e) => setPeriod(e.target.value)}
              />
            </label>
          </div>
          <p className="subtle">
            Nhập chỉ số công tơ cuối tháng cho từng phòng. Để trống chỉ số đầu
            kỳ thì hệ thống lấy số cuối kỳ trước. Hóa đơn gồm tiền phòng, điện,
            nước và phí theo hợp đồng.
          </p>
          {data.leases.length === 0 && (
            <p className="subtle">Chưa có hợp đồng đang hiệu lực.</p>
          )}
          <div className="meter-list">
            {data.leases.map((lease) => {
              const values = reading[lease.id] || {
                e_start: "",
                e_end: "",
                w_start: "",
                w_end: "",
              };
              const set = (key: string, value: string) =>
                setReading({
                  ...reading,
                  [lease.id]: { ...values, [key]: value },
                });
              const existing = data.invoices.find(
                (item) => item.lease_id === lease.id && item.period === period,
              );
              const field = (
                key: keyof typeof values,
                label: string,
                hint?: string,
              ) => (
                <label>
                  {label}
                  <input
                    type="number"
                    min={0}
                    step="any"
                    inputMode="decimal"
                    value={values[key]}
                    onChange={(e) => set(key, e.target.value)}
                    placeholder={hint}
                    disabled={Boolean(existing)}
                  />
                </label>
              );
              return (
                <form
                  key={lease.id}
                  className="meter-card"
                  aria-label={`Chốt số ${lease.room_id}`}
                  onSubmit={(e) => {
                    e.preventDefault();
                    void run(
                      async () => {
                        await api.post(
                          `/landlord/leases/${lease.id}/readings`,
                          {
                            period,
                            electricity_start: num(values.e_start),
                            electricity_end: num(values.e_end),
                            water_start: num(values.w_start),
                            water_end: num(values.w_end),
                          },
                        );
                        await api.post(
                          `/landlord/leases/${lease.id}/invoices`,
                          {
                            period,
                          },
                        );
                      },
                      `Đã lập hóa đơn ${monthLabel(period).toLowerCase()} cho ${roomName(lease)}.`,
                    );
                  }}
                >
                  <div className="meter-card-head">
                    <strong>{roomName(lease)}</strong>
                    <span>Tiền phòng {money(lease.rent_vnd)}/tháng</span>
                  </div>
                  {existing ? (
                    <p className="meter-done">
                      <Icon name="check" size={16} /> Đã lập hóa đơn{" "}
                      {monthLabel(period).toLowerCase()} (
                      {money(existing.total_vnd)}).
                    </p>
                  ) : (
                    <>
                      <fieldset>
                        <legend>Điện (kWh)</legend>
                        {field("e_start", "Đầu kỳ", "số kỳ trước")}
                        {field("e_end", "Cuối kỳ")}
                      </fieldset>
                      <fieldset>
                        <legend>Nước (m³)</legend>
                        {field("w_start", "Đầu kỳ", "số kỳ trước")}
                        {field("w_end", "Cuối kỳ")}
                      </fieldset>
                      <button className="button small">
                        Lập hóa đơn {monthLabel(period).toLowerCase()}
                      </button>
                    </>
                  )}
                </form>
              );
            })}
          </div>
        </section>
      )}
      {doc && (
        <DocumentViewer
          title={doc.title}
          html={doc.html}
          onClose={() => setDoc(null)}
        />
      )}
    </>
  );
}
// ------------------------------------------------------------ maintenance
// Ảnh sự cố không công khai: tải bằng fetch có bearer token rồi tạo object
// URL; hủy toàn bộ object URL khi rời trang (FE-05).
function TicketPhotos({
  api,
  photos,
  title,
}: {
  api: Api;
  photos: Photo[];
  title: string;
}) {
  const [urls, setUrls] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const ids = photos.map((photo) => photo.id).join(",");
  useEffect(() => {
    const list = ids ? ids.split(",") : [];
    const created: string[] = [];
    let active = true;
    void (async () => {
      for (const id of list) {
        try {
          const url = await api.blobUrl(`/media/${id}`);
          created.push(url);
          if (active) setUrls((current) => ({ ...current, [id]: url }));
          else URL.revokeObjectURL(url);
        } catch (err) {
          if (active) setError((err as Error).message);
        }
      }
    })();
    return () => {
      active = false;
      created.forEach((url) => URL.revokeObjectURL(url));
    };
  }, [api, ids]);
  const shown = photos.filter((photo) => urls[photo.id]);
  if (!photos.length) return null;
  return (
    <div className="ticket-photos">
      <small>Ảnh đính kèm ({photos.length})</small>
      {error && <small className="input-hint">{error}</small>}
      <div className="media-grid">
        {photos.map((photo) =>
          urls[photo.id] ? (
            <img
              key={photo.id}
              src={urls[photo.id]}
              alt={`Ảnh sự cố ${title}`}
            />
          ) : (
            <span key={photo.id} className="subtle" aria-label="Đang tải ảnh">
              …
            </span>
          ),
        )}
      </div>
      {!shown.length && !error && (
        <small className="input-hint" role="status">
          Đang tải ảnh…
        </small>
      )}
    </div>
  );
}
export function MaintenancePage({ api, side }: { api: Api; side: Side }) {
  const load = useCallback(async () => {
    const tickets = await api.get<Ticket[]>("/maintenance");
    const leases =
      side === "renter"
        ? (await api.get<Lease[]>("/leases")).filter(
            (l) => l.status === "active",
          )
        : [];
    return { tickets, leases };
  }, [api, side]);
  const { data, error, setError, act } = useLoad(load, {
    tickets: [] as Ticket[],
    leases: [] as Lease[],
  });
  const pagedTickets = usePager(data.tickets);
  const [form, setForm] = useState({
    room_id: "",
    title: "",
    description: "",
    priority: "normal",
  });
  const [notes, setNotes] = useState<Record<string, string>>({});
  // FE-05: tối đa 5 ảnh đính kèm; chỉ tải lên sau khi ticket đã được tạo.
  const TICKET_MAX_PHOTOS = 5;
  const [pending, setPending] = useState<File[]>([]);
  const [photoNote, setPhotoNote] = useState<string | null>(null);
  const choosePhotos = (files: FileList | null) => {
    const chosen = Array.from(files ?? []).slice(0, TICKET_MAX_PHOTOS);
    setPending(chosen);
    setPhotoNote(
      (files?.length ?? 0) > TICKET_MAX_PHOTOS
        ? `Chỉ nhận tối đa ${TICKET_MAX_PHOTOS} ảnh; đã bỏ phần thừa.`
        : null,
    );
  };
  const update = (ticket: Ticket, body: Record<string, unknown>) =>
    act(() =>
      api.patch(`/maintenance/${ticket.id}`, {
        ...body,
        note: notes[ticket.id] || null,
      }),
    );
  const report = () =>
    act(async () => {
      const ticket = await api.post<{ id: string }>("/maintenance", form);
      for (const [index, file] of pending.entries()) {
        setPhotoNote(`Đang tải ảnh ${index + 1}/${pending.length}…`);
        await api.upload(`/maintenance/${ticket.id}/media`, file);
      }
      setForm({
        room_id: form.room_id,
        title: "",
        description: "",
        priority: "normal",
      });
      setPending([]);
      setPhotoNote(null);
    });
  return (
    <>
      <Heading
        eyebrow="SỬA CHỮA & BẢO TRÌ"
        title={
          side === "landlord"
            ? "Yêu cầu sửa chữa"
            : "Báo hỏng & theo dõi sửa chữa"
        }
        text={
          side === "landlord"
            ? "Tiếp nhận, phân công kỹ thuật, ghi chi phí và cập nhật tiến độ; khách xác nhận hoàn tất hoặc mở lại."
            : "Chỉ người đang thuê phòng mới gửi được yêu cầu. Trường hợp khẩn, chọn mức Khẩn để chủ nhà nhận thông báo ngay."
        }
      />
      <ErrorNotice error={error} onClose={() => setError(null)} />
      {side === "renter" && (
        <form
          className="panel inline-form"
          aria-label="Báo hỏng"
          onSubmit={(e) => {
            e.preventDefault();
            void report();
          }}
        >
          <label>
            Phòng
            <select
              required
              value={form.room_id}
              onChange={(e) => setForm({ ...form, room_id: e.target.value })}
            >
              <option value="">Chọn phòng đang thuê</option>
              {data.leases.map((lease) => (
                <option key={lease.id} value={lease.room_id}>
                  {lease.room_id}
                </option>
              ))}
            </select>
          </label>
          <label>
            Vấn đề
            <input
              required
              minLength={3}
              value={form.title}
              onChange={(e) => setForm({ ...form, title: e.target.value })}
            />
          </label>
          <label>
            Mô tả
            <input
              required
              minLength={3}
              value={form.description}
              onChange={(e) =>
                setForm({ ...form, description: e.target.value })
              }
            />
          </label>
          <label>
            Mức độ
            <select
              value={form.priority}
              onChange={(e) => setForm({ ...form, priority: e.target.value })}
            >
              <option value="low">Thấp</option>
              <option value="normal">Bình thường</option>
              <option value="urgent">Khẩn</option>
            </select>
          </label>
          <label>
            Ảnh đính kèm (tối đa {TICKET_MAX_PHOTOS})
            <input
              type="file"
              accept="image/jpeg,image/png,image/webp"
              multiple
              onChange={(e) => choosePhotos(e.target.files)}
            />
          </label>
          {(pending.length > 0 || photoNote) && (
            <small className="input-hint" role="status">
              {photoNote ||
                `${pending.length} ảnh sẽ tải lên sau khi yêu cầu được tạo.`}
            </small>
          )}
          <button className="button">Gửi yêu cầu</button>
        </form>
      )}
      <section className="panel">
        {!data.tickets.length ? (
          <EmptyState
            title="Chưa có yêu cầu"
            description="Yêu cầu sửa chữa xuất hiện tại đây."
            icon="refresh"
          />
        ) : (
          <>
            {pagedTickets.items.map((ticket) => (
              <article key={ticket.id} className="lead-card">
                <strong>
                  {ticket.priority === "urgent" ? "KHẨN · " : ""}
                  {ticket.title} · {ticket.room_id}
                </strong>
                <span>{ticket.description}</span>
                <span>
                  {ticketStatus[ticket.status] || ticket.status}
                  {ticket.assignee ? ` · ${ticket.assignee}` : ""}
                  {ticket.cost_vnd != null
                    ? ` · chi phí ${money(ticket.cost_vnd)}`
                    : ""}
                </span>
                <details>
                  <summary>Lịch sử ({ticket.timeline.length})</summary>
                  {ticket.timeline.map((entry, index) => (
                    <p key={index}>
                      {entry.at.slice(0, 16).replace("T", " ")} · {entry.by} ·{" "}
                      {ticketStatus[entry.status] || entry.status}
                      {entry.note ? ` · ${entry.note}` : ""}
                    </p>
                  ))}
                </details>
                <TicketPhotos
                  api={api}
                  photos={ticket.photos ?? []}
                  title={ticket.title}
                />
                <div className="inline-form">
                  <label>
                    Ghi chú
                    <input
                      value={notes[ticket.id] || ""}
                      onChange={(e) =>
                        setNotes({ ...notes, [ticket.id]: e.target.value })
                      }
                    />
                  </label>
                  {side === "landlord" &&
                    ["submitted", "reopened"].includes(ticket.status) && (
                      <button
                        className="button small"
                        onClick={() =>
                          void update(ticket, {
                            status: "assigned",
                            assignee: notes[ticket.id] || "Kỹ thuật",
                          })
                        }
                      >
                        Phân công
                      </button>
                    )}
                  {side === "landlord" &&
                    ["submitted", "assigned", "reopened"].includes(
                      ticket.status,
                    ) && (
                      <button
                        className="button small outline"
                        onClick={() =>
                          void update(ticket, { status: "in_progress" })
                        }
                      >
                        Bắt đầu xử lý
                      </button>
                    )}
                  {side === "landlord" &&
                    [
                      "submitted",
                      "assigned",
                      "in_progress",
                      "reopened",
                    ].includes(ticket.status) && (
                      <button
                        className="button small outline"
                        onClick={() =>
                          void update(ticket, { status: "resolved" })
                        }
                      >
                        Đã xử lý
                      </button>
                    )}
                  {side === "renter" && ticket.status === "resolved" && (
                    <>
                      <button
                        className="button small"
                        onClick={() =>
                          void update(ticket, { status: "closed" })
                        }
                      >
                        Xác nhận xong
                      </button>
                      <button
                        className="button small outline"
                        onClick={() =>
                          void update(ticket, { status: "reopened" })
                        }
                      >
                        Mở lại (cần ghi chú)
                      </button>
                    </>
                  )}
                </div>
              </article>
            ))}
            <Pager unit="yêu cầu" {...pagedTickets.pagerProps} />
          </>
        )}
      </section>
    </>
  );
}
// ------------------------------------------------------------ chi phí sử dụng
// Chưa có API v1 cho chỉ số điện nước/sử dụng theo hợp đồng, nên trang này là
// khung trung thực: nói rõ chưa kích hoạt thay vì hiện số minh họa dễ gây hiểu
// nhầm là dữ liệu thật.
export function UsagePage({ side }: { side: Side }) {
  return (
    <>
      <Heading
        eyebrow="PHÒNG ĐANG THUÊ"
        title="Chi phí sử dụng"
        text="Điện, nước và chi phí phát sinh theo hợp đồng — số ghi hai phía giữa bạn và chủ nhà."
      />
      <section className="panel">
        <EmptyState
          title="Chưa kích hoạt"
          description="Chi phí sử dụng sẽ bật khi bạn thuê qua HomeMatch. Hiện chưa có dữ liệu thật nên trang này để trống thay vì hiện số minh họa."
          icon="coin"
        />
        {side !== "renter" && (
          <p className="subtle">Trang này dành cho không gian người thuê.</p>
        )}
      </section>
    </>
  );
}
