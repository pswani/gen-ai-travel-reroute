# How ReRoute works

**Start with one question.** You agreed to buy a $420 ticket. It disappears, and a $515 alternative would still be within your $600 limit. Can the agent buy it? No. A budget rules out unaffordable options. Only the traveler can authorize a particular reservation.

This guide follows that distinction from the browser to the database. The example is scenario C21, the same journey used for the [recorded receipt](sample-receipt.json).

## 1. Read the application in this order

| File | What to look for |
|---|---|
| [Scenario generator](../evals/reroute_scenarios.py) | A, B, C and D are bundles. The scripted failures are kept away from the model. The expected outcomes are separate test labels. |
| [Travel rules](../reroute/recovery/domain.py) | Read Limits.exclude, then Journey.approve, begin and outcome. These functions decide what is legal. |
| [Application policies](../reroute/recovery/application.py) | options limits the possible next tools. settle reconciles reservations. |
| [Model and supplier adapters](../reroute/recovery/adapters.py) | Planner exposes a small tool menu. Gateway translates supplier dictionaries into immutable travel objects. |
| [Case facade and graph](../reroute/recovery/public.py) | Cases.create seeds a case. Cases.run reconstructs it and runs LangGraph until human input or a terminal outcome. |
| [Supplier simulator](../reroute/inventory/public_v1.py) | reserve checks the current version and seat inside a database transaction. lookup resolves uncertainty. |
| [Web server](../reroute/web/app.py) and [interface](../reroute/web/assets/ui.js) | The browser sends case versions and decisions. Backend recomputes eligibility. |
| [Independent scorer](../evals/run.py) | The scorer joins supplier evidence to decisions and compares the observed outcome against a separate answer key. |

## 2. How to think about the agent

The planner is allowed to decide which information to collect next. It sees available actions, which scopes have been checked, the number of valid choices, rejection reasons and how many replacements have failed. It never sees the test answer, fault name, complete supplier database, traveler prose or a reservation function.

In the measured C21 browser case, the model searched rail first. The lowest price was $260. Arrival at the Chicago station was 08:40, apparently before the 09:00 deadline. The final transfer took 45 minutes, making the true arrival **09:25**. This is why the domain checks destination arrival rather than the time printed on the train ticket.

The model then checked air. A cost $400 plus $20 transfer. D cost $640, which exceeds the cap by $40. The planner chose to present A. Both direct categories must be checked if permitted. The model can expand the search or present a viable choice. A traveler can explicitly ask to compare connecting routes. When optimizing for earliest or cheapest, the policy checks all available scopes.

The model's search choices are deliberately bounded. Given a single legal choice, the graph can enforce it. It is reasonable to ask whether a model is worth the extra latency for a four-bundle problem. The [experiment](Experiment.md) tests this directly.

## 3. Graph execution

~~~mermaid
flowchart TD
  I[Open or reload durable journey] --> G{Route by phase}
  G --> S[Choose permitted read]
  S --> F[Validate quotes and rank]
  F --> G
  G --> H[Pause for traveler decision]
  H -->|Edit or expand| S
  H -->|Approve| V[Recheck exact snapshot]
  V -->|Changed| S
  V -->|Matches| A[Save attempt]
  A --> R[Check ledger and reserve once]
  R -->|Definitely rejected| S
  R -->|Unknown| L[Look up same key]
  L -->|Still unknown| P[Pending status only]
  P -->|Refresh| L
  R -->|Receipt| C[Confirmed]
  L -->|Receipt| C
  H -->|Decline| D[Closed]
~~~

The diagram separates conceptual actions for clarity. The compiled graph uses route, search, human, check, reserve and lookup. It always returns through the router. The graph checkpoint stores a small cursor with the case version and next node. The detailed business state lives in a separate durable snapshot. That separation matters when the process stops between a business write and a graph checkpoint.

**Interrupts.** When the graph reaches human, LangGraph stores an interrupt. The web request returns. No worker waits for the user. The next request carries the current version, the decision and the chosen offer ID. The server locks the case and validates the action on a detached copy before passing Command(resume=...) to LangGraph. The resumed node applies the decision to the working journey and saves it. This two-step validation prevents a rejected option from getting stuck in the checkpoint.

**Concurrency.** A per-case file lock serializes requests across processes on the same machine. The second browser tab cannot reuse an older version. Restarting at an interrupt reuses the saved thread. A stale graph cursor re-enters the router from the saved case. The web request returns the completed activity log at a pause or end. The UI shows progress while waiting and does not stream individual nodes.

## 4. Two failures that need opposite responses

![C21 revised itinerary](screens/changed1360.png)

**Definite failure.** Rechecking A changes its inventory version and seat count. Its approval stays in history but loses all authority. The next search discovers B. The train leaves at 17:00 Eastern and connects at HUB with 90 minutes between legs. The flight arrives at 22:15 Central, and the transfer gets the traveler to the venue at 23:00. B arrives 150 minutes later than A, costs $95 more and still leaves $85 and ten hours of margin. A separate approval is required.

**Uncertain outcome.** The simulator commits B, decrements one seat and stores a receipt, then withholds its reply. The agent must establish what happened before making another decision. It looks up the original attempt key and finds the receipt. Repeating the key with identical terms returns the original outcome. Reusing it with different terms fails. If status stays unavailable, case C15 permits only a status check. It blocks edits, deletion and another reservation.

**Why the second seat check?** C06 sells the seat between the initial validation and the supplier write. Only the supplier can test the quote, seat and expiry together with the write. Its SQLite transaction does exactly that. A successful precheck alone does not guarantee that a seat will still exist.

## 5. Three stores, three responsibilities

| Per-case file | Authoritative for | What happens after a crash |
|---|---|---|
| case.sqlite | Limits, quotes, approvals, phase, attempt key, counters and activity log | Reload the latest snapshot. The same attempt survives the crash. |
| graph.sqlite | LangGraph interrupts and execution cursor | Resume a matching interrupt or reconstruct the next node from the case. |
| inventory.sqlite | Current supplier terms, durable rejections and receipts | Query by key before submitting. Replay only a proven absent, previously authorized intent. |

The supplier and journey have separate databases. There is no atomic transaction across them. The gap is addressed by persisting intent first, recording supplier outcomes by key and looking up the result after recovery. Tests terminate execution immediately before and after commit and then use a fresh Python process to verify exactly one supplier result.

## 6. Six product capabilities

| Capability | Implementation | Who has access |
|---|---|---|
| Inspect cancelled trip | inspect_trip and request_limits | Intake graph setup |
| Search flights | air tool | Planner |
| Search trains and connections | rail and mixed tools | Planner |
| Compare journeys | Limits.exclude, rank, Journey.choices and present | Deterministic verifier, planner can request presentation |
| Recheck and reconcile | Gateway.recheck and lookup | Graph-controlled checks |
| Reserve a bundle | Gateway.reserve and Inventory.reserve | Restricted reservation node only |

The six capabilities are implemented with different levels of authority. Four tool names may appear in model messages. The remaining operations are explicit Python calls. Input interpretation is a small local grammar for Chicago tomorrow, an AM/PM deadline and a dollar budget. It fills editable fields. It does not infer a real-world itinerary from arbitrary text.

## 7. Design decisions and review record

- **ADR 01 · boundaries.** Recovery is core and owns a behavior-rich Journey, validated leg and quote objects, and a constraints policy. Inventory is supporting and uses simple transaction scripts. UI and logging are generic. The supplier is upstream and publishes inventory v1. The downstream Gateway translates it. Keeping these in a single process simplifies demos at the cost of independent scalability.
- **ADR 02 · interface.** FastAPI and browser-native HTML, CSS and JavaScript replace planned Streamlit. This adds UI code but gives explicit request versions, accessible dialogs, responsive timelines and repeatable browser tests. No asset CDN or frontend build is needed.
- **ADR 03 · proportionate persistence.** The local facade combines file-backed persistence, graph setup and wiring. This simplifies the proposed separate repository and composition layers (DH-D3, DH-T5). The application and domain never import SQLite. Substituting another store would require extracting the facade's load/save and locking routines. Cases are restored by mapping stored primitives. A production migration would need explicit schema versions and access control.
- **ADR 04 · model isolation.** Only controlled reads go to the model. One tool-using planner suffices. A second model would add cost without enforcing consent. No vector store, real-time carrier API, voice agent, hotel, payments or externally published events. The provider adapter uses a configurable tool-compatible endpoint. Only local Ollama was tested.
- **ADR 05 · time and faults.** Benchmark fixtures use a fixed December clock. The web adapter copies and shifts the timetable to the next 4 PM Eastern start, preserving local times and resolving daylight saving offsets for each city. Resetting the form leaves previous journeys untouched. C05 advances it to force quote expiry. Time arithmetic uses aware instants. Search has eight model calls, 12 reads, two replans, two retries after a transient read failure, and three reconciliation attempts per refresh cycle. The active-time limit is checked between actions, so an in-flight call can overrun it. Runtime excludes human wait. Lifetime deletion runs when listing trips, not as a background service.

**Review pass 1.** Desktop and phone flows succeeded. Invalid-choice API tests failed because a resume payload was persisted before rejection. Added preflight validation and reran the failing cases.

**Review pass 2.** Added explicit connecting-route comparison, price-priority coverage, stronger receipt checks, a missing model test, currency parsing tests and separate-process recovery. The architecture boundary scan and import test passed. The final run had 55 passing tests. See the experiment report for the remaining limitations.

## 8. How to extend the build

A good next experiment would create additional timetables in which indirect routes are cheaper, vary the order and size of inventory, and withhold the labels from the developer until scoring. Add a fixture and an independently calculated expected result, then run a new experiment separately from the frozen study. Keep C21 as a demonstration case. For live booking, introduce authentication, supplier-specific reservation status and cancellation contracts, privacy controls and an independent assessment of operational risks first.
