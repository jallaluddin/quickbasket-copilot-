# Plan: Tickets, handover and staff desk (Feature 06)

- Spec: specs/06-tickets-handover-staff-desk/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

Build `copilot/tickets.py` with `TicketDesk`, `detect_handover`, `REASONS`, `STATUSES`, `MOVES`, `approve_refund_ticket` and `reject_refund_ticket` according to T1–T13. Write one test in `tests/test_tickets.py` for every acceptance criterion in the spec (106 tests) before implementation, using fakes and temporary SQLite files. Wire the desk into the customer assistant (`request_refund`, `create_ticket`, `check_my_tickets`), the staff terminal commands and the `/api/chat` handover path without changing existing Phase 1 behavior. Keep customer identity backed by the authenticated session and keep `tool_error` tickets created only after the customer accepts an offered handover.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| `copilot/tickets.py` | New | Ticket desk: `create`, `get`, `for_customer`, `open_tickets`, `set_status`, `reply`, `add_note`, handover detection, refund-ticket approve/reject, persistent SQLite records and separate ticket/refund numbering (T1–T13) |
| `tests/test_tickets.py` | New | Exactly one test per T1–T13 acceptance criterion, using fakes and temporary SQLite files |
| `copilot/cli.py` | Changed | Wire the staff commands `staff tickets`, `staff ticket T-0001`, `staff reply T-0001 "..."`, `staff status T-0001 resolved`, `staff approve T-0001` and `staff reject T-0001 "reason"` to `TicketDesk` (T11) |
| `copilot/api.py` | Changed | Wire handover detection, ticket creation and the customer handover response into `POST /api/chat` (T4, T9, T12) |
| `copilot/customer_agent.py` | Changed | Expose `request_refund`, `create_ticket` and `check_my_tickets` using the authenticated session customer ID and the desk (T4, T8, T10, T13) |

## 3. Data

Persistent SQLite database file selected by `DB_PATH`. Ticket records and refund records are separate logical records in that file; the same database file is shared by the ticket desk and the refund-capable store (T1, X3).

- Ticket record (ticket fields only): `ticket_id` (`T-0001`...), `customer_id`, `order_id` (optional for ordinary tickets; required for refund tickets), `category`, `priority`, `status`, `reason`, `summary`, `chat_summary`, `created_time`, `updated_time`, `staff_reply`, `internal_note`, `triage_language`, `needs_human`.
- Refund record (refund-specific fields only, linked to its refund ticket by `ticket_id`): `refund_id` (`RF-0001`... only once a refund is successfully paid; empty until then), `ticket_id`, `customer_id`, `order_id`, `sku`, `amount`, `refund_reason`, `line_refunded` (whether that item line has been refunded).

Example ticket record (no refund-specific fields):

```
ticket_id=T-0001, customer_id=C-121, order_id=QB-1021, category=refund, priority=high,
status=open, reason=refund_review, summary="Your refund request requires staff review.",
chat_summary="<masked>", created_time="2026-12-21T14:05:09", updated_time="2026-12-21T14:05:09",
staff_reply="", internal_note="", triage_language="english", needs_human=false
```

Example matching refund record (refund-specific fields):

```
refund_id="", ticket_id=T-0001, customer_id=C-121, order_id=QB-1021,
sku=G-205, amount=1140, refund_reason=changed_mind, line_refunded=false
```

Ticket numbers and refund numbers are allocated atomically from separate sequences, and a number is only consumed when its record is saved successfully (T1).

## 4. Functions

| Function | Input | Output | Rules |
|---|---|---|---|
| `detect_handover(text)` | message str | `"safety"`, `"legal"`, `"asked_for_human"` or `None`, checked in that order | T4, T5, R21, R22 |
| `TicketDesk(db_path=":memory:")` | SQLite database path str | desk backed by SQLite; reopen the same file to reload records and numbering | T1, T2, T3 |
| `desk.create(customer_id, reason, summary, category="other", priority=None, order_id=None, chat_summary="", refund=None)` | authenticated customer ID, reason, summary, optional category/priority/order/chat summary, `refund={"sku", "amount", "refund_reason"}` for refund tickets | `{"ok": True, "ticket_id", "status", "existing": bool}` or `{"ok": False, "error"}` | T2, T4, T6, T7, T8 |
| `desk.get(ticket_id)` | ticket_id | full T2 dictionary (including linked refund-ticket fields when present), or `None` | T2, T11 |
| `desk.for_customer(customer_id)` | authenticated customer_id | list of dictionaries containing only `ticket_id`, `status`, `summary`, `order_id`, `staff_reply` | T10, T13 |
| `desk.open_tickets()` | none | tickets whose status is not `resolved` or `closed` (`open`, `in_progress`, `waiting_on_customer`), urgent first, then oldest first within the same priority | T11 |
| `desk.set_status(ticket_id, status)` | ticket_id, status | `{"ok": True}` or `{"ok": False, "error"}` when T3 does not allow the change | T3, T11 |
| `desk.reply(ticket_id, text)` | ticket_id, reply text | masks and saves the staff reply, updates the updated time, and sets status to `waiting_on_customer` when that T3 transition is allowed; refuses without changes otherwise | T2, T3, T11 |
| `desk.add_note(ticket_id, text)` | ticket_id, note text | masks and appends to the internal note, capped at 500 characters with newest information retained and masking labels kept intact | T2, T7 |
| `approve_refund_ticket(desk, store, ticket_id)` | desk, refund store, ticket_id | rechecks all T8 refund rules through `store.issue_refund`; on success returns `{"ok": True, "refund_id", "amount"}` and resolves the ticket; otherwise `{"ok": False, "error"}` and nothing is paid or changed | T8, T11, T12 |
| `reject_refund_ticket(desk, ticket_id, reason)` | desk, ticket_id, non-empty rejection reason | masks and saves the reason as the staff reply and resolves the ticket; refuses an empty reason without changes | T2, T3, T11, T12 |

## 5. Screens

Not applicable — Feature 06 is the staff terminal desk and backend; web screens belong to Feature 7.

## 6. Test plan

Every acceptance criterion in the spec has exactly one test in `tests/test_tickets.py`.

| Test name | Checks criterion | Test file |
|---|---|---|
| test_T1_a | T1-a | tests/test_tickets.py |
| test_T1_b | T1-b | tests/test_tickets.py |
| test_T1_c | T1-c | tests/test_tickets.py |
| test_T1_d | T1-d | tests/test_tickets.py |
| test_T1_e | T1-e | tests/test_tickets.py |
| test_T1_f | T1-f | tests/test_tickets.py |
| test_T2_a | T2-a | tests/test_tickets.py |
| test_T2_b | T2-b | tests/test_tickets.py |
| test_T2_c | T2-c | tests/test_tickets.py |
| test_T2_d | T2-d | tests/test_tickets.py |
| test_T2_e | T2-e | tests/test_tickets.py |
| test_T2_f | T2-f | tests/test_tickets.py |
| test_T2_g | T2-g | tests/test_tickets.py |
| test_T2_h | T2-h | tests/test_tickets.py |
| test_T2_i | T2-i | tests/test_tickets.py |
| test_T2_j | T2-j | tests/test_tickets.py |
| test_T2_k | T2-k | tests/test_tickets.py |
| test_T3_a | T3-a | tests/test_tickets.py |
| test_T3_b | T3-b | tests/test_tickets.py |
| test_T3_c | T3-c | tests/test_tickets.py |
| test_T3_d | T3-d | tests/test_tickets.py |
| test_T3_e | T3-e | tests/test_tickets.py |
| test_T4_a | T4-a | tests/test_tickets.py |
| test_T4_b | T4-b | tests/test_tickets.py |
| test_T4_c | T4-c | tests/test_tickets.py |
| test_T4_d | T4-d | tests/test_tickets.py |
| test_T4_e | T4-e | tests/test_tickets.py |
| test_T4_f | T4-f | tests/test_tickets.py |
| test_T4_g | T4-g | tests/test_tickets.py |
| test_T5_a | T5-a | tests/test_tickets.py |
| test_T5_b | T5-b | tests/test_tickets.py |
| test_T5_c | T5-c | tests/test_tickets.py |
| test_T5_d | T5-d | tests/test_tickets.py |
| test_T5_e | T5-e | tests/test_tickets.py |
| test_T6_a | T6-a | tests/test_tickets.py |
| test_T6_b | T6-b | tests/test_tickets.py |
| test_T6_c | T6-c | tests/test_tickets.py |
| test_T6_d | T6-d | tests/test_tickets.py |
| test_T6_e | T6-e | tests/test_tickets.py |
| test_T6_f | T6-f | tests/test_tickets.py |
| test_T6_g | T6-g | tests/test_tickets.py |
| test_T6_h | T6-h | tests/test_tickets.py |
| test_T6_i | T6-i | tests/test_tickets.py |
| test_T6_j | T6-j | tests/test_tickets.py |
| test_T6_k | T6-k | tests/test_tickets.py |
| test_T7_a | T7-a | tests/test_tickets.py |
| test_T7_b | T7-b | tests/test_tickets.py |
| test_T7_c | T7-c | tests/test_tickets.py |
| test_T7_d | T7-d | tests/test_tickets.py |
| test_T7_e | T7-e | tests/test_tickets.py |
| test_T7_f | T7-f | tests/test_tickets.py |
| test_T7_g | T7-g | tests/test_tickets.py |
| test_T7_h | T7-h | tests/test_tickets.py |
| test_T7_i | T7-i | tests/test_tickets.py |
| test_T8_a | T8-a | tests/test_tickets.py |
| test_T8_b | T8-b | tests/test_tickets.py |
| test_T8_c | T8-c | tests/test_tickets.py |
| test_T8_d | T8-d | tests/test_tickets.py |
| test_T8_e | T8-e | tests/test_tickets.py |
| test_T8_f | T8-f | tests/test_tickets.py |
| test_T8_g | T8-g | tests/test_tickets.py |
| test_T8_h | T8-h | tests/test_tickets.py |
| test_T8_i | T8-i | tests/test_tickets.py |
| test_T8_j | T8-j | tests/test_tickets.py |
| test_T8_k | T8-k | tests/test_tickets.py |
| test_T8_l | T8-l | tests/test_tickets.py |
| test_T8_m | T8-m | tests/test_tickets.py |
| test_T8_n | T8-n | tests/test_tickets.py |
| test_T9_a | T9-a | tests/test_tickets.py |
| test_T9_b | T9-b | tests/test_tickets.py |
| test_T9_c | T9-c | tests/test_tickets.py |
| test_T9_d | T9-d | tests/test_tickets.py |
| test_T10_a | T10-a | tests/test_tickets.py |
| test_T10_b | T10-b | tests/test_tickets.py |
| test_T10_c | T10-c | tests/test_tickets.py |
| test_T10_d | T10-d | tests/test_tickets.py |
| test_T10_e | T10-e | tests/test_tickets.py |
| test_T10_f | T10-f | tests/test_tickets.py |
| test_T11_a | T11-a | tests/test_tickets.py |
| test_T11_b | T11-b | tests/test_tickets.py |
| test_T11_c | T11-c | tests/test_tickets.py |
| test_T11_d | T11-d | tests/test_tickets.py |
| test_T11_e | T11-e | tests/test_tickets.py |
| test_T11_f | T11-f | tests/test_tickets.py |
| test_T11_g | T11-g | tests/test_tickets.py |
| test_T11_h | T11-h | tests/test_tickets.py |
| test_T11_i | T11-i | tests/test_tickets.py |
| test_T11_j | T11-j | tests/test_tickets.py |
| test_T11_k | T11-k | tests/test_tickets.py |
| test_T11_l | T11-l | tests/test_tickets.py |
| test_T12_a | T12-a | tests/test_tickets.py |
| test_T12_b | T12-b | tests/test_tickets.py |
| test_T12_c | T12-c | tests/test_tickets.py |
| test_T12_d | T12-d | tests/test_tickets.py |
| test_T12_e | T12-e | tests/test_tickets.py |
| test_T12_f | T12-f | tests/test_tickets.py |
| test_T12_g | T12-g | tests/test_tickets.py |
| test_T12_h | T12-h | tests/test_tickets.py |
| test_T12_i | T12-i | tests/test_tickets.py |
| test_T12_j | T12-j | tests/test_tickets.py |
| test_T13_a | T13-a | tests/test_tickets.py |
| test_T13_b | T13-b | tests/test_tickets.py |
| test_T13_c | T13-c | tests/test_tickets.py |
| test_T13_d | T13-d | tests/test_tickets.py |
| test_T13_e | T13-e | tests/test_tickets.py |
| test_T13_f | T13-f | tests/test_tickets.py |

## 7. Risks

- Triage or handover detection could attach another customer's order or ticket; mitigated by session-backed customer/ticket identity and order/SKU validation (T2, T6, T8, T13).
- A refund duplicate could silently merge two different SKUs or overwrite original details; mitigated by customer + order + SKU matching and append-only masked notes (T7).
- `tool_error` could create a ticket before the customer accepts; mitigated by keeping the apology, offer and acceptance flow (T4, spec section 7).
- A staff reply could produce a disallowed status change; mitigated by applying the T3 transitions before setting `waiting_on_customer` (T3, T11).
- Logging failure could crash a conversation or logs could expose personal data; mitigated by safe logging and R5 masking (T12).
- Simultaneous operations could reuse numbers or leave partial records; mitigated by atomic separate ticket/refund sequences (T1).
- Customer-visible summaries could leak refund SKU, amount or reason; mitigated by generic refund summaries and the five-field customer view (T2, T10).
