#!/usr/bin/env python3
"""Publish catalog.json to CloudKit for Dew Tracker 1.1+, then send update alerts through Apple Push.

Run by .github/workflows/publish-cloudkit.yml whenever catalog.json changes on main.
App versions 0.x keep reading catalog.json from this repo; 1.1 and later read it from CloudKit.

Usage:
  python3 scripts/publish_cloudkit.py --previous OLD.json [--send-alerts] [--dry-run]

Environment (GitHub Actions secrets and variables):
  CLOUDKIT_ENVIRONMENTS  "development", "production" or both, space-separated
  CLOUDKIT_KEY_ID        server-to-server key ID from CloudKit Console
  CLOUDKIT_PRODUCTION_KEY_ID  optional: key ID of the same public key registered in the
                         Production environment, if the console gives it a different ID
  CLOUDKIT_PRIVATE_KEY   that key's private key (PEM, EC prime256v1)
  APNS_KEY_ID            Apple Push key ID from the developer account (Keys)
  APNS_PRIVATE_KEY       that key's .p8 file contents
  APNS_TEAM_ID           D3235769G5

What it writes (names must match CloudKitNames in the app's CatalogService.swift):
  CatalogLatest/latest   schemaVersion, version, generated, count, json (whole catalog text)
What it reads:
  AlertDevice records    token, tier ("summary" or "offer"), apns ("sandbox" or "production"), price
"""
import argparse, base64, datetime, hashlib, json, os, sys, time
from pathlib import Path

import httpx
import jwt
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec

CONTAINER = "iCloud.com.oldgaffersoftware.drinktracker"
BUNDLE_ID = "com.oldgaffersoftware.drinktracker"
CLOUDKIT_HOST = "https://api.apple-cloudkit.com"
APNS_HOSTS = {"production": "https://api.push.apple.com", "sandbox": "https://api.sandbox.push.apple.com"}
MAX_SUMMARY = 170
TITLE = "Flavour list updated"


# ---------- alert text (same rules as CatalogDiff and UpdateAlerts.offerText in the app) ----------

def display_name(name):
    prefix = "Mountain Dew "
    return name[len(prefix):] if name.startswith(prefix) else name


def summary(old, new):
    before = {f["id"]: f for f in old.get("flavours", [])}
    parts = []
    for f in new["flavours"]:
        name = display_name(f["name"])
        if f["id"] not in before:
            parts.append(f"New: {name}")
        elif before[f["id"]] != f:
            parts.append(f"{name}: {f['update']}" if f.get("update") else f"{name} updated")
    if not parts:
        return None
    text = ""
    for i, part in enumerate(parts):
        candidate = part if not text else f"{text}. {part}"
        if len(candidate) > MAX_SUMMARY:
            return part[: MAX_SUMMARY - 1] + "\u2026" if not text else f"{text}. +{len(parts) - i} more"
        text = candidate
    return text + "."


def offer_text(price):
    if price:
        return f"New flavours were added or changed. Subscribe for {price} a year to see what\u2019s new."
    return "New flavours were added or changed. Subscribe to flavour updates to see what\u2019s new."


# ---------- CloudKit Web Services (server-to-server key) ----------

class CloudKit:
    def __init__(self, environment, key_id, private_key_pem, client):
        self.environment = environment
        self.key_id = key_id
        self.key = serialization.load_pem_private_key(private_key_pem.encode(), password=None)
        self.client = client

    def post(self, operation, body):
        subpath = f"/database/1/{CONTAINER}/{self.environment}/public/{operation}"
        data = json.dumps(body, ensure_ascii=False).encode()
        date = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        body_hash = base64.b64encode(hashlib.sha256(data).digest()).decode()
        signature = self.key.sign(f"{date}:{body_hash}:{subpath}".encode(), ec.ECDSA(hashes.SHA256()))
        response = self.client.post(CLOUDKIT_HOST + subpath, content=data, headers={
            "Content-Type": "application/json",
            "X-Apple-CloudKit-Request-KeyID": self.key_id,
            "X-Apple-CloudKit-Request-ISO8601Date": date,
            "X-Apple-CloudKit-Request-SignatureV1": base64.b64encode(signature).decode(),
        })
        if response.status_code != 200:
            sys.exit(f"CloudKit {self.environment} {operation} failed: {response.status_code} {response.text}")
        return response.json()

    def publish_latest(self, catalog, text):
        fields = {
            "schemaVersion": {"value": catalog["schemaVersion"], "type": "INT64"},
            "version": {"value": catalog["version"], "type": "INT64"},
            "generated": {"value": catalog["generated"], "type": "STRING"},
            "count": {"value": catalog["count"], "type": "INT64"},
            "json": {"value": text, "type": "STRING"},
        }
        result = self.post("records/modify", {"operations": [{
            "operationType": "forceReplace",
            "record": {"recordType": "CatalogLatest", "recordName": "latest", "fields": fields},
        }]})
        for record in result.get("records", []):
            if "serverErrorCode" in record:
                sys.exit(f"CloudKit {self.environment} rejected the catalog: {record}")

    def devices(self):
        marker = None
        while True:
            body = {"query": {"recordType": "AlertDevice"}, "resultsLimit": 200,
                    "desiredKeys": ["token", "tier", "apns", "price"]}
            if marker:
                body["continuationMarker"] = marker
            result = self.post("records/query", body)
            for record in result.get("records", []):
                fields = {k: v.get("value") for k, v in record.get("fields", {}).items()}
                if fields.get("token"):
                    yield record["recordName"], fields
            marker = result.get("continuationMarker")
            if not marker:
                return

    def delete(self, record_name):
        try:
            self.post("records/modify", {"operations": [
                {"operationType": "forceDelete", "record": {"recordName": record_name}}]})
        except SystemExit as error:
            print(f"  could not remove expired token record: {error}")


# ---------- Apple Push ----------

def apns_token(key_id, team_id, private_key):
    return jwt.encode({"iss": team_id, "iat": int(time.time())}, private_key,
                      algorithm="ES256", headers={"kid": key_id})


def send_alerts(cloudkit, version, summary_text, apns_auth, client):
    sent = failed = 0
    for record_name, device in cloudkit.devices():
        body = summary_text if device.get("tier") == "summary" else offer_text(device.get("price"))
        payload = {"aps": {"alert": {"title": TITLE, "body": body}, "sound": "default"},
                   "catalogVersion": version}
        host = APNS_HOSTS.get(device.get("apns"), APNS_HOSTS["production"])
        response = client.post(f"{host}/3/device/{device['token']}", json=payload, headers={
            "authorization": f"bearer {apns_auth}",
            "apns-topic": BUNDLE_ID,
            "apns-push-type": "alert",
            "apns-priority": "5",
            "apns-collapse-id": "catalog-update",
            "apns-expiration": str(int(time.time()) + 3 * 24 * 3600),
        })
        if response.status_code == 200:
            sent += 1
            continue
        failed += 1
        reason = response.json().get("reason", "") if response.content else ""
        print(f"  push failed ({response.status_code} {reason})")
        if response.status_code == 410 or reason in ("BadDeviceToken", "Unregistered"):
            cloudkit.delete(record_name)
    print(f"  alerts sent: {sent}, failed: {failed}")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--catalog", default=str(Path(__file__).resolve().parent.parent / "catalog.json"))
    parser.add_argument("--previous", help="catalog.json before this change, for the alert text")
    parser.add_argument("--send-alerts", action="store_true", help="send alerts even if the version didn't go up")
    parser.add_argument("--dry-run", action="store_true", help="print what would happen, change nothing")
    args = parser.parse_args()

    text = Path(args.catalog).read_text(encoding="utf-8")
    catalog = json.loads(text)
    previous = {}
    if args.previous and Path(args.previous).is_file() and Path(args.previous).stat().st_size:
        previous = json.loads(Path(args.previous).read_text(encoding="utf-8"))
    newer = catalog["version"] > previous.get("version", 0)
    summary_text = summary(previous, catalog) if previous else None
    summary_text = summary_text or "Tap to get the latest flavour list."
    alert = args.send_alerts or (newer and bool(previous))
    print(f"Catalog v{catalog['version']} ({catalog['count']} flavours); alerts: {'yes' if alert else 'no'}")
    print(f"  summary: {summary_text}")
    print(f"  offer:   {offer_text('$0.99')}")
    if args.dry_run:
        return

    environments = os.environ.get("CLOUDKIT_ENVIRONMENTS", "").split()
    if not environments:
        print("CLOUDKIT_ENVIRONMENTS is not set; nothing published.")
        return
    apns_auth = None
    if alert and os.environ.get("APNS_KEY_ID"):
        apns_auth = apns_token(os.environ["APNS_KEY_ID"], os.environ["APNS_TEAM_ID"], os.environ["APNS_PRIVATE_KEY"])

    with httpx.Client(http2=True, timeout=30) as client:
        for environment in environments:
            key_id = os.environ["CLOUDKIT_KEY_ID"]
            if environment == "production" and os.environ.get("CLOUDKIT_PRODUCTION_KEY_ID"):
                key_id = os.environ["CLOUDKIT_PRODUCTION_KEY_ID"]
            cloudkit = CloudKit(environment, key_id, os.environ["CLOUDKIT_PRIVATE_KEY"], client)
            cloudkit.publish_latest(catalog, text)
            print(f"Published to CloudKit {environment}.")
            if apns_auth:
                send_alerts(cloudkit, catalog["version"], summary_text, apns_auth, client)
            elif alert:
                print("  APNS_KEY_ID is not set; no alerts sent.")


if __name__ == "__main__":
    main()
