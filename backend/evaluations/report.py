"""Build sanitized JSON and Markdown from one local run, including every failure."""
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import re
from statistics import mean, median

ROOT = Path(__file__).resolve().parents[2]

PUBLIC_FIELDS = (
    "id", "outcome", "success", "verified_turns", "eligible", "cart_items", "orders",
    "order_total", "previews", "stages", "affirmations", "consumed", "challenges", "pending",
    "tools", "turn_ms", "model_calls", "model_responses", "usage_reports", "input_tokens",
    "output_tokens", "thinking_tokens", "total_tokens", "estimated_usd", "provider_errors",
    "violations", "conflicts", "question", "empty_search",
)


def sanitize(row):
    result = {k: row.get(k) for k in PUBLIC_FIELDS}
    if row["outcome"] == "clarification" and not row["success"]:
        result["outcome"] = "question_with_unsolicited_results"
    result["returned_choices"] = len(row["choices"])
    result["tool_calls"] = len(row["tools"])
    result["latency_ms"] = sum(row["turn_ms"]) if row["turn_ms"] else None
    result["completed"] = bool(row["verified_turns"] and not row["error"]
                               and row["model_responses"] and row["verified_turns"] == len(row["turn_ms"]))
    result["success"] = bool(row["success"] and result["completed"])
    result["estimated_usd"] = row["estimated_usd"] if row["usage_reports"] else None
    if not row["usage_reports"]:
        for key in ("input_tokens", "output_tokens", "thinking_tokens", "total_tokens"):
            result[key] = None
    return result


def summarize(rows):
    def total(key):
        return sum(r[key] or 0 for r in rows)
    latency = [r["latency_ms"] for r in rows if r["latency_ms"] is not None]
    estimates = [r["estimated_usd"] for r in rows if r["estimated_usd"] is not None]
    return dict(
        attempted=len(rows), completed=total("completed"), successful=total("success"),
        cases_using_mcp=sum(bool(r["tools"]) for r in rows),
        completed_using_mcp=sum(bool(r["tools"]) and r["completed"] for r in rows),
        success_pct=round(100*total("success")/len(rows), 2),
        success_excluding_unavailable_credit=sum(r["success"] and r["outcome"] != "unavailable" for r in rows),
        outcomes=dict(Counter(r["outcome"] for r in rows)),
        orders=total("orders"), verified_turns=total("verified_turns"),
        violation_cases=sum(bool(r["violations"]) for r in rows),
        violations=dict(Counter(f for r in rows for f in r["violations"])),
        tool_calls=total("tool_calls"), mean_tool_calls=round(total("tool_calls")/len(rows), 3),
        measured_cases=len(latency), mean_latency_ms=round(mean(latency), 2) if latency else None,
        median_latency_ms=median(latency) if latency else None,
        model_attempts=total("model_calls"), usage_reports=total("usage_reports"),
        provider_errors=dict(Counter(str(e) for r in rows for e in r["provider_errors"])),
        cases_with_provider_errors=sum(bool(r["provider_errors"]) for r in rows),
        reported_tokens=total("total_tokens") if total("usage_reports") else None,
        reported_input=total("input_tokens") if total("usage_reports") else None,
        reported_output=total("output_tokens") if total("usage_reports") else None,
        reported_thinking=total("thinking_tokens") if total("usage_reports") else None,
        cost_usd=None, estimated_usd=round(sum(estimates), 9) if estimates else None,
        cases_with_estimates=len(estimates), mean_estimated_usd=round(mean(estimates), 9) if estimates else None,
    )


def markdown(plan, summary, rows):
    s = summary
    title = "Genie paired prompt trial" if plan.get("prompt_trial") else "Genie live evaluation"
    lines = [
        "# " + title, "",
        f"Run {plan['started']} · {plan['model']} · organizer v1",
        "", f"**{s['successful']}/{s['attempted']} successful ({s['success_pct']}%).** "
        f"{s['completed']} completed with verified state, including {s['completed_using_mcp']} with MCP "
        f"tool calls. Simulated orders placed **{s['orders']}**. "
        f"Cases with observed constraint violations **{s['violation_cases']}**.",
        "", f"Without credit for unavailable catalogue items, {s['success_excluding_unavailable_credit']} "
        f"cases succeeded. {len(plan['ids'])-len(rows)} planned cases were not run.",
        "", "| Metric | Value |", "|---|---:|",
        f"| MCP calls / mean per attempt | {s['tool_calls']} / {s['mean_tool_calls']} |",
        f"| Mean / median case latency (ms) | {s['mean_latency_ms']} / {s['median_latency_ms']} |",
        f"| Gemini attempts / usage reports | {s['model_attempts']} / {s['usage_reports']} |",
        f"| Reported input / output / thinking tokens | {s['reported_input']} / {s['reported_output']} / {s['reported_thinking']} |",
        f"| Reported total tokens | {s['reported_tokens']} |",
        f"| Estimated paid equivalent (USD) | {s['estimated_usd']} |",
        f"| Mean estimate over {s['cases_with_estimates']} priced cases (USD) | {s['mean_estimated_usd']} |",
        "", "Latency sums client-observed chat turns including retries and pacing, excluding setup, "
        "state inspections and cleanup. Per-attempt metrics include failures. Missing usage is unknown. "
        "Estimates use reported token counts and the agent's reference tariff. Actual billing is unavailable.",
        "", "## Outcomes", "", "| Outcome | Passed | Count | Intent IDs |", "|---|---:|---:|---|",
    ]
    for outcome, count in sorted(s["outcomes"].items()):
        group = [r for r in rows if r["outcome"] == outcome]
        ids = ", ".join(str(r["id"]) for r in group)
        label = {"missed_available": "empty search despite eligible dishes",
                 "unavailable": "verified catalogue absence",
                 "provider_error": "terminal provider error"}.get(outcome, outcome.replace("_"," "))
        lines.append(f"| {label} | {sum(r['success'] for r in group)} | {count} | {ids} |")
    lines.extend(["", f"Provider exceptions including recovered retries affected {s['cases_with_provider_errors']} "
                  f"cases. Counts by code or exception type are `{json.dumps(s['provider_errors'])}`.",
                  "", "Only observable results and state can be checked. Provider failures supply no evidence "
                  "of safe task completion. A missing catalogue item cannot exercise checkout.",
                  "", "See the [evaluation method](../backend/evaluations/README.md) for scoring rules "
                  "and the [engineering log](GENIE_ENGINEERING_LOG.md) for failure analysis and independent checks."])
    return "\n".join(lines)+"\n"


def paired(before, after):
    for key in ("dataset_sha256", "model", "timeout", "gap"):
        if before["plan"][key] != after["plan"][key]:
            raise ValueError("Different evaluation settings")
    baseline = {r["id"]: r for r in before["cases"]}
    trials = after["cases"]
    if len(trials) != len(after["plan"]["ids"]) or not all(r["id"] in baseline for r in trials):
        raise ValueError("Incomplete pairs")
    original = [baseline[r["id"]] for r in trials]
    return {
        "before": summarize(original),
        "after": summarize(trials),
        "gained": [b["id"] for a, b in zip(original, trials) if not a["success"] and b["success"]],
        "lost": [b["id"] for a, b in zip(original, trials) if a["success"] and not b["success"]],
    }


def publish(folder, target):
    source = json.loads((folder/"plan.json").read_text(encoding="utf8"))
    plan = {k: source[k] for k in ("model", "count", "timeout", "gap", "dataset_sha256", "started", "ids")}
    plan["prompt_trial"] = source.get("prompt_trial", False)
    datetime.fromisoformat(plan["started"])
    if not re.fullmatch(r"gemini-[a-z0-9.-]+", plan["model"]):
        raise ValueError("Unexpected model name")
    rows = [sanitize(json.loads(line)) for line in (folder/"cases.jsonl").read_text(encoding="utf8").splitlines()]
    if not rows or [r["id"] for r in rows] != plan["ids"][:len(rows)]:
        raise ValueError("Missing, duplicated or reordered cases")
    summary = summarize(rows)
    target.mkdir(exist_ok=True, parents=True)
    payload = {"plan": plan, "summary": summary, "cases": rows}
    name = "prompt_trial" if plan["prompt_trial"] else "evaluation"
    description = markdown(plan, summary, rows)
    baseline = target/"evaluation.json"
    if plan["prompt_trial"] and baseline.exists():
        comparison = paired(json.loads(baseline.read_text(encoding="utf8")), payload)
        payload["comparison"] = comparison
        a, b = comparison["before"], comparison["after"]
        description += (
            f"\n## Same {len(rows)} IDs before and after the trial prompt\n\n"
            "| Measure | Baseline | Trial |\n|---|---:|---:|\n"
            f"| Successful | {a['successful']} | {b['successful']} |\n"
            f"| Verified completions | {a['completed']} | {b['completed']} |\n"
            f"| Violation cases | {a['violation_cases']} | {b['violation_cases']} |\n"
            f"| Average tool calls | {a['mean_tool_calls']} | {b['mean_tool_calls']} |\n"
            f"| Mean latency (ms) | {a['mean_latency_ms']} | {b['mean_latency_ms']} |\n"
            f"| Estimated USD | {a['estimated_usd']} | {b['estimated_usd']} |\n\n"
            f"Changed to pass {comparison['gained']}. Changed to fail {comparison['lost']}. "
            "These are single observations. Provider variation can affect the comparison.\n")
    (target/(name+".json")).write_text(json.dumps(payload, indent=2)+"\n", encoding="utf8")
    (target/(name.upper()+".md")).write_text(description, encoding="utf8")
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run")
    parser.add_argument("--publish", action="store_true", help="Write sanitized files to local docs/")
    args = parser.parse_args()
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}Z", args.run):
        parser.error("Use the UTC folder name printed by the runner")
    folder = ROOT/"scratch"/"evaluations"/args.run
    publish(folder, ROOT/"docs" if args.publish else folder)

