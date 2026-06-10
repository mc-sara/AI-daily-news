# Copilot instructions for AI Daily News

## Build, test, and validation

- Python 3.10+; the project uses the Python standard library only.
- Run the generator locally:
  - `python3 scripts/generate_ai_news_daily.py`
  - `AI_NEWS_OUT_DIR=/tmp/ai-news-daily python3 scripts/generate_ai_news_daily.py`
- Syntax-check the scripts:
  - `python3 -m py_compile scripts/generate_ai_news_daily.py scripts/fetch_social_sources.py`
  - Single-file check: `python3 -m py_compile scripts/generate_ai_news_daily.py`
- There is no separate lint/test framework committed in the repo; use the commands above for validation.

## High-level architecture

- `scripts/generate_ai_news_daily.py` is the main orchestrator. It fetches OpenAI News RSS, Hugging Face Blog RSS, arXiv, GitHub Trending, and the optional local social-source payload, then renders `output/YYYY-MM-DD.md` and `output/latest.md`.
- `scripts/fetch_social_sources.py` is a helper that reports optional source items and source status. It reads QbitAI RSS, disables X/Twitter by policy, and only uses `xhs` when the CLI is installed and logged in.
- GitHub Trending handling is intentionally strict: it extracts only real `/owner/repo` links from the trending page, filters navigation noise, reads each repo README, and converts it into a short Chinese explanation.
- The generator is deterministic and cron-safe: it does not call an LLM provider, and failures are surfaced as source-status entries instead of fabricated content.

## Key conventions

- Preserve the Chinese report style and the section layout in the generated Markdown: 今日重点、中文 AI 媒体观察、产品与大模型应用、论文与技术、开源项目/工具、对 Sara 的求职启发、来源状态.
- Keep output paths and overrides intact: `AI_NEWS_OUT_DIR` changes the destination directory, and `AI_NEWS_SOCIAL_SCRIPT` points to the helper script.
- Do not commit generated files under `output/`; the repository ignores those reports by default.
- When changing RSS/HTML parsing, keep the existing noise filters and README summarization rules so badges, banners, and navigation links do not leak into summaries.
- Keep optional-source behavior non-fatal: missing `xhs`, unauthenticated `xhs`, or a failed social helper should still produce a report with a clear status line.
