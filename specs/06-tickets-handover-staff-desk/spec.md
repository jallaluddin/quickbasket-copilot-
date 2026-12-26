

# Spec: Tickets, handover and staff desk

- **Feature:** 06 Tickets, handover and staff desk
- **Rules:** T1–T13, X2–X4
- **Status:** Draft
- **Version:** 3

> A spec says WHAT the system must do and WHY. It does not prescribe implementation filenames, libraries, database paths or test infrastructure.

## 1. Goal

QuickBasket customers need a reliable way to hand unresolved problems to the support team. The support team needs to review tickets, respond to customers, update ticket statuses and approve or reject eligible refund requests.

Tickets and refunds must remain available after the application restarts. Customers must only access their own tickets, and private information must never appear in customer-visible ticket summaries, replies or logs.

The system must prevent duplicate tickets for the same issue, protect refund operations and ensure that only authorized staff can approve refunds or change ticket statuses.

## 2. User stories

1. As a customer, I want to request help from a real person so that my unresolved problem reaches the support team.
2. As a customer, I want my ticket number and status so that I can follow my request.
3. As a customer, I want to see my own tickets and staff replies without seeing internal notes or other customers' information.
4. As a customer, I want eligible small refunds processed automatically and larger refunds sent to staff for approval.
5. As a staff member, I want to see open tickets in priority order so that urgent problems are handled first.
6. As a staff member, I want to inspect a ticket and reply to the customer.
7. As a staff member, I want to approve or reject refund requests after the system checks the refund rules again.
8. As a staff member, I want ticket and refund records to remain available after restarting the application.

## 3. Rules

### T1 — Ticket and refund persistence

- Tickets and refunds must be saved persistently in SQLite.
- Records must remain available after the application closes and restarts.
- Each store has its own ticket and refund records, starting empty, according to R18.
- Ticket numbers use the format `T-0001`, `T-0002`, and so on.
- Refund numbers use the format `RF-0001`, `RF-0002`, and so on.
- Ticket and refund numbering must use separate counters.
- A refused refund attempt must not consume a refund number.
- A failed ticket creation or refund operation must not consume a number.
- Number allocation and record creation must be atomic. Two simultaneous operations must never receive the same number.
- Numbers must never be reused after a successful record has been created.
- Concurrent requests must not create duplicate records or corrupt numbering.

### T2 — Ticket fields, validation and privacy

Every ticket must contain:

| Field | Requirement |
|---|---|
| Ticket number | Unique number such as `T-0001` |
| Customer ID | Customer associated with the authenticated session |
| Order ID | Optional for ordinary tickets; required for refund tickets |
| Category | One of the R16 categories |
| Priority | One of the R16 priorities |
| Status | One of the T3 statuses |
| Reason | One of the T4 reasons |
| Summary | 1–200 characters |
| Chat summary | Maximum 500 characters, with personal data hidden |
| Created time | Ticket creation time |
| Updated time | Most recent update time |
| Staff reply | Customer-visible staff response, if available |
| Internal note | Staff-only information |

A refund ticket must also contain:

- The requested SKU.
- The refund amount.
- The refund reason.

**Customer identity**

- Every customer-originated ticket must use the customer ID from the authenticated session.
- The customer ID must never be trusted from the message text, AI output, or customer-controlled tool arguments.
- A customer cannot create a ticket for another customer by providing another customer's ID.
- Staff actions must operate on the selected ticket and its stored owner.

**Order ID validation**

- An ordinary ticket may have no order ID.
- If an order ID is supplied, it must match the valid QuickBasket order format and refer to an existing order.
- A malformed or unknown supplied order ID must not be accepted as a valid order reference.
- A refund ticket must always contain a valid order ID belonging to the authenticated customer.

**Summary validation**

- A summary must contain between 1 and 200 characters.
- Empty or whitespace-only summaries are invalid.
- The system must not expose private refund details in a customer-visible summary.
- For refund-review tickets, use a generic summary such as:

  `Your refund request requires staff review.`

- Refund SKU, amount and reason must remain in staff-only refund fields.

**Personal-data protection**

- Personal data must be masked before free-text content is saved, displayed or logged.
- Apply the Phase 1 masking rules R5, including `[PHONE]`, `[CNIC]`, `[EMAIL]` and `[CARD]`.
- This applies to summaries, chat summaries, staff replies, internal notes and duplicate-ticket notes.
- A chat summary must not exceed 500 characters.
- Internal notes must not exceed 500 characters.
- When new duplicate information is added and the note exceeds 500 characters, retain the newest information and safely remove older content.
- Masking labels must not be cut in half during truncation.
- Internal notes must never appear in customer-facing responses.

### T3 — Ticket statuses and allowed transitions

Only the following status changes are allowed:

| Current status | Allowed next status |
|---|---|
| `open` | `in_progress`, `waiting_on_customer`, `resolved` |
| `in_progress` | `waiting_on_customer`, `resolved` |
| `waiting_on_customer` | `in_progress`, `resolved` |
| `resolved` | `closed`, `in_progress` |
| `closed` | None |

Rules:

- A status change outside this table must be refused.
- A closed ticket is final and cannot be reopened.
- Every successful status change updates the ticket's updated time.
- A failed status change must not modify the ticket.
- Customers cannot change ticket statuses.

### T4 — When a ticket is created

A ticket may be created when one of the following handover reasons applies:

| Reason | When | Default priority |
|---|---|---|
| `not_found` | The help center returns not found and the customer still needs an answer | `normal` |
| `asked_for_human` | The customer asks to speak to a person, as defined in T5 | `normal` |
| `refund_review` | A refund request over Rs 1,000 passes all refund eligibility rules | `high` |
| `safety` | The message contains a safety word defined in R21 | `urgent` |
| `legal` | The message contains a legal or public complaint word defined in R22 | `high` |
| `chat_flagged` | Three blocked messages occur in one chat, according to G4 | `high` |
| `tool_error` | A tool or help-center operation fails and the customer accepts the offered handover | `normal` |

Additional rules:

- Safety, legal and human-request detection must follow T5 and the R21–R22 rules.
- Safety and legal handovers must not depend only on the AI deciding to create a ticket.
- A tool or help-center failure must produce an apology and an offer of a ticket, following A11.
- The provisional behavior for `tool_error` is to create the ticket when the customer accepts the offer. This assumption must be confirmed in Section 7.
- A ticket must not be lost if triage fails.
- Every successfully created ticket must be persisted and logged.

### T5 — Detecting a request for a human

A customer is considered to be asking for a human when the message contains one or more of these phrases:

- `human`
- `real person`
- `talk to someone`
- `talk to a person`
- `customer care`
- `manager`
- `agent se baat`
- `insaan se baat`
- `kisi se baat`
- `banday se baat`

Matching rules:

- Matching is case-insensitive.
- Extra spaces between words are allowed.
- Phrases must match as whole phrases, not as arbitrary character fragments inside unrelated words.
- Punctuation around a phrase must not prevent a match.
- The system must not match an unrelated word merely because it contains the same letters.
- The phrase `social media` belongs to the legal/public complaint detection in R22, not human-request detection.
- Detection must work for English and the listed Roman Urdu phrases.

### T6 — Ticket triage

Every new ticket must be triaged according to R19–R23.

Triage produces:

| Field | Allowed value or rule |
|---|---|
| Category | One of the R16 categories |
| Priority | One of the R16 priorities |
| Language | `english`, `urdu`, `roman_urdu` or `mixed` |
| Order ID | Valid order ID or none |
| Summary | One-line summary, maximum 120 characters |
| Needs human | Boolean |

Rules:

- Triage output must use a consistent structured shape.
- Invalid category, priority, language, order ID, summary or `needs_human` values must be rejected or replaced with safe defaults.
- If triage fails, the ticket must still be created with the default values associated with its handover reason.
- A customer message containing a valid order ID takes precedence over a missing or conflicting order ID returned by triage, following R20.
- The selected order ID must still pass T2 ownership and existence validation.
- A customer must not be able to set ticket priority by supplying a priority in message text or customer-controlled tool arguments.
- A priority produced by the validated internal triage process may raise the default priority.
- A trusted staff/system priority may also raise the priority.
- The final priority is the highest valid priority from the handover reason and permitted internal triage or staff/system inputs.
- A lower priority must never reduce the default priority for a safety, legal or refund-review ticket.
- R21 safety words always require `urgent` priority and `needs_human = true`.
- R22 legal/public complaint words require at least `high` priority and `needs_human = true`.
- An `asked_for_human` ticket must always have `needs_human = true`.
- Safety and legal rules must take precedence over lower-priority classifications.
- A triage summary must not expose private refund details when the ticket reason is `refund_review`.
- A customer-visible refund summary must remain generic even if triage returns SKU, amount or refund-reason details.

### T7 — Duplicate ticket handling

The system must prevent duplicate open tickets for the same issue.

**Ordinary tickets**

- For an ordinary ticket with an order ID, an existing open ticket for the same customer and order must be reused.
- For an ordinary ticket without an order ID, an existing open ticket for the same customer and reason must be reused.
- A second handover about the same issue adds a masked internal note to the existing ticket.
- The existing ticket number is returned.
- The existing ticket's original category, reason, summary and order ID must not be overwritten by duplicate information.
- Duplicate notes must follow the 500-character limit and safe truncation rule in T2.

**Refund tickets**

Refund tickets use a separate duplicate-matching rule because different item lines in the same order are separate refund requests.

- A refund ticket matches an existing open refund ticket only when all three values match:
  - Same authenticated customer.
  - Same order ID.
  - Same SKU, compared case-insensitively.
- A repeated request for the same SKU must reuse the existing open refund ticket.
- The repeated request adds a masked internal note without overwriting the original refund fields.
- A request for a different SKU must create a separate refund ticket, even when the customer and order are the same.
- Each refund ticket must retain its own SKU, amount and refund reason.
- A duplicate refund request must never silently replace the original SKU, amount or reason.
- A duplicate request must not cause a second refund payment.
- A resolved or closed ticket is not an open duplicate.

### T8 — Customer refund requests

The `request_refund` operation must check all refund rules R7–R13 against the authenticated customer's own order.

The customer ID must come exclusively from the authenticated session. The operation must ignore any customer ID supplied in message text, AI output or customer-controlled tool arguments.

The refund flow is:

1. Confirm that the order belongs to the authenticated customer.
2. Confirm that the order exists and is delivered.
3. Confirm that the SKU exists in the order.
4. Normalize and validate the refund reason according to R9.
5. Confirm that the reason is permitted for the product category under R10.
6. Confirm that the refund request is within the time limit under R11.
7. Calculate the refund amount using the item-line quantity multiplied by its price under R12.
8. Confirm that the item line has not already been refunded under R13.
9. Apply the refund amount threshold.

Possible outcomes:

| Condition | Result |
|---|---|
| Any eligibility rule fails | Refuse the request with a clear reason. Do not create a refund or refund ticket. |
| Eligible refund is Rs 1,000 or less | Pay automatically and return the refund number and amount. |
| Eligible refund is over Rs 1,000 | Do not pay. Create a `refund_review` ticket with high priority. |

Additional rules:

- The delivery fee is never included in the refund amount.
- Every refund ticket must store the correct order ID, SKU, amount and refund reason.
- A refund ticket must have a generic customer-visible summary.
- The customer must not see staff-only refund details through ticket summaries or ticket-list responses.
- A large refund request must not be paid automatically.
- Creating a refund ticket does not mean the refund has been approved or paid.
- Staff approval must recheck every refund rule before payment.
- If the item is no longer eligible at approval time, no payment is made.
- A failed or refused attempt must not consume a refund number.
- Refunds are persisted according to T1 and X3.
- The customer assistant must not use the Phase 1 staff-approval flow for customer refund requests. Customer refunds follow this T8 process, according to X2.

### T9 — Customer handover response

When a ticket is created or an existing duplicate ticket is returned:

- The customer receives the ticket number.
- The customer receives the current ticket status.
- The response includes the exact sentence:

  `Our team replies within 24 hours.`

- The response must be in the customer's language where possible.
- The response must not include internal notes, private refund fields or another customer's information.
- The response must not claim that a refund has been paid when it is only awaiting staff review.
- If an existing ticket is reused, return its existing ticket number and current status.

### T10 — What customers can see

Customers can see only their own tickets.

The customer-facing ticket response contains exactly these fields:

1. Ticket number.
2. Status.
3. Summary.
4. Optional order ID.
5. Staff reply.

Rules:

- Customer ticket listing must use the authenticated session's customer ID.
- The customer must never provide the customer ID used to retrieve tickets.
- Customers must not see internal notes.
- Customers must not see another customer's tickets.
- Customers must not see staff-only refund fields, including SKU, refund amount and refund reason.
- Refund-review summaries must remain generic.
- Ticket responses must not expose database or internal implementation details.
- A request for another customer's ticket must not return that customer's data.

### T11 — Staff desk

Authorized staff must be able to perform the following terminal operations.

**List open tickets**

- Show tickets that are not resolved or closed.
- Sort urgent tickets first.
- Within the same priority, show the oldest tickets first.

**Open one ticket**

- Show all ticket details to staff.
- Include internal notes and refund details when present.
- Never expose these staff-only details through customer endpoints.

**Reply to a ticket**

- Save the staff reply.
- Mask personal data before saving.
- Set the ticket status to `waiting_on_customer`.
- Update the ticket's updated time.
- Make the reply visible to the ticket's owner through T10.

**Change ticket status**

- Allow only transitions defined in T3.
- Refuse invalid transitions without changing the ticket.

**Approve a refund ticket**

- Only staff can approve a refund ticket.
- Recheck all refund rules R7–R13 before payment.
- Use the stored customer, order, SKU and refund information.
- Do not trust the AI or customer to decide eligibility.
- If the refund is no longer eligible, do not pay it and show the reason to staff.
- If payment succeeds, resolve the ticket.
- If the ticket was previously rejected and reopened for another decision, replace the previous rejection reply with a masked approval confirmation.
- The customer-visible reply must not expose internal refund fields.
- The staff view must show the successful refund result.

**Reject a refund ticket**

- Only staff can reject a refund ticket.
- A rejection requires a reason.
- Mask personal data in the reason before saving.
- Save the reason as the staff reply.
- Resolve the ticket.
- Make the staff reply visible to the customer.
- Do not issue a refund number or pay money for a rejected request.

**Reopening a rejected refund ticket**

- A resolved ticket may be reopened to `in_progress` according to T3.
- Staff may then review and approve it again.
- A successful later approval must replace the old rejection reply with a masked approval confirmation.
- The customer must not continue seeing an outdated rejection as the current outcome after a successful approval.

### T12 — Logging

The system must add the following events using the Phase 1 log format.

| Event | When | Required information |
|---|---|---|
| `ticket_created` | A new ticket is created | Customer ID, ticket ID, reason and priority |
| `ticket_updated` | A ticket is updated | Customer ID, ticket ID and status |
| `escalated` | A handover occurs | Customer ID, reason and ticket ID when available |
| `refund_paid` | A refund is successfully paid | Customer ID, refund ID and amount |
| `refund_ticket` | A refund-review ticket is created | Customer ID, ticket ID and requested amount |

Rules:

- Every customer-related log event must include the customer ID.
- Staff actions must also include the customer ID of the ticket owner.
- Staff identity may be recorded where the staff identity is available.
- Session tokens and API keys must never be logged.
- Personal data must be masked before logging.
- Internal notes and full customer messages must not be copied into logs.
- A duplicate ticket must not create a misleading `ticket_created` event.
- A duplicate request must be recorded as an update when an internal note is added.
- A refused refund must not produce a `refund_paid` event.
- A refund-review ticket must not produce a `refund_paid` event until payment actually succeeds.
- If logging fails, the application must handle the error safely and must not falsely report a successful log write.

### T13 — Customer permissions and security

- Customers can create tickets only for their authenticated session.
- Customers can view only their own tickets.
- Customers cannot approve or reject refunds.
- Customers cannot change ticket statuses.
- Customers cannot edit staff replies or internal notes.
- Customers cannot change ticket ownership.
- Customers cannot set staff-only refund fields.
- Customer-controlled message text, model output and tool arguments must never override the authenticated customer identity.
- Staff-only operations must not be exposed through customer-facing endpoints.
- Invalid or unauthorized requests must fail safely without changing ticket or refund records.

### X2 — Customer refund flow

- Customer refund requests follow T8.
- Eligible refunds of Rs 1,000 or less are paid automatically.
- Eligible refunds over Rs 1,000 become staff-review tickets.
- The customer assistant does not request the Phase 1 staff approval step before making a small eligible refund.
- The system must still recheck the refund rules in code.
- The customer must receive an accurate result: paid, awaiting staff review, or refused.

### X3 — Persistent refund records

- Refund records must be saved persistently.
- Refund numbers must follow the R14 format.
- A successful refund must remain recorded after restart.
- The system must not issue a second refund for an item line that has already been refunded.
- A failed refund operation must not create a successful refund record or consume a refund number.
- Refund ticket approval must use the same refund eligibility checks as the original refund operation.

### X4 — Ticket triage integration

- Every new ticket must use the R19–R23 triage contract.
- Triage must provide category, priority, language, order ID, summary and `needs_human`.
- The result must be validated before it is used.
- R20 order ID extraction from the customer's message takes precedence when triage misses the order ID.
- R21 and R22 safety/legal rules must be enforced even if the AI triage result is wrong.
- Triage failure must not prevent a valid ticket from being created.
- Triage must not override authenticated customer identity.
- Triage must not expose private refund information in customer-visible summaries.

## 4. Acceptance criteria

### T1 — Persistence and numbering

- **T1-a:** A newly created ticket remains available after the application is restarted.
- **T1-b:** A successfully created ticket receives a unique `T-` number.
- **T1-c:** A successful refund receives a unique `RF-` number.
- **T1-d:** Ticket and refund counters operate independently.
- **T1-e:** A refused or failed operation does not consume a number.
- **T1-f:** Simultaneous ticket/refund creation cannot allocate the same number or create partial records.

### T2 — Ticket fields and privacy

- **T2-a:** An ordinary ticket can be created without an order ID.
- **T2-b:** A ticket with a supplied valid order ID stores that order ID.
- **T2-c:** A malformed or unknown supplied order ID is rejected.
- **T2-d:** A refund ticket cannot be created without a valid customer-owned order ID.
- **T2-e:** Empty summaries and summaries longer than 200 characters are rejected.
- **T2-f:** Chat summaries are masked and do not exceed 500 characters.
- **T2-g:** Internal notes are masked and do not exceed 500 characters.
- **T2-h:** When duplicate notes exceed the limit, the newest information is retained safely.
- **T2-i:** A refund-review ticket uses a generic customer-visible summary.
- **T2-j:** Refund SKU, amount and reason are stored as staff-only information.
- **T2-k:** A customer ID supplied in a message or tool argument cannot replace the authenticated session customer ID.

### T3 — Status transitions

- **T3-a:** Every allowed status transition succeeds.
- **T3-b:** Every disallowed status transition is refused.
- **T3-c:** A closed ticket cannot be reopened.
- **T3-d:** A successful status change updates the updated time.
- **T3-e:** A failed status change leaves the ticket unchanged.

### T4 — Handover reasons

- **T4-a:** A not-found handover creates a normal-priority ticket when the customer still needs an answer.
- **T4-b:** A human request creates a normal-priority ticket.
- **T4-c:** An eligible refund over Rs 1,000 creates a high-priority refund ticket.
- **T4-d:** A safety message creates an urgent ticket.
- **T4-e:** A legal/public complaint message creates at least a high-priority ticket.
- **T4-f:** Three blocked messages in one chat trigger the chat-flagged handover.
- **T4-g:** A tool/help-center failure produces an apology and an offer of a ticket. Under the provisional rule, the ticket is created when the customer accepts.

### T5 — Human-request detection

- **T5-a:** Every listed English phrase is detected regardless of capitalization.
- **T5-b:** Every listed Roman Urdu phrase is detected.
- **T5-c:** Extra spaces and surrounding punctuation do not prevent detection.
- **T5-d:** Partial matches inside unrelated words do not trigger a handover.
- **T5-e:** The phrase `social media` is detected under legal/public complaint rules, not as a human request.

### T6 — Triage

- **T6-a:** Valid triage output contains all six required fields.
- **T6-b:** Invalid category, priority and language values are rejected or safely replaced.
- **T6-c:** An invalid triage order ID cannot override a valid order ID extracted from the customer message.
- **T6-d:** A valid order ID from the customer message takes precedence over a missing triage order ID.
- **T6-e:** A triage failure does not prevent ticket creation.
- **T6-f:** A customer cannot raise priority through message text or customer-controlled arguments.
- **T6-g:** A valid internal triage priority may raise, but never lower, the handover default priority.
- **T6-h:** Safety words always produce urgent priority and `needs_human = true`.
- **T6-i:** Legal/public complaint words produce at least high priority and `needs_human = true`.
- **T6-j:** An `asked_for_human` ticket always has `needs_human = true`.
- **T6-k:** Triage summaries for refund-review tickets do not expose SKU, amount or refund reason.

### T7 — Duplicate tickets

- **T7-a:** A repeated ordinary handover for the same customer and order reuses the existing open ticket.
- **T7-b:** A repeated ordinary handover without an order reuses the existing open ticket for the same customer and reason.
- **T7-c:** A duplicate ordinary handover adds a masked internal note without overwriting original ticket fields.
- **T7-d:** A repeated refund request for the same customer, order and SKU reuses the existing open refund ticket.
- **T7-e:** A refund request for a different SKU creates a separate refund ticket, even when the order is the same.
- **T7-f:** Duplicate refund requests do not overwrite the original SKU, amount or refund reason.
- **T7-g:** Duplicate requests do not issue a second refund payment.
- **T7-h:** Resolved and closed tickets are not treated as open duplicates.
- **T7-i:** Duplicate notes remain masked and within the 500-character limit.

### T8 — Refund requests

- **T8-a:** A refund for an order that does not belong to the authenticated customer is refused.
- **T8-b:** A refund for an undelivered order is refused.
- **T8-c:** A SKU that is not in the order is refused.
- **T8-d:** An invalid refund reason is refused.
- **T8-e:** A reason that is not allowed for the item's category is refused.
- **T8-f:** A request outside the R11 time limit is refused.
- **T8-g:** The refund amount is quantity multiplied by the item-line price.
- **T8-h:** The delivery fee is never included.
- **T8-i:** An already-refunded item line is refused.
- **T8-j:** An eligible refund of Rs 1,000 or less is paid automatically.
- **T8-k:** An eligible refund over Rs 1,000 creates a high-priority refund ticket without paying money.
- **T8-l:** A refund ticket contains the correct order ID, SKU, amount and refund reason.
- **T8-m:** A refund ticket's customer-visible summary remains generic.
- **T8-n:** A refused refund does not create a refund ticket or consume a refund number.

### T9 — Customer handover response

- **T9-a:** A new ticket response includes the ticket number and current status.
- **T9-b:** The response includes the exact sentence `Our team replies within 24 hours.`
- **T9-c:** A duplicate handover returns the existing ticket number and current status.
- **T9-d:** A refund awaiting staff review is never described as already paid.

### T10 — Customer ticket access

- **T10-a:** A customer can list their own tickets.
- **T10-b:** The customer response contains only ticket number, status, summary, optional order ID and staff reply.
- **T10-c:** Internal notes are never returned.
- **T10-d:** Refund SKU, amount and reason are never returned.
- **T10-e:** A customer cannot retrieve another customer's tickets by changing an ID in a request.
- **T10-f:** The customer-facing refund summary does not disclose refund details.

### T11 — Staff desk

- **T11-a:** Open tickets are listed with urgent priority first and oldest tickets first within each priority.
- **T11-b:** Staff can open a ticket and see all its stored details.
- **T11-c:** Staff can reply to a ticket, and the status becomes `waiting_on_customer`.
- **T11-d:** Staff replies are masked before saving.
- **T11-e:** Staff can change status only through allowed T3 transitions.
- **T11-f:** Staff can approve a refund ticket only after all refund rules are checked again.
- **T11-g:** An ineligible refund is not paid and the reason is shown to staff.
- **T11-h:** Staff can reject a refund ticket only with a reason.
- **T11-i:** A rejected refund ticket can be reopened according to T3.
- **T11-j:** If a reopened rejected ticket is later approved, the old rejection reply is replaced by an approval confirmation.
- **T11-k:** A successful approval resolves the refund ticket.
- **T11-l:** Customers cannot invoke staff-only commands.

### T12 — Logs

- **T12-a:** Successful ticket creation produces `ticket_created`.
- **T12-b:** Ticket updates produce `ticket_updated`.
- **T12-c:** Handover produces `escalated` with its reason.
- **T12-d:** A successful payment produces `refund_paid`.
- **T12-e:** A refund-review ticket produces `refund_ticket`.
- **T12-f:** Customer-related events include the ticket owner's customer ID.
- **T12-g:** Staff actions identify the ticket owner in the event.
- **T12-h:** Logs never contain session tokens, API keys or unmasked personal data.
- **T12-i:** Duplicate ticket reuse does not produce a false new-ticket event.
- **T12-j:** A refund that has not been paid does not produce `refund_paid`.

### T13 — Permissions

- **T13-a:** Customers can create tickets only for their authenticated identity.
- **T13-b:** Customers can retrieve only their own tickets.
- **T13-c:** Customers cannot change ticket status.
- **T13-d:** Customers cannot approve or reject refunds.
- **T13-e:** Customers cannot edit internal notes or staff replies.
- **T13-f:** Unauthorized actions do not modify ticket or refund records.

## 5. Edge cases

1. A customer asks for a human repeatedly while the same ticket is still open. The system returns the same ticket number and adds an internal note.
2. A customer requests refunds for two different SKUs in the same order. Each eligible SKU gets its own refund ticket when staff review is required.
3. A customer repeats a refund request for the same SKU while its refund ticket is open. The existing ticket is returned without creating another payment.
4. A customer requests a refund for an item that has already been refunded. The request is refused.
5. A customer provides another customer's ID in the message. The authenticated session identity remains authoritative.
6. A customer provides an unknown order ID. The system refuses to attach that order to the ticket.
7. A customer creates an ordinary ticket without an order ID. The ticket is allowed if its other fields are valid.
8. A triage model returns an invalid category or priority. Safe defaults are used and the ticket is not lost.
9. Triage misses an order ID that is present in the customer message. The valid message order ID takes precedence.
10. A message contains a safety word and a human-request phrase. Safety priority remains urgent.
11. A message contains a legal/public complaint phrase and a human-request phrase. The legal priority remains at least high.
12. A message contains a word that only partially resembles a handover phrase. It must not trigger a false match.
13. A customer submits a very long message containing personal data. Masking occurs before it is stored, displayed or logged, and length limits are respected.
14. Duplicate notes exceed the maximum internal-note length. The newest information is retained and masking labels remain intact.
15. A staff member attempts an invalid status transition. The system refuses it without changing the ticket.
16. A staff member attempts to approve a refund after the item has become ineligible. The system refuses payment and shows the reason.
17. A staff member rejects a refund and later reopens the ticket for another review. If the refund is subsequently approved, the customer sees the approval confirmation rather than the old rejection reply.
18. Two customers create tickets simultaneously. Each ticket receives a unique number and the correct owner.
19. Two eligible refunds are processed simultaneously. Refund numbers remain unique and item-line eligibility is checked safely.
20. The application restarts after a ticket or refund is created. All successful records remain available.
21. A database operation fails during ticket creation. The system does not return a successful ticket number for a record that was not saved.
22. A tool or help-center failure occurs. The customer receives an apology and an offer to create a ticket.
23. Logging fails after a ticket operation. The system handles the logging failure safely and does not report a false payment or ticket result.
24. A customer attempts to access a ticket using another customer's ticket number. No private ticket information is returned.

## 6. Not included

- Real payment gateway integration.
- SMS or WhatsApp notifications.
- A separate staff web dashboard.
- Staff account management or a full staff authentication system beyond the existing authorized staff terminal access.
- Automatic staff assignment.
- Real-time ticket notifications.
- Customer editing of ticket details after creation.
- Automatic refunds above Rs 1,000.
- Changing the refund eligibility rules R7–R13.
- Changing the Phase 1 ticket and refund rules unless explicitly required by this feature.
- Exposing internal notes or staff-only refund information to customers.

## 7. Questions and assumptions

The following points must be confirmed against the client brief or by the project lead. Until confirmed, the stated provisional behavior applies.

| # | Question or assumption | Provisional behavior |
|---|---|---|
| 1 | Should a tool/help-center failure create a ticket immediately or only after the customer accepts the offer? | Follow A11: apologize and offer a ticket; create it when accepted. |
| 2 | Should refund duplicate matching include the SKU? | Yes. Same customer + order + SKU is a duplicate. A different SKU gets a separate refund ticket. |
| 3 | Can an ordinary ticket be created without an order ID? | Yes. R15 makes the order ID optional. Refund tickets always require one. |
| 4 | Can a customer set ticket priority? | No. Customer-controlled priority is ignored. Only the handover defaults, validated internal triage and trusted staff/system inputs may determine priority. |
| 5 | What happens when duplicate internal notes exceed 500 characters? | Retain the newest information within the limit and safely remove older content. |
| 6 | Should staff events contain the ticket owner's customer ID? | Yes. Every customer-related event identifies the ticket owner, even when a staff member performs the action. |
| 7 | What happens to a rejection reply after a refund is approved on a later review? | Replace the old rejection reply with a masked approval confirmation. |
| 8 | Can triage failure prevent ticket creation? | No. The ticket must still be created using safe defaults. |
| 9 | Can triage expose refund SKU, amount or reason in a summary? | No. Refund-review summaries are always generic and customer-safe. |
| 10 | Should ticket and refund numbers be allocated separately? | Yes. `T-` and `RF-` use independent counters. |

## 8. Changelog

### v3 — Consistency and privacy corrections

- Changed refund duplicate matching to use customer ID, order ID and SKU.
- Different SKUs in the same order now receive separate refund tickets.
- Made authenticated session identity authoritative for every customer-originated ticket and refund.
- Clarified that ordinary ticket order IDs are optional, while refund ticket order IDs are required.
- Prevented refund SKU, amount and reason from appearing in customer-visible summaries.
- Applied the 500-character internal-note limit consistently, including safe truncation behavior.
- Clarified that customer-controlled priority cannot raise ticket priority.
- Clarified the precedence of order IDs extracted from the customer message over triage output.
- Required `needs_human = true` for human-request, safety and legal handovers.
- Clarified staff event customer IDs and duplicate-ticket logging.
- Defined the customer-visible response after a rejected refund is later approved.
- Removed implementation-specific database paths, filenames and test infrastructure from the specification.
- Kept unresolved client decisions in Section 7.
- Kept the specification status as `Draft`.

### v2 — Previous revision

- Added separate ticket and refund numbering.
- Added persistence, validation and privacy rules.
- Added handover detection and triage behavior.
- Added duplicate ticket handling.
- Added customer refund processing and staff review.
- Added customer ticket visibility and staff desk behavior.
- Added event logging and permission rules.

