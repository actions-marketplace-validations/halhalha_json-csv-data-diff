import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))
from fake_apify import FakeApify  # noqa: E402


def fake_diff(inp):
    key = inp["keyFields"][0]
    prev = {str(r[key]): r for r in inp["previousItems"]}
    cur = {str(r[key]): r for r in inp["currentItems"]}
    out = []
    for k, r in cur.items():
        if k not in prev:
            out.append({"changeType": "new", "key": k, "item": r})
        elif any(r.get(f) != prev[k].get(f) for f in r if f not in inp.get("ignoreFields", [])):
            ch = [{"field": f, "from": prev[k].get(f), "to": r.get(f)} for f in r if r.get(f) != prev[k].get(f) and f not in inp.get("ignoreFields", [])]
            out.append({"changeType": "changed", "key": k, "changes": ch, "item": r})
    out += [{"changeType": "removed", "key": k, "previousItem": r} for k, r in prev.items() if k not in cur]
    n = {t: sum(1 for o in out if o["changeType"] == t) for t in ("new", "changed", "removed")}
    out.append({"changeType": "summary", "summary": {**n, "unchanged": len(cur) - n["new"] - n["changed"]}})
    return out


class DiffTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake = FakeApify()
        cls.fake.results["halhalha~dataset-diff"] = fake_diff

    @classmethod
    def tearDownClass(cls):
        cls.fake.close()

    def run_diff(self, files, **env):
        tmp = Path(tempfile.mkdtemp())
        for name, content in files.items():
            (tmp / name).write_text(content, encoding="utf-8")
        e = {**os.environ, "APIFY_API_BASE": self.fake.url, "GITHUB_OUTPUT": str(tmp / "out"), "GITHUB_STEP_SUMMARY": str(tmp / "sum"),
             "INPUT_REPORT": str(tmp / "report.json"), "INPUT_TOKEN": "good", **{k: (str(tmp / v) if k in ("INPUT_CURRENT", "INPUT_PREVIOUS") else v) for k, v in env.items()}}
        p = subprocess.run([sys.executable, str(HERE / "diff.py")], env=e, capture_output=True, text=True, encoding="utf-8", timeout=60)
        read = lambda n: (tmp / n).read_text(encoding="utf-8") if (tmp / n).exists() else ""  # noqa: E731
        return p, read("out"), read("sum")

    PREV = json.dumps([{"id": 1, "price": 10, "at": "a"}, {"id": 2, "price": 5, "at": "a"}, {"id": 3, "price": 7, "at": "a"}])
    CUR = json.dumps([{"id": 1, "price": 10, "at": "b"}, {"id": 2, "price": 4, "at": "b"}, {"id": 4, "price": 9, "at": "b"}])

    def test_json_diff_and_summary(self):
        p, out, summ = self.run_diff({"p.json": self.PREV, "c.json": self.CUR}, INPUT_CURRENT="c.json", INPUT_PREVIOUS="p.json", INPUT_KEYS="id", INPUT_IGNORE="at")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("new=1", out)
        self.assertIn("changed=1", out)
        self.assertIn("removed=1", out)
        self.assertIn("price: 5 → 4", summ)
        self.assertIn("1 unchanged", summ)
        inp = self.fake.calls[-1]["input"]
        self.assertEqual(inp["keyFields"], ["id"])
        self.assertEqual(inp["ignoreFields"], ["at"])
        self.assertEqual(inp["summaryItem"], "always")

    def test_fail_on_removed(self):
        p, _, _ = self.run_diff({"p.json": self.PREV, "c.json": self.CUR}, INPUT_CURRENT="c.json", INPUT_PREVIOUS="p.json", INPUT_KEYS="id", INPUT_IGNORE="at", INPUT_FAIL_ON="removed")
        self.assertEqual(p.returncode, 1)
        self.assertIn("fail-on is removed", p.stdout)

    def test_csv_and_jsonl(self):
        csv_prev = "sku,price\nA,1\nB,2\n"
        jsonl_cur = '{"sku": "A", "price": "1"}\n{"sku": "C", "price": "3"}\n'
        p, out, _ = self.run_diff({"p.csv": csv_prev, "c.jsonl": jsonl_cur}, INPUT_CURRENT="c.jsonl", INPUT_PREVIOUS="p.csv", INPUT_KEYS="sku")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("new=1", out)
        self.assertIn("removed=1", out)
        self.assertEqual(self.fake.calls[-1]["input"]["previousItems"], [{"sku": "A", "price": 1}, {"sku": "B", "price": 2}])

    def test_missing_previous_counts_as_empty(self):
        p, out, _ = self.run_diff({"c.json": self.CUR}, INPUT_CURRENT="c.json", INPUT_PREVIOUS="nope.json", INPUT_KEYS="id")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("new=3", out)

    def test_object_with_items(self):
        p, out, _ = self.run_diff({"p.json": json.dumps({"items": json.loads(self.PREV)}), "c.json": self.CUR}, INPUT_CURRENT="c.json", INPUT_PREVIOUS="p.json", INPUT_KEYS="id", INPUT_IGNORE="at")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("changed=1", out)

    def test_csv_numbers_match_json_numbers(self):
        prev = json.dumps([{"sku": "A", "price": 10, "zip": "01234"}, {"sku": "B", "price": 5, "zip": "02000"}])
        cur = "sku,price,zip\nA,10,01234\nB,4.5,02000\n"
        p, out, summ = self.run_diff({"p.json": prev, "c.csv": cur}, INPUT_CURRENT="c.csv", INPUT_PREVIOUS="p.json", INPUT_KEYS="sku")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("changed=1", out)
        self.assertEqual(self.fake.calls[-1]["input"]["currentItems"][0], {"sku": "A", "price": 10, "zip": "01234"})
        self.assertEqual(self.fake.calls[-1]["input"]["currentItems"][1]["price"], 4.5)
        p, out, _ = self.run_diff({"p.json": prev, "c.csv": cur}, INPUT_CURRENT="c.csv", INPUT_PREVIOUS="p.json", INPUT_KEYS="sku", INPUT_NUMBERS="false")
        self.assertIn("changed=2", out)

    def test_errors(self):
        p, _, _ = self.run_diff({"c.json": self.CUR, "p.json": self.PREV}, INPUT_CURRENT="c.json", INPUT_PREVIOUS="p.json", INPUT_KEYS="")
        self.assertEqual(p.returncode, 1)
        self.assertIn("key-fields is empty", p.stdout)
        p, _, _ = self.run_diff({"c.json": self.CUR}, INPUT_CURRENT="c.json", INPUT_PREVIOUS="c.json", INPUT_KEYS="id", INPUT_TOKEN="")
        self.assertEqual(p.returncode, 2)
        p, _, _ = self.run_diff({"c.json": self.CUR, "p.json": self.PREV}, INPUT_CURRENT="c.json", INPUT_PREVIOUS="p.json", INPUT_KEYS="id", INPUT_TOKEN="bad")
        self.assertEqual(p.returncode, 1)
        self.assertIn("invalid token", p.stdout)


if __name__ == "__main__":
    unittest.main()
