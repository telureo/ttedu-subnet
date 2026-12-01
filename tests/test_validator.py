from datetime import datetime, timedelta, timezone

import pytest

from edu_subnet.dataset import FIXED_WINDOW_POLICY, SCORING_POLICY
from edu_subnet import scoring
from edu_subnet.validator import Neuron, SpotChecker, plan_weights, run

UTC = timezone.utc
NOW = datetime(2026, 10, 16, 12, 0, tzinfo=UTC)
END = NOW - timedelta(hours=60)
NEURONS = [Neuron(0, "owner", 1), Neuron(1, "hotA", 100), Neuron(2, "hotB", 200)]


def row(lecture_id, miner, minutes, fetched_minutes_ago=10, **extra):
    return {"lecture_id": lecture_id, "tutor_id": f"t-{lecture_id}", "miner": miner, "live_minutes": minutes,
            "actual_end_at": END.isoformat(), "completed": True, "disqualified": False,
            "eligibility_start_at": (END + timedelta(hours=48)).isoformat(),
            "fetched_at": (NOW - timedelta(minutes=fetched_minutes_ago)).isoformat(), "minute_weight": 100, **extra}


def dataset(*rows, read_at=NOW, policy=SCORING_POLICY):
    return {"scoring_policy": policy, "read_at": read_at.isoformat(), "row_count": len(rows),
            "lectures": list(rows)}


def shares(payload) -> dict:
    """The miners' shares among themselves: the plan with nothing burned."""
    return plan_weights(payload, NEURONS, "owner", NOW, burn_rate=0).weights


def test_weights_follow_live_minutes():
    plan = plan_weights(dataset(row("1", "hotA@100", 6000), row("2", "hotA@100", 3000), row("3", "hotB@200", 4500)),
                        NEURONS, "owner", NOW, burn_rate=0)
    assert not plan.burn
    assert plan.weights == pytest.approx({1: 2 / 3, 2: 1 / 3})


def test_shares_follow_the_minute_weights_and_scores_keep_the_minutes():
    # Two agencies with 1,000 live watch-minutes each, one of them at 80%: it shares by 800 against 1,000.
    payload = dataset(row("1", "hotA@100", 1000, minute_weight=80), row("2", "hotB@200", 1000))
    plan = plan_weights(payload, NEURONS, "owner", NOW, burn_rate=0)
    assert plan.weights == pytest.approx({1: 4 / 9, 2: 5 / 9})
    assert plan.miner_scores == {"hotA@100": 1000, "hotB@200": 1000}  # the minutes watched, as before


def test_a_campaign_above_100_percent_counts_more():
    payload = dataset(row("1", "hotA@100", 1000, minute_weight=150), row("2", "hotB@200", 500))
    assert shares(payload) == pytest.approx({1: 0.75, 2: 0.25})


def test_a_weight_of_0_counts_nothing_and_alone_burns():
    assert shares(dataset(row("1", "hotA@100", 1000, minute_weight=0), row("2", "hotB@200", 10))) == pytest.approx({2: 1.0})
    plan = plan_weights(dataset(row("1", "hotA@100", 1000, minute_weight=0)), NEURONS, "owner", NOW)
    assert plan.burn and plan.weights == {0: 1.0}


def test_earlier_policies_count_every_lecture_at_100_percent():
    payload = dataset(row("1", "hotA@100", 1000, minute_weight=10), row("2", "hotB@200", 1000), policy="edu-v3")
    assert shares(payload) == pytest.approx({1: 0.5, 2: 0.5})


def test_the_subnets_burn_rate_is_0_for_now():
    assert scoring.BURN_RATE == 0


def test_by_default_nothing_is_burned_and_the_miners_share_everything():
    rows = (row("1", "hotA@100", 6000), row("2", "hotA@100", 3000), row("3", "hotB@200", 4500))
    plan = plan_weights(dataset(*rows), NEURONS, "owner", NOW)
    assert not plan.burn
    assert plan.weights == pytest.approx({1: 2 / 3, 2: 1 / 3})
    assert sum(plan.weights.values()) == pytest.approx(1.0)


def test_a_rate_of_70_percent_burns_70_and_the_miners_share_30():
    rows = (row("1", "hotA@100", 6000), row("2", "hotA@100", 3000), row("3", "hotB@200", 4500))
    plan = plan_weights(dataset(*rows), NEURONS, "owner", NOW, burn_rate=0.7)
    assert plan.weights == pytest.approx({0: 0.7, 1: 0.2, 2: 0.1})


def test_a_lecture_youtube_answered_late_still_counts_after_120_hours():
    late_end = NOW - timedelta(hours=125)  # a fixed window would have closed 5 hours ago
    late = row("1", "hotA@100", 600, actual_end_at=late_end.isoformat(),
               eligibility_start_at=(late_end + timedelta(hours=60)).isoformat())  # YouTube answered 12 hours late
    assert shares(dataset(late, row("2", "hotB@200", 200))) == pytest.approx({1: 0.75, 2: 0.25})


def test_a_lecture_still_waiting_for_youtube_counts_for_nothing():
    waiting = row("1", "hotA@100", None, eligibility_start_at=None, fetched_at=None, status="pending")
    assert shares(dataset(waiting, row("2", "hotB@200", 200))) == {2: 1.0}


def test_the_earlier_policy_still_gives_the_same_weights():
    rows = [row("1", "hotA@100", 6000, eligibility_start_at=None), row("2", "hotB@200", 3000, eligibility_start_at=None)]
    assert shares(dataset(*rows, policy=FIXED_WINDOW_POLICY)) == pytest.approx({1: 2 / 3, 2: 1 / 3})


def test_a_lecture_whose_window_stood_still_on_hold_counts_until_its_later_end():
    # Its window opened 80 hours ago, so it closed 8 hours ago. It stood still for 12 hours while its reward was on
    # hold, so it counts for 4 hours more.
    old_end = NOW - timedelta(hours=128)
    held = row("1", "hotA@100", 600, actual_end_at=old_end.isoformat(),
               eligibility_start_at=(old_end + timedelta(hours=48)).isoformat(), paused_minutes=12 * 60)
    other = row("2", "hotB@200", 200)
    assert shares(dataset(held, other)) == pytest.approx({1: 0.75, 2: 0.25})
    # Without the pause it is over, and under the policy before this one the pause isn't read at all.
    assert shares(dataset({**held, "paused_minutes": 0}, other)) == {2: 1.0}
    assert shares(dataset(held, other, policy="edu-v2")) == {2: 1.0}
    # 4 hours later the longer window is over too.
    later = NOW + timedelta(hours=4)
    fresh = {"fetched_at": (later - timedelta(minutes=10)).isoformat()}
    assert plan_weights(dataset({**held, **fresh}, {**other, **fresh}, read_at=later), NEURONS, "owner", later,
                        burn_rate=0).weights == {2: 1.0}


def test_a_lecture_on_hold_counts_for_nothing_while_it_is_listed_as_disqualified():
    held = row("1", "hotA@100", 600, disqualified=True, paused_minutes=0)
    assert shares(dataset(held, row("2", "hotB@200", 200))) == {2: 1.0}


def test_a_reregistered_hotkey_does_not_inherit_old_lectures():
    # hotA@50 is an earlier registration of hotA
    assert shares(dataset(row("1", "hotA@50", 6000), row("2", "hotB@200", 100))) == {2: 1.0}


@pytest.mark.parametrize("payload, reason", [
    (None, "no valid dataset"),
    (dataset(row("1", "hotA@100", 0)), "every miner score is zero"),
    (dataset(row("1", "hotA@100", 10), read_at=NOW - timedelta(minutes=10)), "clock"),
    ({"scoring_policy": "other"}, "invalid dataset"),
    (dataset(row("1", "hotA@100", 10), row("1", "hotA@100", 10)), "invalid dataset"),
    (dataset(row("1", "hotA@100", 10, eligibility_start_at=(END + timedelta(hours=48, minutes=5)).isoformat())),
     "invalid dataset"),  # a moved window
])
def test_nothing_to_reward_burns_to_the_owner(payload, reason):
    plan = plan_weights(payload, NEURONS, "owner", NOW)
    assert plan.burn and plan.weights == {0: 1.0} and reason in plan.reason


def test_another_burn_rate_gives_the_miners_the_rest():
    rows = (row("1", "hotA@100", 6000), row("2", "hotA@100", 3000), row("3", "hotB@200", 4500))
    plan = plan_weights(dataset(*rows), NEURONS, "owner", NOW, burn_rate=0.25)
    assert plan.weights == pytest.approx({0: 0.25, 1: 0.5, 2: 0.25})


def test_a_burn_rate_of_100_percent_burns_everything_whatever_the_scores():
    plan = plan_weights(dataset(row("1", "hotA@100", 6000)), NEURONS, "owner", NOW, burn_rate=1)
    assert plan.burn and plan.weights == {0: 1.0} and plan.reason == "the burn rate is 100%"


def test_with_nothing_burned_the_owner_gets_no_weight():
    plan = plan_weights(dataset(row("1", "hotA@100", 6000), row("3", "hotB@200", 3000)), NEURONS, "owner", NOW, burn_rate=0)
    assert plan.weights == pytest.approx({1: 2 / 3, 2: 1 / 3}) and 0 not in plan.weights


def test_with_nothing_to_reward_everything_is_burned_at_any_rate():
    for rate in (0, 0.7, 1):
        plan = plan_weights(dataset(), NEURONS, "owner", NOW, burn_rate=rate)
        assert plan.burn and plan.weights == {0: 1.0}


@pytest.mark.parametrize("rate", [-0.1, 1.5])
def test_a_burn_rate_outside_0_to_1_is_refused(rate):
    with pytest.raises(ValueError, match="from 0 to 1"):
        plan_weights(dataset(row("1", "hotA@100", 6000)), NEURONS, "owner", NOW, burn_rate=rate)


def test_burning_needs_the_owner_to_be_registered():
    with pytest.raises(ValueError):
        plan_weights(None, NEURONS[1:], "owner", NOW)


def record(fetched_at, minutes=100):
    return {"lecture_id": "L1", "status": "ok", "live_minutes": minutes, "fetched_at": fetched_at,
            "query": {"filters": "video==v1"}}


def test_a_difference_is_a_red_flag_only_after_the_platform_refreshes():
    youtube = {"value": 100}
    checker = SpotChecker(lambda query: youtube["value"])
    assert checker.check_record(record("10:00")) is None  # same value: fine

    youtube["value"] = 120
    assert checker.check_record(record("10:00")) is None  # differs: maybe YouTube updated; wait
    assert checker.check_record(record("10:00")) is None  # no platform refresh yet: still wait
    flag = checker.check_record(record("10:30"))          # refreshed and still different
    assert flag and "RED FLAG" in flag and "120" in flag

    assert checker.check_record(record("10:30", minutes=120)) is None  # agreement clears it


def test_follow_ups_are_checked_first():
    asked = []
    checker = SpotChecker(lambda query: asked.append(query) or 999, sample_size=0)
    checker.pending["L1"] = {"fetched_at": "10:00"}
    flags = checker.check({"lectures": [record("10:30")]})
    assert len(asked) == 1 and flags and "L1" in flags[0]


def fetcher(*answers):
    """A fetch that gives these answers in turn: an exception is raised, anything else returned."""
    items = iter(answers)

    def fetch():
        item = next(items)
        if isinstance(item, Exception):
            raise item
        return item
    return fetch


def test_a_failed_try_is_tried_again_and_the_round_still_scores():
    submitted, reports, pauses = [], [], []
    fetch = fetcher(RuntimeError("timeout"), dataset(row("1", "hotA@100", 60), policy="edu-v9"),
                    dataset(row("1", "hotA@100", 60)))
    run(fetch, lambda: (NEURONS, "owner"), submitted.append, interval_seconds=0, report=reports.append,
        rounds=1, sleep=pauses.append, now=lambda: NOW)
    assert submitted == [pytest.approx({1: 1.0})]  # the third try scored, and nothing was burned
    assert pauses == [10, 30]
    assert reports[0] == "Try 1 of 3 failed: could not get the dataset: timeout."
    assert reports[1] == "Try 2 of 3 failed: invalid dataset: unsupported scoring policy 'edu-v9'."
    assert reports[2] == "Scored 1 lectures, with weights for 1 miners."


def test_without_a_good_round_three_failed_tries_burn():
    submitted, reports = [], []
    run(fetcher(*[RuntimeError("timeout")] * 3), lambda: (NEURONS, "owner"), submitted.append, interval_seconds=0,
        report=reports.append, rounds=1, sleep=lambda _: None, now=lambda: NOW)
    assert submitted == [{0: 1.0}]
    assert reports == [f"Try {n} of 3 failed: could not get the dataset: timeout." for n in (1, 2, 3)] + [
        "Burning this round: no valid dataset from the platform."]


def test_after_three_failed_tries_the_last_good_weights_stand_unchanged():
    submitted, reports = [], []
    good = dataset(row("1", "hotA@100", 6000), row("2", "hotB@200", 3000))
    fetch = fetcher(good, RuntimeError("timeout"), RuntimeError("HTTP 502"), RuntimeError("timeout"))
    run(fetch, lambda: (NEURONS, "owner"), submitted.append, interval_seconds=1800, report=reports.append,
        rounds=2, sleep=lambda _: None, now=lambda: NOW)
    assert submitted[0] == pytest.approx({1: 2 / 3, 2: 1 / 3}) and submitted[1] == submitted[0]
    assert reports[-1] == "No valid dataset after 3 tries: keeping the weights of the round at Oct 16 12:00 UTC."


def test_kept_weights_follow_each_registration_and_never_go_to_a_new_holder_of_its_uid():
    submitted = []
    later = [Neuron(0, "owner", 1), Neuron(1, "hotA", 100), Neuron(2, "hotC", 900)]  # hotB left, hotC holds UID 2
    chain = iter([(NEURONS, "owner"), (later, "owner")])
    fetch = fetcher(dataset(row("1", "hotA@100", 6000), row("2", "hotB@200", 3000)), *[RuntimeError("timeout")] * 3)
    run(fetch, lambda: next(chain), submitted.append, interval_seconds=0, report=lambda _: None, rounds=2,
        sleep=lambda _: None, now=lambda: NOW, burn_rate=0.7)
    assert submitted[0] == pytest.approx({0: 0.7, 1: 0.2, 2: 0.1})
    # hotA keeps its weight. hotB's goes to the owner's UID with the burned part, never to hotC.
    assert submitted[1] == pytest.approx({0: 0.8, 1: 0.2})


def test_the_last_good_weights_stand_for_72_hours_at_most():
    submitted, reports, clock = [], [], [NOW]

    def sleep(seconds):
        clock[0] += timedelta(seconds=seconds)

    fetch = fetcher(dataset(row("1", "hotA@100", 60)), *[RuntimeError("timeout")] * 6)
    # Rounds 71 h 59 min apart: the second round's last try is 71 h 59 min 40 s after the good one, the third's later.
    run(fetch, lambda: (NEURONS, "owner"), submitted.append, interval_seconds=71 * 3600 + 59 * 60, report=reports.append,
        rounds=3, sleep=sleep, now=lambda: clock[0])
    assert submitted == [pytest.approx({1: 1.0}), pytest.approx({1: 1.0}), {0: 1.0}]
    assert reports[4] == "No valid dataset after 3 tries: keeping the weights of the round at Oct 16 12:00 UTC."
    assert reports[-1] == "Burning this round: no valid dataset from the platform."


def test_kept_weights_survive_a_restart(tmp_path):
    keep_file, submitted, reports = tmp_path / "kept.json", [], []
    good = dataset(row("1", "hotA@100", 6000), row("2", "hotB@200", 3000))
    run(fetcher(good), lambda: (NEURONS, "owner"), submitted.append, interval_seconds=0, report=reports.append,
        rounds=1, sleep=lambda _: None, now=lambda: NOW, keep_file=keep_file)
    assert keep_file.exists() and not keep_file.with_name("kept.json.partial").exists()
    # The validator restarts a day later, and the site can't be reached.
    later = NOW + timedelta(days=1)
    run(fetcher(*[RuntimeError("timeout")] * 3), lambda: (NEURONS, "owner"), submitted.append, interval_seconds=0,
        report=reports.append, rounds=1, sleep=lambda _: None, now=lambda: later, keep_file=keep_file)
    assert submitted[1] == pytest.approx(submitted[0]) and submitted[0] == pytest.approx({1: 2 / 3, 2: 1 / 3})
    assert reports[1] == ("The weights of the round at Oct 16 12:00 UTC are kept: they stand in for a round without a "
                          "valid dataset until Oct 19 12:00 UTC.")
    assert reports[-1] == "No valid dataset after 3 tries: keeping the weights of the round at Oct 16 12:00 UTC."


@pytest.mark.parametrize("content", ["not json", '{"at": "2026-10-16T12:00:00+00:00"}',
                                     '{"at": "2026-10-16T12:00:00", "by_miner": {}, "miner_scores": {}, "lectures": 0}',
                                     '{"at": "2026-10-16T12:00:00+00:00", "by_miner": {"hotA@100": 0.8, "hotB@200": 0.7}, '
                                     '"miner_scores": {}, "lectures": 2}'])
def test_a_kept_file_that_cannot_be_read_or_does_not_add_up_is_ignored(tmp_path, content):
    keep_file, submitted = tmp_path / "kept.json", []
    keep_file.write_text(content)
    run(fetcher(*[RuntimeError("timeout")] * 3), lambda: (NEURONS, "owner"), submitted.append, interval_seconds=0,
        report=lambda _: None, rounds=1, sleep=lambda _: None, now=lambda: NOW, keep_file=keep_file)
    assert submitted == [{0: 1.0}]


def test_a_refused_round_does_not_stop_the_validator():
    reports, submitted = [], []

    def submit(weights):
        submitted.append(weights)
        if len(submitted) == 1:
            raise RuntimeError("weights were set 40 blocks ago; the rate limit is 100")

    run(lambda: dataset(row("1", "hotA@100", 60)), lambda: (NEURONS, "owner"), submit, interval_seconds=0,
        report=reports.append, rounds=3, sleep=lambda seconds: None, now=lambda: NOW)
    assert len(submitted) == 3
    assert any("Could not set weights this round" in line and "rate limit" in line for line in reports)


def test_an_unreachable_chain_does_not_stop_the_validator():
    reports, submitted, answers = [], [], iter([ConnectionError("no route to the chain"), (NEURONS, "owner")])

    def snapshot():
        answer = next(answers)
        if isinstance(answer, Exception):
            raise answer
        return answer

    run(lambda: None, snapshot, submitted.append, interval_seconds=0, report=reports.append, rounds=2,
        sleep=lambda seconds: None, now=lambda: NOW)
    assert submitted == [{0: 1.0}]
    assert "Could not set weights this round: no route to the chain" in reports[0]



def test_a_round_says_what_it_burned():
    said, sent = [], []
    run(lambda: dataset(row("1", "hotA@100", 6000), row("2", "hotB@200", 3000)), lambda: (NEURONS, "owner"), sent.append,
        interval_seconds=0, report=said.append, rounds=1, sleep=lambda _: None, now=lambda: NOW, burn_rate=0.7)
    assert sent[0] == pytest.approx({0: 0.7, 1: 0.2, 2: 0.1})
    assert said == ["Scored 2 lectures, with 30% of the weight for 2 miners and 70% burned."]


def test_a_round_at_100_percent_burns_everything_and_says_so():
    said, sent = [], []
    run(lambda: dataset(row("1", "hotA@100", 6000)), lambda: (NEURONS, "owner"), sent.append,
        interval_seconds=0, report=said.append, rounds=1, sleep=lambda _: None, now=lambda: NOW, burn_rate=1)
    assert sent == [{0: 1.0}] and said == ["Burning this round: the burn rate is 100%."]


def test_a_round_with_nothing_burned_reads_as_before():
    said, sent = [], []
    run(lambda: dataset(row("1", "hotA@100", 6000)), lambda: (NEURONS, "owner"), sent.append,
        interval_seconds=0, report=said.append, rounds=1, sleep=lambda _: None, now=lambda: NOW, burn_rate=0)
    assert sent == [{1: 1.0}] and said == ["Scored 1 lectures, with weights for 1 miners."]


def test_by_default_a_round_burns_nothing():
    said, sent = [], []
    run(lambda: dataset(row("1", "hotA@100", 6000), row("2", "hotB@200", 3000)), lambda: (NEURONS, "owner"), sent.append,
        interval_seconds=0, report=said.append, rounds=1, sleep=lambda _: None, now=lambda: NOW)
    assert sent[0] == pytest.approx({1: 2 / 3, 2: 1 / 3}) and said == ["Scored 2 lectures, with weights for 2 miners."]
