import sys

import pytest

from backend import manage
from backend.app.auth import SeedAuth, account_profile, update_account_profile
from backend.app.models import Actor

OWNER = Actor(id="owner2", role="owner")
RENTER = Actor(id="renter", role="renter")


def service_has_no_demo(service) -> bool:
    return not any(manage._is_demo_lease(item) for item in service.leases(OWNER))


@pytest.fixture(autouse=True)
def public_off(monkeypatch):
    # The deployment guard must be deterministic even if the developer shell exports HOMEMATCH_PUBLIC.
    monkeypatch.setenv("HOMEMATCH_PUBLIC", "false")


@pytest.fixture
def seeded_users(service):
    SeedAuth(service.repo, service.lock)
    return service


def test_seed_demo_twice_is_idempotent_and_populates_pms(seeded_users):
    service = seeded_users
    first = manage.seed_demo(service)
    assert first["status"] == "seeded"
    leases = service.leases(OWNER)
    # One running lease plus one sent and waiting for the renter (03/12).
    assert sorted(item["status"] for item in leases) == ["active", "sent"]
    assert all(item["terms"] == manage.DEMO_TERMS for item in leases)
    owner1_leases = service.leases(Actor(id="owner1", role="owner"))
    assert [item["status"] for item in owner1_leases] == ["active"]
    again = manage.seed_demo(service)
    assert again["status"] == "already_seeded"
    # re-running never duplicates the scenario
    assert len(service.leases(OWNER)) == 2 and len(service.leases(Actor(id="owner1", role="owner"))) == 1


def test_seed_demo_dashboard_shows_overdue_invoice(seeded_users):
    service = seeded_users
    manage.seed_demo(service)
    dashboard = service.landlord_dashboard(OWNER)
    assert dashboard["overdue_invoices"] >= 1
    assert dashboard["rented"] >= 1
    invoices = service.invoices(OWNER)
    assert len(invoices) == 2
    paid = next(item for item in invoices if item["payment_status"] == "paid")
    assert paid["balance_vnd"] == 0
    overdue = next(item for item in invoices if item["overdue"])
    assert overdue["balance_vnd"] > 0
    # The renter's claim on the overdue period stays pending: a claim is not a payment.
    claims = service.payment_claims(OWNER)
    assert len(claims) == 1 and claims[0]["status"] == "pending"
    assert service.invoice_detail(OWNER, overdue["id"])["paid_vnd"] == 0


def test_seed_demo_ticket_in_progress_and_conversation_with_two_messages(seeded_users):
    service = seeded_users
    manage.seed_demo(service)
    tickets = service.tickets(OWNER)
    assert sorted(item["status"] for item in tickets) == ["in_progress", "resolved", "submitted"]
    owner1_tickets = service.tickets(Actor(id="owner1", role="owner"))
    assert sorted(item["status"] for item in owner1_tickets) == ["closed", "submitted"]
    conversations = service.conversations(OWNER)
    assert len(conversations) == 1
    all_messages = service.conversation_messages(OWNER, conversations[0]["id"])["messages"]
    # The module itself adds one system handover note on start; the scenario sends exactly two messages.
    thread = [message for message in all_messages if message["sender_role"] in ("renter", "owner")]
    assert len(thread) == 2
    assert all("[DEMO]" not in message["body"] for message in thread)


def test_seed_demo_names_the_renter_without_overwriting(seeded_users):
    service = seeded_users
    manage.seed_demo(service)
    profile = account_profile(service.repo, RENTER.id)
    assert profile["display_name"] == manage.DEMO_RENTER_NAME
    assert profile["contact_phone"] is None and profile["email"] is None
    update_account_profile(service.repo, RENTER.id, {"display_name": "Tên tự đặt"})
    manage.seed_demo(service)
    assert account_profile(service.repo, RENTER.id)["display_name"] == "Tên tự đặt"


def test_seed_demo_refuses_public_mode(seeded_users, monkeypatch):
    monkeypatch.setenv("HOMEMATCH_PUBLIC", "true")
    with pytest.raises(SystemExit) as stopped:
        manage.seed_demo(seeded_users)
    assert stopped.value.code != 0
    assert service_has_no_demo(seeded_users)


def test_seed_demo_command_refuses_public_mode(tmp_path, monkeypatch):
    monkeypatch.setenv("HOMEMATCH_DB_PATH", str(tmp_path / "public.sqlite"))
    monkeypatch.setenv("HOMEMATCH_PUBLIC", "true")
    monkeypatch.setattr(sys, "argv", ["manage.py", "seed-demo"])
    with pytest.raises(SystemExit) as stopped:
        manage.main()
    assert stopped.value.code != 0


def test_seed_demo_command_seeds_cleanly_twice(tmp_path, monkeypatch):
    monkeypatch.setenv("HOMEMATCH_DB_PATH", str(tmp_path / "cli.sqlite"))
    for command in ("setup", "seed-users", "seed-demo", "seed-demo"):
        monkeypatch.setattr(sys, "argv", ["manage.py", command])
        manage.main()  # the second seed-demo returns already_seeded and still exits 0


def test_seed_demo_seeds_viewings_in_every_demo_state(seeded_users):
    # 02/12: lịch xem đủ trạng thái cho buổi demo, phía chủ nhà thấy đúng lịch của mình.
    manage.seed_demo(seeded_users)
    statuses = sorted(item["status"] for item in seeded_users.viewings(RENTER))
    assert {"confirmed", "requested", "reschedule_proposed", "completed"} <= set(statuses)
    online = next(item for item in seeded_users.viewings(RENTER) if item["mode"] == "online")
    assert online["status"] == "confirmed" and online["meeting_url"]
    owner1 = [item["status"] for item in seeded_users.viewings(Actor(id="owner1", role="owner"))]
    assert owner1 == ["requested"]
    assert all(item.get("note") in manage.DEMO_VIEWING_NOTES for item in seeded_users.viewings(RENTER))
    assert len(seeded_users.saved_rooms(RENTER)) >= 3
    demo_rooms = [room for room in seeded_users.catalog.rooms() if room.title in manage.DEMO_TITLES]
    assert {room.landlord for room in demo_rooms} == {"owner1", "owner2"}
    # Lần hai không tạo thêm lịch hay tin.
    manage.seed_demo(seeded_users)
    assert sorted(item["status"] for item in seeded_users.viewings(RENTER)) == statuses
    assert len([room for room in seeded_users.catalog.rooms() if room.title in manage.DEMO_TITLES]) == len(demo_rooms)


def test_seed_demo_public_mode_needs_explicit_opt_in(seeded_users, monkeypatch):
    # Bản demo công khai cho buổi bảo vệ: chỉ chạy khi người vận hành bật --allow-public.
    monkeypatch.setenv("HOMEMATCH_PUBLIC", "true")
    result = manage.seed_demo(seeded_users, allow_public=True)
    assert result["status"] == "seeded"
    assert not service_has_no_demo(seeded_users)


def test_seed_demo_rerun_adds_the_new_data_to_an_older_seed(seeded_users, monkeypatch):
    # A deployment seeded before 03/12 has only the owner2 scenario; re-running adds the rest once.
    service = seeded_users
    real = manage._seed_extra
    monkeypatch.setattr(manage, "_seed_extra", lambda *args: {})
    manage.seed_demo(service)
    owner1 = Actor(id="owner1", role="owner")
    assert service.leases(owner1) == []
    monkeypatch.setattr(manage, "_seed_extra", real)
    again = manage.seed_demo(service)
    assert again["status"] == "seeded" and again["extra"]["tickets"] == 4
    assert [item["status"] for item in service.leases(owner1)] == ["active"]
    assert len(service.invoices(owner1)) == 3
    assert manage.seed_demo(service)["status"] == "already_seeded"


def test_seed_demo_strips_the_old_visible_marker_from_earlier_seeds(seeded_users):
    service = seeded_users
    manage.seed_demo(service)
    # Dữ liệu nạp trước 04/12 còn chữ "[DEMO]": chạy lại seed-demo thì dọn sạch.
    lease = next(item for item in service.leases(OWNER) if item["status"] == "active")
    conversation = service.conversations(OWNER)[0]
    with service.repo.guard():
        service.repo.db.execute("UPDATE hm_leases SET terms=? WHERE id=?", (manage.LEGACY_TERMS, lease["id"]))
        service.repo.db.execute("UPDATE hm_messages SET body='[DEMO] ' || body WHERE conversation_id=? "
                                "AND sender_role<>'system'", (conversation["id"],))
    assert manage.seed_demo(service)["status"] == "already_seeded"
    assert next(item for item in service.leases(OWNER) if item["id"] == lease["id"])["terms"] == manage.DEMO_TERMS
    bodies = [m["body"] for m in service.conversation_messages(OWNER, conversation["id"])["messages"]]
    assert not any("[DEMO]" in body for body in bodies)
    assert not any("[DEMO]" in room.title for room in service.catalog.rooms())
