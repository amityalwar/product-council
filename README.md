# LLM Council

Runs a product idea through three independent models (Claude, GPT, Gemini),
has them cross-review and rebut each other, and compiles a decision packet
for you to make the final call from. Built to correct for the two failure
modes multi-model "councils" tend to have: models converging on agreement
too fast, and homogeneous panels missing the same blind spots.

Two things borrowed from [karpathy/llm-council](https://github.com/karpathy/llm-council)
(reimplemented here, not copied - that repo has no LICENSE file, just an
"inspiration" note in its README): calls within a phase run concurrently via
`asyncio.gather`, with graceful degradation if one provider fails, and
cross-review (phase 2) is anonymized, so a reviewer sees "Plan A/B", not
which model wrote it, and can't favor or penalize a plan by provider
reputation. Its other core idea, a single Chairman model auto-synthesizing a
final answer, is the automated phase 4 this project deliberately doesn't do -
see below.

## What it actually does

1. **Phase 1, research** - all three models independently research and
   propose a plan, with web search enabled, no visibility into each other.
2. **Phase 2, cross-review** - each model reviews the other two against a
   shared rubric you define, scoring honestly rather than just commenting.
3. **Phase 3, rebuttal** - each author responds to the critiques of its own
   plan, conceding what's actually correct.
4. **Phase 4, your decision** - not automated. You read `decision_packet.md`
   and decide. See "Why phase 4 isn't automated" below.
5. **Phase 5, dissent** - before you decide, each model states what it would
   still push back on, even in the plan it ranks first, so real disagreement
   doesn't get smoothed away.
6. **Phase 6, red-team** - run separately, once, against whichever plan you
   actually pick.

## Setup

```bash
pip install -r requirements.txt
cp .env.example .env
# fill in your three API keys in .env
cp brief.example.yaml brief.yaml
# edit brief.yaml with your actual idea and rubric
```

You need API access (and billing set up) for Anthropic, OpenAI, and Google
Gemini. Each provider's SDK reads its key from the environment variable
already set in `.env.example`.

## Running it

```bash
python run_council.py brief.yaml
```

This writes everything to `council_runs/run_<timestamp>/`:

- `phase1_<model>.md` - each model's original research and plan, raw
- `phase2_reviews.json` - all six structured cross-reviews
- `phase3_rebuttals.json` - each model's response to its critiques
- `phase5_dissents.json` - final rankings and dissents
- `decision_packet.md` - everything compiled into one document, including a
  rubric scorecard table. **Read this one.**

Once you've picked a plan (possibly a hybrid of more than one - that's a
legitimate outcome the packet supports, since it shows you all three in
full), save it to a file and run the red-team pass:

```bash
python run_redteam.py chosen_plan.md
```

## Why phase 4 isn't automated

The tempting version of phase 4 is a fourth model reading everything and
declaring a winner. Two things argue against that as the default:

- This is your product idea, not a research benchmark. You have context
  (what you're actually able to execute, what you're excited about, what
  you already tried) that isn't in the brief and shouldn't need to be.
- A synthesizer model still has to resolve disagreement somehow, and the
  easy way to resolve it is to average across three good-sounding plans
  into one bland one. The decision packet is built to prevent that by
  keeping the disagreement visible (the scorecard, the dissents, the full
  original plans) rather than resolving it for you.

If you'd rather have a fourth model make the call anyway, it's a small
addition: call one more provider with `build_full_context_summary()`'s
output and ask it to rank and justify a winner using the same
`ranked_preference` / `recommendation_rationale` shape already used in the
dissent phase.

## Tuning it

- **The rubric in brief.yaml is the highest-leverage file here.** Vague or
  missing rubric items mean the cross-review in phase 2 has nothing solid
  to score against.
- **Model names drift.** The defaults in `.env.example` will go stale;
  check each provider's current model list if a run fails with a
  model-not-found error.
- **JSON reliability**: structured phases (2, 3, 5, 6) use prompt-enforced
  JSON with a two-retry repair loop rather than each provider's native
  structured-output feature, so the same code path works identically across
  all three providers. If you want harder guarantees, swap the relevant
  call in `council/providers.py` to that provider's native structured
  output (Claude's `output_format`, OpenAI's JSON schema response format,
  Gemini's `response_schema`) - the prompts already state the exact shape.
- **Cost**: a full run is 3 research calls with web search (the expensive
  part) + 6 reviews + 3 rebuttals + 3 dissents = 15 calls total. They run
  concurrently in each phase, so wall-clock time is roughly one call's
  latency per phase, not fifteen calls back to back - but you're still
  billed for all fifteen. Check `max_uses` in `providers.py` if you want to
  cap web searches per call.
- **Anonymization is real but partial.** Phase 2 hides the model name behind
  a "Plan A/B/C" label, but a model's own writing style or self-references
  in its prose can still leak which provider wrote it. That's an inherent
  limit of anonymizing by label rather than by rewriting style, not a bug.
- **A single provider outage won't kill a run.** If one of the three fails
  at any phase, the run continues with the survivors and the gap is noted
  in `decision_packet.md` under "Notes". If two of three fail, the run
  stops rather than pretending a one-model "council" is still meaningful.
- **`OPENROUTER` as an alternative.** This project makes three direct SDK
  calls (Anthropic, OpenAI, Gemini) on purpose. If you'd rather manage one
  API key and one HTTP client and be able to add more models (Grok, Llama,
  etc.) without integrating a fourth SDK, routing every call through
  [OpenRouter](https://openrouter.ai) instead is a reasonable trade -
  you'd lose direct access to each provider's native tool-use quirks in
  exchange for one uniform interface.
