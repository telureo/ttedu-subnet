"""The validator dataset: what GET /api/validator/eligible returns (spec §10.2, §10.3).

The backend builds it; the validator CLI parses it with `parse_dataset` and scores
it with `edu_subnet.scoring`.

Policies:
- `edu-v3`: as `edu-v2`, and a window that stood still while the lecture's reward was on hold is longer by that time
  (`paused_minutes`, whole readings of 30 minutes, 30 days at most).
- `edu-v2`: each lecture's 72-hour window opens at the check YouTube first answered (`eligibility_start_at`, null
  until then), at least 48 hours after the lecture ends (`edu_subnet.timing`). Still read, so a validator that
  updates first keeps working until the platform serves `edu-v3`.
- `edu-v1`: the first rule, a window fixed from 48 to 120 hours after the end. Still read.
"""
from datetime import datetime, timedelta

from . import timing
from .scoring import LectureRecord

SCORING_POLICY = "edu-v3"
EARLIER_POLICIES = ("edu-v2", "edu-v1")
FIXED_WINDOW_POLICY = "edu-v1"


def miner_ref(hotkey: str, registration_block: int) -> str:
    """A miner registration: the hotkey plus the block it registered at.

    A hotkey that deregisters and registers again is a new registration, so old
    lectures never move to the new one (spec §3.2).
    """
    return f"{hotkey}@{registration_block}"


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _window_start(policy: str, row: dict, actual_end: datetime) -> datetime | None:
    """When the lecture's window opened. Since `edu-v2` it must be the due time of one of its checks, or the whole
    dataset is refused."""
    if policy == FIXED_WINDOW_POLICY:
        return timing.first_check_at(actual_end)
    start = _time(row.get("eligibility_start_at"))
    if start is not None and not timing.is_window_start(actual_end, start):
        raise ValueError(f"lecture {row['lecture_id']}: a window can't open at {start.isoformat()}")
    return start


def _paused(policy: str, row: dict) -> timedelta:
    """How long the lecture's window stood still while its reward was on hold (`edu-v3`). It must be whole readings
    of 30 minutes, up to the limit, or the whole dataset is refused. The earlier policies know no pause."""
    if policy != SCORING_POLICY:
        return timedelta(0)
    minutes = row.get("paused_minutes", 0)
    if isinstance(minutes, bool) or not isinstance(minutes, int) or not timing.is_pause(timedelta(minutes=minutes)):
        raise ValueError(f"lecture {row['lecture_id']}: a window can't stand still for {minutes!r} minutes")
    return timedelta(minutes=minutes)


def parse_dataset(payload: dict) -> tuple[datetime, list[LectureRecord]]:
    """Return the dataset's read time and its lecture records."""
    policy = payload.get("scoring_policy")
    if policy != SCORING_POLICY and policy not in EARLIER_POLICIES:
        raise ValueError(f"unsupported scoring policy {policy!r}")
    lectures = payload["lectures"]
    if payload.get("row_count") != len(lectures):
        raise ValueError("row_count does not match the number of lectures")
    records = []
    for row in lectures:
        actual_end = _time(row["actual_end_at"])
        records.append(LectureRecord(lecture_id=row["lecture_id"],
                                     tutor_id=row["tutor_id"],
                                     miner=row["miner"],
                                     actual_end_at=actual_end,
                                     live_minutes=row["live_minutes"],
                                     fetched_at=_time(row["fetched_at"]),
                                     completed=row["completed"],
                                     disqualified=row["disqualified"],
                                     window_start_at=_window_start(policy, row, actual_end),
                                     paused=_paused(policy, row)))
    return datetime.fromisoformat(payload["read_at"]), records
