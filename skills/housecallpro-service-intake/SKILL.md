---
name: housecallpro-service-intake
description: Resolve a customer and service property, check applicable coverage, and review existing Housecall Pro jobs during read-only service intake.
---
# Housecall Pro Service Intake

Use this skill to identify an existing customer or service request and summarize what the records show. This skill covers read-only lookups. Creation, updates, booking, dispatch, and outbound communications require a separate workflow and explicit authorization.

1. Identify the request. Distinguish a general question, service or repair request, estimate inquiry, or follow-up. General questions can proceed without collecting CRM details. Use tenant policy for urgent or out-of-scope requests.
2. Resolve the customer with the minimum information required by tenant policy. Use `customers.get_customers` with confirmed identifiers. Clarify ambiguous matches. A failed lookup leaves the match unresolved, while a successful empty lookup means no match was found for those filters.
3. Resolve the service property. Use configured Google Maps or Places tools when address validation or normalization is needed. Confirm ambiguous addresses and required unit numbers. Compare the confirmed address with `customers.get_customer_addresses` and reuse the matching Housecall Pro address ID. If a match cannot be confirmed, say so. Preserve all Housecall Pro IDs exactly as returned.
4. Check serviceability when tenant policy requires it. Use the configured service-area tool or rules. An address match alone does not establish coverage. If the required check is unavailable or inconclusive, leave coverage unconfirmed and pause any booking-dependent next step.
5. Review relevant jobs with `jobs.get_jobs` for the resolved customer or `jobs.get_job_by_id` for a verified job ID. Compare customer, property, and scope before concluding that records refer to the same request. Report scheduling only when the returned record confirms it. Report tool errors as lookup failures and retain any independently verified facts.

Read [tenant policy guidance](references/tenant-policy.md) when policy or tool bindings affect the next step.
