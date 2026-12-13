# Onboard a Housecall Pro intake connection

Choose the workflow per service and branch. Treat both as operational settings. For example, diagnostics in one branch can book directly while installation and after-hours repair route to different teams.

| Starting workflow | Required evidence before the action | Enabled write and result |
| --- | --- | --- |
| Direct booking | Authorized account, exact service site, eligibility, no unresolved duplicate, confirmed service duration and slot, caller intent to book | Create the job with its schedule, verify the stored times, and report the commitment type |
| Dispatch intake | Authorized account, exact service site, eligibility, issue or urgency, access details when needed, and no unresolved duplicate | Create the authorized unscheduled job or send to the configured dispatcher, then report only the recorded outcome |
| Estimate or callback | Service scope, allowed destination, and callback details permitted by policy | Send a request through the configured workflow and verify its receipt before claiming it went through |
| Return work | Authorized account and site, prior job and work area, current open jobs, and a trusted benefit source when fees or priority depend on coverage | Reuse the relevant job or create approved work after resolving the relationship and terms |
| Visit change | Authorized job and exact affected occurrence, eligible alternatives, and confirmed intent to change it | Update the requested visit after verifying the scheduling authority and preserve the existing visit when the change fails |

For each service, record the branch connection and hours, country and timezone, approved authority for coverage and calendar, job duration and staff rules, caller roles, customer and site creation policy, account holds, permitted notes, notification rules, and handoff. Keep this configuration in the workspace. Use separate Google Maps or Places tools for physical-address verification.

## Verify each action

1. Read Housecall Pro company information with the branch's intended credential and compare it with the expected organization. For organizations with several branches, confirm which connection and provider location represent each branch. An account token valid for one company can still have narrower action privileges.
2. Mark each intended operation verified only after an isolated test exercises that provider endpoint and reads the resulting record back. Use a disposable account and property where possible. For appointment changes and whole-job scheduling, record separate results. A company API key can have different permissions from an application API key.
3. Verify removal of redundant calls. A general service-area question can skip customer lookup. An authorized job status request can go directly to the job. Test new and existing customers, exact units, duplicates, blocked or unsupported actions, and a timeout with an uncertain outcome.
4. Save the tested methods, credential type, branch/provider mapping, and timestamp for the tenant. Recheck after a connection, credential, policy, or provider capability changes. Restrict the pilot's tool selections to verified actions and enable the intended reads and writes together on its first live day.

## Enable the durable connector journal

Set `HOUSECALLPRO_WRITE_JOURNAL_BUCKET` to a dedicated private Cloud Storage bucket. Give the connector runtime permission to create, read, and conditionally overwrite its journal objects. Bind `HOUSECALLPRO_WRITE_JOURNAL_HMAC_KEY` from a secret with at least 32 random bytes and use the same value across the workers serving this connection. Keep claim records for the supported retry window. Rotate the secret only with an explicit plan for old operation keys.

Before each affected tool call, the host must supply an opaque, persistently allocated `operation_id` for the intended write. Reuse the ID across retries of that action and payload and allocate a different ID for each distinct action. Retries with an existing claim return reconciliation guidance and any known provider record ID. A pending claim may represent either a write in progress or an ambiguous outcome. Check provider records and finish only the confirmed missing step. Keep independently generated IDs out of duplicate-recovery paths.

The journal covers create customer, create service address, create job, whole-job schedule, dispatch, create or update appointment, add job note, and `estimates.create_draft_estimate`. It claims by verified Housecall Pro company and operation, then stores the claim, payload fingerprint, state, and available provider identifiers. The connector does not store note text, addresses, caller contact details, or credentials in the claim. The host governs which tool names are exposed to each agent.

For an estimate test, enable `estimates.get_estimates`, `estimates.get_estimate_by_id`, and the `estimates.create_draft_estimate` capability on the isolated connector. The create tool uses the verified saved service address and one unpriced option. It submits no estimate message or schedule. Verify the provider's saved state and option with the returned estimate ID. Use the customer-scoped estimate list to reconcile an uncertain result.

For branch-level action checks on those tools, mount a private JSON file via `HOUSECALLPRO_WRITE_CAPABILITIES_FILE` and restart the connector after updating the file. For each verified credential, put its binding in `bindings` under the HMAC produced by `_digest(secret, "hcp-write-capability-v1", credential)` in `housecallpro_write_journal.py`. The binding value contains the verified `company_id`, the configured `branch`, and `writes` with fully qualified tool names such as `jobs.create_job`. Use secret injection or an interactive operator session to derive the digest. The file needs no plaintext credential. A binding limits the actions of the connection. Provider authorization still governs which branches and records the credential can access. Use independently scoped credentials for independently restricted branches.

Enable the journal on an isolated endpoint with a host that supplies operation IDs before using it for a live pilot. Its Cloud Storage access, host ID allocation, and scoped Housecall Pro writes must be exercised together first. In legacy mode without the bucket configured, these tools still work without operation IDs and the skill uses record readback for reconciliation.

## Reproduce the model evaluation

From the repository root, run `python evaluations/run_service_intake.py anthropic claude-haiku-5-5` with the managed Anthropic secret, or `python evaluations/run_service_intake.py openai gpt-6-luna` with an authorized OpenAI credential. This measures one next-action decision per synthetic case using the repo's skill and reference files. It reports action, target, and commitment matches, along with request latency. These tests exercise decisions and claims. Verify live effects separately through the isolated application Preview and the tenant's provider records.
