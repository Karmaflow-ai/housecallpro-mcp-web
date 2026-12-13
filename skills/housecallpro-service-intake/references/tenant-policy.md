# Tenant policy guidance

Use the workspace's trusted configuration for the requested service, branch, and channel. One company may book diagnostics directly, queue emergency repairs for dispatch, send installations to estimating, and handle maintenance on a recurring route.

- **Authority.** Required identity evidence, caller roles allowed to view or order work, commercial and manager accounts, and permission to create customer or site records.
- **Service and routing.** Service scope, territory and exceptions, account holds, urgent routing, and authorized handoff. Identify the trusted pricing, warranty, or membership source when applicable.
- **Property.** Supported phone format, branch or location mapping, and which Google Maps or Places tools may receive the minimum required address fields.
- **Capacity.** Scheduling authority, local timezone, job duration, qualified staff, booking rules, and appointment, arrival-window, or callback commitments.
- **Estimates.** Which services use estimates, who can view them, when the agent may create drafts, the source of customer prices, and the handoff for delivery or approval. Enable the estimate tools needed for those workflows on each agent.
- **Writes and communication.** Enabled actions, permitted job note content, and assignment, dispatch, and notification rules.

Check that a configured tool is available before relying on it. Send only the address fields needed for address validation. A Google Place ID can identify a location, while a Housecall Pro address ID identifies the customer's service address record.

If Housecall Pro omits currency on estimates, configure `HOUSECALLPRO_ESTIMATE_CURRENCIES` on the MCP service as a JSON object mapping verified Housecall Pro company IDs to their billing currency codes. Use an authoritative billing setting or tenant policy to verify the code. Currency stays unspecified for companies without a verified code.

When setting up a tenant, verify its connection supports each planned write. Housecall Pro documents application API key or user OAuth for whole-job schedule changes and dispatch, and company API key or user OAuth for appointment changes. Housecall Pro controls these permissions independently of the agent's enabled tools.

If Housecall Pro's account hold is part of eligibility, request `include_do_not_service: true` on the customer search or direct customer read. An omitted value is unknown. Handle an active hold using the configured policy.

Use workspace configuration for prices, territory, eligibility, and routing. When a required policy or capability is unresolved, continue the parts of intake that can be verified and hand off the affected action.
