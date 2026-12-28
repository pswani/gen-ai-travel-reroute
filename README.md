# ReRoute · Travel disruption recovery

A cancelled flight, an expiring quote and a lost confirmation. ReRoute helps a traveler reach a Chicago conference while keeping control over the itinerary and cost. Everything runs against fictional inventory. No payments or real tickets.

![ReRoute trip intake](docs/screens/home1360.png)

## Start locally

Requires uv and Python 3.12. Run these commands in the project root.

~~~sh
./start.sh
~~~

Open [ReRoute on localhost](http://127.0.0.1:8765). Press **Ctrl+C** in the terminal that started the app and wait for the prompt before restarting. If that terminal is unavailable, run `./stop.sh` from the same project directory. The stop command only reaches a server launched with this checkout’s updated start script. It waits for shutdown and leaves an independently started Ollama service alone. For a custom port, use `PORT=8787 ./start.sh` and `PORT=8787 ./stop.sh`. The script installs the locked dependencies. When no provider is configured it tries an installed Ollama server on loopback and can start it if necessary. It never downloads a model. To launch without starting a model server, run `uv run --frozen uvicorn reroute.web.app:app --port 8765` and select **Adaptive policy**.

**Model mode.** Use an installed Ollama model named `llama3.2:3b` or configure an OpenAI-compatible tool-calling endpoint in a local .env using [.env.example](.env.example). The default web selection uses LangChain. Invalid or unavailable tool calls fall back to a bounded policy. Check the recovery log for actual usage. The API defaults to the offline policy unless method is explicitly set to model. Keep hosted tracing off for local-only use. An external model or enabled hosted tracing sends synthetic inputs to the configured service.

## Reset the demonstration

New web demos begin at the next 4 PM in Boston. The default deadline is 9 AM in Chicago on the following day. All times are simulated. Select **Reset demo** on Recovery to refresh the schedule and restore default inputs. **Find alternatives** starts a new case with fresh inventory. Saved trips retain their original times and approvals. The evaluation suite uses a separate fixed calendar for reproducibility.

## Run the demonstration

1. Leave **C21** and the $600 cap selected. Find alternatives. Expand “Why excluded?” to inspect the late train.
2. Review A and approve $420. The inventory changes. Compare B at $515 and notice the extra connection and later arrival.
3. Open My trips and return to the same case. Approve B. A lost reply triggers a ledger lookup. Download the summary and verify one confirmation after two approvals.
4. Try C13 versus C11 to distinguish an outage from proven infeasibility. C15 intentionally stays pending. Select C02 and compare connecting routes for an ordinary two-option review.
5. Open Evaluation to explore the **recorded** experiment. Individual UI runs don't change the published results.

## Verification

~~~sh
uv sync --frozen
uv run ruff check .
uv run ruff format --check .
uv run pytest -q --cov=reroute --cov-fail-under=90
uv run python -m evals.reroute_scenarios --check
uv run python -m evals.run
uv run python -m evals.langsmith_local
~~~

For a full paired rerun, start the model service first. This uses the configured provider, which may charge fees. Write to a separate output so you preserve the submitted evidence.

~~~sh
uv run python -m evals.run --methods direct exhaustive adaptive model --repeat 3 --out .runtime/reproduction.json
~~~

To run the browser suite with the app running, install Node.js, then run `npm install --no-save playwright@1.58.2`, `npx playwright install chromium` and `node tests/browser.cjs`. Optional environment variables include BASE_URL, CHROME_PATH, PLAYWRIGHT_PATH and SHOTS (existing screenshot directory). Run against a clean REROUTE_HOME to avoid mixing test and demonstration trips.

## Read further

- [How the application works](docs/Walkthrough.md) explains the code, graph and design decisions.
- [Academic report and demo guide](docs/Experiment.md) gives the measured results, limitations and development record.
- [Benchmark rows](docs/results.json) and [example receipt](docs/sample-receipt.json) come from actual executions.
- [Original PRD](docs/ReRoute-PRD.md) and [initial implementation plan](docs/ReRoute-Implementation.md) preserve the planning baseline.

This is a local, single-user teaching application. Keep it bound to loopback. Each trip has isolated synthetic inventory. Everyone with access to the server can see its trips. Runtime stores live in .runtime/trips by default. Use the Delete control to clear a case. Open and unresolved cases persist, and closed cases older than seven days are removed when trip history is requested. Do not use real passenger details.
