"""Lập bảng phường → quận cũ (data/wards.json) từ một snapshot catalog Chợ Tốt.

Sau sáp nhập 01/07/2025 khách gõ cả tên phường mới ("phường Tân Sơn") lẫn phường cũ
("phường Dịch Vọng"). Mỗi tin Chợ Tốt có quận cũ (`area`), phường cũ (`ward`) và phường
mới (`ward_2025`), nên bảng lấy từ chính dữ liệu thật, không tự đặt ra. Chỉ ghi tên
địa giới và số tin đếm được, không ghi gì của tin hay người đăng.

    .venv/bin/python -m data.build_wards .local/chotot/<snapshot-id>/catalog.json
"""
from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from pathlib import Path

OUTPUT = Path(__file__).resolve().parent / "wards.json"
UNKNOWN_AREAS = {"Không rõ", ""}


def build(rooms: list[dict], snapshot: str) -> dict:
    counts: dict[tuple[str, str, str], Counter] = defaultdict(Counter)
    for room in rooms:
        city, area = room.get("city"), room.get("area")
        if not city or not area or area in UNKNOWN_AREAS:
            continue
        for era, key in (("2025", "ward_2025"), ("old", "ward")):
            name = " ".join(str(room.get(key) or "").split())
            if name:
                counts[(city, era, name)][area] += 1
    wards = [{"city": city, "era": era, "name": name, "areas": dict(sorted(areas.items()))}
             for (city, era, name), areas in sorted(counts.items())]
    return {"source": f"Chợ Tốt snapshot {snapshot}", "wards": wards}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    data = json.loads(args.catalog.read_text(encoding="utf-8"))
    rooms = data["rooms"] if isinstance(data, dict) else data
    result = build(rooms, args.catalog.parent.name)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(f"{len(result['wards'])} phường/xã → {args.output}")


if __name__ == "__main__":
    main()
