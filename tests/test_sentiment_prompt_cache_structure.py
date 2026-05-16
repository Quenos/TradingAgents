from copy import deepcopy

import pytest

from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.runnables import RunnableLambda

from tradingagents import default_config
from tradingagents.agents.analysts import sentiment_analyst
from tradingagents.dataflows.config import set_config


@pytest.fixture(autouse=True)
def _restore_output_language_config():
    set_config(deepcopy(default_config.DEFAULT_CONFIG))
    yield
    set_config(deepcopy(default_config.DEFAULT_CONFIG))


def _capturing_llm(captured):
    def capture(prompt_value):
        captured["messages"] = prompt_value.to_messages()
        return AIMessage(content="fake sentiment report")

    return RunnableLambda(capture)


def _stub_fetchers(monkeypatch):
    calls = {}

    def fake_news(ticker, start_date, end_date):
        calls["news"] = (ticker, start_date, end_date)
        return "NEWS PAYLOAD about quarter-end channel checks"

    def fake_stocktwits(ticker, limit=30):
        calls["stocktwits"] = (ticker, limit)
        return "STOCKTWITS PAYLOAD bullish=21 bearish=9"

    def fake_reddit(ticker):
        calls["reddit"] = (ticker,)
        return "REDDIT PAYLOAD high-engagement risk thread"

    monkeypatch.setattr(sentiment_analyst.get_news, "func", fake_news)
    monkeypatch.setattr(sentiment_analyst, "fetch_stocktwits_messages", fake_stocktwits)
    monkeypatch.setattr(sentiment_analyst, "fetch_reddit_posts", fake_reddit)
    return calls


def test_sentiment_prompt_keeps_stable_system_prefix_before_volatile_context(monkeypatch):
    calls = _stub_fetchers(monkeypatch)
    captured = {}
    node = sentiment_analyst.create_sentiment_analyst(_capturing_llm(captured))
    original_messages = [
        HumanMessage(content="ORIGINAL GRAPH HUMAN MESSAGE"),
        AIMessage(content="ORIGINAL GRAPH AI MESSAGE"),
    ]

    result = node(
        {
            "company_of_interest": "NVDA",
            "trade_date": "2025-02-10",
            "messages": original_messages,
        }
    )

    assert calls["news"] == ("NVDA", "2025-02-03", "2025-02-10")
    assert calls["stocktwits"] == ("NVDA", 30)
    assert calls["reddit"] == ("NVDA",)
    assert list(result) == ["messages", "sentiment_report"]
    assert len(result["messages"]) == 1
    assert result["messages"][0].content == "fake sentiment report"
    assert result["sentiment_report"] == "fake sentiment report"

    rendered = captured["messages"]
    assert [message.type for message in rendered] == ["system", "human", "human", "ai"]
    assert rendered[2].content == "ORIGINAL GRAPH HUMAN MESSAGE"
    assert rendered[3].content == "ORIGINAL GRAPH AI MESSAGE"

    stable_system = rendered[0].content
    volatile_context = rendered[1].content

    assert "You are a helpful AI assistant" in stable_system
    assert "You are a financial market sentiment analyst" in stable_system
    assert "## How to analyze this data (best practices)" in stable_system
    assert "## Output" in stable_system
    assert "Markdown table" in stable_system

    forbidden_stable_fragments = [
        "NVDA",
        "2025-02-03",
        "2025-02-10",
        "The instrument to analyze is `NVDA`.",
        "NEWS PAYLOAD",
        "STOCKTWITS PAYLOAD",
        "REDDIT PAYLOAD",
        "<start_of_news>",
        "<end_of_news>",
        "<start_of_stocktwits>",
        "<end_of_stocktwits>",
        "<start_of_reddit>",
        "<end_of_reddit>",
    ]
    for fragment in forbidden_stable_fragments:
        assert fragment not in stable_system

    assert "NVDA" in volatile_context
    assert "2025-02-03" in volatile_context
    assert "2025-02-10" in volatile_context
    assert "The instrument to analyze is `NVDA`." in volatile_context
    assert "<start_of_news>\nNEWS PAYLOAD about quarter-end channel checks\n<end_of_news>" in volatile_context
    assert "<start_of_stocktwits>\nSTOCKTWITS PAYLOAD bullish=21 bearish=9\n<end_of_stocktwits>" in volatile_context
    assert "<start_of_reddit>\nREDDIT PAYLOAD high-engagement risk thread\n<end_of_reddit>" in volatile_context


def test_non_english_language_instruction_is_in_stable_system_prefix(monkeypatch):
    set_config({"output_language": "Spanish"})
    _stub_fetchers(monkeypatch)
    captured = {}
    node = sentiment_analyst.create_sentiment_analyst(_capturing_llm(captured))

    node(
        {
            "company_of_interest": "AAPL",
            "trade_date": "2025-03-12",
            "messages": [HumanMessage(content="ORIGINAL GRAPH MESSAGE")],
        }
    )

    rendered = captured["messages"]
    assert [message.type for message in rendered] == ["system", "human", "human"]
    assert "Write your entire response in Spanish." in rendered[0].content
    assert "Write your entire response in Spanish." not in rendered[1].content
    assert "AAPL" not in rendered[0].content
    assert "2025-03-12" not in rendered[0].content
    assert "<start_of_news>" not in rendered[0].content
