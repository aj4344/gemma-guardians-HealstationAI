"""OPS-01: the container files keep the properties the deployment's security depends on.

There is no container runtime in CI for these tests, so they read the files; an end-to-end build, health check and
read-only-filesystem run is on the release checklist."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[1]
DOCKERFILE = (ROOT / "Dockerfile").read_text()
IGNORE = (ROOT / ".dockerignore").read_text().splitlines()


def _compose(name="docker-compose.yml"):
    return yaml.safe_load((ROOT / name).read_text())


def _instructions(stage=None):
    """Dockerfile instructions without comments, line continuations joined; optionally only one build stage."""
    text = re.sub(r"\\\n", " ", DOCKERFILE)
    lines = [line.strip() for line in text.splitlines() if line.strip() and not line.strip().startswith("#")]
    if stage is None:
        return lines
    keep, inside = [], False
    for line in lines:
        if line.upper().startswith("FROM "):
            inside = line.lower().endswith(f" as {stage}")
        if inside:
            keep.append(line)
    return keep


# ── the image ────────────────────────────────────────────────────────────────
def test_the_service_runs_as_an_unprivileged_user_and_never_switches_back_to_root():
    runtime = _instructions("runtime")
    users = [line for line in runtime if line.upper().startswith("USER ")]
    assert users, "the runtime stage must set a USER"
    assert users[-1].split()[1] in {"${APP_UID}", "10001"} and "root" not in users[-1]
    assert not any(re.match(r"USER\s+(root|0)\b", line, re.I) for line in runtime)
    assert any("useradd" in line and "/usr/sbin/nologin" in line for line in runtime)  # no login shell


def test_the_healthcheck_follows_api_port():
    """Changing API_PORT must not make a working container look unhealthy."""
    line = next(row for row in _instructions("runtime") if row.startswith("HEALTHCHECK"))
    assert "API_PORT" in line and "'8001'" in line  # reads the variable, falls back to the default


def test_it_has_a_healthcheck_on_the_liveness_endpoint():
    runtime = " ".join(_instructions("runtime"))
    assert "HEALTHCHECK" in runtime and "/api/v2/health/live" in runtime


def test_it_installs_the_ocr_languages_and_offline_speech_the_product_needs():
    installs = " ".join(line for line in _instructions("runtime") if "apt-get install" in line)
    for package in ("tesseract-ocr-eng", "tesseract-ocr-hin", "tesseract-ocr-mar", "espeak-ng"):
        assert package in installs, package
    assert "--no-install-recommends" in installs
    assert "rm -rf /var/lib/apt/lists" in " ".join(_instructions("runtime"))


def test_python_packages_come_from_the_hash_pinned_lock_and_nothing_else():
    packages = " ".join(_instructions("packages"))
    assert "--require-hashes" in packages and "requirements.lock" in packages
    pip_installs = [line for line in _instructions() if "pip install" in line]
    assert pip_installs and all("--require-hashes" in line for line in pip_installs)
    assert not re.search(r"pip install\s+(?!.*-r\b)[a-z]", " ".join(pip_installs))  # no ad-hoc packages


def test_the_image_is_built_in_stages_so_node_and_build_tools_stay_out_of_it():
    froms = [line for line in _instructions() if line.upper().startswith("FROM ")]
    assert len(froms) >= 3 and "node" in froms[0].lower() and "slim" in froms[-1].lower()
    runtime = " ".join(_instructions("runtime"))
    assert "npm" not in runtime and "build-essential" not in runtime and "gcc" not in runtime


def test_nothing_secret_or_patient_related_is_copied_in_or_set_as_a_default():
    runtime = _instructions("runtime")
    copies = [line for line in runtime if line.upper().startswith(("COPY", "ADD"))]
    assert not any(re.search(r"\.env\b|secrets|\.key|\.hsbak|\bdata\b|audio_outputs", line) for line in copies)
    assert not any(line.upper().startswith("ADD ") for line in runtime)  # ADD would fetch URLs and unpack archives
    environment = " ".join(line for line in runtime if line.upper().startswith("ENV"))
    assert "HEALSTATION_KEK" not in environment and "PASSWORD" not in environment.upper()


def test_the_image_pins_where_data_and_models_live_so_a_read_only_root_works():
    environment = " ".join(line for line in _instructions("runtime") if line.upper().startswith("ENV"))
    assert "DATA_DIR=/data" in environment and "HF_HOME=/models/hf" in environment
    assert "PYTHONDONTWRITEBYTECODE=1" in environment  # a read-only root cannot hold .pyc files
    assert any(line.startswith("ENTRYPOINT") and "tini" in line for line in _instructions("runtime"))


def test_the_build_context_leaves_out_keys_data_backups_and_environment_files():
    for pattern in (".env", ".env.*", "secrets", "*.key", "*.pem", "*.hsbak", "*.hse", "data", "audio_outputs", ".git"):
        assert pattern in IGNORE, pattern
    assert "!.env.example" in IGNORE  # the documented example is allowed; it holds no secret


# ── compose ──────────────────────────────────────────────────────────────────
def test_the_app_is_published_on_the_hosts_loopback_address_only_and_the_model_server_not_at_all():
    services = _compose()["services"]
    assert services["api"]["ports"] == ["127.0.0.1:8001:8001"]
    assert "ports" not in services["ollama"] and "expose" not in services["ollama"]


def test_the_api_container_is_locked_down():
    api = _compose()["services"]["api"]
    assert api["read_only"] is True
    assert api["cap_drop"] == ["ALL"] and "no-new-privileges:true" in api["security_opt"]
    assert not api.get("privileged") and "cap_add" not in api and "network_mode" not in api
    assert api.get("pids_limit") and api.get("mem_limit")
    assert any(entry.startswith("/tmp:") and "mode=0700" in entry for entry in api["tmpfs"])  # private scratch space


def test_the_key_is_a_secret_file_outside_the_data_volume_and_never_an_environment_value():
    compose = _compose()
    api = compose["services"]["api"]
    assert api["environment"]["KEK_FILE"] == "/run/secrets/healstation_kek"
    assert "healstation_kek" in api["secrets"]
    assert compose["secrets"]["healstation_kek"]["file"] == "./secrets/kek.key"
    assert "HEALSTATION_KEK" not in api["environment"]
    assert api["environment"]["KEK_AUTO_CREATE"] == "false"  # a missing key must stop the server, not create a new one
    assert not any(str(volume).startswith("./secrets") for volume in api["volumes"])


def test_the_data_and_model_volumes_exist_and_the_service_waits_for_the_model_server():
    compose = _compose()
    api = compose["services"]["api"]
    assert "data:/data" in api["volumes"] and "models:/models" in api["volumes"]
    assert {"data", "models", "ollama"} <= set(compose["volumes"])
    assert api["depends_on"]["ollama"]["condition"] == "service_healthy"


def test_the_stack_works_offline_after_the_first_pull():
    api = _compose()["services"]["api"]
    assert api["environment"]["LOCAL_STT_LOCAL_FILES_ONLY"] == "true"
    assert api["environment"]["OLLAMA_BASE_URL"] == "http://ollama:11434"


def test_no_secret_value_appears_in_any_compose_file():
    for name in ("docker-compose.yml", "docker-compose.hub.yml"):
        text = (ROOT / name).read_text()
        assert not re.search(
            r"(password|passwd|secret|token|api_key)\s*[:=]\s*['\"]?[A-Za-z0-9+/=_-]{12,}", text, re.I
        ), name


# ── the hub overlay ──────────────────────────────────────────────────────────
def test_the_hub_overlay_puts_tls_in_front_and_trusts_only_the_proxy():
    overlay = _compose("docker-compose.hub.yml")
    caddy, api = overlay["services"]["caddy"], overlay["services"]["api"]
    assert caddy["ports"] == ["443:443"]  # the only thing on the clinic network
    assert "ports" not in api  # the overlay adds no way in to the API
    address = caddy["networks"]["default"]["ipv4_address"]
    assert api["environment"]["TRUSTED_PROXY_IPS"] == address  # X-Forwarded-* is believed from this one address only
    assert api["environment"]["DEPLOYMENT_MODE"] == "hub"
    subnet = overlay["networks"]["default"]["ipam"]["config"][0]["subnet"]
    assert address.rsplit(".", 1)[0] == subnet.rsplit(".", 2)[0] + "." + subnet.split(".")[2]  # inside the subnet
    assert caddy["cap_drop"] == ["ALL"] and caddy["cap_add"] == ["NET_BIND_SERVICE"]


def test_the_hub_overlay_mounts_the_same_proxy_configuration_the_tests_for_it_check():
    caddy = _compose("docker-compose.hub.yml")["services"]["caddy"]
    assert "./deploy/caddy/Caddyfile:/etc/caddy/Caddyfile:ro" in caddy["volumes"]
    assert caddy["environment"]["HEALSTATION_UPSTREAM"] == "api:8001"
    assert (ROOT / "deploy" / "caddy" / "Caddyfile").is_file()


# ── the contents the Dockerfile copies must exist ────────────────────────────
@pytest.mark.parametrize(
    "path",
    [
        "api.py",
        "config.py",
        "check_offline_ready.py",
        "download_stt_model.py",
        "healstation",
        "emergency_triage",
        "frontend/package.json",
        "frontend/package-lock.json",
        "requirements.lock",
        "pyproject.toml",
    ],
)
def test_every_file_the_dockerfile_copies_is_in_the_repository(path):
    assert (ROOT / path).exists(), path
    assert any(path.split("/")[0] in line for line in _instructions() if line.startswith("COPY")), path


# ── CI ────────────────────────────────────────────────────────────────────────
def _ci():
    return yaml.safe_load((ROOT / ".github" / "workflows" / "ci.yml").read_text())


def _steps_text(job: str) -> str:
    return "\n".join(str(step.get("run", "")) + str(step.get("name", "")) for step in _ci()["jobs"][job]["steps"])


def test_ci_builds_and_starts_the_image_the_way_compose_does():
    text = _steps_text("container")
    for needle in (
        "docker build",
        "--read-only",
        "--cap-drop ALL",
        "no-new-privileges",
        "healthy",
        "tesseract --list-langs",
        "hin",
        "mar",
        "espeak-ng",
        "/proc/1/comm",
        "docker compose config",
        "docker-compose.hub.yml",
    ):
        assert needle in text, needle


def test_ci_scans_for_static_findings_and_makes_a_bill_of_materials():
    text = _steps_text("security")
    assert "bandit" in text and "-ll" in text
    assert "cyclonedx-py requirements requirements.lock" in text
    uploads = [step for step in _ci()["jobs"]["security"]["steps"] if "upload-artifact" in str(step.get("uses", ""))]
    assert uploads and uploads[0]["with"]["path"] == "sbom.json"
