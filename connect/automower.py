"""Personal Automower Connect client. Python standard library only."""
import argparse
import json
import os
import re
import sys
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode, quote
from urllib.request import Request, build_opener, HTTPRedirectHandler

API = "https://api.amc.husqvarna.dev/v1"
AUTH = "https://api.authentication.husqvarnagroup.dev/v1/oauth2"


class ApiError(RuntimeError):
    def __init__(self, message, http_status=None):
        super().__init__(message)
        self.http_status = http_status


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # Never forward credentials to a redirect target.


def transport(method, url, headers, body):
    try:
        with build_opener(NoRedirect()).open(
            Request(url, data=body, headers=headers, method=method), timeout=30
        ) as response:
            raw = response.read(8 * 1024 * 1024 + 1)
            if len(raw)>8 * 1024 * 1024:
                raise ApiError('Cloud response exceeds the supported size. No automatic retry.')
            try:
                return response.status, json.loads(raw) if raw else None
            except (ValueError,UnicodeError):
                raise ApiError('Cloud returned an unreadable response. Inspect status before retrying any command.') from None
    except HTTPError as exc:
        hints = {401: "Check credentials/token.", 403: "Check connected APIs and quota.",
                 404: "Check mower/resource ID or expired token.",
                 429: "Rate limited; wait before trying again."}
        # Server bodies can contain private details; do not echo them.
        raise ApiError(f"HTTP {exc.code}. {hints.get(exc.code, 'Request rejected.')} No automatic retry.", http_status=exc.code) from None
    except (URLError, TimeoutError, OSError):
        raise ApiError("Network failure. A submitted command may have been accepted; inspect status before retrying.") from None


def identifier(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("Invalid mower/resource ID.")
    return quote(value, safe="")


class Client:
    def __init__(self, key=None, secret=None, send=transport):
        self.key = key or os.environ.get("HUSQVARNA_CLIENT_ID")
        self.secret = secret or os.environ.get("HUSQVARNA_CLIENT_SECRET")
        self.send = send
        self.token = None
        self.expires = 0
        self.last_request = 0

    def login(self):
        if self.token and time.monotonic() < self.expires:
            return
        if not self.key or not self.secret:
            raise ApiError("Set HUSQVARNA_CLIENT_ID and HUSQVARNA_CLIENT_SECRET, or use run.ps1.")
        _, data = self.send("POST", AUTH + "/token",
                            {"Content-Type": "application/x-www-form-urlencoded"},
                            urlencode({"grant_type": "client_credentials", "client_id": self.key,
                                       "client_secret": self.secret}).encode())
        if not isinstance(data, dict) or not data.get("access_token"):
            raise ApiError("Authentication returned no access token.")
        self.token = data["access_token"]
        self.expires = time.monotonic() + max(0, int(data.get("expires_in", 0)) - 60)

    def request(self, method, path, payload=None):
        self.login()
        # At most one request per second per client. Shared app quotas still apply.
        time.sleep(max(0, 1 - (time.monotonic() - self.last_request)))
        self.last_request = time.monotonic()
        headers = {"Authorization": "Bearer " + self.token, "X-Api-Key": self.key,
                   "Authorization-Provider": "husqvarna", "Content-Type": "application/vnd.api+json"}
        return self.send(method, API + path, headers,
                         json.dumps(payload).encode() if payload is not None else None)

    def mowers(self):
        return self.request("GET", "/mowers")[1]

    def mower(self, mower_id):
        result = self.request("GET", "/mowers/" + identifier(mower_id))[1]
        if not isinstance(result, dict) or not result.get("data"):
            raise ApiError("Mower not found on this account.")
        return result

    def apply(self, plan):
        # Recheck this mower immediately before any write.
        attrs = self.mower(plan["mower_id"])["data"]["attributes"]
        capability = plan.get("capability")
        if capability and attrs.get("capabilities", {}).get(capability) is not True:
            raise ApiError(f"Mower does not advertise {capability} support.")
        if plan["path"].endswith("/settings") and "cuttingHeight" in plan["body"]["data"]["attributes"]:
            if attrs.get("capabilities", {}).get("workAreas"):
                raise ApiError("Use work-area-height for this mower; generic height is not assumed compatible.")
            if "cuttingHeight" not in attrs.get("settings", {}):
                raise ApiError("Mower does not expose a global cutting height.")
        if "/workAreas/" in plan["path"]:
            area_path = plan["path"].removesuffix("/calendar")
            resource = self.request("GET", area_path)[1]
            if not isinstance(resource, dict) or not resource.get("data"):
                raise ApiError("Work area not found.")
        status, result = self.request(plan["method"], plan["path"], plan["body"])
        return {"http_status": status, "result": result,
                "note": "Request accepted by API; execution is not confirmed. Read status/app to verify."}

    def close(self):
        if self.token:
            token, self.token = self.token, None
            self.send("POST", AUTH + "/revoke", {"Authorization": "Bearer " + token,
                      "Content-Type": "application/x-www-form-urlencoded"},
                      urlencode({"token": token}).encode())


def in_range(value, low, high, label):
    if type(value) is not int or not low <= value <= high:
        raise ValueError(f"{label} must be an integer from {low} to {high}.")
    return value


def action_plan(mower_id, action, minutes=None):
    allowed = {"Pause", "Park", "ParkUntilNextSchedule", "ParkUntilFurtherNotice", "ResumeSchedule", "Start"}
    if action not in allowed:
        raise ValueError("Unsupported action.")
    data = {"type": action}
    if action in {"Park", "Start"}:
        data["attributes"] = {"duration": in_range(minutes, 1, 65000, "minutes")}
    elif minutes is not None:
        raise ValueError("This action does not accept minutes.")
    return {"mower_id": mower_id, "method": "POST", "path": f"/mowers/{identifier(mower_id)}/actions", "body": {"data": data}}


def height_plan(mower_id, value, area=None):
    base = "/mowers/" + identifier(mower_id)
    if area is None:
        return {"mower_id": mower_id, "method": "POST", "path": base + "/settings",
                "body": {"data": {"type": "settings", "attributes": {"cuttingHeight": in_range(value, 1, 9, "height level")}}}}
    in_range(area, 0, 2147483647, "work area ID")
    return {"mower_id": mower_id, "method": "PATCH", "path": f"{base}/workAreas/{area}", "capability": "workAreas",
            "body": {"data": {"type": "workArea", "id": area,
                              "attributes": {"cuttingHeight": in_range(value, 0, 100, "height percentage")}}}}


def parser():
    p = argparse.ArgumentParser(description="Automower cloud toolkit. Writes preview unless --apply is supplied.")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="List mower IDs, model, status and capabilities")
    for name in ("status", "work-areas", "messages", "zones"):
        s = sub.add_parser(name)
        s.add_argument("mower_id")
    a = sub.add_parser("action")
    a.add_argument("mower_id")
    a.add_argument("action", choices=["Pause", "Park", "ParkUntilNextSchedule", "ParkUntilFurtherNotice", "ResumeSchedule", "Start"])
    a.add_argument("--minutes", type=int)
    a.add_argument("--apply", action="store_true")
    for name in ("height", "work-area-height"):
        h = sub.add_parser(name)
        h.add_argument("mower_id")
        if name == "work-area-height":
            h.add_argument("area", type=int)
        h.add_argument("value", type=int)
        h.add_argument("--apply", action="store_true")
    return p


def execute(args, client):
    if args.command in {"action", "height", "work-area-height"}:
        plan = (action_plan(args.mower_id, args.action, args.minutes) if args.command == "action"
                else height_plan(args.mower_id, args.value, getattr(args, "area", None)))
        if not args.apply:
            return {"preview_only": True, **plan}
        return client.apply(plan)
    if args.command == "list":
        data = client.mowers()
        return [{"id": m["id"], "name": m["attributes"].get("system", {}).get("name"),
                 "model": m["attributes"].get("system", {}).get("model"),
                 "battery": m["attributes"].get("battery"), "mower": m["attributes"].get("mower"),
                 "capabilities": m["attributes"].get("capabilities", {})} for m in (data.get("data") or [])]
    if args.command == "status":
        return client.mower(args.mower_id)
    suffix = {"work-areas": "workAreas", "messages": "messages", "zones": "stayOutZones"}[args.command]
    return client.request("GET", f"/mowers/{identifier(args.mower_id)}/{suffix}")[1]


def main():
    args = parser().parse_args()
    client = Client()
    try:
        print(json.dumps(execute(args, client), indent=2))
        return 0
    except (ApiError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1
    finally:
        try:
            client.close()
        except ApiError:
            print("Token revocation failed; it will expire automatically.", file=sys.stderr)


if __name__ == "__main__":
    sys.exit(main())
