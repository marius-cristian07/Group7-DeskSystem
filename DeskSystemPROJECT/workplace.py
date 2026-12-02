"""Work sessions, materialized posture intervals and the one demo board's assignment."""

from datetime import datetime, timedelta, timezone

from .Data.database import transaction
from .Domain.desk_faults import classify_faults

FRESH_SECONDS = 15


def infer_posture(state, sitting, standing, previous=None):
    if not state or classify_faults(state).blocks_movement or state["speed_mms"] != 0:
        return "unknown"
    midpoint = (sitting + standing) / 2
    distance = state["position_mm"] - midpoint
    if abs(distance) <= 10 and previous in ("sitting", "standing"):
        return previous
    return "standing" if distance > 0 else "sitting"


def observe(desk_id, state, *, cleaning=False, observed_at=None):
    now = observed_at or datetime.now(timezone.utc)
    with transaction() as cur:
        cur.execute("SELECT desk_id FROM desk WHERE desk_id=%s FOR UPDATE", (desk_id,))
        if not cur.fetchone():
            return "unknown"
        cur.execute(
            """SELECT c.claim_id,a.sitting_mm,a.standing_mm FROM desk_claims c
                       JOIN office_sessions s ON s.token_hash=c.session_token JOIN office_accounts a USING(account_id)
                       WHERE c.desk_id=%s AND s.expires_at>%s""",
            (desk_id, now),
        )
        claim, sitting, standing = cur.fetchone() or (None, 740, 1100)
        cur.execute(
            """SELECT interval_id,claim_id,posture,last_seen_at FROM posture_intervals
                       WHERE desk_id=%s ORDER BY interval_id DESC LIMIT 1""",
            (desk_id,),
        )
        prev = cur.fetchone()
        continuous = (
            prev
            and prev[1] == claim
            and timedelta(0) <= now - prev[3] <= timedelta(seconds=FRESH_SECONDS)
        )
        posture = infer_posture(
            None if cleaning else state, sitting, standing, prev[2] if continuous else None
        )
        if continuous and posture == prev[2]:
            cur.execute(
                "UPDATE posture_intervals SET last_seen_at=%s WHERE interval_id=%s", (now, prev[0])
            )
        else:
            cur.execute(
                """INSERT INTO posture_intervals(desk_id,claim_id,posture,started_at,last_seen_at)
                           VALUES (%s,%s,%s,%s,%s)""",
                (desk_id, claim, posture, now, now),
            )

    return posture


def board_assignment(cur):
    cur.execute("""SELECT a.username,a.role,c.desk_id,c.claim_id FROM office_sessions s
                   JOIN office_accounts a USING(account_id) LEFT JOIN desk_claims c ON c.session_token=s.token_hash
                   WHERE s.expires_at>now() ORDER BY s.issued_at DESC LIMIT 1""")
    return cur.fetchone()


def current_bout(cur, claim_id):
    if claim_id is None:
        return None
    cur.execute(
        """SELECT p.interval_id,p.posture,extract(epoch from p.last_seen_at-p.started_at)::int AS seconds,
                   p.posture='sitting' AND p.last_seen_at-p.started_at >= make_interval(mins=>a.reminder_minutes)
                   AND c.acknowledged_interval IS DISTINCT FROM p.interval_id
                   AND (c.snooze_until IS NULL OR c.snooze_until<=now()) AS due
                   FROM desk_claims c JOIN office_sessions s ON s.token_hash=c.session_token
                   JOIN office_accounts a USING(account_id)
                   JOIN LATERAL (SELECT * FROM posture_intervals WHERE desk_id=c.desk_id
                                 ORDER BY interval_id DESC LIMIT 1) p ON p.claim_id=c.claim_id
                   WHERE c.claim_id=%s AND s.expires_at>now() AND p.last_seen_at>=now()-make_interval(secs=>%s)""",
        (claim_id, FRESH_SECONDS),
    )
    return cur.fetchone()


def next_reminder():
    with transaction() as cur:
        owner = board_assignment(cur)
        bout = current_bout(cur, owner[3]) if owner and owner[1] == "user" else None
        return str(bout[0]) if bout and bout[3] else None


def respond(cur, claim, interval, action):
    bout = current_bout(cur, claim)
    if not bout or str(bout[0]) != str(interval) or not bout[3]:
        return False
    if action == "snooze":
        cur.execute(
            "UPDATE desk_claims SET snooze_until=now()+interval '10 minutes' WHERE claim_id=%s",
            (claim,),
        )
    elif action == "acknowledge":
        cur.execute(
            "UPDATE desk_claims SET acknowledged_interval=%s WHERE claim_id=%s", (bout[0], claim)
        )
    else:
        raise ValueError("Unknown reminder action")
    return True


def handle_reminder(interval, action):
    with transaction() as cur:
        owner = board_assignment(cur)
        return bool(owner and owner[1] == "user" and respond(cur, owner[3], interval, action))


def office_report():
    with transaction() as cur:
        cur.execute("""
            WITH period AS (SELECT now()-interval '7 days' AS start),
            readings AS (
                SELECT desk_id,recorded_at,activations_counter,
                       lag(activations_counter) OVER(PARTITION BY desk_id ORDER BY recorded_at,reading_id) AS previous
                FROM desk_readings
            ), moves AS (
                SELECT desk_id,sum(greatest(0,activations_counter-previous)) AS total FROM readings,period
                WHERE recorded_at>=period.start AND previous IS NOT NULL GROUP BY desk_id
            ), usage AS (
                SELECT desk_id,posture,sum(extract(epoch FROM last_seen_at-greatest(started_at,period.start)))::bigint AS seconds
                FROM posture_intervals,period WHERE last_seen_at>=period.start GROUP BY desk_id,posture
            ), faults AS (
                SELECT desk_id,count(*) AS total FROM desk_incidents,period
                WHERE first_seen_at>=period.start GROUP BY desk_id
            )
            SELECT d.desk_id,d.name,d.floor_x AS x,d.floor_y AS y,coalesce(m.total,0)::bigint AS movements,
                   coalesce(s.seconds,0) AS sitting_seconds,coalesce(t.seconds,0) AS standing_seconds,
                   coalesce(f.total,0) AS incidents
            FROM desk d LEFT JOIN moves m USING(desk_id) LEFT JOIN faults f USING(desk_id)
            LEFT JOIN usage s ON s.desk_id=d.desk_id AND s.posture='sitting'
            LEFT JOIN usage t ON t.desk_id=d.desk_id AND t.posture='standing' ORDER BY d.name,d.desk_id
        """)
        rows = [dict(zip([c.name for c in cur.description], row)) for row in cur.fetchall()]
    for row in rows:
        reasons = []
        if row["incidents"] >= 3:
            reasons.append(f"{row['incidents']} separate incidents in 7 days")
        if row["movements"] >= 250:
            reasons.append(f"{row['movements']} activations in 7 days")
        row["maintenance"] = reasons
    return rows
