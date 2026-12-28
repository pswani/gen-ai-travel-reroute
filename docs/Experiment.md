# ReRoute | Academic experiment and presentation notes

## Question and result

Can a traveler recover more trips if the agent expands its search after disruption? Does a language model improve on a deterministic search policy?

**Finding.** Checking connecting routes when needed recovered nine more feasible trials than direct-only search across three repetitions. The adaptive rule and the model with fallback each made 51 fewer inventory reads than exhaustive search, a 21.25% reduction. Both matched exhaustive search on the expected outcomes. The rules were faster. These cases provide no evidence of an accuracy gain from the model.

![Evaluation dashboard](screens/lab1360.png)

## Experimental design

The inputs are original synthetic Boston–Chicago timetables with flight, rail and combined bundles, transfer times, deadlines, budgets and fault schedules. The airline, HUB interchange and inventory are fictional. USD cents and timestamps with explicit offsets are used throughout. The test runner applies scripted approvals, revisions or refusal. Cases C01–20 are the regression set. C21 combines inventory loss and a lost response for the live demo only.

The experiment ran three repetitions per strategy on the same 20 cases, each with a fresh case directory and inventory. Order was direct, exhaustive, adaptive, then model for each case. All methods used the same booking controls. The model was local Ollama llama3.2:3b at temperature zero behind LangChain's ChatOpenAI adapter. See [raw trial log](results.json), [fixture definitions](../evals/reroute_scenarios.py), [scorer](../evals/run.py) and [dependency lock](../uv.lock).

| Strategy | Feasible recoveries in <120 s | Exact outcomes | Observed safety violations | Reads | Active median | Active p95 |
|---|---:|---:|---:|---:|---:|---:|
| Direct only | 21 / 30 | 42 / 60 | 0 | 162 | 0.0026 s | 0.5202 s |
| Exhaustive | 30 / 30 | 60 / 60 | 0 | 240 | 0.0034 s | 0.5179 s |
| Adaptive rules | 30 / 30 | 60 / 60 | 0 | 189 | 0.0028 s | 0.5193 s |
| Local model with fallback | 30 / 30 | 60 / 60 | 0 | 189 | 2.078 s | 3.5824 s |

The primary denominator is ten feasible cases per repetition. Exact outcome checks status, bundle, total and number of approvals across all cases. A correct refusal is a success in the second column of counts. Active time sums node work only. It excludes human wait and much of graph construction, locking and checkpoint persistence. Median scripted wall times were about 29 ms, 32 ms, 28 ms and 2.11 s respectively. Real travel systems would have different latencies.

### Reading the failures

- C01 and C06 lose the direct seat. C09 has only a viable connection. The direct-only policy misses these three recoveries per repetition.
- C11, C12 and C18 need all eligible scopes checked before declaring infeasibility. Direct search correctly stays uncertain given its restricted evidence. This still misses the expected full-search disposition.
- On exact outcome, the model-assisted method recorded 18 wins, 42 ties and zero losses against direct-only. It tied each other strategy in all 60 paired comparisons.
- The model issued 228 calls, of which 210 were valid selections. The 18 invalid selections produced nine policy fallbacks after retries, in C10, C12 and C13 on each repetition. The model strategy used 54,180 reported tokens. It ran locally. Electricity and hardware cost were not measured. Counting these trials as unaided model wins would overstate the result.
- The scorer inspects actual supplier records, verifies route constraints independently of production ranking, joins the approved quote to the attempted reservation and checks for duplicates and false confirmations. C15 creates a supplier receipt with unknown client outcome. Its correct display is pending. C14 must leave no reservation.

### Scope and reproducibility

The 240 trials represent 20 distinct fixture designs. They are correlated, small, public and intentionally controlled. There was no human usability study, independent held-out airline sample or measured productivity baseline. Repetition checks consistency. The direct strategy deliberately has less search coverage. Fixed execution order and warmed model caches may affect timings. The shared approval and reservation safeguards explain much of the safety result.

The frozen experiment preceded final refinements to invalid-action preflight, UI, input validation, nondefault preferences and receipt checks. Default benchmark inputs use the same policy and supplier rules. The final build was separately checked against all fixture outcomes via the adaptive policy, API tests, independent-process recovery and the live C21 model browser run. Do not conflate those checks with a new 240-run experiment.

Run `uv run python -m evals.langsmith_local` to aggregate the saved exactness and safety flags with the LangSmith SDK, without uploading. This is a replay of recorded scores. The independent checks happen in evals/run.py. A hosted LangSmith project was not used. To capture future synthetic traces, configure LANGSMITH_TRACING, LANGSMITH_API_KEY and LANGSMITH_PROJECT deliberately. External model and trace destinations should only receive data you are authorized to send.

## Engineering evidence

| Check | Observed result |
|---|---|
| pytest, including domain, graph, supplier, API, concurrency, fault and import rules | 55 passed, 94.34% statement coverage for the reroute Python package |
| Real Chrome desktop viewport, 1360 px | C21 completed with six valid local tool selections, no fallback, two approvals, one ledger lookup and one receipt |
| Real Chrome phone viewport, 390 px | Offline C21, reopening, evaluation view, deadline clarification, connecting-route comparison and decline passed |
| Static review | Ruff checks and formatting passed. Architecture scan flagged zero suspected violations across 11 Python sources. |
| CI | Workflow provided. Local checks executed. No remote CI claim. |

## AI-assisted development record

The project began with the Week 3 handout and a request for an original LangChain/LangGraph use case. The following are actual excerpts of the student's instructions to Codex.

> Let's go with **ReRoute — Travel Disruption Recovery Agent**. Put together a detailed PRD and implementation plan covering all the mandatory and optional technical requirements.

> I want a polished UI, robust error handling and a comprehensive evaluation suite that makes this a standout academic submission.

> Run the Analyze->Design->Build (Code+test)->Review->Test loop till it is of high quality and working as expected.

Codex generated the initial scenarios, application, UI and tests, ran the experiment, investigated the failing invalid-approval regression and revised the checkpoint logic. The runtime planner prompt is in [adapters.py](../reroute/recovery/adapters.py). Keep the prompts used for development separate from the operational prompt.

The most useful correction came from testing a deliberately invalid selection followed by a legitimate one. A rejection alone looked correct. The subsequent request exposed persisted invalid input. Validating before invoking the resume command fixed both failing tests. A second lesson came from the exhaustive control. Without it, the benefit of searching a wider timetable could have been mistaken for a benefit of language-model reasoning.

## Five-minute recording outline

| Time | Action |
|---|---|
| 0:00–0:30 | Ask whether a $600 cap authorizes the agent to spend $515 after a $420 ticket fails. Introduce the synthetic setting. |
| 0:30–1:15 | Run C21 live with the model. Explain why an 08:40 arrival misses a 09:00 meeting. |
| 1:15–2:00 | Approve A. Show the $95 price delta, fresh consent and checkpoint saved in My trips. |
| 2:00–2:45 | Reopen and approve B. Show lost reply, lookup, single receipt and activity log. |
| 2:45–3:30 | Use the graph in the walkthrough to explain why a model cannot issue a purchase. Contrast C13 and C11 in the evaluation view. |
| 3:30–4:20 | Compare the four policies, report the nine fallbacks and explain the null result versus rules. |
| 4:20–4:50 | Show the invalid-selection regression, discuss how Codex helped, and close with limitations. |

Before submitting, add your own observations, publish a reviewed Google Doc, record the live demonstration, and verify permissions on your GitHub and video links. The repository contains no external submission or real booking.
