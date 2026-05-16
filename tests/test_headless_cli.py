from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from typer.testing import CliRunner

from cli.main import app


runner = CliRunner()


def _headless_args(save_path: Path, **overrides: str) -> list[str]:
    values = {
        "ticker": "AAPL",
        "date": "2024-05-10",
        "analysts": "market,news,fundamentals",
        "research_depth": "1",
        "llm_provider": "openai",
        "quick_thinker": "gpt-5.4-mini",
        "deep_thinker": "gpt-5.4",
        "provider_thinking": "medium",
        "output_language": "English",
        "save_path": str(save_path),
    }
    values.update(overrides)
    args = ["analyze", "--headless"]
    for key, value in values.items():
        if value is None:
            continue
        option = "--" + key.replace("_", "-")
        args.extend([option, value])
    return args


class FakeTradingAgentsGraph:
    instances: list["FakeTradingAgentsGraph"] = []

    def __init__(self, selected_analysts, config, debug=False, callbacks=None):
        self.selected_analysts = selected_analysts
        self.config = config
        self.debug = debug
        self.callbacks = callbacks
        self.propagate_calls: list[tuple[str, str]] = []
        self.process_signal_calls: list[str] = []
        FakeTradingAgentsGraph.instances.append(self)

    def propagate(self, ticker, analysis_date):
        self.propagate_calls.append((ticker, analysis_date))
        return {
            "market_report": "market report",
            "news_report": "news report",
            "fundamentals_report": "fundamentals report",
            "investment_plan": "research plan",
            "trader_investment_plan": "trader plan",
            "final_trade_decision": "final decision markdown",
        }, "Hold"

    def process_signal(self, signal):
        self.process_signal_calls.append(signal)
        return "unexpected extra process_signal call"


@pytest.fixture()
def noninteractive_guards(monkeypatch, tmp_path):
    """Fail the test if headless mode touches interactive prompt/UI/.env writers."""
    import cli.main as main
    import cli.utils as utils

    forbidden = Mock(side_effect=AssertionError("interactive prompt was called"))
    monkeypatch.setattr(main.questionary, "select", forbidden)
    monkeypatch.setattr(main.questionary, "text", forbidden)
    monkeypatch.setattr(main.questionary, "password", forbidden)
    monkeypatch.setattr(main.typer, "prompt", forbidden)
    monkeypatch.setattr(utils.questionary, "select", forbidden)
    monkeypatch.setattr(utils.questionary, "text", forbidden)
    monkeypatch.setattr(utils.questionary, "password", forbidden)
    monkeypatch.setattr(utils, "set_key", Mock(side_effect=AssertionError(".env writer was called")))
    monkeypatch.setattr(main, "Live", Mock(side_effect=AssertionError("Rich Live dashboard was opened")))
    return forbidden


@pytest.fixture()
def fake_headless_dependencies(monkeypatch):
    import cli.main as main

    FakeTradingAgentsGraph.instances.clear()
    monkeypatch.setattr(main, "TradingAgentsGraph", FakeTradingAgentsGraph)
    saved = []

    def fake_save_report(final_state, ticker, save_path):
        saved.append((final_state, ticker, Path(save_path)))
        return Path(save_path) / "complete_report.md"

    monkeypatch.setattr(main, "save_report_to_disk", fake_save_report)
    prepare_lm_studio_models = Mock()
    monkeypatch.setattr(main, "prepare_lm_studio_models", prepare_lm_studio_models)
    return SimpleNamespace(saved=saved, prepare_lm_studio_models=prepare_lm_studio_models)


def test_headless_openai_success_is_noninteractive_and_uses_propagate(
    monkeypatch, tmp_path, noninteractive_guards, fake_headless_dependencies
):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    result = runner.invoke(app, _headless_args(tmp_path / "report"))

    assert result.exit_code == 0, result.output
    graph = FakeTradingAgentsGraph.instances[0]
    assert graph.selected_analysts == ["market", "news", "fundamentals"]
    assert graph.propagate_calls == [("AAPL", "2024-05-10")]
    assert graph.process_signal_calls == []
    assert graph.debug is False
    assert graph.config["llm_provider"] == "openai"
    assert graph.config["backend_url"] == "https://api.openai.com/v1"
    assert graph.config["quick_think_llm"] == "gpt-5.4-mini"
    assert graph.config["deep_think_llm"] == "gpt-5.4"
    assert graph.config["max_debate_rounds"] == 1
    assert graph.config["max_risk_discuss_rounds"] == 1
    assert graph.config["openai_reasoning_effort"] == "medium"
    assert graph.config.get("google_thinking_level") is None
    assert graph.config.get("anthropic_effort") is None
    assert graph.config["output_language"] == "English"
    assert graph.config["checkpoint_enabled"] is False
    assert len(fake_headless_dependencies.saved) == 1
    saved_state, saved_ticker, saved_path = fake_headless_dependencies.saved[0]
    assert saved_state["final_trade_decision"] == "final decision markdown"
    assert saved_ticker == "AAPL"
    assert saved_path == tmp_path / "report"
    assert "Hold" in result.output


def test_headless_missing_keyed_provider_env_fails_before_graph_or_env_writes(
    monkeypatch, tmp_path, noninteractive_guards, fake_headless_dependencies
):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    touched = []

    def fake_touch(path_self, *args, **kwargs):
        touched.append(Path(path_self))
        raise AssertionError("Path.touch should not be used for missing credentials")

    import cli.main as main

    monkeypatch.setattr(main.Path, "touch", fake_touch)

    result = runner.invoke(app, _headless_args(tmp_path / "report"))

    assert result.exit_code != 0
    assert "OPENAI_API_KEY" in result.output
    assert "openai" in result.output.lower()
    assert FakeTradingAgentsGraph.instances == []
    assert touched == []


@pytest.mark.parametrize("provider", ["ollama", "lmstudio"])
def test_headless_local_providers_do_not_require_api_keys(
    monkeypatch, tmp_path, provider, noninteractive_guards, fake_headless_dependencies
):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    monkeypatch.delenv("LM_STUDIO_BASE_URL", raising=False)

    result = runner.invoke(
        app,
        _headless_args(
            tmp_path / "report",
            llm_provider=provider,
            provider_thinking=None,
            quick_thinker="local-quick",
            deep_thinker="local-deep",
        ),
    )

    assert result.exit_code == 0, result.output
    graph = FakeTradingAgentsGraph.instances[0]
    assert graph.config["llm_provider"] == provider
    expected_url = "http://localhost:11434/v1" if provider == "ollama" else "http://localhost:1234/v1"
    assert graph.config["backend_url"] == expected_url


@pytest.mark.parametrize(
    "extra_args, expected",
    [
        (["--analysts", "market,bad"], "market, social, news, fundamentals"),
        (["--date", "05-10-2024"], "YYYY-MM-DD"),
        (["--ticker", "..."], "ticker"),
        (["--research-depth", "2"], "1, 3, 5"),
        (["--llm-provider", "azure"], "openai"),
        (["--quick-thinker", ""], "quick-thinker"),
        (["--deep-thinker", ""], "deep-thinker"),
        (["--llm-provider", "deepseek", "--provider-thinking", "high"], "provider-thinking"),
        (["--llm-provider", "google", "--provider-thinking", "medium"], "minimal"),
    ],
)
def test_headless_validation_errors_fail_before_graph(
    monkeypatch, tmp_path, extra_args, expected, noninteractive_guards, fake_headless_dependencies
):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "sk-test")
    args = _headless_args(tmp_path / "report")
    for option, value in zip(extra_args[0::2], extra_args[1::2]):
        index = args.index(option)
        args[index + 1] = value

    result = runner.invoke(app, args)

    assert result.exit_code != 0
    assert expected.lower() in result.output.lower()
    assert FakeTradingAgentsGraph.instances == []


def test_headless_default_save_path_rejects_existing_directory_before_graph(
    monkeypatch, tmp_path, noninteractive_guards, fake_headless_dependencies
):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "reports" / "AAPL_2024-05-10").mkdir(parents=True)
    args = _headless_args(tmp_path / "unused")
    save_index = args.index("--save-path")
    del args[save_index : save_index + 2]

    result = runner.invoke(app, args)

    assert result.exit_code != 0
    assert "reports/AAPL_2024-05-10" in result.output
    assert FakeTradingAgentsGraph.instances == []


def test_clear_checkpoints_runs_only_after_headless_preconditions_pass(
    monkeypatch, tmp_path, noninteractive_guards, fake_headless_dependencies
):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    clear = Mock(return_value=3)
    monkeypatch.setattr("tradingagents.graph.checkpointer.clear_all_checkpoints", clear)

    result = runner.invoke(app, _headless_args(tmp_path / "report") + ["--clear-checkpoints"])

    assert result.exit_code == 0, result.output
    clear.assert_called_once()
    assert FakeTradingAgentsGraph.instances[0].propagate_calls == [("AAPL", "2024-05-10")]


def test_clear_checkpoints_not_called_when_headless_credentials_missing(
    monkeypatch, tmp_path, noninteractive_guards, fake_headless_dependencies
):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    clear = Mock(return_value=3)
    monkeypatch.setattr("tradingagents.graph.checkpointer.clear_all_checkpoints", clear)

    result = runner.invoke(app, _headless_args(tmp_path / "report") + ["--clear-checkpoints"])

    assert result.exit_code != 0
    clear.assert_not_called()
    assert FakeTradingAgentsGraph.instances == []


def test_root_no_subcommand_launches_interactive_run_analysis(monkeypatch):
    import cli.main as main

    run_analysis = Mock()
    monkeypatch.setattr(main, "run_analysis", run_analysis)

    result = runner.invoke(app, [])

    assert result.exit_code == 0, result.output
    run_analysis.assert_called_once_with()


def test_headless_only_options_are_rejected_without_headless(monkeypatch, tmp_path):
    import cli.main as main

    run_analysis = Mock()
    monkeypatch.setattr(main, "run_analysis", run_analysis)

    result = runner.invoke(app, ["analyze", "--ticker", "AAPL"])

    assert result.exit_code != 0
    assert "--headless" in result.output
    run_analysis.assert_not_called()


def test_headless_checkpoint_sets_config(monkeypatch, tmp_path, noninteractive_guards, fake_headless_dependencies):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    result = runner.invoke(app, _headless_args(tmp_path / "report") + ["--checkpoint"])

    assert result.exit_code == 0, result.output
    assert FakeTradingAgentsGraph.instances[0].config["checkpoint_enabled"] is True


def test_headless_success_without_save_path_uses_default_reports_path(
    monkeypatch, tmp_path, noninteractive_guards, fake_headless_dependencies
):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    monkeypatch.chdir(tmp_path)
    args = _headless_args(tmp_path / "unused")
    save_index = args.index("--save-path")
    del args[save_index : save_index + 2]

    result = runner.invoke(app, args)

    assert result.exit_code == 0, result.output
    assert fake_headless_dependencies.saved[0][2] == Path("reports") / "AAPL_2024-05-10"


def test_headless_save_failure_after_graph_exits_nonzero(monkeypatch, tmp_path, noninteractive_guards):
    import cli.main as main

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    FakeTradingAgentsGraph.instances.clear()
    monkeypatch.setattr(main, "TradingAgentsGraph", FakeTradingAgentsGraph)
    monkeypatch.setattr(main, "save_report_to_disk", Mock(side_effect=OSError("disk full")))

    result = runner.invoke(app, _headless_args(tmp_path / "report"))

    assert result.exit_code != 0
    assert "Error saving report" in result.output
    assert "disk full" in result.output
    assert FakeTradingAgentsGraph.instances[0].propagate_calls == [("AAPL", "2024-05-10")]


@pytest.mark.parametrize(
    "extra_args, expected",
    [
        (["--ticker", "   "], "--ticker"),
        (["--date", "2999-01-01"], "future"),
    ],
)
def test_headless_required_and_future_date_validation(
    monkeypatch, tmp_path, extra_args, expected, noninteractive_guards, fake_headless_dependencies
):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    args = _headless_args(tmp_path / "report")
    for option, value in zip(extra_args[0::2], extra_args[1::2]):
        index = args.index(option)
        args[index + 1] = value

    result = runner.invoke(app, args)

    assert result.exit_code != 0
    assert expected.lower() in result.output.lower()
    assert FakeTradingAgentsGraph.instances == []


def test_headless_anthropic_provider_thinking_sets_effort(
    monkeypatch, tmp_path, noninteractive_guards, fake_headless_dependencies
):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-test")

    result = runner.invoke(
        app,
        _headless_args(
            tmp_path / "report",
            llm_provider="anthropic",
            provider_thinking="high",
        ),
    )

    assert result.exit_code == 0, result.output
    config = FakeTradingAgentsGraph.instances[0].config
    assert config["anthropic_effort"] == "high"
    assert config["openai_reasoning_effort"] is None


@pytest.mark.parametrize(
    "provider, env_var, expected_url",
    [
        ("qwen-cn", "DASHSCOPE_CN_API_KEY", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
        ("glm", "ZHIPU_API_KEY", "https://api.z.ai/api/paas/v4/"),
        ("glm-cn", "ZHIPU_CN_API_KEY", "https://open.bigmodel.cn/api/paas/v4/"),
        ("minimax-cn", "MINIMAX_CN_API_KEY", "https://api.minimaxi.com/v1"),
    ],
)
def test_headless_provider_env_and_backend_matrix(
    monkeypatch, tmp_path, provider, env_var, expected_url, noninteractive_guards, fake_headless_dependencies
):
    monkeypatch.setenv(env_var, "sk-test")

    result = runner.invoke(
        app,
        _headless_args(tmp_path / "report", llm_provider=provider, provider_thinking=None),
    )

    assert result.exit_code == 0, result.output
    assert FakeTradingAgentsGraph.instances[0].config["backend_url"] == expected_url


@pytest.mark.parametrize(
    "provider, env_var, env_url",
    [
        ("ollama", "OLLAMA_BASE_URL", "http://ollama.example/v1"),
        ("lmstudio", "LM_STUDIO_BASE_URL", "http://lmstudio.example/v1"),
    ],
)
def test_headless_local_provider_env_url_overrides(
    monkeypatch, tmp_path, provider, env_var, env_url, noninteractive_guards, fake_headless_dependencies
):
    monkeypatch.setenv(env_var, env_url)

    result = runner.invoke(
        app,
        _headless_args(
            tmp_path / "report",
            llm_provider=provider,
            provider_thinking=None,
            quick_thinker="local-quick",
            deep_thinker="local-deep",
        ),
    )

    assert result.exit_code == 0, result.output
    assert FakeTradingAgentsGraph.instances[0].config["backend_url"] == env_url


def test_headless_explicit_backend_url_propagates(monkeypatch, tmp_path, noninteractive_guards, fake_headless_dependencies):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")

    result = runner.invoke(app, _headless_args(tmp_path / "report", backend_url="https://override.example/v1"))

    assert result.exit_code == 0, result.output
    assert FakeTradingAgentsGraph.instances[0].config["backend_url"] == "https://override.example/v1"


def test_headless_lmstudio_prepare_uses_resolved_backend_url(monkeypatch, tmp_path, noninteractive_guards, fake_headless_dependencies):
    monkeypatch.setenv("LM_STUDIO_BASE_URL", "http://lmstudio-env.example/v1")

    result = runner.invoke(
        app,
        _headless_args(
            tmp_path / "report",
            llm_provider="lmstudio",
            provider_thinking=None,
            quick_thinker="local-quick",
            deep_thinker="local-deep",
            backend_url="http://lmstudio-override.example/v1",
        ),
    )

    assert result.exit_code == 0, result.output
    fake_headless_dependencies.prepare_lm_studio_models.assert_called_once_with(
        ["local-quick", "local-deep"], base_url="http://lmstudio-override.example/v1"
    )


def test_clear_checkpoints_not_called_for_invalid_headless_input(
    monkeypatch, tmp_path, noninteractive_guards, fake_headless_dependencies
):
    monkeypatch.setenv("OPENAI_API_KEY", "sk-test")
    clear = Mock(return_value=3)
    monkeypatch.setattr("tradingagents.graph.checkpointer.clear_all_checkpoints", clear)

    result = runner.invoke(
        app,
        _headless_args(tmp_path / "report", ticker="...") + ["--clear-checkpoints"],
    )

    assert result.exit_code != 0
    clear.assert_not_called()
    assert FakeTradingAgentsGraph.instances == []
