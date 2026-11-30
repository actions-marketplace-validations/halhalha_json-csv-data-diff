"""Tiny Apify API helper used by the halhalha GitHub Actions (standard library only).

Starts an Actor run with the given input, waits for it, and returns the default dataset items.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = os.environ.get("APIFY_API_BASE", "https://api.apify.com/v2")


def request(method: str, url: str, token: str, body=None, timeout: int = 330):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json",
        "User-Agent": "halhalha-github-action/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        try:
            payload = json.loads(e.read() or b"null")
        except ValueError:
            payload = None
        return e.code, payload


def fail(msg: str) -> None:
    print(f"::error::{msg}")
    raise SystemExit(1)


def run_actor(actor: str, token: str, actor_input: dict, timeout_secs: int | None = None) -> tuple[list[dict], dict]:
    """Run `actor` (username~name) and return (items, run). Works for runs longer than the 5-minute sync limit."""
    code, res = request("POST", f"{API}/acts/{actor}/runs", token, actor_input, timeout=60)
    if code >= 300:
        msg = ((res or {}).get("error") or {}).get("message") if isinstance(res, dict) else None
        fail(f"Could not start {actor.replace('~', '/')} on Apify ({code}): {msg or res}. Check that apify-token is a valid Apify API token.")
    run = res["data"]
    deadline = time.time() + (timeout_secs or int(os.environ.get("APIFY_RUN_TIMEOUT", "1800")))
    while run.get("status") in ("READY", "RUNNING"):
        if time.time() > deadline:
            fail(f"The Apify run {run.get('id')} did not finish in time.")
        code, res = request("GET", f"{API}/actor-runs/{run['id']}?waitForFinish=60", token, timeout=90)
        if code < 300:
            run = res["data"]
    if run.get("status") != "SUCCEEDED":
        fail(f"The Apify run ended as {run.get('status')}: {run.get('statusMessage') or ''}".strip())
    items, offset = [], 0
    while True:
        q = urllib.parse.urlencode({"offset": offset, "limit": 1000, "clean": "true"})
        code, res = request("GET", f"{API}/datasets/{run['defaultDatasetId']}/items?{q}", token, timeout=90)
        if code >= 300 or not isinstance(res, list):
            fail(f"Could not read the results ({code}).")
        items += res
        if len(res) < 1000:
            return items, run
        offset += 1000


def lines(name: str) -> list[str]:
    out = []
    for part in os.environ.get(name, "").replace(",", "\n").splitlines():
        part = part.strip()
        if part and not part.startswith("#"):
            out.append(part)
    return out


def flag(name: str, default: bool) -> bool:
    v = os.environ.get(name, "").strip().lower()
    return default if not v else v in ("1", "true", "yes", "on")


def token_or_exit() -> str:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    token = os.environ.get("INPUT_TOKEN", "").strip()
    if not token:
        print("::error::apify-token is empty. Add your Apify API token as a repository secret (for example APIFY_TOKEN) and pass it as apify-token.")
        raise SystemExit(2)
    return token


def set_output(name: str, value) -> None:
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(f"{name}={value}\n")


def summary(md: str) -> None:
    path = os.environ.get("GITHUB_STEP_SUMMARY")
    if path:
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(md)
    print(md)


def cell(v) -> str:
    return str("—" if v is None or v == "" else v).replace("|", "/").replace("\n", " ")
