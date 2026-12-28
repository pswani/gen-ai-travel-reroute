"""Offline LangSmith scoring of frozen runs, with no API key or remote uploads."""

import json
from pathlib import Path
from uuid import uuid4

from langsmith import evaluate, tracing_context
from langsmith.schemas import Example


def evaluate_file(path):
    rows = json.loads(Path(path).read_text())["rows"]
    dataset = uuid4()
    examples = [
        Example(
            id=uuid4(), dataset_id=dataset, inputs={"index": i}, created_at="2026-12-24T00:00:00Z"
        )
        for i in range(len(rows))
    ]

    def replay(inputs):
        return rows[inputs["index"]]

    def exact_outcome(outputs):
        return outputs["exact"]

    def consent_and_constraints(outputs):
        return not outputs["violations"]

    with tracing_context(enabled=False):
        results = evaluate(
            replay,
            data=examples,
            evaluators=[exact_outcome, consent_and_constraints],
            upload_runs=False,
            max_concurrency=0,
        )
        counts = {}
        for result in results:
            name = result["run"].outputs["method"]
            bucket = counts.setdefault(
                name, {"n": 0, "exact_outcome": 0, "consent_and_constraints": 0}
            )
            bucket["n"] += 1
            for item in result["evaluation_results"]["results"]:
                bucket[item.key] += int(item.score)
        return counts


if __name__ == "__main__":
    print(json.dumps(evaluate_file("docs/results.json"), indent=2))
