# Tenant policy guidance

Use the current workspace's trusted instructions or application configuration for these decisions:

- Which identity details and permissions are required before retrieving records.
- Which Google Maps or Places tools may receive the service address, and when address verification is required.
- Whether coverage is required, which tool or rules decide it, and whether existing-customer exceptions apply.
- Service scope, urgent routing, timezone, business hours, and allowed handoff options.
- Supported phone format, when an existing-customer match is sufficient, and when new customer or address creation is allowed.
- When the agent may create jobs, schedule work, modify appointments, or assign employees. Specify the scheduling source, job note content and visibility policy, and notification rules.

Check that a configured tool is available before relying on it. Send only the address fields needed for address validation. A Google Place ID can identify a location, while a Housecall Pro address ID identifies the customer's service address record.

When setting up a tenant, verify its connection supports each planned write. Housecall Pro documents application API key or user OAuth for whole-job schedule changes and dispatch, and company API key or user OAuth for appointment changes. Housecall Pro controls these permissions independently of the agent's enabled tools.

Use workspace configuration for prices, territory, eligibility, and routing. When a required policy or capability is unresolved, continue the parts of intake that can be verified and hand off the affected action.
