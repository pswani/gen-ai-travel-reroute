# ReRoute | Travel Disruption Recovery Agent

**Week 3 project · Code-heavy track · Python, LangChain and LangGraph**

## Project overview

If I approve a $420 flight and the last seat disappears, can a travel agent book a $515 replacement because my budget is $600? I built ReRoute around that question. The agent can search for another itinerary on its own. The traveler decides whether to accept the change.

ReRoute helps a solo traveler recover from a cancelled Boston-to-Chicago flight. It checks flights, trains and connecting journeys against a spending limit and a deadline at the destination. It explains exclusions, pauses for approval and verifies availability before making a simulated reservation. If a confirmation goes missing, it checks the original booking before taking another action.

My target was to recover at least nine of ten feasible journeys in under two active minutes each, with zero unauthorized, duplicate or constraint-breaking reservations.

## A journey through the application

In the demonstration, I need to reach a Chicago conference by 9 AM the morning after my cancellation. My additional budget is $600. The initial search and subsequent recovery use the following fictional offers.

| Option | Total | What ReRoute found |
|---|---:|---|
| A · Nonstop flight | $420 | Arrives at the venue at 8:30 PM the evening before the conference. The last seat disappears after approval. |
| B · Train and connecting flight | $515 | Arrives at 11 PM that evening, leaving ten hours before the deadline. Requires a second approval. |
| C · Direct train | $260 | Reaches the station at 8:40 AM. The 45-minute transfer puts me at the venue at 9:25 AM, 25 minutes late. |
| D · Earlier flight | $640 | Exceeds the budget by $40. |

The first failure is definite. The supplier reports that A is unavailable, so ReRoute invalidates my approval and searches again. B costs $95 more and arrives two and a half hours later. I can leave the screen, reopen the saved trip and decide whether the connection is worth it.

The second failure is uncertain. After I approve B, the supplier records the reservation but the response gets lost. ReRoute uses the unique request ID it saved before checkout to retrieve the receipt. The recorded run ended with **two approvals and one reservation**.

## How the agent works

| Component | Responsibility |
|---|---|
| FastAPI and browser interface | Collect trip requirements, display calculations, capture decisions and show the recovery log. |
| LangChain and local Llama 3.2 3B through Ollama | Give the model a restricted choice of tools to search flights, rail or connections, or present the available options. |
| Python travel rules | Calculate total cost and venue arrival, enforce connection times and rank valid options by the traveler’s preference. |
| LangGraph | Route searches, pause at human decisions, resume from checkpoints and choose the recovery path after a supplier response. |
| SQLite | Store the trip, graph checkpoints and supplier ledger separately so the system can reconcile interrupted requests. |
| LangSmith SDK | Run offline evaluations over saved trial scores. The application’s evaluation dashboard displays the recorded comparison. |

The model can choose among permitted searches. It cannot approve an offer or call the reservation function. An approval is tied to the trip revision, route, price, expiry and inventory version. A changed quote requires a new decision, even if the price falls.

Each case has its own thread ID. The stored state includes constraints, searched sources, candidate routes, approvals, retry counts and the current reservation attempt. A stale browser tab cannot reuse a previous decision.

The workflow limits model calls, inventory reads, retries and replanning. Invalid model choices trigger a fallback policy. An unavailable inventory source leads to an incomplete search, while a completed search with no eligible routes leads to an infeasible result. If a booking remains uncertain after three lookups, the traveler can refresh its status. A second purchase stays blocked.

## Dataset and evaluation method

I used a synthetic timetable so I could reproduce events that would be difficult or costly to trigger with real carriers. Each offer contains departure and arrival times with timezone offsets, travel modes, fares, fees, final transfers, available seats, expiry and an inventory version. Each run starts with fresh inventory.

The evaluation used **20 distinct scenarios**, including price changes, tight connections, timeouts, expired offers, duplicate approvals and interrupted sessions. A separate demonstration case, C21, combines the two failures described above. The benchmark uses fixed dates for repeatability. New browser demos use a rolling calendar.

I compared four strategies under the same eligibility and approval rules. Each strategy ran each scenario three times, giving 240 trials. A scripted traveler selected the highest-ranked displayed choice unless the scenario required an edit or refusal. The scorer checked the supplier ledger against the approval and compared the outcome with an independently specified answer key.

## Results

| Search strategy | Feasible trips recovered | Exact outcomes | Inventory reads | Median active time |
|---|---:|---:|---:|---:|
| Direct flights and trains only | 21/30 | 42/60 | 162 | 2.6 ms |
| Exhaustive search | 30/30 | 60/60 | 240 | 3.4 ms |
| Adaptive rules | 30/30 | 60/60 | 189 | 2.8 ms |
| Model with fallback | 30/30 | 60/60 | 189 | 2.078 s |

Recovery covers ten feasible scenarios per repetition. An exact outcome requires the expected final status, itinerary, amount and approval count across all 20 scenarios. Active time excludes human review and some workflow overhead.

Both adaptive approaches matched exhaustive search with **21.25% fewer inventory reads**. The model made 228 calls, of which 210 returned valid tool choices. Nine decisions required fallback after repeated invalid responses. No booking violations were observed across the 240 trials.

The direct-only strategy missed journeys requiring a connection. It also lacked the evidence to rule out every option in some infeasible cases. Adding an exhaustive comparison helped distinguish the benefit of checking more routes from any benefit of using a language model.

## How I used Codex

I used Codex to plan the application, implement the workflow, create synthetic scenarios and investigate failures. These are excerpts from my development prompts.

> Let's go with **ReRoute — Travel Disruption Recovery Agent**. Put together a detailed PRD and implementation plan covering all the mandatory and optional technical requirements.

> I want a polished UI, robust error handling and a comprehensive evaluation suite that makes this a standout academic submission.

> Run the Analyze->Design->Build (Code+test)->Review->Test loop till it is of high quality and working as expected.

### What changed during development

1. **Resuming after a rejected choice.** A test showed that the graph could replay an invalid choice when the traveler submitted a valid one. I moved validation ahead of the resume operation and tested both requests together.
2. **Recovering from a crash.** I tested process interruption immediately before and after supplier commit. Saving the attempt ID first allowed a restarted process to check the ledger and avoid a duplicate.
3. **Making decisions visible.** The first interface only said the train was late. I added the station arrival, transfer, venue arrival and deadline so viewers could verify the calculation themselves.
4. **Keeping the demo reusable.** I separated the rolling demo calendar from the fixed benchmark dates. Resetting the form starts a fresh search without changing previously saved trips.

The local regression run after the launcher changes recorded 67 passing tests and 93.27% Python statement coverage. Separate desktop and mobile Chrome checks verified the revised arrival calculation and the C21 approval flow. The 240-trial experiment is an earlier recorded study.

## What I learned

A missing seat calls for a new search. A missing confirmation calls for a status check. Treating both as generic failures could lead to a duplicate purchase.

The rules-only planner matched the model-assisted workflow and ran faster on this timetable. That finding changed how I would evaluate the next version. I would test unseen timetables, more varied disruptions and a wider range of traveler preferences before claiming a model improves the results.

The schedules, prices and bookings are fictional. The evaluation used repeated cases and scripted decisions, so it does not establish real-world reliability or traveler satisfaction.

## Reproduce the demonstration

From the repository root, run `./start.sh` and open [ReRoute](http://127.0.0.1:8765). Choose **Reset demo**, select **C21**, keep the default constraints and click **Find alternatives**. Inspect **Why excluded?**, approve A, reopen the trip and approve B. In the recovery log, verify that an unknown reservation outcome is followed by a confirmed ledger lookup.

The repository includes the scenario definitions in `evals/reroute_scenarios.py`, the scorer in `evals/run.py`, the recorded trials in `docs/results.json` and an example receipt in `docs/sample-receipt.json`. The README contains setup and evaluation commands.
