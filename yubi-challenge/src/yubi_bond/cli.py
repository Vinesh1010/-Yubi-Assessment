"""CLI: ``python -m yubi_bond evaluate | serve | bench``."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .batch import benchmark, evaluate_sample


def cmd_evaluate(args):
    rows = evaluate_sample()
    print(f"\n{'Bond':<46}{'Yield%':>8}{'Clean':>10}{'Accrued':>9}{'ModDur':>8}{'DV01':>8}{'Z-sprd bp':>10}{'|err| vs oracle':>17}")
    print("-" * 118)
    for r in rows:
        print(f"{r['name'][:45]:<46}{r['yield']*100:>8.4f}{r['clean_rounded']:>10}{r['accrued']:>9.4f}"
              f"{r['modified']:>8.3f}{r['dv01']:>8.5f}{r['z_spread_bp']:>10.1f}{r['oracle_abs_err']:>17.1e}")
    ref = [r for r in rows if r["expected_clean"]]
    for r in ref:
        ok = r["clean_rounded"] == f"{float(r['expected_clean']):.4f}"
        print(f"\nGolden check ({r['name']}): got {r['clean']:.8f}, expected {r['expected_clean']} -> {'PASS' if ok else 'FAIL'}")
    print("\nRunning benchmark (seeded synthetic universe)...")
    b = benchmark(args.n)
    print(json.dumps(b, indent=2))
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    (out / "evaluation.json").write_text(json.dumps({"sample": rows, "benchmark": b}, indent=2, default=str))
    print(f"\nWrote {out/'evaluation.json'}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="yubi_bond")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("evaluate", help="price the sample set + run benchmark")
    e.add_argument("--n", type=int, default=8000)
    e.add_argument("--out", default="out")
    e.set_defaults(fn=cmd_evaluate)
    s = sub.add_parser("serve", help="start the web UI")
    s.add_argument("--port", type=int, default=8000)
    s.set_defaults(fn=lambda a: __import__("yubi_bond.server", fromlist=["serve"]).serve(port=a.port))
    a = p.parse_args(argv)
    a.fn(a)


if __name__ == "__main__":
    main()
