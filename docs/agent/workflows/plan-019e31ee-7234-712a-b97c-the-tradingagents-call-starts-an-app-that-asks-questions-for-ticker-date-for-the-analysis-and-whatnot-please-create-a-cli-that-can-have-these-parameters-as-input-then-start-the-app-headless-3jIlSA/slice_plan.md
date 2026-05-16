# Slice Plan: Headless CLI analysis run

## Context

No applicable current-spec/alignment artifact was found for this workflow session. The legacy fallback `docs/agent/current_spec.md` is absent, so this plan is based on the user request and the current code structure observed in `cli/main.py`, `cli/utils.py`, `main.py`, and `pyproject.toml`.

Current behavior: `tradingagents analyze` starts an interactive Typer/Questionary/Rich TUI flow that prompts for ticker, analysis date, analysts, research depth, provider/backend, models, provider thinking options, save choice, and display choice. The interactive provider flow can call `ensure_api_key()`, which may prompt via `questionary.password()` and mutate `.env`. `main.py` contains a hard-coded non-CLI example.

User request: allow those parameters to be supplied as CLI input and then start the analysis headless, without the interactive questions/app UI.

## Selected Next Slice

Add a single end-to-end headless path to the existing `tradingagents analyze` command, implemented test-first.

The slice should let a user run a full analysis from the terminal with explicit CLI options, with no interactive prompts, no `.env` mutation, and no Rich Live dashboard, while reusing the same TradingAgentsGraph execution/checkpoint/report-saving behavior as the interactive flow.

Example target command shape:

```bash
tradingagents analyze \
  --headless \
  --ticker AAPL \
  --date 2024-05-10 \
  --analysts market,news,fundamentals \
  --research-depth 1 \
  --llm-provider openai \
  --quick-thinker gpt-5.4-mini \
  --deep-thinker gpt-5.4 \
  --provider-thinking medium \
  --output-language English \
  --save-path reports/AAPL_2024-05-10
```

## Expected User-Visible Behavior

1. Running `tradingagents analyze` without `--headless` keeps the current interactive behavior unchanged.
2. Running `tradingagents analyze --headless ...` does not call Questionary prompts, `typer.prompt`, `ensure_api_key()` prompting, or open the Rich Live dashboard.
3. Headless-only data options supplied without `--headless` are rejected with a clear CLI error rather than being silently ignored or changing the interactive flow. `--checkpoint` and `--clear-checkpoints` remain valid for both modes.
4. In headless mode, required run inputs are accepted from options:
   - ticker symbol
   - analysis date
   - selected analysts
   - research depth
   - LLM provider
   - provider/backend selection (explicit backend override only for providers whose downstream client consumes it)
   - quick/shallow thinker model
   - deep thinker model
   - output language
   - optional provider thinking settings where applicable
   - checkpoint/clear-checkpoints behavior
   - optional save path
5. If required headless inputs are missing or invalid, the command fails quickly with a clear CLI error instead of prompting.
6. Headless credential handling is non-interactive:
   - For keyed providers, resolve the required env var using the same provider-to-env mapping as `ensure_api_key()`/`get_api_key_env()`.
   - If a required env var is missing, fail before graph execution with a clear message naming the missing env var and provider.
   - Never prompt for an API key and never create/touch/write `.env` in headless mode.
   - Local providers that do not require keys, such as `ollama` and `lmstudio`, are exempt from API-key validation.
7. Provider/backend semantics are explicit and testable:
   - Supported `--llm-provider` values include the interactive provider keys: `openai`, `google`, `anthropic`, `xai`, `deepseek`, `qwen`, `qwen-cn`, `glm`, `glm-cn`, `minimax`, `minimax-cn`, `openrouter`, `ollama`, and `lmstudio`.
   - Azure backend override/support is out of scope for this slice because current endpoint/API-version/deployment wiring is not bounded enough for this headless CLI change; do not expose or claim Azure support unless a later slice adds `tradingagents/llm_clients/azure_client.py` requirements and tests.
   - Defaults and required env vars mirror the interactive/provider helpers and must be covered by tests:
     - `openai` -> `https://api.openai.com/v1`, env `OPENAI_API_KEY`
     - `anthropic` -> `https://api.anthropic.com/`, env `ANTHROPIC_API_KEY`
     - `xai` -> `https://api.x.ai/v1`, env `XAI_API_KEY`
     - `deepseek` -> `https://api.deepseek.com`, env `DEEPSEEK_API_KEY`
     - `qwen` -> `https://dashscope-intl.aliyuncs.com/compatible-mode/v1`, env `DASHSCOPE_API_KEY`
     - `qwen-cn` -> `https://dashscope.aliyuncs.com/compatible-mode/v1`, env `DASHSCOPE_API_KEY`
     - `glm` -> Z.AI international `https://api.z.ai/api/paas/v4/`, env `ZHIPU_API_KEY`
     - `glm-cn` -> BigModel China `https://open.bigmodel.cn/api/paas/v4/`, env `ZHIPU_CN_API_KEY`
     - `minimax` -> `https://api.minimax.io/v1`, env `MINIMAX_API_KEY`
     - `minimax-cn` -> `https://api.minimaxi.com/v1`, env `MINIMAX_API_KEY`
     - `openrouter` -> `https://openrouter.ai/api/v1`, env `OPENROUTER_API_KEY`
     - `ollama` -> `OLLAMA_BASE_URL` or `http://localhost:11434/v1`, no API key required
     - `lmstudio` -> `LM_STUDIO_BASE_URL` or `http://localhost:1234/v1`, no API key required
   - `--backend-url` overrides only providers whose configured base URL is actually consumed by their downstream client/config path; tests must prove explicit override propagation for each supported override path rather than merely accepting the option.
   - `google` has `backend_url=None` unless explicitly supported by current config/client behavior; do not claim base URL override behavior for Google unless tests prove it is consumed.
   - Regional provider keys (`qwen-cn`, `glm-cn`, `minimax-cn`) are accepted directly in headless mode; headless mode does not ask secondary region questions.
8. Provider thinking option semantics are explicit:
   - Omitting `--provider-thinking` in headless mode means no provider-thinking config is set (`None`), not the interactive prompt default. Interactive defaults remain unchanged.
   - For `openai`, allowed values are `low`, `medium`, and `high`; map to `openai_reasoning_effort`.
   - For `anthropic`, allowed values are `low`, `medium`, and `high`; map to `anthropic_effort`.
   - For `google`, allowed values are `minimal` and `high`; map to `google_thinking_level`.
   - Providers without provider-thinking support reject `--provider-thinking` with a clear error.
   - Tests include positive mapping for OpenAI and at least one non-OpenAI provider, plus invalid-value and unsupported-provider cases.
9. The headless run prints concise progress/status messages suitable for logs/CI, for example start message, selected config summary, completion message, decision summary path.
10. On successful completion, the command saves reports automatically without asking "Save report?".
11. The generated report content/layout uses the existing `save_report_to_disk(...)` implementation so output files remain compatible with current report folders.
12. Save-path behavior is deterministic and safe:
    - If `--save-path` is omitted, use `reports/{TICKER}_{YYYY-MM-DD}` where `{TICKER}` is the validated ticker component and the date is the analysis date.
    - The default target directory must not already exist; fail before graph execution if it exists.
    - If the user supplies `--save-path`, use that exact path and let existing report-saving behavior determine overwrite semantics.
    - Report save failures after graph execution exit non-zero with a clear error and do not hide the underlying save exception.
13. The final decision is printed to stdout or summarized with the report path so a script can consume the result.

## Acceptance Criteria

- `tradingagents analyze` remains backward compatible and interactive by default.
- Implementation is test-first for this new public CLI path: add failing headless CLI tests before production changes.
- `tradingagents analyze --headless --ticker AAPL --date 2024-05-10 --analysts market --research-depth 1 --llm-provider openai --quick-thinker gpt-5.4-mini --deep-thinker gpt-5.4 --output-language English --save-path <tmpdir>` completes using the non-interactive code path when graph execution is mocked in tests.
- In headless tests, no interactive prompt functions are called: patch/assert against `questionary.select`, `questionary.text`, `questionary.password`, `typer.prompt`, and Rich Live dashboard construction/use.
- In headless credential tests, missing keyed-provider env vars produce a non-zero exit naming the env var and provider, do not call graph execution, do not call prompt functions, and do not call `dotenv.set_key`, `Path.touch`, or otherwise write `.env`.
- Local-provider headless tests for `ollama` and `lmstudio` do not require API keys and do not call credential prompts or `.env` writers.
- Invalid headless analyst names such as `--analysts market,bad` produce a non-zero exit and mention the allowed analyst keys.
- Missing required headless inputs produce a non-zero exit and identify the missing option(s).
- Input validation/error paths are covered and testable:
  - invalid date format rejects with expected `YYYY-MM-DD` guidance
  - future dates reject before graph execution
  - empty/whitespace ticker rejects
  - malformed ticker values reject using the existing `safe_ticker_component`-compatible rule: allowed characters/length must match that helper, and dot-only symbols are rejected
  - unsupported provider rejects and lists/mentions supported provider keys
  - invalid research depth rejects and mentions exact allowed values `1`, `3`, and `5`
  - empty `--quick-thinker` or `--deep-thinker` rejects
  - invalid provider thinking values reject and mention allowed values for the selected provider
  - omitted `--save-path` uses deterministic default `reports/{TICKER}_{YYYY-MM-DD}`
  - existing default save directory rejects before graph execution
  - report save failure exits non-zero with a clear error after graph execution, without hiding the save exception
  - headless-only options supplied without `--headless` are rejected
- Headless mode calls `TradingAgentsGraph` with the same selected analyst key ordering used by the interactive flow.
- Headless mode builds config consistently with the interactive flow:
  - `max_debate_rounds` and `max_risk_discuss_rounds` from research depth
  - `quick_think_llm` from quick/shallow thinker option
  - `deep_think_llm` from deep thinker option
  - `backend_url`, `llm_provider`, provider thinking options, `output_language`, and `checkpoint_enabled` set appropriately
- Provider/backend tests cover at least: OpenAI default backend, explicit `--backend-url` override for consumed override paths, `qwen-cn`/`glm` international/`glm-cn` China/`minimax-cn` backend defaults and env-var names, `OLLAMA_BASE_URL`, and `LM_STUDIO_BASE_URL` handling. Provider matrix/deep validation may live in helper-level tests to keep e2e CLI tests maintainable.
- Existing LM Studio preparation behavior is preserved for headless mode when `--llm-provider lmstudio` is selected, using the resolved/overridden backend URL.
- Checkpoint behavior is specified and verified for the headless path:
  - Headless mode uses `TradingAgentsGraph.propagate()` and tests graph checkpoint behavior (checkpoint setup, thread IDs, resume behavior, and clear-on-success semantics) for that path.
  - Do not claim parity with current interactive streaming internals, and do not scope a shared execution helper for both modes unless the implementation slice is explicitly expanded.
  - Interactive streaming behavior remains unchanged.
  - `--checkpoint` sets `checkpoint_enabled=True` for the headless graph config and passes through the graph checkpoint path.
  - `--clear-checkpoints` clears checkpoints before execution only after all headless inputs, credentials, and save-target preconditions have been validated; invalid inputs or missing credentials must not destructively clear checkpoints.
  - Tests verify `--checkpoint`, successful `--clear-checkpoints`, invalid-input-with-`--clear-checkpoints`, and missing-credentials-with-`--clear-checkpoints` behavior.

## Implementation Notes

- Prefer extracting small parsing/config-building helpers for the headless path where practical, especially provider/backend resolution, research-depth mapping, analyst ordering, provider thinking validation, and config assembly. Keep extraction minimal to avoid broad refactors and avoid changing interactive behavior.
- Avoid duplicating provider defaults in multiple places if a small shared provider metadata structure can serve both validation and tests.
- Do not call `ensure_api_key()` from the headless path because it is interactive and mutates `.env` when keys are missing.

## Files to Touch

Primary implementation files for the future implementation slice:

- `cli/main.py`
  - Add Typer options to `analyze` for headless mode.
  - Add parsing/validation helpers for headless options.
  - Add a headless execution helper that uses `TradingAgentsGraph.propagate()` and `save_report_to_disk(...)` but skips Live UI and post-run prompts.
  - Keep existing `run_analysis(...)` interactive behavior intact.

Likely supporting files:

- `cli/utils.py`
  - Optionally centralize provider metadata/default backend URL/API-key lookup helpers to avoid divergence.

Likely test files:

- `tests/test_headless_cli.py` or another CLI-focused test file
  - Add unit tests using Typer's `CliRunner` and monkeypatch/mocks for `TradingAgentsGraph`, LM Studio preparation, checkpoint clearing, credential env vars, prompt functions, dotenv writes, and report writing as needed.

Optional documentation if included in this slice:

- `README.md`
  - Add a short example of `tradingagents analyze --headless ...`.

Explicitly out of scope:

- `tradingagents/llm_clients/azure_client.py`
  - Do not touch unless Azure support is deliberately moved back into scope with endpoint/API-version/deployment requirements and tests.

## Verification Steps

Automated checks:

1. Run the new focused tests:

```bash
pytest tests/test_headless_cli.py -q
```

2. Run the existing test suite or at least CLI/LM Studio/checkpoint-adjacent tests:

```bash
pytest tests/test_lmstudio_support.py tests/test_headless_cli.py -q
```

3. Confirm Typer help includes the new options:

```bash
tradingagents analyze --help
```

Manual smoke check with mocked or real credentials/environment as appropriate:

```bash
tradingagents analyze \
  --headless \
  --ticker SPY \
  --date 2024-05-10 \
  --analysts market \
  --research-depth 1 \
  --llm-provider openai \
  --quick-thinker gpt-5.4-mini \
  --deep-thinker gpt-5.4 \
  --output-language English \
  --save-path reports/SPY_headless_smoke
```

Expected verification result:

- Command does not ask questions.
- Command does not launch the Rich Live app layout.
- Command does not create/touch/write `.env`.
- Command writes `complete_report.md` plus section files under the requested save path.
- Command prints a completion message and report location.

## Out of Scope for This Slice

- Adding new token-limit options for LLM calls.
- Redesigning the interactive TUI.
- Changing graph internals or agent prompts beyond using existing propagation/checkpoint APIs.
- Adding a separate executable entry point beyond the existing `tradingagents` Typer app.
- Supporting provider-specific settings that are not already represented in current interactive config, except as needed to expose/test existing provider thinking options in headless mode.
