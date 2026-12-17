import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from scripts.deriv_history import PublicClient, catalog, read_rows, as_epoch, stamp, export_frames, FRAMES


class Stub:
    def __init__(self):
        self.calls = []
    def request(self, query):
        self.calls.append(query)
        if "active_symbols" in query:
            return {"active_symbols": [{"underlying_symbol":"R_25","underlying_symbol_name":"Volatility 25","market":"synthetic_index"},
                {"symbol":"frxEURUSD","display_name":"EUR/USD","market":"forex"},{"symbol":"../invalid"}]}
        mk = lambda t: dict(epoch=t, open=1, high=2, low=0, close=1)
        return {"candles": [mk(query["start"] - 300)] +
            [mk(t) for t in range(query["start"], query["end"] + 2, query["granularity"])]}


class HistoryTest(unittest.TestCase):
    def test_catalog_and_symbols(self):
        self.assertEqual(set(catalog(Stub())), {"R_25", "frxEURUSD"})
        with self.assertRaises(ValueError):
            read_rows(Stub(), "../foo", 0, 600, 300)
    def test_complete_m5_and_no_outside_rows(self):
        st = as_epoch("2026-12-09T02:30")
        stub = Stub()
        r = read_rows(stub, "1HZ25V", st, st+2304*300, 300)
        self.assertEqual(len(stub.calls), 8)
        self.assertEqual(len(r), 2304)
        self.assertEqual(min(r), st)
        self.assertEqual(max(r), st + 2303*300)
        self.assertEqual(stamp(st), "2026-12-09T02:30:00-05:00")
    def test_exports_every_frame_and_omits_partial_candles(self):
        start, end = 300, 2 * 86400 + 300
        with TemporaryDirectory() as tmp:
            out = Path(tmp)
            result = export_frames(Stub(), "R_25", start, end, list(FRAMES), out)
            self.assertEqual(set(result), set(FRAMES))
            self.assertEqual(result["D1"]["velas"], 1)
            self.assertEqual(result["M5"]["velas"], 576)
            self.assertEqual(len(list(out.glob("*.csv"))), 7)
    def test_public_guard(self):
        class Client:
            def send(self, payload):
                self.sent = json.loads(payload)
            def recv(self):
                return json.dumps({"req_id": self.sent["req_id"], "active_symbols": []})
        cs = Client()
        c = PublicClient(lambda url,timeout: cs)
        self.assertEqual(c.request({"active_symbols":"brief"})["active_symbols"], [])
        with self.assertRaises(ValueError):
            c.request({"buy":"x"})
        with self.assertRaises(ValueError):
            c.request({"authorize":"x"})
    def test_reject_misaligned_interval(self):
        with self.assertRaises(ValueError):
            read_rows(Stub(), "R_25", 1, 600, 300)
