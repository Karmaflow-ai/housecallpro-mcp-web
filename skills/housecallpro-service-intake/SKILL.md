---
name: housecallpro-service-intake
description: Handle Housecall Pro service intake, job status, booking and visit changes across trades and operating models using the organization's policy.
---
# Housecall Pro Service Intake

Use the organization's policy and the caller's confirmed intent. Reuse verified facts and ask for the next detail that changes the decision.

For generated tool names, find the Housecall Pro tool in the function description and call its listed name.

1. **Choose the outcome.** Answer general questions from the approved facts. Verify the authorized job for status or ETA. Offer options for an availability inquiry. Use tenant policy and caller intent to choose booking, dispatch intake, or estimating. Follow the tenant's urgent routing.
2. **Resolve the account and site.** Search phone first with `customers.get_customers`. If it misses, is shared, or points to a conflicting property, search separately with `address`. Partial address, email, or name may narrow candidates. Confirm the caller's role, check relevant pages, and verify the property before using or creating an account. An error or incomplete search leaves the match open.
3. **Verify the property and eligibility as needed.** Use the configured Google Maps or Places tool separately to normalize or validate the physical location. Use Housecall Pro saved service addresses for the customer-to-site link and the bundled [matcher](scripts/match_service_address.py) to compare them. Check serviceability from the configured coverage source where required. A geographic match and a saved address establish different facts, and neither grants permission to do the work.
4. **Take the requested action.** For an authorized known job, read that job directly. Before creating a job, check the customer's relevant jobs, including unscheduled work. Before creating an estimate, [check for an existing estimate](references/decision-guide.md#before-creating-an-estimate) for the same customer, property, and scope. Follow the [job write workflow](references/job-writes.md) for job creation, visit changes, and notes. Honor account holds and branch rules supplied by the organization. When the request and intent are clear and all prerequisites are met, carry out the permitted routine write.
5. **Report what happened.** Distinguish intake, estimate or job creation, scheduling, assignment, dispatch, and notification. Read any partial write back by its estimate or job ID and reconcile uncertainty before repeating a write. State the confirmed result and next step.

Use the [decision guide](references/decision-guide.md) for conflicting evidence, multiple roles or properties, existing estimates, return work, and alternative service workflows. Consult [tenant policy guidance](references/tenant-policy.md) when policy or tool capabilities affect the next action.

For an address match, use the bundled script with the [address matcher contract](references/decision-guide.md#run-the-address-matcher). On a unique match, use the saved address ID exactly as returned.
