"""Back up every read-only Automower Connect resource exposed by the public API."""
import argparse
import getpass
import hashlib
import json
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

from automower import API, Client, NoRedirect, identifier


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mower_id")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()

    key = os.environ.get("HUSQVARNA_CLIENT_ID") or input("Application key: ").strip()
    secret = os.environ.get("HUSQVARNA_CLIENT_SECRET") or getpass.getpass("Application secret: ")
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    output = args.output or Path(__file__).parent / "private" / "backups" / stamp
    output.mkdir(parents=True, exist_ok=False)

    client = Client(key, secret)
    mower_id = identifier(args.mower_id)
    manifest = {
        "created_utc": stamp,
        "mower_id": mower_id,
        "api_base": API,
        "files": [],
        "limitations": [
            "The public API exposes no map upload or full configuration restore endpoint.",
            "SVG exports preserve geometry for reference but are not documented as importable backups.",
        ],
    }

    def save_json_resource(name, endpoint):
        try:
            status, value = client.request("GET", endpoint)
            path = output / f"{name}.json"
            write_json(path, value)
            manifest["files"].append({"file": path.name, "endpoint": endpoint,
                                      "http_status": status, "sha256": sha256(path)})
            return value
        except Exception as exc:
            manifest["files"].append({"file": None, "endpoint": endpoint,
                                      "error": f"{type(exc).__name__}: {exc}"})
            return None

    def save_map(name, endpoint):
        try:
            client.login()
            time.sleep(max(0, 1 - (time.monotonic() - client.last_request)))
            client.last_request = time.monotonic()
            headers = {"Authorization": "Bearer " + client.token, "X-Api-Key": client.key,
                       "Authorization-Provider": "husqvarna",
                       "Accept": "image/svg+xml,application/octet-stream,*/*"}
            with build_opener(NoRedirect()).open(Request(API + endpoint, headers=headers), timeout=30) as response:
                data = response.read()
                content_type = response.headers.get_content_type()
                suffix = ".svg" if content_type == "image/svg+xml" or data.lstrip().startswith(b"<svg") else ".bin"
                path = output / f"{name}{suffix}"
                path.write_bytes(data)
                manifest["files"].append({"file": path.name, "endpoint": endpoint,
                                          "http_status": response.status,
                                          "content_type": content_type,
                                          "bytes": len(data), "sha256": sha256(path)})
        except HTTPError as exc:
            manifest["files"].append({"file": None, "endpoint": endpoint,
                                      "http_status": exc.code,
                                      "error": "Map type unavailable for this mower or request rejected."})
        except (URLError, TimeoutError, OSError) as exc:
            manifest["files"].append({"file": None, "endpoint": endpoint,
                                      "error": f"{type(exc).__name__}: map download failed"})

    try:
        mower = save_json_resource("mower", f"/mowers/{mower_id}")
        areas = save_json_resource("work-areas", f"/mowers/{mower_id}/workAreas")
        save_json_resource("stay-out-zones", f"/mowers/{mower_id}/stayOutZones")
        save_json_resource("profiles", f"/mowers/{mower_id}/profiles")
        save_json_resource("current-profile", f"/mowers/{mower_id}/profiles/current")
        save_json_resource("messages", f"/mowers/{mower_id}/messages")

        candidates = []
        if isinstance(areas, dict):
            data = areas.get("data")
            if isinstance(data, list):
                candidates = [item.get("id") for item in data if isinstance(item, dict)]
            elif isinstance(data, dict):
                attrs = data.get("attributes", {})
                candidates = [item.get("workAreaId") for item in attrs.get("workAreas", [])]
        if not candidates and isinstance(mower, dict):
            attrs = mower.get("data", {}).get("attributes", {})
            candidates = [item.get("workAreaId") for item in attrs.get("workAreas", [])]
        for area_id in sorted({int(value) for value in candidates if value is not None}):
            save_json_resource(f"work-area-{area_id}", f"/mowers/{mower_id}/workAreas/{area_id}")

        for map_name in ("generated", "zone", "site"):
            save_map(f"map-{map_name}", f"/mowers/{mower_id}/maps/{map_name}")
    finally:
        try:
            client.close()
        except Exception:
            manifest["token_revoke_warning"] = "Token revocation failed; token will expire automatically."

    write_json(output / "manifest.json", manifest)
    manifest["files"].append({"file": "manifest.json", "sha256": sha256(output / "manifest.json")})
    print(json.dumps({"backup_directory": str(output.resolve()), "files": manifest["files"]}, indent=2))


if __name__ == "__main__":
    main()
