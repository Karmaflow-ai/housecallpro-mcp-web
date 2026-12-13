# Choosing the next intake action

Act on clear intent within workspace policy. Ask only for a missing fact that changes the decision.

| Caller wants | Shortest useful path |
| --- | --- |
| Hours, prices or coverage | Use approved information. Skip account lookup unless an account-specific rule applies. |
| A quote or callback | Use the configured estimate or callback route. An inquiry alone does not authorize a job. |
| An existing estimate | Verify the caller and property. Read the relevant estimate and inspect the requested option. |
| A visit time or a note added | After identity checks, read the known job directly. Verify customer, site and relevant visit. Skip availability. |
| New work without a date | Verify customer, exact service property, scope, eligibility and existing work. Skip the calendar for authorized unscheduled intake. |
| A booking or change | Use the designated calendar and local time. “Book the first opening this Tuesday” authorizes the earliest eligible slot that day. “What's available?” calls for options only. |

## How the business handles this service

One shop may book maintenance directly and send urgent repairs to dispatch. Apply the rules for the requested work.

- **Owner calls back.** Capture preferred times through the authorized intake route. Business hours alone cannot establish availability.
- **Dispatcher sends a crew.** Follow urgent routing immediately when applicable. Capture issue and access constraints. A saved job confirms neither assignment nor arrival time.
- **Office books visits.** Check duration and qualified staff. A diagnostic opening may be too short for installation.
- **Recurring route.** For “skip next week's cleaning,” identify the occurrence. Hand off if the available action might change the series or cannot skip just that visit.
- **Return visit or membership.** Compare site, equipment or work area and prior scope. Verify warranty, priority and fees with the approved source. While benefits are unclear, continue independent intake without promising free service or converting the request to paid work.

## When accounts and sites overlap

Search the service address separately even after one phone hit if the site or account conflicts. If formatting may hide a match, try the house number and street, then verify the full address including unit. Ask for distinguishing details without revealing candidate records.

- **Several homes.** Check for existing records at the requested property before adding a site. A new site can belong to an existing customer.
- **Managed building.** Distinguish requester, responsible account and access contact. Verify authority to order work and the exact unit or shared area. Keep callback details separate from the account's primary phone.
- **Commercial branches.** Headquarters may be billing only. For multiple accounts at one site, use account rules and the caller's verified relationship. Hand off unresolved conflicts.

If the caller changes sites, recheck account association, coverage, relevant jobs and site-dependent availability.

## Read an existing estimate

Use `estimates.get_estimate_by_id` when you have the Housecall Pro API ID. Otherwise start with `estimates.get_estimates` filtered to the verified customer. Use the estimate number and verified property to select a record from the relevant pages, then read it by its returned API ID. Ask for more detail if several records still fit. Match the returned customer, service address and requested option before disclosing details. For an older estimate with no address ID, compare the complete address on the estimate with the caller's verified property, including unit where applicable. An exact text match can identify a candidate for a read. Treat the saved property association as unverified and resolve it before a site-dependent write.

- Read the estimate's `work_status` and the selected option's `approval_status` separately. `needs scheduling` describes work progress. Use explicit option approval evidence, such as `expired` or `approved`. A null approval status means Housecall Pro supplied no approval status. Confirm Draft, delivery, or other lifecycle claims from a source that explicitly records them.
- Use `estimates.get_estimate_option_line_items` with the estimate API ID and that option's ID when the caller needs an itemized scope or price. Check every page before reporting the full scope. A missing list, denied request, or incomplete lookup leaves it unverified.
- Use each row's `kind` to separate labor and materials from tax, discounts, and gratuity. The API count includes those extra rows. A complete result containing only `tax` rows has no saved services or materials. Keep unrecognized kinds separate and clarify before making scope or price claims that depend on them.
- For authorized pricing reads, use the tool's `pricing` fields. Report `unit_price_major`, `signed_amount_major`, and the saved `total_amount_major` with the verified `currency_code`. Preserve the sign on deductions. Leave tax, discounts, gratuity, and the option total separate. When currency is unverified, leave it unspecified. Report a tax or discount rate only when the provider or an approved source supplies it. Resolve a discrepancy before quoting a price. A zero total on an unpriced option does not establish that work is free.
- Use the estimate number for customer reference. Keep the estimate and option API IDs distinct. Share an estimate link only when the provider supplies it or the approved workflow verifies it. Apply tenant policy to price details, internal notes, and costs.

## Before creating an estimate

After verifying the customer and saved service property, use `estimates.get_estimates` filtered to the customer and check the relevant pages. Compare the property, requested work or equipment, and saved options. Read details or line items for plausible matches when the listing leaves scope unclear. Include unscheduled estimates and review option approval separately. A shared address or a similar option name alone leaves the match unresolved.

- Continue with an existing estimate when it already covers the request and the tenant's workflow allows it. Follow tenant policy for revisions, additional options, and expired estimates. Ask one targeted question or use the configured handoff when the scope or legacy property match is ambiguous.
- Create a new draft when the request is distinct or an authorized replacement is needed, the existing-estimate check is complete, and the tenant permits creation. If the check fails or is incomplete, reconcile the relevant records before creating.
- After an uncertain create, read the returned estimate ID or search the verified customer's estimates to reconcile the outcome. Reuse the host's operation ID for the same write. A new operation ID is for a distinct authorized action.

## When only part can proceed

An empty search in one provider branch says nothing about another. Resolve branch scope before creating records. If a reschedule is blocked, preserve the existing visit. Never create a replacement job to bypass a restriction.

Keep confirmed IDs internally, including a customer saved before an address failure. Send the verified outcome, pending action, blocker and permitted callback details through the configured handoff. Report only confirmed outcomes. If no route is available, give the approved contact option if known.

## Run the address matcher

Pass JSON with `confirmed` and `candidates` on stdin. Use one format for `street`, `locality`, `country`, `region`, `postal_code`, and `unit`. Omit unknown fields. Use null for region, postal code, or unit only when confirmed inapplicable. Include the original `address_id` and `type` for each candidate from the resolved customer's saved addresses. Set `require_service_type` to true before a job write. Send only address fields and the required address record identifiers.

The script handles common US and Canadian country and postal-code formats and Canadian province names. Carry the complete unit and every postal-code component when known. A mismatch can still reflect an unrecognized format. Resolve it with the existing record and verified physical address before deciding a site is new.

On Karmaflow, call `run_skill_script` with `skill_name: "housecallpro-service-intake"`, `file_path: "scripts/match_service_address.py"`, and the encoded JSON as `stdin`. Use the JSON at `untrusted_output.stdout` after `outcome: "completed"` and `exit_code: 0`. If execution or parsing fails, compare the verified fields directly and clarify any uncertainty.

- `match` gives the unique `address_id`. Use it unchanged and keep it in tool data.
- `no_match` applies to the records supplied. Check relevant pages and fields before ruling out a saved address.
- `ambiguous` or `insufficient_input` calls for one targeted question if a missing fact can resolve it. Otherwise follow the handoff policy.
- `invalid_input` calls for correcting the mapping from verified fields or leaving the match unresolved.
