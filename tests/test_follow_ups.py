"""CASE-04: a worker sets the day to see the patient again and later records how it went. The date stays inside the
record's life, each person sees only their own follow-ups, and the outcome reaches the quality figures without any
link back to the patient."""

from datetime import date, timedelta

import pytest
from sqlalchemy import inspect, select

from healstation.store import retention
from healstation.store.followups import AGE_BANDS, MIN_CELL, OUTCOMES, age_band, final_urgency
from healstation.store.models import Case, OutcomeStat
from healstation.triage import fast_path
from tests.helpers import record_consent

SENTINEL = "zebra-striped rash on my left elbow"


def _case(client, *, age=34, sex="female", area="Kalwa ward"):
    created = client.post("/api/v2/cases", json={"language": "en", "age": age, "sex": sex, "area": area}).json()
    record_consent(client, created["case_id"])
    return created["case_id"]


def _assess(rt, case_id, text="crushing chest pain with sweating"):
    return rt.assessments.create(case_id, fast_path.evaluate(text, "en", {}), "digest")


def _put_follow_up(client, case_id, day):
    return client.put(f"/api/v2/cases/{case_id}/follow-up", json={"follow_up_on": day.isoformat() if day else None})


def _outcome(client, case_id, outcome):
    return client.put(f"/api/v2/cases/{case_id}/outcome", json={"outcome": outcome})


def _list(client):
    return client.get("/api/v2/follow-ups").json()


# ── setting the day ──────────────────────────────────────────────────────────────────────────────


def test_a_follow_up_day_can_be_set_read_back_and_cleared(client, runtime):
    case = _case(client)
    today = runtime.follow_ups.today()
    reply = _put_follow_up(client, case, today + timedelta(days=3))
    assert reply.status_code == 200
    body = reply.json()
    assert body["follow_up_on"] == (today + timedelta(days=3)).isoformat() and body["outcome"] is None
    assert body["earliest"] == today.isoformat()
    assert client.get(f"/api/v2/cases/{case}").json()["follow_up_on"] == body["follow_up_on"]
    assert _put_follow_up(client, case, None).json()["follow_up_on"] is None
    assert _list(client)["items"] == []


def test_the_day_must_fall_between_today_and_the_day_the_record_is_deleted(client, runtime):
    case = _case(client)
    state = _put_follow_up(client, case, runtime.follow_ups.today()).json()  # today is allowed
    last = date.fromisoformat(state["latest"])
    assert _put_follow_up(client, case, last).status_code == 200  # so is the last day
    for bad in (runtime.follow_ups.today() - timedelta(days=1), last + timedelta(days=1)):
        reply = _put_follow_up(client, case, bad)
        assert reply.status_code == 422 and reply.json()["error"]["code"] == "FOLLOW_UP_DATE_INVALID"
    hindi = client.put(
        f"/api/v2/cases/{case}/follow-up",
        json={"follow_up_on": (last + timedelta(days=1)).isoformat()},
        headers={"Accept-Language": "hi"},
    ).json()
    assert "फ़ॉलो-अप" in hindi["error"]["message_localized"]
    assert client.get(f"/api/v2/cases/{case}").json()["follow_up_on"] == last.isoformat()  # unchanged


def test_the_window_is_the_retention_period(client, runtime):
    case = _case(client)
    state = _put_follow_up(client, case, None).json()
    span = (date.fromisoformat(state["latest"]) - date.fromisoformat(state["earliest"])).days
    assert span in (runtime.settings.case_retention_days, runtime.settings.case_retention_days - 1)


def test_a_malformed_day_or_outcome_is_refused(client):
    case = _case(client)
    assert client.put(f"/api/v2/cases/{case}/follow-up", json={"follow_up_on": "next week"}).status_code == 422
    assert _outcome(client, case, "recovered").status_code == 422
    assert client.put("/api/v2/cases/" + "0" * 32 + "/follow-up", json={"follow_up_on": None}).status_code == 404


# ── the list ─────────────────────────────────────────────────────────────────────────────────────


def test_the_list_is_soonest_first_overdue_flagged_and_holds_only_what_finds_the_person(hub, hub_clock, signin):
    worker = signin("worker1", "health_worker", "phc-1")
    first, second, third = (
        _case(worker, age=age, area=area) for age, area in ((30, "Ward A"), (6, "Ward B"), (70, ""))
    )
    today = hub.follow_ups.today()
    _assess(hub, first)
    _assess(hub, first, "mild itch on the arm")
    for case, days in ((first, 5), (second, 1), (third, 3)):
        assert _put_follow_up(worker, case, today + timedelta(days=days)).status_code == 200
    items = _list(worker)["items"]
    assert [i["case_id"] for i in items] == [second, third, first]
    assert [i["overdue"] for i in items] == [False, False, False]
    by_id = {i["case_id"]: i for i in items}
    assert by_id[first]["urgency"] == "high"  # the highest any assessment gave (INV-2)
    assert by_id[second]["urgency"] is None  # nobody rated this patient: never "low" (INV-3)
    assert set(items[0]) == {
        "case_id", "pseudonym", "age", "sex", "area", "urgency", "follow_up_on", "overdue", "expires_at",
    }  # fmt: skip
    assert by_id[first]["area"] == "Ward A" and by_id[first]["age"] == 30
    hub_clock.advance(days=2)
    worker = signin("worker1", "health_worker", "phc-1")  # a day later the earlier sign-in has expired
    items = _list(worker)["items"]
    assert [(i["case_id"], i["overdue"]) for i in items] == [(second, True), (third, False), (first, False)]


def test_nothing_the_patient_said_is_in_the_list(hub, signin):
    worker = signin("worker1", "health_worker", "phc-1")
    case = _case(worker)
    _assess(hub, case, SENTINEL + " crushing chest pain")
    _put_follow_up(worker, case, hub.follow_ups.today())
    assert "zebra" not in worker.get("/api/v2/follow-ups").text and "elbow" not in worker.get("/api/v2/follow-ups").text


def test_each_person_sees_only_the_follow_ups_they_may_open(hub, signin):
    w1 = signin("worker1", "health_worker", "phc-1")
    w2 = signin("worker2", "health_worker", "phc-1")
    mo_here = signin("officer1", "medical_officer", "phc-1")
    mo_there = signin("officer2", "medical_officer", "phc-2")
    admin = signin("boss", "admin", None)
    mine, theirs = _case(w1), _case(w2)
    for case, client in ((mine, w1), (theirs, w2)):
        _put_follow_up(client, case, hub.follow_ups.today())
    ids = lambda client: {i["case_id"] for i in _list(client)["items"]}  # noqa: E731
    assert ids(w1) == {mine} and ids(w2) == {theirs}
    assert ids(mo_here) == {mine, theirs}  # the facility's cases
    assert ids(mo_there) == set()
    assert admin.get("/api/v2/follow-ups").status_code == 403  # an admin cannot read clinical content
    # …and cannot set or record on someone else's case either.
    assert _put_follow_up(w2, mine, hub.follow_ups.today()).status_code == 404
    assert _outcome(w2, mine, "treated").status_code == 404


# ── the outcome ──────────────────────────────────────────────────────────────────────────────────


def test_recording_an_outcome_takes_the_case_off_the_due_list(client, runtime):
    case = _case(client)
    _assess(runtime, case)
    _put_follow_up(client, case, runtime.follow_ups.today())
    reply = _outcome(client, case, "admitted")
    assert reply.status_code == 200 and reply.json()["outcome"] == "admitted" and reply.json()["outcome_at"]
    assert _list(client)["items"] == []
    assert client.get(f"/api/v2/cases/{case}").json()["outcome"] == "admitted"
    assert set(OUTCOMES) == {"admitted", "treated", "referred_on", "died", "unknown"}


def test_a_correction_updates_the_same_figure_row_instead_of_adding_one(client, runtime):
    case = _case(client)
    _assess(runtime, case)
    _outcome(client, case, "admitted")
    _outcome(client, case, "treated")
    with runtime.db.session() as session:
        rows = session.scalars(select(OutcomeStat)).all()
    assert [(r.outcome, r.urgency) for r in rows] == [("treated", "high")]


def test_an_unrated_patient_is_recorded_as_unrated_never_low(client, runtime):
    case = _case(client)
    _outcome(client, case, "unknown")
    quiet = _case(client)
    runtime.assessments.create(quiet, fast_path.evaluate("a mild itch on the arm since yesterday", "en", {}), "d")
    _outcome(client, quiet, "treated")
    with runtime.db.session() as session:
        assert sorted(session.scalars(select(OutcomeStat.urgency)).all()) == ["unrated", "unrated"]


def test_the_figure_row_holds_no_identifier_and_survives_erasure_unlinked(client, runtime):
    case = _case(client, age=61, sex="male", area="Kalwa ward")
    pseudonym = client.get(f"/api/v2/cases/{case}").json()["pseudonym"]
    _assess(runtime, case)
    _outcome(client, case, "died")
    columns = {c["name"] for c in inspect(runtime.db.engine).get_columns("outcome_stats")}
    assert columns == {"id", "recorded_on", "week", "urgency", "outcome", "age_band", "sex", "language"}
    with runtime.db.session() as session:
        row = session.scalars(select(OutcomeStat)).one()
        assert (row.age_band, row.sex, row.urgency, row.outcome) == ("60+", "male", "high", "died")
        assert row.week.startswith(str(runtime.follow_ups.today().year)) or "-W" in row.week
        assert session.get(Case, case).outcome_stat_id == row.id
    assert client.delete(f"/api/v2/cases/{case}").status_code == 204
    with runtime.db.session() as session:
        assert session.scalars(select(OutcomeStat)).one().outcome == "died"  # the figure remains…
        erased = session.get(Case, case)
        # …but nothing on the tombstone points to it, or says what happened.
        assert (erased.outcome_stat_id, erased.outcome, erased.outcome_at, erased.follow_up_on) == (None,) * 4
        stored = " ".join(str(v) for v in session.execute(select(OutcomeStat)).one())
    assert pseudonym not in stored and case not in stored and "Kalwa" not in stored


def test_erasing_a_case_removes_it_from_the_due_list(client, runtime):
    case = _case(client)
    _put_follow_up(client, case, runtime.follow_ups.today())
    assert len(_list(client)["items"]) == 1
    client.delete(f"/api/v2/cases/{case}")
    assert _list(client)["items"] == []


def test_the_audit_log_says_what_was_done_but_not_what_the_outcome_was(hub, signin):
    worker = signin("worker1", "health_worker", "phc-1")
    case = _case(worker)
    _put_follow_up(worker, case, hub.follow_ups.today())
    _outcome(worker, case, "died")
    entries = [e for e in hub.audit.entries(limit=100) if e["action"] in {"followup.set", "outcome.record"}]
    assert {e["action"] for e in entries} == {"followup.set", "outcome.record"}
    assert all(e["object_ref"] == f"case:{case}" for e in entries)
    assert "died" not in str(entries)


# ── the quality figures ──────────────────────────────────────────────────────────────────────────


def test_age_bands_cover_every_age_and_hide_the_exact_one():
    assert [age_band(a) for a in (None, 0, 4, 5, 14, 15, 44, 45, 59, 60, 99)] == [
        "unknown", "0-4", "0-4", "5-14", "5-14", "15-44", "15-44", "45-59", "45-59", "60+", "60+",
    ]  # fmt: skip
    assert set(AGE_BANDS) >= {age_band(a) for a in range(0, 131)}


def test_the_final_urgency_is_the_highest_and_none_when_nobody_rated():
    assert final_urgency(["low", "high", "medium", None]) == "high"
    assert final_urgency([None, None]) is None and final_urgency([]) is None


def test_small_groups_are_hidden_in_the_quality_figures(hub, signin):
    mo = signin("officer1", "medical_officer", "phc-1")
    worker = signin("worker1", "health_worker", "phc-1")
    for _ in range(MIN_CELL):
        case = _case(worker)
        _assess(hub, case)
        _outcome(worker, case, "admitted")
    for outcome in ("died", "treated"):  # one person each: must not show
        case = _case(worker)
        _assess(hub, case)
        _outcome(worker, case, outcome)
    body = mo.get("/api/v2/quality/outcomes").json()
    assert body["min_group_size"] == MIN_CELL
    high = body["outcomes_by_urgency"]["high"]
    assert high["admitted"] == MIN_CELL
    assert high["died"] is None and high["treated"] is None
    assert "total" not in high  # a total would give a hidden group away by subtraction
    assert body["outcomes_by_urgency"]["low"]["admitted"] is None


def test_waiting_and_overdue_counts_are_hidden_below_the_minimum(hub, hub_clock, signin):
    mo = signin("officer1", "medical_officer", "phc-1")
    worker = signin("worker1", "health_worker", "phc-1")
    for _ in range(MIN_CELL):
        _put_follow_up(worker, _case(worker), hub.follow_ups.today())
    assert mo.get("/api/v2/quality/outcomes").json()["waiting_for_outcome"] == MIN_CELL
    assert mo.get("/api/v2/quality/outcomes").json()["overdue"] is None
    hub_clock.advance(days=1)
    mo = signin("officer1", "medical_officer", "phc-1")
    assert mo.get("/api/v2/quality/outcomes").json()["overdue"] == MIN_CELL


def test_only_oversight_roles_see_the_outcome_figures(hub, signin):
    assert signin("worker1", "health_worker", "phc-1").get("/api/v2/quality/outcomes").status_code == 403
    assert signin("officer1", "medical_officer", "phc-1").get("/api/v2/quality/outcomes").status_code == 200
    assert signin("boss", "admin", None).get("/api/v2/quality/outcomes").status_code == 200


def test_the_sweeper_deletes_figure_rows_after_their_retention(hub, hub_clock, signin):
    worker = signin("worker1", "health_worker", "phc-1")
    _outcome(worker, _case(worker), "treated")
    keep = hub.settings.outcome_stats_retention_days
    hub_clock.advance(days=keep - 1)
    assert retention.Sweeper(hub).sweep()["outcomes_pruned"] == 0
    hub_clock.advance(days=2)
    assert retention.Sweeper(hub).sweep()["outcomes_pruned"] == 1
    with hub.db.session() as session:
        assert session.scalars(select(OutcomeStat)).all() == []


def test_the_expiry_sweep_still_erases_a_case_that_has_a_follow_up(hub, hub_clock, signin):
    worker = signin("worker1", "health_worker", "phc-1")
    case = _case(worker)
    _put_follow_up(worker, case, hub.follow_ups.today() + timedelta(days=2))
    hub_clock.advance(days=hub.settings.case_retention_days + 1)
    assert retention.Sweeper(hub).sweep()["cases_erased"] == 1
    assert _list(signin("worker1", "health_worker", "phc-1"))["items"] == []


@pytest.mark.parametrize("language", ["hi", "mr"])
def test_the_date_error_is_in_the_workers_language(client, runtime, language):
    case = _case(client)
    reply = client.put(
        f"/api/v2/cases/{case}/follow-up",
        json={"follow_up_on": (runtime.follow_ups.today() - timedelta(days=2)).isoformat()},
        headers={"Accept-Language": language},
    )
    assert reply.status_code == 422
    assert any("\u0900" <= ch <= "\u097f" for ch in reply.json()["error"]["message_localized"])
