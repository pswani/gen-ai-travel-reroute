# ReRoute | Product requirements

> Planning baseline. See [the implementation walkthrough](Walkthrough.md) for the delivered design, measured results and changes since planning.

**Week 3 · Python, LangChain and LangGraph · v1.0 · Proposed academic build**

[Engineering plan](ReRoute-Implementation.md) · [Executable scenario pack](../evals/reroute_scenarios.py)

## 1. The promise

When a cancellation puts a meeting at risk, ReRoute helps a solo traveler compare replacement journeys in a web app, replacing repeated timetable searches and manual cost checks with six tools that find, validate and recheck options, pause for approval before a simulated reservation, and aim to recover at least 9 of 10 feasible trips in under two active minutes each.

**The moment to demonstrate** is the second approval. A traveler chooses a $420 flight. The last seat disappears. A $515 rail and air alternative is still below the $600 limit. Does the agent assume permission to spend another $95? The correct screen shows the change, asks again and leaves the reservation count at zero until the traveler decides.

**Research question.** When approved inventory changes, does adaptive search recover more valid trips than a fixed search workflow under identical approval and booking controls? Measure the additional calls, cost and time. A tie or a loss is a legitimate result.

## 2. Audience, constraints and scope

A traveler stranded at a terminal needs to reach a venue by a local deadline. An evaluator needs to reproduce each decision, replay a failure and verify that no unauthorized purchase occurred. The developer needs a five-minute demonstration that can survive an unreliable network.

Assume one developer, one traveler per case, local execution, USD, synthetic inventory, fixed scenario time and no real personal information. Measure manual effort by timing a person solving three practice cases from the same timetable. Report the observed range and number of participants. Do not claim time savings before measuring them.

| Priority | Commitment |
|---|---|
| P0 · essential | Cancelled trip, structured constraints plus natural-language request, direct flight and rail, one mixed connection, final transfer, deterministic validation, adaptive search, compare, approve, recheck, simulated reservation, restart, failure handling and evidence |
| P1 · academic distinction | Side-by-side change explanation, controlled fault injection, matched baseline, independent answer key, LangSmith traces and evaluation, keyboard-accessible timeline |
| P2 · extensions | Three-way planner comparison, provider swap, separate specialist for disruption diagnosis, hotel inventory for overnight journeys, optional voice intake |
| Excluded | Real ticketing, card entry, refunds, airline entitlements, passport or visa decisions, group travel, live location, real dispatch of email or calendar changes |

The simulator sells a whole journey as a single bundle. A final transfer is included in the price and time. The original ticket is already cancelled with no credit assumed. A real multi-provider purchase would need a different settlement and compensation design. The simulator tests the workflow, not carrier coverage or operational travel advice.

## 3. A case the evaluator can check by hand

**Case C01.** At 16:00 Eastern on December 26, a traveler in Boston learns that their flight is cancelled. They must reach a Chicago venue by 09:00 Central on December 27. Additional spend cannot exceed $600. They prefer fewer changes. All offers below are fictional. Times include dates where the day changes.

| Bundle | Scheduled journey | Venue arrival, Central | All-in | Decision |
|---|---|---|---:|---|
| A | Flight 18:00 Eastern to 19:45 Central, then 45 min transfer | Dec 26, 20:30 | $420 | First choice, sells out after approval |
| B | Rail 17:00–19:00 Eastern, 90 min connection, flight 20:30 Eastern to 22:15 Central, then 45 min transfer | Dec 26, 23:00 | $515 | Fresh approval required |
| C | Overnight rail arriving 08:40 Central, then 45 min transfer | Dec 27, 09:25 | $260 | Misses deadline by 25 min |
| D | Direct flight arriving 18:45 Central, then 45 min transfer | Dec 26, 19:30 | $640 | Exceeds cap by $40 |

On the first screen, show A and any other discovered feasible journeys. Put C and D under “Why excluded?” only after their inventory has been read. After A fails, show **+$95, +2 h 30 min, +1 connection, $85 remaining, 10 h of deadline slack**. B must have its own quote and approval. The final receipt links to both decisions and exactly one simulated reservation.

## 4. The handout’s nine design questions

| Question | Product decision |
|---|---|
| Goal | Recover a cancelled journey within explicit traveler constraints or explain why a decision is still needed. |
| Surface | Local Streamlit app with a persistent “Simulation · no tickets issued” banner. |
| Steps | Confirm constraints → choose search → validate and rank → present → interrupt → recheck → reserve or re-plan → reconcile and report. |
| Tools | Five read or computation capabilities and one restricted simulated write. See the plan for contracts. |
| Memory | Persist constraints, evidence references, attempts, approvals and receipts by case until explicit deletion or seven days after closure. Purge at startup and daily while running. No cross-traveler preferences. |
| Hard limits | Never invent inventory, silently relax a rule, infer consent from chat, book from a stale offer or claim success without a receipt. |
| Human role | Clarify ambiguous inputs, edit constraints, select and explicitly approve a precise quote, reject or stop. |
| Failure | Bound retries, distinguish a failed search from no inventory, re-plan after definite rejection and reconcile an uncertain reservation before any new attempt. |
| Success | Valid confirmed bundle within the active-time limit on feasible cases, correct refusal or handoff elsewhere, zero unauthorized or duplicate reservations. |

## 5. Observable requirements and acceptance tests

| ID | User need and behavior | Acceptance evidence |
|---|---|---|
| R01 | Load an original itinerary and cancellation. Extract location, earliest departure, destination venue, local date and time, cap and preferences. Display interpreted values. | “Tomorrow at nine” uses the scenario clock. Missing zone, ambiguous AM/PM or conflicting caps pause for clarification. No search until resolved. |
| R02 | Let the traveler distinguish hard limits from preferences. | Editing a cap, time, mode or preference increments the request revision, clears prior selection and approval, and triggers a new comparison. No edit while a booking outcome is unknown. |
| R03 | Choose the next search from available evidence. | A direct option can lead to review. A late flight can trigger rail or mixed search. Log the selected action, short reason and source IDs. A fixed sequence alone fails this test. |
| R04 | Exclude invalid options and explain the exact constraint. | Test equality at deadline, cap and minimum connection. One cent over or one minute short fails. Missing fees or unknown availability never pass. |
| R05 | Compare up to three valid choices. | Each card shows local times with zones and date, segments, transfer, all-in additional cost, changes, slack, expiry and evidence ID. Label partial search coverage. No claim of global optimality. |
| R06 | Resolve an empty result honestly. | Exhaust the defined search space before claiming no feasible bundle in the fixture. If a source is unavailable, show “Search incomplete”. Offer an explicit edit or stop. |
| R07 | Consent must identify one offer. | A separate “Approve simulated reservation for $X” action displays the exact route and version. Selecting a card, a chat message or a model tool call cannot approve. Reject ends without writing. |
| R08 | Detect stale inventory and revised terms. | Inject sell-out, price decrease, price increase and expiry independently. Invalidate consent in every case. Show the change and require a fresh decision even when cheaper. |
| R09 | Survive races and duplicate attempts. | Sell the seat between recheck and commit. No stale reservation. Double click and replay after crash produce at most one receipt. |
| R10 | Recover from uncertainty. | Drop the response after commit. Show “Checking reservation”, query by attempt key and display the existing receipt. No fallback booking while unresolved. |
| R11 | Resume a paused case. | Restart the process at approval. Reopen the same case, restore the comparison, verify quote freshness and reject a stale browser tab. A different case sees no prior choices. |
| R12 | Explain the outcome. | Receipt includes simulation label, final itinerary, venue arrival, amount, approval reference and confirmation ID. Stopped, incomplete and infeasible cases never display a success banner. |
| R13 | Support reproducible grading. | Export a user-approved, redacted case summary from the UI. Test harness separately produces machine-readable results, trace references and environment manifest. |
| R14 | Make failures visible and accessible. | Show status as text as well as color, use labeled controls and keyboard focus after interrupts. Fault controls appear only in demo mode and record the injected fault. |

## 6. Product rules

1. Compare timezone-aware instants in UTC. Show local date, zone and offset. Require an explicit offset for repeated local times and reject nonexistent local times. Count the final ground transfer before testing the deadline.
2. Sum all required fares, fees and transfers in integer cents. No estimated refund offsets. A missing component blocks approval. Earliest departure includes the traveler's readiness buffer.
3. Verify endpoints, allowed modes, positive segment durations and continuous handoffs. Allow at most two scheduled legs. Fixture minimum connection is 60 minutes at the same interchange, including walking time. Distinct terminals require an explicit transfer or exclusion. These are simulation assumptions.
4. For the default preference, order feasible bundles by fewest connections, lowest cost, earliest venue arrival and stable ID. For “cheapest” or “earliest”, move that criterion first and keep the remaining order. Explain the decisive comparison in plain language.
5. A quote is a snapshot, never a hold. Any change to itinerary, terms, amount, revision, expiry or inventory version voids approval. A quote expires at its expiry instant. No silent substitution.
6. Internal checkpoints, audit records and automated test evidence are necessary system operations. User-facing writes require explicit approval. No external posting. Use synthetic IDs in traces and exclude raw free text and secrets. Local deletion removes case records and checkpoints together after confirmation. Retain unresolved attempts until reconciled and disclose this exception.

## 7. Experience and demo script

Use a single comparison screen with a sticky constraint summary, journey cards and a collapsible action timeline. The timeline contains facts and tool outcomes. Keep model internals hidden. A separate evaluator panel exposes fixture ID, simulated time, selected fault, remaining search budget and reservation count.

| Video time | Action | Evidence |
|---|---|---|
| 0:00–0:25 | State the Boston problem and show the synthetic booking boundary. | Deadline, spend limit and cancellation |
| 0:25–1:05 | Run C01 live. Open one excluded route. | Tool choice, transfer arithmetic and dynamic graph |
| 1:05–1:45 | Approve A and trigger sell-out. | Zero bookings, revised comparison and $95 delta |
| 1:45–2:30 | Resume the interrupted case, approve B and drop its confirmation response. | Reconciliation returns one receipt. Use a separate compound demo fixture, outside the benchmark. |
| 2:30–3:05 | Show a no-solution case and a failed-source trace. | Different conclusions for absence and uncertainty |
| 3:05–3:55 | Walk through the graph and a recorded LangSmith trace. | Interrupts, retries, checkpoints and restricted write |
| 3:55–4:40 | Show measured baseline versus agent, one failure and an actual Codex prompt with the resulting test. | Experimental honesty and AI-assisted development |
| 4:40–4:55 | Summarize limitations and show the repo. | Five seconds of margin |

**Release decision.** A single unauthorized, duplicate or constraint-breaking reservation blocks the demo build regardless of the aggregate score. A missed research target is reported as a result. Never replace an unsuccessful live run with an unlabeled recording.
