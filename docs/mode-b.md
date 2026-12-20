# PHC hub (Mode B) — operating notes

One machine at a Primary Health Centre serves several tablets on the local network. This page covers accounts,
the audit log, TLS and putting the clinic's certificate on the tablets.

## First start

1. Set `DEPLOYMENT_MODE=hub`. The key-encryption key must already exist (`HEALSTATION_KEK` or `KEK_FILE`);
   a hub does not create one on its own (`KEK_AUTO_CREATE=false`).
2. Create the first administrator on the machine itself:

   ```bash
   python -m healstation.cli create-admin --username phc.admin
   ```

   There is no default account and no sign-up page. The CLI is the only way to create the first admin.
3. Check the configuration: `python -m healstation.cli check-config`. The server runs the same checks at start-up and
   refuses to start on a problem (listening on the network without the TLS proxy, a wildcard `CORS_ALLOW_ORIGINS`, a
   hub without any administrator, a storage quota too small for a scan, sign-in settings that cannot work).
4. Sign in as that admin and create accounts with `POST /api/v2/admin/users`, or from the CLI:
   `python -m healstation.cli create-user --username asha.sunita --role health_worker --facility phc-kothur`.
5. Set up **backups and a sealed copy of the key** before the first patient: [operations.md](operations.md). A hub
   without them warns at start-up.

## TLS: the proxy in front of the API (IAM-06)

Tablets must never talk to the API in plain text. The API therefore stays on `127.0.0.1` and
[Caddy](https://caddyserver.com) listens on the clinic network, terminates TLS and passes requests on. The
server refuses to start on any other address unless `BEHIND_TLS_PROXY=true` (the API is reachable only through
the proxy, for example inside a container) or `ALLOW_INSECURE_LAN=true` (development only).

1. Install Caddy 2.8 or later from the project's releases (check the published checksum) or your package manager.
2. Settings for the API: `DEPLOYMENT_MODE=hub`, `BEHIND_TLS_PROXY=true`, `TRUSTED_PROXY_IPS=127.0.0.1`. The proxy's
   `X-Forwarded-*` headers are believed only from `TRUSTED_PROXY_IPS`; the session cookie is `Secure` on a hub.
3. Start the proxy with the repository's configuration:

   ```bash
   HEALSTATION_HOSTNAME=healstation.local caddy run --config deploy/caddy/Caddyfile
   ```

   `HEALSTATION_HOSTNAME` is what tablets type. It must resolve on the clinic network: an entry on the clinic router,
   or the hub's fixed IP address (`192.168.1.10`) used as the name, which needs no DNS at all. The Caddyfile says what
   else can be set (`HEALSTATION_UPSTREAM`, `HEALSTATION_BIND`). It never contacts a public certificate authority,
   keeps no access log (URLs carry case and job identifiers) and lets Server-Sent Events through unbuffered.
4. Open ports 443 (and 80, which only redirects to 443) to the clinic network and nothing else. Port 8001 stays
   closed to everyone but the proxy.

### Enrolling a tablet

The proxy signs its certificate with its own certificate authority. Each tablet must trust that authority once,
or the browser will warn on every visit.

1. Copy the authority's public certificate to the tablet: `pki/authorities/local/root.crt` inside Caddy's data
   directory (`~/.local/share/caddy` on Linux, `%AppData%\Caddy` on Windows). **Never copy `root.key`.**
2. Install it as a CA certificate: Android: Settings → Security → Encryption & credentials → Install a certificate
   → CA certificate. Windows: import into "Trusted Root Certification Authorities". iPad: install the profile, then
   Settings → General → About → Certificate Trust Settings → enable it.
3. Browse to `https://<hostname>` and sign in.

Trusting a certificate authority lets whoever holds its key impersonate **any** website to that tablet. Use tablets
that are for HealStation, keep `root.key` on the hub (mode 0600, included in no backup that leaves the clinic), and
if the hub or a tablet is lost, remove the certificate from the tablets and rebuild the authority.

### What has and has not been tested

Tested with Caddy 2.8.4 on Linux against this repository: TLS with the local authority, HTTP→HTTPS redirect, the
HSTS header, a `Secure` session cookie after sign-in, a full case flow and Server-Sent Events through the proxy, and
the server's refusal to start without an administrator. **Not tested:** Windows, name resolution on a real clinic
network, enrolling Android or iPad devices, two tablets at once. Do that before relying on it.

## Virus scan of uploads (ING-08)

A hub takes files from many people, so it should check them. Install ClamAV and its daemon on the hub (the
package is usually called `clamav-daemon`), keep its signatures updated, and set `ENABLE_MALWARE_SCAN=true`. Every
upload is streamed to the daemon (`CLAMD_HOST`/`CLAMD_PORT`, or `CLAMD_SOCKET`) after its type is checked and
before it is read: an infected file is rejected as `MALWARE_DETECTED` and nothing of it is kept.

- The daemon must be on the hub itself. The server refuses to start if `CLAMD_HOST` is another computer: scanning
  must not send a patient's file anywhere.
- If the daemon cannot answer (not running, timed out, or it refuses a stream longer than its `StreamMaxLength`) the
  file is **not accepted** (`MALWARE_SCAN_FAILED`, retryable). `MALWARE_SCAN_FAIL_OPEN=true` accepts such files
  unscanned; keep it off.
- `clamd` refuses streams longer than `StreamMaxLength` (25 MB by default). A CT study can be 300 MB: raise
  `StreamMaxLength` and `MaxFileSize` in `clamd.conf` to match `MAX_DICOM_UPLOAD_MB`, or scans will be refused.
- `/api/v2/health/ready` reports `malware_scanner` and turns `degraded` when the daemon does not answer.
- **Tested here only against a stand-in that speaks the INSTREAM protocol** (this environment cannot download
  ClamAV's signatures). Before relying on it, upload the EICAR test file to a hub with a real daemon and see it refused.

## Roles

| Role | Can | Cannot |
|---|---|---|
| `health_worker` | create cases and open the ones they created | see other workers' cases, quality figures, accounts |
| `medical_officer` | open every case of their facility; see de-identified quality figures | manage accounts |
| `admin` | manage accounts, read the audit log and quality figures | read any clinical content |

`facility_id` ties a medical officer to their facility's cases: a case belongs to the facility of the
account that created it. A medical officer without a `facility_id` sees only their own cases.

## Accounts

- Usernames are 3–64 characters (`a-z`, `0-9`, `.`, `_`, `-`); no name, phone number or e-mail is stored.
- Passwords: at least `PASSWORD_MIN_LENGTH` (10) characters, not containing the username. Stored as Argon2id.
- Forgotten password: `python -m healstation.cli reset-password --username <name>` (ends their sessions).
- Locked out after five wrong passwords: wait `LOGIN_LOCKOUT_MINUTES`, or `python -m healstation.cli unlock --username <name>`.
  Anyone can lock an account by guessing wrong on purpose; on a clinic LAN that is the accepted trade-off.
- The last active admin cannot be disabled or demoted.

## Audit log

`python -m healstation.cli audit-tail` prints the newest entries; `python -m healstation.cli audit-verify`
checks the hash chain and exits 2 when it is broken. The chain proves nothing was changed or removed from the
middle; it cannot show that the newest entries were removed. After each check write down `head` and `checked`
(for example in the clinic's register): a later check that shows fewer entries, or a different entry at that
position, is evidence of tampering. The log has no expiry in 1.0 and is not erased with a case, so that the
record that a case was erased survives it. It holds no clinical content.

## Single devices (Mode A): the optional PIN

Not part of a hub, but the same machinery: `python -m healstation.cli set-pin` on a shared laptop or tablet
makes the app lock itself after `DEVICE_LOCK_IDLE_MINUTES` and ask for a PIN. It keeps casual users away from
a case left on screen. It is not encryption (case data is protected by the key-encryption key; use the
operating system's disk encryption to protect the device itself).

If the PIN state cannot be read (the database is unreadable), the device stays locked: the last known answer
stands, and a device that has not yet read it is treated as locked. A storage fault is never an open door.

## What the web app does

- **Signed out (hub) or locked (PIN):** only the sign-in or lock screen is shown, with a "Call 108" link, which
  needs no account. Nothing about a patient is requested before sign-in.
- **Session ends in the middle of a visit** (idle timeout, sign-out from another tablet, an administrator
  disabling the account): the patient leaves the screen, the visit data held in memory is cleared and the
  sign-in screen takes over. Nothing is stored in the browser (PRIV-07). On a PIN lock the visit is *kept* on
  screen behind the lock and returns after unlocking, because the lock only hides it.
- **Administrators** see a notice, not patient records (IAM-03). Accounts are managed with the command line.
- The CSRF token is kept in memory only and sent as `X-CSRF-Token` on every request that changes something.

The Playwright suite covers these flows against throw-away servers (`scripts/e2e_server.py` seeds the accounts
and the PIN used by `frontend/e2e/auth.spec.js`).
