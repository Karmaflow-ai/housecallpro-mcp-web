---
name: housecallpro-service-intake
description: Handle Housecall Pro service intake, job status, booking and visit changes across trades and operating models using the organization's policy.
---
# Housecall Pro Service Intake

Use the organization's trusted policy and the caller's confirmed intent. The required evidence depends on the action. Reuse facts verified for the current request and ask the next question most likely to change the decision.

Some hosts expose a provider tool under a generated function name. Match the Housecall Pro tool name in the function description to the action you need, then call the function under its listed name. Once the caller's authority, property, and requested action are clear, use the tools the workspace grants for that action.

1. **Choose the outcome.** A general question needs only the facts relevant to the answer. An ETA or status request needs the right authorized job. Availability can be checked without booking. A new request can lead to a confirmed booking, intake for dispatch, or an estimate workflow depending on policy and caller intent. Route urgent requests using the organization's instructions.
2. **Resolve the account and site.** Search phone first with `customers.get_customers`. If it misses, is shared, or points to a conflicting property, search separately with `address`. Partial address, email, or name may narrow candidates. Confirm the caller's role, check relevant pages, and verify the property before using or creating an account. An error or incomplete search leaves the match open.
3. **Verify the property and eligibility as needed.** Use the configured Google Maps or Places tool separately to normalize or validate the physical location. Use Housecall Pro saved service addresses for the customer-to-site link and the bundled [matcher](scripts/match_service_address.py) to compare them. Check serviceability from the configured coverage source where required. A geographic match and a saved address establish different facts, and neither grants permission to do the work.
4. **Take the requested action.** For an authorized known job, read that job directly. For new work, check the customer's relevant jobs including unscheduled work before creating anything. Follow the [job write workflow](references/job-writes.md) for creation, visit changes, and notes. Honor account holds and branch rules supplied by the organization. When the request and intent are clear and all prerequisites are met, carry out the permitted routine write.
5. **Report what happened.** Distinguish the request being captured, a job being created, a visit being scheduled, an employee being assigned, and dispatch or notification. If a partial write returned a job ID, read that job by its exact ID. Reconcile uncertainty before repeating a write. Explain what is complete and the actual next step.

Use the [decision guide](references/decision-guide.md) for conflicting evidence, multiple roles or properties, return work, and alternative service workflows. Consult [tenant policy guidance](references/tenant-policy.md) when policy or tool capabilities affect the next action.

For an address match, use the bundled script with the [address matcher contract](references/decision-guide.md#run-the-address-matcher). On a unique match, use the saved address ID exactly as returned.
