# Slice Plan: Add LM Studio Local Provider Support

## Context and constraints
- Workflow mode is `plan`; no production code changes are included in this slice plan.
- No unique current-spec/alignment artifact was provided for this workflow session.
- Legacy fallback `docs/agent/current_spec.md` is not present, so there is no prior spec to rely on.
- The referenced vertical-slice workflow skill file `.pi/skills/vertical-slice-workflow/SKILL.md` is not present in this repository checkout.
- I attempted to fetch current LM Studio documentation through the available web search tool, but the tool returned an authorization error. The plan therefore uses the widely documented LM Studio OpenAI-compatible local server convention: `http://localhost:1234/v1`, with no meaningful API key required by default.
- Existing Ollama support is the model to mirror: provider appears in the CLI dropdown, uses an OpenAI-compatible client path, defaults to a local `/v1` endpoint, can be overridden by an environment variable, does not prompt for an API key, allows custom model IDs, and documents the setup in README / `.env.example`.

## Chosen next vertical slice
Add LM Studio as a first-class local LLM provider end-to-end, following the existing Ollama user experience.

This is one user-visible slice: a user running the interactive CLI can select **LM Studio**, see which LM Studio endpoint will be used, select or enter model IDs served by LM Studio, and run the existing analysis graph through the OpenAI-compatible LM Studio server without being asked for an API key.

## Expected user-visible behavior
- In the interactive CLI provider step, users see a new `LM Studio` option near `Ollama`.
- When `LM Studio` is selected:
  - The default endpoint is `http://localhost:1234/v1`.
  - `LM_STUDIO_BASE_URL` can override the endpoint, analogous to `OLLAMA_BASE_URL`.
  - The CLI prints a confirmation message such as `Using LM Studio at http://localhost:1234/v1`, including an origin note when the value came from `LM_STUDIO_BASE_URL`.
  - The CLI shows a soft warning for malformed-looking LM Studio URLs, and may also warn when the URL does not include the common OpenAI-compatible `/v1` path.
  - The CLI confirms the LM Studio endpoint in the main orchestration flow before `ensure_api_key()` and before quick/deep model selection.
  - The CLI does not prompt for an API key.
  - The model selection step offers a small set of reasonable LM Studio model examples plus `Custom model ID` so users can type the exact identifier exposed by their local LM Studio server.
- Programmatic configuration also works by setting:
  - `TRADINGAGENTS_LLM_PROVIDER=lmstudio`
  - `TRADINGAGENTS_LLM_BACKEND_URL=http://localhost:1234/v1` only when overriding the default is desired
  - `TRADINGAGENTS_QUICK_THINK_LLM=<local-model-id>`
  - `TRADINGAGENTS_DEEP_THINK_LLM=<local-model-id>`
- Existing providers, especially Ollama, keep their current behavior.

## Acceptance criteria
1. Provider registration
   - `lmstudio` is accepted by the LLM client factory as an OpenAI-compatible provider.
   - The OpenAI-compatible client resolves LM Studio to `http://localhost:1234/v1` by default.
   - `LM_STUDIO_BASE_URL` overrides the default at call time.
   - LM Studio uses a harmless placeholder API key internally when the OpenAI-compatible client requires one, matching the no-auth local-runtime behavior used for Ollama.

2. CLI flow
   - The provider dropdown includes `LM Studio`.
   - Selecting `LM Studio` returns provider key `lmstudio` and the resolved endpoint.
   - The main CLI orchestration invokes LM Studio/local-provider endpoint confirmation before `ensure_api_key()` and before quick/deep model selection, mirroring the existing Ollama sequencing.
   - Selecting `LM Studio` does not call an API-key prompt for a required key.
   - The endpoint confirmation mirrors the Ollama flow and includes a soft warning for obviously malformed URLs, adjusted for LM Studio’s common port `1234`; consider also warning when an LM Studio URL is missing `/v1`.
   - Quick/deep model selection works and includes `Custom model ID`.

3. Model catalog and validation
   - `lmstudio` has quick/deep model option lists in the shared model catalog.
   - `lmstudio` validation accepts arbitrary custom model IDs, like Ollama and OpenRouter.
   - Existing known-model behavior for hosted providers is unchanged.

4. Documentation and examples
   - `.env.example` documents `LM_STUDIO_BASE_URL` and the default `http://localhost:1234/v1` endpoint.
   - `README.md` documents how to start LM Studio’s local server, select/configure `llm_provider: "lmstudio"`, and enter the model ID shown by LM Studio.
   - Documentation positions LM Studio next to Ollama as a local-model option.

5. Regression safety
   - Existing Ollama tests/behavior continue to pass.
   - Existing hosted provider API-key mappings are unchanged.

## Files to touch
Primary production files:
- `cli/utils.py`
  - Add `LM Studio` to the provider list with default endpoint resolution.
  - Add endpoint confirmation helper or generalize the existing Ollama confirmation helper so both local providers share the same style.
  - Expose enough provider/endpoint information for the entry-point orchestration to confirm LM Studio before API-key and model prompts.
- `cli/main.py`
  - Add the LM Studio/local-provider confirmation branch in the interactive flow before `ensure_api_key()` and before quick/deep model selection.
  - Preserve the existing Ollama confirmation behavior and keep hosted-provider sequencing unchanged.
- `tradingagents/llm_clients/factory.py`
  - Add `lmstudio` to the OpenAI-compatible provider list.
- `tradingagents/llm_clients/openai_client.py`
  - Add `lmstudio` to provider base URLs.
  - Add `LM_STUDIO_BASE_URL` override handling.
  - Treat LM Studio as no-auth/local-runtime when configuring `ChatOpenAI`.
- `tradingagents/llm_clients/api_key_env.py`
  - Add `"lmstudio": None`.
- `tradingagents/llm_clients/model_catalog.py`
  - Add `lmstudio` quick/deep options with `Custom model ID`.
- `tradingagents/llm_clients/validators.py`
  - Accept arbitrary `lmstudio` model IDs.

Documentation/config examples:
- `.env.example`
  - Document `LM_STUDIO_BASE_URL`.
- `README.md`
  - Add LM Studio setup text near the existing local-model/Ollama section.
  - Also update the provider list / Python usage / implementation-details areas that enumerate supported providers so LM Studio is documented consistently, not only in the local-model setup paragraph.

Tests to add or update:
- Update the existing matching test files for CLI provider selection, API-key mapping, model catalog, validators, OpenAI-compatible client/provider factory, and main CLI orchestration. These tests are required for this slice; do not leave LM Studio coverage conditional on missing files.
- Required LM Studio assertions:
  - `lmstudio` is explicitly registered in `PROVIDER_API_KEY_ENV` with value `None`.
  - `ensure_api_key("lmstudio")` does not prompt.
  - `select_llm_provider()` exposes `LM Studio` and returns `("lmstudio", resolved_url)` when selected.
  - LM Studio endpoint confirmation covers the default URL, `LM_STUDIO_BASE_URL`, malformed URL warnings, and the optional soft warning for URLs missing `/v1` if implemented.
  - `cli/main.py` invokes the LM Studio endpoint confirmation before `ensure_api_key()` and before model selection.
  - `get_model_options("lmstudio", "quick"/"deep")` includes `custom`.
  - `validate_model("lmstudio", "any-local-model") is True`, alongside explicit registration assertions so fallback behavior for unknown providers cannot satisfy the test by itself.
  - factory/client recognizes `lmstudio` as OpenAI-compatible.
  - client/factory endpoint resolution covers default `http://localhost:1234/v1`, `LM_STUDIO_BASE_URL`, and explicit `base_url` precedence over the environment/default.

## Verification steps
1. Static/unit verification
   - Run the project’s relevant Python tests, or at minimum:
     - `pytest tests` if the full suite is available and practical.
     - Targeted tests for LLM client/provider/model-catalog behavior.
   - Confirm no regression for Ollama-specific tests.

2. CLI behavior verification without a live model call
   - Exercise or test provider selection with `LM Studio` chosen.
   - Verify the resolved default endpoint is `http://localhost:1234/v1` when `LM_STUDIO_BASE_URL` is unset.
   - Verify the resolved endpoint uses `LM_STUDIO_BASE_URL` when set.
   - Verify no API-key prompt is required for `lmstudio`.
   - Verify quick/deep model prompts appear and `Custom model ID` is accepted.

3. Optional live smoke test with LM Studio running
   - In LM Studio, start the local OpenAI-compatible server.
   - Load a chat model and note the served model ID.
   - Run the CLI, select `LM Studio`, select or enter the served model ID for quick/deep thinking, and run a shallow analysis on a simple ticker/date.
   - Expected result: requests are sent to the LM Studio local server and the analysis proceeds to generate normal TradingAgents reports.

## Out of scope for this slice
- Auto-discovering LM Studio’s currently loaded models from its local server.
- Adding Docker-managed LM Studio service support.
- Changing prompts, agent graph behavior, trading logic, data vendors, or report formatting.
- Adding authentication support for nonstandard LM Studio gateways beyond allowing users to set a custom base URL.
