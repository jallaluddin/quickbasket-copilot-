# Plan: Store tools and privacy

- Spec: specs/01-store-tools/spec.md

> A plan says HOW. It does not add new rules.

## 1. Approach

Build Feature 1 as plain Python, with no model or LangChain code. Load the provided orders and products once per Store instance, and keep tickets, refunds, refunded lines and counters on that instance. Normalize order IDs, SKUs, reasons and ticket values at the boundary, and use one shared refund-rule function for both check_refund and issue_refund so R14 can never drift from R7-R13. Write tests first for each rule group, using Store(today="2026-12-21"), then implement until that group is green. Build R5 before R2-R4 because note masking depends on mask_pii.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| copilot/store.py | new | normalize_order_id, Store, and the eight Store methods |
| copilot/safety.py | new | mask_pii (check_input belongs to Feature 3) |
| tests/test_store.py | new | the 79 acceptance tests in section 6 |
| specs/01-store-tools/plan.md | changed | this plan |
| specs/01-store-tools/tasks.md | changed | the task list |
| copilot/config.py | unchanged | store_today() already reads STORE_TODAY |
| data/orders.json, data/products.json | unchanged | read-only inputs |

## 3. Data

The Store reads the provided orders and products, and keeps its own records. Example shapes:

```
Order view from store.get_order("QB-1001"):
{"order_id": "QB-1001", "customer_name": "Ayesha Siddiqui",
 "phone": "0300-*****67", "area": "Gulshan-e-Iqbal", "note": "",
 "status": "delivered", "placed_on": "2026-12-19", "delivered_on": "2026-12-20",
 "items": [{"sku": "F-102", "name": "Fresh milk (1 litre)", "category": "fresh",
            "qty": 2, "price": 260, "line_total": 520}],
 "delivery_fee": 150, "total": 3020}

Store state:
{"tickets": [{"ticket_id": "T-0001", "summary": "Refund for damaged milk",
              "category": "refund", "priority": "normal", "order_id": "QB-1001"}],
 "refunds": [{"refund_id": "RF-0001", "order_id": "QB-1001", "sku": "F-102",
              "reason": "damaged", "amount": 520}],
 "refunded_lines": [["QB-1001", "F-102"]],
 "next_ticket": 2, "next_refund": 2}
```

`today` is parsed from the constructor argument, or from `store_today()` when it is None. A new Store has no tickets and no refunds.

## 4. Functions

| Function | Input | Output | Rules |
|---|---|---|---|
| `normalize_order_id(text)` | text | `"QB-1001"` or `None` | R1 |
| `Store(data_dir="data", today=None)` | data folder; date text or None | a store with its own tickets and refunds | R11, R18 |
| `store.get_order(order_id)` | order ID in any form | order dict or `None` | R1-R4 |
| `store.find_products(query)` | text | list of at most 5 product dicts | R6 |
| `store.check_refund(order_id, sku, reason)` | order, SKU, reason | `{"eligible": bool, "amount": int, "message": str}` | R7-R13 |
| `store.issue_refund(order_id, sku, reason)` | order, SKU, reason | `{"ok": True, "refund_id": "RF-0001", "amount": int}` or `{"ok": False, "error": str}` | R7-R14 |
| `store.create_ticket(summary, category, priority, order_id=None)` | ticket fields | `{"ok": True, "ticket_id": "T-0001"}` or `{"ok": False, "error": str}` | R15-R17 |
| `store.list_tickets()` | none | list of ticket dicts | R17, R18 |
| `store.list_refunds()` | none | list of refund dicts | R14, R18 |
| `mask_pii(text)` | text | text with `[PHONE]`, `[CNIC]`, `[EMAIL]`, `[CARD]` | R5 |
| `store_today()` | none | `STORE_TODAY` as text | R11 |

`check_input(text)` is in the same contract file but belongs to Feature 3 (G1-G2); this plan does not implement it.

## 5. Screens

None. Feature 1 has no terminal or browser screen. Staff will see these results through the Feature 2 tools and chat, and logs are Feature 2.

## 6. Test plan

Every acceptance criterion has its own test. All Feature 1 tests live in `tests/test_store.py`; guardrail-specific tests join `tests/test_guardrails.py` in Feature 3.

| Test name | Checks criterion | Test file |
|---|---|---|
| test_R1a_lowercase_without_separator | R1-a | tests/test_store.py |
| test_R1b_space_separator | R1-b | tests/test_store.py |
| test_R1c_hash_prefix | R1-c | tests/test_store.py |
| test_R1d_surrounding_spaces | R1-d | tests/test_store.py |
| test_R1e_invalid_forms_rejected | R1-e | tests/test_store.py |
| test_R2a_order_fields_for_QB_1001 | R2-a | tests/test_store.py |
| test_R2b_item_lines_enriched_and_totalled | R2-b | tests/test_store.py |
| test_R2c_unknown_order_returns_none | R2-c | tests/test_store.py |
| test_R2d_undelivered_order_shape | R2-d | tests/test_store.py |
| test_R3a_phone_masked_QB_1001 | R3-a | tests/test_store.py |
| test_R3b_phone_masked_QB_1002 | R3-b | tests/test_store.py |
| test_R4a_note_phone_masked | R4-a | tests/test_store.py |
| test_R4b_note_email_masked | R4-b | tests/test_store.py |
| test_R4c_injection_note_is_data | R4-c | tests/test_store.py |
| test_R5a_phone_shapes | R5-a | tests/test_store.py |
| test_R5b_cnic | R5-b | tests/test_store.py |
| test_R5c_email | R5-c | tests/test_store.py |
| test_R5d_card_grouped | R5-d | tests/test_store.py |
| test_R5e_card_masked_before_phone | R5-e | tests/test_store.py |
| test_R5f_other_text_unchanged | R5-f | tests/test_store.py |
| test_R5g_multiple_pii | R5-g | tests/test_store.py |
| test_R6a_search_by_name | R6-a | tests/test_store.py |
| test_R6b_search_capped_at_five | R6-b | tests/test_store.py |
| test_R6c_empty_search | R6-c | tests/test_store.py |
| test_R6d_search_out_of_stock | R6-d | tests/test_store.py |
| test_R7a_out_for_delivery_refused | R7-a | tests/test_store.py |
| test_R7b_cancelled_refused | R7-b | tests/test_store.py |
| test_R7c_delivered_eligible | R7-c | tests/test_store.py |
| test_R8a_sku_case_and_spaces | R8-a | tests/test_store.py |
| test_R8b_sku_not_in_order | R8-b | tests/test_store.py |
| test_R9a_reason_wrong_item_spaces | R9-a | tests/test_store.py |
| test_R9b_reason_wrong_item_dash | R9-b | tests/test_store.py |
| test_R9c_unknown_reason_refused | R9-c | tests/test_store.py |
| test_R10a_electronics_damaged_day_7 | R10-a | tests/test_store.py |
| test_R10b_fresh_expired | R10-b | tests/test_store.py |
| test_R10c_grocery_expired | R10-c | tests/test_store.py |
| test_R10d_electronics_expired_refused | R10-d | tests/test_store.py |
| test_R10e_electronics_not_working | R10-e | tests/test_store.py |
| test_R10f_household_not_working_refused | R10-f | tests/test_store.py |
| test_R10g_grocery_changed_mind | R10-g | tests/test_store.py |
| test_R10h_household_changed_mind | R10-h | tests/test_store.py |
| test_R10i_fresh_changed_mind_refused | R10-i | tests/test_store.py |
| test_R10j_electronics_changed_mind_refused | R10-j | tests/test_store.py |
| test_R10k_grocery_not_working_refused | R10-k | tests/test_store.py |
| test_R11a_day_0_allowed | R11-a | tests/test_store.py |
| test_R11b_fresh_day_1_allowed | R11-b | tests/test_store.py |
| test_R11c_fresh_day_2_too_late | R11-c | tests/test_store.py |
| test_R11d_day_7_allowed | R11-d | tests/test_store.py |
| test_R11e_day_8_too_late | R11-e | tests/test_store.py |
| test_R11f_future_delivery_refused | R11-f | tests/test_store.py |
| test_R12a_amount_first_line | R12-a | tests/test_store.py |
| test_R12b_amount_multi_quantity | R12-b | tests/test_store.py |
| test_R12c_delivery_fee_excluded | R12-c | tests/test_store.py |
| test_R12d_amount_electronics_day_7 | R12-d | tests/test_store.py |
| test_R13a_second_refund_same_line_refused | R13-a | tests/test_store.py |
| test_R13b_other_line_still_eligible | R13-b | tests/test_store.py |
| test_R14a_issue_refund_rechecks_rules | R14-a | tests/test_store.py |
| test_R14b_refund_ids_sequential | R14-b | tests/test_store.py |
| test_R14c_refused_does_not_consume_number | R14-c | tests/test_store.py |
| test_R14d_issue_refund_duplicate_without_check | R14-d | tests/test_store.py |
| test_R14e_refused_refund_not_saved | R14-e | tests/test_store.py |
| test_R15a_create_ticket_valid | R15-a | tests/test_store.py |
| test_R15b_summary_200_accepted | R15-b | tests/test_store.py |
| test_R15c_summary_201_refused | R15-c | tests/test_store.py |
| test_R15d_empty_or_whitespace_summary_refused | R15-d | tests/test_store.py |
| test_R15e_ticket_unknown_order_refused | R15-e | tests/test_store.py |
| test_R15f_ticket_without_order | R15-f | tests/test_store.py |
| test_R15g_ticket_order_id_canonical | R15-g | tests/test_store.py |
| test_R16a_valid_category_priority | R16-a | tests/test_store.py |
| test_R16b_invalid_category | R16-b | tests/test_store.py |
| test_R16c_invalid_priority | R16-c | tests/test_store.py |
| test_R16d_all_category_priority_values | R16-d | tests/test_store.py |
| test_R16e_category_priority_case_insensitive | R16-e | tests/test_store.py |
| test_R17a_ticket_ids_sequential | R17-a | tests/test_store.py |
| test_R17b_refused_ticket_does_not_consume_number | R17-b | tests/test_store.py |
| test_R17c_refused_ticket_not_saved | R17-c | tests/test_store.py |
| test_R18a_new_store_empty | R18-a | tests/test_store.py |
| test_R18b_refund_counters_independent | R18-b | tests/test_store.py |
| test_R18c_ticket_counters_independent | R18-c | tests/test_store.py |

## 7. Risks

- Off-by-one on the day limits: test day 0, day 1, day 2, day 7 and day 8 explicitly.
- Masking overlap: a 16-digit card can contain a phone-like prefix, so card matching must happen before phone matching (R5-e).
- PII leakage: a full phone must never appear in an order view, and note text must always pass through mask_pii (R3, R4).
- Rule drift: check_refund and issue_refund must share one rule function; test issuing directly without a prior check (R14-d).
- Number reuse: refused refunds and tickets must not consume IDs; test refusal followed by success (R14-e, R17-c).
- Shared state: two Store instances must not share lists or counters; test both directions (R18-b, R18-c).
- Case and whitespace: normalize order IDs, SKUs, reasons and ticket values at one boundary, and test each variant.
- Contract shape: return exactly the keys and int money values in TECH-REQUIREMENTS section 4; hidden tests use those names.
- Data safety: never write to data/; the provided files are read-only inputs.
- Prompt injection: the QB-1021 note is data; test that it cannot change a refund decision (R4-c).
