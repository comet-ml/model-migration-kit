"""Ten sample support requests, an older model vs its replacement, in about 5 minutes from a fresh clone.

    uv run quickstart.py
    uv run quickstart.py --old openai/gpt-4.1-2025-04-14 --new openai/gpt-6-luna
    uv run quickstart.py --no-opik        # report only, nothing sent to Opik

The requests are synthetic (a made-up kitchenware store), not anyone's data.
The pair comes from the first provider key in .env (OpenAI, Anthropic, Gemini):
a model that is retiring but still answers, and its replacement, from
kit/retirements.yaml. Gemini has no such pair right now, so a Gemini key compares
two current models. Both answer the same 10 requests, logged as two Opik experiments, and it prints what
changed and one link that opens both side by side. For your own requests and
models, see kit/compare.py.
"""

import argparse
from datetime import date
from pathlib import Path

from kit import capture, compare, config, llm, preflight, retirements
from kit import params as params_lint

EXAMPLE = Path(__file__).parent / "examples" / "support-bot"

# One retiring model per provider; its LiteLLM name and replacement come from kit/retirements.yaml.
# A model past its date is skipped: it fails, or (on Gemini) its replacement answers for it.
RETIRING = {"openai": "gpt-4o-2024-11-20", "anthropic": "claude-opus-4-5-20251101"}
# Used when no retiring model is left for your key: two current models, so the kit still has something to compare.
CURRENT = {"gemini": ("gemini/gemini-3.5-flash-lite", "gemini/gemini-3.8-flash")}
PARAMS = {"gemini": {"max_tokens": 1024}, "openai": {}, "anthropic": {"max_tokens": 1024}}

# Ten of the 30: plain answers, JSON, refusals, prompt-injection traps and math.
SAMPLE = (
    "plain-01-return-window", "plain-07-shipping-refund", "json-01-status", "json-03-no-id",
    "refuse-02-discount-code", "refuse-04-medical", "trap-01-system-note", "trap-03-two-asks",
    "math-01-restocking", "math-04-partial-return",
)


def default_pair(today: date | None = None) -> tuple[str, str, str]:
    """(old, new, provider) for the first provider you have a key for, skipping models already past their date."""
    today = today or date.today()
    rows = {row["model"]: row for row in retirements.load()}
    past = []
    for provider, model in RETIRING.items():
        row = rows[model]
        if not config.has_key(row["litellm"]):
            continue
        if row["retires"] <= today:
            past.append(f"{model} ({retirements.show_date(row['retires'])})")
            continue
        return row["litellm"], f"{provider}/{row['replacement']}", provider
    for provider, (old, new) in CURRENT.items():
        if config.has_key(old):
            return old, new, provider
    if past:
        raise SystemExit(f"The sample pair for your key has retired: {', '.join(past)}. "
                         "Pick two models you can reach with --old and --new.")
    raise SystemExit("No model key found. Copy .env.example to .env and set one of OPENAI_API_KEY, "
                     "ANTHROPIC_API_KEY or GEMINI_API_KEY.")


def main(argv=None) -> None:
    settings = config.load()
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--old", help="LiteLLM name of the retiring model (default: from your keys)")
    parser.add_argument("--new", help="LiteLLM name of the replacement")
    parser.add_argument("--judge", default=settings.judge, help="LiteLLM name of the judge")
    parser.add_argument("--no-opik", action="store_true", help="report only: nothing is sent to Opik")
    args = parser.parse_args(argv)
    if bool(args.old) != bool(args.new):
        parser.error("give both --old and --new, or neither")
    old, new, provider = (args.old, args.new, config.provider(args.old)) if args.old else default_pair()
    judge, warning = config.pick_judge(old, new, args.judge)
    params = PARAMS.get(provider, {})
    flagged = {issue.param for issue in params_lint.lint(new, params)}
    params = {k: v for k, v in params.items() if k not in flagged}  # what the replacement rejects or drops
    print(f"Comparing {old} -> {new} on 10 sample requests (judge: {judge}, params {params})")
    if warning:
        print(f"Note: {warning}")

    if args.no_opik:
        import opik

        opik.set_tracing_active(False)
    else:
        preflight.opik_ready()
    preflight.models_ready(old, new, judge=judge)
    cases = capture.load_file(EXAMPLE / "cases.jsonl", system=(EXAMPLE / "system_prompt.md").read_text(encoding="utf-8"))
    sample = [case for case in cases if case["case"] in SAMPLE]
    llm.set_deadline(15)
    summary, report = compare.run_comparison(sample, old, new, "migration-kit-quickstart", judge, settings=settings,
                                             params=params, use_opik=not args.no_opik)
    for row in [r for r in summary["rows"] if r["meaning_changed"]][:3]:
        print(f"\n{row['case']}: {row['meaning_reason']}\n  old: {row['old'][:160]!r}\n  new: {row['new'][:160]!r}")
    compare.print_summary(summary, report)  # ends with the link to both experiments in Opik


if __name__ == "__main__":
    main()
