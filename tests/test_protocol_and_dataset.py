from datetime import datetime, timedelta, timezone

import pytest

from edu_subnet.dataset import EARLIER_POLICIES, FIXED_WINDOW_POLICY, SCORING_POLICY, miner_ref, parse_dataset
from edu_subnet.protocol import authorization_message, request_payload

UTC = timezone.utc


def test_request_payload_binds_every_part():
    base = request_payload("get", "/api/validator/eligible", 1760000000, "n1", b"")
    assert base.startswith(b"edu-request-v1\nGET\n/api/validator/eligible\n1760000000\nn1\n")
    for changed in [request_payload("POST", "/api/validator/eligible", 1760000000, "n1", b""),
                    request_payload("GET", "/api/validator/eligible?x=1", 1760000000, "n1", b""),
                    request_payload("GET", "/api/validator/eligible", 1760000001, "n1", b""),
                    request_payload("GET", "/api/validator/eligible", 1760000000, "n2", b""),
                    request_payload("GET", "/api/validator/eligible", 1760000000, "n1", b"{}")]:
        assert changed != base


def test_miner_ref_includes_the_registration():
    assert miner_ref("5Fhot", 1234) == "5Fhot@1234"
    assert miner_ref("5Fhot", 1234) != miner_ref("5Fhot", 9999)


def dataset(row_changes=None, **changes):
    row = {"lecture_id": "L1", "tutor_id": "T1", "miner": "5Fhot@1", "live_minutes": 120,
           "actual_end_at": "2026-10-14T10:00:00+00:00", "fetched_at": "2026-10-16T10:30:00+00:00",
           "eligibility_start_at": "2026-10-16T10:00:00+00:00", "completed": True, "disqualified": False,
           "minute_weight": 100}
    row.update(row_changes or {})
    payload = {"scoring_policy": SCORING_POLICY, "read_at": "2026-10-16T10:45:00+00:00",
               "row_count": 1, "lectures": [row]}
    payload.update(changes)
    return payload


def test_parse_dataset():
    assert SCORING_POLICY == "edu-v4" and EARLIER_POLICIES == ("edu-v3", "edu-v2", "edu-v1")
    read_at, records = parse_dataset(dataset())
    assert read_at == datetime(2026, 10, 16, 10, 45, tzinfo=UTC)
    assert records[0].live_minutes == 120 and records[0].miner == "5Fhot@1"
    assert records[0].fetched_at == datetime(2026, 10, 16, 10, 30, tzinfo=UTC)
    assert records[0].window_start_at == datetime(2026, 10, 16, 10, 0, tzinfo=UTC)
    assert records[0].paused == timedelta(0)  # a row that names no pause had none


def test_a_lecture_is_read_with_its_minute_weight():
    _, records = parse_dataset(dataset({"minute_weight": 80}))
    assert records[0].minute_weight == 80 and records[0].live_minutes == 120  # the minutes stay the minutes watched
    _, records = parse_dataset(dataset({"minute_weight": 800}))  # three weights of 200%, the most
    assert records[0].minute_weight == 800


def test_a_minute_weight_that_can_not_be_is_refused():
    for weight in (-1, 801, 80.0, "80", True, None):
        with pytest.raises(ValueError):
            parse_dataset(dataset({"minute_weight": weight}))
    row = dataset()
    del row["lectures"][0]["minute_weight"]
    with pytest.raises(ValueError):
        parse_dataset(row)  # edu-v4 names every lecture's weight


def test_edu_v3_counts_every_lecture_at_100_percent_and_keeps_its_pause():
    _, records = parse_dataset(dataset({"minute_weight": 50, "paused_minutes": 60}, scoring_policy="edu-v3"))
    assert records[0].minute_weight == 100 and records[0].paused == timedelta(minutes=60)


def test_a_window_that_stood_still_on_hold_is_read_with_its_pause():
    _, records = parse_dataset(dataset({"paused_minutes": 12 * 24 * 60}))
    assert records[0].paused == timedelta(days=12)
    assert records[0].window_start_at == datetime(2026, 10, 16, 10, 0, tzinfo=UTC)  # the start stays where it was


def test_a_pause_that_can_not_be_is_refused():
    for minutes in (-30, 45, 30 * 24 * 60 + 30, 30.0, "60", True, None):
        with pytest.raises(ValueError):
            parse_dataset(dataset({"paused_minutes": minutes}))
    _, records = parse_dataset(dataset({"paused_minutes": 30 * 24 * 60}))  # 30 days, the most
    assert records[0].paused == timedelta(days=30)


def test_the_policy_before_this_one_is_still_read_and_knows_no_pause():
    _, records = parse_dataset(dataset({"paused_minutes": 600}, scoring_policy="edu-v2"))
    assert records[0].paused == timedelta(0)
    assert records[0].window_start_at == datetime(2026, 10, 16, 10, 0, tzinfo=UTC)
    with pytest.raises(ValueError):  # and it still refuses a window that opens anywhere but at a check
        parse_dataset(dataset({"eligibility_start_at": "2026-10-16T10:01:00+00:00"}, scoring_policy="edu-v2"))


def test_a_lecture_youtube_has_not_answered_for_has_no_window():
    _, records = parse_dataset(dataset({"eligibility_start_at": None, "live_minutes": None, "fetched_at": None}))
    assert records[0].window_start_at is None


def test_a_window_that_opens_anywhere_but_at_a_check_is_refused():
    for start in ("2026-10-16T09:30:00+00:00",   # before checking starts, 48 hours after the end
                  "2026-10-16T10:01:00+00:00",   # not a check's due time
                  "2026-10-23T10:00:00+00:00"):  # 7 days of checks have passed
        with pytest.raises(ValueError):
            parse_dataset(dataset({"eligibility_start_at": start}))
    _, records = parse_dataset(dataset({"eligibility_start_at": "2026-10-23T09:30:00+00:00"}))  # the last check
    assert records[0].window_start_at == datetime(2026, 10, 23, 9, 30, tzinfo=UTC)


def test_the_earlier_policy_is_still_read_with_its_fixed_window():
    _, records = parse_dataset(dataset({"eligibility_start_at": None}, scoring_policy=FIXED_WINDOW_POLICY))
    assert records[0].window_start_at == datetime(2026, 10, 16, 10, 0, tzinfo=UTC)  # the end + 48 hours


def test_parse_dataset_rejects_unknown_policy_and_bad_counts():
    with pytest.raises(ValueError):
        parse_dataset(dataset(scoring_policy="other"))
    with pytest.raises(ValueError):
        parse_dataset(dataset(row_count=2))


MESSAGE_FIELDS = dict(platform_domain="edu.example", network_id="test", subnet_id=999,
                      miner_hotkey="5FHotkeyA", miner_coldkey="5FColdkey", tutor_account_id="tutor-1",
                      code="ABCD-EFGH", issued_at=datetime(2026, 10, 15, 9, 0, tzinfo=UTC),
                      expires_at=datetime(2026, 10, 15, 10, 0, tzinfo=UTC))


def test_authorization_message_lists_every_field_in_order():
    message = authorization_message(**MESSAGE_FIELDS)
    keys = [line.split(": ", 1)[0] for line in message.splitlines()]
    assert keys == ["purpose", "platform_domain", "network_id", "subnet_id", "miner_hotkey",
                    "miner_coldkey", "tutor_account_id", "code", "issued_at", "expires_at",
                    "authorization_version"]
    assert "purpose: authorize_tutor_affiliation" in message
    assert "expires_at: 2026-10-15T10:00:00Z" in message


def test_authorization_message_rejects_line_breaks_and_naive_times():
    with pytest.raises(ValueError):
        authorization_message(**{**MESSAGE_FIELDS, "platform_domain": "edu.example\npurpose: transfer"})
    with pytest.raises(ValueError):
        authorization_message(**{**MESSAGE_FIELDS, "issued_at": datetime(2026, 10, 15, 9, 0)})
