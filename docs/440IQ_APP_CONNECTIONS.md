# Saved login and connection feedback

November 2, 2026, America/Chicago. The PC service remembers the application key
and secret after a successful cloud connection. The browser receives only
connection status, storage status, timestamps and mower choices.

## Storage and reconnect

`app/private/credentials/cloud-login.dpapi` contains a versioned JSON envelope
with Windows current-user DPAPI ciphertext. Both credentials and the preferred
mower ID are inside the ciphertext. Temporary-file replacement avoids partial
credential files. The path is excluded from Git; no credential value is stored
in SQLite, browser storage or API responses. There is no plaintext fallback.

On service startup, one background reconnect attempt loads the saved login.
The UI can read `connecting` while cloud I/O runs. A failed reconnect remains
visible until the user retries. Continuous observation recording stays off.
Environment credentials remain a fallback when there is no saved login.

DPAPI binds this login to the current Windows user. Copying the file to a
different Windows account or PC is not a supported migration. Enter credentials
again there. The encryption API is documented by
[Microsoft](https://learn.microsoft.com/en-us/windows/win32/seccrypto/example-c-program-using-cryptprotectdata).

Disconnect ends the cloud session, stops recording and attempts token revocation.
It keeps the saved login. Forget saved login disconnects and deletes that file;
it retains map and observation data. Failure to save is shown without claiming
that the login was remembered. A failed replacement login preserves the last
working client, workspace and saved credentials.

## User feedback

The Connect button shows Connecting while the request is pending, then Connected
after success. The Current connection card changes color and shows the selected
mower, account connection state, last connection time and saved-login status.
Failures appear as an explicit alert. Mower online/offline status is shown
separately from the account connection. The secret input clears after success.

## Verification

- Native Windows encryption round trip and encrypted-file reopen passed.
- Fake-cloud checks passed for save/reconnect, failed replacement login,
  responsive connecting status and forget semantics.
- An isolated browser check passed for explicit failure, success, changed
  Current connection, cleared input, no retry and phone viewport layout.
- The owner saved the actual login. The local service was stopped and restarted;
  it reconnected with `source=saved`, `active=true`, `saved_credentials=true`,
  without another entry. Recording remained off. No mower command was sent.

Run the browser check from `app/` with installed Chrome:

```powershell
node scripts/run-browser-check.mjs scripts/connection-browser-smoke.js
```

The runner opens an isolated headless browser. It uses synthetic responses for
failure tests and never submits guessed credentials to Husqvarna.
