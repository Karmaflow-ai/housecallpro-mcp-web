# Tenant policy guidance

Use the current workspace's trusted instructions or application configuration for these decisions:

- Which identity details and permissions are required before retrieving records.
- Which Google Maps or Places tools may receive the service address, and when address verification is required.
- Whether coverage is required, which tool or rules decide it, and whether existing-customer exceptions apply.
- Service scope, urgent routing, timezone, business hours, and allowed handoff options.

Check that a configured tool is available before relying on it. Send only the address fields needed for address validation. A Google Place ID can identify a location, while a Housecall Pro address ID identifies the customer's service address record.

If tenant policy is missing, do not invent prices, territory, eligibility, or routing. Continue permitted read-only discovery and describe unresolved decisions explicitly. A later intake workflow may use these findings, but this skill cannot create or book work.
