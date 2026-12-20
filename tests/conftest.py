import pytest
import requests

from healstation.speech import response_audio


@pytest.fixture(autouse=True)
def isolate_api(monkeypatch, tmp_path):
    """Keep tests hermetic: no files in the real audio directory and no calls
    to an Ollama server that may be running on the developer's machine.
    Tests that exercise these paths override the patches themselves."""
    monkeypatch.setattr(response_audio, "AUDIO_OUTPUT_DIR", tmp_path / "audio_outputs")

    def _no_network(*args, **kwargs):
        raise requests.ConnectionError("network disabled in tests")

    monkeypatch.setattr(requests, "post", _no_network)

    # Assessments consult the model's availability first (RES-07). Tests stub the model itself, so treat it as
    # up; the degraded-mode tests set their own state.
    from healstation.jobs import assessment

    monkeypatch.setattr(assessment, "_model_state", lambda: "ready")


@pytest.fixture
def runtime(tmp_path):
    """An isolated v2 runtime: temporary data directory, throwaway key."""
    import api
    from healstation.runtime import Runtime
    from healstation.settings import Settings
    from healstation.store.crypto import new_key

    settings = Settings(data_dir=tmp_path / "data", kek_use_keyring=False, kek_auto_create=False)
    rt = Runtime(settings, kek=new_key())
    rt.start()
    api.app.state.runtime = rt
    yield rt
    rt.stop()
    api.app.state.runtime = None


@pytest.fixture
def client(runtime):
    from fastapi.testclient import TestClient

    import api

    return TestClient(api.app)


@pytest.fixture
def on_runtime(tmp_path):
    """Like ``runtime``, with the imaging assist switched on (IMGX-08)."""
    import api
    from healstation.runtime import Runtime
    from healstation.settings import Settings
    from healstation.store.crypto import new_key

    settings = Settings(
        data_dir=tmp_path / "data", kek_use_keyring=False, kek_auto_create=False, enable_imaging_assist=True
    )
    rt = Runtime(settings, kek=new_key())
    rt.start()
    api.app.state.runtime = rt
    yield rt
    rt.stop()
    api.app.state.runtime = None


@pytest.fixture
def on_client(on_runtime):
    from fastapi.testclient import TestClient

    import api

    return TestClient(api.app)


class Clock:
    """A settable clock for tests that need time to pass (session expiry, lockout)."""

    def __init__(self):
        from datetime import datetime

        self.now = datetime(2026, 6, 1, 9, 0, 0)

    def __call__(self):
        return self.now

    def advance(self, **kwargs):
        from datetime import timedelta

        self.now += timedelta(**kwargs)


PASSWORD = "correct horse battery"


@pytest.fixture
def hub_clock():
    return Clock()


@pytest.fixture
def hub(tmp_path, hub_clock):
    """A Mode B runtime: accounts, sessions and the access policy are in force."""
    from argon2 import PasswordHasher

    import api
    from healstation.runtime import Runtime
    from healstation.settings import Settings
    from healstation.store.crypto import new_key

    settings = Settings(deployment_mode="hub", data_dir=tmp_path / "hub", kek_use_keyring=False, kek_auto_create=False)
    # The cheapest Argon2id setting: tests create many accounts, and the algorithm is the same.
    rt = Runtime(
        settings,
        kek=new_key(),
        clock=hub_clock,
        password_hasher=PasswordHasher(time_cost=1, memory_cost=8, parallelism=1),
    )
    rt.start()
    api.app.state.runtime = rt
    yield rt
    rt.stop()
    api.app.state.runtime = None


@pytest.fixture
def signin(hub):
    """signin(username, role, facility) → a client signed in as a new account (own cookie jar, CSRF header set)."""
    from fastapi.testclient import TestClient

    import api

    def _signin(username, role="health_worker", facility="phc-1", password=PASSWORD):
        if not any(u.username == username for u in hub.auth.list_users()):
            hub.auth.create_user(username, password, role, facility)
        client = TestClient(api.app, base_url="https://testserver")
        reply = client.post("/api/v2/auth/login", json={"username": username, "password": password})
        assert reply.status_code == 200, reply.text
        client.headers["X-CSRF-Token"] = reply.json()["csrf_token"]
        return client

    return _signin


@pytest.fixture
def anon(hub):
    from fastapi.testclient import TestClient

    import api

    return TestClient(api.app, base_url="https://testserver")
