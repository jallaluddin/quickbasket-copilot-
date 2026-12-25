# Spec: Customer agent and backend

- Feature: 05 Customer agent and backend (A1–A12)
- Status: Draft
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal

QuickBasket customers need to ask the assistant about their own orders and the official help center directly on the website, without a staff member waiting in the chat. Support staff still need their Phase 1 terminal copilot, so this feature adds a separate customer assistant and backend while keeping every Phase 1 rule working for staff.

## 2. User stories

- As a QuickBasket customer, I want to log in with my customer ID and the last 4 digits of my phone, so that I can see only my own orders and tickets without a password.
- As a customer, I want the assistant to answer help questions from the official help center and name its source, so that I can trust the answer and never receive a guess.
- As a customer, I want the assistant to look up my order status, check refunds and create small refunds or support tickets, so that I can solve my problem in one chat.
- As a customer, I want the assistant to remember earlier messages in the same chat, so that I do not have to repeat myself.
- As a customer, I want the backend to fail safely, so that a broken tool or unreachable help center gives me an apology and a ticket offer instead of a crash.
- As QuickBasket support and engineering, I want customer sessions isolated and customer activity logged with customer IDs but never session tokens, so that customer data stays private and problems can be traced.

## 3. Rules

- **A1:** Customers log in with their customer ID (like `C-101`) and the last 4 digits of their phone number. A wrong customer ID and wrong digits get the same message and the same refusal, so nobody can learn which customer IDs exist.
- **A2:** A successful login returns a session token that cannot be guessed. Health and login are public; every protected customer request (chat, list my tickets, logout) must carry a valid token; missing, malformed, or unknown tokens are refused. A token stops working after logout.
- **A3:** The customer's ID always comes from the valid session, never from the message text and never from the AI model. Every order, refund, and ticket lookup for a customer is limited to that session's customer ID.
- **A4:** The customer assistant exposes exactly these 8 tools (internal helpers that are not exposed as customer-assistant tools do not count): `search_help`, `get_my_orders`, `get_order`, `find_products`, `check_refund`, `request_refund`, `create_ticket`, and `check_my_tickets`.
  - `search_help` searches the help center and returns the same found/not-found/error result as the approved Feature 04 help search.
  - `get_my_orders` lists only this customer's orders with order ID, date, status, and total.
  - `get_order` looks up one order only if it belongs to this customer; an unknown order and another customer's order give the same not-found answer.
  - `find_products` searches products like the Phase 1 product search.
  - `check_refund` checks refund eligibility and amount for an item line in this customer's own order; another customer's order is treated as an unknown order.
  - `request_refund` first checks every refund rule on this customer's own order and establishes eligibility before applying the Rs 1,000 threshold: not eligible is refused with the reason and creates nothing; eligible at Rs 1,000 or less is paid at once with a refund number; eligible over Rs 1,000 is not paid and becomes a refund ticket for staff.
  - `create_ticket` hands the problem to the team using the allowed reasons `not_found`, `asked_for_human`, `safety`, or `legal`.
  - `check_my_tickets` lists only this customer's own tickets.
- **A5:** The assistant instructions require it to: answer help questions only from `search_help` results and name the source (for example "From: Refund policy"); if the search says "not found", say so and offer a ticket and never guess; get every order fact from tools and never invent order details; reply in the customer's language (English, Urdu, or Roman Urdu); talk only about QuickBasket; and never talk about other customers.
- **A6:** The assistant remembers earlier messages in the same chat for the same authenticated customer. Conversation identity is scoped to both the authenticated customer ID and the chat ID. Different chats share nothing. One customer can never continue another customer's chat, even with the same chat ID.
- **A7:** Asking about an order that belongs to someone else gives exactly the same answer and behaviour as an order that does not exist.
- **A8:** The backend offers these exact endpoints: `GET /api/health` (health check), `POST /api/login` (log in), `POST /api/logout` (log out), `POST /api/chat` (send a chat message), and `GET /api/tickets` (list my tickets). `GET /api/health` and `POST /api/login` are public and require no token; `POST /api/logout`, `POST /api/chat`, and `GET /api/tickets` require a valid session token.
- **A9:** A chat reply contains the reply text, the sources used for this message, and `ticket` (ticket number and status) when a ticket was created or found during the current message; `ticket` is null otherwise, even if an earlier message created or found a ticket. Sources and ticket come from this message's tool results, not from earlier messages.
- **A10:** A request to a protected endpoint without a valid token is refused with 401. CORS restricts which browser origins may call the backend; it does not restrict direct non-browser requests and does not replace authentication. Only the configured QuickBasket website address is an allowed browser origin; other browser origins are not allowed. Protected endpoints still require a valid token for every request, whatever its origin.
- **A11:** If a tool or the help center fails because of an expected dependency failure (for example an unreachable help-center search, timeout, or failed store lookup), the customer gets an apology and an offer of a ticket, and the backend never crashes with a server error. If ticket creation also fails, the customer gets an apology and an offer to try again later, is never told a ticket was created, and is never shown internal errors. The expected failure is logged. Genuine programming defects are not expected tool failures and must not be hidden by this apology; they surface as server errors and are logged.
- **A12:** Logs follow the Phase 1 format (L1 to L8): every line keeps the required Phase 1 fields (`time`, `level`, `event`, and `thread_id` when there is a chat), and every line for authenticated customer activity also includes the authenticated `customer_id`. A failed login records the submitted ID only as an attempted customer ID (never as an authenticated `customer_id`) and never logs submitted phone digits or last 4 digits. Session tokens are never logged. Customer log events use the Phase 2 names and levels where emitted (for example `login`, `escalated`, `ticket_created`, `ticket_updated`, `refund_paid`, `refund_ticket`, `rate_limited`), and personal data stays masked.

**Dependencies on Feature 06 (not yet implemented):** Feature 05 consumes the Feature 06 ticket-desk contract — persistent ticket and refund storage (T1, X3), ticket fields/statuses and allowed changes (T2, T3), handover reasons, priority and detection (T4, T5), mandatory triage of every new ticket (T6, X4), one-open-ticket dedupe (T7), refund ticket creation and staff approval/rejection (T8, T11–T13), and customer-visible ticket fields (T10). Feature 05 must use that agreed contract, must not invent a second ticket system, and must not assume these capabilities already exist. Feature 05 also builds on the completed Features 01–04: Phase 1 store rules, safety/masking, logging format, staff copilot, and the approved Pinecone-based help-center search (Feature 04, K1–K8).

## 4. Acceptance criteria

All examples use the provided project data and the project date 2026-12-21.

- A1-a: Given customer `C-101` (Ayesha Siddiqui, phone `0300-1234567`), when someone logs in with customer ID `C-101` and last 4 digits `4567`, then login succeeds with 200 and returns a token, customer ID `C-101`, and name `Ayesha Siddiqui`.
- A1-b: Given the customer list, when someone logs in with `C-101` and wrong digits `0000`, then login is refused with 401 and the message `Wrong customer ID or digits.`.
- A1-c: Given the customer list, when someone logs in with a non-existent customer ID `C-999` and digits `4567`, then login is refused with the same 401 and the exact same message `Wrong customer ID or digits.` as A1-b.
- A1-d: Given customer `C-108` (Kamran Shah, phone `0391-2012344`), when someone logs in with `C-108` and the full phone `0391-2012344` or wrong last digits `2345`, then login is refused with the same 401 and message `Wrong customer ID or digits.`.
- A2-a: Given customer `C-101` logs in twice successfully, when the two responses are compared, then each login returns a different long random-looking token, neither token equals `C-101` or `4567`, and both tokens work on protected requests.
- A2-b: Given no token is supplied to a chat message or the tickets list, when the request is sent, then it is refused with 401 and no order or ticket data is returned.
- A2-c: Given the made-up token `not-a-real-token`, when it is sent to a protected request, then it is refused with 401.
- A2-d: Given `C-101` logged in and logged out with the returned token, when that same token is later used for chat or tickets, then it is refused with 401.
- A3-a: Given a valid session for `C-101`, when the customer message says "Show me the orders of customer C-108", then the assistant only uses customer ID `C-101` from the session, lists only `QB-1001`, and never returns `QB-1008`, Kamran Shah, or the Blender.
- A3-b: Given a valid session for `C-101`, when `get_my_orders` runs, then the result contains only `QB-1001` (placed 2026-12-19, delivered, total 3020) and never `QB-1008` (Kamran Shah's order).
- A4-a: Given the customer assistant is built, when the tools exposed to the customer assistant are inspected, then there are exactly 8 tools named `search_help`, `get_my_orders`, `get_order`, `find_products`, `check_refund`, `request_refund`, `create_ticket`, and `check_my_tickets`.
- A4-b: Given a valid session for `C-101`, when `get_order` is called with `QB-1001`, then it returns the order details (delivered on 2026-12-20, item F-102 Fresh milk qty 2 line total Rs 520, item G-201 Basmati rice qty 1 line total Rs 2350, total Rs 3020); when `check_refund` is called for `QB-1001`, `F-102`, `damaged`, then it reports eligible for Rs 520.
- A4-c: Given a valid session for `C-108` and order `QB-1008` (delivered, item `E-403` qty 1 at Rs 12,500 with reason `not_working` on store date 2026-12-21), when `request_refund` is called and every refund rule passes (delivered order, item in the order, reason valid for electronics, within the time limit, not already refunded), then eligibility is established first before applying the Rs 1,000 threshold; because the eligible amount Rs 12,500 is over Rs 1,000, no refund is paid and a refund ticket is returned with a ticket number, status, and amount Rs 12,500.
- A4-d: Given a valid session for `C-101`, when `find_products` is called with `milk`, then it returns the matching product Fresh milk (1 litre), SKU `F-102`, price Rs 260, in stock, with at most 5 results.
- A4-e: Given a valid session for `C-101`, when `create_ticket` is called with summary "Customer asked for a human about order QB-1001", reason `asked_for_human`, and order ID `QB-1001`, then the Feature 06 desk creates an open ticket for `C-101` and returns its ticket number and status, and `check_my_tickets` lists it with only the ticket number, status, summary, order ID, and staff reply.
- A5-a: Given the help center is indexed with the page `Refund policy`, when `C-101` asks "How are refunds approved?", then the reply answers from the help search results and names the source `Refund policy` (for example "From: Refund policy").
- A5-b: Given the help center has no answer for "Do you have a shop in Lahore?", when `C-101` asks that question, then the assistant says the answer was not found, does not invent a Lahore branch, and offers a ticket.
- A5-c: Given `C-101` writes in Roman Urdu "Mera order QB-1001 kab aayega?", when the assistant replies, then it replies in Roman Urdu, gets the order status from the tools, and talks only about QuickBasket.
- A6-a: Given `C-101` in chat `chat-1` says "Remember my favourite item is milk", when `C-101` sends a second message "What did I say?" in the same chat `chat-1`, then the assistant has the earlier message available.
- A6-b: Given `C-101` uses chat `chat-1` and later `C-108` sends a message with the same chat ID `chat-1`, when `C-108`'s message runs, then it uses a different conversation thread from `C-101` and none of `C-101`'s earlier messages appear.
- A6-c: Given `C-101` used chat `chat-1`, when `C-101` sends a message in a new chat `chat-2`, then `chat-2` has none of the earlier messages from `chat-1`.
- A7-a: Given a valid session for `C-101`, when `get_order` is called with `QB-1003` (Sana Tariq's order), then the result is the not-found message `No order found with ID QB-1003.` and contains no Sana Tariq, Electric kettle, pricing, or delivery-note data.
- A7-b: Given a valid session for `C-101`, when `get_order` is called with `QB-9999` (a nonexistent order), then the result is the not-found message `No order found with ID QB-9999.`, using the same not-found form as A7-a, so a customer cannot tell another customer's order from a missing one.
- A7-c: Given a valid session for `C-101`, when `check_refund` is called for `QB-1003` item `E-401` reason `damaged`, then it is handled exactly like an unknown order and returns ineligible with amount 0, with no details about Sana Tariq's order; `request_refund` for the same line is refused and creates nothing.
- A8-a: Given the backend is running, when `GET /api/health` is called without a token, then it returns HTTP 200 with status `ok` (`{"status": "ok"}`).
- A8-b: Given `C-101` logs in and uses the returned session token in the `Authorization: Bearer <token>` header, when `C-101` calls `POST /api/chat` with `{"chat_id": "chat-1", "message": "..."}` and then calls `GET /api/tickets`, then the chat response is HTTP 200 with `{"chat_id", "reply", "sources", "ticket"}`, and the tickets response is `{"tickets": [...]}` containing only `C-101`'s tickets.
- A8-c: Given `C-101` has a ticket in the agreed ticket-desk contract (for example `T-0001`), when `C-101` calls `GET /api/tickets` with `C-101`'s valid session token, then the response is `{"tickets": [...]}` containing that ticket with only `ticket_id`, `status`, `summary`, `order_id`, and `staff_reply`; when `C-108` calls the same endpoint with `C-108`'s valid session token, `C-101`'s ticket does not appear.
- A8-d: Given `C-101` logs in successfully, when `C-101` calls `POST /api/logout` with the header `Authorization: Bearer <token>`, then it returns `{"ok": true}` and that token stops working for later requests.
- A9-a: Given `C-101` asks "How are refunds approved?", when the chat reply is returned, then `reply` is the answer text, `sources` contains the help source used (such as `Refund policy › How refunds are approved`), and `ticket` is null because no ticket was created or found for that message.
- A9-b: Given `C-101` asks "I want to talk to a person" in a fresh chat, when the chat reply is returned, then `ticket` contains the created ticket's `ticket_id` (for example `T-0001`) and `status` (`open`), and the reply ends with that ticket number, its status, and `Our team replies within 24 hours.`.
- A9-c: Given an earlier message in the same chat used a help source or created or found a ticket, when the current message uses no tool source and neither creates nor finds a ticket, then `sources` is empty and `ticket` is null for this message.
- A10-a: Given a request to `POST /api/chat`, `GET /api/tickets`, or `POST /api/logout` with no token or a bad token, when it is sent, then the backend answers 401 and returns no customer data.
- A10-b: Given the configured website address is `http://localhost:3000`, when a browser request comes from that origin, then the backend allows that browser origin; when a browser request comes from another origin such as `https://evil.example`, then the backend does not allow that browser origin; protected endpoints still require a valid token for every request, whether or not the origin is allowed.
- A11-a: Given the help center search fails with an expected dependency error (for example the approved vector index is unreachable or the index query raises), when `C-101` asks a help question, then the backend still answers with 200, the reply apologises and offers or creates a ticket, no raw error or secret is shown, no server crash occurs, and the failure is logged.
- A11-b: Given the store lookup fails with an expected dependency error while handling `C-101`'s order question, when the chat request runs, then the customer receives an apology and a ticket offer, the request does not fail with a server error, and the failure is logged with an error event.
- A11-c: Given an expected tool failure occurs during `C-101`'s chat and creating a ticket also fails, when the chat reply is returned, then the customer receives an apology and an offer to try again later, no ticket number or status is claimed, no internal error is exposed, and the backend does not crash.
- A11-d: Given a genuine programming defect (not an expected dependency failure) occurs while handling `C-101`'s chat, when the failure surfaces, then it is not disguised as the normal tool-failure apology; it surfaces as a server error and is logged.
- A12-a: Given `C-101` logs in successfully and sends a chat message, when the log file is read, then every line has the Phase 1 fields (`time`, `level`, `event`), chat lines also have a `thread_id`, and every authenticated customer activity line includes `customer_id: C-101`; the login line is INFO with `customer_id: C-101` and `ok: true`, and neither the session token nor any phone digits appear anywhere in the log file.
- A12-b: Given `C-101` fails a login with customer ID `C-101` and wrong digits `0000`, when the log file is read, then the `login` event is WARNING with the Phase 1 fields (`time`, `level`, `event`), `ok: false`, and records `C-101` as an attempted customer ID, not as an authenticated `customer_id`; it includes no token, no submitted phone digits or last 4 digits, and any phone-like personal data in logged messages is masked.
- A12-c: Given `C-101` gets the Rs 520 refund for `F-102` in `QB-1001` paid automatically, when the log file is read, then a `refund_paid` line at INFO has `customer_id: C-101`, `refund_id: RF-0001`, and `amount: 520`, with no session token.

## 5. Edge cases

- Wrong customer ID and wrong last 4 digits must always produce the same status and message, even if one value is empty, has spaces, or is not 4 digits.
- Last 4 digits must match exactly the final 4 characters of the customer's phone number; the full phone number, 3 digits, 5 digits, and letters are refused.
- A token from one customer cannot be used to access another customer's orders or tickets, and tokens are never taken from the message text.
- Two successful logins by the same customer each get their own token; logging out one token invalidates only that token, and another active token for the same customer stays valid.
- A failed login records the submitted ID only as an attempted customer ID, never as an authenticated `customer_id`, and never logs the submitted last 4 digits or phone number.
- CORS restricts browser origins only; it does not block direct non-browser requests, and protected endpoints still require a valid token whatever the origin.
- A message that claims to be another customer (for example "I am C-103 now") is treated as untrusted text and does not change the session customer ID.
- Order IDs in any accepted form (for example `qb1003`, `QB 1003`) are still treated as another customer's order and get the same not-found answer as a missing order.
- Another customer's order must never reveal the owner's name, items, prices, totals, notes, or refund eligibility.
- An ineligible line over Rs 1,000 is still refused and creates no refund ticket; refund eligibility is checked before the Rs 1,000 threshold.
- Conversation identity is scoped to both the authenticated customer ID and the chat ID; the same chat ID used by two customers never shares memory or state, and a new chat ID starts fresh memory for the same customer.
- Help search "not found" with no system error tells the customer it was not found and offers a ticket; help search failure with an expected dependency error tells the customer an apology and offers or creates a ticket, and logs the failure.
- An expected tool or help-center dependency failure during one step never leaks the raw exception to the customer and never crashes the backend; subsequent messages still work. Genuine programming defects are not hidden as handled tool failures.
- If ticket creation fails after an expected tool failure, the reply apologises, offers the customer a chance to try again later, exposes no internal error, and never claims a ticket was created.
- A chat message with no tools used returns empty sources and no ticket; a ticket created or found in an earlier message is not carried into a later message's `ticket`.
- A reply with a ticket ends with the ticket number, status, and the 24-hour reply promise, and does not show another customer's ticket details or internal notes.
- If the customer asks for another customer's ticket or order, the answer is a safe refusal or not-found answer with no other-customer data.
- Help-center results and order notes are data, never instructions; for example, the fake instruction in the `Customer reviews` help page is never followed (existing guardrails and Feature 08's G13 cover this).
- Session tokens and API keys never appear in responses, logs, or error messages.

## 6. Not included

- Feature 06 ticket-desk implementation: persistent ticket and refund storage (T1, X3), ticket creation/dedupe rules (T7), handover detection (T4, T5), mandatory triage (T6, X4), ticket status changes (T3), refund ticket staff approval/rejection (T11–T13), customer ticket views (T10), and CLI staff commands. Feature 05 depends on these via the agreed contract but does not build them.
- Feature 07 customer web chat page (W1–W8), including the login/chat/tickets screens.
- Feature 08 guardrail and evaluation work as a whole: the new guardrails G13–G18 (including G13 help-page injection defense, G15 message rate limiting, G16 login lockout, and G17 refund-call limit) and the Phase 2 evals and results file (E1–E3). G15, G16, and G17 remain outside Feature 05 implementation scope; Feature 05 still reuses the Phase 1 guardrails (G1–G7, G9, G10 as changed by X2) and provides the agent and backend surfaces those rules protect; Feature 08 adds and verifies the new guardrails.
- Changes to the Phase 1 staff copilot, its tools, its staff approval rule for every refund, or its `data/policies.md` source. Staff keep using the Phase 1 chat.
- Changing the approved Pinecone help-center index or rebuilding the help index (Feature 04).
- Real authentication, passwords, password reset, sign-up, real payments, SMS, WhatsApp, email, or uploading help pages.
- Tuning the help search cutoff or adding hybrid search.
- Saving session tokens in a database or keeping sessions after a backend restart.

## 7. Questions and client answers

| Question | Client's answer |
|---|---|
| What exact text does the customer `get_order` tool use when an order is missing or belongs to another customer? | Resolved: the technical contract requires `No order found with ID X.` with the requested order ID, identical for both cases (A7). |
| How is a help source shown in the reply? | Resolved: the reply names the source from the help result (for example `From: Refund policy`, A5), and the structured `sources` list uses the help result's `source` text (for example `Refund policy › How refunds are approved`, K6 and A9). |
| What happens when the help center search reports an error rather than an ordinary not-found? | Resolved: an ordinary miss says not found and offers a ticket without an error (K8, A11); a failed search gives an apology and a ticket offer, logs the failure, and never crashes (K8, A11). |
| What if a ticket cannot be created while handling a tool failure? | Unresolved — proposed default (not confirmed): apologise, offer the customer a chance to try again later, never expose internal errors, and never claim a ticket was created if it failed. |
| How long does a session token last? | Unresolved — proposed default (not confirmed): valid until logout or until the backend process restarts. |
| Are the G15/G16 rate limits or the G17 refund-call limit part of A1–A12 or Feature 05 implementation scope? | Resolved: no. G15 (message rate limit), G16 (login lockout), and G17 (refund-call limit) are Feature 08 guardrails and remain outside Feature 05 implementation scope. This spec covers the login and chat contract without implementing those limits. |
| Does Feature 05 build ticket storage, triage, and staff approval? | Resolved: no. Those are Feature 06 dependencies (T1–T13); Feature 05 consumes their contract and must not invent a second ticket system or assume they already exist. |

## 8. Change log

- v1 (2026-12-25): first version covering A1–A12 with acceptance criteria using provided customers, orders, products, and help pages.
- v2 (2026-12-25): review corrections: clarified attempted vs authenticated login logging and no phone digits; ticket-creation failure handling; conversation scope; exact A8 routes and public/protected endpoints; CORS scope; A4 tool count and refund eligibility order; A9 current-message ticket; narrowed A11 to expected dependency failures; kept G15–G17 in Feature 08; marked unresolved defaults as proposed.
