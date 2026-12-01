import { amenities, roomTypeLabels } from "../types";
// Danh sách điều trợ lý ghi nhớ giữa các phiên (FR-22), dùng ở trang Tài khoản và
// trang "Nhu cầu của tôi". Chỉ hiển thị dữ liệu máy chủ trả về; memory không chứa
// tiền, thu nhập hay điểm đến.
export interface MemoryState {
  consented: boolean;
  memory: {
    fields: Record<string, unknown>;
    source_session: string;
    updated_at: string;
    preference_details?: PreferenceDetail[];
  } | null;
}
interface PreferenceDetail {
  key: string;
  sessions: number;
  from_saved: boolean;
}
const memoryLabels: Record<string, string> = {
  city: "Thành phố",
  area: "Khu vực",
  room_type: "Loại chỗ ở",
  bedrooms: "Số phòng ngủ",
  preferences: "Tiện ích quan tâm",
  soft_description: "Mô tả ưu tiên",
};
// Nguồn của từng sở thích: máy chủ tính, trang này chỉ diễn đạt lại.
const preferenceSource = ({ sessions, from_saved }: PreferenceDetail) => {
  const parts = [];
  if (sessions > 0) parts.push(`đã chọn trong ${sessions} phiên`);
  if (from_saved) parts.push("gợi ý từ phòng đã lưu");
  return parts.join(", ");
};
const memoryValue = (field: string, value: unknown) => {
  if (field === "preferences" && Array.isArray(value))
    return value.map((id) => amenities[id] || id).join(", ");
  if (field === "room_type")
    return (
      roomTypeLabels[value as keyof typeof roomTypeLabels] || String(value)
    );
  return String(value);
};
function memoryEntries(memory: MemoryState | null) {
  const preferenceDetails = memory?.memory?.preference_details ?? [];
  const remembered = memory?.memory
    ? Object.entries(memory.memory.fields).filter(
        ([field, value]) =>
          value != null &&
          !(Array.isArray(value) && value.length === 0) &&
          !(field === "preferences" && preferenceDetails.length > 0),
      )
    : [];
  return { remembered, preferenceDetails };
}
export function hasMemory(memory: MemoryState | null) {
  const { remembered, preferenceDetails } = memoryEntries(memory);
  return remembered.length > 0 || preferenceDetails.length > 0;
}
// onDelete nhận đường dẫn API cần gọi DELETE; trang cha tự tải lại sau khi xoá.
export function MemoryList({
  memory,
  busy,
  onDelete,
}: {
  memory: MemoryState | null;
  busy: boolean;
  onDelete: (path: string) => void;
}) {
  const { remembered, preferenceDetails } = memoryEntries(memory);
  if (!hasMemory(memory))
    return (
      <p className="subtle">
        Chưa có gì. Sở thích sẽ được ghi nhớ sau lần xác nhận hồ sơ tiếp theo.
      </p>
    );
  return (
    <>
      <ul className="memory-list">
        {remembered.map(([field, value]) => (
          <li key={field}>
            <span>
              <strong>{memoryLabels[field] || field}:</strong>{" "}
              {memoryValue(field, value)}
            </span>
            <button
              className="text-button"
              disabled={busy}
              onClick={() => onDelete(`/me/memory/${field}`)}
            >
              Xóa
            </button>
          </li>
        ))}
        {preferenceDetails.map((detail) => (
          <li key={detail.key}>
            <span>
              <strong>{amenities[detail.key] || detail.key}:</strong>{" "}
              {preferenceSource(detail)}
            </span>
            <button
              className="text-button"
              disabled={busy}
              aria-label={`Xóa sở thích ${amenities[detail.key] || detail.key}`}
              onClick={() => onDelete(`/me/memory/preferences/${detail.key}`)}
            >
              Xóa
            </button>
          </li>
        ))}
      </ul>
      <button
        className="button outline small"
        disabled={busy}
        onClick={() => onDelete("/me/memory")}
      >
        Xóa toàn bộ ghi nhớ
      </button>
    </>
  );
}
