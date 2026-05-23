# IDRE Reports — Endpoint & Schema Reference for V10 Bot

Generated from `app/api/reports/**/route.ts`, `lib/reports/*.ts`, and `prisma/schema.prisma`.
The Prisma tables touched here are listed using their Prisma model names; the underlying MySQL
table names (via `@@map`) are given in PRISMA SCHEMA NOTES at the bottom — they are the names
V10's derived-path SQL must use.

All endpoints require an authenticated better-auth session (`auth.api.getSession({ headers })`).
All return `401 {error:"Unauthorized"}` if no session. Almost all gate on a role allowlist and
return `403 {error:"Forbidden"}` otherwise. Roles come from `lib/constants/roles.ts`. The most
common allowlist is `REPORT_ACCESS_ROLES`. Money is stored as Prisma `Decimal` (dollars, 2dp)
EXCEPT `CaseRefund.refundAmountCents` (integer cents) — V10 must divide that by 100.

---
ENDPOINT: /api/reports/auditing/daily-funds
HTTP method: GET
Auth: session + role in {master-admin, payment-admin, payment-specialist}
Query params accepted: `date` (string, YYYY-MM-DD or ISO; default = today). YYYY-MM-DD is
parsed as that calendar day at 12:00 UTC, then converted to EST day bounds via
`getESTDayBounds`. ISO is parsed as-is.
Body params (if POST): n/a
PRIMARY TABLES touched (in Prisma terms): `payment`, `nachaBatch`, `casePaymentAllocation`,
`case`, `caseParty` (via `initiatingParty`/`nonInitiatingParty`), `cmsInvoice`.
PRISMA QUERY SHAPE: Three parallel queries.
- `payment.findMany` direction=INCOMING, status in {APPROVED, COMPLETED}, with OR clause:
  either nachaBatch.createdAt within EST day bounds, or nachaBatchId=null AND
  payment.createdAt within EST day bounds. Includes caseAllocations -> case ->
  initiating/nonInitiating party.
- Same shape for direction=OUTGOING (also selects `recipientName`).
- `cmsInvoice.findMany` status in {RECEIVED, VALIDATED, PROCESSED}, createdAt within EST day
  bounds.
JS POST-PROCESSING: Sums payment amounts via `decimalToNumber` reduce. Computes
`netPosition = incomingTotal - outgoingTotal - invoicesTotal`. For each payment row picks
`caseAllocations[0]` only (single party — if multi-allocation, others are dropped),
derives `partyName` from `partyType` (INITIATING → initiatingParty.name, NON_INITIATING →
nonInitiatingParty.name). `effectiveDate = nachaBatch.createdAt ?? payment.createdAt`.
RESPONSE SHAPE: `{success, data:{date:"MM/DD/YYYY" EST, incoming:{paymentTotal, paymentCount,
payments:[{id, amount, description, createdAt, createdAtISO, type, status, transactionId,
paymentMethod, caseId, caseReferenceNumber, partyName}]}, outgoing:{...same plus
recipientName + invoiceTotal/invoiceCount/invoices:[{id, invoiceNumber, amount, status,
createdAt, createdAtISO}]}, summary:{netPosition}}}`.
Gotchas / known quirks:
- "Date" of a payment is the NACHA batch createdAt when batched, else payment.createdAt.
  V10 must replicate this preference when computing "payments on day X".
- Day window is EST, not UTC.
- Only first caseAllocation is reported (multi-case allocations are silently truncated).
- Amounts are dollars (Decimal), not cents.
- INCOMING outputs do NOT include `recipientName`.

---
ENDPOINT: /api/reports/auditing/daily-transactions
HTTP method: GET
Auth: session + role in DAILY_TRANSACTIONS_REPORT_ROLES (master-admin / payment-* family).
Query params accepted: `from` (YYYY-MM-DD, default = today UTC), `to` (YYYY-MM-DD, default =
`from`), `limit` (int, default 500, capped at 2000), `offset` (int, default 0). Returns 400
on invalid dates or `from > to`.
Body params (if POST): n/a
PRIMARY TABLES touched: `casePaymentAllocation` (alias cpa) JOIN `payment` (p) JOIN `case`
(c). Pure `$queryRaw` SQL — no Prisma ORM hydration. **Important:** the SQL uses the MySQL
table names `case_payment_allocation`, `payment`, `` `case` `` (back-ticked because `case`
is a reserved word).
PRISMA QUERY SHAPE: Raw SQL `SELECT cpa.partyType, c.id, c.shortId, c.disputeReferenceNumber,
p.amount, p.type AS paymentType, p.createdAt FROM case_payment_allocation cpa
INNER JOIN payment p ON p.id = cpa.paymentId INNER JOIN \`case\` c ON c.id = cpa.caseId
WHERE p.createdAt BETWEEN from AND to ORDER BY p.createdAt ASC, p.id ASC LIMIT limit+1
OFFSET offset`. Plus a COUNT/SUM raw query for summary.
JS POST-PROCESSING:
- `endOfDayUTC` clamps to `now` if requested end date is in the future.
- Fetches `limit+1` rows; `hasMore = transactions.length > limit`. Pages by slicing first
  `limit`.
- Each row's `type` is computed via `getTransactionType(paymentType, partyType)`:
  CAPITOL_BRIDGE_FEE→"Capitol Bridge", CMS_INVOICE_PAYMENT→"CMS Invoice Payment",
  ADMINISTRATIVE_FEE→"Administrative Fee", ENTITY_FEE→"Entity Fee",
  REFUND_TO_PREVAILING_PARTY→"Refund", CASE_PAYMENT→"Case Payment", else "Payment". Then
  appends " IP" (INITIATING) / " NIP" (NON_INITIATING) for all types EXCEPT
  CAPITOL_BRIDGE_FEE and CMS_INVOICE_PAYMENT.
- `sevenDigitId = case.shortId || "N/A"`, `disputeName = case.disputeReferenceNumber || ""`.
- Note: when a payment has multiple allocations, the route returns ALL of them (rows are
  produced per cpa row). This DIFFERS from the export helper
  `fetchAllDailyTransactionsExportData`, which dedupes by `MIN(cpa.id)` per payment.
RESPONSE SHAPE: `{success, data:{rows:[{sevenDigitId, disputeName, amount, type, occurredAt,
caseId}], from:ISO, to:ISO, pageCount, summary:{totalCount, totalAmount, averageAmount},
pagination:{limit, offset, hasMore, nextOffset}}}`.
Gotchas:
- `paymentType` values include unknown ones like `ADMINISTRATIVE_FEE`, `ENTITY_FEE` that
  are NOT in the Prisma PaymentType enum — these come from older/raw data. V10's switch must
  cover them too.
- Day window is UTC (not EST). Contrast with daily-funds which is EST.
- Allocation is joined directly — payments without any allocation row are excluded entirely.
- Summary totals count cpa rows, NOT distinct payments. If a payment has 2 allocations its
  amount is double-counted in `totalAmount`.

---
ENDPOINT: /api/reports/case-analytics
HTTP method: GET
Auth: session + role in REPORT_ACCESS_ROLES.
Query params accepted: `startDate`, `endDate` (any Date-parsable string; both required to
take effect), `caseTypes` (comma-separated subset of `DisputeType`), `caseStatuses`
(comma-separated subset of `CaseStatus`).
Body params (if POST): n/a
PRIMARY TABLES touched: `case`, `arbitrationDecision`.
PRISMA QUERY SHAPE:
- `case.groupBy({by:['createdAt','typeOfDispute'], where:dateFilter+typeFilter+statusFilter,
  _count:{id:true}})` for volume trends.
- `arbitrationDecision.groupBy({by:['awardRecipient'], where:{case:filters}, _count})` for
  outcomes.
- Several `case.count` for `totalCases`, `activeCases` (status notIn
  {CLOSED_INITIATING_PARTY, CLOSED_NON_INITIATING_PARTY, NOTICE_OF_DISMISSAL_NON_PAYMENT}),
  and previous-month equivalents.
- Helpers from `lib/utils/report-calculations`: `calculateStatusDuration`,
  `calculateProcessingTime`, `calculateSuccessRate`, `calculateBatchVsIndividualMetrics`,
  `getDateRanges('month')` (current vs. previous month windows),
  `calculateHistoricalComparison`.
JS POST-PROCESSING:
- Buckets `caseVolumeTrends` into monthly rows `{month:"YYYY-MM", total, single, batch,
  bundled}` using local-time year/month from `createdAt`. NOTE: local-time, not UTC — could
  shift cases across month boundaries depending on server TZ.
- Outcomes mapped: INITIATING_PARTY→"Initiating Party", NON_INITIATING_PARTY→
  "Non-Initiating Party", else "Split Decision"; percentage = round(count/total*100).
- keyMetrics carries `{value, change, changeType}` for totalCases, avgResolutionTime
  (changeType is INVERTED — lower is better), successRate, activeCases.
RESPONSE SHAPE: `{success, data:{keyMetrics, caseVolume, statusDuration, outcomes,
batchVsIndividual}}`.
Gotchas:
- Monthly bucketing uses server local time. V10 querying SQL with `YEAR(createdAt)`/
  `MONTH(createdAt)` uses MySQL session timezone — could disagree.
- `activeCases` does NOT honor the date filter (intentional — it's a "right now" metric).

---
ENDPOINT: /api/reports/case-balance
HTTP method: GET
Auth: session + role in CASE_BALANCE_REPORT_ROLES.
Query params accepted: `date` (any parseable date, default = today; treated as UTC day
bounds), `page` (>=1, default 1), `limit` (must be one of PAGINATION_LIMITS — typically
[10,20,50,100], default from `DEFAULT_PAGINATION`).
Body params (if POST): n/a
PRIMARY TABLES touched: `case`, `casePaymentAllocation`, `payment`, `caseRefund`.
PRISMA QUERY SHAPE: `case.count({where:{createdAt:{lte:endOfDay}}})`. Then
`fetchCaseBalanceExportBatch` does `case.findMany({where:{createdAt:{lte:endOfDay}}, select:
{id, shortId, disputeReferenceNumber, createdAt, paymentAllocations:{where:{createdAt:lte
endOfDay, payment:{direction:INCOMING, status IN {COMPLETED,APPROVED}}}, select:
{allocatedAmount, createdAt, payment:{paidAt}}}, refunds:{where:{createdAt:lte endOfDay,
status:COMPLETED}, select:{refundAmountCents}}}, orderBy:[{createdAt:asc},{id:asc}], skip,
take})`. Summary uses `casePaymentAllocation.aggregate({_sum:allocatedAmount})` and
`caseRefund.aggregate({_sum:refundAmountCents})`. The `fetchAllCaseBalanceExportData` flavor
(used by the managed CSV/XLSX export) is a single `$queryRaw` against MySQL tables
`` `case` ``, `case_payment_allocation`, `payment`, `case_refunds`.
JS POST-PROCESSING:
- `balance = sum(allocation.allocatedAmount) - sum(refund.refundAmountCents) / 100`. Mixed
  units — allocatedAmount is dollars Decimal, refundAmountCents is integer cents.
- `dateOfInitialFunding = min(payment.paidAt across INCOMING+COMPLETED|APPROVED allocations,
  falling back to min(allocation.createdAt) if no paidAt)`. Null if no qualifying
  allocations.
- `sevenDigitId = case.shortId || "N/A"`.
- Day bounds are **UTC** (not EST).
RESPONSE SHAPE: `{success, data:{date:ISO, cases:[{id, sevenDigitId, disputeName,
dateOpened, timeOpened, dateOfInitialFunding, balance}], pagination, summary:{totalCases,
totalBalance}}}`.
Gotchas:
- Balance is `Decimal - cents/100` — V10 must convert refund cents.
- A case appears with `balance=0` even if it has zero allocations (any case created on/before
  the report date is included).
- Allocations and refunds are independently filtered by their own `createdAt <= endOfDay`.

---
ENDPOINT: /api/reports/cms-payments
HTTP method: GET
Auth: session + role in CMS_PAYMENTS_ALLOWED_ROLES.
Query params accepted: `startDate`, `endDate`, `caseTypes` (csv DisputeType subset),
`paymentStatuses` (csv PaymentStatus subset).
Body params (if POST): n/a
PRIMARY TABLES touched: `payment`, `casePaymentAllocation`, `case`.
PRISMA QUERY SHAPE:
- `payment.findMany({where:{...dateFilter, ...paymentStatusFilter, ...caseTypeFilter via
  caseAllocations.some.case.typeOfDispute, type:"CASE_PAYMENT"}, include:caseAllocations.
  case:{id,createdAt}, orderBy:{createdAt:asc}})`.
- `casePaymentAllocation.groupBy({by:['caseId'], where:{payment:{...}}, _sum:{
  allocatedAmount}, _count:{id}})`.
- `case.findMany({where:{id:{in:caseIds}}, select:{id, typeOfDispute}})`.
- `payment.groupBy({by:['status'], where:{...,type:CASE_PAYMENT}, _count:{id}})`.
- `case.groupBy({by:['status'], where:{...,paymentAllocations.some.payment.type=CASE_PAYMENT}})`
- Multiple aggregate queries for keyMetrics (current vs previous month).
JS POST-PROCESSING:
- Builds `monthlyTrends[{month:"YYYY-MM", amount, cases:uniqueCount}]` — month derived from
  local `getFullYear()/getMonth()`. Cases counted via a Set of allocation.caseId.
- `paymentByType` mapping: SINGLE→"Single Item", BATCHED→"Batched", BUNDLED→"Bundled",
  unknown→"RFI Cases", else "Other"; with a hard-coded color per category.
- `paymentStatus` status string converted to "Title case" with `_` → space (e.g.
  "ON_HOLD"→"On hold").
- `processingTimeline` 4 stages: Submission/Payment Received/Processing/Completed; falls
  back to fixed percentages (90/80/70%) of `case.count` when no real status data exists.
- `outstandingPayments` = `payment.count({status IN [PENDING, ON_HOLD], type=CASE_PAYMENT})`
  with NO date filter.
- keyMetrics totalPayments uses `_sum.amount` — already in dollars Decimal.
RESPONSE SHAPE: `{success, data:{keyMetrics, paymentTrends, paymentByType, paymentStatus,
processingTimeline}}`.
Gotchas:
- "RFI Cases" label is a fallback for unknown typeOfDispute — typically there is no such
  category in reality.
- The aggregator JOINs payment → caseAllocations.some — payments not linked to any case are
  EXCLUDED.

---
ENDPOINT: /api/reports/dashboard-stats
HTTP method: GET
Auth: session + role in REPORT_ACCESS_ROLES.
Query params accepted: `startDate`, `endDate` (both required together; invalid format → 400).
Body params (if POST): n/a
PRIMARY TABLES touched: `case`, `payment`, `user`.
PRISMA QUERY SHAPE: Parallel
- `case.count({where:dateFilter})` (filtered total)
- `payment.aggregate({where:{...dateFilter, type:CASE_PAYMENT, status:COMPLETED},
  _sum:{amount}, _count:{id}})`
- `user.count({where:{role:{in:["arbitrator","arbitrator-contractor"]}}})`
- `calculateProcessingTime(dateFilter)`
- previous-month equivalents using `getDateRanges('month').previous` window.
JS POST-PROCESSING: Computes `change` and `changeType` via
`calculateHistoricalComparison(current, previous)` — for resolution time the sign is
INVERTED (lower is better). Returns `{totalCases:{value,change,changeType}, totalPayments:{
value:_sum.amount,count:_count.id,change,changeType}, avgProcessingTime:{value,change,
changeType}, activeArbitrators:{value,change,changeType:"neutral"}}`.
RESPONSE SHAPE: `{success, data:{...stats above}}`.
Gotchas:
- `activeArbitrators` doesn't honor the date filter (snapshot).
- `previousMonthArbitrators` uses `createdAt:{lte: prevRange.lte}` — cumulative count, not
  a window count. V10 should not query "arbitrators created in prev month".
- "Total payments" is restricted to type=CASE_PAYMENT AND status=COMPLETED — V10 must apply
  both filters together.

---
ENDPOINT: /api/reports/due-dates
HTTP method: GET
Auth: session + role in REPORT_ACCESS_ROLES.
Query params accepted (parsed by `parseDueDatesFilters`):
- `dateRange` preset in {all, overdue, due_today, due_this_week, due_this_month, custom}
  (anything else → "all"). For "custom", uses `startDate`/`endDate`.
- `caseStatuses`, `caseTypes` — csv, filtered against `CaseStatus`/`DisputeType` enums.
- `urgency` in {all, overdue, urgent, warning, normal} (else "all").
- `sortBy` in {due_date, status, created} (default due_date), `sortOrder` (asc/desc).
- `page`, `limit` standard pagination; `all=true` returns everything.
Body params: n/a
PRIMARY TABLES touched: `case` (with assignedTo, initiatingParty, nonInitiatingParty).
PRISMA QUERY SHAPE: `case.findMany({where:AND[
  {OR:[{due_date:notNull},{due_date_until_decision:notNull},{eligibilityDueDate:notNull},
  {paymentDueDate:notNull}]},
  (if dateRange): {OR:[{due_date:filter},{due_date_until_decision:filter},
  {eligibilityDueDate:filter},{paymentDueDate:filter}]},
  (caseStatuses), (caseTypes)
], select:DUE_DATES_CASE_SELECT, orderBy:[primarySort, {id}]})`.
JS POST-PROCESSING:
- `computeDueDateFields`: picks the **primary** due date in this priority order:
  `due_date` > `eligibilityDueDate` > `paymentDueDate` > `due_date_until_decision`. Labels:
  "Current Due Date" / "Eligibility Due Date" / "Payment Due Date" / "Decision Deadline".
- `daysUntilDue = ceil((primaryDueDate - now) / 86_400_000)`.
- `dueDateStatus.urgencyLevel` comes from `getDueDateStatus()` (in lib/utils/due-date-utils).
- Urgency filter is applied IN MEMORY after the DB sort — when urgency != "all", the route
  hydrates a light projection to compute urgency, slices the resulting IDs for pagination,
  then refetches the full select. This is significant for V10: SQL must compute the same
  urgency derivation.
- Date-range presets:
  - overdue: `lt: now`
  - due_today: `[startOfDay(now), startOfDay(now+1))`
  - due_this_week: `[startOfDay(now - now.getDay()), +7days)` — local time, Sunday start.
  - due_this_month: first day of month inclusive to first day next month exclusive.
  - custom: `[startOfDay(startDate), startOfDay(endDate)+1day)`.
RESPONSE SHAPE: `{success, data:{cases:[ProcessedDueDateCase{id, disputeReferenceNumber,
status, createdAt, typeOfDispute, primaryDueDate, dueDateType, dueDateStatus,
daysUntilDue, assignedTo, initiatingParty, nonInitiatingParty}], pagination | total}}`.
Gotchas:
- Date-range filter uses any of 4 date columns — case appears if ANY column falls in the
  window, but `primaryDueDate` may be a DIFFERENT column. V10 must not assume the matched
  column == the primary.
- "Urgency" is computed from primary; not a stored column.
- Week start is Sunday (local TZ).

---
ENDPOINT: /api/reports/due-dates/summary
HTTP method: GET
Auth: session + role in REPORT_ACCESS_ROLES.
Query params accepted: Same filters as /due-dates (no sort/pagination).
PRIMARY TABLES touched: `case`.
PRISMA QUERY SHAPE: `case.findMany({where:dueDatesWhereClause, select:DUE_DATES_LIGHT_SELECT
={id,due_date,due_date_until_decision,eligibilityDueDate,paymentDueDate}})`.
JS POST-PROCESSING: For each case derive primary + urgency in memory; then apply urgency
filter, then `buildDueDateSummary` counts {totalCases, overdueCases, urgentCases,
warningCases, normalCases}.
RESPONSE SHAPE: `{success, data:{summary:{totalCases, overdueCases, urgentCases,
warningCases, normalCases}}}`.

---
ENDPOINT: /api/reports/export
HTTP method: POST
Auth: any (gated nowhere — always returns 410).
Notes: Retired endpoint; always returns 410 `{error:"Synchronous report exports have been
retired. Use /api/reports/exports."}`. V10 should never call this.

---
ENDPOINT: /api/reports/exports
HTTP methods: GET, POST
Auth: session. GET with `scope=admin` requires admin role
(`canAdministerManagedFileExports`). POST requires `canAccessManagedReportExport(role,
reportType)`.
GET query params: `reportType` (filter), `scope` (admin), `status` (must be valid
ManagedFileExportStatus), `search` (≤100 chars), `take` (default 100, capped at 100 for
admin; user scope is always 10), `requestedByUserId` (admin only).
POST body: `{reportType:string, format:"csv"|"excel"|"pdf", filters:object, metadata?:object}`.
- `reportType` must be in `ASYNC_REPORT_EXPORT_TYPES`: case-balance, daily-transactions,
  payment-variance, cms-payments, case-analytics, team-performance, due-dates,
  outstanding-payments, idre-payouts, unpaid-disputes, daily-funds-incoming,
  daily-funds-outgoing.
- `format=pdf` is only allowed for `due-dates`.
- Each reportType has a strict Zod schema for `filters` — see `reportValidationSchemas` in
  the route.
PRIMARY TABLES touched (per-report): the underlying report builder; the route itself touches
`managedFileExport` for listing and a transaction lock.
JS POST-PROCESSING: Creates a queued `ManagedFileExport` row (status PENDING, etc.) and
enqueues a background job; returns 202 with the serialized record. The actual report
materialization is async via `buildManagedExportFileShared` (in `managed-export-builder.ts`)
which dispatches per `reportType`.
RESPONSE SHAPE (POST): `{success, data:ManagedFileExport}` with 202; 409 if a job is already
in progress for the same report.
RESPONSE SHAPE (GET): `{success, data: ManagedFileExport[]}`.
Gotchas: V10 should consider this an async fire-and-poll endpoint; not byte-equal to live
report endpoints because the data is a SNAPSHOT taken at job-run time (and for cms-payments
/ case-analytics the snapshot is supplied client-side via `metadata.snapshotData`).

---
ENDPOINT: /api/reports/exports/[exportId]
HTTP method: GET
Auth: session; record visible to its requester OR a managed-file-export admin. Also
re-checks `canAccessManagedReportExport(role, reportType)`.
PRIMARY TABLES touched: `managedFileExport`.
PRISMA QUERY SHAPE: `managedFileExport.findFirst({where:{id, requestedByUserId} OR
{id}(admin)})`.
RESPONSE SHAPE: `{success, data: ManagedFileExport}`.

---
ENDPOINT: /api/reports/exports/[exportId]/download
HTTP method: GET
Auth: same as above.
Behavior: Issues `getManagedFileExportDownloadUrl(record)` (S3 presigned URL) and 302
redirects. Returns 202 with `Retry-After:10` if "Export is not ready for download", 409 if
"Export file is not available", 422 if URL invalid.

---
ENDPOINT: /api/reports/exports/[exportId]/retry
HTTP method: POST
Auth: same. `?rescue=true` is admin-only and re-dispatches stuck PENDING/ENQUEUED/PROCESSING
jobs (e.g. lost SQS message).
Status semantics: 409 "Export already being retried", 400 "Only failed exports can be
retried" or "Export is already queued or in progress", 404 "Export not found".

---
ENDPOINT: /api/reports/idre-payouts
HTTP method: GET
Auth: session + role in DAILY_TRANSACTIONS_REPORT_ROLES.
Query params accepted: `from` (YYYY-MM-DD, default today UTC), `to` (default `from`).
PRIMARY TABLES touched: `payment`, `casePaymentAllocation`, `case`, `disputeLineItems`.
PRISMA QUERY SHAPE: `payment.findMany({where:{direction:OUTGOING, status:COMPLETED,
createdAt:{gte:from,lte:to}}, include:{caseAllocations:{include:{case:{select:{
disputeReferenceNumber, status, typeOfDispute, decision_date, closed_at, closure_reason,
DisputeLineItems:{select:{id}}}}}}}, orderBy:{createdAt:desc}})`.
JS POST-PROCESSING (this is the heart of what V10 must replicate):
- `extractPayee(payment)` — read `bankingSnapshot.accountHolderName` JSON or fall back to
  `recipientName`.
- Filter: only payments whose lowercased payee is in `["halo", "veratru", "capitol bridge"]`.
- For each kept payment iterate its caseAllocations; for each case derive
  `entityFeePerPartyCents` using `lib/constants/pricing.CASE_PRICING`:
  - SINGLE → CASE_PRICING.SINGLE.ENTITY_FEE
  - BUNDLED → CASE_PRICING.BUNDLED.ENTITY_FEE
  - BATCHED → CASE_PRICING.BATCHED.ENTITY_FEE plus
    `ceil((lineItemCount-25)/25) * BATCHED.SURCHARGE_PER_25_ITEMS` when lineItemCount > 25.
  - 50% discount if `status in {PENDING_CLOSURE_PAYMENTS, PENDING_ADMINISTRATIVE_CLOSURE,
    CLOSED_ADMINISTRATIVE}` AND `closure_reason in {SETTLEMENT, WITHDRAWAL, WITHDRAWAL_IP,
    WITHDRAWAL_NIP}`.
  - 0 if `status in {INELIGIBLE, INELIGIBLE_PENDING_ADMIN_FEE}` OR
    `status == NOTICE_OF_DISMISSAL_NON_PAYMENT` OR
    `(status==CLOSED_ADMINISTRATIVE AND closure_reason==DISMISSAL_NON_PAYMENT_BOTH)`.
- "Date Payment Completed" uses `payment.processedAt ?? paidAt ?? updatedAt ?? createdAt`
  formatted in `America/New_York` with " EST" appended.
RESPONSE SHAPE: `{reportType:"idre-payouts", format:"csv", filters:{from,to}, data:{date,
cases:[{Payee, "Dispute ID", "Dispute Status" (status with underscores→spaces), "Date
Decision Rendered", "Date Dispute Closed", "Entity Fee Paid Per Party":"$N.NN", "Date
Payment Completed":"... EST"}]}, success:true}`.
Gotchas:
- Date filter is on `createdAt` (the route) but the displayed "Date Payment Completed" is
  the COALESCE chain — they're different columns. The export-helper variant
  (`lib/reports/idre-payouts-export.ts`) filters by `OR` across processedAt/paidAt/updatedAt/
  createdAt — that's the more accurate window. The route's narrower createdAt filter is the
  one V10's known-path mode must match for the live endpoint.
- The export helper has slightly different entity-fee gating: it sets fee=0 when ineligible
  UNLESS it's also an administrative settlement/withdrawal. The route just sets fee=0 for
  any ineligible.
- "halo", "veratru", "capitol bridge" allowed payees can be overridden by env var
  `ALLOWED_PAYEES` in the export helper, but NOT in the route.
- `lib/reports/idrePayouts.ts` is an unrelated raw-SQL flavor of the report that returns
  only 3 columns and is currently not wired to the route. There's a typo in its SQL
  (`JOIN  60case 60 c`) which would break it — V10 should NOT use it as a reference.
- Cents division → `${(cents/100).toFixed(2)}` — output is a string `"$x.xx"`.

---
ENDPOINT: /api/reports/outstanding-payments
HTTP method: GET
Auth: session + role in REPORT_ACCESS_ROLES + PostHog feature flag `IDRE-492` (fail-open).
Query params accepted: `from`, `to` (any parseable date; from defaults to "any earlier"; to
defaults to "any later"; bounds normalized to start/end of day local), `search` (≤
implicit 200 via Zod for exports), `page`, `limit` (`validatePaginationParams`).
PRIMARY TABLES touched: `case`, `organization`, `member`, `user`, `disputeLineItems`,
`casePaymentAllocation`, `payment`.
PRISMA QUERY SHAPE:
- `case.findMany({where:{status IN [PENDING_PAYMENTS, PENDING_SECOND_PAYMENT,
  PENDING_ADMINISTRATIVE_CLOSURE, INELIGIBLE, INELIGIBLE_PENDING_ADMIN_FEE], createdAt:
  rangefilter}, select:{id, disputeReferenceNumber, status, createdAt, statusChangedAt,
  typeOfDispute, initiatingPartyOrganization:{id,name,email,members:{userId}},
  nonInitiatingPartyOrganization:{id,name,email,members:{userId}}, DisputeLineItems:{id},
  paymentAllocations:{partyType, payment:{id, status, direction, type, createdAt, dueDate}}}
  , orderBy:{createdAt:asc}})`.
- Then `user.findMany({where:{id:{in:memberUserIds}}, select:{id,email}})`.
JS POST-PROCESSING:
- `latestIncomingPaymentStatus(allocations, party)` — filter allocations where
  `partyType==party AND payment.direction==INCOMING`, take payment, sort by createdAt DESC,
  take first; the status of that payment determines paid/unpaid.
- `isPartyPaid(status) = status in {PENDING, APPROVED, COMPLETED}` — note PENDING counts as
  "paid" here (V10 had bugs around this).
- Row is included only if at least one of IP/NIP is unpaid.
- `amountDue = calculateCasePaymentAmount(typeOfDispute || BUNDLED, lineItemCount) / 100`
  (so dollars). lineItemCount defaults to 1 when DisputeLineItems is empty.
- `paymentDueDate = createdAt + 30 business days` (skip Sat/Sun; relies on local TZ
  day-of-week).
- `ipEmails` / `nipEmails` arrays are de-duplicated unions of `organization.email` and each
  member's `user.email`.
- Search filter is applied IN MEMORY on `disputeId/ipOrganizationName/nipOrganizationName/
  ipEmails/nipEmails` (case-insensitive contains).
- Summary `{totalOutstanding:rows.length, totalAmountDue: sum of amountDue per unpaid party
  (so doubled if both unpaid), ipUnpaidCount, nipUnpaidCount}`.
RESPONSE SHAPE: `{success, data:{date:ISO now, rows:[OutstandingPaymentRow], summary,
pagination}}`.
Gotchas:
- Feature flag `IDRE-492` can hide this endpoint.
- `from`/`to` filter is on `case.createdAt`, NOT on payment activity.
- `amountDue` doubles when both parties unpaid (intentional) — V10's SQL must not assume
  one row per case.
- "PENDING" status counts as paid here.

---
ENDPOINT: /api/reports/recent-activity
HTTP method: GET
Auth: session + role in REPORT_ACCESS_ROLES.
Query params accepted: `startDate`, `endDate` (both required together; default = last 7
days from now).
PRIMARY TABLES touched: `caseAction`, `payment`, `case`, `user`.
PRISMA QUERY SHAPE:
- `caseAction.findMany({take:10, orderBy:{createdAt:desc}, where:{createdAt:filter},
  include:{case:{id, disputeReferenceNumber, status}, user:{name, role}}})`.
- `payment.findMany({take:5, where:{createdAt:filter, type:CASE_PAYMENT}, select:{id,
  amount, status, createdAt}, orderBy:{createdAt:desc}})`.
- `case.findMany({take:5, where:{createdAt:filter}, select:{id, disputeReferenceNumber,
  createdAt, typeOfDispute}, orderBy:{createdAt:desc}})`.
JS POST-PROCESSING: Builds a unified `activities[]` with per-actionType message templates.
Each item has `{type, message, detail, timestamp:"N minutes/hours/days ago", icon, color}`.
Returns `activities.slice(0,5)`.
RESPONSE SHAPE: `{success, data:[{type, message, detail, timestamp, icon, color}]}` (max 5).
Gotchas:
- Timestamps are RELATIVE strings ("5 minutes ago"), then re-sorted by parsing those
  strings — lossy. V10 cannot reproduce exact ordering deterministically.
- Recent cases get bucketed into a SINGLE "New cases submitted" entry, not one per case.

---
ENDPOINT: /api/reports/team-performance
HTTP method: GET
Auth: session + role in REPORT_ACCESS_ROLES.
Query params accepted: `startDate`, `endDate`, `arbitrators` (csv user IDs).
PRIMARY TABLES touched: `user`, `case`, `arbitrationDecision`.
PRISMA QUERY SHAPE:
- `user.findMany({where:{role IN ['arbitrator','arbitrator-contractor','admin-support',
  'eligibility-specialist']}, include:{assignedCases:{where:{...dateFilter,
  ...arbitratorFilter}, include:{arbitrationDecision:true}}, arbitrationDecisions:{where:{
  case:dateFilter}}}})`.
- `case.groupBy({by:['assignedToId','createdAt'], where:{...dateFilter, assignedToId:not
  null, assignedTo:{role IN ['arbitrator','arbitrator-contractor']}}, _count})` for trends.
- Additional `user.findMany` for workload distribution.
- `user.count` for active team members + previous-month equivalents.
- Helpers `calculateAppealRate`, `calculateProcessingTime`, `calculateHistoricalComparison`,
  `getDateRanges('month')`.
JS POST-PROCESSING (per user):
- "Resolved cases" = assignedCases where status in {CLOSED_INITIATING_PARTY,
  CLOSED_NON_INITIATING_PARTY, FINAL_DETERMINATION_RENDERED}.
- `avgResolutionTime` = round(avg(ceil((endDate - createdAt)/day_ms))) where
  `endDate = statusChangedAt || updatedAt`.
- `successRate` = round(successfulDecisions / totalDecisions * 100); successful =
  awardRecipient in {INITIATING_PARTY, NON_INITIATING_PARTY} (i.e. NOT SPLIT_DECISION).
- `arbitratorPerformance` trends bucketed by **3-letter month name** via toLocaleDateString;
  collisions across years possible.
- `performanceBenchmarks` produces 4 metrics with `teamAvg / topPerformer / target`.
- `previousAvgSuccessRate` is currently hard-coded as `avgSuccessRate - 2` (TODO marker in
  code) — known issue, do not replicate this in V10.
RESPONSE SHAPE: `{success, data:{keyMetrics, userProductivity, arbitratorPerformance,
workloadDistribution, performanceBenchmarks}}`.
Gotchas:
- `previousAvgCasesPerMonth = (count of cases with assignedToId not null in prev month) /
  totalTeamMembers` — divides by CURRENT team count, not prev.
- `topPerformerAppealRate = min(individualAppealRates)` — assumed lower is better.
- Roles `admin-support` and `eligibility-specialist` are also classified as "team members"
  in productivity but only `arbitrator`/`arbitrator-contractor` appear in trend groupings.

---
ENDPOINT: /api/reports/unpaid-disputes
HTTP method: GET
Auth: session + role in REPORT_ACCESS_ROLES.
Query params accepted: none (no date filtering at the route level).
PRIMARY TABLES touched: `case`, `caseParty`, `organization`, `casePaymentAllocation`,
`payment`.
PRISMA QUERY SHAPE: `case.findMany({where:{status IN [PENDING_PAYMENTS,
PENDING_SECOND_PAYMENT, PENDING_ADMINISTRATIVE_CLOSURE, INELIGIBLE,
INELIGIBLE_PENDING_ADMIN_FEE]}, select:{id, disputeReferenceNumber, status, createdAt,
statusChangedAt, initiatingParty:{name,email}, nonInitiatingParty:{name,email},
initiatingPartyOrganization:{name}, nonInitiatingPartyOrganization:{name},
organization:{name}, paymentAllocations:{partyType, payment:{id, status, direction, type,
createdAt}}}, orderBy:{createdAt:asc}})`.
JS POST-PROCESSING: Same `latestIncomingPaymentStatus + isPartyPaid` as outstanding-payments.
Skip rows where both parties are paid. `readyForPaymentDate` = `statusChangedAt ??
createdAt` if status in {PENDING_PAYMENTS, PENDING_SECOND_PAYMENT, INELIGIBLE,
INELIGIBLE_PENDING_ADMIN_FEE}; else `createdAt`. `organizationName` = first non-null of
initiatingPartyOrganization, nonInitiatingPartyOrganization, organization, else "N/A".
RESPONSE SHAPE: `{date:ISO now, rows:[{disputeId, organizationName, nipPaymentStatus
("UNPAID" if no payment), nipName, nipEmail, ipPaymentStatus, ipName, ipEmail,
readyForPaymentDate, caseStatus}]}` — note: no `success:true` wrapper on this one.
Gotchas:
- No date filter — returns ALL matching cases.
- The export helper `fetchUnpaidDisputesExportData` DOES filter by date, and also clamps
  `readyForPaymentDate` into the from/to window. The live route does not.
- "UNPAID" is a SYNTHETIC status string; real PaymentStatus enum has no UNPAID value.

---

## PRISMA SCHEMA NOTES

Column casing in `prisma/schema.prisma` is significant — most columns are `camelCase` but
several legacy ones are `snake_case`. V10 has had past bugs with case mismatches; match
exactly.

### Case (Prisma model `Case`, table `case`)
`case` is a MySQL reserved word — raw SQL must back-quote it (`` `case` ``). Key columns:
- `id` (string, PK)
- `createdAt`, `updatedAt`, `statusChangedAt` (camelCase)
- `disputeReferenceNumber` (unique, Text)
- `shortId` (VarChar(7), unique — the "7-digit ID")
- `typeOfDispute` (`DisputeType?` = SINGLE | BUNDLED | BATCHED)
- `initiatorIs` (`Initiator` enum)
- `status` (`CaseStatus`, default INITIAL_ELIGIBILITY_REVIEW)
- Date columns (mixed casing — note `snake_case`):
  - `due_date`, `due_date_until_decision`, `decision_date`, `closed_at` — snake_case
  - `eligibilityDueDate`, `paymentDueDate`, `assignedAt`, `expirationDate`,
    `negotiationPeriodStart`, `returnedFromArbitrationAt`, `rfiReceivedAt`,
    `rfiRequestedAt` — camelCase
- FK ids: `initiatingPartyId`, `nonInitiatingPartyId` (→ `case_party.id`),
  `initiatingPartyOrganizationId`, `nonInitiatingPartyOrganizationId`, `organizationId`,
  `ownedByOrganizationId`, `assignedToId` (→ `user.id`), `createdById`, `returnedById`,
  `closed_by_user_id` (snake_case!).
- `closure_reason` (`CaseClosureReason?` — also snake_case),
  `closed_by_role` (snake_case Text).
- `priority` (`CasePriority` = LOW|NORMAL|HIGH|URGENT),
  `assignmentType` (`CaseAssignmentType`).

`CaseStatus` enum values (full list — V10's bot must memorize): INITIAL_ELIGIBILITY_REVIEW,
PENDING_PAYMENTS, PENDING_SECOND_PAYMENT, FINAL_ELIGIBILITY_REVIEW, PENDING_INITIAL_RFI,
PENDING_RFI, FINAL_ELIGIBILITY_COMPLETED, FINAL_DETERMINATION_PENDING,
FINAL_DETERMINATION_RENDERED, INELIGIBLE, INELIGIBLE_PENDING_ADMIN_FEE, CLOSED_DEFAULT,
CLOSED_DEFAULT_IP, CLOSED_DEFAULT_NIP, CLOSED_INITIATING_PARTY,
CLOSED_NON_INITIATING_PARTY, CLOSED_SPLIT_DECISION, NOTICE_OF_DISMISSAL_NON_PAYMENT,
CLOSED_ADMINISTRATIVE, PENDING_ADMINISTRATIVE_CLOSURE, PENDING_CLOSURE_PAYMENTS,
REOPENED_FOR_CORRECTION, PAYBACK_REQUEST.

`CaseClosureReason` includes the legacy `WITHDRAWAL_IP`/`WITHDRAWAL_NIP` plus modern
`SETTLEMENT`/`WITHDRAWAL`/`DISMISSAL` plus system-only `DISMISSAL_NON_PAYMENT_BOTH`,
`DEFAULT_IP_NON_PAYMENT`, `DEFAULT_NIP_NON_PAYMENT`.

### Payment (model `Payment`, table `payment`)
- `id` (cuid string), `createdAt`, `updatedAt`, `paidAt`, `processedAt`, `dueDate`,
  `checkMailedDate` — all camelCase.
- `type` (`PaymentType` enum = CASE_PAYMENT | REFUND_TO_PREVAILING_PARTY | CAPITOL_BRIDGE_FEE
  | CMS_INVOICE_PAYMENT | THIRD_PARTY_PAYMENT | CMS_ADMIN_FEE_TRANSFER | PARTY_REFUND_IP |
  PARTY_REFUND_NIP). NOTE: some routes also handle `ADMINISTRATIVE_FEE` and `ENTITY_FEE`
  strings (legacy / not in current enum).
- `amount` (`Decimal`, dollars), `expectedAmount` (`Decimal?`), `varianceAmount` (`Decimal?`).
- `status` (`PaymentStatus` = PENDING | ON_HOLD | APPROVED | COMPLETED | CANCELLED |
  FAILED).
- `direction` (`PaymentDirection` = INCOMING | OUTGOING).
- `paymentMethod` (`PaymentMethod` = ACH | WIRE | STRIPE | CHECK).
- `nachaBatchId` (→ `nacha_batch.id`), `incomingBankId`, `outgoingBankId`, `userId`,
  `refundedPaymentId`, `relatedCollectionInvoiceId`, `relatedRefundId`.
- `recipientName`, `description`, `memo`, `transactionId`, `checkNumber` — all camelCase
  Text.
- `bankingSnapshot` (JSON; routes parse `$.accountHolderName`).
- `collectionStatus` / `refundStatus` / `varianceType` are MySQL enum types (lowercased
  underscored names in the schema: `payment_collectionStatus`, `payment_refundStatus`,
  `payment_varianceType`).
- `includeOnNacha` (bool, default true), `idempotencyKey` (unique).

### CasePaymentAllocation (model `CasePaymentAllocation`, table `case_payment_allocation`)
- `id` (cuid), `createdAt`, `updatedAt` (camelCase).
- `paymentId`, `caseId` (FKs).
- `allocatedAmount` (`Decimal`, dollars).
- `partyType` (`PartyType` enum = INITIATING | NON_INITIATING — singular, NOT INITIATING_PARTY).
- `reconciliationStatus` (`CasePaymentAllocationReconciliationStatus`).
- Unique on (paymentId, caseId, partyType).

### ArbitrationDecision (model `ArbitrationDecision`, table `arbitration_decision`)
- `id`, `caseId` (unique — one decision per case), `arbitratorId`, `decisionType`,
  `awardRecipient` (`AwardRecipient` = INITIATING_PARTY | NON_INITIATING_PARTY |
  SPLIT_DECISION), `reasoning` (Text), `cmsDocumentPath`, `renderedAt`, `createdAt`,
  `updatedAt`.
- Note: `caseId` is UNIQUE; line-item-level decisions live in `LineItemDecision`
  (`line_item_decision`).

### Organization (model `Organization`, table `organization`)
- `id`, `name` (unique), `type` (`OrganizationType` = AGGREGATOR | PROVIDER | MAIN),
  `email`, `phone`, `address`.
- `partyRole` (`OrganizationPartyRole` = IP | NIP | BOTH).
- `parentOrganizationId`, `refundPayoutBankAccountId`.
- Relations: `initiatingPartyCases`, `nonInitiatingPartyCases`, `cases`,
  `ownedCases`, `members`.

### Member (model `Member`, table `member`)
- `id`, `organizationId`, `userId`, `role` (Text), `createdAt`.
- Unique on (organizationId, userId). V10's email-resolution queries should JOIN through
  this table.

### User (model `User`, table `user`)
- `id`, `name`, `email` (unique), `role` (Text — values used as raw strings in role
  allowlists). Roles seen: master-admin, payment-admin, payment-specialist, arbitrator,
  arbitrator-contractor, admin-support, eligibility-specialist.

### CaseRefund (model `CaseRefund`, table `case_refunds`)
- `id`, `caseId`, `partyId`, `refundType` (`RefundType` = CAPITOL_BRIDGE_FEE_FULL |
  CAPITOL_BRIDGE_FEE_PARTIAL), `refundReason` (`RefundReason`).
- `originalPaymentId`.
- `refundAmountCents` (Int — note **cents**, divide by 100 for dollars).
- `status` (`case_refunds_status` enum), `processedAt`, `scheduledProcessDate`.

### CmsInvoice (model `CmsInvoice`, table `cms_invoice`)
- `id` (cuid), `invoiceNumber` (unique), `invoiceDate`, `dueDate?`, `totalAmount`
  (`Decimal(15,2)`), `expectedAmount`, `amountDifference`, `description`,
  `status` (`CmsInvoiceStatus` = RECEIVED | VALIDATED | PROCESSED | DISCREPANCY | REJECTED),
  `processedAt`, `processedById`, `isItemized`.

### CmsInvoicePaymentAllocation (table `cms_invoice_payment_allocation`)
- `invoiceId`, `paymentId` (unique), `allocatedAmount` (`Decimal(15,2)`).

### Invoice (model `Invoice`, table `invoice`)
- Customer-facing invoices: `invoiceNumber`, `totalAmount`, `status` (`InvoiceStatus`),
  `dueDate`, `paidAt`, `organizationId`, `type` (`InvoiceType`).
- Separate from CmsInvoice; V10 must not conflate them.

### DisputeLineItems (model `DisputeLineItems`, table `dispute_line_items`)
- `id`, `caseId`, `disputeName`, `claimNumber`, `dateOfService`,
  `qualifyingPaymentAmount` (Decimal), `costSharingAmountAllowed`, `initialPaymentAmount`,
  `serviceCode`, `placeOfService`, `status` (`DisputeLineItemStatus` = ACTIVE | REMOVED).
- Used for BATCHED case lineItemCount and entity-fee surcharge calc.

### NachaBatch (model `NachaBatch`, table `nacha_batch`)
- `id`, `batchNumber` (unique), `createdAt`, `totalAmount`, `status` (`PaymentStatus`),
  `processedAt`, `effectiveDate`, `transmittedAt`, `transmissionId`, `transmissionError`,
  `transactionCount`, `fileContent`, `fileSizeBytes`, `s3BucketName`, `s3Key`, `s3Url`.
- Joined to `Payment.nachaBatchId`. The daily-funds report uses
  `nachaBatch.createdAt` as the effective payment date for batched payments.

### CaseAction (model `CaseAction`, table `case_action`)
- `id`, `caseId`, `userId`, `actionType` (`CaseActionType` enum — 28 values incl.
  CASE_CREATED, STATUS_CHANGED, ASSIGNED, NOTE_ADDED, DECISION_RENDERED), `fromValue`,
  `toValue`, `description`, `metadata` (Json), `createdAt`.

### ManagedFileExport (model `ManagedFileExport`, table see schema lines 68+)
- Tracks async export jobs. Status enum/checks via `isManagedFileExportStatus`.
- Stores `reportType`, `format`, `filters` (JSON), `metadata` (JSON),
  `requestedByUserId`, plus standard timestamps.

### Casing summary (for V10's SQL generator)
- snake_case table names: `case` (back-quoted), `case_payment_allocation`, `case_refunds`,
  `case_party`, `case_contact`, `case_action`, `case_note`, `case_party_payment_lock`,
  `nacha_batch`, `cms_invoice`, `cms_invoice_payment_allocation`, `arbitration_decision`,
  `line_item_decision`, `dispute_line_items`, `payment` (singular), `organization`,
  `member`, `user`, `invoice`, `invoice_item`, `invoice_payment`, `bank_account`.
- camelCase columns: most columns (`createdAt`, `paymentId`, `caseId`, `allocatedAmount`,
  `shortId`, `disputeReferenceNumber`, `statusChangedAt`, `eligibilityDueDate`,
  `paymentDueDate`, `assignedToId`, `nachaBatchId`, `bankingSnapshot`, `recipientName`,
  `processedAt`, `paidAt`, `transactionId`).
- snake_case columns on `case` to watch out for: `due_date`, `due_date_until_decision`,
  `decision_date`, `closed_at`, `closed_by_role`, `closed_by_user_id`, `closure_reason`,
  `closure_document_key`, `closure_notes`, `fee_disposition_snapshot`.
- snake_case columns on `case_refunds`: `refundAmountCents`, `scheduledProcessDate`,
  `originalPaymentId`, `refundType`, `refundReason` are actually camelCase; only the table
  name itself is snake. Status values (`case_refunds_status`) live in a snake_case enum
  type.

### Money & timezone summary
- Most monetary columns are `Decimal` in **dollars**: `payment.amount`,
  `payment.expectedAmount`, `payment.varianceAmount`, `cms_invoice.totalAmount`,
  `case_payment_allocation.allocatedAmount`, `invoice.totalAmount`,
  `dispute_line_items.qualifyingPaymentAmount`.
- `case_refunds.refundAmountCents` is **Integer cents** — divide by 100.
- "EST" actually means `America/New_York`. Daily-funds and idre-payouts format output in
  EST; daily-transactions/case-balance use UTC. case-analytics monthly bucketing uses
  server local time. due-dates week-start uses local time (Sunday).

### "Paid" semantics (used by outstanding-payments & unpaid-disputes)
A party is "paid" iff its latest INCOMING allocation's payment has
`status IN {PENDING, APPROVED, COMPLETED}`. Notably, **PENDING counts as paid** —
intentional, to avoid double-counting in-flight money. ON_HOLD, CANCELLED, FAILED, or
absent allocation = unpaid.
