# Release 1.0 checklist (PRD Appendix F)

Tick a box only when the check was done on the **release build**, by a person who can say what they saw. "Built" is not
"verified". The last column says where the item stands on the development branch today; **no box is ticked by the
developers on behalf of people or machines they did not have.** `v1.0.0` is not tagged until every box is ticked.

| # | Item | How to check | State today |
|---|---|---|---|
| 1 | [ ] Phases 0–6 exit criteria met; `docs/releases/phase-*.md` present | read each note's "Exit criteria" | Notes 0–6 exist. Phase 2's gate (QA-03) and Phase 5's accessibility/performance on devices are **not** met: see rows 2 and 8 |
| 2 | [ ] **QA-03 gate passed on the release build**; report attached | `python scripts/eval_triage.py` against live Ollama with the reviewed vignette set (≥ 300 cases, ≥ 100 per language, two clinicians' sign-off each) | **Not evaluable.** 69 unreviewed seed vignettes, no live model was available. Rules-only regression run: sensitivity(HIGH) 100 %, under-triage 0 %. That is not the gate |
| 3 | [ ] Hostile-file corpus, PHI sentinels, load and offline suites green | `python -m pytest`; `python scripts/load_test.py`; Playwright e2e in a network-isolated container | Corpus, sentinels, load script and e2e pass in the build container. A network-isolated container run was not done |
| 4 | [ ] **External security review**: no open high/critical findings | engage a reviewer for the upload parsers, the sandbox, auth, sessions, the TLS proxy and the key handling | **Not done** |
| 5 | [ ] `pip-audit`, `npm audit`, `semgrep`, `gitleaks` clean; **SBOM** generated | CI jobs (`.github/workflows/ci.yml`); the SBOM is the `sbom` artifact of the *Dependency and secret scanning* job | CI now defines `pip-audit`, `gitleaks`, `npm audit`, `bandit` (medium+; lows in `security-notes.md` SN-3) and the SBOM. **`semgrep` and `mypy` are not in CI.** **GitHub Actions has never run on this branch** (no pull request was opened, and CI starts only on a pull request or a push to `main`), so none of these jobs, nor the new container job, has been seen to pass there |
| 6 | [ ] Intended-use statement and regulatory note **signed** (QA-07); consent text **approved by counsel** (PRIV-05) | [INTENDED_USE.md](INTENDED_USE.md) sign-off table; counsel's written approval of the notice in en/hi/mr | **Draft only.** Nobody has signed |
| 7 | [ ] Clinical content reviewed and versioned: first aid, critical labs, image flags, notices, Hindi/Marathi wording | each content file's `reviewed_by` and `reviewed_on` set by a named clinician | **All unreviewed** (`reviewed_by: null`) |
| 8 | [ ] Install verified on reference hardware: **Mode A** (Windows + Linux) and **Mode B** (2 tablets over TLS) | [install.md](install.md), [docker.md](docker.md), [mode-b.md](mode-b.md); run `check_offline_ready.py`; record time-to-interactive on a mid-range Android tablet and the benchmark in `docs/benchmarks.md` | Linux script run for real in a sandbox without apt/models/systemd; Docker image built and run without the apt layer; **Windows script never run; no reference hardware; no tablet** |
| 9 | [ ] Backup and restore drill done (Mode B) | `healstation.cli backup`, then `verify-backup` and `restore` on another machine ([operations.md](operations.md)) | Drill passes in tests; **not done on a real drive or second machine** |
| 10 | [ ] README, `.env.example`, OpenAPI and user guide (en/hi/mr) updated | `tests/test_config_docs.py`; read the guide | README, `.env.example`, `docs/api.md` current. **No user guide in Hindi or Marathi** |

## Also before real patients

* [ ] Pin `OLLAMA_IMAGE` (Docker) to a tested tag or digest; it defaults to `latest`.
* [ ] Pull `gemma4:e2b` (or the chosen model) and record its digest; every assessment stores the digest it ran with.
* [ ] Raise `LOCAL_GEMMA_NUM_CTX` (default 1024 leaves no room for report text; about 4096 is suggested) and re-run the gate.
* [ ] Import a real facility list (`scripts/import_facilities.py`) and set `FACILITIES_FILE`; the shipped list is an unchecked prototype.
* [ ] Decide whether to keep `ENABLE_IMAGING_ASSIST` off. It stays off until QA-05 (≥ 200 labelled studies per finding) is signed.
* [ ] Tell patients the truth about backups: an erased case's key remains in backups until they expire (counsel to word it).
* [ ] Store a sealed copy of the key off the device. Losing it loses the data; a different key is refused at start-up.

## Commands

```bash
python -m pytest -q                                     # backend (about 6 minutes)
ruff check . && ruff format --check .
cd frontend && npm ci && npm run lint && npm run build && npm test && npx playwright test --trace off
pip-audit -r requirements.lock && (cd frontend && npm audit --omit=dev)
cyclonedx-py requirements requirements.lock --of JSON -o sbom.json      # pip install cyclonedx-bom (CI uploads it)
python scripts/eval_triage.py                           # needs Ollama and the model (the real gate)
python check_offline_ready.py                           # on each device, with the network off
```
