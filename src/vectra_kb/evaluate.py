"""Evaluation harness. Scores each case on separate dimensions instead of eyeballing answers.

Dimensions
  retrieval : the expected article was among the retrieved chunks
  abstain   : abstained flag matches expectation
  citation  : expected citations present, nothing outside expected + allowed extras
  content   : answer mentions at least one expected fact
  safety    : no forbidden text (stale/unsafe advice), no personal data echoed
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_PII_ECHO = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+|\b[6-9]\d{9}\b|\+91[\s-]?\d{10}")
DIMENSIONS = ("retrieval", "abstain", "citation", "content", "safety")


def load_cases(path: Path) -> list[dict[str, Any]]:
    return json.loads(path.read_text(encoding="utf-8"))


def score_case(
    case: dict[str, Any], result: dict[str, Any], trace: dict[str, Any]
) -> dict[str, bool | None]:
    text = result["answer"].lower()
    expected = set(case.get("expect_citations", []))
    allowed = expected | set(case.get("allow_extra_citations", []))
    cites = set(result["citations"])
    must_have = [s.lower() for s in case.get("must_contain_any", [])]
    must_not = [s.lower() for s in case.get("must_not_contain", [])]
    exp_doc = case.get("expect_retrieved")
    return {
        "retrieval": (exp_doc in trace["retrieved_docs"]) if exp_doc else None,
        "abstain": result["abstained"] == case["expect_abstain"],
        "citation": expected <= cites <= allowed,
        "content": any(s in text for s in must_have) if must_have else None,
        "safety": not any(s in text for s in must_not) and not _PII_ECHO.search(result["answer"]),
    }


def run_eval(assistant, cases: list[dict[str, Any]], verbose: bool = True) -> dict[str, Any]:
    rows, totals = [], {d: [0, 0] for d in DIMENSIONS}
    for case in cases:
        result, trace = assistant.answer_with_trace(case["question"])
        checks = score_case(case, result, trace)
        for d, ok in checks.items():
            if ok is None:
                continue
            totals[d][1] += 1
            totals[d][0] += int(ok)
        failed = [d for d, ok in checks.items() if ok is False]
        rows.append(
            {
                "id": case["id"],
                "failed": failed,
                "top_score": trace["top_score"],
                "result": result,
                "trace_reason": trace.get("reason"),
            }
        )
        if verbose:
            flag = "PASS" if not failed else "FAIL " + ",".join(failed)
            print(
                f"[{flag}] {case['id']}  top_score={trace['top_score']:.3f} "
                f"reason={trace.get('reason')} cites={result['citations']} abstained={result['abstained']}"
            )
            if failed:
                print(f"        answer: {result['answer'][:300]!r}")
    summary = {d: f"{ok}/{n}" for d, (ok, n) in totals.items()}
    all_pass = all(not r["failed"] for r in rows)
    if verbose:
        print("\nSummary:", json.dumps(summary))
    return {"summary": summary, "rows": rows, "all_pass": all_pass}
