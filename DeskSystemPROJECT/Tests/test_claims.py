from dataclasses import replace
from datetime import UTC, datetime, time

import pytest
from sqlalchemy import text

from DeskSystemPROJECT.Data.unit_of_work import SqlUnitOfWork
from DeskSystemPROJECT.Domain.claim_service import ClaimService
from DeskSystemPROJECT.Domain.desk_service import DeskService
from DeskSystemPROJECT.Domain.errors import Conflict, Forbidden, NotFound
from DeskSystemPROJECT.Domain.models import Connectivity, Desk, Posture, Role
from DeskSystemPROJECT.Domain.monitoring_service import MonitoringService
from DeskSystemPROJECT.Tests.fakes import DESK_A, DESK_B, FakeClock, make_snapshot


def desk(desk_id: str) -> Desk:
    return Desk(desk_id=desk_id, name=desk_id, manufacturer="Desk-O-Matic Co.",
                connectivity=Connectivity.ONLINE, posture=Posture.SITTING)


@pytest.fixture
def people(uow_factory):
    users = uow_factory.user_repository
    return (
        users.add("Ada", "ada@example.com", "x", Role.USER),
        users.add("Bob", "bob@example.com", "x", Role.USER),
        users.add("Maja", "maja@example.com", "x", Role.MANAGER),
    )


@pytest.fixture
def claims(uow_factory, clock, people):
    for desk_id in (DESK_A, DESK_B):
        uow_factory.repository.desks[desk_id] = desk(desk_id)
    desks = DeskService(uow_factory, clock, stale_after_s=5)
    return ClaimService(uow_factory, clock, desks, "Europe/Copenhagen", time(18, 0))


def test_claim_returns_the_desk_as_mine(claims, people):
    ada, _, _ = people
    view = claims.claim(ada, DESK_A)
    assert (view.desk_id, view.claim.claimed, view.claim.is_me, view.claim.user_name) == (DESK_A, True, True, "Ada")


def test_a_desk_has_one_claimant(claims, people):
    ada, bob, _ = people
    claims.claim(ada, DESK_A)
    with pytest.raises(Conflict) as caught:
        claims.claim(bob, DESK_A)
    assert caught.value.code == "desk_already_claimed"


def test_a_user_has_one_desk(claims, people):
    ada, _, _ = people
    claims.claim(ada, DESK_A)
    with pytest.raises(Conflict) as caught:
        claims.claim(ada, DESK_B)
    assert caught.value.code == "user_already_has_claim"


def test_unknown_desk_cannot_be_claimed(claims, people):
    with pytest.raises(NotFound):
        claims.claim(people[0], "00:00:00:00:00:00")


def test_offline_or_faulty_desk_can_be_claimed(claims, people, uow_factory):
    uow_factory.repository.desks[DESK_A] = replace(
        desk(DESK_A), connectivity=Connectivity.OFFLINE, is_anti_collision=True
    )
    assert claims.claim(people[0], DESK_A).claim.is_me


def test_claimant_releases_and_the_desk_is_free_again(claims, people, uow_factory):
    ada, bob, _ = people
    claims.claim(ada, DESK_A)
    claims.release(ada, DESK_A)
    [row] = uow_factory.claim_repository.rows.values()
    assert row[4] == "released"
    assert claims.claim(bob, DESK_A).claim.is_me


def test_other_user_cannot_release(claims, people):
    ada, bob, _ = people
    claims.claim(ada, DESK_A)
    with pytest.raises(Forbidden):
        claims.release(bob, DESK_A)


def test_manager_releases_someone_elses_claim(claims, people, uow_factory, clock):
    ada, _, maja = people
    claims.claim(ada, DESK_A)
    claims.release(maja, DESK_A)
    [row] = uow_factory.claim_repository.rows.values()
    assert (row[3], row[4]) == (clock.now(), "manager")


def test_release_of_a_free_desk_is_not_claimed(claims, people):
    with pytest.raises(Conflict) as caught:
        claims.release(people[2], DESK_A)
    assert caught.value.code == "not_claimed"


def test_other_users_do_not_see_the_claimant_name_managers_do(claims, people, uow_factory, clock):
    ada, bob, maja = people
    claims.claim(ada, DESK_A)
    desks = DeskService(uow_factory, clock, stale_after_s=5)
    assert desks.get_desk(bob, DESK_A).claim.__dict__ == {"claimed": True, "is_me": False, "user_name": None}
    assert desks.get_desk(maja, DESK_A).claim.user_name == "Ada"


# Winter: Copenhagen is UTC+1, so 18:00 local is 17:00 UTC.
# Summer: Copenhagen is UTC+2, so 18:00 local is 16:00 UTC.
@pytest.mark.parametrize(
    "claimed_at, checked_at, expired",
    [
        (datetime(2026, 12, 4, 8, 0, tzinfo=UTC), datetime(2026, 12, 4, 16, 59, 59, tzinfo=UTC), False),
        (datetime(2026, 12, 4, 8, 0, tzinfo=UTC), datetime(2026, 12, 4, 17, 0, 1, tzinfo=UTC), True),
        (datetime(2026, 7, 1, 8, 0, tzinfo=UTC), datetime(2026, 7, 1, 15, 59, 59, tzinfo=UTC), False),
        (datetime(2026, 7, 1, 8, 0, tzinfo=UTC), datetime(2026, 7, 1, 16, 0, 1, tzinfo=UTC), True),
        # Claimed after today's release time: kept until tomorrow's.
        (datetime(2026, 7, 1, 16, 30, tzinfo=UTC), datetime(2026, 7, 1, 21, 0, tzinfo=UTC), False),
        (datetime(2026, 7, 1, 16, 30, tzinfo=UTC), datetime(2026, 7, 2, 7, 0, tzinfo=UTC), False),
        (datetime(2026, 7, 1, 16, 30, tzinfo=UTC), datetime(2026, 7, 2, 16, 0, 1, tzinfo=UTC), True),
        # Claimed the evening before the summer-time change, checked after it.
        (datetime(2026, 3, 28, 18, 0, tzinfo=UTC), datetime(2026, 3, 29, 15, 59, 59, tzinfo=UTC), False),
        (datetime(2026, 3, 28, 18, 0, tzinfo=UTC), datetime(2026, 3, 29, 16, 0, 1, tzinfo=UTC), True),
    ],
)
def test_expiry_around_18_local(uow_factory, people, claimed_at, checked_at, expired):
    clock = FakeClock(claimed_at)
    uow_factory.repository.desks[DESK_A] = desk(DESK_A)
    service = ClaimService(
        uow_factory, clock, DeskService(uow_factory, clock, 5), "Europe/Copenhagen", time(18, 0)
    )
    service.claim(people[0], DESK_A)
    clock.current = checked_at
    assert service.release_expired() == (1 if expired else 0)
    active = uow_factory.claim_repository.list_active()
    assert (active == []) is expired
    if expired:
        [row] = uow_factory.claim_repository.rows.values()
        assert (row[3], row[4]) == (checked_at, "expired")


def test_monitoring_uses_the_claimants_heights_for_posture(uow_factory, gateway, clock, people, claims):
    ada, _, _ = people
    # Ada sits high and stands higher: midpoint 1100. 1050 is sitting for her, standing unclaimed.
    uow_factory.user_repository.update_preferences(ada.user_id, 1000, 1200, 45)
    uow_factory.repository.desks.clear()
    gateway.put(make_snapshot(DESK_A, height_mm=1050))
    monitor = MonitoringService(gateway, uow_factory, clock, heartbeat_s=60)
    monitor.poll_once()
    assert uow_factory.repository.desks[DESK_A].posture == Posture.STANDING
    claims.claim(ada, DESK_A)
    gateway.put(make_snapshot(DESK_A, height_mm=1051))
    monitor.poll_once()
    assert uow_factory.repository.desks[DESK_A].posture == Posture.SITTING


# ---- the database enforces both rules even when two requests pass the service checks ----


@pytest.fixture
def sql_uow(db):
    with db.engine.begin() as connection:
        connection.execute(text(
            "TRUNCATE desk_commands, movement_batches, desk_claims, sessions, users RESTART IDENTITY CASCADE"
        ))
    uow = lambda: SqlUnitOfWork(db.session_factory)  # noqa: E731
    with uow() as u:
        for desk_id in (DESK_A, DESK_B):
            u.desks.upsert(desk(desk_id))
        ada = u.users.add("Ada", "ada@example.com", "x", Role.USER)
        bob = u.users.add("Bob", "bob@example.com", "x", Role.USER)
    return uow, ada, bob


def test_database_allows_one_active_claim_per_desk(sql_uow):
    uow, ada, bob = sql_uow
    now = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
    with uow() as u:
        u.claims.add(ada.user_id, DESK_A, now)
    with pytest.raises(Conflict) as caught:
        with uow() as u:
            u.claims.add(bob.user_id, DESK_A, now)
    assert caught.value.code == "desk_already_claimed"


def test_database_allows_one_active_claim_per_user(sql_uow):
    uow, ada, _ = sql_uow
    now = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
    with uow() as u:
        u.claims.add(ada.user_id, DESK_A, now)
    with pytest.raises(Conflict) as caught:
        with uow() as u:
            u.claims.add(ada.user_id, DESK_B, now)
    assert caught.value.code == "user_already_has_claim"


def test_database_released_claims_do_not_count(sql_uow):
    uow, ada, bob = sql_uow
    now = datetime(2026, 12, 4, 10, 0, tzinfo=UTC)
    with uow() as u:
        claim = u.claims.add(ada.user_id, DESK_A, now)
        assert (claim.user_name, claim.sit_height_mm, claim.stand_height_mm) == ("Ada", 720, 1100)
        u.claims.release(claim.claim_id, now, "released")
    with uow() as u:
        u.claims.add(bob.user_id, DESK_A, now)
        u.claims.add(ada.user_id, DESK_B, now)
    with uow() as u:
        assert {(c.user_id, c.desk_id) for c in u.claims.list_active()} == {
            (bob.user_id, DESK_A), (ada.user_id, DESK_B)
        }
        assert u.claims.active_for_user(ada.user_id).desk_id == DESK_B
        assert u.claims.active_for_desk(DESK_A).user_id == bob.user_id
