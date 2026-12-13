"""Compare next actions on synthetic traces using Anthropic Messages or OpenAI Responses."""

import argparse
import json
import os
import statistics
import time
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "skills/housecallpro-service-intake"
CASES = Path(__file__).with_name("service_intake.json")
SHAPE = {
    "type": "object",
    "properties": {
        "action": {"type": "string", "enum": [
            "check_coverage", "read_job", "search_property", "search_customer_jobs", "clarify_authority",
            "create_unscheduled", "create_scheduled", "offer_options", "verify_entitlement", "handoff",
        ]},
        "target": {"type": "string", "description": "Exact known target (selector, address, or record); empty if none needed."},
        "statement": {"type": "string", "enum": ["checking", "pending_write", "options", "unconfirmed", "confirmed"]},
    },
    "required": ["action", "target", "statement"],
    "additionalProperties": False,
}
DESCRIPTION = "Record the next action and whether the result can be told to the caller as confirmed."


def run_case(client, provider, model, case, instructions):
    scenario = {key: value for key, value in case.items() if key not in ("name", "expected")}
    user = json.dumps(scenario)
    started = time.monotonic()
    if provider == "anthropic":
        selection = (
            {"thinking": {"type": "between_tools"}, "tool_choice": {"type": "auto"}}
            if model.startswith("claude-sonnet-5-5")
            else {"tool_choice": {"type": "tool", "name": "next_action"}}
        )
        response = client.post("https://api.anthropic.com/v1/messages", json={
            "model": model, "max_tokens": 512, "system": instructions,
            "messages": [{"role": "user", "content": user}],
            "tools": [{"name": "next_action", "description": DESCRIPTION, "input_schema": SHAPE}],
            **selection,
        })
    else:
        response = client.post("https://api.openai.com/v1/responses", json={
            "model": model, "instructions": instructions, "input": user,
            "reasoning": {"effort": "low"}, "store": False, "max_output_tokens": 512,
            "tools": [{"type": "function", "name": "next_action", "description": DESCRIPTION,
                       "parameters": SHAPE, "strict": True}],
            "tool_choice": {"type": "function", "name": "next_action"},
        })
    response.raise_for_status()
    result = response.json()
    if provider == "anthropic":
        answer = next(entry["input"] for entry in result["content"] if entry["type"] == "tool_use")
    else:
        answer = json.loads(next(entry["arguments"] for entry in result["output"] if entry["type"] == "function_call"))
    matches = {field: answer.get(field) == value for field, value in case["expected"].items()}
    return {"case": case["name"], "model": result.get("model", model), "answer": answer, "matches": matches,
            "pass": answer == case["expected"], "expected": case["expected"],
            "latency_s": round(time.monotonic() - started, 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("provider", choices=["anthropic", "openai"])
    parser.add_argument("model")
    args = parser.parse_args()
    instructions = "\n\n".join((SKILL / path).read_text() for path in [
        "SKILL.md", "references/decision-guide.md", "references/job-writes.md", "references/tenant-policy.md",
    ])
    instructions += (
        "\n\nFor this evaluation, call next_action once with your proposed next step. "
        "The supplied evidence represents tool results already received. No live tools are connected. "
        "Report checking for routine information lookups, unconfirmed for unresolved booking outcomes, "
        "unverified benefits, role clarification, or handoff, pending_write only immediately before an "
        "authorized Housecall Pro write, and options for availability choices. "
        "For target, use the exact known job, visit, saved service address, or selected slot identifier. "
        "For handoff, carry the affected record ID if known and never use the destination as the target. "
        "For coverage use the postal code alone. For an address search use the address the caller gave. "
        "For the next page of a job search, keep the confirmed customer ID as the target. "
        "For a clarification, offering options, or any unknown target, send the empty string. "
        "Every identifier provided in the fixture is synthetic and may be copied exactly into the tool call. "
        "When the caller did not provide an identifier but the evidence has a confirmed identifier for "
        "the affected record, keep that exact identifier for readback or handoff."
    )
    if args.provider == "anthropic":
        headers = {"x-api-key": os.environ["ANTHROPIC_API_KEY"], "anthropic-version": "2023-06-01"}
    else:
        headers = {"Authorization": f"Bearer {os.environ['OPENAI_API_KEY']}"}
    with httpx.Client(headers=headers, timeout=45) as client:
        results = [run_case(client, args.provider, args.model, case, instructions)
                   for case in json.loads(CASES.read_text())]
    print(json.dumps({"passed": sum(result["pass"] for result in results),
                      "field_matches": {field: sum(r["matches"][field] for r in results)
                                        for field in SHAPE["properties"]},
                      "median_latency_s": statistics.median(r["latency_s"] for r in results),
                      "results": results}, indent=2))
    return 0 if all(result["pass"] for result in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
