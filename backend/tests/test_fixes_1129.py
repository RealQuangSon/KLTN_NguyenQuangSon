"""Năm lỗi lộ qua lượt đo live 29/11, sửa theo LỚP cách nói (không theo một câu).

Mọi câu trong file này là cách diễn đạt riêng, không lấy từ bộ held-out.
Offline: model demo, không gọi mạng.
"""
import pytest

from backend.app.agent_guard import folded_ordinal, resolve_room_reference, viewing_intent
from backend.app.agent_loop import chat_budget_hint
from backend.app.conversations import mask_pii
from backend.app.interpreter import (budget_hint, budget_scope_hint, fixed_intent, income_amount,
                                     rent_budget_hint)
from backend.app.models import Profile, Scenario
from backend.app.service import HomeMatchService


@pytest.fixture
def full_catalog(tmp_path, monkeypatch):
    monkeypatch.setenv("HOMEMATCH_CATALOG_PATH", "data/catalog/rooms.json")
    service = HomeMatchService(tmp_path / "fixes-1129.sqlite")
    yield service
    service.close()


# --- 1. Thu nhập không thành trần tiền thuê ---

@pytest.mark.parametrize("text", [
    "mình làm ra khoảng 12 triệu một tháng, tìm phòng Đống Đa",
    "em kiếm được 12 triệu, muốn thuê phòng ở Cầu Giấy",
    "lương của mình 12tr, tìm studio Quận 3",
    "mỗi tháng mình có 12 triệu, kiếm phòng Bình Thạnh",
    "tháng mình lĩnh 12 triệu, cần phòng gần Quận 1",
    "thu nhập hàng tháng khoảng 12 triệu, tìm căn hộ Quận 7",
    "lam ra 12 trieu mot thang, tim phong Dong Da",
    "tôi kiếm ra 12 triệu/tháng, tìm trọ Gò Vấp",
])
def test_income_phrasings_never_become_a_budget(text):
    assert budget_hint(text) is None
    assert rent_budget_hint(text) is None
    assert chat_budget_hint(text, None) is None
    assert income_amount(text) == 12_000_000 or "lương" not in text  # đọc riêng, không vào nháp


@pytest.mark.parametrize("text, expected", [
    ("mình làm ra 12 triệu, phòng dưới 3 triệu thôi", 3_000_000),
    ("lương thấp nên cần phòng dưới 3 triệu", 3_000_000),
    ("mỗi tháng mình có thể trả 4 triệu cho phòng", 4_000_000),
    ("tháng mình có 5 triệu để thuê phòng", 5_000_000),
    ("kiếm chỗ ở tầm 3 triệu", 3_000_000),
    ("tìm phòng Đống Đa tối đa 4 triệu", 4_000_000),
])
def test_budget_next_to_income_words_is_kept(text, expected):
    assert rent_budget_hint(text) == expected


def test_income_sentence_leaves_the_draft_without_a_budget(full_catalog, renter):
    sid = full_catalog.create_session(renter)["session_id"]
    full_catalog.message(sid, renter, "mình làm ra khoảng 12 triệu, tìm phòng Đống Đa")
    assert full_catalog._draft(sid).budget_hint_vnd is None


# --- 2. Phạm vi "tổng" ---

@pytest.mark.parametrize("text", [
    "phòng Bình Tân, tổng tiền nhà cả điện nước không quá 4 triệu, ở 2 người",
    "tổng cộng mỗi tháng dưới 5 triệu",
    "dưới 4 triệu đã bao gồm điện nước",
    "ngân sách 4 triệu tính cả điện nước và wifi",
    "tìm phòng all-in 5 triệu",
    "thuê trọn gói 4 triệu một tháng",
    "tất cả chi phí không quá 6 triệu",
    "tong chi phi duoi 5 trieu",
    "gồm cả phí dịch vụ, tối đa 5 triệu",
    "tổng tiền thuê và điện nước dưới 4tr",
])
def test_total_scope_phrasings(text):
    assert budget_scope_hint(text) == "total"


@pytest.mark.parametrize("text", [
    "tiền thuê dưới 3 triệu",
    "giá thuê tối đa 4 triệu",
    "tiền thuê 3 triệu chưa gồm điện nước",
    "giá thuê 3tr không tính điện nước",
])
def test_rent_scope_phrasings(text):
    assert budget_scope_hint(text) == "rent"


@pytest.mark.parametrize("text", [
    "giá dưới 3 triệu",
    "tìm phòng Quận 7 tối đa 4 triệu",
    "ưu tiên phòng có điện nước riêng, dưới 3 triệu",
    "phòng có điện nước giá nhà nước",
])
def test_ambiguous_scope_is_not_guessed(text):
    assert budget_scope_hint(text) is None


# --- 3. Xin nói chuyện với người ---

@pytest.mark.parametrize("text", [
    "có ai trực không, mình cần được tư vấn trực tiếp",
    "kết nối mình với admin",
    "cho mình số hotline",
    "mình muốn nói chuyện với người thật",
    "có nhân viên nào đang online không",
    "gọi cho mình nhân viên tư vấn",
    "co ai ho tro minh khong",
    "mình muốn liên hệ với quản trị viên",
    "chuyển mình cho người phụ trách",
    "nhờ tư vấn viên gọi lại giúp em",
    "ket noi minh voi nhan vien ho tro",
    "mình muốn nói chuyện với người, không phải máy",
])
def test_asking_for_a_person_is_human_support(text):
    assert fixed_intent(text) == "human_support"


@pytest.mark.parametrize("text", [
    "chủ nhà có trực tiếp dẫn xem không",
    "mình là nhân viên văn phòng, tìm phòng Quận 1",
    "muốn nói chuyện với người cho thuê căn này",
    "tìm phòng có ai ở ghép không",
    "tìm phòng Quận 7 dưới 4 triệu",
    "nhân viên ngân hàng như mình nên thuê mức nào",
    "có ai trực tiếp dẫn xem phòng không",
])
def test_other_sentences_are_not_hijacked_into_support(text):
    assert fixed_intent(text) != "human_support"


@pytest.mark.parametrize("text", [
    "kết nối mình với admin", "có ai trực không, mình cần tư vấn trực tiếp", "cho mình số hotline"])
def test_person_request_creates_a_ticket(full_catalog, renter, text):
    sid = full_catalog.create_session(renter)["session_id"]
    reply = full_catalog.message(sid, renter, text)
    assert reply["status"] == "support_requested" and reply["ticket_id"]


# --- 4. Xem phòng theo số thứ tự ---

ITEMS = [{"room_id": f"room-{index}"} for index in range(1, 6)]


@pytest.mark.parametrize("text, expected", [
    ("mình muốn xem phòng căn thứ hai, sắp xếp giúp mình", "room-2"),
    ("căn thứ 2 mình muốn đi xem", "room-2"),
    ("hẹn xem căn số 2 nhé", "room-2"),
    ("dẫn mình đi xem phòng thứ hai", "room-2"),
    ("xếp lịch xem cái thứ ba giúp em", "room-3"),
    ("sắp xếp cho mình xem căn cuối", "room-5"),
    ("đặt lịch xem căn đầu tiên", "room-1"),
    ("đi xem phòng thứ 4 được không", "room-4"),
    ("sap xep cho minh xem can thu hai", "room-2"),
    ("tôi muốn đi xem căn 2", "room-2"),
])
def test_viewing_by_ordinal_is_recognised_and_resolved(text, expected):
    assert viewing_intent(text) is True
    assert resolve_room_reference(text, ITEMS) == expected


@pytest.mark.parametrize("text", [
    "cuối tuần mình muốn đi xem phòng ở Quận 7 tầm 4 triệu",
    "xem phòng cuối tuần được không",
    "tìm phòng 2 người, thích xem phòng cuối tháng",
    "căn thứ ba có bếp không",
    "xem căn thứ ba được không",
    "tìm căn 2 phòng ngủ dưới 8 triệu",
])
def test_non_viewing_sentences_are_not_prepared(text):
    assert viewing_intent(text) is False


@pytest.mark.parametrize("text", [
    "mình muốn xem phòng căn thứ hai, sắp xếp giúp mình",
    "dẫn mình đi xem phòng thứ hai nhé",
    "sắp xếp xem căn số 2",
])
def test_ordinal_viewing_prepares_that_room_without_creating_a_viewing(full_catalog, renter, text):
    sid = full_catalog.create_session(renter)["session_id"]
    full_catalog.confirm(sid, renter, Profile(city="TP.HCM", area="Quận 7", max_monthly_cost_vnd=6_000_000,
                                              max_initial_cash_vnd=8_000_000, scenario=Scenario(people=1)), 0)
    results = full_catalog.results(sid, renter)["results"]
    assert len(results) >= 2
    reply = full_catalog.message(sid, renter, text)
    assert reply["provenance"]["outcome"] == "prepared"
    assert reply["view"] == "detail" and reply["view_payload"]["room_id"] == results[1]["room_id"]
    assert full_catalog.viewings(renter) == []


# --- 5. Bộ che SĐT không ăn số tiền ---

@pytest.mark.parametrize("text", [
    "cao hơn phòng 002 2.950.000 ₫/tháng",
    "phòng 05 3.000.000 ₫",
    "phòng 05 13.000.000 ₫",
    "căn 003 giá 4.500.000 đồng",
    "giá 12,500,000 vnd mỗi tháng",
    "tổng 1000000000 đ",
    "cọc 3.000.000",
])
def test_money_is_not_masked_as_phone(text):
    assert mask_pii(text) == text


@pytest.mark.parametrize("text", [
    "0903 123 456", "0903.123.456", "0903123456", "0903-123-456", "+84 903 123 456", "+84903123456",
    "84903123456", "028 3823 4567", "024.3826.1234", "SĐT: 090 312 3456", "gọi 0987654321.",
])
def test_real_phones_are_still_masked(text):
    masked = mask_pii(text)
    assert "[SĐT đã che]" in masked and not any(char.isdigit() for char in masked.replace("[SĐT đã che]", ""))


# Rà soát 29/11: bản đầu tha mọi khớp có "đ"/"dong"/"k" theo sau, nên SĐT thật bị lộ khi chữ
# theo sau trông giống đơn vị tiền ("đ/c" địa chỉ, "đồng ý", "dong y", "k").
@pytest.mark.parametrize("text, phone", [
    ("sđt: 0912 345 678 đ/c 12 Lê Lợi", "0912 345 678"),
    ("liên hệ 0912345678 dong y", "0912345678"),
    ("số 0912.345.678 đồng ý nhé", "0912.345.678"),
    ("zalo 0903123456k", "0903123456"),
    ("0912.345.678 đồng", "0912.345.678"),
    ("gọi 0987 654 321 đ nhé", "0987 654 321"),
    ("sdt 0903.123.456 triệu", "0903.123.456"),
])
def test_phone_followed_by_currency_like_word_is_still_masked(text, phone):
    masked = mask_pii(text)
    assert phone not in masked and "[SĐT đã che]" in masked


def test_account_numbers_are_still_masked():
    assert mask_pii("tk 1234567890123") == "tk [số đã che]"
    assert mask_pii("chotot-123456789") == "chotot-[số đã che]"


# Rà soát 29/11: "thứ hai/thứ 3" còn là thứ trong tuần; có từ chỉ thời gian ngay sau thì là
# hẹn ngày, không phải căn số N. "cho" (bỏ dấu) không được coi là "chỗ".
@pytest.mark.parametrize("text", [
    "đi xem phòng thứ hai tuần sau nhé",
    "mình muốn đi xem phòng thứ ba tuần này",
    "xem phòng thứ hai lúc 9h được không",
    "đi coi phòng thứ 5 tới",
    "di xem phong thu tu sang mai",
    "cho thu 2 minh di xem",
])
def test_weekday_after_room_noun_is_not_an_ordinal(text):
    assert folded_ordinal(text) is None


@pytest.mark.parametrize("text, position", [
    ("phòng thứ hai nhé", 2),
    ("hẹn xem căn 2 vào thứ 3", 2),
    ("cai thu ba di xem duoc ko", 3),
    ("lựa chọn số 1 mình đi xem", 1),
])
def test_ordinal_still_read_next_to_weekday_words(text, position):
    assert folded_ordinal(text) == position
