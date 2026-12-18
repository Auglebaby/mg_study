"""The shared model invocation contract."""

from typing import Literal

from pydantic import BaseModel, Field, model_validator


class ChatMessage(BaseModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1)


class LlmInvokeRequest(BaseModel):
    scene: str = Field(min_length=1)
    prompt: str = ""
    messages: list[ChatMessage] = Field(default_factory=list)
    user_id: str | None = Field(default=None, max_length=128)
    conversation_id: str | None = Field(default=None, max_length=128)
    allow_fallback: bool = Field(
        default=True,
        description="兼容团队请求结构；模型降级由 Dify 工作流处理，本接口只调用配置的模型。",
    )

    @model_validator(mode="after")
    def check_user_input(self) -> "LlmInvokeRequest":
        if not self.scene.strip():
            raise ValueError("scene must not be blank")
        if not self.prompt.strip() and not self.messages:
            raise ValueError("prompt or messages is required")
        if any(not message.content.strip() for message in self.messages):
            raise ValueError("message content must not be blank")
        if any(message.role == "system" for message in self.messages[1:]):
            raise ValueError("system message must be first")
        if not self.prompt.strip() and self.messages[-1].role != "user":
            raise ValueError("the last message must be from the user")
        return self


class LlmInvokeData(BaseModel):
    reply: str
    model_used: str
    is_fallback: bool | None = None
    conversation_id: str | None = None


class LlmInvokeResponse(BaseModel):
    code: Literal[0] = 0
    message: Literal["ok"] = "ok"
    data: LlmInvokeData
