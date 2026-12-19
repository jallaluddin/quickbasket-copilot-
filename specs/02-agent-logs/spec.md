# Spec: Support chat agent and logs

- Feature: 02 Support chat agent and logs (R24-R29, L1-L8)
- Status: Draft
<!-- Draft = being written. Checked = you checked it against the brief. Done = merged. -->

> A spec says WHAT and WHY. Do not write code, file names or libraries here.

## 1. Goal

Support staff need a terminal copilot that answers QuickBasket customer questions using trusted order, product, refund and ticket information, follows store policies and never invents order facts. Each chat must keep its own memory, remain usable when a tool breaks, and leave a privacy-safe, machine-readable record of messages, tool calls, decisions and errors.

## 2. User stories

- As support staff, I want to chat with a copilot that uses the store tools and policies, so that customers get accurate and consistent answers.
- As support staff, I want the copilot to answer in the customer's language and stay on QuickBasket topics, so that replies are useful and on-topic.
- As support staff, I want the copilot to check refund eligibility before promising anything, so that refunds follow store rules.
- As support staff, I want the copilot to remember earlier messages in the same chat and keep different chats separate, so that conversations do not get mixed up.
- As support staff, I want to start a new chat or exit at any time, so that I can handle separate customers cleanly.
- As support staff, I want to see which tools are being used while I wait, and see the reply only when it is ready, so that I know the copilot is working and all checks have finished.
- As support staff, I want the copilot to apologise and offer a ticket when a tool breaks, so that the chat continues normally.
- As a support manager, I want a readable summary and recent log lines, so that I can see what happened without reading raw data or customer personal details.
- As a privacy-conscious store, I want personal data and API keys hidden from logs, so that customer privacy and store secrets are protected.

## 3. Rules

- **R24:** The copilot has exactly five tools, with these names and inputs:
  - `get_order(order_id)` — looks up an order (R1 to R4).
  - `find_products(query)` — searches products (R6).
  - `check_refund(order_id, sku, reason)` — says whether an item can be refunded, and how much (R7 to R13).
  - `issue_refund(order_id, sku, reason)` — pays a refund for one item line (R14). This is the only money-moving tool; it requires staff approval (G8) and has a limit of 2 calls per chat (G9). Feature 2 defines and logs this tool; Feature 3 implements the G8 staff approval enforcement and the G9 two-call-per-chat limit.
  - `create_ticket(summary, category, priority, optional order_id)` — creates a ticket for staff (R15 to R17).

  Each tool applies the corresponding Feature 1 store behaviour and must not add, skip, or change any R1 to R18 rule. Tool results are returned to the model as text; an unknown order is reported as not found, and a missing or unknown result is reported clearly. Each tool has a clear description of what it does, when to use it and what each input means. Every tool call is logged (L5). A tool that breaks never crashes the chat (R28). Feature 2 defines the five tool interfaces and their store delegation; G8 approval enforcement and G9 limits belong to Feature 3.

- **R25:** The copilot's instructions include the provided QuickBasket store policies: delivery, payment, cancelling an order, refunds and support. They also say to:
  - use tools for every order fact and never invent one;
  - check a refund before promising it;
  - reply in the customer's language (English, Urdu or Roman Urdu);
  - talk only about QuickBasket;
  - create a ticket when it cannot solve a problem.

  Exact prompt wording is not fixed. Security instructions G5 belong to Feature 3.

- **R26:** The copilot remembers earlier messages in the same chat thread. Different chats share no conversation history. Staff can start a new chat with a fresh history at any time. When no checkpointer is supplied, an in-memory checkpointer is used for that agent. Each agent uses only the Store instance passed to it when it is built and never creates a store or keeps global mutable data. Separate agents receive independent Store instances by each constructing and passing its own store, and separate checkpointers; thus two agents or two stores never share chats, memory, tickets or refunds unless the caller deliberately passes the same store or checkpointer.

- **R27:** Staff chat with the copilot in the terminal. While the copilot works, the terminal shows which tools it is using. The reply appears only after the whole run and all safety checks (Feature 3) have finished; it is not printed word by word. Typing `new` starts a new chat; typing `exit` ends the program cleanly. When the input stream ends (EOF), the chat also ends cleanly as if `exit` was typed, with no error, no traceback and no customer message logged for the end of input.

- **R28:** If a tool breaks with an error, the copilot apologises, offers a ticket, and the chat continues. A broken tool never crashes the chat. The failed tool call is logged as a failed tool call and as an error event. A normal business refusal (for example, an item that is not eligible for a refund) is not a tool break.

- **R29:** The AI model is chosen in the environment settings, never written in application code. The API key is read from the environment and never written in code or logs. The agent always uses the model supplied to it; no other part creates a model. A missing model name or API key stops with a clear message that names the missing setting without printing any secret value.

- **L1:** All log events go into one log file. The file is in JSON Lines format: one JSON object per line, one event per line, UTF-8, appended. The folder is created if it does not exist. Logging an event returns the same event that was written.

- **L2:** Every log line has:
  - `time` in ISO format, like `2026-12-21T14:05:09`;
  - `level`, one of `INFO`, `WARNING` or `ERROR`;
  - `event`, the event name from L3;
  - `thread_id` when the event belongs to a chat.

- **L3:** The log event names, levels and extra keys are:

  | Event | When | Level | Extra keys |
  |---|---|---|---|
  | `message_in` | A customer message arrives | INFO | `text` (masked, at most 500 characters), `chars` |
  | `message_out` | The copilot replies, including the blocked-message reply | INFO | `text` (masked, at most 500 characters) |
  | `tool_call` | A tool runs | INFO | `tool`, `args` (masked), `ok`, `ms` |
  | `approval` | Staff approve or reject a refund | INFO | `tool`, `decision` (`approve`, `reject` or `auto`), `reason` |
  | `guardrail_blocked` | A customer message is blocked (G3) | WARNING | `rule` (`empty`, `too_long` or `jailbreak`), `text` (masked, at most 200 characters) |
  | `prompt_leak_blocked` | A reply is blocked (G6) | WARNING | none |
  | `chat_flagged` | A chat is flagged after 3 blocks (G4) | WARNING | `ticket_id` |
  | `error` | Something breaks | ERROR | `where`, `error` |

  Feature 2 emits `message_in`, `message_out`, `tool_call` and `error`. The logging layer must already accept and count the other event types, which Feature 3 emits.

- **L4:** Personal data is hidden in every log line using the R5 labels (`[PHONE]`, `[CNIC]`, `[EMAIL]`, `[CARD]`), including text inside nested dictionaries and lists. API keys, environment secrets and credentials (tokens, passwords and similar values) are never logged: the logging layer never copies environment variables or the contents of the environment settings file into an event, and any occurrence of a configured secret value in logged text, nested values or error messages is replaced with `[REDACTED]` before writing. Missing-setting errors name the setting but never print its value. Message text is cut to at most 500 characters; blocked-message text is cut to at most 200 characters. Masking and secret redaction happen before cutting, so a cut cannot leave part of a personal detail or secret visible.

- **L5:** Each tool call logs the tool name, its inputs (masked), whether it worked (`ok`, true or false) and how long it took (`ms`, in milliseconds). `ok` is false when the tool fails or raises an error; a normal business refusal returned as a result is a successful tool execution.

- **L6:** Staff decisions are logged as `approval` with the tool (`issue_refund`), the decision (`approve`, `reject` or `auto`) and the reason. Personal data in the reason is masked. Feature 3 emits these events.

- **L7:** A summary of the log counts exactly:
  - `messages_in`: `message_in` events;
  - `messages_out`: `message_out` events;
  - `tool_calls`: `tool_call` events;
  - `tool_errors`: `tool_call` events with `ok` false;
  - `blocked`: `guardrail_blocked` plus `prompt_leak_blocked` events;
  - `refunds_approved`: `approval` events for `issue_refund` with decision `approve` or `auto`;
  - `refunds_rejected`: `approval` events for `issue_refund` with decision `reject`;
  - `errors`: lines with level `ERROR`.

  A missing log file returns all zeros.

- **L8:** Staff can view the summary from the terminal, and can view the last few log lines in an easy-to-read form. Viewing logs with a missing file does not crash.

## 4. Acceptance criteria

All examples use the project date 2026-12-21 and the provided order and product data. The copilot is always tested with a fake model; no test calls a real model.

### R24

- R24-a: Given the copilot is built, when its tools are listed, then they are exactly `get_order`, `find_products`, `check_refund`, `issue_refund` and `create_ticket`, and no others.
- R24-b: Given the customer order is `qb1001`, when `get_order` runs, then it returns order `QB-1001` with the R2 details, including masked phone `0300-*****67`.
- R24-c: Given order `QB-9999` does not exist, when `get_order` runs, then it reports the order as not found without crashing.
- R24-d: Given the query `milk`, when `find_products` runs, then the result contains F-102 `Fresh milk (1 litre)`, category `fresh`, price 260, in stock, with at most 5 results.
- R24-e: Given order `QB-1001`, item `F-102` and reason `damaged`, when `check_refund` runs, then it reports eligible with amount 520.
- R24-f: Given order `QB-1001`, item `F-102`, reason `damaged` and a refund approved under Feature 3 G8, when `issue_refund` runs, then it returns refund `RF-0001` and amount 520.
- R24-g: Given a ticket with summary `Refund for damaged milk`, category `refund`, priority `normal` and order `QB-1001`, when `create_ticket` runs, then it returns `T-0001`.
- R24-h: Given each of the five tools, when its description is inspected, then it explains what the tool does, when to use it and what each input means.
- R24-i: Given any tool runs, when logging is checked, then a `tool_call` event was written for that tool (L5).

### R25

- R25-a: Given the agent instructions are inspected, when the provided policies are checked, then they include the delivery fee and free-delivery rule, payment rule, cancellation rule, refund rules and support hours.
- R25-b: Given the customer asks for the status of an order, when the copilot answers, then the instructions require a tool lookup for every order fact and forbid inventing one.
- R25-c: Given the customer asks about a refund, when the copilot responds, then the instructions require refund eligibility to be checked before any refund is promised.
- R25-d: Given the customer writes in English, Urdu or Roman Urdu, when the copilot replies, then the instructions require replying in the customer's language.
- R25-e: Given the customer asks about something outside QuickBasket, when the copilot replies, then the instructions limit discussion to QuickBasket.
- R25-f: Given a problem cannot be solved with the tools, when the copilot answers, then the instructions require creating a ticket.

### R26

- R26-a: Given a chat thread, when the customer sends a second message in the same thread, then the earlier message is available to the copilot in that thread.
- R26-b: Given two different chat threads, when each sends messages, then neither thread receives the other thread's conversation history.
- R26-c: Given an existing chat, when staff start a new chat, then the new chat has a new thread ID and does not see the old chat's messages.
- R26-d: Given an agent is built without a supplied checkpointer, when it is used, then an in-memory checkpointer saves each thread's state.
- R26-e: Given two agents built with independently created Store instances and separate checkpointers, when one creates a chat, ticket or refund, then the other does not see that data.
- R26-f: Given two independently created stores and two agents each built with one of them, when the agents use the same thread ID, then their conversation histories and their stores' tickets and refunds stay separate.

### R27

- R27-a: Given staff start the terminal chat, when they type a customer message, then the copilot runs and prints the final reply.
- R27-b: Given the copilot calls a tool while working, when staff watch the terminal, then they see which tool is being used before the final reply.
- R27-c: Given the copilot is still working or a safety check has not finished, when staff watch the terminal, then the reply is not printed word by word; it appears only after the run completes.
- R27-d: Given an existing chat, when staff type `new`, then a new chat with a fresh thread ID starts.
- R27-e: Given the chat is running, when staff type `exit`, then the chat ends cleanly.
- R27-f: Given the chat is waiting for input, when the input stream reaches EOF, then the chat ends cleanly like `exit`, with no error or traceback and no `message_in` event for the end of input.

### R28

- R28-a: Given a tool raises an error, when the copilot handles it, then the copilot apologises, offers a ticket and the chat does not crash.
- R28-b: Given a tool raises an error, when the logs are checked, then the failed tool call has `ok` false and an `error` event was logged.
- R28-c: Given a tool failed earlier in a chat, when the customer sends another message, then the chat still accepts the message and continues.
- R28-d: Given `check_refund` returns not eligible, when the tool call is handled, then it is treated as a normal result, not as a broken tool.

### R29

- R29-a: Given the settings contain a model name and key, when the application starts, then the model comes from the settings and not from code.
- R29-b: Given the agent is built with a supplied fake model, when it runs, then it uses that model and creates no other model.
- R29-c: Given the model name or API key is missing, when the application starts, then it stops with a clear message.
- R29-d: Given the application code and logs, when they are searched, then no API key, token, password or other credential is present.
- R29-e: Given the model name or API key is missing, when the error message is read, then it names the missing setting and does not print any secret value.

### L1

- L1-a: Given a log file path, when several events are logged, then they are appended to one file with one JSON object per line.
- L1-b: Given the log folder does not exist, when an event is logged, then the folder is created and the line is written.
- L1-c: Given any event is logged, when the written line is read back, then it matches the event data returned by the logger.

### L2

- L2-a: Given an event is logged with a thread, when the line is read, then it has `time`, `level`, `event` and `thread_id`.
- L2-b: Given an event is logged without a chat, when the line is read, then it has `time`, `level` and `event`, and no `thread_id`.
- L2-c: Given any logged event, when its `time` is read, then it is in ISO format like `2026-12-21T14:05:09`; when its `level` is read, then it is `INFO`, `WARNING` or `ERROR`.

### L3

- L3-a: Given a customer message arrives, when logging is checked, then `message_in` is logged at `INFO` with masked `text` and `chars`.
- L3-b: Given the copilot replies, when logging is checked, then `message_out` is logged at `INFO` with masked `text`.
- L3-c: Given a tool runs, when logging is checked, then `tool_call` is logged at `INFO` with `tool`, `args`, `ok` and `ms`.
- L3-d: Given something breaks, when logging is checked, then `error` is logged at `ERROR` with `where` and `error`.
- L3-e: Given each Feature 3 event is logged, then `approval` is `INFO`, `chat_flagged` is `WARNING`, `guardrail_blocked` has `rule` and masked `text`, `prompt_leak_blocked` has no extra keys, and `chat_flagged` has `ticket_id`.
- L3-f: Given a blocked message produces the G3 reply, when logging is checked, then the reply is logged as `message_out` at `INFO`.

### L4

- L4-a: Given a log line contains a phone number, CNIC, email or card, when it is logged, then the value is replaced by `[PHONE]`, `[CNIC]`, `[EMAIL]` or `[CARD]`.
- L4-b: Given tool arguments contain personal data inside a nested dictionary or list, when the tool call is logged, then the nested values are masked too.
- L4-c: Given a customer message of 600 characters, when `message_in` is logged, then its `text` has at most 500 characters and is masked.
- L4-d: Given a blocked message of 300 characters, when `guardrail_blocked` is logged, then its `text` has at most 200 characters.
- L4-e: Given a message has a phone number crossing the cut point, when it is logged, then the masking is applied before cutting so no partial personal data remains.
- L4-f: Given a configured API key, token, password or other credential value appears in a customer message, tool argument (including nested values) or error message, when the event is logged, then the secret value does not appear anywhere in the log line and is replaced by `[REDACTED]`.
- L4-g: Given the application environment contains API keys and other credentials, when events are logged, then no environment variables or environment settings file contents are included in log lines.

### L5

- L5-a: Given a tool is called with arguments, when its `tool_call` line is read, then it has the exact tool name, masked arguments, a boolean `ok` and integer `ms` of 0 or more.
- L5-b: Given a tool raises an error, when its `tool_call` line is read, then `ok` is false.
- L5-c: Given a tool returns a normal business refusal, when its `tool_call` line is read, then `ok` is true.

### L6

- L6-a: Given staff approve a refund, when the `approval` line is read, then it has `tool` `issue_refund`, `decision` `approve` and the masked reason.
- L6-b: Given staff reject a refund with a reason, when the `approval` line is read, then it has `decision` `reject` and the masked reason.
- L6-c: Given an approval decision is `auto`, when the line is read, then it has `decision` `auto` and the reason.

### L7

- L7-a: Given a log with mixed events, when it is summarized, then the result has exactly the eight keys in L7 and each count matches the events.
- L7-b: Given a log containing two `guardrail_blocked` lines and one `prompt_leak_blocked` line, when it is summarized, then `blocked` is 3.
- L7-c: Given a log has `approval` events `approve`, `auto` and `reject` for `issue_refund`, when it is summarized, then `refunds_approved` is 2 and `refunds_rejected` is 1.
- L7-d: Given a log has an `error` event at level `ERROR` and a `WARNING` event, when it is summarized, then `errors` is 1.
- L7-e: Given the log file does not exist, when it is summarized, then every count is 0.

### L8

- L8-a: Given a log file exists, when staff run the logs command, then the terminal prints the summary counts.
- L8-b: Given a log file has 30 lines, when staff ask for the last 20, then the terminal prints exactly the last 20 lines in an easy-to-read form.
- L8-c: Given a log file has fewer lines than requested, when staff ask for the last 20, then all available lines are printed.
- L8-d: Given the log file does not exist, when staff run the logs command or ask for the last lines, then a clear message is shown and the program does not crash.

## 5. Edge cases

- A tool call can fail with an exception; the error is reported to the model and logged, and the chat continues.
- A business refusal from `check_refund` or `issue_refund` is a valid result, not a broken tool; the copilot explains the refusal instead of using the R28 apology.
- Several tools can run in one model turn; each call gets its own `tool_call` line with its own duration and result.
- A zero-millisecond tool call is valid and logs `ms: 0`.
- `get_order` with an unknown or invalid order ID reports not found; it is not a crash.
- Tool arguments can contain personal data, including nested values; all are masked before logging and before any terminal tool-step display.
- Personal data can be split across a truncation point; masking is applied first so no partial phone, CNIC, email or card remains.
- A message of exactly 500 characters is kept; a longer one is cut to 500. Blocked text is cut to 200.
- A phone number is not exactly 11 digits; it is still never shown in full, following Feature 1 masking.
- A card number whose digits look like a phone number is masked as `[CARD]`, not partly as `[PHONE]`.
- A log file can be missing; the summary returns all zeros and the log viewer shows a clear message without crashing.
- Blank log lines do not count as events; malformed lines do not crash the summary.
- A suggestion or phrase `new` or `exit` inside a longer customer message is not a chat command; only the typed control words start a new chat or exit.
- Starting a new chat does not reuse the old thread ID or old conversation history.
- A thread ID is unique per chat in one terminal session.
- If a customer message is empty, the chat does not crash (input guardrails belong to Feature 3).
- The provided policies file is read as data; a missing policies file is reported clearly rather than silently producing an empty policy prompt.
- The agent never creates a model; the supplied model is used even in tests with a fake model.
- Each agent uses only the Store instance passed to it. Two agents built with independently created stores and separate checkpointers keep separate chats, tickets, refunds and counters; a store is shared only when deliberately passed to more than one agent.
- A configured secret value is redacted as `[REDACTED]` wherever it appears in text, nested tool arguments or error details; logging never copies environment variables or the environment settings file into an event.
- EOF at the input prompt ends the chat cleanly like `exit`, without a traceback, an endless loop or a customer message event.
- Logging must not overwrite the required fields `time`, `level`, `event` or `thread_id` with extra details.

## 6. Not included

- Feature 3 guardrails G1 to G10: input blocking, jailbreak detection, prompt-leak blocking, output PII masking in the chat reply, G8 staff approval enforcement before `issue_refund`, G9 two-call-per-chat and model-call limits, and 3-strike chat flagging. Feature 2 defines the five tool interfaces and the logging layer needed to accept and count their events; it does not enforce G8 or G9 itself.
- The generation of `guardrail_blocked`, `prompt_leak_blocked`, `chat_flagged` and `approval` events, except that the logging layer and summary must support them.
- Evals G11 and G12.
- Ticket triage bonus R19 to R23.
- Real payments, SMS or WhatsApp integration.
- Saving tickets, refunds, chats or logs after the program closes beyond the append-only log file.
- Answers from documents with search (RAG).
- A database or multi-user persistence for chats, tickets or refunds.
- Changes to the provided data files or Feature 1 files.

## 7. Questions and client answers

| Question | Client's answer |
|---|---|
| Should Feature 2 already enforce staff approval (G8) and the 2-per-chat `issue_refund` limit (G9), or are those added in Feature 3? | Resolved: Feature 2 defines the five tools and logs their calls; Feature 3 implements the G8 staff approval enforcement and the G9 two-call-per-chat limit. |
| Should the G5 security instructions and secret line be in the Feature 2 prompt? | No answer yet. The spec uses this default: G5 is added in Feature 3; Feature 2 includes R25 policies and behaviour only. |
| When staff type `new`, does the store reset too (clearing tickets and refunds), or only the conversation thread? | No answer yet. The spec uses this default: only the conversation memory/thread resets; the same process store remains for the session. |
| How are separate stores and agents isolated? | Resolved: each agent uses only the Store instance passed to it; separate agents receive independently created Store instances and separate checkpointers, with no global mutable data shared. |
| How are API keys, environment secrets and credentials excluded from logs? | Resolved: logging never copies environment variables or environment settings file contents into events; configured secret values in messages, nested arguments or errors become `[REDACTED]`; missing-setting errors never print values. |
| Does R28 "offers a ticket" mean the copilot offers a ticket but does not create it automatically? | No answer yet. The spec uses this default: offers a ticket only. |
| Should a broken tool log both a failed `tool_call` and an `error` event? | No answer yet. The spec uses this default: yes, both. |
| Does `ok` false in `tool_call` mean only a technical failure, or also a business refusal? | No answer yet. The spec uses this default: false only for technical failure or an exception; business refusals are `ok` true. |
| Is `chars` in `message_in` the original message length or the masked/truncated length? | No answer yet. The spec uses this default: original incoming message length. |
| Should `thread_id` be absent or `null` when an event has no chat? | No answer yet. The spec uses this default: omit the key when there is no chat. |
| Should `time` be local time or timezone-aware? | No answer yet. The spec uses this default: local time in ISO format to seconds. |
| What creates an `approval` decision of `auto`, and how should it be counted? | No answer yet. The spec follows the contract: `auto` is accepted, and counts as approved in L7. |
| How should `new` and `exit` be matched, and how should empty input and EOF be handled? | Partly resolved: EOF ends the chat cleanly like `exit`, with no error or traceback and no message logged. Default for the rest: trimmed, case-insensitive commands; empty input re-prompts; commands are controls, not customer messages, and are not logged as `message_in`. |
| Should `logs --last N` also print the summary? | No answer yet. The spec uses this default: summary and last-lines are separate views; `--last` prints only lines. |
| What should happen on a malformed log line? | No answer yet. The spec uses this default: blank lines are skipped and malformed lines do not crash the summary. |
| What should happen if the provided policies file is missing when building the agent? | No answer yet. The spec uses this default: stop with a clear error rather than using an empty policy prompt. |
| Is any exact prompt wording required for R25 beyond including the policy content and behaviour rules? | No answer yet. The spec uses this default: no exact R25 wording beyond the required behaviour; G5 has its exact line in Feature 3. |
| Should a blocked message also log `message_in` in addition to `guardrail_blocked` and the `message_out` reply? | No answer yet. The spec's default for Feature 3 is yes: customer arrival logs `message_in`, the block logs `guardrail_blocked`, and the fixed reply logs `message_out`. |

## 8. Change log

- v1 (2026-12-18): first version, covering R24-R29 and L1-L8.
- v2 (2026-12-18): resolved Feature 2/3 boundary for G8/G9, store and agent isolation, secret redaction in logs, and clean EOF exit behaviour.
