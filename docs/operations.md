# Operating HealStation AI

How to see what a running installation is doing without ever seeing a patient. Backups, the container and the
installers are added below as they are described (PRD §6.12).

## Logs (INV-4, PRIV-04)

`LOG_FORMAT=json` writes one JSON object per line to standard error, for a log shipper; `text` (default) is for a
person at a terminal. Either way every record is redacted when it is *created*, so no handler can see a patient's
words (`healstation/security/logs.py`). A record carries the time, level, logger, the request id (`req-…` for
requests, `job-…` for background jobs), a short message and only these named fields: `event`, `kind`, `purpose`,
`stage`, `status`, `reason_code`, `error_type`, `job_type`, `attempts`, `size_bytes`, `duration_ms`, `queue_depth`,
`kek_source`, `mode`, `method`, `route`, `status_code` and a few counters. A field must be a short token or a number;
free text is dropped. A finished job logs its type, outcome, reason code and `duration_ms`; a refused upload logs its
kind and reason code.

The reverse proxy keeps **no access log** and the API's own access log has its query string removed: URLs carry case
and job identifiers.

## Metrics (OPS-05)

`GET /api/v2/metrics` — Prometheus text format, no client library needed to read it.

| Series | Kind | Labels | Use |
|---|---|---|---|
| `healstation_ready` | gauge | `status` = `ok`, `degraded`, `unavailable` (one is 1) | Alert when not `ok` |
| `healstation_model_state` | gauge | `state` = `ready`, `offline`, `model_missing`, `disabled` | The AI model is up; the safety rules answer regardless |
| `healstation_queue_depth`, `healstation_queue_limit` | gauge | — | Back-pressure (RES-03); alert when depth stays near the limit |
| `healstation_queue_full_total` | counter | `job_type` | Work refused with HTTP 429 |
| `healstation_jobs_finished_total` | counter | `job_type`, `status` = `SUCCEEDED`, `FAILED`, `TIMED_OUT`, `CANCELLED` | Failure and timeout rates |
| `healstation_job_duration_seconds` | histogram | `job_type` | How long reports, scans, recordings and assessments take on this machine |
| `healstation_fast_path_seconds` | histogram | — | The emergency rules' own time (PRD RES-01: p95 under 0.3 s) |
| `healstation_upload_rejections_total` | counter | `kind` = `audio`, `image`, `pdf`, `dicom`, `other`; `reason_code` | Which refusals users hit (`UNSUPPORTED_TYPE`, `FILE_TOO_LARGE`, `STORAGE_FULL`, …) |
| `healstation_http_requests_total` | counter | `method`, `status_class` | Error rates; **no path** |
| `healstation_storage_remaining_bytes`, `healstation_disk_free_bytes` | gauge | — | Quota and disk (RES-05); alert before `STORAGE_FULL` |
| `healstation_process_resident_memory_bytes` | gauge | — | The API process against its 1.5 GB budget (Linux only) |
| `healstation_uptime_seconds`, `healstation_build_info{version}` | gauge | `version` | What is running, since when |

**No label can be free text.** Every label of every series has a closed list of values in
`healstation/observability/metrics.py`; a value outside the list is counted under `other`. There are no case, user,
job or file identifiers and no paths in any series. `tests/test_metrics.py` runs a sentinel sentence through
assessment, uploads and an unknown URL and checks that none of it, and none of the identifiers, appears.

**What is deliberately not measured:** the urgency of assessments, and anything per case or per user. An administrator
may read these metrics but, by design (IAM-03), may not read clinical content, and a "HIGH assessments" counter
scraped every few seconds in a one-worker clinic would say when a patient was an emergency.

### Who may read them

* **Single device (Mode A):** anyone at the device, like the rest of the API.
* **Hub (Mode B):** an administrator's session, or a connection made directly on the machine. A scraper on the hub
  itself therefore needs no account: point it at the API's own address (`http://127.0.0.1:8001/api/v2/metrics`), **not**
  at the proxy. The reverse proxy adds `X-Forwarded-*` to everything it passes on, which is how a tablet's request
  through it is told apart from a local one; through the proxy only an administrator gets in. To scrape from another
  machine, run the scraper's agent on the hub, or sign in as an administrator.

Example Prometheus job on the hub itself:

```yaml
scrape_configs:
  - job_name: healstation
    metrics_path: /api/v2/metrics
    static_configs:
      - targets: ["127.0.0.1:8001"]
```

Starting points for alerts: `healstation_ready{status!="ok"} == 1` for 5 minutes; `rate(healstation_jobs_finished_total{status=~"FAILED|TIMED_OUT"}[15m]) > 0`;
`healstation_disk_free_bytes < 5e9`; `healstation_process_resident_memory_bytes > 1.5e9`;
`histogram_quantile(0.95, rate(healstation_fast_path_seconds_bucket[5m])) > 0.3`.
