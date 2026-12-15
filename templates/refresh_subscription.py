#!/usr/bin/env python3
"""Generic refresh skeleton: signed catalog fetch -> YAML -> WebDAV upload.

Replace placeholders and adapt endpoint names / credential fields to the target app.
Secrets are read at runtime and never written into the generated repository.
"""
import base64
import json
import os
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
API_HELPER = HOME / ".local/bin/signed-api-client"
CREDENTIALS_PATH = HOME / ".config/target-app/credentials.json"
CATALOG_CACHE = HOME / ".cache/target-app/catalog.json"
OUTPUT_YAML = HOME / ".config/target-app/subscription.yaml"
REMOTE_NAME = "subscription.yaml"

# Placeholders: replace with the real keychain service/account names.
KEYCHAIN_SERVICE = "app.<redacted>.session"
TOKEN_ACCOUNT = "token"
DEVICE_ACCOUNT = "device-id"


def security_value(account: str) -> str:
    try:
        return subprocess.check_output(
            ["security", "find-generic-password", "-s", KEYCHAIN_SERVICE, "-a", account, "-w"],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return ""


def api_call(token: str, device_id: str, method: str, path: str, query: str = "", body: str = "", retries: int = 3) -> str:
    env = os.environ.copy()
    env["API_TOKEN"] = token
    env["DEVICE_ID"] = device_id
    for attempt in range(retries):
        proc = subprocess.run([str(API_HELPER), method, path, query, body], env=env, capture_output=True, text=True)
        if proc.returncode == 0:
            return proc.stdout
        err = (proc.stderr or "").strip()
        if "HTTP 429" in err and attempt + 1 < retries:
            time.sleep(5)
            continue
        raise RuntimeError(f"API {method} {path} failed: {err[:300]}")
    raise RuntimeError(f"API {method} {path} failed after retries")


def fetch_catalog(token: str, device_id: str) -> dict:
    raw = api_call(token, device_id, "GET", "v2/servers/envelope")
    envelope = json.loads(json.loads(raw)["data"]["envelope"])
    catalog = json.loads(base64.b64decode(envelope["payload"]))
    CATALOG_CACHE.parent.mkdir(parents=True, exist_ok=True)
    CATALOG_CACHE.write_text(json.dumps(catalog, indent=1))
    return catalog


def load_catalog(token: str, device_id: str) -> dict:
    try:
        return fetch_catalog(token, device_id)
    except Exception as exc:
        if CATALOG_CACHE.exists():
            print(f"catalog fetch failed ({str(exc)[:120]}); using cache", file=sys.stderr)
            return json.loads(CATALOG_CACHE.read_text())
        raise


def build_yaml(catalog: dict, creds: dict) -> tuple[str, int]:
    locations = [
        loc for loc in catalog.get("locations", [])
        if any(p in loc.get("available_protocols", []) for p in ("vless_reality", "vless", "vless_grpc"))
    ]
    proxies = []
    for loc in locations:
        targets = loc.get("probe_targets") or []
        if not targets:
            continue
        target = targets[0]
        name = "Node-" + loc["location_id"].replace(":", "-")
        proxies.append({
            "name": name,
            "server": target["ip"],
            "port": int(target["port"]),
            "loc": loc,
        })

    lines = [
        "mixed-port: 7890",
        "allow-lan: false",
        "mode: rule",
        "log-level: warning",
        "proxies:",
    ]
    for proxy in proxies:
        lines += [
            f'  - name: {json.dumps(proxy["name"])}',
            "    type: vless",
            f'    server: {proxy["server"]}',
            f'    port: {proxy["port"]}',
            f'    uuid: {creds["uuid"]}',
            f'    network: {creds.get("network", "tcp")}',
            "    tls: true",
            "    udp: true",
            f'    flow: {creds.get("flow", "xtls-rprx-vision")}',
            f'    servername: {creds["serverName"]}',
            f'    client-fingerprint: {creds.get("fingerprint", "random")}',
            "    reality-opts:",
            f'      public-key: {creds["publicKey"]}',
            f'      short-id: {creds["shortId"]}',
        ]
    names = [p["name"] for p in proxies]
    lines += [
        "proxy-groups:",
        '  - name: "Select"',
        "    type: select",
        "    proxies:",
        '      - "Auto"',
        "      - DIRECT",
        '  - name: "Auto"',
        "    type: url-test",
        "    url: https://www.gstatic.com/generate_204",
        "    interval: 600",
        "    tolerance: 50",
        "    proxies:",
    ]
    lines += [f"      - {json.dumps(n)}" for n in names]
    lines += [
        "rules:",
        "  - GEOSITE,private,DIRECT",
        "  - GEOIP,private,DIRECT,no-resolve",
        "  - GEOIP,LAN,DIRECT,no-resolve",
        "  - GEOSITE,cn,DIRECT",
        "  - GEOIP,CN,DIRECT,no-resolve",
        "  - MATCH,Select",
    ]
    return "\n".join(lines) + "\n", len(proxies)


def main() -> None:
    token = security_value(TOKEN_ACCOUNT)
    if not token:
        raise SystemExit("token missing from keychain")
    device_id = security_value(DEVICE_ACCOUNT)
    catalog = load_catalog(token, device_id)
    creds = json.loads(CREDENTIALS_PATH.read_text())
    yaml_text, count = build_yaml(catalog, creds)
    OUTPUT_YAML.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT_YAML.write_text(yaml_text)
    print(f"generated {count} nodes -> {OUTPUT_YAML}")


if __name__ == "__main__":
    main()
