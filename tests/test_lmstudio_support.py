from __future__ import annotations

import importlib
import subprocess
from unittest.mock import patch

import pytest
from pydantic import BaseModel


def test_lmstudio_api_key_mapping_and_no_prompt(monkeypatch):
    from tradingagents.llm_clients.api_key_env import PROVIDER_API_KEY_ENV, get_api_key_env
    import cli.utils as cli_utils

    assert PROVIDER_API_KEY_ENV["lmstudio"] is None
    assert get_api_key_env("lmstudio") is None
    with patch.object(cli_utils, "questionary") as mock_q:
        assert cli_utils.ensure_api_key("lmstudio") is None
    mock_q.password.assert_not_called()


def test_lmstudio_resolver_default_env_and_explicit_precedence(monkeypatch):
    import tradingagents.llm_clients.openai_client as mod

    mod = importlib.reload(mod)
    monkeypatch.delenv("LM_STUDIO_BASE_URL", raising=False)
    assert mod._resolve_provider_base_url("lmstudio") == "http://localhost:1234/v1"

    monkeypatch.setenv("LM_STUDIO_BASE_URL", "http://remote-lmstudio:1234/v1")
    assert mod._resolve_provider_base_url("lmstudio") == "http://remote-lmstudio:1234/v1"

    client = mod.OpenAIClient(
        model="qwen3.5-122b-a10b",
        provider="lmstudio",
        base_url="http://explicit-lmstudio:1234/v1",
    )
    llm = client.get_llm()
    assert "explicit-lmstudio" in str(llm.openai_api_base)
    assert "remote-lmstudio" not in str(llm.openai_api_base)


def _bound_kwargs(runnable):
    first = runnable.steps[0] if hasattr(runnable, "steps") else runnable
    return getattr(first, "kwargs", {})


class _StructuredSample(BaseModel):
    answer: str


def test_lmstudio_structured_output_suppresses_object_tool_choice_for_known_model():
    from tradingagents.llm_clients.openai_client import OpenAIClient

    llm = OpenAIClient(
        model="qwen3.5-122b-a10b",
        provider="lmstudio",
        base_url="http://localhost:1234/v1",
    ).get_llm()

    kwargs = _bound_kwargs(llm.with_structured_output(_StructuredSample))
    assert kwargs.get("tool_choice") is None or "tool_choice" not in kwargs
    assert any(
        tool.get("function", {}).get("name") == "_StructuredSample"
        for tool in kwargs.get("tools", [])
    )


def test_lmstudio_structured_output_suppresses_object_tool_choice_for_custom_model():
    from tradingagents.llm_clients.openai_client import OpenAIClient

    llm = OpenAIClient(
        model="custom-local-model",
        provider="lmstudio",
        base_url="http://localhost:1234/v1",
    ).get_llm()

    kwargs = _bound_kwargs(llm.with_structured_output(_StructuredSample))
    assert kwargs.get("tool_choice") is None or "tool_choice" not in kwargs


def test_openai_structured_output_still_sends_function_tool_choice_object():
    from tradingagents.llm_clients.openai_client import NormalizedChatOpenAI

    llm = NormalizedChatOpenAI(model="gpt-4.1", api_key="placeholder")

    kwargs = _bound_kwargs(llm.with_structured_output(_StructuredSample))
    assert isinstance(kwargs.get("tool_choice"), dict)


def test_factory_recognizes_lmstudio():
    from tradingagents.llm_clients.factory import create_llm_client
    from tradingagents.llm_clients.openai_client import OpenAIClient

    client = create_llm_client("lmstudio", "qwen3.5-122b-a10b")
    assert isinstance(client, OpenAIClient)
    assert client.provider == "lmstudio"


def test_lmstudio_model_catalog_and_validator():
    from tradingagents.llm_clients.model_catalog import get_model_options, get_known_models
    from tradingagents.llm_clients.validators import validate_model

    assert "lmstudio" in get_known_models()
    for mode in ("quick", "deep"):
        values = [value for _, value in get_model_options("lmstudio", mode)]
        assert values[0] == "qwen3.5-122b-a10b"
        assert "custom" in values
    assert validate_model("lmstudio", "any-local-model-id") is True


def test_confirm_lmstudio_endpoint_default_env_and_warnings(monkeypatch, capsys):
    import cli.utils as cli_utils

    monkeypatch.delenv("LM_STUDIO_BASE_URL", raising=False)
    cli_utils.confirm_lmstudio_endpoint("http://localhost:1234/v1")
    out = capsys.readouterr().out
    assert "Using LM Studio" in out
    assert "http://localhost:1234/v1" in out
    assert "LM_STUDIO_BASE_URL" not in out

    monkeypatch.setenv("LM_STUDIO_BASE_URL", "http://remote:1234/v1")
    cli_utils.confirm_lmstudio_endpoint("http://remote:1234/v1")
    assert "LM_STUDIO_BASE_URL" in capsys.readouterr().out

    cli_utils.confirm_lmstudio_endpoint("0.0.0.0")
    assert "missing a scheme" in capsys.readouterr().out

    cli_utils.confirm_lmstudio_endpoint("http://remote:1234")
    assert "/v1" in capsys.readouterr().out


def test_select_llm_provider_lmstudio_returns_resolved_url(monkeypatch):
    import cli.utils as cli_utils

    monkeypatch.setenv("LM_STUDIO_BASE_URL", "http://cli-lmstudio:1234/v1")
    captured = {}

    class Prompt:
        def ask(self):
            for choice in captured["choices"]:
                if choice.title == "LM Studio":
                    return choice.value
            raise AssertionError("LM Studio choice missing")

    def fake_select(*args, **kwargs):
        captured["choices"] = kwargs["choices"]
        return Prompt()

    monkeypatch.setattr(cli_utils.questionary, "select", fake_select)
    assert cli_utils.select_llm_provider() == ("lmstudio", "http://cli-lmstudio:1234/v1")


def test_lmstudio_startup_commands_order_context_identifier(monkeypatch):
    from cli import lm_studio

    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    lm_studio.prepare_lm_studio_model("qwen3.5-122b-a10b", runner=runner)
    assert calls == [
        ["lms", "ps", "--json"],
        ["lms", "load", "--estimate-only", "qwen3.5-122b-a10b", "--context-length", "262144", "--identifier", "qwen3.5-122b-a10b"],
        ["lms", "unload", "--all"],
        ["lms", "load", "qwen3.5-122b-a10b", "--context-length", "262144", "--identifier", "qwen3.5-122b-a10b"],
    ]
    assert "max" not in calls[1]
    assert lm_studio.resolve_max_context("qwen3.5-122b-a10b") == 262144


def test_lmstudio_required_model_already_loaded_skips_unload_and_load(monkeypatch):
    from cli import lm_studio

    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(
            cmd,
            0,
            '[{"identifier":"qwen3.5-122b-a10b","contextLength":262144}]',
            "",
        )

    lm_studio.prepare_lm_studio_model("qwen3.5-122b-a10b", runner=runner)
    assert calls == [["lms", "ps", "--json"]]


def test_lmstudio_loaded_fallback_metadata_match_skips_unload_and_load(monkeypatch):
    from cli import lm_studio

    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(
            cmd,
            0,
            '[{"model":"qwen3.5-122b-a10b","contextLength":262144}]',
            "",
        )

    lm_studio.prepare_lm_studio_models(["qwen3.5-122b-a10b"], runner=runner)

    assert calls == [["lms", "ps", "--json"]]
    assert [call for call in calls if call[:3] == ["lms", "unload", "--all"]] == []
    assert [call for call in calls if call[:2] == ["lms", "load"] and "--estimate-only" not in call] == []


def test_lmstudio_loaded_metadata_match_does_not_replace_identifier_match(monkeypatch):
    from cli import lm_studio

    monkeypatch.setenv("LM_STUDIO_MODEL_MAX_CONTEXTS", '{"custom-local": 32768}')
    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        stdout = (
            '[{"identifier":"other","model":"custom-local","modelId":"custom-local",'
            '"model_id":"custom-local","path":"custom-local","modelKey":"custom-local",'
            '"contextLength":32768}]'
            if cmd[:2] == ["lms", "ps"]
            else ""
        )
        return subprocess.CompletedProcess(cmd, 0, stdout, "")

    lm_studio.prepare_lm_studio_model("custom-local", runner=runner)
    assert calls == [
        ["lms", "ps", "--json"],
        ["lms", "load", "--estimate-only", "custom-local", "--context-length", "32768", "--identifier", "custom-local"],
        ["lms", "unload", "--all"],
        ["lms", "load", "custom-local", "--context-length", "32768", "--identifier", "custom-local"],
    ]


def test_lmstudio_loaded_identifier_without_context_is_reused(monkeypatch):
    from cli import lm_studio

    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, '[{"identifier":"qwen3.5-122b-a10b"}]', "")

    lm_studio.prepare_lm_studio_model("qwen3.5-122b-a10b", runner=runner)
    assert calls == [["lms", "ps", "--json"]]


def test_lmstudio_loaded_identifier_with_insufficient_context_reloads(monkeypatch):
    from cli import lm_studio

    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        stdout = '[{"identifier":"qwen3.5-122b-a10b","contextLength":4096}]' if cmd[:2] == ["lms", "ps"] else ""
        return subprocess.CompletedProcess(cmd, 0, stdout, "")

    lm_studio.prepare_lm_studio_model("qwen3.5-122b-a10b", runner=runner)
    assert [call[:2] for call in calls] == [["lms", "ps"], ["lms", "load"], ["lms", "unload"], ["lms", "load"]]


def test_lmstudio_multiple_required_models_already_loaded_skip_unload(monkeypatch):
    from cli import lm_studio

    monkeypatch.setenv("LM_STUDIO_MODEL_MAX_CONTEXTS", '{"custom-local": 32768}')
    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(
            cmd,
            0,
            '[{"identifier":"qwen3.5-122b-a10b","contextLength":262144},{"identifier":"custom-local","contextLength":32768}]',
            "",
        )

    lm_studio.prepare_lm_studio_models(["qwen3.5-122b-a10b", "custom-local"], runner=runner)
    assert calls == [["lms", "ps", "--json"]]


def test_lmstudio_multiple_required_models_one_missing_reloads_all_required(monkeypatch):
    from cli import lm_studio

    monkeypatch.setenv("LM_STUDIO_MODEL_MAX_CONTEXTS", '{"custom-local": 32768}')
    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        stdout = '[{"identifier":"qwen3.5-122b-a10b","contextLength":262144}]' if cmd[:2] == ["lms", "ps"] else ""
        return subprocess.CompletedProcess(cmd, 0, stdout, "")

    lm_studio.prepare_lm_studio_models(["qwen3.5-122b-a10b", "custom-local"], runner=runner)
    assert [call[:2] for call in calls] == [["lms", "ps"], ["lms", "load"], ["lms", "load"], ["lms", "unload"], ["lms", "load"], ["lms", "load"]]


def test_main_lmstudio_confirms_endpoint_before_key_and_model_selection(monkeypatch):
    import cli.main as main
    from cli.models import AnalystType

    calls = []
    monkeypatch.setattr(main, "get_ticker", lambda: "SPY")
    monkeypatch.setattr(main, "get_analysis_date", lambda: "2026-01-01")
    monkeypatch.setattr(main, "ask_output_language", lambda: "English")
    monkeypatch.setattr(main, "select_analysts", lambda: [AnalystType.MARKET])
    monkeypatch.setattr(main, "select_research_depth", lambda: 1)
    monkeypatch.setattr(main, "select_llm_provider", lambda: ("lmstudio", "http://localhost:1234/v1"))
    monkeypatch.setattr(main, "confirm_lmstudio_endpoint", lambda url: calls.append("confirm"))
    monkeypatch.setattr(main, "ensure_api_key", lambda provider: calls.append("key"))
    monkeypatch.setattr(main, "select_shallow_thinking_agent", lambda provider: calls.append("quick") or "qwen3.5-122b-a10b")
    monkeypatch.setattr(main, "select_deep_thinking_agent", lambda provider: calls.append("deep") or "qwen3.5-122b-a10b")

    selections = main.get_user_selections()

    assert selections["llm_provider"] == "lmstudio"
    assert calls == ["confirm", "key", "quick", "deep"]


def test_run_analysis_prepares_lmstudio_only(monkeypatch, tmp_path):
    import cli.main as main
    from cli.models import AnalystType

    prepared = []
    captured_configs = []
    selections = {
        "ticker": "SPY",
        "analysis_date": "2026-01-01",
        "analysts": [AnalystType.MARKET],
        "research_depth": 1,
        "llm_provider": "lmstudio",
        "backend_url": "http://localhost:1234/v1",
        "shallow_thinker": "qwen3.5-122b-a10b",
        "deep_thinker": "qwen3.5-122b-a10b",
        "output_language": "English",
    }
    monkeypatch.setattr(main, "get_user_selections", lambda: selections)
    monkeypatch.setitem(main.DEFAULT_CONFIG, "results_dir", str(tmp_path))
    monkeypatch.setattr(main, "prepare_lm_studio_models", lambda models, **kwargs: prepared.append((tuple(models), kwargs)))

    class StopGraph:
        def __init__(self, *args, **kwargs):
            captured_configs.append(kwargs["config"])
            raise RuntimeError("stop after startup")

    monkeypatch.setattr(main, "TradingAgentsGraph", StopGraph)
    with pytest.raises(RuntimeError, match="stop after startup"):
        main.run_analysis()
    assert prepared == [(("qwen3.5-122b-a10b", "qwen3.5-122b-a10b"), {"base_url": "http://localhost:1234/v1"})]
    assert selections.get("_lmstudio_prepared") is None
    assert captured_configs[0]["_lmstudio_prepared"] is True

    selections["llm_provider"] = "ollama"
    prepared.clear()
    with pytest.raises(RuntimeError, match="stop after startup"):
        main.run_analysis()
    assert prepared == []


def test_run_analysis_lmstudio_startup_error_exits_before_graph(monkeypatch, tmp_path):
    import typer
    import cli.main as main
    from cli.models import AnalystType
    from cli.lm_studio import LMStudioStartupError

    selections = {
        "ticker": "SPY",
        "analysis_date": "2026-01-01",
        "analysts": [AnalystType.MARKET],
        "research_depth": 1,
        "llm_provider": "lmstudio",
        "backend_url": "http://localhost:1234/v1",
        "shallow_thinker": "missing-model",
        "deep_thinker": "missing-model",
        "output_language": "English",
    }
    monkeypatch.setattr(main, "get_user_selections", lambda: selections)
    monkeypatch.setitem(main.DEFAULT_CONFIG, "results_dir", str(tmp_path))
    monkeypatch.setattr(main, "prepare_lm_studio_models", lambda *args, **kwargs: (_ for _ in ()).throw(LMStudioStartupError("preflight failed")))
    monkeypatch.setattr(main, "TradingAgentsGraph", lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("graph constructed")))

    with pytest.raises(typer.Exit) as excinfo:
        main.run_analysis()
    assert excinfo.value.exit_code == 1


def test_lmstudio_loads_all_distinct_selected_models(monkeypatch):
    from cli import lm_studio

    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    monkeypatch.setenv("LM_STUDIO_MODEL_MAX_CONTEXTS", '{"custom-local": 32768}')
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    lm_studio.prepare_lm_studio_models(["qwen3.5-122b-a10b", "custom-local", "qwen3.5-122b-a10b"], runner=runner)
    assert calls == [
        ["lms", "ps", "--json"],
        ["lms", "load", "--estimate-only", "qwen3.5-122b-a10b", "--context-length", "262144", "--identifier", "qwen3.5-122b-a10b"],
        ["lms", "load", "--estimate-only", "custom-local", "--context-length", "32768", "--identifier", "custom-local"],
        ["lms", "unload", "--all"],
        ["lms", "load", "qwen3.5-122b-a10b", "--context-length", "262144", "--identifier", "qwen3.5-122b-a10b"],
        ["lms", "load", "custom-local", "--context-length", "32768", "--identifier", "custom-local"],
    ]


def test_lmstudio_builtin_context_wins_over_env_overrides(monkeypatch):
    from cli import lm_studio

    monkeypatch.setenv("LM_STUDIO_MODEL_MAX_CONTEXTS", '{"qwen3.5-122b-a10b": 128}')
    assert lm_studio.resolve_max_context("qwen3.5-122b-a10b") == 262144
    command = lm_studio.build_load_command("qwen3.5-122b-a10b")
    assert command[command.index("--context-length") + 1] == "262144"
    assert "max" not in command

    monkeypatch.setenv("LM_STUDIO_MODEL_MAX_CONTEXTS", '{"qwen3.5-122b-a10b": 999999}')
    assert lm_studio.resolve_max_context("qwen3.5-122b-a10b") == 262144

    monkeypatch.setenv("LM_STUDIO_MODEL_MAX_CONTEXTS", '{"qwen3.5-122b-a10b": 262144}')
    assert lm_studio.resolve_max_context("qwen3.5-122b-a10b") == 262144


@pytest.mark.parametrize(
    "mapping",
    [
        '{"custom-local": true}',
        '{"custom-local": false}',
        '{"custom-local": "32768"}',
        '{"custom-local": 0}',
        '{"custom-local": -1}',
    ],
)
def test_lmstudio_env_context_rejects_bool_non_integer_non_positive(monkeypatch, mapping):
    from cli import lm_studio

    monkeypatch.setenv("LM_STUDIO_MODEL_MAX_CONTEXTS", mapping)
    with pytest.raises(lm_studio.LMStudioStartupError, match="positive integers"):
        lm_studio.resolve_max_context("custom-local")


def test_lmstudio_preflight_failure_does_not_unload(monkeypatch):
    from cli import lm_studio

    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    monkeypatch.setenv("LM_STUDIO_MODEL_MAX_CONTEXTS", '{"custom-local": 32768}')
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 1, "", "missing")

    with pytest.raises(lm_studio.LMStudioStartupError, match="preflight"):
        lm_studio.prepare_lm_studio_model("custom-local", runner=runner)
    assert calls == [
        ["lms", "ps", "--json"],
        ["lms", "load", "--estimate-only", "custom-local", "--context-length", "32768", "--identifier", "custom-local"],
    ]
    assert not any("unload" in call for call in calls)


def test_lmstudio_remote_base_url_uses_cli_host(monkeypatch):
    from cli import lm_studio

    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    lm_studio.prepare_lm_studio_model(
        "qwen3.5-122b-a10b",
        runner=runner,
        base_url="http://remote-lmstudio:1234/v1",
    )
    assert calls == [
        ["lms", "ps", "--host", "remote-lmstudio", "--port", "1234", "--json"],
        ["lms", "load", "--estimate-only", "--host", "remote-lmstudio", "--port", "1234", "qwen3.5-122b-a10b", "--context-length", "262144", "--identifier", "qwen3.5-122b-a10b"],
        ["lms", "unload", "--host", "remote-lmstudio", "--port", "1234", "--all"],
        ["lms", "load", "--host", "remote-lmstudio", "--port", "1234", "qwen3.5-122b-a10b", "--context-length", "262144", "--identifier", "qwen3.5-122b-a10b"],
    ]


def test_lmstudio_env_base_url_uses_remote_startup_target(monkeypatch):
    from cli import lm_studio

    monkeypatch.setenv("LM_STUDIO_BASE_URL", "http://env-lmstudio:4321/v1")
    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    lm_studio.prepare_lm_studio_model("qwen3.5-122b-a10b", runner=runner)
    assert calls[0] == ["lms", "ps", "--host", "env-lmstudio", "--port", "4321", "--json"]
    assert calls[1][:7] == ["lms", "load", "--estimate-only", "--host", "env-lmstudio", "--port", "4321"]
    assert calls[2] == ["lms", "unload", "--host", "env-lmstudio", "--port", "4321", "--all"]


def test_lmstudio_env_base_url_uses_local_custom_port_startup_target(monkeypatch):
    from cli import lm_studio

    monkeypatch.setenv("LM_STUDIO_BASE_URL", "http://localhost:4321/v1")
    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    lm_studio.prepare_lm_studio_model("qwen3.5-122b-a10b", runner=runner)
    assert calls[0] == ["lms", "ps", "--host", "localhost", "--port", "4321", "--json"]
    assert calls[1][:7] == ["lms", "load", "--estimate-only", "--host", "localhost", "--port", "4321"]
    assert calls[2] == ["lms", "unload", "--host", "localhost", "--port", "4321", "--all"]


def test_lmstudio_programmatic_base_url_uses_local_custom_port_startup_target(monkeypatch):
    from cli import lm_studio

    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    lm_studio.prepare_lm_studio_model(
        "qwen3.5-122b-a10b",
        runner=runner,
        base_url="http://127.0.0.1:4321/v1",
    )
    assert calls[0] == ["lms", "ps", "--host", "127.0.0.1", "--port", "4321", "--json"]
    assert calls[1][:7] == ["lms", "load", "--estimate-only", "--host", "127.0.0.1", "--port", "4321"]
    assert calls[2] == ["lms", "unload", "--host", "127.0.0.1", "--port", "4321", "--all"]


def test_lmstudio_invalid_model_does_not_unload(monkeypatch):
    from cli import lm_studio

    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    calls = []

    def runner(cmd):
        calls.append(list(cmd))
        return subprocess.CompletedProcess(cmd, 0, "", "")

    with pytest.raises(lm_studio.LMStudioStartupError, match="unavailable"):
        lm_studio.prepare_lm_studio_model("unknown-model", runner=runner)
    assert calls == []


def test_trading_graph_prepares_lmstudio_env_only_startup_url(monkeypatch, tmp_path):
    import tradingagents.graph.trading_graph as trading_graph

    prepared = []
    monkeypatch.setenv("LM_STUDIO_BASE_URL", "http://env-lmstudio:4321/v1")
    monkeypatch.setattr(trading_graph, "prepare_lm_studio_models", lambda models, **kwargs: prepared.append((tuple(models), kwargs)))
    monkeypatch.setattr(trading_graph.TradingAgentsGraph, "_create_tool_nodes", lambda self: {})

    class DummySetup:
        def __init__(self, *args, **kwargs):
            pass
        def setup_graph(self, selected_analysts):
            class Workflow:
                def compile(self):
                    return object()
            return Workflow()

    monkeypatch.setattr(trading_graph, "GraphSetup", DummySetup)
    monkeypatch.setattr(trading_graph, "TradingMemoryLog", lambda config: object())
    monkeypatch.setattr(trading_graph, "create_llm_client", lambda **kwargs: type("C", (), {"get_llm": lambda self: object()})())

    config = {
        "llm_provider": "lmstudio",
        "quick_think_llm": "qwen3.5-122b-a10b",
        "deep_think_llm": "custom-local",
        "data_cache_dir": str(tmp_path / "cache"),
        "results_dir": str(tmp_path / "results"),
        "max_debate_rounds": 1,
        "max_risk_discuss_rounds": 1,
    }

    trading_graph.TradingAgentsGraph(["market"], config=config)
    assert prepared == [(('qwen3.5-122b-a10b', 'custom-local'), {"base_url": "http://env-lmstudio:4321/v1"})]


def test_trading_graph_prepares_lmstudio_programmatic_config(monkeypatch, tmp_path):
    import tradingagents.graph.trading_graph as trading_graph

    prepared = []
    monkeypatch.setattr(trading_graph, "prepare_lm_studio_models", lambda models, **kwargs: prepared.append((tuple(models), kwargs)))
    monkeypatch.setattr(trading_graph.TradingAgentsGraph, "_create_tool_nodes", lambda self: {})

    class DummySetup:
        def __init__(self, *args, **kwargs):
            pass
        def setup_graph(self, selected_analysts):
            class Workflow:
                def compile(self):
                    return object()
            return Workflow()

    monkeypatch.setattr(trading_graph, "GraphSetup", DummySetup)
    monkeypatch.setattr(trading_graph, "TradingMemoryLog", lambda config: object())
    monkeypatch.setattr(trading_graph, "create_llm_client", lambda **kwargs: type("C", (), {"get_llm": lambda self: object()})())

    config = {
        "llm_provider": "lmstudio",
        "quick_think_llm": "qwen3.5-122b-a10b",
        "deep_think_llm": "custom-local",
        "backend_url": "http://localhost:1234/v1",
        "data_cache_dir": str(tmp_path / "cache"),
        "results_dir": str(tmp_path / "results"),
        "max_debate_rounds": 1,
        "max_risk_discuss_rounds": 1,
    }

    trading_graph.TradingAgentsGraph(["market"], config=config)
    assert prepared == [(("qwen3.5-122b-a10b", "custom-local"), {"base_url": "http://localhost:1234/v1"})]
    assert config["_lmstudio_prepared"] is True


def test_lmstudio_startup_failure_paths(monkeypatch):
    from cli import lm_studio

    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: None)
    with pytest.raises(lm_studio.LMStudioStartupError, match="lms"):
        lm_studio.prepare_lm_studio_model("qwen3.5-122b-a10b")

    monkeypatch.setattr(lm_studio.shutil, "which", lambda name: "/usr/local/bin/lms")
    with pytest.raises(lm_studio.LMStudioStartupError, match="unavailable"):
        lm_studio.build_load_command("unknown-model")

    monkeypatch.setitem(lm_studio.LM_STUDIO_MAX_CONTEXT_BY_MODEL, "bad-model", "max")
    with pytest.raises(lm_studio.LMStudioStartupError, match="unavailable"):
        lm_studio.build_load_command("bad-model")

    def failed_unload(cmd):
        return subprocess.CompletedProcess(cmd, 1 if "unload" in cmd else 0, "", "boom")

    with pytest.raises(lm_studio.LMStudioStartupError, match="unload"):
        lm_studio.prepare_lm_studio_model("qwen3.5-122b-a10b", runner=failed_unload)

    def failed_load(cmd):
        return subprocess.CompletedProcess(cmd, 1 if cmd[:2] == ["lms", "load"] and "--estimate-only" not in cmd else 0, "", "boom")

    with pytest.raises(lm_studio.LMStudioStartupError, match="load"):
        lm_studio.prepare_lm_studio_model("qwen3.5-122b-a10b", runner=failed_load)
