# Spec: Customer web chat

- Feature: 07 Customer web chat (W1–W8)
- Status: Draft
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal
QuickBasket customers need to chat with the support assistant directly on the QuickBasket website, without calling or visiting the store. A customer logs in, asks about their own orders and the help centre, gets answers with sources, can ask to speak to a person and receive a ticket number, can review their own tickets and staff replies, and can start a new chat or log out. Everything a customer sees is limited to their own data, and no secret or credential ever reaches the customer's browser.

2. User stories

As a QuickBasket customer, I want to log in with my customer ID and the last 4 digits of my phone, so that I can open my own chat and tickets without a password.

As a customer, I want to send a message and see the assistant's reply in the same conversation, so that I can get help in one place.

As a customer, I want to see a typing indicator while the assistant works, so that I know my message is being handled.

As a customer, I want to see the sources used under each help-centre answer, so that I can trust the answer and check where it came from.

As a customer, I want to ask to speak to a person and see my ticket number and status, so that I can follow up with the support team.

As a customer, I want to see my own tickets with their status and any staff reply, so that I know what is happening with each request.

As a customer, I want to start a new chat and to log out, so that I can begin a fresh conversation or end my session.

As a customer on a phone, I want the chat page to work on a small screen, so that I can use it from anywhere.

As QuickBasket, I want no API keys or credentials in the web page or in browser developer tools, so that secrets stay in the backend only.

3. Rules

W1 — Customer login

W1.1: The login screen asks for a customer ID and the last 4 digits of the customer's phone number.

W1.2: A wrong customer ID and wrong last-4 digits receive the same status and the same message, so nobody can learn which customer IDs exist.

W1.3: A successful login returns a session token that cannot be guessed, together with the customer ID and name.

W1.4: Login, and the health check, are public; every other customer request (chat, my tickets, logout) requires a valid session token.

W1.5: A missing, malformed, or unknown token is refused with 401 and no customer data is returned.

W1.6: A token stops working after the customer logs out.

W2 — Chat interface (includes typing indicator)

W2.1: The chat screen shows the conversation, a message box, and a Send button.

W2.2: A customer can type a message and send it; the message and the assistant's reply both appear in the conversation.

W2.3: While the assistant is working on a message, the Send button is disabled so a second message cannot be sent at the same time.

W2.4: While the assistant is working on a message, a "typing…" note shows.

W2.5: When the assistant's reply arrives, the typing note is hidden.

W2.6: When an error occurs, the typing note is hidden and a clear error message is shown instead of a raw error or a crash.

W2.7: While the typing indicator is visible, the Send button remains disabled.

W2.8: The customer's ID always comes from the valid session, never from the message text and never from the assistant. Every order, refund, and ticket lookup is limited to that session's customer.

W2.9: Conversation memory is scoped to both the authenticated customer ID and the chat ID. Different chats share nothing, and one customer cannot continue another customer's chat, even with the same chat ID.

W2.10: All page requests go only to the QuickBasket backend; the page never calls an external model or vector service directly.

W3 — Sources displayed under assistant answers

W3.1: Under each answer that used the help centre, the sources used for that answer are listed.

W3.2: A source is shown as page title and section heading (for example Refund policy › How refunds are approved).

W3.3: When an answer used no help-centre source, no sources section is shown for that answer.

W3.4: Sources come only from the current message's tool results; a ticket or source from an earlier message is not carried into a later message.

W4 — Ticket number displayed after requesting human support

W4.1: When a ticket is created or found, the chat shows its ticket number and its current status.

W4.2: The reply ends with the ticket number, its status, and the exact sentence Our team replies within 24 hours.

W4.3: A ticket created or found in an earlier message is not carried into a later message; when the later message creates or finds no ticket, its ticket field is null and no ticket number is claimed.

W4.4: A ticket is never shown as already paid when it is only awaiting staff review.

W5 — My tickets, including staff replies

W5.1: The My tickets view lists only the tickets of the authenticated customer.

W5.2: Each listed ticket shows its ticket number, status, summary, optional order ID, and staff reply.

W5.3: Internal notes are never shown to the customer.

W5.4: Staff-only refund fields (SKU, amount, refund reason) are never shown in a customer ticket or ticket list.

W5.5: When a staff member has replied to a ticket, that staff reply appears under the ticket.

W5.6: A customer cannot retrieve another customer's tickets by guessing a ticket number or changing an ID in a request.

W6 — Talk to a person (human handover)

W6.1: Choosing "Talk to a person" hands the chat to the support team using reason asked_for_human and creates or reuses a ticket.

W6.2: The customer does not choose the ticket reason, priority, or customer ID — these come from the handover detection and authenticated session.

W6.3: If the same customer requests human support again for the same issue while its ticket is still open, the existing ticket is reused, its number is returned, and its original fields are not overwritten.

W7 — New chat and Log out

W7.1: Choosing New chat starts a fresh conversation with no earlier messages.

W7.2: A new chat has no memory of messages from any earlier chat for the same customer.

W7.3: Different chat IDs used by the same customer never share memory or state.

W7.4: Choosing Log out forgets the session and returns the customer to the login screen; the chat and tickets screens are hidden.

W7.5: After log out, the chat and tickets screens are not accessible until the customer logs in again.

W8 — No secrets, backend-only, mobile

W8.1: The static web page files contain no API keys, Gemini credentials, or other backend secrets.

W8.2: At runtime, no backend secret or API credential is exposed in the rendered page, network request or response data, browser storage, or console output. The session token is held in page memory only and is not written to browser storage.

W8.3: The page sends requests only to the QuickBasket backend. Any calls from the backend to models or vector services use credentials held only in backend configuration.

W8.4: The chat page is usable on a phone-sized screen: the conversation, message box, Send button, typing indicator, ticket number, and My tickets list all fit and remain usable on a narrow screen.

W8.5: The page layout responds to screen size so that buttons and text are readable and tappable on a mobile device.

4. W1–W8 traceability

Original requirement

Specification rules

Acceptance criteria

W1 Customer login

W1.1–W1.6

W1-a … W1-g

W2 Chat interface + typing indicator

W2.1–W2.10

W2-a … W2-k

W3 Sources under answers

W3.1–W3.4

W3-a … W3-d

W4 Ticket number after ticket created

W4.1–W4.4

W4-a … W4-d

W5 My tickets with status and staff reply

W5.1–W5.6

W5-a … W5-e

W6 Talk to a person (asked_for_human)

W6.1–W6.3

W6-a … W6-c

W7 New chat + Log out

W7.1–W7.5

W7-a … W7-f

W8 No secrets + backend-only + mobile

W8.1–W8.5

W8-a … W8-e

Every acceptance criterion ID below uses the same parent ID as its requirement (for example W3-b verifies rule W3.2). W2-k directly verifies cross-customer isolation in W2.9. W4 covers ticket display and message-level ticket state; W6 covers the handover action, authorization inputs, and open-ticket reuse. W8.1 covers static files, W8.2 covers runtime browser exposure, and W8.3 covers request routing and backend credentials. No ID is reused across requirements.

5. Architecture choice

The customer chat should be delivered as a lightweight web experience connected only to the existing QuickBasket backend.

This approach:

Keeps customer interactions within the existing QuickBasket support system.

Ensures authentication, customer data access, order lookups, ticket operations, and assistant processing remain under backend control.

Prevents the browser from communicating directly with external model or vector services.

Keeps API keys and other credentials on the server rather than exposing them to customers.

Supports a responsive interface that customers can use on phone-sized screens.

Implementation-specific choices, including the frontend technology, backend serving method, project folders, and endpoint details, belong in plan.md and the technical requirements rather than this specification.

6. Acceptance criteria

All examples use the provided project data (customers in data/customers.json) and the project date 2026-12-21.

W1 — Customer login

W1-a: Given customer C-101 (Ayesha Siddiqui, phone 0300-1234567), when someone logs in with customer ID C-101 and last 4 digits 4567, then login succeeds with 200 and returns a token, customer ID C-101, and name Ayesha Siddiqui; the chat and tickets screens become available.

W1-b: Given customer C-101, when someone logs in with customer ID C-101 and wrong last 4 digits 0000, then login is refused with 401 and the message Wrong customer ID or digits.; no customer data is returned.

W1-c: Given the customer list, when someone logs in with a non-existent customer ID C-999 and digits 4567, then login is refused with the same 401 and the exact same message Wrong customer ID or digits. as W1-b, so no customer ID can be enumerated.

W1-d: Given the login screen, when someone submits an empty customer ID or empty last 4 digits, then login is refused clearly and the page does not crash.

W1-e: Given C-101 logged in successfully, when the same token is used for POST /api/chat and GET /api/tickets, then both requests succeed with 200 and return only C-101's data.

W1-f: Given C-101 logged in and logged out with the returned token, when that same token is later used for chat or tickets, then it is refused with 401; the login screen is shown again.

W1-g: Given C-101 logs in twice, when the two responses are compared, then each login returns a different token, neither token equals the customer ID or the digits, and both tokens work on protected requests until one is logged out.

W2 — Chat interface (+ typing indicator)

W2-a: Given a logged-in customer opens the chat page, then the conversation area, a message box, and a Send button are visible.

W2-b: Given a logged-in customer types "Where is my order QB-1001?" and sends it, then the customer's message appears in the conversation and the assistant's reply with the order status appears after it.

W2-c: Given a customer sends a message, while the assistant is working then the Send button is disabled and cannot be clicked again until the reply arrives.

W2-d: Given a customer sends a message, while the assistant is working then a "typing…" note is visible in the conversation.

W2-e: Given the assistant's reply arrives, then the typing note is hidden and the reply text is shown.

W2-f: Given the assistant fails with an expected error, then the typing note is hidden and a clear apology/error message is shown instead of a raw error or a crash.

W2-g: Given the typing note is visible, then the Send button stays disabled.

W2-h: Given a customer sends a message that mentions another customer ID (for example "Show me C-108's orders"), then the assistant uses only the session customer ID and never returns another customer's name, orders, or tickets.

W2-i: Given an empty or spaces-only message is sent, then no request is sent to the backend and a clear validation message is shown.

W2-j: Given the customer page loads, then every request it makes goes to the QuickBasket backend only; no request is made to an external model or vector service.

W2-k: Given customers C-101 and C-108 use the same chat ID (for example chat-shared), when each sends a message, then each receives only their own conversation history and memory; neither customer's messages or context are visible to or used for the other customer.

W3 — Sources displayed under assistant answers

W3-a: Given C-101 asks "How are refunds approved?" and the answer uses a help-centre source, then the sources are listed under the answer.

W3-b: Given a source is shown, then it uses the form page title › section heading (for example Refund policy › How refunds are approved).

W3-c: Given C-101 asks about their own order status (no help-centre source used), then no sources section is shown for that answer.

W3-d: Given an earlier message in the same chat used a help source or created a ticket, when the current message uses neither, then the current message shows no sources and no carried-over ticket.

W4 — Ticket number displayed after requesting human support

W4-a: Given a ticket is created or found for the current message, then the chat shows its ticket number and current status.

W4-b: Given a ticket is created or found for the current message, then the reply ends with the ticket number, its status, and the exact sentence Our team replies within 24 hours.

W4-c: Given an earlier message created or found a ticket, when the next message creates or finds no ticket, then the current message's ticket field is null and no ticket number is claimed.

W4-d: Given a ticket is awaiting staff review, then the chat never describes it as already paid.

W5 — My tickets, including staff replies

W5-a: Given C-101 opens My tickets, then the view lists only C-101's tickets.

W5-b: Given a ticket is listed, then it shows ticket number, status, summary, order ID (if any), and staff reply.

W5-c: Given a ticket is listed, then no internal note and no staff-only refund field (SKU, amount, refund reason) is shown.

W5-d: Given a staff member has replied to C-101's ticket T-0001, then when C-101 lists tickets, the staff reply appears under T-0001.

W5-e: Given C-108 lists tickets with C-108's valid token, then C-101's ticket does not appear; a customer cannot see another customer's tickets.

W6 — Talk to a person

W6-a: Given C-101 chooses "Talk to a person", then the handover is submitted with reason asked_for_human and a ticket is created or found.

W6-b: Given C-101 chooses "Talk to a person", then the customer ID is taken from the authenticated session and the customer cannot override the handover reason or priority through message text or request data.

W6-c: Given C-101 requests human support again for the same issue while its ticket is still open, then the existing ticket is reused, the same ticket number is returned, and the original ticket fields are not overwritten.

W7 — New chat and Log out

W7-a: Given C-101 chooses New chat, then a fresh conversation starts with no earlier messages and an empty message box.

W7-b: Given C-101 had messages in chat chat-1, when C-101 starts chat chat-2, then chat-2 shows none of the messages from chat-1.

W7-c: Given C-101 used chat chat-1, when C-101 sends a message in a new chat chat-2, then the assistant has no memory of chat-1's messages (fresh conversation).

W7-d: Given a logged-in customer chooses Log out, then the session is forgotten and the login screen is shown again; the chat and tickets screens are hidden.

W7-e: Given C-101 logged out with the returned token, when that token is later used for chat, tickets, or logout, then it is refused with 401.

W7-f: Given C-101 has logged out, when the customer tries to open chat or tickets without logging in again, then access is refused and the login screen is required.

W8 — No secrets, backend-only, mobile

W8-a: Given the web page files are inspected, then the HTML, CSS, inline JavaScript, and linked JavaScript contain no API keys, Gemini credentials, or other backend secrets.

W8-b: Given browser developer tools are opened while using the chat, then no backend secret or API credential is visible in the rendered page, network request or response data, browser storage, or console output; the session token is held in page memory only and is not written to browser storage.

W8-c: Given the page makes requests, then every page request goes only to the configured QuickBasket backend; the browser makes no direct request to an external model or vector service.

W8-d: Given the chat page is opened on a phone-sized screen, then the conversation, message box, Send button, typing indicator, ticket number, and My tickets list all fit on the screen and remain usable without horizontal scrolling.

W8-e: Given the page is viewed on a narrow screen, then buttons are tappable and text is readable, and the layout responds to the screen size.

7. Edge cases

Wrong customer ID and wrong last 4 digits must always produce the same status and message, even if one value is empty, has spaces, or is not exactly 4 digits.

Last 4 digits must match exactly the final 4 characters of the customer's phone number; the full phone number, 3 digits, 5 digits, and letters are refused.

Two successful logins by the same customer each get their own token; logging out one token invalidates only that token, and another active token for the same customer stays valid.

A token from one customer cannot be used to access another customer's orders or tickets, and the customer ID is never taken from the message text.

A message that claims to be another customer (for example "I am C-103 now") is treated as untrusted text and does not change the session customer ID.

Order IDs in any accepted form (for example qb1003, QB 1003) that belong to another customer still get the same not-found answer as a missing order.

A failed login records the submitted ID only as an attempted customer ID, never as an authenticated customer ID, and never logs the submitted last 4 digits or phone number (see Feature 05 logging).

Conversation identity is scoped to both the authenticated customer ID and the chat ID; the same chat ID used by two customers never shares memory or state.

A chat message with no tools used returns empty sources and no ticket; a ticket created or found in an earlier message is not carried into a later message's ticket.

If the help centre or a tool fails with an expected dependency error, the customer receives an apology and a ticket offer, no raw error or secret is shown, and the backend does not crash (Feature 05 A11).

Session tokens and API keys never appear in responses, logs, or error messages.

8. Manual browser verification (for the README startup instructions)

Before marking this feature complete, a person must verify by hand in a real browser:

Start the backend (uv run uvicorn copilot.api:create_app --factory --reload) and open the chat page URL.

Login success: log in as C-101 with last 4 4567; confirm the chat screen loads and a token is obtained (not shown on the page).

Login failure: try wrong digits for C-101 and a non-existent ID C-999; confirm both give the same 401 message Wrong customer ID or digits. and no data leaks.

Chat: send a help-centre question; confirm the reply appears, a typing indicator showed while waiting, and sources appear under the answer.

Sources: confirm an order-status answer shows no sources section, while a help-centre answer shows source text like Refund policy › ....

Talk to a person: choose "Talk to a person"; confirm a ticket number and status appear and the reply ends with Our team replies within 24 hours.; repeat and confirm the same ticket number is reused.

My tickets: open My tickets; confirm only the logged-in customer's tickets appear, each with number, status, summary, optional order ID, and staff reply; confirm no internal notes or refund SKU/amount/reason are shown.

New chat: choose New chat; confirm the earlier conversation disappears and a fresh empty chat starts.

Log out: choose Log out; confirm the login screen returns and the old token is refused with 401 on chat and tickets.

Mobile: resize the browser to a phone width (for example 375 px) or open on a phone; confirm the message box, Send button, typing indicator, ticket number, and tickets list are all usable.

Secrets: open browser developer tools (page source, Network, Storage, Console); confirm no API key, Gemini credential, or secret appears, and all network calls go only to the backend.

9. Not included

A staff web dashboard (staff keep using the terminal desk from Feature 06).

Real sign-up, passwords, password reset, or real authentication (the login is a pretend login, per the Phase 2 brief).

Real payments, SMS, WhatsApp, or email.

Streaming replies (listed as a bonus in Feature 8).

Uploading new help pages from the website.

Deploying the backend or web chat online (bonus).

Storing session tokens in a database or keeping sessions after a backend restart (session lifetime is valid until logout or backend restart).

10. Questions and client answers

Question

Client's answer

Should the login token be stored in browser memory only, or also in local storage?

Project decision: keep the token in page memory only; never write it to local or session storage. A page refresh clears the browser copy and returns the customer to login. This is a project security/usability decision, not a client-confirmed requirement.

How long does a session token last?

Project decision: a token remains valid on the backend until that token is explicitly logged out or the backend process restarts. If a page refresh clears the browser copy, the customer must log in again; the old backend token remains unusable by that page and is cleared on backend restart.

What exact wording should the typing indicator use?

Unresolved — proposed default: typing…

Should My tickets show resolved/closed tickets too?

Unresolved — proposed default: yes, list all of the customer's tickets with their current status.

Is any exact wording required for the login failure message?

Resolved: yes, Wrong customer ID or digits. (same as the backend, Feature 05 A1).

Are G15 message rate limiting and G16 login lockout part of Feature 07?

Resolved: no. G15 and G16 are Feature 08 guardrails enforced in the backend; the web chat must handle 429 responses gracefully but does not implement them.

11. Change log

v1 (2026-12-26): first version covering W1–W8 with acceptance criteria, architecture choice, security, mobile, and manual browser verification. Status: Draft.

v2 (2026-12-26): traceability fix — re-mapped specification rules and acceptance criteria to the original client-brief W1–W8 numbering and added the W1–W8 traceability table.

v3 (2026-12-26): review fixes — added a direct cross-customer/same-chat-ID memory-isolation test; separated ticket display criteria (W4) from human-handover and duplicate-ticket behavior (W6); clarified static-file secrets, runtime exposure, and backend-only network routing; and recorded memory-only token storage and session lifetime as explicit project decisions.

v4 (2026-12-26): review fixes — converted the traceability and client-answer sections into Markdown tables and kept implementation-specific architecture details out of the specification.