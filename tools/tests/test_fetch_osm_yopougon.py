#!/usr/bin/env python3
"""Tests de tools/fetch_osm_yopougon.py sans reseau (urlopen remplace par un faux)."""
import importlib.util
import json
import os
import pathlib
import sys
import tempfile
import unittest
import urllib.error

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tools"))
SPEC = importlib.util.spec_from_file_location("fetch_osm_yopougon", ROOT / "tools" / "fetch_osm_yopougon.py")
fetch = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(fetch)


class FakeResp:
    def __init__(self, payload): self.payload = payload
    def read(self): return self.payload
    def __enter__(self): return self
    def __exit__(self, *a): return False


def good_payload():
    sq = [{"lat": 5.35, "lon": -4.07}, {"lat": 5.35, "lon": -4.0699}, {"lat": 5.3501, "lon": -4.0699}, {"lat": 5.35, "lon": -4.07}]
    els = [{"type": "way", "id": i, "tags": {"building": "yes"}, "nodes": [1, 2, 3, 1], "geometry": sq} for i in range(3)]
    els += [{"type": "way", "id": 100 + i, "tags": {"highway": "path"}, "nodes": [1, 2], "geometry": sq[:2]} for i in range(2)]
    return json.dumps({"osm3s": {"timestamp_osm_base": "t"}, "elements": els}).encode()


class FetchTests(unittest.TestCase):
    def test_query_contains_bbox_and_out_geom(self):
        q = fetch.build_query()
        self.assertIn("(5.34,-4.083,5.36,-4.06)", q)
        self.assertIn("out geom;", q)
        self.assertIn('way["building"]', q)

    def run_main(self, opener, extra=()):
        d = tempfile.mkdtemp()
        out = os.path.join(d, "raw.json")
        orig = fetch.urllib.request.urlopen
        fetch.urllib.request.urlopen = opener
        try:
            code = fetch.main(["--out", out, "--endpoint", "http://x.invalid/api", "--retries", "1",
                               "--min-buildings", "3", "--min-roads", "2"] + list(extra))
        finally:
            fetch.urllib.request.urlopen = orig
        return code, out

    def test_success_writes_file(self):
        code, out = self.run_main(lambda req, timeout=None: FakeResp(good_payload()))
        self.assertEqual(code, 0)
        with open(out, encoding="utf-8") as f:
            self.assertEqual(len(json.load(f)["elements"]), 5)

    def test_network_error_writes_nothing(self):
        def boom(req, timeout=None): raise urllib.error.URLError("hors ligne")
        code, out = self.run_main(boom)
        self.assertEqual(code, 1)
        self.assertFalse(os.path.exists(out))
        self.assertFalse(os.path.exists(out + ".tmp"))

    def test_invalid_or_error_response_writes_nothing(self):
        for payload in (b"<html>busy</html>", b'{"remark":"runtime error: timed out","elements":[{"type":"node","id":1}]}',
                        json.dumps({"elements": []}).encode()):
            code, out = self.run_main(lambda req, timeout=None, p=payload: FakeResp(p))
            self.assertEqual(code, 1)
            self.assertFalse(os.path.exists(out))

    def test_refuses_to_overwrite_without_force(self):
        d = tempfile.mkdtemp(); out = os.path.join(d, "raw.json")
        with open(out, "w") as f:
            f.write("{}")
        self.assertEqual(fetch.main(["--out", out]), 2)
        with open(out) as f:
            self.assertEqual(f.read(), "{}")

    def test_never_touches_network_in_tests(self):
        calls = []
        def spy(req, timeout=None):
            calls.append(req.full_url); return FakeResp(good_payload())
        self.run_main(spy)
        self.assertEqual(calls, ["http://x.invalid/api"])   # prouve que l'injection est bien utilisee

    def test_force_keeps_backup(self):
        d = tempfile.mkdtemp(); out = os.path.join(d, "raw.json")
        with open(out, "w") as f:
            f.write("ANCIEN")
        orig = fetch.urllib.request.urlopen
        fetch.urllib.request.urlopen = lambda req, timeout=None: FakeResp(good_payload())
        try:
            code = fetch.main(["--out", out, "--force", "--endpoint", "http://x.invalid/api", "--retries", "1",
                               "--min-buildings", "3", "--min-roads", "2"])
        finally:
            fetch.urllib.request.urlopen = orig
        self.assertEqual(code, 0)
        with open(out + ".bak") as f:
            self.assertEqual(f.read(), "ANCIEN")


if __name__ == "__main__":
    unittest.main(verbosity=2)
