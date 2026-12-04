"""Regression gate: compare eval_results.json to thresholds + baseline.

Usage:
  python -m evals.gate --results eval_results.json            # check, exit 1 on regression
  python -m evals.gate --results eval_results.json --update-baseline
  python -m evals.gate --results eval_results.json --report report.md
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).parent


def aggregate(results: list[dict]) -> dict:
    scores = defaultdict(list)
    for case in results:
        for m in case.get("metrics", []):
            if m.get("score") is not None:
                scores[m["name"]].append(m["score"])
    means = {k: sum(v) / len(v) for k, v in scores.items()}
    n = len(results)
    pass_rate = sum(1 for c in results if c.get("success")) / n if n else 0.0
    return {"metrics": means, "case_pass_rate": pass_rate, "cases": n}


def check(agg: dict, thresholds: dict, baseline: dict | None) -> tuple[list[dict], bool]:
    rows, ok = [], True
    for name, cfg in thresholds["metrics"].items():
        score = agg["metrics"].get(name)
        base = (baseline or {}).get("metrics", {}).get(name)
        problems = []
        if score is None:
            problems.append("metric missing from results")
        else:
            if score < cfg["floor"]:
                problems.append(f"below floor {cfg['floor']:.2f}")
            if base is not None and base - score > cfg["max_drop"]:
                problems.append(f"dropped {base - score:.3f} vs baseline {base:.3f}")
        status = "FAIL" if problems else "PASS"
        ok &= not problems
        rows.append({"name": name, "score": score, "baseline": base, "floor": cfg["floor"],
                     "target": cfg.get("target"), "status": status, "problems": problems})
    min_rate = thresholds.get("min_case_pass_rate", 0.0)
    if agg["case_pass_rate"] < min_rate:
        ok = False
        rows.append({"name": "Case pass rate", "score": agg["case_pass_rate"], "baseline": (baseline or {}).get("case_pass_rate"),
                     "floor": min_rate, "target": None, "status": "FAIL",
                     "problems": [f"below {min_rate:.2f}"]})
    else:
        rows.append({"name": "Case pass rate", "score": agg["case_pass_rate"], "baseline": (baseline or {}).get("case_pass_rate"),
                     "floor": min_rate, "target": None, "status": "PASS", "problems": []})
    return rows, ok


def fmt(x):
    return "-" if x is None else f"{x:.3f}"


def render(rows: list[dict], agg: dict, ok: bool) -> str:
    out = [f"# PaperLens evaluation gate: {'PASSED' if ok else 'FAILED'}", "",
           f"Cases evaluated: {agg['cases']}", "",
           "| Metric | Score | Baseline | Floor | Target | Status |", "|---|---|---|---|---|---|"]
    for r in rows:
        note = f" ({'; '.join(r['problems'])})" if r["problems"] else ""
        out.append(f"| {r['name']} | {fmt(r['score'])} | {fmt(r['baseline'])} | {r['floor']:.2f} | {fmt(r['target'])} | {r['status']}{note} |")
    return "\n".join(out) + "\n"


def main(argv=None) -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--results", default="eval_results.json")
    p.add_argument("--thresholds", default=str(HERE / "thresholds.json"))
    p.add_argument("--baseline", default=str(HERE / "baseline.json"))
    p.add_argument("--report", default=None)
    p.add_argument("--update-baseline", action="store_true")
    a = p.parse_args(argv)

    results = json.loads(Path(a.results).read_text(encoding="utf-8"))
    if not results:
        print("No eval results found.", file=sys.stderr)
        return 1
    agg = aggregate(results)
    if a.update_baseline:
        Path(a.baseline).write_text(json.dumps(agg, indent=2), encoding="utf-8")
        print(f"Baseline written to {a.baseline}")
        return 0
    thresholds = json.loads(Path(a.thresholds).read_text(encoding="utf-8"))
    bp = Path(a.baseline)
    baseline = json.loads(bp.read_text(encoding="utf-8")) if bp.exists() else None
    rows, ok = check(agg, thresholds, baseline)
    text = render(rows, agg, ok)
    print(text)
    if a.report:
        Path(a.report).write_text(text, encoding="utf-8")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
