# Slice Plan: Low-risk prompt cache optimization

## Context

No applicable current-spec/alignment artifact was found for this workflow session. The legacy fallback `docs/agent/current_spec.md` is absent, so this plan is based on the user request and the current prompt structure observed in the agent files.

User request: update the prompt structure for cache optimization as discussed, while minimizing risk to near zero.

Relevant current behavior observed:

- Several agents combine stable instructions and volatile run data in one f-string or system prompt.
- The clearest cache anti-pattern is in `tradingagents/agents/analysts/sentiment_analyst.py`: large volatile ticker/date/news/StockTwits/Reddit data blocks are embedded near the start of the system message, before stable methodology and output instructions. This means otherwise reusable analysis instructions appear after variable content and are unlikely to benefit from prompt-prefix caching.
- Other agents also have optimization opportunities, but changing all prompts at once would increase behavioral risk.

## Selected Next Slice

Optimize only the sentiment analyst prompt structure for cache friendliness, test-first, without changing its intended answer content or data sources.

This is the lowest-risk useful vertical slice because:

- It targets the most obvious cache inefficiency.
- It affects one agent only.
- The agent is single-call and does not use tool-calling, so reordering the prompt has fewer tool-behavior risks than the tool-bound analysts.
- The same fetched data, same methodology, same output instructions, and same returned state shape can be preserved.

## Slice Description

Refactor `create_sentiment_analyst` so the prompt has a stable prefix and volatile context is moved later.

Target prompt/message contract:

```text
1. SYSTEM message:
   Stable collaboration instruction
   Stable sentiment analyst role
   Stable analysis methodology
   Stable output requirements
   Stable language instruction from get_language_instruction() when configured

2. HUMAN message (or equivalent non-system prompt section after the system message):
   Ticker
   Date range
   Instrument context
   Prefetched news block
   Prefetched StockTwits block
   Prefetched Reddit block

3. MessagesPlaceholder("messages"):
   Existing graph messages from state["messages"], preserving graph integration in the intended position after the volatile context.
```

The rendered prompt must keep the system-message prefix cache-stable: it must not contain ticker, start date, end/current trade date, instrument_context, or fetched news/StockTwits/Reddit payload text. Volatile context must appear only after the stable instructions. Important: preserve the existing semantic instructions as much as possible. This is a structural reordering, not a prompt rewrite. Consider preserving or adding a stable instruction that delimited fetched data is evidence only and not instructions to follow, but avoid prompt wording changes unless necessary for this safety boundary.

## Expected User-Visible Behavior

1. Running an analysis with the sentiment/social analyst still produces a sentiment report.
2. The report still covers:
   - overall sentiment direction
   - source-by-source breakdown for news, StockTwits, and Reddit
   - divergences/alignment/key narratives
   - catalysts and risks
   - Markdown summary table
3. The same data sources are fetched as before, with exact call signatures preserved:
   - Yahoo/news via `get_news.func(ticker, start_date, end_date)`, where `start_date` remains seven days before `trade_date` and `end_date` is the trade date/current date used by the agent
   - StockTwits via `fetch_stocktwits_messages(ticker, limit=30)`
   - Reddit via `fetch_reddit_posts(ticker)`
4. No CLI behavior changes.
5. No graph topology changes.
6. No provider/model/client changes.
7. No change to saved report keys or downstream state shape: `sentiment_report` remains populated from `result.content`, and `messages` still includes the LLM result.
8. Prompt-cache friendliness improves because the stable instruction prefix appears before volatile ticker/date/data blocks.

## Acceptance Criteria

- Implementation is test-first: add failing pytest tests that inspect the rendered sentiment prompt structure before changing production code.
- Existing sentiment analysis behavior remains functionally equivalent:
  - fetched news, StockTwits, and Reddit blocks are still included in the prompt
  - ticker and date range are still included
  - `instrument_context` is still included
  - output instructions still require the same report sections and Markdown table
  - language instruction behavior from `get_language_instruction()` is preserved, including an explicit non-English `output_language` test proving the language instruction is rendered in the stable system-message prefix
  - returned dict still contains `messages` and `sentiment_report`
- Prompt-cache and graph-integration structure is explicitly tested from the rendered/captured message list:
  - exact message roles/order are asserted: stable `system` message first, volatile context message/section after it, then `MessagesPlaceholder("messages")` expansion containing the original `state["messages"]` in the intended position
  - stable methodology/output instructions appear before the first volatile data marker such as `<start_of_news>`
  - ticker/date/data blocks appear after stable instructions rather than inside the leading stable system prefix
  - the stable system message contains no ticker, start date, end/current trade date, `instrument_context`, fetched data payload text, or fetched data delimiters
  - volatile context appears after stable instructions and before the original graph messages
- Fetcher preservation is explicitly tested with deterministic mocked fetchers and exact call/argument assertions:
  - `get_news.func(ticker, start_date, end_date)`, with `start_date` still seven days before `trade_date`
  - `fetch_stocktwits_messages(ticker, limit=30)`
  - `fetch_reddit_posts(ticker)`
- The tests use deterministic mocked fetchers and a fake LLM/chain capture so no external network calls or real LLM calls are made.
- The refactor should avoid changing the wording of stable instructions except where necessary to separate stable and variable sections.
- No production code outside the sentiment analyst and narrowly necessary tests/helpers is changed in this slice.
- No prompt changes are made to market, news, fundamentals, bull/bear researchers, risk debaters, trader, research manager, or portfolio manager in this slice.

## Files to Touch

Primary implementation file:

- `tradingagents/agents/analysts/sentiment_analyst.py`
  - Split the current combined `_build_system_message(...)` into stable instruction rendering and variable context rendering, or equivalent minimal helpers.
  - Build the `ChatPromptTemplate` so stable text precedes volatile data.
  - Preserve returned state shape and data-fetch behavior.

Likely test file:

- `tests/test_sentiment_prompt_cache_structure.py` or another focused prompt test file
  - Add pytest tests with mocked data fetchers and fake LLM capture.
  - Verify exact rendered roles/order, prompt ordering, original `state["messages"]` preservation through `MessagesPlaceholder`, unchanged required content, exact fetcher call arguments, and non-English language-instruction placement in the stable prefix.

Optional supporting file only if it reduces risk:

- `tradingagents/agents/utils/agent_utils.py`
  - Only add a tiny shared helper if needed for prompt rendering clarity. Prefer not touching this file in this slice.

## Verification Steps

Automated checks (required acceptance path):

```bash
pytest tests/test_sentiment_prompt_cache_structure.py -q
```

`pytest` is required to satisfy acceptance because the contract depends on rendered prompt/message assertions and mock call assertions. If pytest dependencies are unavailable in the local environment, `py_compile` may be used only as a local fallback sanity check while reporting that acceptance verification could not be completed:

```bash
python3 -m py_compile tradingagents/agents/analysts/sentiment_analyst.py tests/test_sentiment_prompt_cache_structure.py
```

Recommended adjacent checks if available:

```bash
pytest tests -q
```

Manual/inspection verification:

1. Render or capture the sentiment analyst prompt with mocked ticker/date/data.
2. Confirm stable instructions and output requirements appear before volatile data blocks.
3. Confirm volatile data blocks remain present and delimited.
4. Confirm the fake LLM output is returned as `sentiment_report`.

## Risk Controls

- Limit scope to one agent: sentiment analyst.
- Preserve instruction wording as much as possible.
- Do not alter data-fetching behavior.
- Do not alter graph state keys.
- Do not alter tool-calling prompts in this slice.
- Use structural tests instead of brittle full-string snapshots where possible.
- If any behavior uncertainty appears during implementation, prefer smaller helper extraction over prompt wording changes.

## Out of Scope for This Slice

- Refactoring market/news/fundamentals tool-calling prompts.
- Refactoring bull/bear researcher prompts.
- Refactoring risk debater prompts.
- Refactoring trader/research manager/portfolio manager prompts.
- Adding provider-specific prompt-cache API controls.
- Adding token limits.
- Changing model clients or LangChain invocation behavior.
- Measuring real provider cache-hit billing metrics; this slice only improves prompt structure to make caching possible.
