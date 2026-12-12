---
name: housecallpro-service-intake
description: Resolve customers and service properties, check coverage, and read, create, or schedule Housecall Pro jobs under the workspace's intake policy.
---
# Housecall Pro Service Intake

Use this skill to resolve a service request. Follow the workspace's policy and the caller's confirmed intent. For job creation, scheduling, and notes, consult the [job write workflow](references/job-writes.md).

1. Identify the request. Distinguish a general question, service or repair request, estimate inquiry, or follow-up. General questions can proceed without collecting CRM details. Use tenant policy for urgent or out-of-scope requests.
2. Resolve the customer with the minimum information required by tenant policy. Search phone first when supplied, using the supported tenant phone format. If there is no match or more than one candidate, search the service address separately using `customers.get_customers` with `address`. Full or partial address, email, and name can narrow candidates. Confirm identity and exact service address before using a candidate. Check further result pages when needed. A lookup error, incomplete search, or unresolved candidate leaves identity open. Before considering a new customer, verify the service address for existing records even when the phone lookup returns zero results.
3. Resolve the service property. Call the configured Google Maps or Places integration separately when address validation or normalization is needed. Confirm ambiguous addresses and required unit numbers. Read the resolved customer's saved addresses, including relevant pages, with `customers.get_customer_addresses`. Pass the verified address and those Housecall Pro records to the bundled [address matcher](scripts/match_service_address.py) when the host provides script execution. When execution is unavailable, compare verified fields directly and clarify any uncertainty. Use a saved address marked `service` for job creation.
4. Check serviceability when tenant policy requires it. Use the configured service-area tool or rules. An address match alone does not establish coverage. If the required check is unavailable or inconclusive, leave coverage unconfirmed and pause any booking-dependent next step.
5. Review relevant jobs with `jobs.get_jobs` for the resolved customer or `jobs.get_job_by_id` for a verified job ID. Compare customer, property, and scope before concluding that records refer to the same request. Include unscheduled jobs when checking for duplicates. If the caller wants work created or updated and the workspace permits it, proceed through the job write workflow. Report confirmed job and schedule facts separately.

Read [tenant policy guidance](references/tenant-policy.md) when policy or tool bindings affect the next step.


## Address matcher input and output

Pass one JSON object on stdin with `confirmed` and `candidates`. Map verified address data into `street`, `locality`, `country`, `region`, `postal_code`, and `unit`. Use consistent country, region, and postal formats from the available address tools. Use JSON null for region, postal code, or unit only when that field is confirmed inapplicable. Omit unknown fields. Keep the street and unit separate and copy the original `address_id` and Housecall Pro `type` to each candidate. Set `require_service_type` to true when preparing a job write.

On Karmaflow, when `run_skill_script` is available, pass `skill_name: "housecallpro-service-intake"`, `file_path: "scripts/match_service_address.py"`, and the JSON-encoded address object as `stdin`. Read the JSON from `untrusted_output.stdout`. Use `match` only after the runner reports `outcome: "completed"` and `exit_code: 0`. If execution or parsing fails, compare the verified fields directly and clarify any uncertainty.

The script compares canonical fields, ignoring capitalization and repeated spaces. It returns `match` with one original ID, `no_match`, `ambiguous`, `insufficient_input`, or `invalid_input`. Missing fields, duplicate matches, and different units must never be treated as confirmed matches. Only pass addresses belonging to the resolved customer. The script needs no network, credentials, customer contact details, or tenant policy.

- `match`: Reuse the single `address_id` exactly as returned.
- `no_match`: Report that none of the customer's saved addresses matches the verified address.
- `ambiguous` or `insufficient_input`: Ask one question if a missing or conflicting address detail can resolve the result. If the records remain indistinguishable, leave the address unresolved and follow the tenant's handoff policy.
- `invalid_input`: Correct the mapping using the available verified fields. If the mapping cannot be corrected, leave the address unresolved.

Keep candidate IDs in the tool data. Use the selected ID in a subsequent tool call only after a unique match. Evaluate coverage separately using the configured tenant policy.
