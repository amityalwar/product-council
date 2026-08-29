#!/usr/bin/env python3
"""
Phase 6: one adversarial pre-mortem pass against the plan you actually chose
after reading the decision packet. Deliberately separate from the main
pipeline - this only makes sense to run once, against your final pick, not
against all three candidate plans.

Usage:
    python run_redteam.py chosen_plan.md
"""

import argparse
import asyncio
from pathlib import Path

from dotenv import load_dotenv

from council.providers import ClaudeProvider, OpenAIProvider, GeminiProvider
from council.prompts import build_redteam_prompt
from council.orchestrator import parse_json_strict_async, safe_call
from council.schemas import REDTEAM_REQUIRED_KEYS


def compile_redteam_report(plan_path: str, results: dict) -> str:
    lines = [f"# Pre-mortem: {plan_path}", ""]
    for model, data in results.items():
        lines.append(f"## {model}")
        lines.append(f"**Single biggest risk**: {data['single_biggest_risk']}")
        lines.append("")
        for fm in data["failure_modes"]:
            lines.append(
                f"- **{fm['cause']}** (likelihood: {fm['likelihood']}, "
                f"severity: {fm['severity']})\n"
                f"  - early warning sign: {fm['early_warning_signal']}"
            )
        lines.append("")
    return "\n".join(lines)


async def run_redteam(plan_file: str):
    plan_text = Path(plan_file).read_text()
    providers = [ClaudeProvider(), OpenAIProvider(), GeminiProvider()]

    print("[redteam] running pre-mortem across all providers (parallel)...")
    sys_p, usr_p = build_redteam_prompt(plan_text)
    tasks = [
        safe_call(parse_json_strict_async(p, sys_p, usr_p, REDTEAM_REQUIRED_KEYS), p.name)
        for p in providers
    ]
    outcomes = await asyncio.gather(*tasks)

    results = {}
    for name, data, err in outcomes:
        if err is not None:
            print(f"  - {name} FAILED: {err}")
            continue
        results[name] = data

    if not results:
        raise RuntimeError("All providers failed the red-team pass; check API keys and model names.")

    out_path = Path(plan_file).with_name(Path(plan_file).stem + "_premortem.md")
    out_path.write_text(compile_redteam_report(plan_file, results))
    print(f"\nDone. {out_path}")


def main():
    load_dotenv()
    ap = argparse.ArgumentParser(description="Run a single adversarial pre-mortem on a chosen plan.")
    ap.add_argument("plan_file", help="Path to a text/markdown file containing the final plan")
    args = ap.parse_args()
    asyncio.run(run_redteam(args.plan_file))


if __name__ == "__main__":
    main()
