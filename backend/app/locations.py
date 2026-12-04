"""Canonical city/area names and the aliases renters actually type.

Areas use the district names renters and listings still use after the
01/07/2025 administrative merger; ward-level geography is not modelled here.
Matching runs on diacritic-free, casefolded text with word boundaries.
"""
from __future__ import annotations

import json
import os
import re
import unicodedata
from pathlib import Path


def fold(text: str) -> str:
    value = unicodedata.normalize("NFD", unicodedata.normalize("NFC", text).casefold()).replace("đ", "d")
    value = "".join(char for char in value if not unicodedata.combining(char))
    return " ".join(value.replace(".", " ").split())


CITY_ALIASES: dict[str, tuple[str, ...]] = {
    "TP.HCM": ("tp hcm", "tphcm", "hcm", "ho chi minh", "sai gon", "saigon", "sg"),
    "Hà Nội": ("ha noi", "hanoi", "hn"),
}

_HCM_NUMBERED = {f"Quận {n}": (f"quan {n}", f"q {n}", f"q{n}") for n in (1, 3, 4, 5, 6, 7, 8, 10, 11, 12)}
_HCM_NAMED = {
    "Quận Bình Thạnh": ("binh thanh",),
    "Quận Gò Vấp": ("go vap",),
    "Quận Phú Nhuận": ("phu nhuan",),
    "Quận Tân Bình": ("tan binh",),
    "Quận Tân Phú": ("tan phu",),
    "Quận Bình Tân": ("binh tan",),
    # Sau sáp nhập 01/07/2025, Quận 9 (cùng Quận 2) thuộc TP. Thủ Đức — khách vẫn
    # gõ tên quận cũ ("khu công nghệ cao Quận 9"); nhận dạng về tên khu mới.
    "TP. Thủ Đức": ("thu duc", "quan 9", "q9", "q 9"),
    "Huyện Bình Chánh": ("binh chanh",),
    "Huyện Nhà Bè": ("nha be",),
    "Huyện Hóc Môn": ("hoc mon",),
    "Huyện Củ Chi": ("cu chi",),
}
_HANOI_NAMED = {
    "Quận Ba Đình": ("ba dinh",),
    "Quận Hoàn Kiếm": ("hoan kiem",),
    "Quận Đống Đa": ("dong da",),
    "Quận Hai Bà Trưng": ("hai ba trung",),
    "Quận Cầu Giấy": ("cau giay",),
    "Quận Thanh Xuân": ("thanh xuan",),
    "Quận Hoàng Mai": ("hoang mai",),
    "Quận Long Biên": ("long bien",),
    "Quận Tây Hồ": ("tay ho",),
    "Quận Bắc Từ Liêm": ("bac tu liem",),
    "Quận Nam Từ Liêm": ("nam tu liem",),
    "Quận Hà Đông": ("ha dong",),
    # 04/12: các huyện có phòng thật trong catalog Chợ Tốt (Gia Lâm ~190 tin).
    "Huyện Gia Lâm": ("gia lam",),
    "Huyện Thanh Trì": ("thanh tri",),
    "Huyện Hoài Đức": ("hoai duc",),
    "Huyện Đông Anh": ("dong anh",),
    "Huyện Thanh Oai": ("thanh oai",),
    "Huyện Chương Mỹ": ("chuong my",),
    "Huyện Đan Phượng": ("dan phuong",),
}
AREA_ALIASES: dict[str, dict[str, tuple[str, ...]]] = {
    "TP.HCM": {**_HCM_NUMBERED, **_HCM_NAMED},
    "Hà Nội": _HANOI_NAMED,
}


def _pattern(alias: str) -> re.Pattern:
    return re.compile(r"(?<![a-z0-9])" + re.escape(alias) + r"(?![a-z0-9])")


def _with_prefixes(canonical: str, aliases: tuple[str, ...]) -> tuple[str, ...]:
    # "Quận Bình Thạnh", "quan binh thanh" and "binh thanh" all name the same area.
    return tuple(dict.fromkeys((fold(canonical), *aliases, *(f"quan {alias}" for alias in aliases))))


_CITY_PATTERNS = [(city, _pattern(alias)) for city, aliases in CITY_ALIASES.items()
                  for alias in (fold(city), *aliases)]
_AREA_PATTERNS = sorted(
    ((city, area, alias, _pattern(alias)) for city, areas in AREA_ALIASES.items()
     for area, aliases in areas.items() for alias in _with_prefixes(area, aliases)),
    key=lambda item: -len(item[2]),  # longest alias first: "nam tu liem" before "tu liem"
)


# --- 04/12: phường/xã sau sáp nhập 01/07/2025 → quận cũ của kho ---
# Bảng data/wards.json lập từ catalog Chợ Tốt (data.build_wards): mỗi tên phường mới hoặc
# cũ kèm số tin theo quận cũ. Chỉ nhận khi khách gõ RÕ tiền tố "phường/p./xã/thị trấn",
# vì tên trần va với địa danh khác ("gần Bách Khoa" là trường, không phải phường Bách
# Khoa; "Sài Gòn" là thành phố, không phải phường Sài Gòn). Phường số ("Phường 15") có ở
# nhiều quận nên bỏ. Phường trải nhiều quận cũ thì không đoán quận.
_WARDS_PATH = Path(os.getenv(
    "HOMEMATCH_WARDS_PATH", Path(__file__).resolve().parents[2] / "data" / "wards.json"))
_WARD_PREFIXES = ("phuong", "p", "xa", "thi tran", "tt")
_WARD_KIND = re.compile(r"^(?:phuong|xa|thi tran)\s+")
_WARD_MIN_SHARE = 0.1  # quận chiếm dưới 10% tin của phường coi là nhãn sai của tin đăng


def _load_wards() -> dict[tuple[str, str], dict]:
    if not _WARDS_PATH.exists():
        return {}
    merged: dict[tuple[str, str], dict] = {}
    for item in json.loads(_WARDS_PATH.read_text(encoding="utf-8")).get("wards", []):
        bare = _WARD_KIND.sub("", fold(item["name"]))
        if not bare or bare.isdigit():
            continue
        entry = merged.setdefault((item["city"], bare), {"names": [], "counts": {}})
        entry["names"].append(item["name"])
        for area, count in item["areas"].items():
            entry["counts"][area] = entry["counts"].get(area, 0) + count
    wards = {}
    for key, entry in merged.items():
        total = sum(entry["counts"].values())
        areas = sorted(area for area, count in entry["counts"].items() if count >= total * _WARD_MIN_SHARE)
        wards[key] = {"name": entry["names"][0], "city": key[0], "areas": areas}
    return wards


_WARDS = _load_wards()
_WARD_PATTERNS = sorted(
    ((ward, alias, _pattern(alias)) for (_, bare), ward in _WARDS.items()
     for alias in (f"{prefix} {bare}" for prefix in _WARD_PREFIXES)),
    key=lambda item: -len(item[1]),
)


def find_wards(text: str, city: str | None = None) -> list[dict]:
    """Mọi phường/xã khách gõ kèm tiền tố, mỗi mục {name, city, areas}; `city` giới hạn
    khi đã biết. Cùng một tên ở cả hai thành phố mà chưa biết thành phố thì trả cả hai."""
    value = fold(text)
    found: dict[tuple[str, str], dict] = {}
    for ward, _, pattern in _WARD_PATTERNS:
        if (city is None or ward["city"] == city) and pattern.search(value):
            found.setdefault((ward["city"], ward["name"]), ward)
    return list(found.values())


def _ward_area(text: str, city: str | None = None) -> str | None:
    """Quận cũ duy nhất của phường khách nêu; nhiều phường/quận hoặc không có → None."""
    areas = {(ward["city"], area) for ward in find_wards(text, city) for area in ward["areas"]}
    return areas.pop()[1] if len(areas) == 1 else None


def ward_city(text: str) -> str | None:
    """Thành phố của phường khách nêu, kể cả phường trải nhiều quận cũ (cùng một thành phố)."""
    cities = {ward["city"] for ward in find_wards(text)}
    return cities.pop() if len(cities) == 1 else None


def find_city(text: str) -> str | None:
    value = fold(text)
    found = {city for city, pattern in _CITY_PATTERNS if pattern.search(value)}
    return found.pop() if len(found) == 1 else None


def find_area(text: str, city: str | None = None) -> str | None:
    """First area named in the text, restricted to `city` when it is known. A district
    name wins; otherwise a prefixed ward that sits in a single old district."""
    value = fold(text)
    for area_city, area, _, pattern in _AREA_PATTERNS:
        if (city is None or area_city == city) and pattern.search(value):
            return area
    return _ward_area(text, city)


def city_for_area(area: str | None) -> str | None:
    """The single city a known area belongs to ("Bình Thạnh"/"Quận Bình Thạnh" → TP.HCM).
    None for anything unrecognised, so the city is never guessed from vague text."""
    if area is None:
        return None
    value = fold(area)
    matches = {area_city for area_city, area_name, alias, _ in _AREA_PATTERNS
               if value == fold(area_name) or value == alias}
    return matches.pop() if len(matches) == 1 else None


def canonical_city(value: str | None) -> str | None:
    if value is None:
        return None
    return find_city(value) or " ".join(value.split())


_AREA_NEGATION_BEFORE = re.compile(
    r"\b(?:khong|chang|dung|tranh|tru|ngoai|bo qua|ghet|xa)\b(?:\s+\w+){0,3}\s*$")


def stated_area(text: str) -> str | None:
    """30/11: quận khách nêu RÕ để thuê — đúng MỘT quận, không đứng sau từ phủ định/loại
    trừ ("không muốn ở Cầu Giấy", "tránh Gò Vấp", "xa Quận 1") và không liệt kê nhiều quận
    ("Cầu Giấy hoặc Đống Đa"). Dùng để ghi tất định khi model bỏ sót; mơ hồ thì None."""
    value = fold(text)
    found: set[str] = set()
    for _, area, _, pattern in _AREA_PATTERNS:
        for match in pattern.finditer(value):
            if _AREA_NEGATION_BEFORE.search(value[:match.start()]):
                return None
            found.add(area)
    # 04/12: phường gõ kèm tiền tố cũng là nơi nêu rõ; phường trải nhiều quận → mơ hồ.
    for ward, _, pattern in _WARD_PATTERNS:
        for match in pattern.finditer(value):
            if _AREA_NEGATION_BEFORE.search(value[:match.start()]):
                return None
            found.update(ward["areas"])
    return found.pop() if len(found) == 1 else None


def canonical_area(value: str | None, city: str | None = None) -> str | None:
    if value is None:
        return None
    return find_area(value, canonical_city(city)) or " ".join(value.split())



# --- 29/11: thành phố/tỉnh NGOÀI vùng phục vụ (chỉ có TP.HCM và Hà Nội) ---
# Khách hỏi "phòng ở Nha Trang" mà model tự ghi city=TP.HCM rồi công bố phòng Thủ Đức.
# Nhận diện tất định trên chữ GỐC (NFC, hạ chữ thường) chứ không trên chữ đã bỏ dấu, vì bỏ
# dấu làm va chạm: "đa năng"→"da nang", "hai phòng ngủ"→"hai phong ngu", "huệ"→"hue",
# "nhà trang trí"→"nha trang tri", "Vĩnh Hưng"→"vinh hung". Mỗi tỉnh có hai dạng:
# dạng CÓ DẤU (luôn nhận) và dạng KHÔNG DẤU (chỉ nhận khi đứng sau "ở/tại/về/TP…" hoặc đầu
# câu, hoặc tên ít va chạm). Tên phố ("đường Nha Trang", "phố Huế") không tính.
_STREET_BEFORE = r"(?<!pho )(?<!phố )(?<!duong )(?<!đường )(?<!ngo )(?<!ngõ )(?<!ngach )(?<!hem )(?<!hẻm )"
_LOCATIVE = (r"(?:(?<=\s)|^)(?:o|ở|tai|tại|ve|về|den|đến|toi|tới|ra|vao|vào|di|đi|tp|thanh pho|thành phố"
             r"|tinh|tỉnh|khu vuc|khu vực|khu|vung|vùng|quanh|gan|gần)\.?\s+(?:(?:tp|thanh pho|thành phố)\.?\s+)?")
# (tên hiển thị, dạng có dấu, dạng không dấu va chạm cao cần ngữ cảnh, dạng không dấu ít va chạm)
_OUT_OF_COVERAGE: tuple[tuple[str, str, str, str], ...] = (
    ("Đà Nẵng", r"đà nẵng|đà nang|đa nẵng|da nẵng", r"danang|da nang(?!\s+(?:tien ich|dung|nang))", ""),
    ("Nha Trang", r"nha trang(?!\s+(?:tri|bi|hoang|nha)\b)|khánh hòa|khánh hoà|cam ranh", "",
     r"nha trang(?!\s+(?:tri|bi|hoang|nha)\b)|nhatrang|khanh hoa|cam ranh"),
    ("Cần Thơ", r"cần thơ", "", r"can tho|cantho"),
    ("Hải Phòng", r"hải phòng", r"hai phong(?!\s+(?:ngu|tam|khach|bep|rieng|rong|wc|ve sinh|tro|chung|rieng)\b)", ""),
    ("Đà Lạt", r"đà lạt|lâm đồng|bảo lộc", "", r"da lat|dalat|lam dong|bao loc"),
    ("Huế", r"huế|thừa thiên", r"hue|thua thien hue", ""),
    ("Vũng Tàu", r"vũng tàu|bà rịa", "", r"vung tau|ba ria"),
    ("Biên Hòa", r"biên hòa|biên hoà|đồng nai|long thành", "", r"bien hoa|dong nai"),
    # "di an" không dấu = "đi ăn" → chỉ nhận khi đứng sau "ở/tại/về…" (dạng va chạm cao).
    ("Bình Dương", r"bình dương|thủ dầu một|dĩ an|thuận an|bến cát", r"di an",
     r"binh duong|thu dau mot|thuan an|ben cat"),
    ("Quy Nhơn", r"quy nhơn|bình định", "", r"quy nhon|binh dinh"),
    ("Phú Quốc", r"phú quốc|kiên giang|rạch giá", "", r"phu quoc|kien giang|rach gia"),
    ("Hạ Long", r"hạ long|quảng ninh|cẩm phả", "", r"ha long|quang ninh|cam pha"),
    ("Vinh", r"nghệ an", r"vinh(?!\s+(?:hung|loc|tuy|phuc|long|niem|tru|yen|an|hai|ngoc|thanh|thuan|khanh"
             r"|loi|cuu|my|hoa|phu|xuan|lac|tuong|bao|nghiep|quang|son)\b)|nghe an", ""),
    ("Buôn Ma Thuột", r"buôn ma thuột|đắk lắk|đắc lắc|buon ma thuot", "", r"buon me thuot|buon ma thuot|dak lak|daklak"),
    ("Vĩnh Phúc", r"vĩnh phúc", "", r"vinh phuc"),
    ("Thanh Hóa", r"thanh hóa|thanh hoá", "", r"thanh hoa"),
    ("Nam Định", r"nam định|thái bình|ninh bình", "", r"nam dinh|thai binh|ninh binh"),
    ("Bắc Ninh", r"bắc ninh|bắc giang|thái nguyên|hải dương|hưng yên", "", r"bac ninh|bac giang|thai nguyen|hai duong|hung yen"),
    ("Gia Lai", r"pleiku|gia lai|kon tum", "", r"pleiku|gia lai|kon tum"),
    ("Tây Ninh", r"tây ninh|tiền giang|mỹ tho|bến tre|cà mau|an giang|long xuyên", "",
     r"tay ninh|tien giang|my tho|ben tre|ca mau|an giang|long xuyen"),
)
_OOC_PATTERNS = [
    (name,
     re.compile(_STREET_BEFORE + r"(?<![\w])(?:" + accent + r")(?![\w])") if accent else None,
     re.compile(r"(?:" + _LOCATIVE + r"|^)(?:" + risky + r")(?![\w])") if risky else None,
     re.compile(_STREET_BEFORE + r"(?<![\w])(?:" + plain + r")(?![\w])") if plain else None)
    for name, accent, risky, plain in _OUT_OF_COVERAGE]


# Từ 01/07/2025 hai tỉnh này thuộc TP.HCM; kho vẫn chưa có tin ở đó nên chỉ đổi cách nói.
MERGED_INTO_HCM = frozenset({"Bình Dương", "Vũng Tàu"})


def find_unsupported_city(text: str) -> str | None:
    """Tên thành phố/tỉnh ngoài vùng phục vụ khách nêu, hoặc None. Câu có nhắc TP.HCM/Hà Nội
    (hoặc một quận của hai nơi đó) thì trả None — khách còn lựa chọn trong vùng phục vụ."""
    if find_city(text) or find_area(text):
        return None
    folded_value = fold(text)
    if any(pattern.search(folded_value) for _, pattern in _CITY_PATTERNS):
        return None
    raw = unicodedata.normalize("NFC", text).casefold()
    for name, accent, risky, plain in _OOC_PATTERNS:
        for pattern in (accent, risky, plain):
            if pattern is None:
                continue
            for match in pattern.finditer(raw):
                if not _NOT_SEEKING_BEFORE.search(raw[max(0, match.start() - 30):match.start()]):
                    return name
    return None


# Rà soát 29/11: tên tỉnh nhắc như QUÊ QUÁN, NƠI ĐI hay MÓN ĂN không phải nơi khách muốn thuê:
# "chủ nhà người Huế", "quê em ở Đà Nẵng", "mới từ Nha Trang vào", "bún bò Huế", "nhà hàng Đà
# Nẵng". Các câu này phải đi tiếp đường tìm phòng bình thường, không bị trả lời "ngoài phạm vi".
_NOT_SEEKING_BEFORE = re.compile(
    r"(?:\b(?:quê|que|người|nguoi|dân|dan|gốc|goc|từ|tu|bún bò|bun bo|bún|bun|bánh|banh|mì quảng|món|mon"
    r"|đặc sản|dac san|nhà hàng|nha hang|quán|quan an|xe khách|xe khach|chuyến|chuyen|biển số|bien so|cơm|com)"
    r"(?:\s+(?:mình|minh|em|tôi|toi|anh|chị|chi|tớ|to|nhà|nha|cũ|cu))?(?:\s+(?:ở|o|tại|tai))?\s*)$")


# --- AG-01: điểm mốc (điểm đến) từ danh mục tĩnh data/places.json ---

_PLACES_PATH = Path(os.getenv(
    "HOMEMATCH_PLACES_PATH",
    Path(__file__).resolve().parents[2] / "data" / "places.json"))


def _load_places() -> list[dict]:
    if not _PLACES_PATH.exists():
        return []
    return json.loads(_PLACES_PATH.read_text(encoding="utf-8")).get("places", [])


_PLACES: list[dict] = _load_places()
# Longest alias first so "bach khoa ha noi" wins over a bare "bk" inside the same text.
_PLACE_PATTERNS = sorted(
    ((place, alias, _pattern(fold(alias))) for place in _PLACES
     for alias in [*(place.get("names") or []), *(place.get("aliases") or [])]),
    key=lambda item: -len(fold(item[1])),
)


_PLACE_KINDS = (("school", ("dai hoc", "dh ", "hoc vien", "cao dang", "truong ")),
                ("hospital", ("benh vien",)),
                ("transit", ("ga ", "ben xe", "san bay")))


def place_kind(place: dict) -> str | None:
    """Loại điểm mốc: đọc trường `kind` của places.json trước (LOC-001); chỉ khi mục
    không có `kind` mới suy từ TÊN (dự phòng). Dùng để lọc nút "gần đâu?" theo
    đúng loại khách nhắc ("gần trường" → các trường)."""
    if place.get("kind"):
        return place["kind"]
    first = fold((place.get("names") or [""])[0]) + " "
    names = " ".join(fold(name) + " " for name in place.get("names") or [])
    # Tên bắt đầu bằng loại nào thì là loại đó ("Bệnh viện Đại học Y Dược" là bệnh viện).
    for kind, prefixes in _PLACE_KINDS:
        if any(first.startswith(prefix) for prefix in prefixes):
            return kind
    for kind, prefixes in _PLACE_KINDS:
        if any(names.startswith(prefix) or f" {prefix}" in names for prefix in prefixes):
            return kind
    return None


def _place_dto(place: dict) -> dict:
    return {"id": place["id"], "label": place["names"][0], "city": place["city"],
            "latitude": place["latitude"], "longitude": place["longitude"],
            "uncertainty_m": place.get("uncertainty_m", 500)}


# 30/11 (đo live L mx-3): "gần ĐH Sư Phạm HN" không khớp alias "Đại học Sư phạm Hà Nội" nên
# agent hỏi xác nhận trường mà nút lại là các trường khác. Viết tắt thông dụng được mở ra
# trên chữ đã bỏ dấu trước khi so alias (alias gốc vẫn khớp như cũ).
_PLACE_ABBREVIATIONS = ((re.compile(r"\bdh\b"), "dai hoc"), (re.compile(r"\bbv\b"), "benh vien"),
                        (re.compile(r"\bhv\b"), "hoc vien"), (re.compile(r"\bcd\b"), "cao dang"),
                        (re.compile(r"\bhn\b"), "ha noi"))


def _expand_place_abbreviations(value: str) -> str:
    for pattern, full in _PLACE_ABBREVIATIONS:
        value = pattern.sub(full, value)
    return value


def resolve_place_candidates(text: str, city: str | None = None) -> list[dict]:
    """Mọi điểm mốc khớp tốt nhất (alias dài nhất) trong câu — LOC-001.

    Một phần tử = khớp duy nhất; nhiều phần tử = mơ hồ (ví dụ "Bách Khoa" khi
    chưa biết thành phố khớp cả HUST lẫn HCMUT). `city` (khi đã biết) giới hạn
    kết quả. Danh sách rỗng khi không có điểm mốc nào."""
    if not _PLACE_PATTERNS:
        return []
    value = fold(text)
    expanded = _expand_place_abbreviations(value)
    if expanded != value:
        # Giữ cả câu gốc: có alias danh mục tự viết tắt ("ĐH Quốc tế - ĐHQG TP.HCM").
        value = f"{value} . {expanded}"
    matches: dict[str, dict] = {}
    best = -1
    for place, alias, pattern in _PLACE_PATTERNS:
        if city is not None and place["city"] != city:
            continue
        if pattern.search(value):
            length = len(fold(alias))
            if length > best:
                best, matches = length, {place["id"]: place}
            elif length == best:
                matches.setdefault(place["id"], place)
    return [_place_dto(place) for place in matches.values()]


def place_by_id(place_id: str) -> dict | None:
    place = next((item for item in _PLACES if item.get("id") == place_id), None)
    return _place_dto(place) if place else None


def resolve_place(text: str, city: str | None = None) -> dict | None:
    """Tên điểm mốc trong câu → điểm đến có tọa độ (AG-01).

    So khớp fold dấu theo ranh giới từ, ưu tiên alias dài nhất; `city` (khi đã
    biết) giới hạn kết quả. Hai điểm mốc khác thành phố khớp cùng độ dài alias
    mà chưa biết thành phố thì trả None (không đoán). Không có điểm mốc ngoài
    danh mục: trả None để luồng giữ nguyên hành vi cũ (hỏi/sắp theo khu vực)."""
    found = resolve_place_candidates(text, city)
    return found[0] if len(found) == 1 else None


# --- 04/12: dòng địa chỉ theo cách gọi sau sáp nhập ---
_AREA_KIND = re.compile(r"^(?:Quận|Huyện|TP\.)\s+(?=\D)")


def address_line(street: str | None, ward: str | None, ward_2025: str | None,
                 area: str | None, city: str | None = None) -> str:
    """"Đường X, Phường Tân Sơn (Tân Bình cũ), TP.HCM": phường mới đứng chính, quận cũ để
    trong ngoặc cho dễ hình dung. Tin chưa có phường mới thì giữ kiểu cũ (phường, quận).
    Khớp `addressLine` ở frontend/src/types.ts."""
    if ward_2025:
        old = _AREA_KIND.sub("", area.strip()) if area and area.strip() else ""
        parts = [street, f"{ward_2025} ({old} cũ)" if old else ward_2025, city]
    else:
        parts = [street, ward, area, city]
    return ", ".join(part.strip() for part in parts if part and part.strip())
