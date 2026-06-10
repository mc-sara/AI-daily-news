# AI Daily News

一个本地运行的每日 AI 资讯简报任务，用 Python 标准库抓取多类真实来源，生成 Markdown 简报。

仓库目标：

- 每天聚合 AI 新闻、论文、GitHub Trending、中文 AI 媒体和可选社交来源。
- 输出 `output/YYYY-MM-DD.md` 和 `output/latest.md`。
- GitHub Trending 只提取真实 `/owner/repo` 仓库链接，并读取 README 后生成一句中文摘要，避免把导航链接当成项目。
- 定时任务可接入 Hermes cron，也可用系统 cron/launchd 单独运行。

## 数据来源

当前脚本会尝试读取：

- OpenAI News RSS
- Hugging Face Blog RSS
- arXiv API：`cs.AI`、`cs.CL`、`cs.LG`、`cs.RO`
- GitHub Trending daily，并读取仓库 README 生成摘要
- 量子位/QbitAI RSS：`https://www.qbitai.com/feed`
- 小红书：可选，需要本机安装并登录 `xhs` CLI
- X/Twitter：按用户偏好默认禁用，不采集

## 目录结构

```text
.
├── scripts/
│   ├── generate_ai_news_daily.py   # 主生成脚本
│   └── fetch_social_sources.py     # 中文媒体/可选社交来源辅助脚本
├── examples/
│   └── latest.sample.md            # 示例输出
├── output/                         # 本地生成目录，默认不提交
├── requirements.txt                # 当前仅使用 Python 标准库；可选 xhs CLI 不在此安装
├── .env.example                    # 可选环境变量示例
└── README.md
```

## 快速运行

要求：Python 3.10+。

```bash
python3 scripts/generate_ai_news_daily.py
```

默认输出：

```text
output/YYYY-MM-DD.md
output/latest.md
```

也可以指定输出目录：

```bash
AI_NEWS_OUT_DIR=/Users/sara/ai-news-daily python3 scripts/generate_ai_news_daily.py
```

如果需要指定辅助脚本路径：

```bash
AI_NEWS_SOCIAL_SCRIPT=/path/to/fetch_social_sources.py python3 scripts/generate_ai_news_daily.py
```

## Hermes cron 示例

如果用 Hermes cron/no-agent 运行，可让定时任务执行：

```bash
cd /Users/sara/projects/AI-daily-news
AI_NEWS_OUT_DIR=/Users/sara/ai-news-daily python3 scripts/generate_ai_news_daily.py
```

脚本成功时会打印：

```text
AI 简报已生成：...
latest.md 已更新：...
条目数：...；来源状态数：...
```

## GitHub Trending 摘要规则

脚本会：

1. 访问 `https://github.com/trending?since=daily`。
2. 只从每个 `<article>` 的仓库标题区域提取真实 `/owner/repo`。
3. 过滤 `sponsors/explore`、`trending/developers`、`trending/<language>` 等导航或伪链接。
4. 通过 GitHub README API 读取 README；失败时回退到 raw README 常见路径。
5. 过滤 README 中 badge、banner、图片、HTML 属性等噪声。
6. 生成一句中文摘要，并在“为什么值得看”中说明 README 已被读取和压缩。

## 隐私与凭据

- 仓库不需要提交 API key、token、cookies、数据库或聊天记录。
- `.env`、日志、缓存和每日生成输出默认被 `.gitignore` 排除。
- 如果安装并登录 `xhs` CLI，登录状态保存在本机 CLI 自己的配置中，不应提交到本仓库。

## 可选：小红书来源

小红书来源依赖外部 CLI，未安装或未登录时脚本不会报错，只会在“来源状态”中说明不可用。

参考命令示例：

```bash
pipx install xiaohongshu-cli
xhs login
```

## 验证

```bash
python3 -m py_compile scripts/generate_ai_news_daily.py scripts/fetch_social_sources.py
AI_NEWS_OUT_DIR=/tmp/ai-news-daily-test python3 scripts/generate_ai_news_daily.py
```
