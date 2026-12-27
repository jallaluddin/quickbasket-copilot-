# Plan: Customer web chat (W1–W8)

## 1. Approach

The web chat is delivered as a Next.js App Router application in `web/` using TypeScript and Tailwind CSS. The FastAPI backend in `copilot/api.py` remains the only application server for authentication, sessions, chat, help-centre search, ticket creation, and refund logic. The browser makes relative `/api/*` requests to the Next.js origin; `next.config.ts` rewrites those requests to the FastAPI backend (`BACKEND_URL`, defaulting to `http://localhost:8000`). No external model or vector service is called from the browser. Protected requests use the session token in an `Authorization: Bearer` header. The interface is responsive and usable on phone-sized screens. No API keys or secrets are embedded in frontend source, build output, or rendered HTML.

Key design decisions (verified against existing code):
- Session token stored in page memory only; never written to localStorage or sessionStorage (W8.2, W1.6, W7.5)
- All chat memory scoped to customer_id + chat_id on the backend, thread_id = "customer_id:chat_id" (W2.9, W6.2, W7.2–W7.3)
- Help-centre sources come from search_help tool results; formatted as "page title › section heading" (W3.2, W3.4)
- Ticket display shows only the 5 public fields via _public_ticket(): ticket_id, status, summary, order_id, staff_reply (W5.2, W5.4, ticket-privacy)
- "Talk to a person" uses handover detection (asked_for_human) and creates/reuses a ticket with reason=asked_for_human (W6.1, W6.3)
- New chat starts a fresh conversation with a new chat_id; earlier memory is not carried over (W7.1–W7.3)
- Log out invalidates the backend token and returns the customer to the login screen (W7.4, W7.5)
- Rate limiting (G15: max 20 messages/10min) handled gracefully by showing polite 429 message (risk item in W8.e)
- Login: wrong customer ID + wrong last 4 digits → same 401 "Wrong customer ID or digits." so no ID enumeration (W1.2, W1.3)

Backend routes (from api.py, verified):
- GET /api/health — public, returns {"status": "ok"}
- POST /api/login — body {customer_id, last4}; 200: {token, customer_id, name}; 401 "Wrong customer ID or digits." (same for wrong ID or wrong digits)
- POST /api/logout — requires Bearer token; invalidates only that token
- POST /api/chat — requires Bearer token, body {chat_id, message}; returns {chat_id, reply, sources, ticket}
- GET /api/tickets — requires Bearer token; returns {tickets: [{ticket_id, status, summary, order_id, staff_reply}]} (5 fields only)

### Existing backend functionality (verified against copilot/api.py, copilot/customer_agent.py, copilot/tickets.py)

| Component | Responsibility |
|---|---|
| `create_app(...)` | FastAPI application, API routes, sessions, authentication |
| `check_login(...)` | Validates customer ID and last four phone digits |
| `load_customers()` | Loads customer records from data/customers.json |
| `chat_once(...)` | Processes an authenticated customer's chat message |
| `detect_handover(text)` | Detects when a customer requests human assistance |
| `TicketDesk.create(...)` | Creates or reuses an open ticket (T7 duplicate detection) |
| `TicketDesk.for_customer(customer_id)` | Returns tickets belonging to a customer (5 public fields) |
| `_public_ticket(ticket)` | Produces the public ticket representation (5 fields) |
| `_PUBLIC_TICKET_FIELDS` | Defines the permitted public ticket fields |

### Implementation decisions

- Keep existing API routes, bearer authentication, sessions, logging, and CORS unchanged; remove the obsolete static `/web` mount from FastAPI
- Configure a Next.js rewrite from `/api/:path*` to the FastAPI backend using `BACKEND_URL` (default `http://localhost:8000`)
- Keep frontend requests relative (`/api/...`); secrets and backend service URLs remain server-side only
- Store the browser's authentication token only in React component memory (`useState`), not in browser storage, cookies, URL parameters, DOM text, or console output
- Clear browser session state on logout and page refresh
- Use App Router pages and client components under `web/app/` with Tailwind utilities in `web/app/globals.css`
- Prefer React text rendering (never `dangerouslySetInnerHTML`) for untrusted customer, assistant, source, and ticket text
- Use a fresh chat ID for each new conversation
- Use the existing backend customer identity from the authenticated session. Never trust a customer ID supplied in a chat request
- Display sources and ticket information only for the response that returned them
- Do not introduce unnecessary Python or JavaScript dependencies

### Task order and dependencies

| Task | Phase | Scope |
|---|---|---|
| 1 | RED | Next.js login, authentication, logout, and security contract tests |
| 2 | GREEN | Next.js login/logout baseline, API proxy, and security implementation |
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
| `web/package.json` | New | Next.js, React, TypeScript, and Tailwind dependencies and scripts |
| `web/next.config.ts` | New | Next.js configuration and `/api/*` rewrites to FastAPI |
| `web/app/layout.tsx` | New | Root layout, metadata, and Tailwind import |
| `web/app/page.tsx` | New | Login route rendering the client login component |
| `web/app/login-form.tsx` | New | Login UI, validation, API calls, and memory-only session state |
| `web/app/globals.css` | New | Tailwind CSS and base styles |
| `web/README.md` | New | Local frontend/backend startup and verification commands |
| `copilot/api.py` | Changed | Remove obsolete static frontend mount; keep API contracts unchanged |
| `tests/test_web_chat.py` | New | Offline frontend contract, proxy, security, and backend regression checks |
| `specs/07-web-chat/plan.md` | Existing | Implementation plan |
| `specs/07-web-chat/tasks.md` | Existing | Implementation checklist |

Do not modify unrelated files. Do not modify existing customer-agent, ticket, store, configuration, safety, logging, data, or environment files unless actual implementation evidence proves a change is necessary and the spec permits it.

## 3. Data and API contracts

### No new backend data store is required.

Existing ticket data continues to use `TicketDesk` and its existing SQLite storage.

### The React frontend keeps temporary session state in component memory (`useState`):

- `session.token`
- `session.customerId`
- `session.name`
- authenticated UI state (future tasks: `chatId`, `busy`, `messages`, `tickets`)

The token and customer session information exist only in React component memory. They must not be persisted in browser storage, cookies, URL parameters, or exposed in rendered HTML or console output.

### Existing API contracts (verified against copilot/api.py)

| Endpoint | Purpose | Authentication |
|---|---|---|
| `GET /api/health` | Backend health check | Existing contract (public) |
| `POST /api/login` | Authenticate customer | No |
| `POST /api/logout` | End customer session | Bearer token |
| `POST /api/chat` | Send a customer message | Bearer token |
| `GET /api/tickets` | Retrieve authenticated customer's tickets | Bearer token |

### Expected request and response shapes (verified against actual implementation)

| Endpoint | Request | Response |
|---|---|---|
| `POST /api/login` | `{customer_id, last4}` | `200: {token, customer_id, name}` / `401: {"detail": "Wrong customer ID or digits."}` |
| `POST /api/logout` | `Authorization: Bearer <token>` | `200: {ok: true}`; token invalidated |
| `POST /api/chat` | `Authorization: Bearer <token>`, `{chat_id, message}` | `200: {chat_id, reply, sources, ticket}` / `429: {detail: "Rate limited"}` / `401: {"detail": "Not authenticated."}` |
| `GET /api/tickets` | `Authorization: Bearer <token>` | `200: {tickets: [{ticket_id, status, summary, order_id, staff_reply}]}` |

### Important requirements (verified against code)

- Chat requests contain only `chat_id` and `message`
- Customer identity comes from the authenticated backend session
- Ticket retrieval is scoped to the authenticated customer
- The public ticket response contains only the five permitted fields: `ticket_id`, `status`, `summary`, `order_id`, `staff_reply`
- A chat response without sources must not display a sources section
- A chat response without a ticket must not display ticket information
- A later message must not inherit sources or ticket details from an earlier response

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

### Frontend responsibilities (`web/app/` React components)

| Responsibility | Expected behavior | Rules |
|---|---|---|
| API requests | Use relative `/api/...` paths via the Next.js rewrite and attach the bearer token to protected requests | W1, W2, W5, W7, W8 |
| Login | Validate fields, authenticate via `POST /api/login`, and keep the token in React memory | W1 |
| Logout | Call `POST /api/logout` and clear browser session state | W1, W7 |
| Screen navigation | Show login, chat, or tickets view as appropriate | W1, W5, W7 |
| Busy state | Disable Send and display typing indicator while waiting | W2 |
| Message sending | Send message and display assistant response | W2 |
| Source rendering | Show sources below the response that returned them | W3 |
| Ticket rendering | Show ticket number and status for the relevant response | W4 |
| My tickets | Display only the authenticated customer's permitted ticket fields | W5 |
| Human handover | Send the handover request through the existing chat flow | W6 |
| New chat | Clear the current conversation and use a fresh chat ID | W7 |
| Responsive behavior | Keep the interface usable on phone screens with Tailwind responsive utilities | W8 |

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

## 5. Test plan (REVISED: RED tasks only, GREEN tasks only in separate phase)

### A. RED phase: Test-writing tasks only

All RED tasks write tests using existing fakes, `TestClient(create_app(...))`, and verified project fixtures. No implementation code is written. Tests must produce expected RED failures (missing Feature 07 frontend/contracts) without collection, import, or setup errors.

### B. GREEN phase: Implementation tasks only

All GREEN tasks implement the minimal required functionality to pass the RED tests written in phase A. Implementation is done in small, focused steps. After each GREEN task, the targeted tests must pass.

### C. FINAL phase: Integration and manual verification

Full `uv run pytest` suite passes. Manual browser verification per spec section 8. No application implementation code was changed.

## 6. Risks (verified against code)

| Risk | Mitigation |
|---|---|
| Next.js rewrite breaks API routing | Configure `/api/:path*` rewrite and test login/error contracts through the Next.js origin and backend |
| Browser exposes credentials | Keep credentials on the backend and inspect frontend source/build output and browser DevTools |
| Token is exposed or persisted | Keep token in React state only; clear it on logout and refresh |
| Customer data crosses sessions | Use backend bearer-token identity and customer-scoped data access |
| Old sources or tickets appear on new answers | Store sources and tickets per response, not as shared previous-message state |
| Private ticket fields are exposed | Render only the five permitted public ticket fields |
| Duplicate handover tickets | Reuse the existing backend handover and ticket logic |
| New chat retains old memory | Generate a fresh chat ID and verify backend conversation isolation |
| Mobile layout overflows | Use responsive layout, wrapping, flexible sizing, and real 375 px browser testing |
| Untrusted text causes injection | Render untrusted text as React text and never use `dangerouslySetInnerHTML` or raw HTML insertion |
| Static tests give false confidence | Require real-browser interaction checks before declaring the feature complete |
| Scope expands into Feature 08 | Keep rate limiting, login lockout, and refund tool-call limits out of Feature 07 |

### Scope boundary

Feature 07 does not implement Feature 08 guardrails, including:
- G15 rate limiting.
- G16 login lockout.
- G17 refund tool-call cap.

Do not map these requirements to mobile responsiveness or other W8 criteria.

## 7. Completion criteria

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
