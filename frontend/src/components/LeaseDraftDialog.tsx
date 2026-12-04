import { useEffect, useRef, useState } from "react";
import { Api, ApiError } from "../api";
import { fees as feeLabels } from "../types";
import { LoadingState } from "./LoadingState";
import { ErrorNotice, Icon, money } from "./Shared";

// Soạn hợp đồng từ lịch xem đã hoàn tất, ngay trong một popup: máy chủ trả
// sẵn thông tin hai bên, phòng và giá trị điền sẵn (GET /landlord/viewings/
// {id}/lease-draft); chủ nhà sửa rồi tạo bản nháp, xem văn bản, gửi khách.
// Ô nào tin không ghi (cọc, phí…) thì để trống, không tự đặt số.

type Party = { name: string | null; phone: string | null };
export interface LeaseDraft {
  viewing_id: string;
  renter_id: string;
  landlord: Party;
  renter: Party;
  room: {
    id: string;
    title: string;
    address: string | null;
    capacity: number | null;
    area_m2: number | null;
    rent_vnd: number | null;
    deposit_vnd: number | null;
    payment_cycle_months: number | null;
    min_lease_months: number | null;
    available_from: string | null;
    fees: {
      name: string;
      amount_vnd: number | null;
      mode: string;
      included_in_rent: boolean;
    }[];
  };
  defaults: {
    start_date: string;
    end_date: string;
    rent_vnd: number | null;
    deposit_vnd: number | null;
    payment_day: number;
    occupants: number;
    vehicles: number;
    terms: string;
  };
}

const TERM_CHOICES = [3, 6, 12, 24];
const FEE_MODE: Record<string, string> = {
  fixed: "/tháng",
  person: "/người/tháng",
  vehicle: "/xe/tháng",
  kwh: "/kWh",
  m3: "/m³",
};

// Ngày hết hạn = cùng ngày sau N tháng trừ 1 ngày ("12 tháng" đúng nghĩa trên văn bản).
export function leaseEndDate(start: string, months: number) {
  const [y, m, d] = start.split("-").map(Number);
  if (!y || !m || !d) return "";
  const index = m - 1 + months;
  const year = y + Math.floor(index / 12);
  const month = index % 12;
  const last = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  const end = new Date(Date.UTC(year, month, Math.min(d, last)));
  end.setUTCDate(end.getUTCDate() - 1);
  return end.toISOString().slice(0, 10);
}

function monthsBetween(start: string, end: string) {
  for (const months of TERM_CHOICES)
    if (leaseEndDate(start, months) === end) return months;
  return null;
}

const errorText = (err: unknown) =>
  err instanceof ApiError || err instanceof Error
    ? err.message
    : "Yêu cầu chưa hoàn tất.";

function PartyCard({
  label,
  name,
  phone,
  missing,
}: {
  label: string;
  name: string | null;
  phone: string | null;
  missing: string;
}) {
  return (
    <div className="lease-party">
      <span className="eyebrow">{label}</span>
      <strong>{name || "Chưa có tên"}</strong>
      <span>{phone || "Chưa có số điện thoại"}</span>
      {(!name || !phone) && <small>{missing}</small>}
    </div>
  );
}

export function LeaseDraftDialog({
  api,
  viewingId,
  onClose,
  onDone,
}: {
  api: Api;
  viewingId: string;
  onClose: () => void;
  // Gọi khi đã tạo hợp đồng (sent = đã gửi khách chấp thuận) để trang tải lại.
  onDone: (leaseId: string, sent: boolean) => void;
}) {
  const [draft, setDraft] = useState<LeaseDraft | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [form, setForm] = useState({
    start_date: "",
    end_date: "",
    rent_vnd: "",
    deposit_vnd: "",
    payment_day: "5",
    occupants: "1",
    vehicles: "1",
    terms: "",
  });
  // Sau khi tạo: id + văn bản để xem trước và gửi khách.
  const [created, setCreated] = useState<{ id: string; html: string } | null>(
    null,
  );
  const frame = useRef<HTMLIFrameElement>(null);

  useEffect(() => {
    let live = true;
    api
      .get<LeaseDraft>(
        `/landlord/viewings/${encodeURIComponent(viewingId)}/lease-draft`,
      )
      .then((data) => {
        if (!live) return;
        setDraft(data);
        const d = data.defaults;
        setForm({
          start_date: d.start_date,
          end_date: d.end_date,
          rent_vnd: d.rent_vnd == null ? "" : String(d.rent_vnd),
          deposit_vnd: d.deposit_vnd == null ? "" : String(d.deposit_vnd),
          payment_day: String(d.payment_day),
          occupants: String(d.occupants),
          vehicles: String(d.vehicles),
          terms: d.terms,
        });
      })
      .catch((err) => live && setError(errorText(err)));
    return () => {
      live = false;
    };
  }, [api, viewingId]);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !busy) onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [busy, onClose]);

  const set = (key: keyof typeof form) => (value: string) =>
    setForm((prev) => ({ ...prev, [key]: value }));
  const term = form.start_date
    ? monthsBetween(form.start_date, form.end_date)
    : null;

  const submit = async () => {
    if (!draft) return;
    setBusy(true);
    setError(null);
    try {
      const lease = await api.post<{ id: string }>("/landlord/leases", {
        room_id: draft.room.id,
        viewing_id: draft.viewing_id,
        start_date: form.start_date,
        end_date: form.end_date,
        rent_vnd: form.rent_vnd ? Number(form.rent_vnd) : undefined,
        deposit_vnd: form.deposit_vnd ? Number(form.deposit_vnd) : undefined,
        payment_day: Number(form.payment_day),
        occupants: Number(form.occupants),
        vehicles: Number(form.vehicles),
        terms: form.terms.trim() || undefined,
      });
      const doc = await api.get<{ html: string }>(
        `/leases/${lease.id}/document`,
      );
      setCreated({ id: lease.id, html: doc.html });
    } catch (err) {
      setError(errorText(err));
    } finally {
      setBusy(false);
    }
  };

  const send = async () => {
    if (!created) return;
    setBusy(true);
    setError(null);
    try {
      await api.post(`/landlord/leases/${created.id}/send`, {});
      onDone(created.id, true);
    } catch (err) {
      setError(errorText(err));
      setBusy(false);
    }
  };

  const title = created ? "Xem lại hợp đồng" : "Soạn hợp đồng thuê";
  return (
    <div className="modal-backdrop">
      <section
        className={`panel modal lease-modal${created ? " is-preview" : ""}`}
        role="dialog"
        aria-modal="true"
        aria-label={title}
      >
        <button
          type="button"
          className="icon-button modal-close"
          aria-label="Đóng"
          onClick={() => (created ? onDone(created.id, false) : onClose())}
          disabled={busy}
        >
          <Icon name="close" size={19} />
        </button>
        <h2>{title}</h2>
        <ErrorNotice error={error} onClose={() => setError(null)} />
        {!draft && !error && <LoadingState label="Đang lấy thông tin…" />}
        {draft && created && (
          <>
            <p>
              Bản nháp đã tạo. Kiểm tra văn bản rồi gửi khách chấp thuận; khách
              chưa thấy hợp đồng cho tới khi bạn gửi.
            </p>
            <iframe
              ref={frame}
              title="Văn bản hợp đồng"
              className="document-frame"
              sandbox="allow-modals allow-same-origin"
              srcDoc={`<!doctype html><meta charset="utf-8">${created.html}`}
            />
            <div className="form-actions">
              <button
                className="button"
                onClick={() => void send()}
                disabled={busy}
              >
                <Icon name="send" size={15} /> Gửi khách chấp thuận
              </button>
              <button
                className="button outline"
                onClick={() => frame.current?.contentWindow?.print()}
                disabled={busy}
              >
                In / Lưu PDF
              </button>
              <button
                className="text-button"
                onClick={() => onDone(created.id, false)}
                disabled={busy}
              >
                Để nháp, gửi sau
              </button>
            </div>
          </>
        )}
        {draft && !created && (
          <form
            onSubmit={(e) => {
              e.preventDefault();
              void submit();
            }}
          >
            <div className="lease-parties">
              <PartyCard
                label="Bên cho thuê (bạn)"
                name={draft.landlord.name}
                phone={draft.landlord.phone}
                missing="Bổ sung ở Hồ sơ để văn bản tự điền; chỗ trống sẽ để dòng chấm."
              />
              <PartyCard
                label="Bên thuê"
                name={draft.renter.name}
                phone={draft.renter.phone}
                missing="Khách chưa để lại; văn bản để dòng chấm để điền tay."
              />
            </div>
            <div className="lease-room">
              <strong>{draft.room.title}</strong>
              {draft.room.address && <span>{draft.room.address}</span>}
              <span className="subtle">
                {[
                  draft.room.area_m2 ? `${draft.room.area_m2} m²` : null,
                  draft.room.capacity
                    ? `tối đa ${draft.room.capacity} người`
                    : null,
                  draft.room.min_lease_months
                    ? `tin ghi thuê tối thiểu ${draft.room.min_lease_months} tháng`
                    : null,
                  draft.room.payment_cycle_months
                    ? `đóng ${draft.room.payment_cycle_months} tháng/lần`
                    : null,
                ]
                  .filter(Boolean)
                  .join(" · ")}
              </span>
              {draft.room.fees.length > 0 && (
                <ul className="lease-fees">
                  {draft.room.fees.map((fee) => (
                    <li key={fee.name}>
                      {feeLabels[fee.name] ?? fee.name}:{" "}
                      {fee.included_in_rent
                        ? "đã gồm trong giá thuê"
                        : fee.amount_vnd == null
                          ? "tin chưa ghi"
                          : `${money(fee.amount_vnd)}${FEE_MODE[fee.mode] ?? ""}`}
                    </li>
                  ))}
                </ul>
              )}
            </div>
            <div className="form-grid">
              <label>
                Ngày bắt đầu
                <input
                  type="date"
                  required
                  value={form.start_date}
                  onChange={(e) => {
                    const start = e.target.value;
                    setForm((prev) => ({
                      ...prev,
                      start_date: start,
                      end_date:
                        term && start
                          ? leaseEndDate(start, term)
                          : prev.end_date,
                    }));
                  }}
                />
              </label>
              <label>
                Ngày kết thúc
                <input
                  type="date"
                  required
                  min={form.start_date || undefined}
                  value={form.end_date}
                  onChange={(e) => set("end_date")(e.target.value)}
                />
              </label>
            </div>
            <div
              className="chip-row lease-terms"
              role="group"
              aria-label="Thời hạn thuê"
            >
              {TERM_CHOICES.map((months) => (
                <button
                  type="button"
                  key={months}
                  className={
                    term === months ? "button small" : "button small outline"
                  }
                  aria-pressed={term === months}
                  disabled={!form.start_date}
                  onClick={() =>
                    set("end_date")(leaseEndDate(form.start_date, months))
                  }
                >
                  {months} tháng
                </button>
              ))}
            </div>
            <div className="form-grid">
              <label>
                Giá thuê (₫/tháng)
                <input
                  type="number"
                  min={1}
                  required
                  aria-label="Giá thuê (₫/tháng)"
                  value={form.rent_vnd}
                  onChange={(e) => set("rent_vnd")(e.target.value)}
                />
                {form.rent_vnd && (
                  <small className="money-hint">{money(Number(form.rent_vnd))}</small>
                )}
              </label>
              <label>
                Tiền cọc (₫)
                <input
                  type="number"
                  min={0}
                  required
                  placeholder={
                    draft.room.deposit_vnd == null ? "Tin chưa ghi" : undefined
                  }
                  aria-label="Tiền cọc (₫)"
                  value={form.deposit_vnd}
                  onChange={(e) => set("deposit_vnd")(e.target.value)}
                />
                {form.deposit_vnd && (
                  <small className="money-hint">{money(Number(form.deposit_vnd))}</small>
                )}
              </label>
              <label>
                Hạn đóng tiền hằng tháng (ngày)
                <input
                  type="number"
                  min={1}
                  max={28}
                  required
                  value={form.payment_day}
                  onChange={(e) => set("payment_day")(e.target.value)}
                />
              </label>
              <label>
                Số người ở
                <input
                  type="number"
                  min={1}
                  max={20}
                  required
                  value={form.occupants}
                  onChange={(e) => set("occupants")(e.target.value)}
                />
              </label>
              <label>
                Số xe gửi
                <input
                  type="number"
                  min={0}
                  max={20}
                  required
                  value={form.vehicles}
                  onChange={(e) => set("vehicles")(e.target.value)}
                />
              </label>
            </div>
            <label className="lease-terms-text">
              Thỏa thuận riêng (Điều 4 của hợp đồng)
              <textarea
                rows={6}
                maxLength={5000}
                value={form.terms}
                onChange={(e) => set("terms")(e.target.value)}
              />
            </label>
            <p className="input-hint">
              CCCD và nơi thường trú không lưu trong ứng dụng; văn bản để dòng
              chấm cho hai bên điền khi in. Chấp thuận trong ứng dụng không
              thay chữ ký số.
            </p>
            <div className="form-actions">
              <button className="button" disabled={busy}>
                {busy ? "Đang tạo…" : "Tạo bản nháp và xem văn bản"}
              </button>
              <button
                type="button"
                className="text-button"
                onClick={onClose}
                disabled={busy}
              >
                Hủy
              </button>
            </div>
          </form>
        )}
      </section>
    </div>
  );
}
