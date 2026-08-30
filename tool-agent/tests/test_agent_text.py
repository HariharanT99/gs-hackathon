from tool_agent.agent import SYSTEM_PROMPT, result_to_text, tools_used_from_messages


class _Result:
    def __init__(self, message=None, text=None):
        self.message = message
        self.text = text

    def __str__(self) -> str:
        return "fallback-str"


def test_result_to_text_from_message_blocks() -> None:
    result = _Result(message={"content": [{"text": "Hello"}, {"text": "world"}]})
    assert result_to_text(result) == "Hello\nworld"


def test_result_to_text_falls_back_to_str() -> None:
    assert result_to_text(_Result()) == "fallback-str"


def test_tools_used_from_last_user_turn_only() -> None:
    messages = [
        {"role": "user", "content": [{"text": "first"}]},
        {"role": "assistant", "content": [{"toolUse": {"name": "send_email"}}]},
        {"role": "user", "content": [{"text": "pay 500"}]},
        {"role": "assistant", "content": [{"toolUse": {"name": "send_payment"}}]},
        {"role": "assistant", "content": [{"text": "done"}]},
    ]
    assert tools_used_from_messages(messages) == ["send_payment"]


def test_system_prompt_tells_local_models_how_to_answer() -> None:
    prompt = SYSTEM_PROMPT.lower()
    assert "quote the tool" in prompt
    assert "already displayed" in prompt
    assert "send $500" in prompt or "send 500" in prompt
    assert "do not invent" in prompt
    assert "only that one request" in prompt
    assert "cannot know whether older requests" in prompt
    assert 'get_account_balance(account_id="acc-1001")' in prompt
