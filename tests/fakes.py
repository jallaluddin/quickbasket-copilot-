
from typing import Any, Sequence

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class FakeChatModel(BaseChatModel):
    """A fake chat model that returns scripted responses without network calls."""

    responses: list[AIMessage]
    received_messages: list[list[BaseMessage]] = []
    response_index: int = 0

    @property
    def _llm_type(self) -> str:
        return "fake-chat-model"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> "FakeChatModel":
        """Accept tool binding so the model can be used with create_agent."""
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.received_messages.append(list(messages))

        if self.response_index >= len(self.responses):
            raise ValueError("No scripted fake responses remain.")

        response = self.responses[self.response_index]
        self.response_index += 1

        return ChatResult(
            generations=[ChatGeneration(message=response)]
        )
