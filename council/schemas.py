"""
Schemas for the structured phases (2, 3, 5) and the standalone red-team pass.

These are intentionally plain dicts checked for required-key presence rather
than full JSON Schema validation, so the pipeline has one fewer dependency
and one fewer place to break. If you want hard guarantees instead of
retry-on-failure, swap the relevant provider call to that provider's native
structured-output feature (Claude's output_format, OpenAI's json_schema
response format, Gemini's response_schema) - the prompts below already state
the shape precisely enough to feed into any of those directly.
"""

REVIEW_REQUIRED_KEYS = [
    "rubric_scores",
    "strongest_claim",
    "weakest_claim",
    "biggest_unstated_assumption",
    "missing_considerations",
    "would_change",
]

REVIEW_EXAMPLE = """{
  "rubric_scores": {
    "market_size": {"score": 4, "rationale": "one sentence"},
    "feasibility": {"score": 3, "rationale": "one sentence"}
  },
  "strongest_claim": "the single most convincing point in this plan",
  "weakest_claim": "the single least convincing point in this plan",
  "biggest_unstated_assumption": "what the plan quietly assumes without justifying",
  "missing_considerations": ["thing it should have addressed", "another thing"],
  "would_change": "the one change that would most improve this plan"
}"""

REBUTTAL_REQUIRED_KEYS = ["responses", "revised_plan_notes"]

REBUTTAL_EXAMPLE = """{
  "responses": [
    {
      "to_reviewer": "GPT",
      "concede_or_defend": "concede",
      "response": "one or two sentences responding to that specific critique"
    }
  ],
  "revised_plan_notes": "what you'd actually change in the plan given the critiques, or why nothing changes"
}"""

DISSENT_REQUIRED_KEYS = ["ranked_preference", "recommendation_rationale", "dissent"]

DISSENT_EXAMPLE = """{
  "ranked_preference": ["Claude", "Gemini", "GPT"],
  "recommendation_rationale": "why you'd rank them this way given everything you've now seen",
  "dissent": "what you would still push back on, even in your top-ranked plan"
}"""

REDTEAM_REQUIRED_KEYS = ["failure_modes", "single_biggest_risk"]

REDTEAM_EXAMPLE = """{
  "failure_modes": [
    {
      "cause": "what specifically kills the plan in this scenario",
      "likelihood": "low|medium|high",
      "severity": "low|medium|high",
      "early_warning_signal": "what you'd see 2-3 months in if this were happening"
    }
  ],
  "single_biggest_risk": "the one failure mode above you'd actually lose sleep over"
}"""
