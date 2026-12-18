from langchain.agents import create_agent
from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from tests.fakes import FakeChatModel
import json
from pathlib import Path


def test_data_files_load():
    data_dir = Path("data")

    with open(data_dir / "orders.json", encoding="utf-8") as file:
        orders = json.load(file)

    with open(data_dir / "products.json", encoding="utf-8") as file:
        products = json.load(file)

    assert len(orders) == 25
    assert len(products) == 20


def test_settings_read_from_environment(monkeypatch):
    monkeypatch.setenv("STORE_TODAY", "2026-12-18")

    from copilot.config import store_today

    assert store_today() == "2026-12-18"


def test_fake_model_works_with_agent_and_tool():
    @tool
    def lookup_item(item: str) -> str:
        """Look up an item in the store."""
        return f"{item} is available."

    fake_model = FakeChatModel(
        responses=[
            AIMessage(
                content="",
                tool_calls=[
                    {
                        "name": "lookup_item",
                        "args": {"item": "milk"},
                        "id": "call_1",
                        "type": "tool_call",
                    }
                ],
            ),
            AIMessage(content="Milk is available."),
        ]
    )

    agent = create_agent(fake_model, tools=[lookup_item])

    result = agent.invoke(
        {"messages": [{"role": "user", "content": "Is milk available?"}]}
    )

    assert "Milk is available." in result["messages"][-1].content
    assert len(fake_model.received_messages) == 2
