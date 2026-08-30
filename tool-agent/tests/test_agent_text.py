from tool_agent.agent import (
    SYSTEM_PROMPT,
    reply_from_turn,
    result_to_text,
    tool_results_from_messages,
    tools_used_from_messages,
)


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


def test_tools_used_ignores_tool_result_user_messages() -> None:
    messages = [
        {"role": "user", "content": [{"text": "What is the balance for ACC-1001?"}]},
        {"role": "assistant", "content": [{"toolUse": {"name": "get_account_balance"}}]},
        {
            "role": "user",
            "content": [
                {
                    "toolResult": {
                        "content": [{"text": "Account ACC-1001 balance is 4280.50 USD (demo data)."}]
                    }
                }
            ],
        },
        {"role": "assistant", "content": [{"text": "Would you like to view your recent transactions?"}]},
    ]
    assert tools_used_from_messages(messages) == ["get_account_balance"]
    assert tool_results_from_messages(messages) == [
        "Account ACC-1001 balance is 4280.50 USD (demo data)."
    ]


def test_reply_uses_tool_result_when_model_skips_it() -> None:
    balance = "Account ACC-1001 balance is 4280.50 USD (demo data)."
    messages = [
        {"role": "user", "content": [{"text": "What is the balance for ACC-1001?"}]},
        {
            "role": "assistant",
            "content": [
                {"text": "Would you like to view your recent transactions or perform another action?"},
                {"toolUse": {"name": "get_account_balance"}},
            ],
        },
        {"role": "user", "content": [{"toolResult": {"content": [{"text": balance}]}}]},
        {
            "role": "assistant",
            "content": [
                {"text": "Would you like to view your recent transactions or perform another action?"}
            ],
        },
    ]
    result = _Result(message={"content": [{"text": messages[-1]["content"][0]["text"]}]})
    assert reply_from_turn(result, messages) == balance


def test_reply_keeps_model_text_when_it_quotes_the_tool() -> None:
    balance = "Account ACC-1001 balance is 4280.50 USD (demo data)."
    messages = [
        {"role": "user", "content": [{"text": "balance ACC-1001"}]},
        {"role": "assistant", "content": [{"toolUse": {"name": "get_account_balance"}}]},
        {"role": "user", "content": [{"toolResult": {"content": [{"text": balance}]}}]},
        {"role": "assistant", "content": [{"text": f"Here you go: {balance}"}]},
    ]
    result = _Result(message={"content": [{"text": f"Here you go: {balance}"}]})
    assert reply_from_turn(result, messages) == f"Here you go: {balance}"


def test_reply_without_tools_uses_model_text() -> None:
    result = _Result(message={"content": [{"text": "Which account id?"}]})
    messages = [
        {"role": "user", "content": [{"text": "What is my balance?"}]},
        {"role": "assistant", "content": [{"text": "Which account id?"}]},
    ]
    assert reply_from_turn(result, messages) == "Which account id?"


def test_system_prompt_tells_local_models_how_to_answer() -> None:
    prompt = SYSTEM_PROMPT.lower()
    assert "quote the tool" in prompt
    assert "already displayed" in prompt
    assert "send $500" in prompt or "send 500" in prompt
    assert "do not invent" in prompt
    assert "only that one request" in prompt
    assert "cannot know whether older requests" in prompt
    assert 'get_account_balance(account_id="acc-1001")' in prompt
