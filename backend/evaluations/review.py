"""Independent Module 8B run. Never write to the original Module 8 report paths."""
import argparse
from datetime import datetime, timezone
import json
import logging

from backend.app.config import ROOT, DatabaseSettings, dataset_path
from backend.app.database import isolated_test_engine
from backend.app.main import create_app
from backend.tests.server import live_server
from .report import sanitize, summarize
from .rubric import load, Oracle
from .run import run_case


def read(name):
    return json.loads((ROOT/"docs"/name).read_text(encoding="utf8"))


def score(row, oracle):
    result = sanitize(row)
    result["routes"] = row["routes"]
    result["attempts"] = row["attempts"]
    result["live_success"] = result["success"]
    if (not row["model_calls"] and not row["error"] and row["verified_turns"]
            and row["routes"] == ["deterministic"] * len(row["turn_ms"])):
        result["completed"] = True
        result["outcome"], result["success"] = oracle.classify(row, allow_deterministic=True)
        result["execution"] = "deterministic"
    elif row["model_calls"]:
        result["execution"] = "mixed" if "deterministic" in row["routes"] else "model"
    else:
        result["execution"] = "incomplete"
    return result


def compare(before, rows, ids):
    old = [r for r in before if r["id"] in ids]
    new = [r for r in rows if r["id"] in ids]
    if [r["id"] for r in old] != ids or [r["id"] for r in new] != ids:
        raise ValueError("Incomplete comparison")
    return {"ids": ids, "before": summarize(old), "after": summarize(new),
            "live_passes": sum(r["live_success"] for r in new),
            "deterministic_passes": sum(r["success"] and r["execution"] == "deterministic" for r in new),
            "new_passes": [b["id"] for a,b in zip(old,new) if not a["success"] and b["success"]],
            "new_failures": [b["id"] for a,b in zip(old,new) if a["success"] and not b["success"]]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--failures-only", action="store_true")
    selection.add_argument("--ids", nargs="+", type=int, help="Targeted checks in original dataset order")
    args = parser.parse_args()
    args.prompt_trial = False
    logging.disable(logging.CRITICAL)
    baseline = read("evaluation.json")
    before = baseline["cases"]
    for setting in ("gap", "timeout", "model"):
        setattr(args, setting, baseline["plan"][setting])
    cases, restaurants, dishes, digest = load(dataset_path())
    if digest != baseline["plan"]["dataset_sha256"]:
        raise ValueError("Different catalogue")
    failures = [r["id"] for r in before if not r["success"]]
    ids = failures if args.failures_only else baseline["plan"]["ids"]
    groups = {"failures": failures}
    if args.ids:
        ids = [key for key in baseline["plan"]["ids"] if key in args.ids]
        if len(ids) != len(args.ids):
            parser.error("Use unique IDs from the original evaluation")
        groups = {"targeted": ids}
    elif not args.failures_only:
        groups.update(full=ids, prior_trial=read("prompt_trial.json")["plan"]["ids"])
    start = datetime.now(timezone.utc)
    folder = ROOT/"scratch"/"evaluations"/start.strftime("%Y%m%dT%H%M%SZ")
    folder.mkdir(parents=True)
    plan = dict(started=start.isoformat(), model=args.model, ids=ids, groups=groups,
                dataset_sha256=digest, gap=args.gap, timeout=args.timeout)
    (folder/"plan.json").write_text(json.dumps(plan, indent=2), encoding="utf8")
    print(folder.name, "preselected", groups, flush=True)
    engine = isolated_test_engine(DatabaseSettings())
    app = create_app(engine=engine)
    pace, rows = [0], []
    with live_server(app) as url, (folder/"cases.jsonl").open("x", encoding="utf8") as out:
        settings = app.state.genie_settings
        settings.genie_mcp_url = url+"/mcp"
        settings.gemini_model = args.model
        settings.gemini_fallback_models = ()  # Same single model as the baseline.
        if not settings.gemini_api_key:
            raise RuntimeError("Missing provider configuration")
        for case in cases:
            if case["id"] not in ids:
                continue
            oracle = Oracle(case, restaurants, dishes)
            row = run_case(app, url, oracle, args, pace)
            print(json.dumps(row), file=out, flush=True)
            result = score(row, oracle)
            rows.append(result)
            print(row["id"], result["execution"], result["outcome"], row["provider_errors"], flush=True)
    comparison = {key: compare(before, rows, group) for key, group in groups.items()}
    payload = dict(plan=plan, cases=rows, comparisons=comparison)
    (folder/"review.json").write_text(json.dumps(payload, indent=2)+"\n", encoding="utf8")
    print("Results", folder.name, summarize(rows), flush=True)


if __name__ == "__main__":
    main()

