# PHC hub (Mode B) — operating notes

One machine at a Primary Health Centre serves several tablets on the local network. This page covers accounts
and the audit log; TLS and device enrolment are added with the proxy (IAM-06).

## First start

1. Set `DEPLOYMENT_MODE=hub`. The key-encryption key must already exist (`HEALSTATION_KEK` or `KEK_FILE`);
   a hub does not create one on its own (`KEK_AUTO_CREATE=false`).
2. Create the first administrator on the machine itself:

   ```bash
   python -m healstation.cli create-admin --username phc.admin
   ```

   There is no default account and no sign-up page. The CLI is the only way to create the first admin.
3. Sign in as that admin and create accounts with `POST /api/v2/admin/users`, or from the CLI:
   `python -m healstation.cli create-user --username asha.sunita --role health_worker --facility phc-kothur`.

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
