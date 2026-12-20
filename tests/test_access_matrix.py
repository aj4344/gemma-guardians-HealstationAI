"""IAM-03: every endpoint, every role. The expected answer comes from the access level the policy
table declares, so a new endpoint without a rule, or a rule that is not enforced, fails here."""

import re

import pytest
from fastapi.testclient import TestClient

import api
from healstation.security import policy
from tests.conftest import PASSWORD
from tests.helpers import record_consent

AUTH_CODES = {"UNAUTHORIZED", "FORBIDDEN", "CSRF_FAILED"}
DOC_ROUTES = [("GET", "/docs"), ("GET", "/redoc"), ("GET", "/openapi.json"), ("GET", "/docs/oauth2-redirect")]


def _routes():
    """Every method and path the application serves under /api, plus its API documentation."""
    spec = api.app.openapi()
    found = [(m.upper(), path) for path, ops in spec["paths"].items() for m in ops]
    assert not [
        1
        for route in api.app.routes
        if getattr(route, "include_in_schema", True) is False and getattr(route, "path", "").startswith("/api")
    ], "a hidden /api route has no place in the matrix"
    # Signing out ends the caller's own session, so it is probed last.
    ordered = sorted(found, key=lambda r: (r[1].endswith('/auth/logout'), r[1], r[0]))
    return ordered[:-1] + DOC_ROUTES + ordered[-1:]


ROUTES = _routes()


@pytest.fixture
def world(hub, signin):
    """w1 (worker) owns case C; w2 is another worker at the same facility; mo1 is the facility's medical
    officer; mo2 belongs to another facility; plus an admin and an anonymous caller."""
    people = {
        "w1": signin("worker1", "health_worker", "phc-1"),
        "w2": signin("worker2", "health_worker", "phc-1"),
        "mo1": signin("officer1", "medical_officer", "phc-1"),
        "mo2": signin("officer2", "medical_officer", "phc-2"),
        "admin": signin("boss", "admin", None),
        "anon": TestClient(api.app, base_url="https://testserver"),
    }
    case = people["w1"].post("/api/v2/cases", json={"language": "en"}).json()["case_id"]
    record_consent(people["w1"], case)
    started = people["w1"].post(f"/api/v2/cases/{case}/assess", json={"symptoms_confirmed": "mild cough for two days"})
    job = started.json()["job_id"]
    hub.queue.wait(job)
    victim = next(u.id for u in hub.auth.list_users() if u.username == "worker2")
    return {"people": people, "case": case, "job": job, "user": victim}


OWNS = {"w1": True, "w2": False, "mo1": True, "mo2": False}
ROLE = {
    "w1": "health_worker",
    "w2": "health_worker",
    "mo1": "medical_officer",
    "mo2": "medical_officer",
    "admin": "admin",
}


def _expected(access, who):
    """(status, code) the policy table promises, or None when the request should reach the handler."""
    if access == policy.PUBLIC:
        return None
    if who == "anon":
        return 401, "UNAUTHORIZED"
    role = ROLE[who]
    clinical = role in {"health_worker", "medical_officer"}
    if access == policy.SESSION:
        return None
    if access in (policy.CLINICAL, policy.CASE, policy.JOB):
        if not clinical:
            return 403, "FORBIDDEN"
        if access != policy.CLINICAL and not OWNS[who]:
            return 404, "NOT_FOUND"
        return None
    if access == policy.OVERSIGHT:
        return None if role in {"medical_officer", "admin"} else (403, "FORBIDDEN")
    if access == policy.REVIEW:
        return None if role == "medical_officer" else (403, "FORBIDDEN")  # an admin does not read symptom text
    if access in (policy.ADMIN, policy.METRICS):  # a test client is not a local scraper, so metrics = admin
        return None if role == "admin" else (403, "FORBIDDEN")
    raise AssertionError(access)


def _concrete(template, world, case=None):
    values = {
        "case_id": case or world["case"],
        "job_id": world["job"],
        "attachment_id": "b" * 32,
        "assessment_id": "c" * 32,
        "report_id": "d" * 32,
        "series_id": "series1",
        "n": "1",
        "user_id": world["user"],
        "filename": "voice.mp3",
    }
    return re.sub(r"\{(\w+)\}", lambda m: values[m.group(1)], template)


def test_every_route_has_a_rule():
    def sample(path):
        return re.sub(r"\{n\}", "1", re.sub(r"\{(?!n\})\w+\}", "a" * 32, path))

    unlisted = [(m, p) for m, p in ROUTES if policy.match(m, sample(p)) is None]
    assert unlisted == [], f"add these to healstation/security/policy.py: {unlisted}"


def test_every_rule_names_a_real_access_level():
    assert {rule.access for rule in policy.RULES} <= set(policy.ACCESS_LEVELS)


@pytest.mark.parametrize("who", ["anon", "w1", "w2", "mo1", "mo2", "admin"])
def test_each_role_gets_exactly_what_the_policy_says(hub, world, who):
    client = world["people"][who]
    for method, template in ROUTES:
        probe = _concrete(template, world)
        rule, _ = policy.match(method, probe)
        # A route that erases something is run on a case of its own so the other probes are unaffected.
        case = None
        if method == "DELETE" and "{case_id}" in template and "attachments" not in template:
            case = world["people"]["w1"].post("/api/v2/cases", json={}).json()["case_id"]
            probe = _concrete(template, world, case)
        reply = client.request(method, probe, json={} if method in {"POST", "PATCH"} else None)
        expected = _expected(rule.access, who)
        label = f"{who} {method} {template} [{rule.access}]"
        if expected is not None:
            assert (reply.status_code, reply.json()["error"]["code"]) == expected, label
        else:
            body = reply.json() if reply.headers.get("content-type", "").startswith("application/json") else {}
            error = body.get("error") if isinstance(body, dict) else None
            code = error.get("code") if isinstance(error, dict) else None
            assert code not in AUTH_CODES, label
            assert reply.status_code != 401, label


def test_a_case_that_is_not_yours_looks_like_a_case_that_does_not_exist(hub, world):
    real = world["case"]
    missing = "f" * 32
    for who in ("w2", "mo2"):
        client = world["people"][who]
        for template in ("/api/v2/cases/{c}", "/api/v2/cases/{c}/assessments", "/api/v2/cases/{c}/assist"):
            theirs = client.get(template.format(c=real))
            nothing = client.get(template.format(c=missing))
            assert theirs.status_code == nothing.status_code == 404
            assert theirs.json()["error"] == nothing.json()["error"]


def test_a_foreign_job_is_not_found(world):
    for who in ("w2", "mo2"):
        reply = world["people"][who].get(f"/api/v2/jobs/{world['job']}")
        assert reply.status_code == 404
    assert world["people"]["w1"].get(f"/api/v2/jobs/{world['job']}").status_code == 200
    assert world["people"]["mo1"].get(f"/api/v2/jobs/{world['job']}").status_code == 200


def test_a_medical_officer_sees_the_facilitys_cases_and_a_worker_only_their_own(world):
    assert world["people"]["mo1"].get(f"/api/v2/cases/{world['case']}").status_code == 200
    assert world["people"]["w1"].get(f"/api/v2/cases/{world['case']}").status_code == 200
    assert world["people"]["w2"].get(f"/api/v2/cases/{world['case']}").status_code == 404


def test_an_admin_cannot_read_clinical_content_in_any_way(world):
    admin = world["people"]["admin"]
    for template in (
        "/api/v2/cases/{c}",
        "/api/v2/cases/{c}/assessments",
        "/api/v2/cases/{c}/imaging",
        "/api/v2/jobs/{j}",
    ):
        assert admin.get(template.format(c=world["case"], j=world["job"])).status_code == 403
    assert admin.post("/api/v2/cases", json={}).status_code == 403
    assert admin.delete(f"/api/v2/cases/{world['case']}").status_code == 403
    # ...and the audit log, which an admin may read, holds no clinical text.
    assert "cough" not in str(admin.get("/api/v2/admin/audit").json())


def test_unlisted_endpoints_are_closed_not_missing(world):
    for path in ("/api/v2/nothing-here", "/api/v3/cases", "/api/secret"):
        assert world["people"]["anon"].get(path).status_code == 401
        assert world["people"]["w1"].get(path).status_code == 403
    assert world["people"]["w1"].put("/api/v2/cases", json={}).status_code == 403  # a method nobody listed
    # A dot-segment smuggled in with percent-encoding is not a way past the table.
    assert world["people"]["anon"].get("/api/v2/cases/%2e%2e/health/live").status_code == 401


def test_the_web_app_itself_loads_without_signing_in(world):
    assert world["people"]["anon"].get("/").status_code == 200


def test_quality_figures_are_not_for_health_workers(world):
    assert world["people"]["w1"].get("/api/v2/quality/fairness").status_code == 403
    assert world["people"]["mo1"].get("/api/v2/quality/fairness").status_code == 200
    assert world["people"]["admin"].get("/api/v2/quality/fairness").status_code == 200


def test_original_triage_response_withholds_server_wide_fairness_figures_from_workers(world, monkeypatch):
    from tests.test_fairness_metrics import _stub_consultation_dependencies

    _stub_consultation_dependencies(monkeypatch)
    body = {"patient_text": "mild cough", "language": "en", "age": 30, "gender": "female"}
    worker = world["people"]["w1"].post("/api/get-doctor-response", json=body)
    officer = world["people"]["mo1"].post("/api/get-doctor-response", json=body)
    assert worker.status_code == officer.status_code == 200
    assert worker.json()["fairness_metrics"] is None and officer.json()["fairness_metrics"] is not None
    assert world["people"]["admin"].post("/api/get-doctor-response", json=body).status_code == 403


def test_one_persons_retry_key_never_replays_anothers_response(world):
    key = {"Idempotency-Key": "retry-key-0001"}
    first = world["people"]["w1"].post("/api/v2/cases", json={"language": "hi"}, headers=key)
    second = world["people"]["mo2"].post("/api/v2/cases", json={"language": "hi"}, headers=key)
    assert first.status_code == second.status_code == 201
    assert first.json()["case_id"] != second.json()["case_id"]
    again = world["people"]["w1"].post("/api/v2/cases", json={"language": "hi"}, headers=key)
    assert again.headers.get("idempotent-replay") == "true" and again.json()["case_id"] == first.json()["case_id"]


def test_new_cases_record_who_made_them(hub, world):
    case = hub.cases.get(world["case"])
    w1 = next(u for u in hub.auth.list_users() if u.username == "worker1")
    assert case.created_by == w1.id and case.facility_id == "phc-1"


def test_sessions_cannot_be_used_against_the_wrong_origin_via_cookie_alone(world):
    """A cross-site form post carries the cookie but not the header: it must fail."""
    victim = world["people"]["w1"]
    forged = TestClient(api.app, base_url="https://testserver")
    forged.cookies.set("hs_session", victim.cookies.get("hs_session"))
    reply = forged.post("/api/v2/cases", json={})
    assert reply.status_code == 403 and reply.json()["error"]["code"] == "CSRF_FAILED"


def test_denied_attempts_are_audited_and_unsigned_ones_are_not(hub, world):
    before = len(hub.audit.entries(limit=500))
    world["people"]["anon"].get(f"/api/v2/cases/{world['case']}")
    world["people"]["anon"].get("/api/v2/nothing")
    assert len(hub.audit.entries(limit=500)) == before  # strangers cannot fill the log
    world["people"]["w2"].get(f"/api/v2/cases/{world['case']}")
    world["people"]["admin"].get(f"/api/v2/cases/{world['case']}")
    newest = hub.audit.entries(limit=2)
    assert [(e["action"], e["outcome"], e["object_ref"]) for e in newest] == [
        ("case.view", "denied", f"case:{world['case']}")
    ] * 2
    assert hub.audit.verify().ok


def test_case_actions_are_audited_with_who_and_what(hub, world):
    entries = {(e["action"], e["actor"]): e for e in hub.audit.entries(limit=500)}
    w1 = next(u for u in hub.auth.list_users() if u.username == "worker1")
    created = entries[("case.create", w1.id)]
    assert created["object_ref"] == f"case:{world['case']}" and created["role"] == "health_worker"
    assert ("case.assess", w1.id) in entries
    world["people"]["w1"].delete(f"/api/v2/cases/{world['case']}")
    assert hub.audit.entries(limit=1)[0]["action"] == "case.erase"
    assert "mild cough" not in str(hub.audit.entries(limit=500))


def test_password_login_is_the_only_way_to_a_session(hub, anon):
    assert PASSWORD  # the fixture password is never accepted for an unknown account
    assert anon.post("/api/v2/auth/login", json={"username": "ghost", "password": PASSWORD}).status_code == 401
