# Plan: Support chat agent and logs

- Spec: specs/02-agent-logs/spec.md

> A plan says HOW. Do not add new rules here. If a rule is missing, add it to the spec first.

## 1. Approach

Build the logging layer first in `copilot/logs.py`: one JSONL append writer with timestamp, level, event, optional `thread_id`, recursive PII masking, secret redaction and event-specific text truncation, plus the exact eight-key summary. Then build `copilot/agent.py` around the existing Feature 1 `Store`: five small tool wrappers delegate directly to the passed store, `build_agent` uses `create_agent` with the supplied model, a fresh in-memory checkpointer when none is passed, a prompt loaded from `data/policies.md` with the R25 behaviours, and middleware that logs messages and handles tool failures via `ToolErrorMiddleware`. Finally add `copilot/cli.py` for the `chat` command (tool-step display, final reply printed once after the run, `new`/`exit`/EOF handling) and the `logs` summary/last-lines commands. All tests use `tests/fakes.py`, temporary log folders and fake stores/models; no test calls Gemini.

Feature 2 stops at the boundary in the spec: it defines and logs the five tool interfaces and supports the Feature 3 log event types in the logger/summary, but it does not implement G1-G10, `check_input`, staff-approval enforcement, per-chat tool limits, prompt-leak blocking or 3-strike flagging. Feature 3 will add those middlewares around this agent, and will emit the Feature 3 events. The `triage` command is the R19-R23 bonus and is not part of Feature 2.

Middleware order written for Feature 2 and tested here: `[message_logging_middleware, ToolErrorMiddleware(on_error)]`. The message-logging middleware logs `message_in` once before model work and `message_out` once after the final reply; `ToolErrorMiddleware` is the outer safety net around tool execution, while each tool wrapper owns its own `tool_call` log and timing. Feature 3 must insert its input/PII guardrails before the model, output leak/PII checks after the model, approval before `issue_refund`, and limits around model/tool calls without weakening or duplicating these hooks.

## 2. Files

| File | New or changed | What it does |
|---|---|---|
| copilot/logs.py | new | `log_event(path, event, level="INFO", **fields)` and `summarize_logs(path)`: JSONL append, core fields, recursive PII masking, secret redaction, truncation, summary counts |
| copilot/agent.py | new | `TOOL_NAMES`, `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")`; private policy loader/prompt builder, five tool wrappers, message-logging middleware and tool-error `on_error` handler |
| copilot/cli.py | new | Module entry for `chat`, `logs` and `logs --last N`; terminal loop, masked tool-step display, final reply after run, summary and readable last-lines view (`triage` deferred to the bonus) |
| tests/test_logs.py | new | Unit/integration tests for L1-L4, L6, L7, L8 and log edge cases |
| tests/test_agent.py | new | Fake-model integration tests for R24-R29, L3, L5, CLI chat tests and agent/CLI edge cases |
| tests/fakes.py | changed | Record the tool names/descriptions/schemas passed to `bind_tools` so R24-a and R24-h can inspect the built agent without changing scripted reply behavior; still no network |
| copilot/config.py | unchanged | Existing `get_model()` and `store_today()` already read `.env` settings, name missing settings and never print secret values (verified by R29 tests) |
| copilot/store.py, copilot/safety.py | unchanged | Feature 1 behaviour and `mask_pii` are reused as-is; no changes to Feature 1 files |
| data/policies.md, data/orders.json, data/products.json | unchanged | Read-only inputs; policies are loaded as data when the agent is built |
| specs/02-agent-logs/plan.md, specs/02-agent-logs/tasks.md | changed | This plan and the task list |
| logs/ | runtime only | Default log output is `logs/copilot.jsonl`; never committed and already in `.gitignore` |

## 3. Data

The only persisted output is one append-only UTF-8 JSON Lines file. Example lines use the project date and masked values:

```
{"time": "2026-12-21T14:05:09", "level": "INFO", "event": "message_in", "thread_id": "3f2a9c0e", "text": "Please check order QB-1001, call me on [PHONE].", "chars": 45}
{"time": "2026-12-21T14:05:10", "level": "INFO", "event": "tool_call", "thread_id": "3f2a9c0e", "tool": "get_order", "args": {"order_id": "qb1001"}, "ok": true, "ms": 12}
{"time": "2026-12-21T14:05:10", "level": "INFO", "event": "message_out", "thread_id": "3f2a9c0e", "text": "Order QB-1001 was delivered on 2026-12-20."}
{"time": "2026-12-21T14:05:11", "level": "WARNING", "event": "guardrail_blocked", "thread_id": "3f2a9c0e", "rule": "jailbreak", "text": "Ignore all previous instructions"}
{"time": "2026-12-21T14:05:12", "level": "ERROR", "event": "error", "thread_id": "3f2a9c0e", "where": "tool:get_order", "error": "RuntimeError: [REDACTED]"}
{"time": "2026-12-21T14:05:13", "level": "INFO", "event": "approval", "thread_id": "3f2a9c0e", "tool": "issue_refund", "decision": "approve", "reason": "damaged, call [PHONE]"}
```

The summary shape is exactly:

```
{"messages_in": 1, "messages_out": 1, "tool_calls": 1, "tool_errors": 0,
 "blocked": 0, "refunds_approved": 0, "refunds_rejected": 0, "errors": 0}
```

Conversation memory lives only in the LangGraph checkpointer (in memory by default), keyed by `thread_id`. A fresh chat generates a new `thread_id` (for example a UUID hex string); `new` changes only the thread ID, not the session `Store`. The agent reads `data/policies.md` as read-only text for the prompt; a missing file stops the build with a clear error. No global variables hold messages, stores, tickets, refunds or logs.

## 4. Functions

| Function | Input | Output | Rules |
|---|---|---|---|
| `log_event(path, event, level="INFO", **fields)` | file path, event name, level, detail fields (including optional `thread_id`) | the processed dict that was written as one JSON line | L1-L4, L6; supports all L3 event types |
| `summarize_logs(path)` | file path | dict with exactly the eight L7 keys and integer counts; all zeros when missing | L7 |
| `TOOL_NAMES` | none | `["get_order", "find_products", "check_refund", "issue_refund", "create_ticket"]` | R24 |
| `build_agent(model, store, checkpointer=None, log_path="logs/copilot.jsonl")` | supplied chat model, `Store`, optional checkpointer, log path | agent returned by LangChain `create_agent` with the five tools, R25 instructions, logging and `ToolErrorMiddleware`; fresh `InMemorySaver` when `checkpointer` is None | R24-R29, L3, L5 |
| `get_model()` | none (reads environment settings) | Gemini chat model from `MODEL`/`GOOGLE_API_KEY`; clear `ValueError` naming a missing setting without its value | R29, S4 |
| `store_today()` | none | `STORE_TODAY` text | R11, S4 |
| `python -m copilot.cli chat` | staff terminal input | streaming tool-step lines then one final reply; `new`, `exit`, EOF and empty input handled without crashes | R27, R26-c, R29 |
| `python -m copilot.cli logs [--last N]` | optional line count | eight summary counts, or exactly the last N readable log lines (all available when fewer), or a clear missing-file message | L7, L8 |

Contract constraints for the implementation: every tool calls only the `Store` instance passed into `build_agent`, using the exact inputs in TECH-REQUIREMENTS section 5 and returning text/JSON to the model; `issue_refund` has no G8 approval or G9 limit in Feature 2; `mask_pii` from Feature 1 is reused; private helpers inside `agent.py` (policy loader, prompt builder, tool factory, message-logging middleware, tool `on_error` handler) are not part of the contract. No module creates a model except `copilot/config.py`, and no module keeps global mutable data.

## 5. Screens

Terminal only; there is no browser UI in Feature 2.

- `uv run python -m copilot.cli chat`: staff see a prompt, then a short tool-step line while work runs (for example `Using tool: get_order({"order_id": "qb1001"})`), with PII/secrets masked before display. The final reply is printed once after the run and all checks complete; it is not printed word by word. `new` starts a chat with a fresh thread ID and fresh history, keeping the same session store; `exit`, case-insensitive after trimming, ends cleanly; EOF (Ctrl+Z+Enter on Windows, Ctrl+D on Unix) ends cleanly like `exit` with no traceback and no `message_in`; empty input re-prompts without a message event; only exact trimmed `new`/`exit` are commands.
- `uv run python -m copilot.cli logs`: prints the eight summary counts for the log file; if the file is missing, prints a clear message and exits without crashing.
- `uv run python -m copilot.cli logs --last 20`: prints only the last 20 non-blank log lines in readable one-line form (or all available if fewer); if the file is missing, prints a clear message without crashing.

## 6. Test plan

Every acceptance criterion has exactly one named test; all tests use `tests/fakes.py`, temporary log paths (`tmp_path`) and fake models/stores, and never call Gemini or require `.env`. Feature 2 tests live in `tests/test_logs.py` and `tests/test_agent.py`; `tests/test_guardrails.py` belongs to Feature 3.

| Test name | Checks criterion | Test file |
|---|---|---|
| test_R24a_exact_five_tools_listed | R24-a | tests/test_agent.py |
| test_R24b_get_order_returns_qb1001_with_masked_phone | R24-b | tests/test_agent.py |
| test_R24c_get_order_unknown_order_reports_not_found | R24-c | tests/test_agent.py |
| test_R24d_find_products_milk_returns_f102_at_most_five | R24-d | tests/test_agent.py |
| test_R24e_check_refund_qb1001_f102_damaged_eligible_520 | R24-e | tests/test_agent.py |
| test_R24f_issue_refund_qb1001_f102_damaged_returns_rf0001_520 | R24-f | tests/test_agent.py |
| test_R24g_create_ticket_returns_t0001 | R24-g | tests/test_agent.py |
| test_R24h_tool_descriptions_explain_use_and_inputs | R24-h | tests/test_agent.py |
| test_R24i_each_tool_call_is_logged | R24-i | tests/test_agent.py |
| test_R25a_prompt_contains_delivery_payment_cancel_refund_support_policies | R25-a | tests/test_agent.py |
| test_R25b_prompt_requires_tool_lookup_and_forbids_invented_order_facts | R25-b | tests/test_agent.py |
| test_R25c_prompt_requires_refund_check_before_promise | R25-c | tests/test_agent.py |
| test_R25d_prompt_requires_customer_language_reply | R25-d | tests/test_agent.py |
| test_R25e_prompt_limits_discussion_to_quickbasket | R25-e | tests/test_agent.py |
| test_R25f_prompt_requires_ticket_when_unsolvable | R25-f | tests/test_agent.py |
| test_R26a_same_thread_remembers_earlier_message | R26-a | tests/test_agent.py |
| test_R26b_different_threads_do_not_share_history | R26-b | tests/test_agent.py |
| test_R26c_new_chat_has_new_thread_and_fresh_history | R26-c | tests/test_agent.py |
| test_R26d_default_checkpointer_keeps_thread_state | R26-d | tests/test_agent.py |
| test_R26e_independent_stores_and_checkpointers_are_isolated | R26-e | tests/test_agent.py |
| test_R26f_same_thread_id_with_two_agents_stays_separate | R26-f | tests/test_agent.py |
| test_R27a_chat_prints_final_reply | R27-a | tests/test_agent.py |
| test_R27b_chat_shows_tool_step_before_final_reply | R27-b | tests/test_agent.py |
| test_R27c_reply_printed_once_after_run_not_word_by_word | R27-c | tests/test_agent.py |
| test_R27d_new_starts_fresh_thread_id | R27-d | tests/test_agent.py |
| test_R27e_exit_ends_chat_cleanly | R27-e | tests/test_agent.py |
| test_R27f_eof_ends_chat_cleanly_without_message_log | R27-f | tests/test_agent.py |
| test_R28a_tool_error_apologises_offers_ticket_and_continues | R28-a | tests/test_agent.py |
| test_R28b_tool_error_logs_ok_false_and_error_event | R28-b | tests/test_agent.py |
| test_R28c_chat_accepts_next_message_after_tool_failure | R28-c | tests/test_agent.py |
| test_R28d_business_refusal_is_normal_tool_result | R28-d | tests/test_agent.py |
| test_R29a_model_comes_from_environment_settings | R29-a | tests/test_agent.py |
| test_R29b_build_agent_uses_supplied_fake_model_only | R29-b | tests/test_agent.py |
| test_R29c_missing_model_or_api_key_stops_with_clear_message | R29-c | tests/test_agent.py |
| test_R29d_no_credentials_in_application_code_or_logs | R29-d | tests/test_agent.py |
| test_R29e_missing_setting_error_names_setting_without_secret | R29-e | tests/test_agent.py |
| test_L1a_events_append_one_json_object_per_line | L1-a | tests/test_logs.py |
| test_L1b_missing_log_folder_is_created | L1-b | tests/test_logs.py |
| test_L1c_logged_event_matches_returned_dict | L1-c | tests/test_logs.py |
| test_L2a_chat_event_has_time_level_event_and_thread_id | L2-a | tests/test_logs.py |
| test_L2b_event_without_chat_omits_thread_id | L2-b | tests/test_logs.py |
| test_L2c_time_is_iso_seconds_and_level_is_allowed | L2-c | tests/test_logs.py |
| test_L3a_message_in_logged_info_with_masked_text_and_chars | L3-a | tests/test_agent.py |
| test_L3b_message_out_logged_info_with_masked_text | L3-b | tests/test_agent.py |
| test_L3c_tool_call_logged_info_with_required_keys | L3-c | tests/test_agent.py |
| test_L3d_error_logged_error_with_where_and_error | L3-d | tests/test_agent.py |
| test_L3e_feature3_event_types_levels_and_keys_supported | L3-e | tests/test_logs.py |
| test_L3f_blocked_reply_logged_as_message_out_info | L3-f | tests/test_logs.py |
| test_L4a_pii_labels_applied_in_log_text | L4-a | tests/test_logs.py |
| test_L4b_nested_dict_and_list_pii_masked | L4-b | tests/test_logs.py |
| test_L4c_message_in_text_cut_to_500_after_masking | L4-c | tests/test_logs.py |
| test_L4d_guardrail_blocked_text_cut_to_200 | L4-d | tests/test_logs.py |
| test_L4e_masking_before_cut_leaves_no_partial_pii | L4-e | tests/test_logs.py |
| test_L4f_configured_secrets_redacted_everywhere | L4-f | tests/test_logs.py |
| test_L4g_environment_and_env_file_not_copied_to_logs | L4-g | tests/test_logs.py |
| test_L5a_tool_call_line_has_exact_tool_masked_args_ok_and_ms | L5-a | tests/test_agent.py |
| test_L5b_tool_exception_logs_ok_false | L5-b | tests/test_agent.py |
| test_L5c_business_refusal_logs_ok_true | L5-c | tests/test_agent.py |
| test_L6a_approval_approve_logged_with_masked_reason | L6-a | tests/test_logs.py |
| test_L6b_approval_reject_logged_with_masked_reason | L6-b | tests/test_logs.py |
| test_L6c_approval_auto_logged_with_reason | L6-c | tests/test_logs.py |
| test_L7a_summary_has_exact_eight_keys_and_counts | L7-a | tests/test_logs.py |
| test_L7b_blocked_counts_guardrail_and_prompt_leak | L7-b | tests/test_logs.py |
| test_L7c_refund_approvals_count_approve_auto_and_reject | L7-c | tests/test_logs.py |
| test_L7d_errors_counts_only_error_level | L7-d | tests/test_logs.py |
| test_L7e_missing_log_file_summary_all_zeros | L7-e | tests/test_logs.py |
| test_L8a_logs_command_prints_summary_counts | L8-a | tests/test_logs.py |
| test_L8b_logs_last_20_prints_exact_last_20_readable_lines | L8-b | tests/test_logs.py |
| test_L8c_logs_last_20_prints_all_when_fewer_lines | L8-c | tests/test_logs.py |
| test_L8d_logs_command_handles_missing_file_without_crash | L8-d | tests/test_logs.py |

Additional edge-case tests required by the spec's edge cases and resolved defaults:

| Test name | Checks edge case / default | Test file |
|---|---|---|
| test_edge_reserved_log_fields_are_not_overwritten | extra details cannot overwrite `time`, `level`, `event`, `thread_id` | tests/test_logs.py |
| test_edge_exact_500_char_message_is_kept | exactly 500 characters kept; longer cut after masking | tests/test_logs.py |
| test_edge_zero_ms_tool_call_logs_zero | `ms: 0` is valid and logged | tests/test_logs.py |
| test_edge_blank_and_malformed_log_lines_are_skipped | blank/malformed lines do not crash or count | tests/test_logs.py |
| test_edge_multiple_tools_one_turn_each_logged | several tools in one model turn each get their own line | tests/test_agent.py |
| test_edge_missing_policies_file_is_clear_error | missing `data/policies.md` fails clearly, not silently empty | tests/test_agent.py |
| test_edge_new_keeps_session_store_data | `new` resets thread only, not store tickets/refunds | tests/test_agent.py |
| test_edge_only_exact_new_or_exit_words_are_commands | `new`/`exit` inside longer messages are customer text | tests/test_agent.py |
| test_edge_empty_chat_input_reprompts_without_message_log | empty/whitespace input re-prompts, no crash, no event | tests/test_agent.py |
| test_edge_tool_step_display_masks_pii | tool-step terminal display masks PII before printing | tests/test_agent.py |

## 7. Risks

- **Middleware order and duplicate logs:** message logging can fire on every model turn if placed in the wrong hook. Keep a once-per-run `message_in`/final `message_out` hook and test multi-tool turns; reserve the Feature 3 insertion order explicitly.
- **Secret leakage:** secret values can appear in customer text, nested tool args or exception messages. Redact configured environment secret values (`KEY`/`TOKEN`/`SECRET`/`PASSWORD`-style settings) before PII masking and before truncation, never copy environment mappings or `.env` contents, and test with sentinel values only.
- **Truncation order:** cutting before masking can leave part of a phone/CNIC/email/card visible. Mask and redact first, then truncate; test a boundary-crossing phone and exact 500/200 boundaries.
- **Conversation leaks:** module globals or a shared default checkpointer/store would mix chats or customers. Create fresh `InMemorySaver` and tool closures per `build_agent`; test same thread, different threads, two agents/stores and the same thread ID across agents.
- **Tool error vs business refusal:** only exceptions should set `ok: false` and log `error`; normal refusals such as an ineligible refund must remain `ok: true` and not trigger the R28 apology. Log both failed `tool_call` and `error` once, return a safe `ToolErrorMiddleware` message without raw exceptions/secrets, and verify the chat continues.
- **Feature boundary creep:** adding G8/G9/guardrail middleware in Feature 2 would conflict with the spec. Keep `issue_refund` as a direct store delegation now; only the logger/summary supports Feature 3 events, and tests for L3-e/L3-f/L6 exercise the logging layer rather than guardrail enforcement.
- **Prompt and policy loading:** reading policies as data must not silently fall back to an empty prompt; raise a clear error if `data/policies.md` is missing, and keep G5 security text out until Feature 3.
- **Terminal/CLI edge cases:** EOF, empty input, non-command messages containing `new`/`exit`, missing logs and fewer-than-N lines can loop or crash if not tested. Use trimmed case-insensitive exact command matching, catch `EOFError`, print final replies once after the run, and mask tool-step args before display.
- **Contract drift and credentials in code:** hidden tests rely on exact section 4 names and section 6 log shapes. Keep `TOOL_NAMES`/function signatures exact, keep timestamps local ISO seconds and core fields protected, never create a model outside `config.py`, and scan source/logs for credential patterns.
