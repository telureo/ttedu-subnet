"""The validator: score the platform's dataset with the public rules, set weights, spot-check.

Every validator runs this same code on the same platform data, so validators agree
(spec §10.1, §11.1). The platform supplies numbers, never scores or weights.
"""
import json
import logging
import os
import pathlib
import random
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from fractions import Fraction

from . import scoring
from .dataset import miner_ref, parse_dataset

log = logging.getLogger(__name__)
MAX_READ_SKEW_SECONDS = 300
FETCH_TRIES = 3                   # tries a round to get a valid dataset, each with a freshly signed request
RETRY_PAUSES_SECONDS = (10, 30)   # before the second and the third try
# How long the last good weights stand in when no try gives a valid dataset: a lecture's scoring window. Every lecture
# behind them could still be counting that long, and none can after it.
KEEP_LAST_GOOD = timedelta(hours=72)


@dataclass(frozen=True)
class Neuron:
    uid: int
    hotkey: str
    registration_block: int


@dataclass(frozen=True)
class WeightPlan:
    burn: bool
    weights: dict[int, float]   # uid -> weight
    miner_scores: dict[str, int]
    lectures: int
    reason: str
    # Each miner registration's weight (hotkey@block), so a later round can keep this plan under the UIDs of then.
    by_miner: dict[str, float] = field(default_factory=dict)
    failed: bool = False  # no valid dataset, so nothing could be scored


def plan_weights(payload: dict | None, neurons: list[Neuron], owner_hotkey: str, now: datetime,
                 burn_rate: Fraction | float = scoring.BURN_RATE) -> WeightPlan:
    """The weights to submit for one dataset.

    `burn_rate` is the part of the weight that is burned, from 0 to 1: it goes to the subnet owner's UID. The rest
    is shared among the miners by their scores. With nothing to reward, everything is burned (F-40).
    """
    burned = burn_rate if isinstance(burn_rate, Fraction) else Fraction(str(burn_rate))
    if not 0 <= burned <= 1:
        raise ValueError("The burn rate is a number from 0 to 1.")
    owner_uid = next((n.uid for n in neurons if n.hotkey == owner_hotkey), None)
    if owner_uid is None:
        raise ValueError("The subnet owner's hotkey is not registered on the subnet, so there is no UID to burn to.")

    def burn(reason: str, scores: dict | None = None, lectures: int = 0, failed: bool = False) -> WeightPlan:
        return WeightPlan(True, {owner_uid: 1.0}, scores or {}, lectures, reason, failed=failed)

    if burned == 1:
        return burn("the burn rate is 100%")
    if payload is None:
        return burn("no valid dataset from the platform", failed=True)
    try:
        read_at, records = parse_dataset(payload)
        if abs((now - read_at).total_seconds()) > MAX_READ_SKEW_SECONDS:
            return burn("the dataset's read time is far from this computer's clock", failed=True)
        # A miner is eligible only as the exact registration (hotkey + block) the lecture was booked under.
        uids = {miner_ref(n.hotkey, n.registration_block): n.uid for n in neurons}
        scores = scoring.score(records, read_at, set(uids))
    except (ValueError, KeyError, TypeError) as err:
        return burn(f"invalid dataset: {err}", failed=True)
    weights = scoring.target_weights(scores.rewards)  # the minutes at their minute weights (`edu-v4`)
    if weights.burn:
        return burn("every miner score is zero", scores.miners, len(records))
    by_miner = {m: float(share * (1 - burned)) for m, share in weights.shares.items()}
    planned = {uids[m]: weight for m, weight in by_miner.items()}
    if burned > 0:
        planned[owner_uid] = planned.get(owner_uid, 0.0) + float(burned)
    return WeightPlan(False, planned, scores.miners, len(records), "scored", by_miner)


def keep(last: WeightPlan, neurons: list[Neuron], owner_hotkey: str) -> WeightPlan:
    """The last good plan again, unchanged, for a round with no valid dataset. Each miner registration keeps its weight
    under its UID of now. What a registration that has left the subnet had goes to the subnet owner's UID, never to
    whoever holds its UID now, and so does the part that was burned."""
    owner_uid = next((n.uid for n in neurons if n.hotkey == owner_hotkey), None)
    if owner_uid is None:
        raise ValueError("The subnet owner's hotkey is not registered on the subnet, so there is no UID to burn to.")
    uids = {miner_ref(n.hotkey, n.registration_block): n.uid for n in neurons}
    kept = {miner: weight for miner, weight in last.by_miner.items() if miner in uids}
    weights = {uids[miner]: weight for miner, weight in kept.items()}
    rest = 1.0 - sum(weights.values())
    if rest > 1e-9:
        weights[owner_uid] = weights.get(owner_uid, 0.0) + rest
    return WeightPlan(not kept, weights, last.miner_scores, last.lectures, "kept", kept)


@dataclass
class SpotChecker:
    """Compares a few platform numbers with YouTube each round (spec §10.6).

    A difference is a red flag only if it is still there after the platform's next
    refresh of that lecture, because YouTube can update a value between the two reads.
    """
    live_minutes: Callable[[dict], int | None]  # repeats a query with the validator's own access
    sample_size: int = 3
    pending: dict[str, dict] = field(default_factory=dict)

    def check(self, payload: dict) -> list[str]:
        records = {r["lecture_id"]: r for r in payload["lectures"] if r.get("status") == "ok" and r.get("query")}
        follow_ups = [r for lid, r in records.items()
                      if lid in self.pending and r["fetched_at"] != self.pending[lid]["fetched_at"]]
        others = [r for lid, r in records.items() if lid not in self.pending]
        sample = follow_ups + random.sample(others, min(self.sample_size, len(others)))
        flags = []
        for record in sample:
            flag = self.check_record(record)
            if flag:
                flags.append(flag)
        return flags

    def check_record(self, record: dict) -> str | None:
        lecture = record["lecture_id"]
        youtube = self.live_minutes(record["query"])
        if youtube == record["live_minutes"]:
            self.pending.pop(lecture, None)
            return None
        earlier = self.pending.get(lecture)
        if earlier and earlier["fetched_at"] != record["fetched_at"]:
            del self.pending[lecture]
            return (f"RED FLAG lecture {lecture}: the platform reports {record['live_minutes']} live minutes "
                    f"(fetched {record['fetched_at']}), YouTube reports {youtube}, and the difference survived "
                    f"the platform's refresh.")
        self.pending[lecture] = {"fetched_at": record["fetched_at"]}
        return None


def save_kept(path: pathlib.Path, at: datetime, plan: WeightPlan) -> None:
    """The last good plan on disk, so a restart during an outage still keeps it. Written whole or not at all."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    partial = path.with_name(path.name + ".partial")
    partial.write_text(json.dumps({"at": at.isoformat(), "by_miner": plan.by_miner, "miner_scores": plan.miner_scores,
                                   "lectures": plan.lectures}))
    os.replace(partial, path)


def load_kept(path: pathlib.Path) -> tuple[datetime, WeightPlan] | None:
    """The plan `save_kept` wrote, and when. None when there is none, or it can't be read or doesn't add up."""
    try:
        data = json.loads(path.read_text())
        at = datetime.fromisoformat(data["at"])
        by_miner = {str(miner): float(weight) for miner, weight in data["by_miner"].items()}
        scores = {str(miner): int(score) for miner, score in data["miner_scores"].items()}
        lectures = int(data["lectures"])
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        return None
    if at.tzinfo is None or any(not 0 <= weight <= 1 for weight in by_miner.values()) or sum(by_miner.values()) > 1 + 1e-9:
        return None
    return at, WeightPlan(not by_miner, {}, scores, lectures, "kept", by_miner)


def _when(at: datetime) -> str:
    """A round's time in the log: "Dec 1 20:46 UTC"."""
    at = at.astimezone(timezone.utc)
    return f"{at:%b} {at.day} {at:%H:%M} UTC"


def run(fetch: Callable[[], dict], snapshot: Callable[[], tuple[list[Neuron], str]],
        submit: Callable[[dict[int, float]], None], *, interval_seconds: float,
        checker: SpotChecker | None = None, report: Callable[[str], None] = log.info,
        rounds: int | None = None, sleep: Callable[[float], None] = time.sleep,
        now: Callable[[], datetime] = lambda: datetime.now(timezone.utc),
        burn_rate: Fraction | float = scoring.BURN_RATE, keep_file: pathlib.Path | None = None) -> None:
    """Download, score, submit, spot-check; repeat. `rounds=None` runs forever.

    A try that gets no valid dataset is tried again with a freshly signed request, up to `FETCH_TRIES` a round. When
    every try fails, the weights of the last good round stand, unchanged, for up to `KEEP_LAST_GOOD`. After that the
    round burns: a validator never invents scores. With `keep_file`, the last good weights are saved after each good
    round and read back at the start, so a restart keeps them. A round the chain refuses or cannot be reached for (weights set
    too soon after a restart, a dropped connection) is reported, and the next round tries again: a validator never
    stops over one round.
    """
    done = 0
    # The last plan scored from a valid dataset, and when: from the file a restart left, then from each good round.
    last_good: tuple[datetime, WeightPlan] | None = load_kept(keep_file) if keep_file is not None else None
    if last_good is not None and now() - last_good[0] <= KEEP_LAST_GOOD:
        report(f"The weights of the round at {_when(last_good[0])} are kept: they stand in for a round without a valid "
               f"dataset until {_when(last_good[0] + KEEP_LAST_GOOD)}.")
    while rounds is None or done < rounds:
        payload = None
        try:
            neurons, owner_hotkey = snapshot()
            for attempt in range(1, FETCH_TRIES + 1):
                if attempt > 1:
                    sleep(RETRY_PAUSES_SECONDS[attempt - 2])
                problem = None
                try:
                    payload = fetch()
                except Exception as err:
                    payload, problem = None, f"could not get the dataset: {err}"
                plan = plan_weights(payload, neurons, owner_hotkey, now(), burn_rate)
                if not plan.failed:
                    break
                report(f"Try {attempt} of {FETCH_TRIES} failed: {problem or plan.reason}.")
            if plan.failed:
                if last_good is not None and now() - last_good[0] <= KEEP_LAST_GOOD:
                    at, good = last_good
                    plan = keep(good, neurons, owner_hotkey)
                    report(f"No valid dataset after {FETCH_TRIES} tries: keeping the weights of the round at {_when(at)}.")
                else:
                    report(f"Burning this round: {plan.reason}.")
            else:
                last_good = (now(), plan)
                if keep_file is not None:
                    try:
                        save_kept(keep_file, *last_good)
                    except OSError as err:
                        report(f"Could not save the weights to keep: {err}")
                if plan.burn:
                    report(f"Burning this round: {plan.reason}.")
                elif float(burn_rate) > 0:
                    paid = sum(1 for score in plan.miner_scores.values() if score > 0)
                    report(f"Scored {plan.lectures} lectures, with {1 - float(burn_rate):.0%} of the weight for {paid} miners "
                           f"and {float(burn_rate):.0%} burned.")
                else:
                    report(f"Scored {plan.lectures} lectures, with weights for {len(plan.weights)} miners.")
            submit(plan.weights)
        except Exception as err:
            report(f"Could not set weights this round: {err}")
        if checker is not None and payload is not None:
            try:
                for flag in checker.check(payload):
                    report(flag)
            except Exception as err:
                report(f"Spot-check failed this round: {err}")
        done += 1
        if rounds is None or done < rounds:
            sleep(interval_seconds)
