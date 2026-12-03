"""Bốn lỗi lộ qua lượt đo live 29/11 (vòng 2), sửa theo LỚP cách nói.

Mọi câu là cách diễn đạt riêng, không lấy từ bộ held-out. Offline: model giả.
"""
import json
import re
from types import SimpleNamespace

import pytest

from backend.app.agent_loop import build_tools, chat_budget_hint
from backend.app.agent_executor import execute_tool
from backend.app.agents import ToolBox
from backend.app.interpreter import (DemoInterpreter, OpenAIInterpreter, budget_hint, budget_range,
                                     budget_scope_hint, income_amount, people_hint, relative_budget,
                                     rent_budget_hint, strip_income)
from backend.app.locations import find_unsupported_city
from backend.app.service import HomeMatchService


# --- 1. Dấu hiệu tiền THUÊ -------------------------------------------------

@pytest.mark.parametrize("text", [
    "khu Quận 10, tiền phòng khoảng 3 triệu thôi, chưa tính điện nước",
    "giá phòng 3tr, điện nước tính riêng",
    "tiền nhà tầm 4 triệu",
    "giá thuê phòng 3,5 triệu",
    "tim phong 3 trieu khong bao gom dien nuoc",
    "3 triệu thôi, ngoài ra điện nước và wifi",
    "mình trả 3tr, điện nước trả riêng nhé",
    "tính riêng điện nước, phòng khoảng 4 triệu",
    "tien phong 3 trieu chua gom phi dich vu",
    "không tính tiền điện nước, 3 triệu",
])
def test_rent_scope_cues(text):
    assert budget_scope_hint(text) == "rent"


@pytest.mark.parametrize("text", [
    "tiền nhà cả điện nước 4 triệu",
    "tiền phòng cộng điện nước tối đa 4 triệu",
    "giá phòng và điện nước 4tr",
    "tổng tháng 5 triệu",
    "bao gồm điện nước 4 triệu",
    "tiền thuê 3 triệu cả điện nước",
    "tong chi phi moi thang 5 trieu",
])
def test_total_scope_cues_still_total(text):
    assert budget_scope_hint(text) == "total"


@pytest.mark.parametrize("text", [
    "giá dưới 3 triệu",
    "tầm 3 triệu",
    "phòng có điện nước riêng 3 triệu",     # công tơ riêng, không phải cách tính tiền
    "ưu tiên phòng có điện nước riêng",
    "không phí môi giới, 3 triệu",
    "phòng đẹp gần chợ",
])
def test_scope_not_guessed(text):
    assert budget_scope_hint(text) is None


# --- 2. "N triệu M" ---------------------------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("bao luôn điện nước wifi tối đa 3 triệu 8", 3_800_000),
    ("3tr8", 3_800_000),
    ("giá 3 tr 8 thôi", 3_800_000),
    ("tầm 3 củ 8", 3_800_000),
    ("3 triệu 2", 3_200_000),
    ("dưới 4 triệu 25", 4_250_000),
    ("3 triệu rưỡi", 3_500_000),
    ("3 cây rưỡi", 3_500_000),
    ("3 trieu 8", 3_800_000),
    ("3 triệu 5 ạ", 3_500_000),
    ("3 triệu 8 thôi", 3_800_000),
])
def test_n_trieu_m_amounts(text, expected):
    assert budget_hint(text) == expected
    assert rent_budget_hint(text) == expected
    assert chat_budget_hint(text, None) == expected


@pytest.mark.parametrize("text", [
    "3 triệu 2 người",
    "3 triệu 1 phòng ngủ",
    "5 triệu 20 m2",
    "3 triệu, 2 người",
    "dưới 4 triệu 2 phòng",
    "3 triệu 5 năm",
    "3 triệu 2pn",
    "3 triệu 2 sinh viên",
    "3 triệu 1 xe máy",
    "4 triệu 3 tầng",
    "3 trieu 2 nguoi o",
])
def test_trailing_number_that_belongs_to_a_unit_is_not_absorbed(text):
    base = int(re.search(r"\d+", text).group()) * 1_000_000
    assert budget_hint(text) == base
    assert chat_budget_hint(text, None) == base


def test_decimal_base_does_not_take_a_tail():
    assert budget_hint("3,5 triệu 2") == 3_500_000


def test_income_with_tail_is_still_income():
    text = "lương 12 triệu 5, tìm phòng 3 triệu"
    assert income_amount(text) == 12_500_000
    assert "12" not in strip_income(text)
    assert budget_hint(text) == 3_000_000
    assert budget_hint("mình kiếm được 12 triệu 5 mỗi tháng") is None


def test_relative_and_range_use_the_tail():
    assert relative_budget("nới thêm 1 triệu 5")["amount_vnd"] == 1_500_000
    assert relative_budget("nới thêm 1 triệu 2 người")["amount_vnd"] == 1_000_000
    assert budget_range("từ 3 đến 4 triệu 5") == (3_000_000, 4_500_000)
    assert budget_range("từ 3 đến 4 triệu 2 người") == (3_000_000, 4_000_000)


# --- 3. Số người trên chữ không dấu -----------------------------------------

@pytest.mark.parametrize("text, expected", [
    ("tim phong Thanh Xuan cho 3 sinh vien, moi thang khong qua 6tr", 3),
    ("tìm phòng cho 3 sinh viên", 3),
    ("o 2 nguoi", 2),
    ("cho 4 nguoi o", 4),
    ("nhom 3 nguoi", 3),
    ("3 ban cung thue", 3),
    ("2 dua o chung", 2),
    ("2 vo chong tre", 2),
    ("3 sv nu can phong", 3),
    ("hai sinh viên ở ghép", 2),
])
def test_people_count_on_folded_text(text, expected):
    assert people_hint(text)[0] == expected


@pytest.mark.parametrize("text", [
    "2 phong ngu",
    "3 tang",
    "2 xe may",
    "3 trieu",
    "quan 3",
    "thu 2",
    "can ho 3 phong ngu 2 wc",
    "3 ban cong",
])
def test_people_not_read_from_other_numbers(text):
    assert people_hint(text)[0] is None


def test_adult_child_mirror_of_diacritic_behaviour():
    assert people_hint("2 nguoi lon 1 tre em") == people_hint("2 người lớn 1 trẻ em")


def test_demo_interpreter_reads_folded_people_and_budget():
    extraction = DemoInterpreter().extract(
        "tim phong Thanh Xuan cho 3 sinh vien, moi thang khong qua 6tr")
    assert extraction.people == 3


# --- 4. Thành phố ngoài vùng phục vụ ----------------------------------------

@pytest.mark.parametrize("text, name", [
    ("có phòng nào ở Nha Trang không, tầm 3 triệu", "Nha Trang"),
    ("tim tro o nha trang 3tr", "Nha Trang"),
    ("phòng trọ Đà Nẵng dưới 3 triệu", "Đà Nẵng"),
    ("tim phong o da nang", "Đà Nẵng"),
    ("tìm trọ ở Hải Phòng", "Hải Phòng"),
    ("o hai phong gia re", "Hải Phòng"),
    ("Cần Thơ có phòng không", "Cần Thơ"),
    ("thuê phòng ở Huế", "Huế"),
    ("tìm phòng ở hue 2 triệu", "Huế"),
    ("phòng gần Vũng Tàu", "Vũng Tàu"),
    ("kiếm trọ Đà Lạt", "Đà Lạt"),
    ("tim phong dalat", "Đà Lạt"),
    ("trọ ở Biên Hòa", "Biên Hòa"),
    ("tìm trọ ở Thủ Dầu Một", "Bình Dương"),
    ("phòng ở Quy Nhơn", "Quy Nhơn"),
    ("thuê phòng Phú Quốc", "Phú Quốc"),
    ("tìm phòng ở Hạ Long", "Hạ Long"),
    ("tìm trọ ở Vinh", "Vinh"),
    ("trọ Buôn Ma Thuột", "Buôn Ma Thuột"),
])
def test_unsupported_city_is_detected(text, name):
    assert find_unsupported_city(text) == name


@pytest.mark.parametrize("text", [
    "phòng đa năng ở quận 7",
    "tim phong da nang dong bo",              # "đa năng dồn bộ": không có "ở/tại" trước
    "căn hộ hai phòng ngủ Cầu Giấy",
    "can ho hai phong ngu o Q7",
    "hai phòng tắm riêng",
    "nha trang tri dep o Go Vap",
    "nhà trang bị đầy đủ ở Hà Nội",
    "nha trang bi day du, Q3",
    "phòng cho cô Huệ ở Bình Thạnh",
    "o Vinh Hung Ha Noi",
    "Vĩnh Hưng Hoàng Mai",
    "gần Vinhomes Grand Park",
    "vinhomes ocean park",
    "gần phố Huế, Hai Bà Trưng",
    "đường Nha Trang quận 5",
    "ở Hà Nội hoặc Đà Nẵng đều được",
    "từ Huế vào Sài Gòn tìm phòng",
    "tìm phòng 3 triệu",
    "phòng ở Gò Vấp",
])
def test_names_that_collide_after_folding_are_not_flagged(text):
    assert find_unsupported_city(text) is None


@pytest.fixture
def loop_service(tmp_path, monkeypatch):
    monkeypatch.setenv("HOMEMATCH_CATALOG_PATH", "data/catalog/rooms.json")
    client = SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(
        create=lambda **kw: (_ for _ in ()).throw(AssertionError("model không được gọi")))))
    service = HomeMatchService(tmp_path / "ooc.sqlite",
                               interpreter=OpenAIInterpreter(client=client, model="fixture"))
    yield service
    service.close()


@pytest.mark.parametrize("text", [
    "có phòng nào ở Nha Trang không, tầm 3 triệu",
    "tìm trọ Đà Nẵng dưới 4 triệu",
    "tim phong o can tho 3tr",
    "kiếm phòng ở Huế cho 2 người",
])
def test_unsupported_city_turn_is_deterministic_in_loop_mode(loop_service, renter, text):
    sid = loop_service.create_session(renter)["session_id"]
    reply = loop_service.message(sid, renter, text)
    assert reply["status"] != "published"
    assert "TP.HCM" in reply["message"] and "Hà Nội" in reply["message"]
    draft = loop_service.session(sid, renter)["draft"]
    assert draft["city"] is None
    assert loop_service.results(sid, renter)["results"] == []


def test_unsupported_city_in_demo_mode_too(tmp_path, monkeypatch, renter):
    monkeypatch.setenv("HOMEMATCH_CATALOG_PATH", "data/catalog/rooms.json")
    service = HomeMatchService(tmp_path / "ooc-demo.sqlite")
    try:
        sid = service.create_session(renter)["session_id"]
        reply = service.message(sid, renter, "có phòng nào ở Nha Trang không, tầm 3 triệu")
        assert reply["status"] != "published" and "Hà Nội" in reply["message"]
        assert service.session(sid, renter)["draft"]["city"] is None
    finally:
        service.close()


def _update_needs(service, renter, sid, text, patch):
    box = ToolBox(max_steps=6)
    handlers = build_tools(service, service.repo.session(sid), renter, text, box)
    return execute_tool(service, box, sid, "turn-" + str(abs(hash(text + json.dumps(patch)))),
                        "update_needs", handlers["update_needs"]["fn"], {"patch": patch}, actor=renter)


@pytest.mark.parametrize("text", [
    "có phòng nào ở Nha Trang không, tầm 3 triệu",
    "tìm phòng tầm 3 triệu cho 2 người",
])
def test_model_written_city_without_user_backing_is_rejected(loop_service, renter, text):
    sid = loop_service.create_session(renter)["session_id"]
    result = _update_needs(loop_service, renter, sid, text, {"city": "TP.HCM"})
    assert result["ok"] is False and result["error"] == "city_not_stated"
    assert loop_service._draft(sid).city is None


@pytest.mark.parametrize("text, patch, city", [
    ("tìm phòng ở Sài Gòn tầm 3 triệu", {"city": "TP.HCM"}, "TP.HCM"),
    ("phòng ở Hà Nội", {"city": "Hà Nội"}, "Hà Nội"),
    ("phòng Gò Vấp tầm 3 triệu", {"city": "TP.HCM"}, "TP.HCM"),
    ("phong cau giay", {"city": "Hà Nội"}, "Hà Nội"),
    ("phòng Gò Vấp", {"area": "Gò Vấp"}, "TP.HCM"),   # ghim city bằng city_for_area
])
def test_model_written_city_backed_by_user_text_is_kept(loop_service, renter, text, patch, city):
    sid = loop_service.create_session(renter)["session_id"]
    result = _update_needs(loop_service, renter, sid, text, patch)
    assert result["ok"] is True, result
    assert loop_service._draft(sid).city == city


def test_city_confirmed_earlier_in_session_stays_writable(loop_service, renter):
    sid = loop_service.create_session(renter)["session_id"]
    assert _update_needs(loop_service, renter, sid, "phòng ở Hà Nội", {"city": "Hà Nội"})["ok"]
    # lượt sau không nhắc thành phố nhưng nháp đã có: ghi lại cùng giá trị vẫn được
    again = _update_needs(loop_service, renter, sid, "thêm máy lạnh", {"city": "Hà Nội"})
    assert again["ok"] is True
    # đổi sang thành phố khách chưa nêu thì bị chặn
    swapped = _update_needs(loop_service, renter, sid, "thêm máy lạnh", {"city": "TP.HCM"})
    assert swapped["ok"] is False and swapped["error"] == "city_not_stated"


# Rà soát 29/11: tên tỉnh nhắc như quê quán, nơi đi hay món ăn không phải nơi muốn thuê.
@pytest.mark.parametrize("text", [
    "chủ nhà người Huế có dễ tính không",
    "quê em ở Đà Nẵng, giờ cần phòng gần chỗ làm",
    "phòng có máy giặt, gần quán bún bò Huế",
    "mình mới từ Nha Trang vào, tìm phòng 3 triệu",
    "nhà hàng Đà Nẵng gần đó không",
    "toi muon di an com",
    "que minh o Can Tho, can phong gan cho lam",
    "gần đó có quán cơm Cần Thơ không",
])
def test_origin_food_or_travel_mentions_are_not_out_of_coverage(text):
    assert find_unsupported_city(text) is None


@pytest.mark.parametrize("text, city", [
    ("tìm phòng ở Đà Nẵng", "Đà Nẵng"),
    ("phong o di an binh duong", "Bình Dương"),
    ("chuyển ra Đà Nẵng làm, cần phòng", "Đà Nẵng"),
    ("có căn hộ nào ở Huế không", "Huế"),
    ("thuê trọ Biên Hòa tầm 2 triệu", "Biên Hòa"),
])
def test_seeking_an_out_of_coverage_city_is_still_detected(text, city):
    assert find_unsupported_city(text) == city


# 29/11 (đo live N, mx-2): "2ng" viết liền là 2 người; "ngày/nghìn" và "Ng." trong địa
# chỉ (viết tắt "Nguyễn") không phải số người.
@pytest.mark.parametrize("text, expected", [
    ("cần gấp phòng Q.Tân Phú, 2ng, ~3tr5 all in", (2, False)),
    ("p khép kín Ba Đình 3tr8 đổ lại 1ng", (1, False)),
    ("3 ng ở, 4tr", (3, False)),
    ("phong 2ng o ghep", (2, False)),
])
def test_glued_ng_abbreviation_is_people_count(text, expected):
    from backend.app.interpreter import people_hint
    assert people_hint(text) == expected


@pytest.mark.parametrize("text", [
    "thuê 2 ngày thôi", "cọc trước 5 nghìn", "nhà ở 12 Ng. Trãi", "gần 123 Ng Văn Cừ",
])
def test_ng_lookalikes_are_not_people(text):
    from backend.app.interpreter import people_hint
    assert people_hint(text) == (None, False)


# 30/11 (đo live M inc-2, N inc-1): nêu thu nhập + nơi thuê mà chưa nêu mức thuê → trả
# lời tất định: ghi nơi/số người, không lấy thu nhập làm trần, hỏi mức tiền KÈM NÚT.
@pytest.fixture
def full_catalog(tmp_path, monkeypatch):
    monkeypatch.setenv("HOMEMATCH_CATALOG_PATH", "data/catalog/rooms.json")
    service = HomeMatchService(tmp_path / "fixes-1130.sqlite")
    yield service
    service.close()


@pytest.mark.parametrize("text, area, people", [
    ("mỗi tháng mình làm được tầm 11 triệu, đang kiếm phòng ở Tân Bình", "Quận Tân Bình", None),
    ("hai vợ chồng thu nhập khoảng 25 triệu, cần phòng Hoàng Mai", "Quận Hoàng Mai", 2),
])
def test_income_without_budget_asks_budget_with_chips(full_catalog, renter, text, area, people):
    sid = full_catalog.create_session(renter)["session_id"]
    reply = full_catalog.message(sid, renter, text)
    draft = full_catalog._draft(sid)
    assert draft.budget_hint_vnd is None
    assert draft.area == area and draft.city
    if people:
        assert draft.people == people
    assert reply["status"] == "needs_clarification"
    assert reply["clarification"]["field"] == "budget_cap" and reply["clarification"]["options"]
    assert "11 triệu" not in reply["message"] and "25 triệu" not in reply["message"]


@pytest.mark.parametrize("text", [
    "thu nhập 9 triệu, tìm phòng Ba Đình tiền thuê dưới 3 triệu",
    "lương 15 triệu, muốn vay mua nhà",
    "lương 12 triệu thì nên thuê bao nhiêu?",
])
def test_income_with_budget_or_question_is_not_the_new_branch(text):
    from backend.app.interpreter import income_without_budget
    assert income_without_budget(text) is False


# 30/11 (đo live K, mx-1): "q.bthanh" không có trong bảng alias; model đọc ra Bình Thạnh và
# ghi kèm thành phố. Quận thật của kho thuộc đúng thành phố đó là căn cứ cho thành phố.
def test_model_city_backed_by_model_area_of_that_city_is_kept(loop_service, renter):
    sid = loop_service.create_session(renter)["session_id"]
    result = _update_needs(loop_service, renter, sid, "p tro q.bthanh <4tr 1ng",
                           {"city": "TP.HCM", "area": "Bình Thạnh"})
    assert result["ok"] is True, result
    assert loop_service._draft(sid).city == "TP.HCM"


@pytest.mark.parametrize("text, patch", [
    ("p tro q.bthanh", {"city": "Hà Nội", "area": "Bình Thạnh"}),          # quận không thuộc thành phố
    ("phòng ở Đà Nẵng quận Hải Châu", {"city": "TP.HCM", "area": "Hải Châu"}),  # không phải quận của kho
    ("phòng Nha Trang gần biển", {"city": "TP.HCM", "area": "Quận 1"}),     # khách nêu nơi ngoài phạm vi
])
def test_model_area_does_not_back_a_city_it_does_not_belong_to(loop_service, renter, text, patch):
    sid = loop_service.create_session(renter)["session_id"]
    result = _update_needs(loop_service, renter, sid, text, patch)
    assert result["ok"] is False and result["error"] in {"city_not_stated", "unknown_area"}
    assert loop_service._draft(sid).city is None


# 30/11 (đo live hội thoại change-mind): khách đổi thành phố giữa phiên — câu lượt này nêu
# thành phố mới là căn cứ, dù lượt trước đã nêu thành phố khác.
def test_city_change_mid_session_is_backed_by_the_new_message(loop_service, renter):
    sid = loop_service.create_session(renter)["session_id"]
    loop_service.repo.db.execute(
        "INSERT INTO hm_chat_transcripts VALUES(?,?,?,?,?,?,?,?)",
        ("t-1130", sid, renter.id, "user", "phòng Hà Nội Cầu Giấy 4 triệu", None, None,
         "2026-11-30T00:00:00+00:00"))
    assert _update_needs(loop_service, renter, sid, "phòng Hà Nội Cầu Giấy 4 triệu",
                         {"city": "Hà Nội", "area": "Cầu Giấy"})["ok"]
    changed = _update_needs(loop_service, renter, sid, "thôi đổi sang Quận 7 TP.HCM", {"city": "TP.HCM"})
    assert changed["ok"] is True, changed
    assert loop_service._draft(sid).city == "TP.HCM"


# 30/11 (đo live L mt-01): model ghi thành phố mà bỏ sót quận khách nêu rõ.
def test_area_named_by_user_is_added_when_model_writes_only_city(loop_service, renter):
    sid = loop_service.create_session(renter)["session_id"]
    result = _update_needs(loop_service, renter, sid, "tìm phòng Cầu Giấy", {"city": "Hà Nội"})
    assert result["ok"] is True, result
    draft = loop_service._draft(sid)
    assert draft.city == "Hà Nội" and draft.area == "Quận Cầu Giấy"


def test_area_of_another_city_is_not_added(loop_service, renter):
    sid = loop_service.create_session(renter)["session_id"]
    result = _update_needs(loop_service, renter, sid, "ở Hà Nội, không thích Gò Vấp", {"city": "Hà Nội"})
    assert result["ok"] is True, result
    assert loop_service._draft(sid).area is None


# 30/11 (đo live M nd-06): điểm mốc danh mục ghim thành phố khi nháp chưa có thành phố.
def test_catalog_landmark_pins_its_city(loop_service, renter):
    sid = loop_service.create_session(renter)["session_id"]
    result = _update_needs(loop_service, renter, sid,
                           "em làm ở Landmark 81, muốn thuê phòng gần chỗ làm tầm 5 triệu",
                           {"destination_text": "Landmark 81"})
    assert result["ok"] is True, result
    draft = loop_service._draft(sid)
    assert draft.destination is not None and draft.city == "TP.HCM"


@pytest.mark.parametrize("text, expected", [
    ("tìm phòng Cầu Giấy", "Quận Cầu Giấy"),
    ("phòng Cầu Giấy không quá 4 triệu", "Quận Cầu Giấy"),
    ("không cần gần trung tâm, phòng Quận 12 thôi", "Quận 12"),
    ("tìm phòng Hà Nội, không muốn ở Cầu Giấy", None),
    ("tránh khu Gò Vấp", None),
    ("phòng gần Cầu Giấy hoặc Đống Đa", None),
])
def test_stated_area_only_reads_one_unnegated_district(text, expected):
    from backend.app.locations import stated_area
    assert stated_area(text) == expected


def test_district_is_recorded_when_model_only_asks_the_budget(tmp_path, renter, monkeypatch):
    # Model không gọi update_needs mà chỉ hỏi mức tiền: trước đây nháp có Hà Nội nhưng mất quận.
    import sys
    sys.path.insert(0, "backend/tests")
    from test_harness_loop import FakeClient, call, message
    monkeypatch.setenv("HOMEMATCH_CATALOG_PATH", "data/catalog/rooms.json")
    service = HomeMatchService(tmp_path / "district.sqlite", interpreter=OpenAIInterpreter(
        client=FakeClient([message(tool_calls=[call("c1", "ask_user", field="budget_cap")])]),
        model="fixture-model"))
    try:
        sid = service.create_session(renter)["session_id"]
        service.message(sid, renter, "tìm phòng Cầu Giấy")
        draft = service._draft(sid)
        assert draft.city == "Hà Nội" and draft.area == "Quận Cầu Giấy"
    finally:
        service.close()


# 30/11 (đo live L rf-compare): tin ghi "gác cao 1m65", model viết "cao 1,65 m" — số đúng.
def test_unit_split_numbers_in_listing_ground_the_rewritten_number():
    from backend.app.agent_loop import check_numbers
    payload = ['{"title": "gác đúc cao 1m65", "rent_vnd": 2800000}']
    good = "Căn 2 có gác cao 1,65 m, tiền thuê 2.800.000 ₫."
    assert check_numbers(good, "căn 2 với căn 3 khác nhau chỗ nào?", payload) == good
    assert check_numbers("Mức 4,2 triệu nhé.", "tìm phòng tầm 4tr2", []) == "Mức 4,2 triệu nhé."


def test_invented_number_next_to_unit_split_listing_is_still_blocked():
    from backend.app.agent_loop import check_numbers
    payload = ['{"title": "gác đúc cao 1m65"}']
    assert check_numbers("Gác cao 1,75 m.", "so sánh", payload) != "Gác cao 1,75 m."


# 30/11 (đo live L mx-3): viết tắt "ĐH/BV/HV … HN" khớp điểm mốc danh mục, và update_needs
# chấp nhận điểm mốc đó là khách đã nêu.
@pytest.mark.parametrize("text, label", [
    ("e cần phòng gần ĐH Sư Phạm HN, tầm 2tr5 ạ", "Đại học Sư phạm Hà Nội"),
    ("gần BV Bạch Mai", "Bệnh viện Bạch Mai"),
    ("gần HV Ngân hàng", "Học viện Ngân hàng"),
])
def test_place_abbreviations_resolve(text, label):
    from backend.app.locations import resolve_place_candidates
    assert [item["label"] for item in resolve_place_candidates(text)] == [label]


def test_abbreviated_landmark_is_accepted_as_mentioned(loop_service, renter):
    sid = loop_service.create_session(renter)["session_id"]
    result = _update_needs(loop_service, renter, sid, "e cần phòng gần ĐH Sư Phạm HN, tầm 2tr5 ạ",
                           {"destination_text": "Đại học Sư phạm Hà Nội"})
    assert result["ok"] is True, result
    draft = loop_service._draft(sid)
    assert draft.destination is not None and "Sư phạm" in draft.destination.label
    assert draft.city == "Hà Nội"


@pytest.mark.parametrize("text", ["tìm phòng gần neu", "phòng trọ gần KTQD tầm 4 triệu"])
def test_rule_mode_landmark_pins_its_city(tmp_path, renter, text):
    # 02/12: chế độ luật nhận ra NEU nhưng không ghi Hà Nội, nên hỏi lại thành phố.
    service = HomeMatchService(tmp_path / "landmark.sqlite")
    try:
        sid = service.create_session(renter)["session_id"]
        service.message(sid, renter, text)
        draft = service._draft(sid)
        assert draft.destination and draft.destination.label == "Đại học Kinh tế Quốc dân"
        assert draft.city == "Hà Nội"
    finally:
        service.close()


def test_needs_page_can_clear_money_but_never_write_it(tmp_path, renter):
    # 02/12: trang "Nhu cầu của tôi" xoá được mức tiền trợ lý đọc từ câu khách,
    # nhưng patch vẫn không ghi được số tiền.
    from backend.app.models import DraftPatch
    from backend.app.service import DomainError
    service = HomeMatchService(tmp_path / "clear.sqlite")
    try:
        sid = service.create_session(renter)["session_id"]
        service.message(sid, renter, "tìm phòng Quận 7 TP.HCM tầm 4 triệu")
        draft = service._draft(sid)
        assert draft.budget_hint_vnd == 4000000
        revision = service.repo.session(sid)["draft_revision"]
        with pytest.raises(DomainError):
            service._patch_draft(sid, renter, DraftPatch(
                expected_draft_revision=revision, set={"budget_hint_vnd": 9000000}))
        service._patch_draft(sid, renter, DraftPatch(
            expected_draft_revision=revision,
            clear_fields=["city", "area", "budget_hint_vnd", "must_amenities", "min_area_m2"]))
        draft = service._draft(sid)
        assert (draft.city, draft.area, draft.budget_hint_vnd, draft.must_amenities) == (None, None, None, [])
    finally:
        service.close()


def test_merged_province_reply_says_it_now_belongs_to_hcm(tmp_path, monkeypatch, renter):
    # 04/12: từ 01/07/2025 Bình Dương thuộc TP.HCM — không nói là "ngoài TP.HCM".
    monkeypatch.setenv("HOMEMATCH_CATALOG_PATH", "data/catalog/rooms.json")
    service = HomeMatchService(tmp_path / "ooc-merged.sqlite")
    try:
        sid = service.create_session(renter)["session_id"]
        reply = service.message(sid, renter, "tìm trọ ở Thủ Dầu Một tầm 3 triệu")
        assert reply["status"] != "published"
        assert "đã thuộc TP.HCM" in reply["message"] and "Bình Dương" in reply["message"]
        assert service.session(sid, renter)["draft"]["city"] is None
    finally:
        service.close()


def test_ward_sentence_pins_city_and_old_district(tmp_path, monkeypatch, renter):
    # 04/12: "phường Tân Sơn" (tên sau sáp nhập) → TP.HCM, khu Tân Bình cũ.
    monkeypatch.setenv("HOMEMATCH_CATALOG_PATH", "data/catalog/rooms.json")
    service = HomeMatchService(tmp_path / "ward.sqlite")
    try:
        sid = service.create_session(renter)["session_id"]
        service.message(sid, renter, "tìm phòng trọ phường Tân Sơn tầm 4 triệu cho 1 người")
        draft = service.session(sid, renter)["draft"]
        assert draft["city"] == "TP.HCM" and draft["area"] == "Quận Tân Bình"
    finally:
        service.close()
