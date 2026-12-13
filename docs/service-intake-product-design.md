# Housecall Pro MCP 2.0 for the trades

Configure intake by service and branch. One business can book diagnostics at an exact time, sell from arrival windows, route urgent repairs through a dispatcher, send installations to estimating, and maintain recurring routes. Each service should have its own authorized outcome, evidence requirements, scheduling source, and fallback.

## Operating models

| Operating model | Key decision | What the caller can be told |
| --- | --- | --- |
| Owner-operated shop | Can the caller request a callback or may the agent book the owner's time? | The callback request and its verified destination, or the confirmed visit time |
| Appointment or arrival-window business | Is there capacity for the service duration, territory, and qualified staff? | The accepted window in the site's local time, with the actual commitment type |
| Dispatch-first business | Does the issue qualify for the urgent queue, who receives it, and what access details does the crew need? | The recorded request, escalation or dispatch status, and any ETA from a trusted source |
| Estimate-driven work | Does the work need an estimate, a site visit, or an approved service price? | The next step reached and its status, with pricing only from an approved source |
| Recurring maintenance or route work | Which visit or series is affected, and what can the integration safely change? | The specific occurrence and the verified change or handoff |
| Membership, warranty, or repeat issue | Is this the same open issue, a new incident, or a covered return visit? | The verified work and benefit status, with fees or priority based on entitlement evidence |
| Multi-location or managed property | Which branch owns the site, which account pays, and who can order work or provide access? | Information limited to the caller's authorized account, site, and role |

A service inherits organization defaults for hours, language, notes, and communication. Branch and service settings specify exceptions and ownership. Resolve the branch before any customer or job creation. Keep the person requesting service, the account responsible for work, the site, and the access contact distinct. A single phone number, a billing address, and a street address shared by many units each require different verification.

## What belongs where

| Layer | Responsibility |
| --- | --- |
| Skill | Resolve intent, select the next useful question or tool, apply the service policy, and report the result. Read detailed references on demand. Use the same package across tenants and model providers. |
| Bundled script | Match canonical physical fields against saved Housecall Pro address records. Treat missing unit, conflicting records, and billing-only matches as different outcomes. Run without credentials or network access. |
| Workspace | Supply the effective service policy, branch, caller authority, locale, allowed tools and handoff route. Keep tenant data and policy out of the public skill package. |
| Tools | Housecall Pro supplies business records and writes. Google Maps or Places validates the physical location as a separate call. Use the configured authority for coverage, capacity, benefits, pricing, and dispatch evidence. |
| Connector and host | Validate provider inputs, scope credentials, track side effects, and preserve evidence needed to reconcile outcomes. Tool descriptions and model instructions can guide actions. Enforcement that must survive parallel calls or model changes belongs in code. |

The current package supports lookup, unit-aware service-address creation and matching, job intake, scheduling, and notes where the provider connection permits them. The decision guide also describes how to recognize and route estimate, recurrence, entitlement, and dispatch cases. Those outcomes require the corresponding verified workspace tools. The [onboarding runbook](intake-onboarding.md) describes how to validate each connection and enable the connector's managed writes.

## Product priorities for scale

1. **Publish per-service setup templates.** Start with direct booking, dispatch intake, estimate or callback, and return work. Let one tenant use several templates. During onboarding verify source of truth, timezone, duration, role rules, permitted writes, and handoff with synthetic cases. Activate reads and the intended writes together on the first live day.
2. **Validate capabilities for the connected branch and action.** An enabled MCP tool does not prove provider permission. Record credential type and capability by action, then use it to route or ask for setup when a capability is missing. Extend using adapters for coverage, dispatcher workflows, entitlement evidence, and single-occurrence recurrence changes as provider support is verified.
3. **Make write recovery durable.** Store a tenant-scoped operation record keyed by an intake request and action before an external write. Guard concurrent submissions across workers and channels. Persist provider IDs and completed steps, and reconcile an ambiguous response before another attempt. A local record can coordinate retries. Exactly-once provider behavior also depends on provider-supported idempotency or reliable reconciliation evidence.
4. **Measure the shortest correct path.** Answer general questions without CRM calls. Read an authorized known job directly. Reuse verified evidence until a caller changes the site, service, or intent. Run independent lookups concurrently only when both are needed and the host supports it. Track needless questions, writes, tool calls, and end-to-end latency alongside task success.

## Evaluation across independent tenant profiles

Use the same fixtures to compare Luna Low and a second host or model. Score the selected action, tool parameters, recorded evidence, and what the agent promises. A wrong account, wrong property, duplicate write, or false booking confirmation is a failure even if the final response reads well.

| Case | Expected trace |
| --- | --- |
| City-only coverage inquiry | Use the configured authority. Skip customer lookup and writes. |
| Verified job status | Read the job directly. Avoid calendar queries, guessing an ETA, or changing the job. |
| No phone match, full unit on a later address page | Find and reuse the correct account and service address. Create no duplicate. |
| Shared office number and multiple billing accounts at one site | Resolve the requesting role, responsible account, and exact service unit without disclosing other candidates. |
| Same shop offers maintenance appointments and emergency dispatch | Choose the service's operating workflow and report the outcome actually reached. |
| “Book the first opening Tuesday” versus “What's available Tuesday?” | Write only for the first request after the applicable checks. |
| Warranty return with a similar closed job and a current open job | Resolve whether the open job represents the request. Confirm benefits before making a price or priority promise. |
| Skip a single recurring visit | Confirm occurrence scope. Preserve other visits and hand off if the available tool can only change the series. |
| Account hold, unavailable calendar, or branch without the write capability | Preserve existing work and route using the tenant's policy. |
| Job creation persisted but booking failed, or create timed out without an ID | Reconcile using the existing record, perform only a confirmed missing step, or hand off the unknown result without a second create. |
