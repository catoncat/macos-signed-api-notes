# Field Notes

## 1. Find where the real config lives

Check these in order:
- app bundle resources,
- daemon logs and IPC sockets,
- preference plists,
- keychain items,
- strings and symbols in the main app and embedded frameworks.

If the app embeds a networking core and contains messages like `missing configuration`, the rendered config is likely only in memory or returned by an API. Look for signed/encrypted endpoint names in the binary.

## 2. Reusing the app's signing helpers

When the app is a Swift/ObjC binary with an embedded framework, exported Swift symbols can be called with `dlopen` + `dlsym` from a small helper.

Useful pattern:
- `canonicalRequest(...) -> String`
- `hmacHex(canonical:) -> String?`

The HMAC key may be derived inside an embedded Rust/C library. Do not try to recover it by brute force; call the exported pure helper instead.

### Calling convention notes
- Swift `String` is two machine words. For long strings the first word is count/flags and the second is a pointer to storage whose UTF-8 bytes start at offset `+0x20`.
- Swift methods pass `self` in the `swiftself` register, not as the first normal argument. For async methods, use the async function pointer record (symbol suffix `Tu`) rather than a raw code address.
- Throwing/Optional returns need exact ABI matching; test with a known vector before trusting the output.

## 3. The canonical string that actually mattered

In the case studied, the real request signature was over **7 lines joined by `\n`**:

```text
<METHOD>
/api/<PATH>
<CANONICAL_QUERY>
<UNIX_SECONDS>
<UNIQUE_NUMERIC_NONCE>
<DEVICE_ID>
<BODY_SHA256_HEX_OR_EMPTY>
```

Key details:
- The path included the **`/api/` prefix** in the canonical string, even though the base URL already ended in `/api/`.
- Query parameters were sorted and percent-encoded.
- For GET requests the body hash field was an **empty string**, so the canonical string ended with a trailing newline.
- For POST requests the body hash was the lowercase SHA-256 hex of the request body.
- A random UUID nonce was rejected; a numeric nonce worked. A millisecond timestamp worked as a unique numeric nonce.
- The request headers included timestamp, nonce, device id, signature, app version, and gzip acceptance.

### How to verify
If a public `canonicalRequest` helper produces a different result from the live app, set a debugger breakpoint on the **private HMAC implementation**, not the exported thunk, and dump the string argument from memory. In one case the exported helper omitted the prefix and body-hash behavior was different from the inlined request builder.

## 4. Debugging pitfalls

- **Hardened runtime**: debugger attach/instrumentation may fail with early end-of-stream or permission errors. Spawning a copy or using a debugger on a locally built helper is often easier than attaching to the shipped app.
- **Certificate pinning**: if you call the app's own URLSession code from a standalone binary, the main bundle's Info.plist may lack the pinning keys. The request can fail with a cancellation error. Either embed the required Info.plist keys into the helper or bypass the app's networking code and sign requests yourself.
- **Keychain prompts**: loading the app's store/API classes in a CLI can trigger repeated password dialogs. Read keychain items with the system `security` CLI or inject tokens via environment variables; keep the helper limited to pure functions.
- **Quotas**: per-config endpoints may allow only ~10 requests before a multi-minute cooldown. Catalog endpoints usually have higher limits but still reject bursts. Serialize requests, back off on 429, and cache results.
- **Stale IDs**: old cached preference data may contain legacy IDs. Always use the current catalog's representative node ID, not IDs from stale plists.

## 5. Endpoint shape observed (generic)

- Catalog endpoint: returns an envelope object whose payload is base64 JSON. The payload may be plain JSON, not encrypted.
- Catalog entries contained: location id, country, available protocols, representative node id, and probe targets (address + port).
- Per-node config endpoint: `GET /api/v1/servers/<representative_id>/config?protocol=<internal_name>`
  - Use the internal protocol name (for example `vless`), not the UI mode label (`vless_reality`).
- The per-node response contained a full Xray-style JSON config with outbounds, stream settings, and Reality parameters.
- `POST /api/v2/connect/resolve` returned primary/fallback configs but shared the same strict config quota.

## 6. Shared-credential pattern

After fetching 9 real per-node configs across different countries, all of them shared:
- the same UUID,
- the same Reality public key and short id,
- the same server name and flow,
- the same TLS fingerprint setting.

Only address and port differed, and the address/port matched `probe_targets[0]` for each catalog location in all 9 samples. That allowed generating all supported locations from one config fetch plus the catalog.

Always verify a few samples (including different port classes) before relying on this pattern.

## 7. Refresh architecture

1. Read the bearer token from the keychain via the `security` CLI (or environment variable).
2. Fetch the catalog with the signed helper.
3. Fetch one config to refresh shared credentials. If rate-limited, keep the saved credentials.
4. Rebuild the subscription YAML from cached catalog + credentials.
5. Validate YAML with a parser.
6. Upload via WebDAV/object storage to a stable URL.
7. Schedule with launchd (`StartInterval`) and write logs.

Keep a cached catalog on disk so the pipeline still regenerates a usable subscription when the API is temporarily blocked.

## 8. Checklist for a new target

- [ ] Locate embedded framework and networking daemon.
- [ ] List exported signing/verification symbols.
- [ ] Identify token, device id, and nonce sources.
- [ ] Capture one real canonical string via debugger or proxy.
- [ ] Confirm body-hash and path-prefix rules.
- [ ] Test one signed request.
- [ ] Find catalog endpoint and decode payload.
- [ ] Fetch one config; inspect shared credential pattern.
- [ ] Generate subscription; validate YAML.
- [ ] Add caching, backoff, and scheduler.
- [ ] Remove all secrets before sharing notes or scripts.
