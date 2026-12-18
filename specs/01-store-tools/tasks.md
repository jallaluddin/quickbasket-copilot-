# Tasks: Store tools and privacy

- Plan: specs/01-store-tools/plan.md

> Task 1 writes tests only. Tasks 2-7 implement the six existing groups. Tick [x] only when the Done when check passes.

- [x] 1 Write Feature 1 tests (R1-R18): Write one test for every acceptance criterion in specs/01-store-tools/spec.md into tests/test_store.py. Do not implement application code, and do not create copilot/store.py or copilot/safety.py. | Files: tests/test_store.py | Done when: all 79 criteria have exactly one named test and `uv run pytest tests/test_store.py -q` fails (red) because the copilot modules are not implemented yet.
- [x] 2 (R1, R5, R18): Store foundation: implement Store(data_dir="data", today=None), normalize_order_id and mask_pii. Tests: R1-a to R1-e, R5-a to R5-g, R18-a. | Files: copilot/store.py, copilot/safety.py | Done when: those 13 tests pass and a new Store has no tickets or refunds.
- [x] 3 (R2, R3, R4): Order lookup and privacy: implement get_order with product enrichment, line totals, masked phone and note masking. Tests: R2-a to R2-d, R3-a, R3-b, R4-a to R4-c. | Files: copilot/store.py | Done when: those 9 tests pass.
- [x] 4 (R6, R7, R8, R9, R12): Product search and refund basics: implement find_products and the shared refund check for delivered status, SKU, reason and amount. Tests: R6-a to R6-d, R7-a to R7-c, R8-a, R8-b, R9-a to R9-c, R12-a to R12-d. | Files: copilot/store.py | Done when: those 16 tests pass.
- [ ] 5 (R10, R11): Category and time rules: implement the category-reason matrix, the delivery-day window (fresh 1 day, others 7 days) and future-date refusal. Tests: R10-a to R10-k, R11-a to R11-f. | Files: copilot/store.py | Done when: those 17 tests pass.
- [ ] 6 (R13, R14): Refund recording: implement issue_refund with a full re-check, one refund per line, RF-0001 numbering and no save or number on refusal. Tests: R13-a, R13-b, R14-a to R14-e. | Files: copilot/store.py | Done when: those 7 tests pass.
- [ ] 7 Last (R15, R16, R17, R18): Tickets and isolation: implement create_ticket, list_tickets, category/priority normalization, T-0001 numbering, per-store isolation and returned copies. Tests: R15-a to R15-g, R16-a to R16-e, R17-a to R17-c, R18-b, R18-c. | Files: copilot/store.py, specs/01-store-tools/spec.md | Done when: those 17 tests pass, `uv run pytest` is green, all 79 acceptance criteria have a test, and the spec status is Done.
