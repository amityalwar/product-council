"""
Runs the council pipeline end to end and writes every intermediate artifact
to disk, so you can inspect exactly what each model said at each phase, not
just the final packet.

Two patterns borrowed from karpathy/llm-council (github.com/karpathy/llm-council,
reimplemented here rather than copied - that repo ships with no LICENSE file,
just an "inspiration" note, so treat the patterns as ideas, not source):
  - independent calls within a phase run concurrently via asyncio.gather,
    with graceful degradation if one provider fails, rather than one
    provider call after another and one failure taking down the run.
  - cross-review (phase 2) is anonymized: a reviewer sees "Plan A/B", not
    which model wrote it, so it can't favor or penalize a plan by provider
    reputation.

Phase 4 (synthesis) is intentionally NOT automated here. The council's job is
to produce a well-argued option set, a rubric scorecard, and an explicit
disagreement map - your job is to read decision_packet.md and make the call.
See the README for why, and for how to add an automated neutral-chair phase
4 instead if you'd rather have a fourth model make the call.
"""

import asyncio
import json
import time
from pathlib import Path

import yaml

from .providers import ClaudeProvider, OpenAIProvider, GeminiProvider
from .prompts import (
    build_research_prompt,
    build_review_prompt,
    build_rebuttal_prompt,
    build_full_context_summary,
    build_dissent_prompt,
)
from .schemas import REVIEW_REQUIRED_KEYS, REBUTTAL_REQUIRED_KEYS, DISSENT_REQUIRED_KEYS

PLAN_LABELS = ["Plan A", "Plan B", "Plan C", "Plan D", "Plan E"]


def extract_json(text: str) -> str:
    """Best-effort strip of markdown fences / stray prose around a JSON object."""
    text = text.strip()
    if text.startswith("```"):
        text = text.strip("`")
        if text.lower().startswith("json"):
            text = text[4:]
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end < start:
        return text
    return text[start : end + 1]


async def parse_json_strict_async(provider, system: str, user: str, required_keys: list,
                                   max_retries: int = 2) -> dict:
    last_err = None
    for attempt in range(max_retries + 1):
        raw = await provider.acomplete(system, user, use_web_search=False, max_tokens=2000)
        cleaned = extract_json(raw)
        try:
            data = json.loads(cleaned)
            missing = [k for k in required_keys if k not in data]
            if not missing:
                return data
            last_err = f"missing keys: {missing}"
        except json.JSONDecodeError as e:
            last_err = str(e)
        user = (
            user
            + f"\n\nYour previous response was invalid ({last_err}). "
            "Return ONLY valid JSON matching the schema. No prose, no markdown "
            "code fences, no missing keys."
        )
    raise RuntimeError(
        f"Could not get valid JSON from {provider.name} after {max_retries + 1} attempts: {last_err}"
    )


# Kept for run_redteam.py and anything calling this synchronously outside the
# async pipeline. Just runs the async version to completion.
def parse_json_strict(provider, system: str, user: str, required_keys: list,
                       max_retries: int = 2) -> dict:
    return asyncio.run(parse_json_strict_async(provider, system, user, required_keys, max_retries))


async def safe_call(coro, label: str):
    """Wrap an awaitable so one failure doesn't cancel the whole gather()."""
    try:
        result = await coro
        return label, result, None
    except Exception as e:  # noqa: BLE001 - deliberately broad, this is a resilience boundary
        return label, None, str(e)


def load_brief(path: str) -> dict:
    with open(path) as f:
        brief = yaml.safe_load(f)
    required = ["idea_summary", "context", "rubric", "deliverable_instructions"]
    missing = [k for k in required if k not in brief]
    if missing:
        raise ValueError(f"brief.yaml is missing required keys: {missing}")
    return brief


def compile_decision_packet(brief, research, reviews, rebuttals, dissents, failures) -> str:
    names = list(research.keys())
    lines = ["# Council decision packet", "", "## Idea", brief["idea_summary"], ""]

    if failures:
        lines.append("## Notes")
        for name, err in failures.items():
            lines.append(f"- **{name} failed and was excluded from this run**: {err}")
        lines.append("")

    lines.append(
        "## Rubric scorecard (as scored blind by the two peer reviewers of each plan)"
    )
    lines.append("")
    header = "| Rubric item | " + " | ".join(names) + " |"
    sep = "|---|" + "---|" * len(names)
    lines.append(header)
    lines.append(sep)
    for item in brief["rubric"]:
        row = [item["name"]]
        for author in names:
            scores = [
                r["rubric_scores"][item["name"]]["score"]
                for r in reviews
                if r["author"] == author and item["name"] in r["rubric_scores"]
            ]
            avg = round(sum(scores) / len(scores), 1) if scores else "n/a"
            row.append(str(avg))
        lines.append("| " + " | ".join(row) + " |")
    lines.append("")

    lines.append("## Where reviewers agreed something was weak")
    for r in reviews:
        lines.append(f"- **{r['reviewer']} on {r['author']}**: {r['weakest_claim']}")
    lines.append("")

    lines.append("## What each author conceded or defended")
    for author, r in rebuttals.items():
        lines.append(f"### {author}")
        for resp in r["responses"]:
            lines.append(f"- to {resp['to_reviewer']} ({resp['concede_or_defend']}): {resp['response']}")
        lines.append(f"- **revised plan notes**: {r['revised_plan_notes']}")
        lines.append("")

    lines.append("## Final rankings and dissents")
    for model, d in dissents.items():
        lines.append(f"### {model} ranks: {' > '.join(d['ranked_preference'])}")
        lines.append(f"- rationale: {d['recommendation_rationale']}")
        lines.append(f"- **dissent (what they'd still push back on)**: {d['dissent']}")
        lines.append("")

    lines.append("## Full original plans")
    for author, text in research.items():
        lines.append(f"### {author}")
        lines.append(text)
        lines.append("")

    return "\n".join(lines)


async def run_async(brief_path: str, outdir: str = "council_runs") -> Path:
    brief = load_brief(brief_path)
    all_providers = [ClaudeProvider(), OpenAIProvider(), GeminiProvider()]
    run_dir = Path(outdir) / f"run_{int(time.time())}"
    run_dir.mkdir(parents=True, exist_ok=True)
    failures = {}

    print("[phase 1] independent deep research (parallel)")
    sys_p, usr_p = build_research_prompt(brief)
    results = await asyncio.gather(
        *[safe_call(p.acomplete(sys_p, usr_p, use_web_search=True, max_tokens=6000), p.name)
          for p in all_providers]
    )
    research = {}
    providers = []
    for provider, (name, text, err) in zip(all_providers, results):
        if err is not None:
            print(f"  - {name} FAILED: {err}")
            failures[name] = err
            continue
        print(f"  - {name} done")
        research[name] = text
        providers.append(provider)
        (run_dir / f"phase1_{name}.md").write_text(text)

    if len(providers) < 2:
        raise RuntimeError(
            f"Only {len(providers)} of {len(all_providers)} providers succeeded at phase 1 "
            f"({failures}); a council needs at least two working models to cross-review."
        )

    # Anonymize authorship for the blind cross-review, in the order that
    # survived phase 1 (not the original provider order, since a failed
    # provider leaves a gap).
    label_of = {name: PLAN_LABELS[i] for i, name in enumerate(research)}
    author_of_label = {label: name for name, label in label_of.items()}

    print("[phase 2] structured blind cross-review")
    review_tasks, review_meta = [], []
    for reviewer in providers:
        for author_name, author_text in research.items():
            if author_name == reviewer.name:
                continue
            sys_p, usr_p = build_review_prompt(brief, label_of[author_name], author_text)
            review_tasks.append(
                safe_call(
                    parse_json_strict_async(reviewer, sys_p, usr_p, REVIEW_REQUIRED_KEYS),
                    f"{reviewer.name}->{author_name}",
                )
            )
            review_meta.append((reviewer.name, author_name))
    review_results = await asyncio.gather(*review_tasks)
    reviews = []
    for (reviewer_name, author_name), (label, data, err) in zip(review_meta, review_results):
        if err is not None:
            print(f"  - {label} FAILED: {err}")
            failures[label] = err
            continue
        data["reviewer"] = reviewer_name
        data["author"] = author_name
        reviews.append(data)
    (run_dir / "phase2_reviews.json").write_text(json.dumps(reviews, indent=2))

    print("[phase 3] rebuttal (parallel)")
    rebuttal_tasks = []
    for author in providers:
        own_reviews = [r for r in reviews if r["author"] == author.name]
        sys_p, usr_p = build_rebuttal_prompt(brief, research[author.name], own_reviews)
        rebuttal_tasks.append(
            safe_call(parse_json_strict_async(author, sys_p, usr_p, REBUTTAL_REQUIRED_KEYS), author.name)
        )
    rebuttal_results = await asyncio.gather(*rebuttal_tasks)
    rebuttals = {}
    for name, data, err in rebuttal_results:
        if err is not None:
            print(f"  - {name} rebuttal FAILED: {err}")
            failures[f"{name} rebuttal"] = err
            continue
        rebuttals[name] = data
    (run_dir / "phase3_rebuttals.json").write_text(json.dumps(rebuttals, indent=2))

    print("[phase 5] dissent capture and ranking (parallel)")
    full_context = build_full_context_summary(brief, research, reviews, rebuttals)
    dissent_tasks = []
    for p in providers:
        sys_p, usr_p = build_dissent_prompt(brief, full_context, exclude=p.name)
        dissent_tasks.append(
            safe_call(parse_json_strict_async(p, sys_p, usr_p, DISSENT_REQUIRED_KEYS), p.name)
        )
    dissent_results = await asyncio.gather(*dissent_tasks)
    dissents = {}
    for name, data, err in dissent_results:
        if err is not None:
            print(f"  - {name} dissent FAILED: {err}")
            failures[f"{name} dissent"] = err
            continue
        dissents[name] = data
    (run_dir / "phase5_dissents.json").write_text(json.dumps(dissents, indent=2))

    packet = compile_decision_packet(brief, research, reviews, rebuttals, dissents, failures)
    packet_path = run_dir / "decision_packet.md"
    packet_path.write_text(packet)

    print(f"\nDone. Read {packet_path} - that's phase 4, and it's yours.")
    return run_dir


def run(brief_path: str, outdir: str = "council_runs") -> Path:
    """Sync entry point kept for convenience (e.g. import from a notebook)."""
    return asyncio.run(run_async(brief_path, outdir))
