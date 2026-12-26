# Tasks: Customer web chat (W1–W8)

- Plan: `specs/07-web-chat/plan.md`

> Each task should take 30 minutes or less. Write tests before code. Tick `[x]` only when the check passes. Automated API tests, static frontend contract checks, and manual browser verification are separate forms of verification.

- [ ] **1 (RED, 25 min; rules W1.1–W1.6, W7.4–W7.5, W8.1–W8.3; AC W1-a–W1-g, W7-d–W7-f, W8-a–W8-c):** Create `tests/test_web_chat.py` with 13 automated API and static frontend contract tests. Use `TestClient(create_app(...))` and verified existing fakes/helpers. Test login success, incorrect digits, unknown customer, protected endpoints, customer isolation, logout token invalidation, and distinct tokens. Add static contract checks for the login form, error area, logout control, required frontend files, memory-only token handling, relative API paths, protected-request authorization, and absence of secrets/external model or vector-service URLs. Static checks must only verify source contracts; do not claim they prove browser behavior. Do not implement production files.

  **Files:** `tests/test_web_chat.py`

  **Done when:** All 13 tests exist and map to the listed acceptance criteria. `uv run pytest tests/test_web_chat.py -q` produces expected RED failures caused by missing Feature 07 files/routes/contracts, without collection, import, or setup errors. No existing test is changed.

- [ ] **2 (GREEN, 30 min; rules W1.1–W1.6, W7.4–W7.5, W8.1–W8.3; AC W1-a–W1-g, W7-d–W7-f, W8-a–W8-c):** Implement static hosting and login/logout/security baseline. In `copilot/api.py`, add `GET /` serving `web/chat.html` and mount `StaticFiles` at `/web` using a repository-relative directory. Preserve existing API routes, authentication, sessions, logging, CORS, and `create_app` signature. Create `web/chat.html`, `web/chat.css`, and `web/chat.js`. Implement login validation, successful login, identical invalid-login messages, memory-only token handling, protected API requests, logout, and clearing frontend session state. Use `textContent` for untrusted text. Do not introduce new dependencies or Feature 08 guardrails.

  **Files:** `copilot/api.py`, `web/chat.html`, `web/chat.js`, `web/chat.css`

  **Done when:** All Task 1 tests pass. `GET /`, `/web/chat.js`, and `/web/chat.css` return 200 through `TestClient`. Existing tests remain green. Run the full suite once after this implementation phase, not repeatedly during every small change.

- [ ] **3 (RED, 30 min; rules W2.1–W2.10, W3.1–W3.4; AC W2-a–W2-k, W3-a–W3-d):** Add 15 automated API and static frontend contract tests for chat and sources. Use `TestClient`, scripted `FakeChatModel`, `FakeTicketDesk`, and verified search fakes. Test chat request/response contracts, bearer authentication, customer isolation, same-chat-ID cross-customer memory isolation, empty-message backend handling where applicable, current-message-only sources, and source data returned by the backend. Add static checks for the conversation area, message input, Send button, typing indicator element, error area, source-rendering code, busy-state handling, and safe text rendering. Do not claim static checks prove that the typing indicator or Send button behaves correctly at runtime. Do not implement production files.

  **Files:** `tests/test_web_chat.py`

  **Done when:** All 15 tests exist and map to W2-a–W2-k and W3-a–W3-d. `uv run pytest tests/test_web_chat.py -q -k "W2 or W3"` produces expected RED failures because required chat/source frontend contracts are missing, without collection/import/setup errors. No existing test is changed.

- [ ] **4 (GREEN, 30 min; rules W2.1–W2.10, W3.1–W3.4; AC W2-a–W2-k, W3-a–W3-d):** Implement the chat interface, message handling, typing state, errors, and sources. Add the conversation area, message input, Send button, typing indicator, and error area. Implement message validation, busy-state protection, disabled Send while working, typing visibility, backend chat requests containing only `{chat_id, message}`, and friendly error handling. Render assistant replies and sources with `textContent`. Display sources only below the answer that returned them. Do not carry sources or ticket details between messages. Keep existing login/logout functionality intact.

  **Files:** `web/chat.html`, `web/chat.js`, `web/chat.css`

  **Done when:** All 15 Task 3 tests pass. Static/API contracts pass, existing tests remain green, and the implementation is ready for the browser checks in Task 9.

- [ ] **5 (RED, 30 min; rules W4.1–W4.4, W5.1–W5.6, W6.1–W6.3; AC W4-a–W4-d, W5-a–W5-e, W6-a–W6-c):** Add 12 automated API and static frontend contract tests for tickets, My tickets, and human handover. Use `TestClient`, verified `FakeChatModel`, `FakeTicketDesk`, and `TicketDesk` with an in-memory database where appropriate. Test ticket response data, current-message-only ticket behavior, ticket status, public ticket fields, customer ownership, staff replies, handover reason, backend-controlled customer identity, and open-ticket reuse. Add static checks for ticket display, My tickets controls, Talk to a person control, permitted public ticket fields, and safe text rendering. API tests verify backend behavior; static checks verify source contracts only. Do not claim they prove the UI renders correctly. Do not implement production files.

  **Files:** `tests/test_web_chat.py`

  **Done when:** All 12 tests exist and map to W4-a–W4-d, W5-a–W5-e, and W6-a–W6-c. `uv run pytest tests/test_web_chat.py -q -k "W4 or W5 or W6"` produces expected RED failures caused by missing Feature 07 frontend contracts, without collection/import/setup errors. No existing test is changed.

- [ ] **6 (GREEN, 30 min; rules W4.1–W4.4, W5.1–W5.6, W6.1–W6.3; AC W4-a–W4-d, W5-a–W5-e, W6-a–W6-c):** Implement ticket display, My tickets, and human handover. Render ticket number and status beside the response that returned the ticket. Do not carry ticket information into later responses. Preserve the backend ticket reply text and status. Implement Talk to a person through the existing chat endpoint using `{chat_id, message}` only. Implement My tickets using `GET /api/tickets` with the bearer token. Display only `ticket_id`, `status`, `summary`, optional `order_id`, and `staff_reply`. Display `No staff reply yet` when appropriate. Use `textContent`; never expose internal notes or private refund fields.

  **Files:** `web/chat.html`, `web/chat.js`, `web/chat.css`

  **Done when:** All 12 Task 5 tests pass. Ticket API contracts, ownership, privacy, handover, and reuse checks pass. Existing tests remain green. Browser rendering and interaction are reserved for Task 9.

- [ ] **7 (RED, 20 min; rules W7.1–W7.3, W8.4–W8.5; AC W7-a–W7-c, W8-d–W8-e):** Add five automated API and static frontend contract tests for New chat and mobile responsiveness. Test backend conversation isolation using a fresh chat ID and `FakeChatModel.received_messages`. Add static checks for the New chat control and handler contract, viewport metadata, responsive media queries, flexible layout, text wrapping, touch-target CSS of at least 44 px, and readable font sizes. Do not claim static CSS checks prove that the actual phone layout has no overflow. Do not implement production files.

  **Files:** `tests/test_web_chat.py`

  **Done when:** All five tests exist and map to W7-a–W7-c and W8-d–W8-e. `uv run pytest tests/test_web_chat.py -q -k "W7 or W8"` produces expected RED failures caused by missing New chat and responsive frontend contracts, without collection/import/setup errors. No existing test is changed.

- [ ] **8 (GREEN, 30 min; rules W7.1–W7.3, W8.4–W8.5; AC W7-a–W7-c, W8-d–W8-e):** Implement New chat and responsive mobile layout. Add a New chat button and handler that clears messages, input, errors, typing state, sources, and ticket displays; generates a fresh unique chat ID; keeps the authenticated session active; and focuses the message input. Complete responsive CSS for phone screens, including flexible sizing, wrapping, scrollable conversation, responsive tickets, minimum 44 px touch targets, readable font sizes, and a 375 px media query. Preserve all security requirements.

  **Files:** `web/chat.html`, `web/chat.js`, `web/chat.css`

  **Done when:** All five Task 7 tests pass. Static contracts and backend conversation-isolation tests pass. Existing tests remain green. Actual mobile layout verification is reserved for Task 9.

- [ ] **9 (FINAL, 30 min; rules W1.1–W8.5; AC W1-a–W8-e):** Perform final integration, full-suite testing, and real-browser verification. Run `uv run pytest -q` and confirm the complete offline test suite passes. Start the backend using the project's actual supported startup command and open `http://localhost:8000/`.

  **Manual browser verification:**

  1. Log in with valid customer credentials.
  2. Verify incorrect digits and unknown customer produce the same failure message.
  3. Send a message and confirm it appears in the conversation.
  4. Observe Send disabling and the typing indicator appearing while the assistant works.
  5. Confirm typing disappears after success and failure.
  6. Verify friendly error handling and empty-message validation.
  7. Ask a help-centre question and verify sources appear under the correct answer.
  8. Ask an order-status question and verify no sources section appears when none are returned.
  9. Send another message and verify previous sources/tickets are not carried forward.
  10. Trigger a ticket response and verify its number and status.
  11. Use Talk to a person and verify the ticket response and repeat-handover behavior.
  12. Open My tickets and verify ticket ownership, public fields, and staff replies.
  13. Start New chat and verify the previous conversation is cleared and memory is fresh.
  14. Log out and verify chat/tickets are hidden and the old token is rejected.
  15. At 375 px width, verify the chat, message input, Send button, ticket display, and My tickets remain usable without horizontal scrolling.
  16. Inspect DevTools Network, Storage, and Console for secrets, token exposure, browser storage, and external model/vector requests.

  **Final checks:** Verify no generated database/log files, `.env` changes, secrets, or unrelated files are included. Confirm no existing tests were weakened.

  **Files:** `specs/07-web-chat/tasks.md` (verification record only)

  **Done when:** The full test suite passes, every manual browser check passes, the mobile layout is usable, and no secret or external-service exposure is found. Keep the spec status Draft until review and merge; mark it Done only after merge.