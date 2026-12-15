# macOS App Signed API Extraction Notes

A sanitized field guide for extracting configuration data from a macOS desktop app that:
- signs its HTTP requests,
- keeps its networking core in an embedded framework,
- stores session material in the login keychain,
- and renders the final configuration only in memory.

All target names, personal paths, credentials, subscription URLs, and node secrets have been removed. Values are shown as `<placeholders>`.

## Contents

- `docs/field-notes.md` — the full methodology and the pitfalls that cost the most time.
- `templates/api_client.swift` — generic skeleton for reusing pure signing helpers from an embedded framework without touching the keychain.
- `templates/refresh_subscription.py` — generic refresh/publish skeleton.

## Short version

1. Check whether the final config is on disk or only produced in memory.
2. Inspect the embedded framework for request-signing symbols.
3. Prefer calling **pure** canonicalization/HMAC helpers instead of reproducing key derivation.
4. Never call keychain-reading classes from a standalone CLI; read secrets explicitly or inject them via environment variables.
5. Capture the real canonical string with a debugger at the private signing implementation if the public helper disagrees.
6. Respect strict per-endpoint quotas: fetch one config to learn shared credentials, then derive the rest from the catalog if the pattern is confirmed.
7. Cache the catalog so refreshes keep working when the API is rate-limited or blocked.
