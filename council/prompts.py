"""
Phase prompt builders. Each returns (system_prompt, user_prompt).

Keeping these as plain string templates (rather than a templating library)
so they're easy to read and edit directly - this is the layer you'll want
to tune most as you run real ideas through the council.
"""

from .schemas import REVIEW_EXAMPLE, REBUTTAL_EXAMPLE, DISSENT_EXAMPLE, REDTEAM_EXAMPLE


def _rubric_block(brief: dict) -> str:
    lines = []
    for item in brief["rubric"]:
        lines.append(f"- {item['name']}: {item['description']}")
    return "\n".join(lines)


def build_research_prompt(brief: dict):
    system = (
        "You are one independent researcher on a panel of three, each using a "
        "different model. You do not know what the other two will produce and "
        "should not try to guess or hedge toward a consensus answer. Give your "
        "own best, fully-committed plan. Use web search for anything about the "
        "current market, competitors, or pricing rather than relying on "
        "training knowledge alone."
    )
    user = f"""IDEA
{brief['idea_summary']}

CONTEXT AND CONSTRAINTS
{brief['context']}

EVALUATION RUBRIC (your plan will later be scored against these; you don't
need to reference them explicitly, but a strong plan addresses all of them)
{_rubric_block(brief)}

WHAT TO PRODUCE
{brief['deliverable_instructions']}"""
    return system, user


def build_review_prompt(brief: dict, author_label: str, author_text: str):
    """
    author_label is an anonymized label like "Plan B", never the real model
    name. The orchestrator maps it back to the real author after the call.
    This follows karpathy/llm-council's anonymized peer-review pattern: a
    reviewer who knows which provider wrote what can favor or penalize a
    plan by reputation rather than content. Hiding the label doesn't fully
    defeat this (writing style can still leak identity), but it removes the
    easy version of the bias.
    """
    system = (
        "You are reviewing a peer's plan as part of a structured, blind "
        "cross-review. You are not told which model produced this plan, and "
        "should not try to guess - evaluate it strictly on its content. Your "
        "job is to find real weaknesses and gaps, not to be agreeable. Score "
        "honestly - a reviewer who rates everything highly is not useful. "
        "Respond with ONLY a single JSON object, no prose before or after "
        "it, no markdown code fences."
    )
    user = f"""ORIGINAL IDEA AND RUBRIC
{brief['idea_summary']}

RUBRIC (use these exact names as keys in rubric_scores, score 1-5)
{_rubric_block(brief)}

PLAN UNDER REVIEW ({author_label})
{author_text}

Return a JSON object with exactly this shape:
{REVIEW_EXAMPLE}"""
    return system, user


def build_rebuttal_prompt(brief: dict, own_research: str, own_reviews: list):
    reviews_block = "\n\n".join(
        f"--- Review from {r['reviewer']} ---\n"
        f"strongest_claim: {r['strongest_claim']}\n"
        f"weakest_claim: {r['weakest_claim']}\n"
        f"biggest_unstated_assumption: {r['biggest_unstated_assumption']}\n"
        f"missing_considerations: {r['missing_considerations']}\n"
        f"would_change: {r['would_change']}\n"
        f"rubric_scores: {r['rubric_scores']}"
        for r in own_reviews
    )
    system = (
        "This is your own plan being critiqued by two peer reviewers. Respond "
        "honestly - concede points that are actually correct rather than "
        "defending everything. A rebuttal that concedes nothing is not "
        "credible. Respond with ONLY a single JSON object, no prose before or "
        "after it, no markdown code fences."
    )
    user = f"""YOUR ORIGINAL PLAN
{own_research}

CRITIQUES FROM YOUR TWO PEER REVIEWERS
{reviews_block}

Return a JSON object with exactly this shape:
{REBUTTAL_EXAMPLE}"""
    return system, user


def build_full_context_summary(brief, research, reviews, rebuttals) -> str:
    parts = [f"IDEA\n{brief['idea_summary']}\n"]
    for name, text in research.items():
        parts.append(f"=== {name}'s original plan ===\n{text}\n")
    for r in reviews:
        parts.append(
            f"=== {r['reviewer']} reviewing {r['author']} ===\n"
            f"scores: {r['rubric_scores']}\n"
            f"weakest_claim: {r['weakest_claim']}\n"
            f"would_change: {r['would_change']}\n"
        )
    for name, r in rebuttals.items():
        parts.append(f"=== {name}'s rebuttal ===\n{r['revised_plan_notes']}\n")
    return "\n".join(parts)


def build_dissent_prompt(brief: dict, full_context: str, exclude: str):
    system = (
        "You have now seen all three plans, every cross-review, and every "
        "rebuttal. Rank the three approaches (including your own - do not "
        "assume yours is best just because it's yours). Critically, state a "
        "genuine dissent: something you would still push back on even in the "
        "plan you rank first. A dissent that says 'I have no concerns' is not "
        "acceptable - if you truly have none, name the concern you'd have if "
        "you were forced to find one. Respond with ONLY a single JSON object, "
        "no prose before or after it, no markdown code fences."
    )
    user = f"""FULL RECORD OF THE COUNCIL SESSION
{full_context}

Return a JSON object with exactly this shape (ranked_preference is a list of
the three model names, best first):
{DISSENT_EXAMPLE}"""
    return system, user


def build_redteam_prompt(plan_text: str):
    system = (
        "You are running a single adversarial pre-mortem. Assume the plan "
        "given to you has already failed. Work backward to the most likely "
        "causes. Be specific and concrete, not generic ('execution risk' is "
        "not an acceptable answer on its own). Respond with ONLY a single "
        "JSON object, no prose before or after it, no markdown code fences."
    )
    user = f"""THE PLAN (assume this failed within 12 months)
{plan_text}

Return a JSON object with exactly this shape:
{REDTEAM_EXAMPLE}"""
    return system, user
