# Campaign Intelligence Agent

A deterministic, evidence-first campaign budget decision engine for HackerRank Orchestrate December 2026 — **Are the Campaigns Working?**

## Current development status

This repository contains the dataset bootstrap, database profiling tools, a read-only evidence access layer, and an output contract validator. The scored allocation planner is still under development; do not treat this as a finished submission.

## Quick start (Windows)

Use Python 3.10+ (no Docker, no local LLM required).

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py scripts/bootstrap_dataset.py
py scripts/inspect_data.py
py scripts/deep_diagnose.py
```

The bootstrap downloads the official public starter repository into `starter/` and preserves its files. It does not modify the dataset. The `starter/` directory is ignored by Git because it is the upstream challenge pack, not solution source.

## Challenge contract

The final run must produce exactly 500 rows in root `output.csv` with columns:

`case_id, allocations_json, unallocated_budget_usd, decision_metrics_json, creative_recommendations_json, comparisons_json, evidence_refs_json, rationale`

Every decision must use the request's `as_of` cutoff, eligible scopes, ad/scope caps, qualifying outcome definition, and secondary metric limit. Pending evidence must not be treated as confirmed. The evaluator and output validator must be included in the final code package.

## Architecture

- **Evidence layer:** read-only SQLite/CSV access, case-scoped retrieval, campaign brief and creative records. Request-specific cutoff and settlement semantics are resolved by the planner.
- **Decision layer:** deterministic metric reconstruction, eligibility and limit checks, objective-aware budget allocation.
- **Explanation layer:** evidence references, completed A/B findings, and test proposals.
- **Verification layer:** CSV/JSON contract checks and per-case evaluation.
- **Optional LLM:** qualitative creative interpretation only; never the source of arithmetic or unsupported performance claims.

## Official references

- Challenge: https://www.hackerrank.com/contests/hackerrank-orchestrate-december26/challenges/are-the-campaigns-working
- Starter pack: https://github.com/interviewstreet/hackerrank-orchestrate-december26

## Security

Never commit API keys, `.env`, credentials, private traces, or generated submission artifacts. The final `output.csv`, `code.zip`, and `chat_transcript.zip` should be reviewed and submitted through the official HackerRank flow, not assumed to be GitHub deliverables.
