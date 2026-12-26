# Plan: Customer web chat (W1–W8)

- Spec: `specs/07-web-chat/spec.md`

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

Deliver Feature 07 as plain HTML, CSS, and JavaScript in `web/`, served by the existing FastAPI backend in `copilot/api.py`.

- `GET /` serves `web/chat.html`.
- `/web` serves `web/chat.js` and `web/chat.css`.
- The browser communicates only with the existing backend `/api/*` endpoints.
- The browser never calls Gemini, Pinecone, or another external service directly.
- No separate frontend build, framework, or new dependency is introduced.

### Existing backend functionality

Reuse the existing project functionality:

| Existing component | Responsibility |
|---|---|
| `create_app(...)` | FastAPI application, API routes, sessions, authentication |
| `check_login(...)` | Validates customer ID and last four phone digits |
| `load_customers()` | Loads customer records |
| `chat_once(...)` | Processes an authenticated customer's chat message |
| `detect_handover(...)` | Detects when a customer requests human assistance |
| `TicketDesk.create(...)` | Creates or reuses an open ticket |
| `TicketDesk.for_customer(...)` | Returns tickets belonging to a customer |
| `_public_ticket()` | Produces the public ticket representation |
| `_PUBLIC_TICKET_FIELDS` | Defines the permitted public ticket fields |

Before implementation, confirm the existing signatures and response contracts in the actual source code. Do not change existing backend behavior unnecessarily.

### Implementation decisions

- Add static hosting inside the existing `create_app(...)`.
- Resolve the `web/` directory relative to the project location, not the current working directory.
- Keep existing API routes, bearer authentication, session behavior, logging, and dependency injection unchanged.
- Store the browser's authentication token only in JavaScript closure memory.
- Do not use `localStorage`, `sessionStorage`, cookies, DOM text, or console output to store or expose the token.
- Clear browser session state on logout and page refresh.
- Use a fresh chat ID for each new conversation.
- Use the existing backend customer identity from the authenticated session. Never trust a customer ID supplied in a chat request.
- Render customer messages, assistant responses, sources, and ticket information using `textContent`, not unsafe HTML insertion.
- Display sources and ticket information only for the response that returned them.
- Use relative `/api/` requests and same-origin communication.
- Do not introduce new Python or JavaScript dependencies.

### Task order and dependencies

| Task | Phase | Scope |
|---|---|---|
| 1 | RED | Login, authentication, logout, and security contract tests |
| 2 | GREEN | Static hosting, login, logout, and security implementation |
| 3 | RED | Chat interface, message handling, typing, errors, and sources tests |
| 4 | GREEN | Chat interface, message handling, typing, errors, and sources implementation |
| 5 | RED | Ticket display, My tickets, and human handover tests |
| 6 | GREEN | Ticket display, My tickets, and human handover implementation |
| 7 | RED | New chat and responsive layout tests |
| 8 | GREEN | New chat and responsive layout implementation |
| 9 | FINAL | Integration, full test suite, and real-browser/mobile verification |

Each task must take no more than 30 minutes. If a task cannot reasonably fit, split it while keeping the total number of tasks at nine or fewer.

## 2. Files

| File | Change | Responsibility |
|---|---|---|
| `copilot/api.py` | Changed | Add static hosting for the web interface without changing existing API contracts |
| `web/chat.html` | New | Login, chat, and My tickets screens |
| `web/chat.css` | New | Responsive layout and accessible styling |
| `web/chat.js` | New | Login, logout, chat, sources, tickets, handover, and New chat behavior |
| `tests/test_web_chat.py` | New | Offline API tests and static frontend contract checks |
| `specs/07-web-chat/plan.md` | Existing | Implementation plan |
| `specs/07-web-chat/tasks.md` | Existing | Nine-task implementation checklist |

Do not modify unrelated files.

Do not modify existing customer-agent, ticket, store, configuration, safety, logging, data, or environment files unless actual implementation evidence proves a change is necessary and the spec permits it.

## 3. Data and API contracts

No new backend data store is required.

Existing ticket data continues to use `TicketDesk` and its existing SQLite storage.

The browser keeps temporary state inside the `web/chat.js` closure:

- `token`
- `customerId`
- `name`
- `chatId`
- `busy`
- `messages`
- `tickets`

The token and customer session information exist only in memory. They must not be persisted in browser storage or exposed in the rendered page.

### Existing API contracts

Use the actual contracts verified in `copilot/api.py`.

| Endpoint | Purpose | Authentication |
|---|---|---|
| `POST /api/login` | Authenticate customer | No |
| `POST /api/logout` | End customer session | Bearer token |
| `POST /api/chat` | Send a customer message | Bearer token |
| `GET /api/tickets` | Retrieve authenticated customer's tickets | Bearer token |
| `GET /api/health` | Backend health check | Existing contract |

Expected request and response shapes must be confirmed against the actual implementation before writing tests. Do not change API contracts simply to make frontend tests pass.

Important requirements:

- Chat requests contain only `chat_id` and `message`.
- Customer identity comes from the authenticated backend session.
- Ticket retrieval is scoped to the authenticated customer.
- The public ticket response contains only the five permitted fields:
  - `ticket_id`
  - `status`
  - `summary`
  - `order_id`
  - `staff_reply`
- A chat response without sources must not display a sources section.
- A chat response without a ticket must not display ticket information.
- A later message must not inherit sources or ticket details from an earlier response.

## 4. Functions

### Existing backend functions to reuse

| Function | Responsibility |
|---|---|
| `create_app(...)` | Serves the API and new frontend assets |
| `check_login(...)` | Validates customer login |
| `load_customers()` | Provides customer records |
| `chat_once(...)` | Processes a customer message using the existing customer/chat context |
| `detect_handover(text)` | Determines whether a customer needs human assistance |
| `TicketDesk.create(...)` | Creates or reuses an open ticket |
| `TicketDesk.for_customer(customer_id)` | Returns the customer's tickets |

Verify actual function signatures and return values before implementation. Do not invent new backend functions when existing functionality is sufficient.

### New frontend responsibilities

Implement these responsibilities inside the `web/chat.js` closure. Internal function names may follow the existing project conventions.

| Responsibility | Expected behavior | Rules |
|---|---|---|
| API requests | Use relative backend paths and attach bearer token to protected requests | W1, W2, W5, W7, W8 |
| Login | Validate fields, authenticate, and keep token in memory | W1 |
| Logout | End backend session and clear browser state | W1, W7 |
| Screen navigation | Show login, chat, or tickets view as appropriate | W1, W5, W7 |
| Busy state | Disable Send and display typing indicator while waiting | W2 |
| Message sending | Send message and display assistant response | W2 |
| Source rendering | Show sources below the response that returned them | W3 |
| Ticket rendering | Show ticket number and status for the relevant response | W4 |
| My tickets | Display only the authenticated customer's permitted ticket fields | W5 |
| Human handover | Send the handover request through the existing chat flow | W6 |
| New chat | Clear the current conversation and use a fresh chat ID | W7 |
| Responsive behavior | Keep the interface usable on phone screens | W8 |

Do not assume that a static source-code check proves any of these interactive behaviors work. Actual browser behavior must be verified in Task 9.

## 5. Screens

### Login screen

Must contain:

- Customer ID input.
- Last four phone digits input.
- Login button.
- Clear validation and error message area.

Expected behavior:

- Empty fields are rejected.
- Invalid login displays the same failure message for incorrect digits and unknown customers.
- Successful login opens the chat screen.
- Authentication token is never displayed.

### Chat screen

Must contain:

- Conversation area.
- Message input.
- Send button.
- Typing indicator.
- Error/validation message area.
- Talk to a person button.
- My tickets button.
- New chat button.
- Log out button.

Expected behavior:

- Customer message appears in the conversation.
- Send becomes disabled while the assistant is working.
- Typing indicator appears while waiting.
- Typing indicator disappears after success or failure.
- Assistant response appears in the conversation.
- Sources appear under the correct answer when returned.
- Ticket number and status appear when returned.
- Previous sources and tickets are not carried into later messages.

### My tickets screen

Must display only the authenticated customer's tickets.

Each ticket may show:

- Ticket number.
- Status.
- Summary.
- Order ID, when present.
- Staff reply, when present.

If there is no staff reply, display a suitable message such as `No staff reply yet`.

Do not expose internal notes or private refund fields.

### Human handover

The Talk to a person action must use the existing chat flow.

- The frontend sends a handover request as a chat message.
- The backend determines the handover reason.
- The backend determines customer identity.
- The backend creates or reuses the appropriate ticket.
- The frontend displays the returned response and ticket details.

Do not let the browser choose the ticket owner, handover reason, or priority.

### New chat

- Clear the visible conversation.
- Clear the message input.
- Clear errors and typing state.
- Clear previous sources and ticket display.
- Generate a fresh chat ID.
- Keep the authenticated customer session active.

### Logout

- Call the existing logout endpoint.
- Clear the browser's in-memory session information.
- Clear visible chat and ticket information.
- Return to the login screen.
- Ensure the old token is rejected by protected backend endpoints.

### Mobile layout

The interface must remain usable at a 375 px viewport width.

- No horizontal page scrolling.
- Conversation and ticket text must wrap.
- Message input and Send button must remain usable.
- Buttons must have suitable touch targets.
- Text and input fields must remain readable.
- Chat and My tickets screens must adapt to smaller screens.

## 6. Test plan

Automated testing and manual browser verification are separate responsibilities.

### A. Automated backend/API tests

Use the existing FastAPI `TestClient` and project fakes where appropriate.

Automated tests should verify:

- Login success and failure.
- Authentication and token invalidation.
- Customer isolation.
- Chat request and response contracts.
- Sources and ticket response data.
- Ticket privacy and ownership.
- Handover behavior and ticket reuse.
- New chat backend memory isolation.
- Static hosting routes.

Use existing test fixtures, fake classes, and constructors after verifying their actual definitions. Do not invent fixtures or assume constructor signatures.

Use temporary databases, temporary log files, and offline fake models. Do not call Gemini, Pinecone, or external network services.

### B. Automated frontend contract checks

Use Python standard-library HTML, JavaScript, and CSS inspection where useful.

These checks can verify:

- Required HTML elements and labels exist.
- Required buttons and screen containers exist.
- JavaScript contains the expected API paths and request contracts.
- Token handling does not use browser storage.
- Static assets do not contain secrets or external model/vector URLs.
- Untrusted text is rendered using safe DOM APIs.
- Responsive CSS contains the required media queries and layout rules.
- CSS defines the required touch-target and readable-font-size properties.

**Limitation:** Static checks do not execute JavaScript in a browser. They cannot prove that buttons work, that the typing indicator changes at the correct time, that messages render correctly, or that the layout actually fits a phone screen.

Do not describe static contract checks as proof of working interactive behavior.

### C. Manual browser verification

Task 9 must verify actual runtime behavior in a real browser.

The manual checks must include:

1. Login with valid customer credentials.
2. Login with incorrect digits and an unknown customer; confirm identical failure messages.
3. Confirm the chat screen opens after successful login.
4. Send a message and confirm it appears in the conversation.
5. Observe Send becoming disabled while the assistant is working.
6. Observe the typing indicator appearing while the assistant is working.
7. Confirm typing disappears after the assistant responds.
8. Trigger an error and confirm a clear message appears and Send becomes usable again.
9. Send an empty or whitespace-only message and confirm no request is made.
10. Ask a help-centre question and confirm sources appear under the correct answer.
11. Ask an order-status question and confirm no sources section appears when none are returned.
12. Send another message and confirm earlier sources and ticket details are not carried forward.
13. Trigger a ticket response and confirm the ticket number and status appear beside the correct response.
14. Use Talk to a person and confirm the returned ticket information appears.
15. Repeat the same handover request and confirm the existing open ticket is reused where applicable.
16. Open My tickets and confirm only the authenticated customer's tickets appear.
17. Confirm ticket number, status, summary, order ID, and staff reply display correctly.
18. Confirm internal notes and private refund fields are not displayed.
19. Start a New chat and confirm the old messages disappear.
20. Send a message in the new chat and confirm the previous conversation is not continued.
21. Log out and confirm the login screen appears and chat/tickets are hidden.
22. Confirm the old token cannot access protected endpoints.
23. Open the interface at 375 px width and verify all controls remain usable.
24. Confirm there is no horizontal page scrolling.
25. Confirm long messages and ticket information wrap correctly.
26. Confirm buttons are easy to tap and text remains readable.
27. Inspect browser DevTools Network, Storage, and Console for secrets, token exposure, browser storage, or external service calls.

### D. Acceptance criterion coverage

All 45 acceptance criteria must be accounted for. Their verification method must be identified honestly.

| Criteria | Coverage | Verification |
|---|---|---|
| W1-a–W1-g | Login, authentication, session, and logout | Automated API tests, frontend contract checks, and browser checks |
| W2-a–W2-k | Chat screen, messages, typing, errors, and isolation | Automated API/contract checks and interactive browser checks |
| W3-a–W3-d | Source display and current-message source handling | Automated response/contract checks and browser checks |
| W4-a–W4-d | Ticket number, status, and response-specific ticket display | Automated API/contract checks and browser checks |
| W5-a–W5-e | My tickets, customer ownership, and ticket privacy | Automated API tests, frontend contract checks, and browser checks |
| W6-a–W6-c | Human handover, backend-controlled identity, and ticket reuse | Automated API tests and browser checks |
| W7-a–W7-f | New chat, logout, and session clearing | Automated API/contract checks and browser checks |
| W8-a–W8-c | Secrets, token handling, and backend-only requests | Static checks, API checks, and DevTools inspection |
| W8-d–W8-e | Mobile responsiveness, touch targets, and readable text | CSS contract checks and actual 375 px browser verification |

The test names and individual test-to-criterion mapping belong in the task/test implementation. Do not claim an acceptance criterion is fully verified merely because a matching test name exists.

## 7. Risks

| Risk | Mitigation |
|---|---|
| Static hosting breaks API routes | Use a repository-relative asset path and test `/`, `/web/chat.js`, `/web/chat.css`, and existing API routes |
| Browser exposes credentials | Keep credentials on the backend and inspect static assets and browser DevTools |
| Token is exposed or persisted | Keep token in closure memory only; clear it on logout and refresh |
| Customer data crosses sessions | Use backend bearer-token identity and customer-scoped data access |
| Old sources or tickets appear on new answers | Store sources and tickets per response, not as shared previous-message state |
| Private ticket fields are exposed | Render only the five permitted public ticket fields |
| Duplicate handover tickets | Reuse the existing backend handover and ticket logic |
| New chat retains old memory | Generate a fresh chat ID and verify backend conversation isolation |
| Mobile layout overflows | Use responsive layout, wrapping, flexible sizing, and real 375 px browser testing |
| Untrusted text causes injection | Use `textContent` for untrusted text and never insert raw model/customer HTML |
| Static tests give false confidence | Require real-browser interaction checks before declaring the feature complete |
| Scope expands into Feature 08 | Keep rate limiting, login lockout, and refund tool-call limits out of Feature 07 |

### Scope boundary

Feature 07 does not implement Feature 08 guardrails, including:

- G15 rate limiting.
- G16 login lockout.
- G17 refund tool-call cap.

Do not map these requirements to mobile responsiveness or other W8 criteria.

## 8. Completion criteria

Feature 07 is ready for review when:

- All nine tasks are completed.
- Every RED task demonstrated expected missing-feature failures without collection/import/setup errors.
- Every GREEN task passes its targeted tests.
- Existing tests remain green.
- The full offline `uv run pytest` suite passes.
- Static frontend contract checks pass.
- All required manual browser interactions work.
- The 375 px mobile layout is usable without horizontal scrolling.
- Browser DevTools confirms no secrets or token exposure and no direct external model/vector requests.
- No generated database, log, environment, or secret files are accidentally committed.
- No unrelated files or existing tests were weakened.

Keep the spec status as Draft until the feature is reviewed and merged. Mark it Done only after merge.
