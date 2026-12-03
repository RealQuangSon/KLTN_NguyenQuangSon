"""Explicit operator commands. Indexing requires --allow-live and may incur API costs."""
import argparse
import json
import os
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from backend.app import listings, pms
from backend.app.catalog import Catalog, StoredCatalog
from backend.app.service import HomeMatchService
from backend.app.auth import SeedAuth, account_profile, update_account_profile
from backend.app.models import Actor, Fee, Quote, RoomInput
from backend.app.repository import Repository

# Every demo text carries this prefix; it also marks the seed as done (idempotency).
DEMO_MARKER = "[DEMO]"
# Display name of the demo renter; the viewing form prefills it (the phone is never stored on the account).
DEMO_RENTER_NAME = "Khách thuê demo"
DEMO_TERMS = ("1. [DEMO] Đây là hợp đồng mẫu do lệnh seed-demo tạo cho buổi demo, không phải hợp đồng thật.\n"
              "2. Bên thuê thanh toán tiền thuê và các khoản phí theo hóa đơn hằng tháng trước ngày thanh toán.\n"
              "3. Tiền cọc được hoàn sau khi bàn giao phòng, trừ các khoản hư hỏng hoặc nợ phí có biên bản.\n"
              "4. Bên nào chấm dứt trước hạn phải báo trước ít nhất 30 ngày.\n"
              "5. Bên thuê tuân thủ nội quy của nhà; bên cho thuê sửa chữa hư hỏng không do bên thuê gây ra.")


def _month_start(today: date, months_back: int) -> date:
    """First day of the month `months_back` months before today."""
    index = today.year * 12 + today.month - 1 - months_back
    return date(index // 12, index % 12 + 1, 1)


# Vietnam time for the demo viewing slots (the API stores UTC).
VN = timezone(timedelta(hours=7))
# 02/12: landlord-posted demo listings. Crawled listings route viewings to the
# concierge queue (admin), so the landlord side of the viewing flow needs rooms
# the landlords posted themselves. Every one carries the [DEMO] marker.
DEMO_LISTINGS = {
    "owner2_lease": ("owner2", "TP.HCM", "Quận 7", "Phòng mẫu có hợp đồng, gần Lotte Mart Quận 7", 4200000, 22),
    "owner2_view": ("owner2", "TP.HCM", "Bình Thạnh", "Studio mẫu có ban công, gần Hàng Xanh", 5500000, 28),
    "owner1_view": ("owner1", "Hà Nội", "Cầu Giấy", "Phòng mẫu gần Đại học Quốc gia Hà Nội", 3800000, 20),
    # 03/12: thêm dữ liệu cho cả hai chủ nhà (hợp đồng Hà Nội, hợp đồng chờ ký).
    "owner1_lease": ("owner1", "Hà Nội", "Đống Đa", "Phòng mẫu có hợp đồng, gần Đại học Kinh tế Quốc dân", 4000000, 24),
    "owner2_offer": ("owner2", "TP.HCM", "Phú Nhuận", "Phòng mẫu chờ ký hợp đồng, gần chợ Phú Nhuận", 4800000, 25),
}
# Listings that carry leases, never offered for viewings or saved.
LEASE_LISTINGS = {"owner2_lease", "owner1_lease", "owner2_offer"}


def _priced(room) -> bool:
    """Every fee billable and at least one priced, so the invoice has utility lines."""
    fees = room.quote.fees
    return bool(fees) and all(fee.included_in_rent or fee.amount_vnd is not None for fee in fees)


def _demo_room(service: HomeMatchService, owner: Actor):
    """One vacant, published TP.HCM room of owner2 whose fees are all billable and priced.

    The crawled catalog has no fee prices, so there this returns None and the
    seed uses the landlord-posted demo listing instead."""
    rooms = [room for room in service.catalog.rooms()
             if room.landlord == owner.id and room.city == "TP.HCM" and room.published
             and room.occupancy in (None, "vacant") and _priced(room)
             and DEMO_MARKER not in room.title
             # A real crawled post must never look rented by the demo renter.
             and not room.source.startswith(listings.CRAWLED_SOURCE_PREFIXES)]
    return min(rooms, key=lambda room: room.id) if rooms else None


def _area_centre(service: HomeMatchService, city: str, area: str) -> tuple[float | None, float | None]:
    """Mean position of the catalog rooms in this area, shown as approximate."""
    points = [(room.latitude, room.longitude) for room in service.catalog.rooms()
              if room.city == city and room.area == area and room.latitude is not None
              and room.longitude is not None]
    if not points:
        return None, None
    return (round(sum(p[0] for p in points) / len(points), 5),
            round(sum(p[1] for p in points) / len(points), 5))


def _demo_listing(service: HomeMatchService, key: str):
    """Create (once) and return one landlord-posted [DEMO] listing."""
    owner_id, city, area, title, rent, size = DEMO_LISTINGS[key]
    full_title = f"{DEMO_MARKER} {title}"
    existing = next((room for room in service.catalog.rooms()
                     if room.landlord == owner_id and room.title == full_title), None)
    if existing is not None:
        return existing
    latitude, longitude = _area_centre(service, city, area)
    source = f"demo://{key}/fees"
    quote = Quote(rent_vnd=rent, deposit_vnd=rent, advance_months=1, payment_cycle_months=1,
                  min_lease_months=6, one_time_vnd=None, fees=[
                      Fee(name="electricity", amount_vnd=Decimal("3800"), mode="kwh", source=source),
                      Fee(name="water", amount_vnd=Decimal("100000"), mode="person", source=source),
                      Fee(name="internet", amount_vnd=Decimal("100000"), mode="fixed", source=source),
                      Fee(name="parking", amount_vnd=Decimal("100000"), mode="vehicle", source=source)])
    data = RoomInput(
        title=full_title, city=city, area=area, room_type="studio" if "Studio" in title else "room",
        capacity=2, area_m2=size, published=True, available=True, occupancy="vacant",
        amenities={"air_conditioning": True, "wifi": True, "private_bathroom": True,
                   "parking": True, "window": True, "water_heater": True},
        latitude=latitude, longitude=longitude,
        location_accuracy="approximate" if latitude is not None else "area_only",
        uncertainty_m=800 if latitude is not None else None, quote=quote,
        features_text=f"{DEMO_MARKER} Tin mẫu do lệnh seed-demo tạo cho buổi demo.",
        house_rules=f"{DEMO_MARKER} Giờ giấc tự do, giữ yên lặng sau 22h.",
        description=(f"{DEMO_MARKER} Đây là tin mẫu chủ nhà tự đăng để minh hoạ luồng lịch xem, "
                     "hợp đồng và hoá đơn. Không phải phòng thật."))
    created = service.create_room(Actor(id=owner_id, role="owner"), data)["room"]
    return next(room for room in service.catalog.rooms() if room.id == created["id"])


def _slot(when: datetime) -> str:
    hour = when.astimezone(VN).hour
    return "morning" if hour < 12 else "afternoon" if hour < 17 else "evening"


def _seed_viewings(service: HomeMatchService, renter: Actor, rooms: dict) -> int:
    """Viewings in each state the demo walks through; skipped when [DEMO] viewings exist."""
    if any(DEMO_MARKER in (item.get("note") or "") for item in service.viewings(renter)):
        return 0
    owner1, owner2 = Actor(id="owner1", role="owner"), Actor(id="owner2", role="owner")
    today = datetime.now(VN).date()

    def at(days: int, hour: int, minute: int = 0) -> datetime:
        return datetime(today.year, today.month, today.day, hour, minute, tzinfo=VN) + timedelta(days=days)

    def request(room, when: datetime, mode: str, note: str) -> dict:
        return service.request_listing_viewing(
            renter, room.id, when, f"demo-viewing-{room.id}-{when.isoformat()}", mode,
            contact={"name": DEMO_RENTER_NAME}, time_slot=_slot(when), note=f"{DEMO_MARKER} {note}")

    view2, view1 = rooms["owner2_view"], rooms["owner1_view"]
    # 1. Online viewing the landlord confirmed: the Jitsi link shows on both sides.
    online = request(view2, at(2, 19), "online", "Em muốn xem qua video trước khi qua tận nơi.")
    service.viewing_action(online["id"], owner2, "confirm")
    # 2. The landlord proposed another time; the renter decides on stage.
    moved = request(view2, at(4, 10), "offline", "Em qua xem buổi sáng được không ạ?")
    service.viewing_action(moved["id"], owner2, "propose", reason=f"{DEMO_MARKER} Sáng bận, chiều 17h được em nhé.",
                           proposed_at=at(4, 17))
    # 3. A fresh request owner1 has not answered yet (confirm it live in the demo).
    request(view1, at(3, 9, 30), "offline", "Em là sinh viên, muốn xem phòng cuối tuần.")
    # 4. A finished viewing with the renter's feedback.
    done = request(view2, datetime.now(VN) + timedelta(minutes=5), "offline", "Em đã qua xem trực tiếp.")
    service.viewing_action(done["id"], owner2, "confirm")
    service.viewing_action(done["id"], owner2, "complete")
    service.viewing_feedback(done["id"], renter, 5, f"{DEMO_MARKER} Phòng sạch, chủ nhà nhiệt tình.")
    count = 4
    # 5. A crawled listing: the request waits in the admin concierge queue.
    crawled = next((room for room in sorted(service.catalog.rooms(), key=lambda room: room.id)
                    if room.city == "TP.HCM" and room.published and room.available is not False
                    and room.source.startswith(listings.CRAWLED_SOURCE_PREFIXES)), None)
    if crawled is not None:
        request(crawled, at(5, 15), "offline", "Nhờ HomeMatch liên hệ giúp tin này.")
        count += 1
    return count


def seed_demo(service: HomeMatchService, allow_public: bool = False) -> dict:
    """Fill one vacant TP.HCM room of owner2 with a [DEMO]-tagged PMS scenario.

    Only HomeMatchService/pms methods are called (no raw SQL), so contract
    versioning, invoice immutability and balance checks stay enforced. Past
    dates come from explicit inputs (LeaseInput.start_date, reading/invoice
    periods), so no service validation is loosened. Idempotent: any owner2
    lease whose terms contain the [DEMO] marker skips the seeding cleanly.
    The demo renter also gets a display name (through the account-profile
    helper) when it has none.

    02/12: it also posts three landlord [DEMO] listings, viewings in every
    state, saved rooms, and (on the crawled catalog, which has no fee prices)
    leases the owner2 demo listing so the invoices have utility lines.
    `allow_public` is the operator's explicit opt-in for the thesis demo
    deployment; without it public mode still refuses.
    """
    if not allow_public and os.getenv("HOMEMATCH_PUBLIC", "false").strip().lower() == "true":
        # Deployment guard, not a business rule: demo data must never exist in a public deployment.
        raise SystemExit("seed-demo từ chối chạy khi HOMEMATCH_PUBLIC=true: "
                         "dữ liệu demo không được đưa vào môi trường công khai.")
    owner = Actor(id="owner2", role="owner")
    renter = Actor(id="renter", role="renter")
    # Name only, and only when the account has none, so a name the renter typed is never overwritten.
    if not account_profile(service.repo, renter.id)["display_name"]:
        update_account_profile(service.repo, renter.id, {"display_name": DEMO_RENTER_NAME})
    rooms = {key: _demo_listing(service, key) for key in DEMO_LISTINGS if key not in LEASE_LISTINGS}
    viewings = _seed_viewings(service, renter, rooms)
    for room in [*rooms.values(), *_saved_examples(service)]:
        service.set_room_saved(renter, room.id, True)
    # Hợp đồng [DEMO] đang chạy của owner2 (không lấy hợp đồng chờ ký do _seed_extra tạo).
    demo_leases = sorted((item for item in service.leases(owner) if DEMO_MARKER in (item["terms"] or "")),
                         key=lambda item: item["status"] != "active")
    existing = demo_leases[0] if demo_leases else None
    if existing is not None:
        # Máy đã nạp bản cũ: chỉ bổ sung phần mới (hợp đồng Hà Nội, hợp đồng chờ ký, thêm sự cố).
        extra = _seed_extra(service, renter, existing["room_id"])
        return {"status": "already_seeded" if not (viewings or extra) else "seeded",
                "lease_id": existing["id"], "room_id": existing["room_id"], "viewings": viewings,
                "extra": extra}
    room = _demo_room(service, owner) or _demo_listing(service, "owner2_lease")
    today = datetime.now(timezone.utc).date()
    start = _month_start(today, 2)
    # 1. Contract lifecycle: create -> send -> renter accepts -> activate, starting two months ago.
    lease = service.create_lease(owner, pms.LeaseInput(
        renter_id=renter.id, room_id=room.id, start_date=start, end_date=start + timedelta(days=365),
        occupants=1, vehicles=1, terms=DEMO_TERMS))
    service.send_lease(owner, lease["id"])
    service.accept_lease(renter, lease["id"], lease["version"])
    service.activate_lease(owner, lease["id"])
    # 2. Two billing periods from meter readings; period 1 collected in full, period 2 overdue.
    periods = [start.strftime("%Y-%m"), _month_start(today, 1).strftime("%Y-%m")]
    service.record_reading(owner, lease["id"], pms.ReadingInput(
        period=periods[0], electricity_start=Decimal("1000"), electricity_end=Decimal("1150"),
        water_start=Decimal("50"), water_end=Decimal("54")))
    first = service.issue_invoice(owner, lease["id"], pms.InvoiceInput(period=periods[0]))
    service.record_payment(owner, first["id"], pms.PaymentInput(
        amount_vnd=first["total_vnd"], method="transfer",
        reference=f"{DEMO_MARKER} Chuyển khoản tiền thuê kỳ {periods[0]}"))
    service.record_reading(owner, lease["id"], pms.ReadingInput(
        period=periods[1], electricity_end=Decimal("1310"), water_end=Decimal("58")))
    second = service.issue_invoice(owner, lease["id"], pms.InvoiceInput(period=periods[1]))
    # 3. The renter claims a partial transfer for period 2; it stays unconfirmed (a claim is not a payment).
    service.claim_payment(renter, second["id"], pms.ClaimInput(
        amount_vnd=second["balance_vnd"] // 2,  # fixed demo amount; pms still owns every money rule
        reference=f"{DEMO_MARKER} Đã chuyển một phần tiền kỳ {periods[1]}"))
    # 4. One maintenance ticket, moved to in_progress by the landlord.
    ticket = service.create_ticket(renter, pms.TicketInput(
        room_id=room.id, title=f"{DEMO_MARKER} Vòi nước nhỏ giọt",
        description=f"{DEMO_MARKER} Vòi nước trong phòng bị nhỏ giọt liên tục, mong chủ nhà sửa giúp."))
    service.update_ticket(owner, ticket["id"], pms.TicketUpdate(
        status="in_progress", assignee=f"{DEMO_MARKER} Thợ Minh",
        note=f"{DEMO_MARKER} Đã nhận lịch, hẹn thợ đến kiểm tra trong tuần."))
    # 5. One conversation with two messages, stored through the conversations module (PII-masked rules apply).
    conversation = service.start_conversation(renter, room.id)
    service.send_conversation_message(renter, conversation["id"],
                                      f"{DEMO_MARKER} Chào anh, em nhận phòng rồi, cho em hỏi giờ giữ xe ạ?")
    service.send_conversation_message(owner, conversation["id"],
                                      f"{DEMO_MARKER} Chào em, em gửi xe ở tầng trệt và nhận thẻ từ bảo vệ nhé.")
    extra = _seed_extra(service, renter, room.id)
    return {"status": "seeded", "lease_id": lease["id"], "room_id": room.id, "periods": periods,
            "viewings": viewings, "extra": extra}


def _seed_extra(service: HomeMatchService, renter: Actor, owner2_room_id: str) -> dict:
    """03/12: more [DEMO] data so every PMS screen of both landlords has rows.

    Idempotent: skipped when owner1 already has a [DEMO] lease."""
    owner1, owner2 = Actor(id="owner1", role="owner"), Actor(id="owner2", role="owner")
    if any(DEMO_MARKER in (item["terms"] or "") for item in service.leases(owner1)):
        return {}
    today = datetime.now(timezone.utc).date()

    def ticket(owner: Actor, room_id: str, title: str, text: str, priority: str = "normal", *moves):
        item = service.create_ticket(renter, pms.TicketInput(
            room_id=room_id, title=f"{DEMO_MARKER} {title}", description=f"{DEMO_MARKER} {text}",
            priority=priority))
        for actor, update in moves:
            service.update_ticket(actor, item["id"], update)
        return item

    # 1. owner2: hai sự cố nữa trên phòng đang thuê — một cái đã sửa xong, một cái mới gửi (khẩn).
    ticket(owner2, owner2_room_id, "Bóng đèn nhà tắm bị cháy", "Bóng đèn nhà tắm cháy từ tối qua.", "low",
           (owner2, pms.TicketUpdate(status="resolved", assignee=f"{DEMO_MARKER} Thợ Minh", cost_vnd=60000,
                                     note=f"{DEMO_MARKER} Đã thay bóng LED mới.")))
    ticket(owner2, owner2_room_id, "Máy lạnh không mát", "Máy lạnh chạy nhưng không mát, có tiếng kêu.",
           "urgent")
    # 2. owner2: hợp đồng đã gửi, chờ người thuê đọc và chấp nhận.
    offer_room = _demo_listing(service, "owner2_offer")
    start = _month_start(today, -1)
    offer = service.create_lease(owner2, pms.LeaseInput(
        renter_id=renter.id, room_id=offer_room.id, start_date=start, end_date=start + timedelta(days=364),
        occupants=2, vehicles=1, terms=DEMO_TERMS))
    service.send_lease(owner2, offer["id"])
    # 3. owner1 (Hà Nội): hợp đồng chạy ba tháng — hai kỳ đã thu đủ, kỳ tháng này mới phát hành, chưa tới hạn.
    room = _demo_listing(service, "owner1_lease")
    start = _month_start(today, 2)
    lease = service.create_lease(owner1, pms.LeaseInput(
        renter_id=renter.id, room_id=room.id, start_date=start, end_date=start + timedelta(days=365),
        payment_day=10, occupants=1, vehicles=1, terms=DEMO_TERMS))
    service.send_lease(owner1, lease["id"])
    service.accept_lease(renter, lease["id"], lease["version"])
    service.activate_lease(owner1, lease["id"])
    periods = [_month_start(today, back).strftime("%Y-%m") for back in (2, 1, 0)]
    readings = [(Decimal("2000"), Decimal("2120"), Decimal("10"), Decimal("13")),
                (None, Decimal("2265"), None, Decimal("17")),
                (None, Decimal("2390"), None, Decimal("20"))]
    for index, (period, (e0, e1, w0, w1)) in enumerate(zip(periods, readings)):
        service.record_reading(owner1, lease["id"], pms.ReadingInput(
            period=period, electricity_start=e0, electricity_end=e1, water_start=w0, water_end=w1))
        invoice = service.issue_invoice(owner1, lease["id"], pms.InvoiceInput(period=period))
        if index < 2:
            service.record_payment(owner1, invoice["id"], pms.PaymentInput(
                amount_vnd=invoice["total_vnd"], method="cash" if index == 0 else "transfer",
                reference=f"{DEMO_MARKER} Thu tiền kỳ {period}"))
    ticket(owner1, room.id, "Cửa sổ bị kẹt", "Cửa sổ phòng ngủ kẹt, không mở được.", "normal",
           (owner1, pms.TicketUpdate(status="in_progress", assignee=f"{DEMO_MARKER} Thợ Hùng",
                                     note=f"{DEMO_MARKER} Hẹn thợ qua chiều mai.")),
           (owner1, pms.TicketUpdate(status="resolved", cost_vnd=150000,
                                     note=f"{DEMO_MARKER} Đã thay bản lề.")),
           (renter, pms.TicketUpdate(status="closed", note=f"{DEMO_MARKER} Cửa dùng tốt rồi, cảm ơn anh.")))
    ticket(owner1, room.id, "Wifi chập chờn buổi tối", "Wifi hay rớt mạng từ 20h đến 23h.")
    conversation = service.start_conversation(renter, room.id)
    service.send_conversation_message(renter, conversation["id"],
                                      f"{DEMO_MARKER} Anh ơi kỳ này em chuyển khoản trước ngày 10 nhé.")
    service.send_conversation_message(owner1, conversation["id"],
                                      f"{DEMO_MARKER} Ok em, nhận được anh xác nhận trên hệ thống.")
    return {"owner1_lease_id": lease["id"], "owner1_periods": periods, "owner2_offer_id": offer["id"],
            "tickets": 4}


def _saved_examples(service: HomeMatchService) -> list:
    """Two catalog rooms (one per city) for the renter's saved list."""
    picked = []
    for city in ("TP.HCM", "Hà Nội"):
        room = next((room for room in sorted(service.catalog.rooms(), key=lambda room: room.id)
                     if room.city == city and room.published and DEMO_MARKER not in room.title), None)
        if room is not None:
            picked.append(room)
    return picked


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("command",
                        choices=["setup", "migrate", "import", "index", "seed-users", "seed-demo", "jobs"])
    parser.add_argument("--catalog", type=Path)
    parser.add_argument("--allow-live", action="store_true")
    parser.add_argument("--rotate-passwords", action="store_true")
    # seed-demo only: explicit opt-in to seed the [DEMO] data into a public demo deployment.
    parser.add_argument("--allow-public", action="store_true")
    arguments = parser.parse_args()
    if arguments.command == "index" and not arguments.allow_live:
        parser.error("index requires --allow-live; embedding API calls may incur costs")
    storage = os.getenv("HOMEMATCH_DATABASE_URL") or os.getenv("HOMEMATCH_DB_PATH", ".local/homematch.sqlite")
    if arguments.command == "migrate":
        repo = Repository(storage)
        try:
            print(json.dumps({"status": "migrated", "schema_version": repo.schema_version,
                              "storage": "postgresql" if repo.db.postgres else "sqlite"}))
        finally:
            repo.close()
        return
    service = HomeMatchService(storage)
    try:
        if arguments.command == "seed-users":
            auth = SeedAuth(service.repo, service.lock)
            if arguments.rotate_passwords:
                auth.rotate_passwords()
            result = {"status": "seeded", "passwords_rotated": arguments.rotate_passwords}
        elif arguments.command == "seed-demo":
            result = seed_demo(service, allow_public=arguments.allow_public)
        elif arguments.command == "import":
            if not arguments.catalog or not isinstance(service.catalog, StoredCatalog):
                parser.error("import requires --catalog JSON and stored catalog")
            with service.lock:
                version = service.catalog.import_rooms(Catalog(arguments.catalog).rooms())
            result = {"catalog_version": version, "rooms": len(service.catalog.rooms())}
        elif arguments.command == "jobs":
            # Same idempotent automation run the API's background thread performs.
            result = service.run_jobs()
        elif arguments.command == "index":
            scorer = getattr(service.catalog, "semantic_scorer", None)
            if scorer is None:
                parser.error("index requires PostgreSQL and HOMEMATCH_EMBEDDING_MODE=openai")
            result = scorer.index()
        else:
            result = {"storage": "postgresql" if service.repo.db.postgres else "sqlite",
                      "schema_version": service.repo.schema_version, "rooms": len(service.catalog.rooms())}
        print(json.dumps(result, ensure_ascii=False))
    finally:
        service.close()


if __name__ == "__main__":
    main()
