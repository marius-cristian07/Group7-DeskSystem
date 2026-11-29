from datetime import date, time
from DeskSystemPROJECT.Domain.cleaning_schedule_timing import get_window_utc

from DeskSystemPROJECT.Data import cleaning_schedule_repository as repo, desk_repository
from DeskSystemPROJECT.Tests.test_s6_2_persistence import at_target_record


def test_cleaning_lifecycle(postgres_test_db):
    desk_id = "storage-test-desk"
    desk_repository.save_desk(at_target_record(desk_id))

    def create(name, start, end):
        return repo.create_schedule(name, 1200, 720, start, end, "Europe/Copenhagen", [desk_id])

    night = create("S5-2 DB smoke: night", time(22), time(6))
    assert repo.get_schedule(night)["name"] == "S5-2 DB smoke: night"
    print("PASS: Schedule persisted")

    try:
        create("S5-2 DB smoke: overlap", time(23), time(2))
    except repo.ScheduleConflictError:
        print("PASS: Overlapping schedule rejected")
    else:
        raise AssertionError("Conflict was not detected")

    day = create("S5-2 DB smoke: day", time(10), time(12))
    try:
        repo.update_schedule(day, "Invalid edit", 1200, 720, time(23), time(2),
                             "Europe/Copenhagen", [desk_id])
    except repo.ScheduleConflictError:
        print("PASS: Overlapping PUT rejected")
    else:
        raise AssertionError("Conflicting update accepted")
    assert repo.get_schedule(day)["name"] == "S5-2 DB smoke: day"

    run_date = date(2099, 11, 17)  # No actual movements; scheduler should remain disabled.
    start, end = get_window_utc(repo.get_schedule(night), run_date)
    run_id, snapshot = repo.claim_cleaning_start(night, run_date, lambda: start)
    assert run_id is not None
    assert repo.claim_cleaning_start(night, run_date, lambda: start) is None
    assert repo.claim_cleaning_return(night, run_date, lambda: end) is None
    print("PASS: Unique start and blocked early return")

    from DeskSystemPROJECT.Data.database import transaction
    with transaction() as cursor:
        cursor.execute("""INSERT INTO group_operations
            (operation_id, reason, target_position_mm, state, required_channels, created_at)
            VALUES ('smoke-test-operation', 'test', 1200, 'completed', '{}', now())""")
    assert repo.save_raise_operation(run_id, "smoke-test-operation") is True
    assert repo.save_raise_operation(run_id, "unexpected-second-operation") is False
    assert repo.get_cleaning_run(run_id)["raise_operation_id"] == "smoke-test-operation"
    print("PASS: Operation ID saved once")

    try:
        repo.update_schedule(night, "Unsafe edit", 1200, 720, time(22), time(6),
                             "Europe/Copenhagen", [desk_id])
    except repo.ScheduleBusyError:
        print("PASS: Active schedule cannot be edited")
    else:
        raise AssertionError("Active schedule update was accepted")

    assert repo.set_run_status(run_id, "raising", "cleaning")
    assert repo.disable_schedule(night)
    assert repo.claim_cleaning_return(night, run_date, lambda: end) == (run_id, snapshot)
    assert repo.claim_cleaning_return(night, run_date, lambda: end) is None
    assert repo.set_run_status(run_id, "returning", "completed")
    print("PASS: Return after disable, once per occurrence")
    print("ALL DATABASE SMOKE TESTS PASSED")
