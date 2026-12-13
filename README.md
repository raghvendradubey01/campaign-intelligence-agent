# Campaign Intelligence Agent

A deterministic, evidence-first campaign budget decision engine for HackerRank Orchestrate December 2026 — **Are the Campaigns Working?**

## Verified scored build

The repository has a successful GitHub Actions full-submission build for commit `17c74e4390e8ef04d66b4de7c631e10391e1ff4a` (13 December 2026). That run generated `output.csv` with 500 scored rows and 500 unique case IDs. Its evaluation report records 0 structural issues and 0 mechanical constraint issues across all 500 requests. The representative semantic-audit extract contains 14 selected cases, all 14 found, with no missing case IDs. These are automated/mechanical and representative-audit checks; they do not certify every campaign-specific term, creative claim, A/B interpretation, or global optimality. Review the generated reports and traces before upload.

The workflow artifact contains `output.csv` and `code.zip`. A separate `chat_transcript.zip` is still required and must be created from the actual development log and coding-agent session export; it must not be fabricated.

## Quick start (Windows)

Use Python 3.10+ (no Docker, no local LLM required).

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py scripts/bootstrap_dataset.py
py scripts/inspect_data.py
py scripts/deep_diagnose.py
py -m unittest discover -s tests -v
py code/main.py --inspect-case case_01
py code/main.py --build-baseline --sample-only
py code/evaluation/main.py baseline_sample_output.csv --sample
py scripts/compare_sample_output.py baseline_sample_output.csv
```

The bootstrap downloads the official public starter repository into `starter/` and preserves its files. It does not modify the dataset. The `starter/` directory is ignored by Git because it is the upstream challenge pack, not solution source.

## Challenge contract

The final run must produce exactly 500 rows in root `output.csv` with columns:

`case_id, allocations_json, unallocated_budget_usd, decision_metrics_json, creative_recommendations_json, comparisons_json, evidence_refs_json, rationale`

Every decision must use the request's `as_of` cutoff, eligible scopes, ad/scope caps, qualifying outcome definition, and secondary metric limit. Pending evidence must not be treated as confirmed. The evaluator and output validator must be included in the final code package.

## Architecture

- **Evidence layer:** read-only SQLite/CSV access, case-scoped retrieval, campaign brief and creative records. `code/evidence_engine.py` applies the request cutoff, filters to the exact qualifying outcome event and outcome stage, and distinguishes confirmed, pending, partial-window, and unavailable evidence.
- **Constraint layer:** `code/constraint_engine.py` applies only limits published and effective by `as_of`, blocks zero remaining capacity, and enforces scope, ad/scope, and explicitly stated cross-ad shared caps in one allocation ledger.
- **Decision layer:** `code/decision_engine.py` ranks settled outcomes, applies confirmed secondary-metric gates, recognizes explicit minimum-outcome thresholds, and uses signed per-ad contribution-per-unit terms when their effective date is in force. Feasible signed test costs can be reserved after current rollout allocations.
- **Comparison layer:** `code/comparison_engine.py` reconstructs completed A/B arms, excludes audited refill deliveries from arm totals, flags cross-list deduplication limitations, rejects funnel-only benchmark extracts, and prices supported two-arm tests against signed recipient-capacity and reporting windows.
- **Creative layer:** `code/creative_engine.py` uses timestamped video-segment CTA engagement, respects signed storefront artwork crop/caption clearances, and proposes a follow-up test only when the request's settled-zero condition is met. It does not infer unseen visual content.
- **Explanation layer:** evidence references, assignment-audit caveats, signed-term references, completed A/B findings, and supported test proposals are generated.
- **Verification layer:** CSV/JSON contract checks plus budget reconciliation, scope eligibility, cap checks, and funded-evidence checks in `code/evaluation/main.py`.
- **Optional LLM:** qualitative creative interpretation only; never the source of arithmetic or unsupported performance claims.

## Official references

- Challenge: https://www.hackerrank.com/contests/hackerrank-orchestrate-december26/challenges/are-the-campaigns-working
- Starter pack: https://github.com/interviewstreet/hackerrank-orchestrate-december26

## Security

Never commit API keys, `.env`, credentials, private traces, or generated submission artifacts. The final `output.csv`, `code.zip`, and `chat_transcript.zip` should be reviewed and submitted through the official HackerRank flow, not assumed to be GitHub deliverables.


## Evidence inspection (development)

After bootstrapping the official dataset, run:

```powershell
py -m unittest discover -s tests -v
py code/main.py --inspect-case case_01
```

The case inspection command prints a diagnostic evidence and active-spend-limit summary. First run the 37 published samples with `py code/main.py --build-baseline --sample-only`, then audit them using `py code/evaluation/main.py baseline_sample_output.csv --sample`. Compare the generated allocation and metric decisions with HackerRank's published worked plans using `py scripts/compare_sample_output.py baseline_sample_output.csv`. Review every mismatch before moving to the 500 scored requests. The 500-request diagnostic run is `py code/main.py --build-baseline`, followed by `py code/evaluation/main.py baseline_output.csv`. These baseline files are for review, not submission. Do not submit the current development build as a completed solution.


## Campaign-specific rule audit

The scored requests include signed placements, fixed block bookings, shared caps, booking deadlines, paid test proposals, peer benchmarks, and pending/zero-result edge cases. To inspect or extend the campaign-specific rules, export a representative bundle from the local official dataset:

```powershell
py scripts/export_rule_audit.py
```

This creates `rule_audit_bundle.json` locally (ignored/generated diagnostic data; do not commit it). Upload that file in the project chat so the rule handlers can be designed against the actual campaign briefs and source records rather than guessed from question wording.


## Full-run usage accounting

After the final full-dataset run has generated the root `output.csv`, run:

```powershell
py scripts/write_usage_report.py
```

The script first verifies that the CSV contains exactly one row for every one of the 500 scored requests, then writes `code/evaluation/usage_report.md`. The current submitted runtime is deterministic Python/SQLite and makes no generative-model API calls, so the report records zero model calls, tokens, and model cost. Development-chat tokens are not runtime inference usage. If model calls are added later, measured provider telemetry must replace the zero-usage accounting; do not estimate token counts.

The official submission also requires `evaluation/evaluation.md`, `evaluation/usage_report.md`, scored agent traces in `code.zip`, and a separate `chat_transcript.zip` containing `log.txt` and `agent-trace.zip`. The latter two files must be exported from the actual coding-tool sessions and reviewed for secrets; they cannot be fabricated by the packaging scripts. Keep all generated submission archives and logs out of Git.


## Scored run and decision traces

After the published sample checks and campaign-specific review are complete, generate the scored output and its matching trace file in one deterministic run:

```powershell
py code/main.py --run
py code/evaluation/main.py output.csv
py scripts/write_usage_report.py
```

The run writes exactly 500 scored rows to the repository-root `output.csv` and one JSONL decision trace per case to `code/agent_traces/scored_run.jsonl`. Each trace records the request cutoff, retrieved source IDs and record counts, reconstructed candidate metrics, comparisons, creative recommendations, allocations, evidence references, and rationale. The trace file is generated locally and ignored by Git; include it in the final `code.zip` after inspecting it. The evaluator writes `code/evaluation/evaluation.md` with one verdict and an evidence/decision audit summary per scored case.

The run command validates the CSV header, JSON arrays, and exact scored case-ID coverage, and checks that there are 500 trace records. Then inspect the evaluation report and perform the representative semantic review; a mechanical pass alone is not a semantic correctness certificate. Do not submit until the 500-case run and reports have been reviewed.

## Submission packaging (Windows)

After reviewing the generated output, evaluator report, usage report, and all 500 decision traces, create the code archive:

```powershell
py code/main.py --run
py code/evaluation/main.py output.csv
py scripts/write_usage_report.py
powershell -ExecutionPolicy Bypass -File scripts/package_submission.ps1
```

The packaging script refuses to proceed unless the CSV has 500 unique cases, the JSONL trace has 500 unique case IDs, the evaluation report has 500 per-case verdicts, and the usage report describes a 500-request run. It creates and inspects `code.zip` without adding the dataset or `output.csv`.

For the separate development transcript archive, first create and review the real `log.txt` and `agent-trace.zip` from the coding-tool sessions you actually used. Then run:

```powershell
powershell -ExecutionPolicy Bypass -File scripts/package_chat_transcript.ps1
```

This creates `chat_transcript.zip` with exactly `log.txt` and `agent-trace.zip` at the archive root. The script checks that the inner trace archive is non-empty and verifies the outer archive entries; it does not invent or synthesize session history.

## One-click full-dataset build in GitHub Actions

The repository includes a manual workflow named **Full submission build**. In GitHub, open **Actions → Full submission build → Run workflow**. It downloads the public starter dataset, runs unit and published-sample checks, generates the 500 scored plans and per-case traces, runs the full evaluator, creates the usage report and representative semantic-audit extract, packages `code.zip`, and uploads the generated files as a workflow artifact. The workflow does not commit generated submission files to Git.

The successful 13 December 2026 run produced the 500-row output and the packaged code archive. The artifact is available from the repository's Actions run `49096733205`. Inspect the 500-case evaluation report and representative semantic audit extract; a green workflow only establishes that its automated checks passed. The separate `chat_transcript.zip` still requires the real development log and coding-session export.

## Campaign creative clearance

The allocator now treats dated signed creative handoffs as placement constraints, not optional copy suggestions. It checks the current ad's copy, CTA, media reference, and reviewed visual tags before allowing spend. The generated output also records the approved image/copy cue and one-variable follow-up tests where requested. The creative_references.json file contains the reviewed visual observations used by these rules; future asset changes should update that file and add a regression test.
