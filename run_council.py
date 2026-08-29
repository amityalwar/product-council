#!/usr/bin/env python3
"""
Usage:
    python run_council.py brief.yaml
    python run_council.py brief.yaml --outdir council_runs
"""

import argparse

from dotenv import load_dotenv

from council.orchestrator import run


def main():
    load_dotenv()
    ap = argparse.ArgumentParser(description="Run a product idea through the LLM council.")
    ap.add_argument("brief", help="Path to your brief.yaml (see brief.example.yaml)")
    ap.add_argument("--outdir", default="council_runs", help="Where to write run artifacts")
    args = ap.parse_args()
    run(args.brief, args.outdir)


if __name__ == "__main__":
    main()
