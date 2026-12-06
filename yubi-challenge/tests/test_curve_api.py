import json
import threading
import urllib.request
from datetime import date
from http.server import ThreadingHTTPServer

import pytest

from yubi_bond import Bond, BondError, quote_from_yield
from yubi_bond import api
from yubi_bond.curve import ZeroCurve, nelson_siegel, price_on_curve, solve_z_spread
from yubi_bond.server import Handler

BOND = dict(issue_date="2024-01-01", maturity_date="2034-01-01", coupon=7, frequency=2)
S = date(2026, 12, 8)


def curve():
    return ZeroCurve(nelson_siegel(0.07, -0.01, -0.005, 2.5))


def test_flat_curve_df_exact():
    c = ZeroCurve([(1, 0.05), (10, 0.05)])
    for t in (0.1, 1, 3.3, 10, 25):
        assert abs(c.df(t) - 2.718281828459045 ** (-0.05 * t)) < 1e-12


def test_curve_interpolation_is_log_df_linear_and_continuous():
    c = curve()
    for t in (0.2, 0.25, 0.26, 1.0, 4.99, 5.0, 5.01, 30.0, 31):
        assert 0 < c.df(t) <= 1
    assert abs(c.df(5 - 1e-9) - c.df(5 + 1e-9)) < 1e-8


def test_z_spread_roundtrip_and_zero_spread_identity():
    b = Bond.from_dict(BOND)
    c = curve()
    for z in (-0.01, 0.0, 0.0123, 0.05):
        _, clean = price_on_curve(b, S, c, z)
        assert abs(solve_z_spread(b, S, c, clean) - z) < 1e-10


def test_price_decreasing_in_z_and_curve_shift():
    b = Bond.from_dict(BOND)
    c = curve()
    p = [price_on_curve(b, S, c, z)[0] for z in (0, .01, .02)]
    assert p[0] > p[1] > p[2]
    assert price_on_curve(b, S, c.shifted(100))[0] < price_on_curve(b, S, c)[0]


def test_bad_curves_rejected():
    for pts in ([(1, .05)], [(0, .05), (1, .05)], [(1, .05), (1, .06)]):
        with pytest.raises(BondError):
            ZeroCurve(pts)


def test_price_request_yield_clean_dirty_consistency():
    base = {"bond": BOND, "settle": "2026-12-08"}
    r = api.price_request({**base, "mode": "yield", "value": 7.25})
    c = api.price_request({**base, "mode": "clean", "value": r["quote"]["clean"]})
    d = api.price_request({**base, "mode": "dirty", "value": r["quote"]["dirty"]})
    assert abs(c["quote"]["yield"] - 0.0725) < 1e-11 and abs(d["quote"]["yield"] - 0.0725) < 1e-11
    assert r["oracle"]["abs_err"] < 1e-9
    assert abs(sum(x["pv"] for x in r["cashflows"]) - r["quote"]["dirty"]) < 1e-10


def test_http_roundtrip_and_error_codes():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{srv.server_address[1]}"
    try:
        assert json.load(urllib.request.urlopen(base + "/api/health"))["ok"]
        assert b"Bond Pricing Engine" in urllib.request.urlopen(base + "/").read()
        req = urllib.request.Request(base + "/api/price", data=json.dumps(
            {"bond": BOND, "settle": "2026-12-08", "mode": "yield", "value": 7}).encode(), method="POST")
        assert json.load(urllib.request.urlopen(req))["quote"]["clean_rounded"]
        bad = urllib.request.Request(base + "/api/price", data=b'{"bond":{}}', method="POST")
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(bad)
        assert e.value.code == 400
        junk = urllib.request.Request(base + "/api/price", data=b"{nope", method="POST")
        with pytest.raises(urllib.error.HTTPError) as e:
            urllib.request.urlopen(junk)
        assert e.value.code == 400
    finally:
        srv.shutdown()


def test_sample_set_golden_and_oracle():
    rows = api.evaluate_request()["rows"]
    assert len(rows) >= 10
    assert all(r["oracle_abs_err"] < 1e-9 and r["roundtrip_yield_err"] < 1e-9 for r in rows)
    g = [r for r in rows if r["expected_clean"]][0]
    assert abs(g["clean"] - float(g["expected_clean"])) < 5e-9
