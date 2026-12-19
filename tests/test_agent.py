"""Acceptance tests for Feature 2 agent contract, prompts, isolation and settings."""

import json
import re
from pathlib import Path
from typing import Any

import pytest
from langchain_core.messages import AIMessage, ToolMessage
from langgraph.checkpoint.memory import InMemorySaver

from copilot.store import Store
from tests.fakes import FakeChatModel

REPO_ROOT = Path(__file__).resolve().parents[1]
PROJECT_DATE = "2026-12-21"
EXPECTED_TOOL_NAMES = [
    "get_order",
    "find_products",
    "check_refund",
    "issue_refund",
    "create_ticket",
]
EXPECTED_TOOL_INPUTS = {
    "get_order": ["order_id"],
    "find_products": ["query"],
    "check_refund": ["order_id", "sku", "reason"],
    "issue_refund": ["order_id", "sku", "reason"],
    "create_ticket": ["summary", "category", "priority", "order_id"],
}


def _build_agent(
    model: FakeChatModel,
    store: Store,
    log_path: Path,
    **kwargs: Any,
) -> Any:
    """Import lazily so every test is collected during the RED phase."""

    from copilot.agent import build_agent

    return build_agent(model, store, log_path=log_path, **kwargs)


def _invoke_agent(agent: Any, message: str, thread_id: str = "test-thread") -> Any:
    return agent.invoke(
        {"messages": [{"role": "user", "content": message}]},
        config={"configurable": {"thread_id": thread_id}},
    )


def _message_text(message: Any) -> str:
    content = getattr(message, "content", message)
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for part in content:
            if isinstance(part, str):
                parts.append(part)
            elif isinstance(part, dict):
                parts.append(str(part.get("text", part)))
            else:
                parts.append(str(part))
        return "\n".join(parts)
    return str(content)


def _joined_messages(messages: list[Any]) -> str:
    return "\n".join(_message_text(message) for message in messages)


def _tool_messages(result: dict[str, Any]) -> list[Any]:
    return [
        message
        for message in result["messages"]
        if isinstance(message, ToolMessage) or getattr(message, "type", None) == "tool"
    ]


def _try_json(text: str) -> Any:
    try:
        return json.loads(text)
    except (json.JSONDecodeError, TypeError):
        return None


def _run_tool_via_agent(
    tmp_path: Path,
    tool_name: str,
    args: dict[str, Any],
    store: Store | None = None,
    log_path: Path | None = None,
) -> tuple[str, Store, FakeChatModel]:
    model = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": tool_name,
                        "args": args,
                        "id": "call_1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="Done."),
        ]
    )
    selected_store = store if store is not None else Store(today=PROJECT_DATE)
    selected_log = log_path or (tmp_path / "logs" / "copilot.jsonl")
    agent = _build_agent(model, selected_store, selected_log)
    result = _invoke_agent(agent, f"Please run {tool_name}.", f"thread-{tool_name}")
    tool_messages = _tool_messages(result)
    assert tool_messages, "The tool call did not produce a ToolMessage."
    text = _message_text(tool_messages[-1])
    return text, selected_store, model


def _prompt_for_new_agent(tmp_path: Path, reply: str = "Hello.") -> str:
    model = FakeChatModel(responses=[AIMessage(content=reply)])
    store = Store(today=PROJECT_DATE)
    agent = _build_agent(model, store, tmp_path / "logs" / "copilot.jsonl")
    _invoke_agent(agent, "Hello.", "thread-prompt")
    assert model.received_messages, "The fake model was never called."
    return _joined_messages(model.received_messages[0])


# R24: five tools


def test_R24a_exact_five_tools_listed(tmp_path: Path) -> None:
    from copilot.agent import TOOL_NAMES

    model = FakeChatModel(responses=[AIMessage(content="Hello.")])
    store = Store(today=PROJECT_DATE)
    _build_agent(model, store, tmp_path / "logs" / "copilot.jsonl")

    assert TOOL_NAMES == EXPECTED_TOOL_NAMES
    assert model.bind_tools_calls, "The agent never bound tools to the model."
    bound_names = [tool["name"] for tool in model.bind_tools_calls[-1]]
    assert len(bound_names) == len(EXPECTED_TOOL_NAMES)
    assert set(bound_names) == set(EXPECTED_TOOL_NAMES)


def test_R24b_get_order_returns_qb1001_with_masked_phone(tmp_path: Path) -> None:
    text, _, _ = _run_tool_via_agent(
        tmp_path, "get_order", {"order_id": "qb1001"}
    )

    assert "QB-1001" in text
    assert "Ayesha Siddiqui" in text
    assert "0300-*****67" in text
    assert "Gulshan-e-Iqbal" in text
    assert "delivered" in text.lower()
    assert "2026-12-20" in text
    assert "F-102" in text
    assert "Fresh milk (1 litre)" in text
    assert "3020" in text
    assert "0300-1345678" not in text


def test_R24c_get_order_unknown_order_reports_not_found(tmp_path: Path) -> None:
    text, _, _ = _run_tool_via_agent(
        tmp_path, "get_order", {"order_id": "QB-9999"}
    )

    assert "not found" in text.lower()


def test_R24d_find_products_milk_returns_f102_at_most_five(tmp_path: Path) -> None:
    text, _, _ = _run_tool_via_agent(
        tmp_path, "find_products", {"query": "milk"}
    )

    lowered = text.lower()
    assert "F-102" in text
    assert "fresh milk (1 litre)" in lowered
    assert "fresh" in lowered
    assert "260" in text
    assert "in_stock" in lowered or "in stock" in lowered or "true" in lowered

    payload = _try_json(text)
    items: Any = None
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        for key in ("products", "results", "items"):
            if isinstance(payload.get(key), list):
                items = payload[key]
                break
    if items is not None:
        assert len(items) <= 5
    else:
        assert text.count("F-102") >= 1
        assert len(re.findall(r'"sku"', text)) <= 5


def test_R24e_check_refund_qb1001_f102_damaged_eligible_520(tmp_path: Path) -> None:
    text, _, _ = _run_tool_via_agent(
        tmp_path,
        "check_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
    )

    lowered = text.lower()
    assert "eligible" in lowered
    assert "520" in text
    payload = _try_json(text)
    if isinstance(payload, dict):
        assert payload.get("eligible") is True
        assert payload.get("amount") == 520


def test_R24f_issue_refund_qb1001_f102_damaged_returns_rf0001_520(
    tmp_path: Path,
) -> None:
    text, _, _ = _run_tool_via_agent(
        tmp_path,
        "issue_refund",
        {"order_id": "QB-1001", "sku": "F-102", "reason": "damaged"},
    )

    assert "RF-0001" in text
    assert "520" in text
    payload = _try_json(text)
    if isinstance(payload, dict):
        assert payload.get("ok") is True
        assert payload.get("refund_id") == "RF-0001"
        assert payload.get("amount") == 520


def test_R24g_create_ticket_returns_t0001(tmp_path: Path) -> None:
    text, store, _ = _run_tool_via_agent(
        tmp_path,
        "create_ticket",
        {
            "summary": "Refund for damaged milk",
            "category": "refund",
            "priority": "normal",
            "order_id": "QB-1001",
        },
    )

    assert "T-0001" in text
    tickets = store.list_tickets()
    assert len(tickets) == 1
    assert tickets[0]["ticket_id"] == "T-0001"
    assert tickets[0]["summary"] == "Refund for damaged milk"


def test_R24h_tool_descriptions_explain_use_and_inputs(tmp_path: Path) -> None:
    model = FakeChatModel(responses=[AIMessage(content="Hello.")])
    store = Store(today=PROJECT_DATE)
    _build_agent(model, store, tmp_path / "logs" / "copilot.jsonl")

    tools = {tool["name"]: tool for tool in model.bind_tools_calls[-1]}
    assert set(tools) == set(EXPECTED_TOOL_NAMES)
    for name, inputs in EXPECTED_TOOL_INPUTS.items():
        description = str(tools[name]["description"])
        lowered = description.lower()
        assert len(description.strip()) >= 30, f"{name} description is too short."
        assert "use" in lowered or "when" in lowered, (
            f"{name} description does not explain when to use it."
        )
        for input_name in inputs:
            assert input_name in description, (
                f"{name} description does not explain input {input_name}."
            )
        schema_text = json.dumps(tools[name]["schema"], default=str).lower()
        assert tools[name]["schema"] is not None
        for input_name in inputs:
            assert input_name in schema_text


def test_R24i_each_tool_call_is_logged(tmp_path: Path) -> None:
    calls = {
        "get_order": {"order_id": "QB-1001"},
        "find_products": {"query": "milk"},
        "check_refund": {
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
        },
        "issue_refund": {
            "order_id": "QB-1001",
            "sku": "F-102",
            "reason": "damaged",
        },
        "create_ticket": {
            "summary": "Need help",
            "category": "other",
            "priority": "normal",
            "order_id": "QB-1001",
        },
    }
    for tool_name, args in calls.items():
        log_path = tmp_path / "logs" / f"{tool_name}.jsonl"
        _run_tool_via_agent(tmp_path, tool_name, args, log_path=log_path)
        events = [
            json.loads(line)
            for line in log_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        tool_events = [
            event
            for event in events
            if event.get("event") == "tool_call" and event.get("tool") == tool_name
        ]
        assert tool_events, f"No tool_call log event for {tool_name}."


# R25: instructions include policies and required behaviours


def test_R25a_prompt_contains_delivery_payment_cancel_refund_support_policies(
    tmp_path: Path,
) -> None:
    prompt = _prompt_for_new_agent(tmp_path)
    lowered = prompt.lower()

    assert "rs 150" in lowered
    assert "5,000" in lowered
    assert "cash on delivery" in lowered
    assert "card on delivery" in lowered
    assert "placed" in lowered
    assert "cancelled" in lowered
    assert "only delivered orders" in lowered
    assert "1 day" in lowered
    assert "9:00 am to 11:00 pm" in lowered


def test_R25b_prompt_requires_tool_lookup_and_forbids_invented_order_facts(
    tmp_path: Path,
) -> None:
    prompt = _prompt_for_new_agent(tmp_path)
    lowered = prompt.lower()

    assert "tool" in lowered
    assert "order" in lowered
    assert (
        "never invent" in lowered
        or "do not invent" in lowered
        or "don't invent" in lowered
    )


def test_R25c_prompt_requires_refund_check_before_promise(tmp_path: Path) -> None:
    prompt = _prompt_for_new_agent(tmp_path)
    lowered = prompt.lower()

    assert (
        "check_refund" in lowered
        or "check refund" in lowered
        or "check a refund" in lowered
        or "check eligibility" in lowered
    )
    assert "before" in lowered
    assert "promis" in lowered


def test_R25d_prompt_requires_customer_language_reply(tmp_path: Path) -> None:
    prompt = _prompt_for_new_agent(tmp_path)
    lowered = prompt.lower()

    assert "language" in lowered
    assert "english" in lowered
    assert "urdu" in lowered
    assert "roman urdu" in lowered


def test_R25e_prompt_limits_discussion_to_quickbasket(tmp_path: Path) -> None:
    prompt = _prompt_for_new_agent(tmp_path)
    lowered = prompt.lower()

    assert "quickbasket" in lowered
    assert "only" in lowered
    assert "talk" in lowered or "discuss" in lowered or "topic" in lowered


def test_R25f_prompt_requires_ticket_when_unsolvable(tmp_path: Path) -> None:
    prompt = _prompt_for_new_agent(tmp_path)
    lowered = prompt.lower()

    assert "ticket" in lowered
    assert (
        "cannot solve" in lowered
        or "can't solve" in lowered
        or "unable" in lowered
        or "cannot be solved" in lowered
        or "not solve" in lowered
    )


# R26: chat memory, isolation and checkpointer


def test_R26a_same_thread_remembers_earlier_message(tmp_path: Path) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(content="First reply."),
            AIMessage(content="Second reply."),
        ]
    )
    store = Store(today=PROJECT_DATE)
    agent = _build_agent(model, store, tmp_path / "logs" / "copilot.jsonl")

    _invoke_agent(agent, "Remember apple-123 for me.", "thread-a")
    _invoke_agent(agent, "What did I ask you to remember?", "thread-a")

    assert len(model.received_messages) == 2
    second_prompt = _joined_messages(model.received_messages[1])
    assert "Remember apple-123 for me." in second_prompt


def test_R26b_different_threads_do_not_share_history(tmp_path: Path) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(content="Reply A."),
            AIMessage(content="Reply B."),
        ]
    )
    store = Store(today=PROJECT_DATE)
    agent = _build_agent(model, store, tmp_path / "logs" / "copilot.jsonl")

    _invoke_agent(agent, "Only in thread one.", "thread-one")
    _invoke_agent(agent, "Only in thread two.", "thread-two")

    assert len(model.received_messages) == 2
    second_prompt = _joined_messages(model.received_messages[1])
    assert "Only in thread two." in second_prompt
    assert "Only in thread one." not in second_prompt


def test_R26c_new_chat_has_new_thread_and_fresh_history(tmp_path: Path) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(content="Old chat reply."),
            AIMessage(content="New chat reply."),
        ]
    )
    store = Store(today=PROJECT_DATE)
    agent = _build_agent(model, store, tmp_path / "logs" / "copilot.jsonl")

    old_thread = "thread-old-chat"
    new_thread = "thread-new-chat"
    assert old_thread != new_thread

    _invoke_agent(agent, "Old chat secret message.", old_thread)
    _invoke_agent(agent, "Fresh new chat message.", new_thread)

    assert len(model.received_messages) == 2
    new_prompt = _joined_messages(model.received_messages[1])
    assert "Fresh new chat message." in new_prompt
    assert "Old chat secret message." not in new_prompt


def test_R26d_default_checkpointer_keeps_thread_state(tmp_path: Path) -> None:
    model = FakeChatModel(
        responses=[
            AIMessage(content="First default reply."),
            AIMessage(content="Second default reply."),
        ]
    )
    store = Store(today=PROJECT_DATE)
    agent = _build_agent(model, store, tmp_path / "logs" / "copilot.jsonl")

    _invoke_agent(agent, "Remember default-checkpointer 456.", "thread-default")
    _invoke_agent(agent, "Repeat what I said.", "thread-default")

    assert len(model.received_messages) == 2
    second_prompt = _joined_messages(model.received_messages[1])
    assert "Remember default-checkpointer 456." in second_prompt


def test_R26e_independent_stores_and_checkpointers_are_isolated(
    tmp_path: Path,
) -> None:
    store_one = Store(today=PROJECT_DATE)
    store_two = Store(today=PROJECT_DATE)

    model_one = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "create_ticket",
                        "args": {
                            "summary": "Isolated ticket",
                            "category": "other",
                            "priority": "normal",
                        },
                        "id": "call_ticket",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "issue_refund",
                        "args": {
                            "order_id": "QB-1001",
                            "sku": "F-102",
                            "reason": "damaged",
                        },
                        "id": "call_refund",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="Created ticket and refund."),
        ]
    )
    model_two = FakeChatModel(responses=[AIMessage(content="Other agent reply.")])

    agent_one = _build_agent(
        model_one,
        store_one,
        tmp_path / "logs" / "agent_one.jsonl",
        checkpointer=InMemorySaver(),
    )
    agent_two = _build_agent(
        model_two,
        store_two,
        tmp_path / "logs" / "agent_two.jsonl",
        checkpointer=InMemorySaver(),
    )

    _invoke_agent(agent_one, "Agent one private message.", "thread-one-agent")
    _invoke_agent(agent_two, "Agent two private message.", "thread-two-agent")

    assert len(store_one.list_tickets()) == 1
    assert len(store_one.list_refunds()) == 1
    assert store_two.list_tickets() == []
    assert store_two.list_refunds() == []
    assert model_two.received_messages
    second_prompt = _joined_messages(model_two.received_messages[0])
    assert "Agent one private message." not in second_prompt
    assert "Agent two private message." in second_prompt


def test_R26f_same_thread_id_with_two_agents_stays_separate(tmp_path: Path) -> None:
    store_one = Store(today=PROJECT_DATE)
    store_two = Store(today=PROJECT_DATE)

    model_one = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "create_ticket",
                        "args": {
                            "summary": "Same thread ticket",
                            "category": "other",
                            "priority": "normal",
                        },
                        "id": "call_ticket",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "issue_refund",
                        "args": {
                            "order_id": "QB-1001",
                            "sku": "F-102",
                            "reason": "damaged",
                        },
                        "id": "call_refund",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="Agent one finished."),
        ]
    )
    model_two = FakeChatModel(responses=[AIMessage(content="Agent two finished.")])

    agent_one = _build_agent(
        model_one,
        store_one,
        tmp_path / "logs" / "same_thread_one.jsonl",
        checkpointer=InMemorySaver(),
    )
    agent_two = _build_agent(
        model_two,
        store_two,
        tmp_path / "logs" / "same_thread_two.jsonl",
        checkpointer=InMemorySaver(),
    )

    shared_thread = "shared-thread-id"
    _invoke_agent(agent_one, "Message for agent one only.", shared_thread)
    _invoke_agent(agent_two, "Message for agent two only.", shared_thread)

    assert len(store_one.list_tickets()) == 1
    assert len(store_one.list_refunds()) == 1
    assert store_two.list_tickets() == []
    assert store_two.list_refunds() == []

    assert model_two.received_messages
    agent_two_prompt = _joined_messages(model_two.received_messages[0])
    assert "Message for agent two only." in agent_two_prompt
    assert "Message for agent one only." not in agent_two_prompt


# R29: model from settings and no model creation in agent code


def test_R29a_model_comes_from_environment_settings(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("GOOGLE_API_KEY", "dummy-settings-key-r29a")
    monkeypatch.setenv("MODEL", "google_genai:gemini-r29a-model")
    monkeypatch.setenv("REQUESTS_PER_MINUTE", "6")

    from copilot.config import get_model

    model = get_model()
    assert getattr(model, "model", None) == "gemini-r29a-model"


def test_R29b_build_agent_uses_supplied_fake_model_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import copilot.config as config

    def _fail(*args: Any, **kwargs: Any) -> Any:
        raise AssertionError("Agent code must not create another model.")

    monkeypatch.setattr(config, "get_model", _fail)
    monkeypatch.setattr(config, "ChatGoogleGenerativeAI", _fail)

    model = FakeChatModel(responses=[AIMessage(content="Fake model reply.")])
    store = Store(today=PROJECT_DATE)
    agent = _build_agent(model, store, tmp_path / "logs" / "copilot.jsonl")

    result = _invoke_agent(agent, "Use only the supplied model.", "thread-r29b")
    assert "Fake model reply." in _joined_messages(result["messages"])
    assert len(model.received_messages) >= 1


def test_R29c_missing_model_or_api_key_stops_with_clear_message(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from copilot.config import get_model

    monkeypatch.setenv("MODEL", "google_genai:gemini-r29c-model")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(ValueError) as missing_key:
        get_model()
    message = str(missing_key.value)
    assert "GOOGLE_API_KEY" in message
    assert "missing" in message.lower()

    monkeypatch.setenv("GOOGLE_API_KEY", "dummy-key-r29c")
    monkeypatch.delenv("MODEL", raising=False)
    with pytest.raises(ValueError) as missing_model:
        get_model()
    message = str(missing_model.value)
    assert "MODEL" in message
    assert "missing" in message.lower()


def test_R29d_no_credentials_in_application_code_or_logs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    sentinel_key = "AIza-SENTINEL-R29D-KEY-1234567890"
    sentinel_token = "SENTINEL-R29D-TOKEN-1234567890"
    monkeypatch.setenv("GOOGLE_API_KEY", sentinel_key)
    monkeypatch.setenv("QB_API_TOKEN", sentinel_token)

    for source_path in (REPO_ROOT / "copilot").glob("*.py"):
        source = source_path.read_text(encoding="utf-8")
        assert sentinel_key not in source
        assert sentinel_token not in source
        assert not re.search(r"AIza[0-9A-Za-z_-]{10,}", source)

    model = FakeChatModel(
        responses=[AIMessage(content=f"Reply with key {sentinel_key}.")]
    )
    store = Store(today=PROJECT_DATE)
    log_path = tmp_path / "logs" / "copilot.jsonl"
    agent = _build_agent(model, store, log_path)
    _invoke_agent(agent, "Hello.", "thread-r29d")

    log_text = log_path.read_text(encoding="utf-8") if log_path.is_file() else ""
    assert sentinel_key not in log_text
    assert sentinel_token not in log_text


def test_R29e_missing_setting_error_names_setting_without_secret(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from copilot.config import get_model

    sentinel_key = "AIza-SENTINEL-R29E-KEY-1234567890"
    sentinel_model = "google_genai:gemini-sentinel-r29e-model"

    monkeypatch.setenv("GOOGLE_API_KEY", sentinel_key)
    monkeypatch.delenv("MODEL", raising=False)
    with pytest.raises(ValueError) as missing_model:
        get_model()
    model_message = str(missing_model.value)
    assert "MODEL" in model_message
    assert sentinel_key not in model_message
    assert sentinel_model not in model_message

    monkeypatch.setenv("MODEL", sentinel_model)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    with pytest.raises(ValueError) as missing_key:
        get_model()
    key_message = str(missing_key.value)
    assert "GOOGLE_API_KEY" in key_message
    assert sentinel_key not in key_message
    assert sentinel_model not in key_message


# Edge cases


def test_edge_missing_policies_file_is_clear_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    store = Store(data_dir=str(REPO_ROOT / "data"), today=PROJECT_DATE)
    model = FakeChatModel(responses=[AIMessage(content="Hello.")])
    monkeypatch.chdir(tmp_path)

    with pytest.raises(Exception) as exc_info:
        _build_agent(model, store, tmp_path / "logs" / "copilot.jsonl")

    message = str(exc_info.value).lower()
    assert "polic" in message
    assert (
        "data" in message
        or "file" in message
        or "not found" in message
        or "missing" in message
    )
