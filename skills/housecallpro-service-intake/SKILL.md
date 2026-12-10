---
name: housecallpro-service-intake
description: Resolve a customer and service property, check applicable coverage, and review existing Housecall Pro jobs during read-only service intake.
---
# Housecall Pro Service Intake

Use this skill to identify an existing customer or service request and summarize what the records show. This skill covers read-only lookups. Creation, updates, booking, dispatch, and outbound communications require a separate workflow and explicit authorization.

1. Identify the request. Distinguish a general question, service or repair request, estimate inquiry, or follow-up. General questions can proceed without collecting CRM details. Use tenant policy for urgent or out-of-scope requests.
2. Resolve the customer with the minimum information required by tenant policy. Use `customers.get_customers` with confirmed identifiers. Clarify ambiguous matches. A failed lookup leaves the match unresolved, while a successful empty lookup means no match was found for those filters.
3. Resolve the service property. Call the configured Google Maps or Places integration separately when address validation or normalization is needed. Confirm ambiguous addresses and required unit numbers. Get the resolved customer's saved addresses from `customers.get_customer_addresses`. Pass the verified address and those Housecall Pro records to the bundled [address matcher](scripts/match_service_address.py) when the host provides script execution. Use the script's result to choose the next step. When execution is unavailable, compare verified fields directly and ask for clarification if they leave any uncertainty.
4. Check serviceability when tenant policy requires it. Use the configured service-area tool or rules. An address match alone does not establish coverage. If the required check is unavailable or inconclusive, leave coverage unconfirmed and pause any booking-dependent next step.
5. Review relevant jobs with `jobs.get_jobs` for the resolved customer or `jobs.get_job_by_id` for a verified job ID. Compare customer, property, and scope before concluding that records refer to the same request. Report scheduling only when the returned record confirms it. Report tool errors as lookup failures and retain any independently verified facts.

Read [tenant policy guidance](references/tenant-policy.md) when policy or tool bindings affect the next step.


## Address matcher input and output

Pass one JSON object on stdin with `confirmed` and `candidates`. Map verified address data into `street`, `locality`, `country`, `region`, `postal_code`, and `unit`. Use consistent country, region, and postal formats from the available address tools. Use JSON null for region, postal code, or unit only when that field is confirmed inapplicable. Omit unknown fields. Keep the street and unit separate and add the original `address_id` to each Housecall Pro candidate.

On Karmaflow, when `run_skill_script` is available, pass `skill_name: "housecallpro-service-intake"`, `file_path: "scripts/match_service_address.py"`, and the JSON-encoded address object as `stdin`. Read the JSON from `untrusted_output.stdout`. Use `match` only after the runner reports `outcome: "completed"` and `exit_code: 0`. If execution or parsing fails, compare the verified fields directly and clarify any uncertainty.

The script compares canonical fields, ignoring capitalization and repeated spaces. It returns `match` with one original ID, `no_match`, `ambiguous`, `insufficient_input`, or `invalid_input`. Missing fields, duplicate matches, and different units must never be treated as confirmed matches. Only pass addresses belonging to the resolved customer. The script needs no network, credentials, customer contact details, or tenant policy.

- `match`: Reuse the single `address_id` exactly as returned.
- `no_match`: Report that none of the customer's saved addresses matches the verified address.
- `ambiguous` or `insufficient_input`: Ask one question if a missing or conflicting address detail can resolve the result. If the records remain indistinguishable, leave the address unresolved and follow the tenant's handoff policy.
- `invalid_input`: Correct the mapping using the available verified fields. If the mapping cannot be corrected, leave the address unresolved.

Keep candidate IDs in the tool data. Use the selected ID in a subsequent tool call only after a unique match. Evaluate coverage separately using the configured tenant policy.
