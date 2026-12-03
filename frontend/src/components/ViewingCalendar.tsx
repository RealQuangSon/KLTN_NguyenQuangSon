import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import type { Viewing } from "../types";
import { viewingStatusLabels } from "../types";
import { Icon, roomTitle } from "./Shared";

// Lịch tháng cho lịch xem phòng (dùng chung người thuê, chủ nhà, điều phối):
// lưới 7 cột bắt đầu thứ Hai, mỗi ô ngày hiện các lịch theo giờ, tô màu theo
// trạng thái. Bấm một ngày thì danh sách chi tiết của ngày đó hiện bên dưới
// (trang cha tự quyết hiển thị thẻ nào qua `renderDay`).

const WEEKDAYS = ["T2", "T3", "T4", "T5", "T6", "T7", "CN"];
const monthKey = (date: Date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}`;
const MAX_CHIPS = 3;

// Khoá ngày theo giờ máy (YYYY-MM-DD) — ô lịch là ngày người dùng nhìn thấy.
export const dateKey = (date: Date) =>
  `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
const fromKey = (key: string) => {
  const [y, m, d] = key.split("-").map(Number);
  return new Date(y, m - 1, d);
};
const timeLabel = (iso: string) =>
  new Intl.DateTimeFormat("vi-VN", {
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(iso));

// Ngày mở sẵn: ngày gần nhất từ hôm nay trở đi có lịch; không có thì ngày có
// lịch gần nhất trong quá khứ; danh sách rỗng thì hôm nay.
export function initialDay(items: Viewing[], now = new Date()): string {
  const today = dateKey(now);
  const keys = [
    ...new Set(items.map((item) => dateKey(new Date(item.requested_at)))),
  ].sort();
  return keys.find((key) => key >= today) ?? keys[keys.length - 1] ?? today;
}

export function ViewingCalendar({
  items,
  renderDay,
}: {
  items: Viewing[];
  renderDay: (dayItems: Viewing[]) => ReactNode;
}) {
  const [selected, setSelected] = useState(() => initialDay(items));
  const [month, setMonth] = useState(() => {
    const day = fromKey(initialDay(items));
    return new Date(day.getFullYear(), day.getMonth(), 1);
  });
  // Dữ liệu về sau lần render đầu: chọn lại ngày mở sẵn một lần, miễn người
  // dùng chưa tự bấm.
  const touched = useRef(false);
  const seeded = useRef(items.length > 0);
  useEffect(() => {
    if (touched.current || seeded.current || !items.length) return;
    seeded.current = true;
    const key = initialDay(items);
    const day = fromKey(key);
    setSelected(key);
    setMonth(new Date(day.getFullYear(), day.getMonth(), 1));
  }, [items]);
  const byDay = useMemo(() => {
    const map = new Map<string, Viewing[]>();
    for (const item of items) {
      const key = dateKey(new Date(item.requested_at));
      map.set(key, [...(map.get(key) ?? []), item]);
    }
    for (const list of map.values())
      list.sort((a, b) => a.requested_at.localeCompare(b.requested_at));
    return map;
  }, [items]);
  // Số lịch theo tháng (YYYY-MM) cho ô chọn tháng.
  const byMonth = useMemo(() => {
    const map = new Map<string, number>();
    for (const item of items) {
      const key = monthKey(new Date(item.requested_at));
      map.set(key, (map.get(key) ?? 0) + 1);
    }
    return map;
  }, [items]);
  // Ô chọn tháng/năm: nhảy thẳng tới tháng xa, khỏi bấm trái phải nhiều lần.
  const [pickerOpen, setPickerOpen] = useState(false);
  const [pickerYear, setPickerYear] = useState(month.getFullYear());
  const pickerRef = useRef<HTMLDivElement>(null);
  const pickerButton = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    if (!pickerOpen) return;
    const onPointer = (event: MouseEvent) => {
      if (!pickerRef.current?.contains(event.target as Node))
        setPickerOpen(false);
    };
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      setPickerOpen(false);
      pickerButton.current?.focus();
    };
    document.addEventListener("mousedown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, [pickerOpen]);
  const todayKey = dateKey(new Date());
  // Chưa có lịch nào: để trang cha hiện trạng thái trống của nó.
  if (!items.length) return <>{renderDay([])}</>;
  const offset = (month.getDay() + 6) % 7;
  const daysInMonth = new Date(
    month.getFullYear(),
    month.getMonth() + 1,
    0,
  ).getDate();
  const cellCount = Math.ceil((offset + daysInMonth) / 7) * 7;
  const cells = Array.from(
    { length: cellCount },
    (_, index) =>
      new Date(month.getFullYear(), month.getMonth(), 1 - offset + index),
  );
  // Sang tháng khác thì chọn luôn một ngày của tháng đó để phần chi tiết
  // bên dưới khớp với lưới: ngày có lịch gần hôm nay nhất, không có thì hôm
  // nay (nếu cùng tháng) hoặc mùng 1.
  const goMonth = (first: Date) => {
    touched.current = true;
    const prefix = monthKey(first);
    const keys = [...byDay.keys()].filter((key) => key.startsWith(prefix));
    setMonth(first);
    setSelected(
      keys.length
        ? initialDay(
            keys.flatMap((key) => byDay.get(key) ?? []),
            new Date(),
          )
        : todayKey.startsWith(prefix)
          ? todayKey
          : dateKey(first),
    );
  };
  const shiftMonth = (delta: number) =>
    goMonth(new Date(month.getFullYear(), month.getMonth() + delta, 1));
  const togglePicker = () => {
    setPickerYear(month.getFullYear());
    setPickerOpen(!pickerOpen);
  };
  const choosePickerMonth = (index: number) => {
    setPickerOpen(false);
    goMonth(new Date(pickerYear, index, 1));
    pickerButton.current?.focus();
  };
  const pick = (date: Date) => {
    touched.current = true;
    setSelected(dateKey(date));
    if (date.getMonth() !== month.getMonth())
      setMonth(new Date(date.getFullYear(), date.getMonth(), 1));
  };
  const goToday = () => pick(new Date());
  const monthLabel = new Intl.DateTimeFormat("vi-VN", {
    month: "long",
    year: "numeric",
  }).format(month);
  const monthCount = cells
    .filter((date) => date.getMonth() === month.getMonth())
    .reduce((sum, date) => sum + (byDay.get(dateKey(date))?.length ?? 0), 0);
  const selectedItems = byDay.get(selected) ?? [];
  const selectedLabel = new Intl.DateTimeFormat("vi-VN", {
    weekday: "long",
    day: "numeric",
    month: "long",
    year: "numeric",
  }).format(fromKey(selected));
  return (
    <div className="viewing-calendar">
      <div className="cal-toolbar">
        <div className="cal-title">
          <div className="cal-picker" ref={pickerRef}>
            <button
              type="button"
              ref={pickerButton}
              className="cal-month-button"
              aria-haspopup="dialog"
              aria-expanded={pickerOpen}
              aria-label={`${monthLabel.charAt(0).toUpperCase() + monthLabel.slice(1)}, bấm để chọn tháng khác`}
              onClick={togglePicker}
            >
              <span className="cal-month-label">
                {monthLabel.charAt(0).toUpperCase() + monthLabel.slice(1)}
              </span>
              <Icon name="chevron" size={16} />
            </button>
            {pickerOpen && (
              <div
                className="cal-picker-pop"
                role="dialog"
                aria-label="Chọn tháng"
              >
                <div className="cal-picker-year">
                  <button
                    type="button"
                    className="button outline small button-icon-only"
                    aria-label="Năm trước"
                    title="Năm trước"
                    onClick={() => setPickerYear(pickerYear - 1)}
                  >
                    <Icon name="back" size={15} />
                  </button>
                  <strong aria-live="polite">Năm {pickerYear}</strong>
                  <button
                    type="button"
                    className="button outline small button-icon-only"
                    aria-label="Năm sau"
                    title="Năm sau"
                    onClick={() => setPickerYear(pickerYear + 1)}
                  >
                    <Icon name="arrow" size={15} />
                  </button>
                </div>
                <div className="cal-picker-months">
                  {Array.from({ length: 12 }, (_, index) => {
                    const first = new Date(pickerYear, index, 1);
                    const count = byMonth.get(monthKey(first)) ?? 0;
                    const shown =
                      first.getFullYear() === month.getFullYear() &&
                      index === month.getMonth();
                    const isNow = monthKey(first) === todayKey.slice(0, 7);
                    return (
                      <button
                        type="button"
                        key={index}
                        className={`cal-picker-month${shown ? " is-selected" : ""}${isNow ? " is-now" : ""}`}
                        aria-pressed={shown}
                        aria-label={`Tháng ${index + 1} năm ${pickerYear}: ${count ? `${count} lịch xem` : "không có lịch"}`}
                        onClick={() => choosePickerMonth(index)}
                      >
                        Th {index + 1}
                        {count > 0 && <small aria-hidden="true">{count}</small>}
                      </button>
                    );
                  })}
                </div>
              </div>
            )}
          </div>
          <span>{monthCount} lịch xem trong tháng</span>
        </div>
        <div className="cal-nav">
          <button
            type="button"
            className="button outline small"
            onClick={goToday}
          >
            Hôm nay
          </button>
          <button
            type="button"
            className="button outline small button-icon-only"
            aria-label="Tháng trước"
            title="Tháng trước"
            onClick={() => shiftMonth(-1)}
          >
            <Icon name="back" size={16} />
          </button>
          <button
            type="button"
            className="button outline small button-icon-only"
            aria-label="Tháng sau"
            title="Tháng sau"
            onClick={() => shiftMonth(1)}
          >
            <Icon name="arrow" size={16} />
          </button>
        </div>
      </div>
      <div className="cal-grid" role="group" aria-label={`Lịch ${monthLabel}`}>
        {WEEKDAYS.map((day) => (
          <div className="cal-weekday" key={day} aria-hidden="true">
            {day}
          </div>
        ))}
        {cells.map((date) => {
          const key = dateKey(date);
          const dayItems = byDay.get(key) ?? [];
          const classes = [
            "cal-day",
            date.getMonth() !== month.getMonth() ? "is-outside" : "",
            key === todayKey ? "is-today" : "",
            key === selected ? "is-selected" : "",
            dayItems.length ? "has-items" : "",
          ];
          const fullLabel = new Intl.DateTimeFormat("vi-VN", {
            weekday: "long",
            day: "numeric",
            month: "long",
          }).format(date);
          return (
            <button
              type="button"
              key={key}
              className={classes.filter(Boolean).join(" ")}
              aria-pressed={key === selected}
              aria-label={`${fullLabel}${key === todayKey ? " (hôm nay)" : ""}: ${dayItems.length ? `${dayItems.length} lịch xem` : "không có lịch"}`}
              onClick={() => pick(date)}
            >
              <span className="cal-date">{date.getDate()}</span>
              {dayItems.length > 0 && (
                <span className="cal-events" aria-hidden="true">
                  {dayItems.slice(0, MAX_CHIPS).map((item) => (
                    <span
                      key={item.id}
                      className={`cal-chip s-${item.status}`}
                      title={`${timeLabel(item.requested_at)} · ${item.room_title ? roomTitle(item.room_title) : item.room_id} · ${viewingStatusLabels[item.status] ?? item.status}`}
                    >
                      <b>{timeLabel(item.requested_at)}</b>
                      <span>
                        {item.room_title
                          ? roomTitle(item.room_title)
                          : `Phòng ${item.room_id}`}
                      </span>
                    </span>
                  ))}
                  {dayItems.length > MAX_CHIPS && (
                    <span className="cal-more">
                      +{dayItems.length - MAX_CHIPS}
                      <span> lịch nữa</span>
                    </span>
                  )}
                </span>
              )}
            </button>
          );
        })}
      </div>
      <ul className="cal-legend" aria-label="Chú giải màu trạng thái">
        {(
          [
            "requested",
            "confirmed",
            "reschedule_proposed",
            "completed",
            "cancelled",
          ] as const
        ).map((status) => (
          <li key={status}>
            <i className={`s-${status}`} aria-hidden="true" />
            {status === "cancelled"
              ? "Đã hủy / không diễn ra"
              : viewingStatusLabels[status]}
          </li>
        ))}
      </ul>
      <section className="cal-day-detail" aria-live="polite">
        <div className="cal-day-heading">
          <h3>
            {selectedLabel.charAt(0).toUpperCase() + selectedLabel.slice(1)}
          </h3>
          <span>
            {selectedItems.length
              ? `${selectedItems.length} lịch xem`
              : "Không có lịch"}
          </span>
        </div>
        {selectedItems.length ? (
          renderDay(selectedItems)
        ) : (
          <p className="cal-empty">
            Ngày này chưa có lịch xem nào. Chọn ngày có lịch trên bảng để xem
            chi tiết.
          </p>
        )}
      </section>
    </div>
  );
}
