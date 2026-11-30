"""JSON / CSV data diff for GitHub Actions, powered by the Apify Actor halhalha/dataset-diff."""
from __future__ import annotations

import csv
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from apify_run import cell, fail, flag, lines, run_actor, set_output, summary, token_or_exit  # noqa: E402

ACTOR = os.environ.get("DIFF_ACTOR", "halhalha~dataset-diff")
MAX_BYTES = 8_000_000   # Apify accepts run inputs up to about 9 MB


def load(path: str, label: str) -> list[dict]:
    if not path:
        fail(f"{label} is empty.")
    if not os.path.exists(path):
        if label == "previous-file" and flag("INPUT_MISSING_PREVIOUS_IS_EMPTY", True):
            print(f"previous-file {path} does not exist: treating it as empty (everything will be new).")
            return []
        fail(f"{label} {path} does not exist.")
    text = open(path, encoding="utf-8-sig").read()
    if not text.strip():
        return []
    low = path.lower()
    if low.endswith(".csv"):
        return [dict(r) for r in csv.DictReader(io.StringIO(text))]
    if low.endswith((".jsonl", ".ndjson")):
        return [json.loads(ln) for ln in text.splitlines() if ln.strip()]
    data = json.loads(text)
    if isinstance(data, dict):        # {"items": [...]} or {"data": [...]}
        for k in ("items", "data", "results", "rows"):
            if isinstance(data.get(k), list):
                return data[k]
        fail(f"{label} {path} is a JSON object; give a JSON array (or an object with an items/data/results/rows array).")
    if not isinstance(data, list):
        fail(f"{label} {path} must hold a JSON array.")
    return data


NUMBER = re.compile(r"^-?(0|[1-9]\d*)(\.\d+)?$")


def numbers(rows: list[dict]) -> list[dict]:
    """CSV gives every value as text. Turn plain number text ("10", "4.5", "-3") into numbers so that a CSV and a JSON
    version of the same data compare equal. Text with leading zeros ("01234"), spaces or signs like "+1" stays text."""
    def fix(v):
        if isinstance(v, str) and NUMBER.match(v):
            return float(v) if "." in v else int(v)
        if isinstance(v, dict):
            return {k: fix(x) for k, x in v.items()}
        if isinstance(v, list):
            return [fix(x) for x in v]
        return v
    return [fix(r) for r in rows]


def main() -> int:
    token = token_or_exit()
    cur = load(os.environ.get("INPUT_CURRENT", "").strip(), "current-file")
    prev = load(os.environ.get("INPUT_PREVIOUS", "").strip(), "previous-file")
    if flag("INPUT_NUMBERS", True):
        cur, prev = numbers(cur), numbers(prev)
    keys = lines("INPUT_KEYS")
    if not keys:
        fail("key-fields is empty. Give the field(s) that identify an item between versions, for example id or url.")
    actor_input = {
        "currentItems": cur, "previousItems": prev, "keyFields": keys,
        "ignoreFields": lines("INPUT_IGNORE"), "compareFields": lines("INPUT_COMPARE"),
        "summaryItem": "always", "includePreviousItem": False,
    }
    if len(json.dumps(actor_input).encode()) > MAX_BYTES:
        fail("The two files together are larger than about 8 MB. For bigger data, store it in Apify datasets and use the Actor directly: https://apify.com/halhalha/dataset-diff")
    if not cur and not prev:
        summary("## Data diff\n\nBoth files are empty: nothing to compare.\n")
        for k in ("new", "changed", "removed"):
            set_output(k, 0)
        return 0
    items, _ = run_actor(ACTOR, token, actor_input)
    rows = [it for it in items if it.get("changeType") in ("new", "changed", "removed")]
    s = next((it.get("summary") for it in items if it.get("changeType") == "summary"), None) or {}
    counts = {k: sum(1 for r in rows if r["changeType"] == k) for k in ("new", "changed", "removed")}
    counts = {k: s.get(k, v) if isinstance(s.get(k), int) else v for k, v in counts.items()}
    md = ["## Data diff", "",
          f"`{os.environ.get('INPUT_PREVIOUS')}` → `{os.environ.get('INPUT_CURRENT')}` (key: {', '.join(keys)})", "",
          f"**{counts['new']} new**, **{counts['changed']} changed**, **{counts['removed']} removed**"
          + (f", {s.get('unchanged')} unchanged." if isinstance(s.get("unchanged"), int) else "."), ""]
    if rows:
        md += ["| Change | Key | What changed |", "|---|---|---|"]
        limit = int(os.environ.get("INPUT_MAX_ROWS") or 50)
        for r in rows[:limit]:
            if r["changeType"] == "changed":
                what = "; ".join(f"{c.get('field')}: {cell(c.get('from'))} → {cell(c.get('to'))}" for c in (r.get("changes") or [])[:5])
            else:
                what = ""
            md.append(f"| {r['changeType']} | {cell(r.get('key'))} | {cell(what)} |")
        if len(rows) > limit:
            md.append(f"| … | {len(rows) - limit} more | |")
    md += ["", "_Compared with [halhalha/dataset-diff](https://apify.com/halhalha/dataset-diff) on Apify._", ""]
    summary("\n".join(md))
    out_path = os.environ.get("INPUT_REPORT") or "data-diff-report.json"
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump(items, fh, ensure_ascii=False, indent=1)
    for k, v in counts.items():
        set_output(k, v)
    set_output("report", out_path)
    fail_on = (os.environ.get("INPUT_FAIL_ON") or "none").strip().lower()
    if (fail_on == "any" and rows) or (fail_on == "removed" and counts["removed"]) or (fail_on == "changed" and (counts["changed"] or counts["removed"])):
        print(f"::error::Data changed ({counts['new']} new, {counts['changed']} changed, {counts['removed']} removed) and fail-on is {fail_on}.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
