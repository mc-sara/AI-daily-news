#!/usr/bin/env python3
"""Generate Sara's daily AI news briefing without relying on an LLM provider.

Cron-safe design:
- Fetches real, citable sources with urllib/subprocess.
- Uses scripts/fetch_social_sources.py for QbitAI + optional social status.
- Writes output/YYYY-MM-DD.md and output/latest.md by default; override with AI_NEWS_OUT_DIR.
- Prints a short success message for Hermes no_agent cron delivery.
"""
from __future__ import annotations

import base64
import datetime as _dt
import html
import json
import os
import re
import subprocess
import sys
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = Path(os.environ.get("AI_NEWS_OUT_DIR", PROJECT_ROOT / "output"))
SOCIAL_SCRIPT = Path(os.environ.get("AI_NEWS_SOCIAL_SCRIPT", PROJECT_ROOT / "scripts" / "fetch_social_sources.py"))
UA = "Mozilla/5.0 Hermes-AI-News-Daily/2.0 (+local cron)"
TIMEOUT = 25

RSS_SOURCES = [
    ("OpenAI News", "https://openai.com/news/rss.xml"),
    ("Hugging Face Blog", "https://huggingface.co/blog/feed.xml"),
]

AI_KEYWORDS = (
    "ai", "agent", "agents", "llm", "large language", "openai", "anthropic",
    "model", "multimodal", "robot", "vla", "codex", "chatgpt", "生成", "大模型",
    "智能体", "多模态", "具身", "机器人", "芯片", "算力", "开源", "自动驾驶",
)


def now_local() -> _dt.datetime:
    return _dt.datetime.now().astimezone()


def clean(s: Any, limit: int = 320) -> str:
    text = html.unescape(str(s or ""))
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = " ".join(text.replace("\n", " ").split())
    if len(text) > limit:
        return text[: limit - 1] + "…"
    return text


def is_readme_noise_line(raw: str, cleaned: str) -> bool:
    low_raw = raw.strip().lower()
    low = cleaned.strip().lower()
    if not low:
        return True
    if low_raw.startswith(("<", "![]", "[!", "![", "---", "<!--")):
        return True
    if any(k in low_raw for k in ["shields.io", "badge", "img.shields", "github.com/marketplace/actions", "github/workflows"]):
        return True
    if any(k in low for k in ["src=", "width=", "height=", "latest stable", "build status", "license", "coverage", "stars", "downloads"]):
        return True
    if len(low) < 18 and "/" in low:
        return True
    return False


def readme_excerpt(readme_text: str, limit: int = 140) -> str:
    """Return a useful README description, skipping badges, images, and title-only lines."""
    candidates: List[str] = []
    for raw in readme_text.splitlines():
        cleaned = clean(raw, 220).strip(" #`*_-—>•")
        if is_readme_noise_line(raw, cleaned):
            continue
        low = cleaned.lower()
        if "has moved" in low:
            continue
        candidates.append(cleaned)

    descriptive_keywords = (
        " is ", " are ", "built", "tool", "library", "framework", "app", "agent",
        "search", "index", "manage", "open source", "computer vision", "desktop",
    )
    for candidate in candidates:
        low = f" {candidate.lower()} "
        if len(candidate) >= 35 and any(k in low for k in descriptive_keywords):
            return clean(candidate, limit)
    for candidate in candidates:
        if len(candidate) >= 35:
            return clean(candidate, limit)
    if candidates:
        return clean(candidates[0], limit)
    return clean(readme_text, limit)


def fetch_url(url: str, timeout: int = TIMEOUT) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return raw.decode("utf-8", errors="replace")


def run_social_script() -> Dict[str, Any]:
    if not SOCIAL_SCRIPT.exists():
        return {
            "items": [],
            "source_status": [{"source": "本地社交抓取脚本", "status": "missing", "message": f"未找到 {SOCIAL_SCRIPT}"}],
        }
    try:
        p = subprocess.run(
            [sys.executable, str(SOCIAL_SCRIPT)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            timeout=80,
            check=False,
        )
        if p.returncode != 0:
            return {
                "items": [],
                "source_status": [{"source": "本地社交抓取脚本", "status": "error", "message": clean(p.stderr or p.stdout or f"exit {p.returncode}", 500)}],
            }
        return json.loads(p.stdout)
    except Exception as e:
        return {
            "items": [],
            "source_status": [{"source": "本地社交抓取脚本", "status": "error", "message": f"{type(e).__name__}: {e}"}],
        }


def parse_rss(name: str, url: str, limit: int = 8) -> tuple[List[Dict[str, str]], Dict[str, str]]:
    items: List[Dict[str, str]] = []
    try:
        raw = fetch_url(url)
        root = ET.fromstring(raw)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        nodes = root.findall(".//item")
        if nodes:
            for n in nodes[:limit]:
                title = clean(n.findtext("title"), 180)
                link = clean(n.findtext("link"), 500)
                summary = clean(n.findtext("description"), 280)
                pub = clean(n.findtext("pubDate"), 100)
                if title:
                    items.append({"source": name, "title": title, "url": link, "summary": summary, "published": pub})
        else:
            for n in root.findall(".//atom:entry", ns)[:limit]:
                title = clean(n.findtext("atom:title", default="", namespaces=ns), 180)
                link_node = n.find("atom:link", ns)
                link = clean(link_node.attrib.get("href", "") if link_node is not None else "", 500)
                summary = clean(n.findtext("atom:summary", default="", namespaces=ns), 280)
                pub = clean(n.findtext("atom:updated", default="", namespaces=ns), 100)
                if title:
                    items.append({"source": name, "title": title, "url": link, "summary": summary, "published": pub})
        return items, {"source": name, "status": "ok", "message": f"读取成功：{url}"}
    except Exception as e:
        return [], {"source": name, "status": "error", "message": f"读取失败：{url} ({type(e).__name__}: {e})"}


def fetch_arxiv(limit: int = 8) -> tuple[List[Dict[str, str]], Dict[str, str]]:
    query = "cat:cs.AI OR cat:cs.CL OR cat:cs.LG OR cat:cs.RO"
    params = urllib.parse.urlencode({
        "search_query": query,
        "sortBy": "submittedDate",
        "sortOrder": "descending",
        "max_results": str(limit),
    })
    url = "https://export.arxiv.org/api/query?" + params
    try:
        raw = fetch_url(url, timeout=30)
        root = ET.fromstring(raw)
        ns = {"atom": "http://www.w3.org/2005/Atom"}
        items = []
        for e in root.findall("atom:entry", ns)[:limit]:
            title = clean(e.findtext("atom:title", default="", namespaces=ns), 220)
            link = clean(e.findtext("atom:id", default="", namespaces=ns), 500)
            summary = clean(e.findtext("atom:summary", default="", namespaces=ns), 340)
            pub = clean(e.findtext("atom:published", default="", namespaces=ns), 100)
            if title:
                items.append({"source": "arXiv", "title": title, "url": link, "summary": summary, "published": pub})
        return items, {"source": "arXiv API", "status": "ok", "message": "读取 cs.AI/cs.CL/cs.LG/cs.RO 最新提交成功"}
    except Exception as e:
        return [], {"source": "arXiv API", "status": "error", "message": f"读取失败：{type(e).__name__}: {e}"}


def summarize_readme(owner: str, repo: str) -> str:
    """Fetch README and return one Chinese sentence based on README content only."""
    readme_text = ""
    api_url = f"https://api.github.com/repos/{owner}/{repo}/readme"
    try:
        req = urllib.request.Request(
            api_url,
            headers={
                "User-Agent": UA,
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        content = payload.get("content") or ""
        if content:
            readme_text = base64.b64decode(content, validate=False).decode("utf-8", errors="replace")
    except Exception:
        # API can be rate-limited. Fall back to common raw README paths.
        for branch in ("main", "master"):
            for name in ("README.md", "readme.md", "README.rst", "README"):
                try:
                    readme_text = fetch_url(f"https://raw.githubusercontent.com/{owner}/{repo}/{branch}/{name}", timeout=12)
                    if readme_text:
                        break
                except Exception:
                    continue
            if readme_text:
                break

    evidence = readme_excerpt(readme_text, 140)
    text = clean(" ".join(readme_text.split()), 1200)
    lower = f"{owner}/{repo} {evidence} {text}".lower()

    def s(what: str, value: str) -> str:
        return f"这个仓库主要是{what}，README 显示它的核心价值在于{value}。"

    if not readme_text:
        return f"这个仓库是 {owner}/{repo}，但本次未能稳定读取 README 内容，因此只保留仓库链接供后续人工查看。"

    evidence_lower = evidence.lower()
    if any(k in lower for k in ["computer vision", "opencv", "object detection", "image segmentation", "vision tools", "vision library"]):
        return s(f"一个计算机视觉/图像处理工具库（{evidence}）", "提供检测、标注、图像处理或视觉模型工程落地所需的基础能力")
    if any(k in evidence_lower for k in ["vector", "embedding", "index", "faiss", "retrieval", "rag"]):
        return s(f"一个向量检索、嵌入索引或 RAG 基础设施项目（{evidence}）", "提升大规模语义检索、知识库查询和 AI 应用数据接入效率")
    if any(k in evidence_lower for k in ["agent", "llm", "mcp", "openai", "claude", "chatgpt"]):
        return s(f"面向 AI/Agent 或大模型应用的开源项目（{evidence}）", "帮助开发者搭建智能体、模型调用、知识检索或自动化工作流")
    if any(k in lower for k in ["agent", "agents", "mcp", "llm", "prompt", "openai", "claude", "chatgpt", "ai "]):
        return s(f"面向 AI/Agent 或大模型应用的开源项目（{evidence}）", "帮助开发者搭建智能体、模型调用、知识检索或自动化工作流")
    if any(k in lower for k in ["vector", "embedding", "index", "faiss", "retrieval", "rag"]):
        return s(f"一个向量检索、嵌入索引或 RAG 基础设施项目（{evidence}）", "提升大规模语义检索、知识库查询和 AI 应用数据接入效率")
    if any(k in lower for k in ["cli", "terminal", "command line", "tui", "shell"]):
        return s(f"一个命令行/终端工具（{evidence}）", "把常用开发或自动化操作封装成更高效的本地工具")
    if any(k in lower for k in ["framework", "sdk", "library", "package", "api", "server"]):
        return s(f"一个开发框架、SDK 或服务端组件（{evidence}）", "降低工程集成成本，让开发者更快构建应用或基础设施")
    if any(k in lower for k in ["ui", "react", "vue", "next", "web", "css", "component", "frontend"]):
        return s(f"一个前端/UI 或 Web 开发项目（{evidence}）", "提供界面组件、页面工程能力或用户体验实现参考")
    if any(k in lower for k in ["database", "postgres", "sqlite", "storage", "cache"]):
        return s(f"一个数据存储或数据库相关项目（{evidence}）", "为数据管理、检索和应用后端提供可复用能力")
    if any(k in lower for k in ["awesome", "list", "curated", "resources"]):
        return s(f"一个资料清单或精选资源集合（{evidence}）", "帮助快速建立技术地图、筛选学习路径和调研对象")
    if any(k in lower for k in ["game", "engine", "render", "3d", "video", "image"]):
        return s(f"一个多媒体、游戏、图像或渲染相关项目（{evidence}）", "提供创意开发、交互体验或视觉生成方向的工程参考")
    return s(f"围绕“{evidence}”展开的开源项目", "从 README 可看出它提供了可直接调研和复用的工程能力")


def fetch_github_trending(limit: int = 8) -> tuple[List[Dict[str, str]], Dict[str, str]]:
    url = "https://github.com/trending?since=daily"
    try:
        raw = fetch_url(url)
        article_blocks = re.findall(r"<article\b.*?</article>", raw, flags=re.S)
        repos = []
        seen = set()
        skip_owners = {
            "features", "topics", "collections", "events", "marketplace", "login", "signup",
            "sponsors", "trending", "orgs", "explore", "new", "settings", "notifications",
        }
        for block in article_blocks:
            h2 = re.search(r"<h2\b.*?</h2>", block, flags=re.S)
            if not h2:
                continue
            m = re.search(r'href="/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)"', h2.group(0))
            if not m:
                continue
            owner, repo = m.group(1), m.group(2)
            if owner.lower() in skip_owners or repo.lower() in {"developers", "explore"}:
                continue
            full = f"{owner}/{repo}"
            if full in seen:
                continue
            seen.add(full)
            repos.append((owner, repo))
            if len(repos) >= limit:
                break

        # Fallback for minor GitHub markup changes: still require owner/repo shape,
        # and reject navigation pseudo-links such as /trending/developers.
        if not repos:
            for m in re.finditer(r'href="/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)"', raw):
                owner, repo = m.group(1), m.group(2)
                if owner.lower() in skip_owners or repo.lower() in {"developers", "explore"}:
                    continue
                full = f"{owner}/{repo}"
                if full in seen:
                    continue
                seen.add(full)
                repos.append((owner, repo))
                if len(repos) >= limit:
                    break

        items = []
        for owner, repo in repos:
            summary = summarize_readme(owner, repo)
            items.append({
                "source": "GitHub Trending",
                "title": f"{owner}/{repo}",
                "url": f"https://github.com/{owner}/{repo}",
                "summary": summary,
                "published": "",
            })
        msg = "网页可访问；已提取真实仓库链接并读取 README 生成一句话摘要" if items else "网页可访问但未提取到仓库链接"
        return items, {"source": "GitHub Trending", "status": "ok" if items else "warn", "message": msg}
    except Exception as e:
        return [], {"source": "GitHub Trending", "status": "error", "message": f"读取失败：{type(e).__name__}: {e})"}


def score_item(item: Dict[str, str]) -> int:
    text = (item.get("title", "") + " " + item.get("summary", "")).lower()
    return sum(1 for k in AI_KEYWORDS if k.lower() in text)


def chinese_text_ratio(s: str) -> float:
    if not s:
        return 0.0
    chars = [c for c in s if not c.isspace()]
    if not chars:
        return 0.0
    zh = sum(1 for c in chars if '\u4e00' <= c <= '\u9fff')
    return zh / len(chars)


def chinese_one_sentence(item: Dict[str, str]) -> str:
    title = clean(item.get("title", ""), 70)
    summary = clean(item.get("summary", ""), 90)
    source = item.get("source", "")
    text = f"{title} {summary}".lower()

    def sentence(talks: str, explains: str, scene: str) -> str:
        return f"这条内容讲述了{talks}，说明{explains}，适合在{scene}场景使用。"

    # Source-specific handling keeps the output Chinese even when the fetched
    # title/summary is English. This is intentionally deterministic because the
    # cron job runs in no-agent mode and must not depend on an LLM provider.
    if source == "X/Twitter":
        return "这条内容讲述了 X/Twitter 数据源已被跳过，说明本期简报按用户要求不采集该平台，适合在来源状态核对场景使用。"
    if source == "小红书":
        return sentence(f"小红书用户围绕“{title}”的真实讨论", "该话题可能包含用户需求、口碑反馈或消费偏好信号", "AI 产品洞察、用户研究和内容选题")
    if source == "量子位/QbitAI":
        return sentence(f"中文 AI 媒体报道的“{title}”", "这是国内 AI 产业、技术或产品落地的近期热点", "行业动态复盘、求职素材整理和产品趋势判断")
    if source == "GitHub Trending":
        if summary and "GitHub daily trending repository" not in summary:
            return sentence(summary.rstrip("。"), "README 内容已经被读取并压缩成可判断项目用途的一句话", "作品集选题、Agent 工具链参考和技术调研")
        return sentence(f"开源项目“{title}”进入 GitHub 热榜", "该项目可能反映开发者正在关注的工具链或工程效率方向", "作品集选题、Agent 工具链参考和技术调研")
    if source == "arXiv":
        return sentence(f"论文“{title}”的研究问题和方法方向", "它可以转化为技术面试中的问题定义、方法思路和可产品化讨论", "论文精读、项目选题和技术面试准备")

    if "endava" in text or ("software delivery" in text and "agent" in text):
        return sentence("企业使用 AI Agent、ChatGPT Enterprise 和 Codex 重构软件交付流程", "AI 正在进入真实研发工作流并影响交付效率", "AI 产品案例分析、企业工作流设计和求职面试表达")
    if "wasmer" in text or ("codex" in text and "node" in text):
        return sentence("Codex 被用于构建边缘 Node.js 运行时", "AI 编程助手已经可以参与真实工程开发并提升实现速度", "工程效率项目、开发者工具分析和作品集案例")
    if "dreaming" in text or "memory" in text:
        return sentence("ChatGPT 长期记忆能力的升级", "助手正在变得更能持续理解用户偏好和上下文", "个人助理产品、Agent 记忆机制和用户体验设计")
    if "biodefense" in text or "biological" in text:
        return sentence("AI 在生物安全防御和风险治理中的应用", "高能力模型需要同时考虑行业价值和安全边界", "AI 安全、公共政策和合规风控讨论")
    if "rosalind" in text:
        return sentence("OpenAI 扩展面向科学研究的模型能力", "AI 正在进入科研工作流并辅助复杂知识任务", "科研 Agent、垂直行业产品和技术趋势分析")
    if "democratic governance" in text or "public policy" in text or "governance" in text:
        return sentence("AI 治理、公共政策和社会参与机制", "大模型产品不仅要追求能力，也要处理治理、合规和公众信任", "责任 AI、产品合规和政策趋势分析")
    if "content safety" in text or "safety" in text:
        return sentence("AI 内容安全和风险控制能力", "企业级大模型产品需要把安全机制作为核心能力之一", "产品风控、合规设计和企业 AI 应用评估")
    if "small" in text and "model" in text:
        return sentence("小模型在复杂任务中的分工和编排方式", "低成本模型也能通过工作流设计承担实际应用", "轻量化 AI 产品、成本优化和 Agent 编排方案")
    if any(k in text for k in ["agent", "agents", "智能体", "codex"]):
        return sentence(f"“{title}”相关的 Agent 或自动化能力", "工具调用、流程编排和软件交付仍是 AI 应用的重要方向", "Agent 产品设计、自动化工作流和数据平台项目")
    if any(k in text for k in ["video", "multimodal", "多模态", "视觉", "vla", "robot", "具身", "机器人", "自动驾驶"]):
        return sentence(f"“{title}”相关的多模态或具身智能进展", "AI 能力正在从文本扩展到视觉、视频、机器人和真实环境交互", "多模态产品、AIGC 应用和具身智能案例分析")
    if any(k in text for k in ["chip", "芯片", "算力", "compute", "space"]):
        return sentence(f"“{title}”相关的算力、芯片或硬件生态变化", "AI 产业竞争仍然依赖基础设施和供应链能力", "AI 基础设施、商业化分析和产业链研究")
    if "course" in text or "课程" in text or "培训" in text:
        return sentence(f"“{title}”相关的 AI 课程、培训或服务化案例", "AI 能力正在被包装成可售卖的行业工作流和商业产品", "商业模式分析、教育产品和求职表达素材")
    if summary and chinese_text_ratio(summary) > 0.35:
        return sentence(f"{summary}", "它可以进一步提炼出产品、行业或求职表达价值", "资讯复盘、面试素材整理和产品思考")
    return sentence(f"“{title}”这一 AI 相关动态", "它可能提供行业趋势、产品机会或作品集选题启发", "每日资讯筛选、趋势判断和求职素材积累")


def why_worth(item: Dict[str, str]) -> str:
    return chinese_one_sentence(item)


def bullet(item: Dict[str, str]) -> str:
    url = item.get("url") or ""
    source = item.get("source") or "未知来源"
    title = item.get("title") or "Untitled"
    summary = item.get("summary") or ""
    link = f"[{source}]({url})" if url else source
    extra = f"  \n  摘要：{summary}" if summary else ""
    return f"- **{title}**  \n  来源：{link}{extra}  \n  为什么值得看：{why_worth(item)}"


def render_report(all_items: List[Dict[str, str]], statuses: List[Dict[str, str]], today: str) -> str:
    # Deduplicate by title/url.
    seen = set()
    deduped = []
    for it in all_items:
        key = (it.get("url") or "") + "|" + (it.get("title") or "")
        if not it.get("title") or key in seen:
            continue
        seen.add(key)
        deduped.append(it)

    qbit = [i for i in deduped if "量子位" in i.get("source", "")]
    product = [i for i in deduped if i.get("source") in {"OpenAI News", "Hugging Face Blog"} or score_item(i) >= 1]
    papers = [i for i in deduped if i.get("source") == "arXiv"]
    open_source = [i for i in deduped if i.get("source") == "GitHub Trending"]

    top_pool = sorted(deduped, key=lambda x: (score_item(x), x.get("published", "")), reverse=True)[:5]

    lines = [
        f"# {today} AI 资讯简报",
        "",
        "## 今日重点",
        "",
    ]
    if top_pool:
        for idx, it in enumerate(top_pool, 1):
            src = it.get("source", "未知来源")
            url = it.get("url") or ""
            title = it.get("title", "Untitled")
            summary = it.get("summary") or why_worth(it)
            link = f"[{src}]({url})" if url else src
            lines.append(f"{idx}. **{title}**：{summary} 来源：{link}")
    else:
        lines.append("1. 今日未能稳定抓取到足够 AI 动态；请查看文末来源状态。")

    lines += ["", "## 中文 AI 媒体观察", ""]
    lines += [bullet(i) for i in qbit[:8]] or ["- 今日未稳定抓取到中文 AI 媒体条目。"]

    lines += ["", "## 产品与大模型应用", ""]
    product_non_qbit = [i for i in product if "量子位" not in i.get("source", "")]
    lines += [bullet(i) for i in product_non_qbit[:8]] or ["- 今日未稳定抓取到产品/大模型应用条目。"]

    lines += ["", "## 论文与技术", ""]
    lines += [bullet(i) for i in papers[:6]] or ["- 今日 arXiv API 未返回可用论文条目。"]

    lines += ["", "## 开源项目/工具", ""]
    lines += [bullet(i) for i in open_source[:6]] or ["- 今日 GitHub Trending 未返回可用仓库条目。"]

    lines += [
        "",
        "## 对 Sara 的求职启发",
        "",
        "1. 把新闻转成项目语言：不要只记录“某公司发布了模型”，而是提炼成场景、用户、指标、工作流和落地风险。",
        "2. AI 产品/大模型岗位可重点准备：Agent 工具调用、长期记忆、多模态体验指标、AI 安全合规、企业工作流 ROI。",
        "3. 如果看到开源项目，优先判断它能否融入你的作品集：数据接入、评估、前端交互、自动执行闭环，而不是只收藏链接。",
        "4. 论文素材要转成可讲清楚的问题定义：解决什么痛点、比现有方案好在哪里、产品上怎么验证。",
        "5. 面试表达建议采用“行业趋势 → 用户痛点 → demo/项目验证 → 指标结果 → 风险控制”的结构。",
        "",
        "## 来源状态",
        "",
    ]
    for st in statuses:
        source = st.get("source", "未知来源")
        status = st.get("status", "unknown")
        msg = st.get("message", "")
        lines.append(f"- {source}：{status}。{msg}")
    lines += [
        "",
        "---",
        f"生成时间：{now_local().strftime('%Y-%m-%d %H:%M:%S %Z')}  ",
        "生成方式：Hermes no_agent cron 本地脚本；不依赖不稳定的 LLM/provider 连接，所有引用均来自本次实际抓取或明确标注来源状态。",
        "",
    ]
    return "\n".join(lines)


def main() -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    today = now_local().strftime("%Y-%m-%d")

    payload = run_social_script()
    items: List[Dict[str, str]] = list(payload.get("items") or [])
    statuses: List[Dict[str, str]] = list(payload.get("source_status") or [])

    for name, url in RSS_SOURCES:
        rss_items, status = parse_rss(name, url)
        items.extend(rss_items)
        statuses.append(status)

    arxiv_items, arxiv_status = fetch_arxiv()
    items.extend(arxiv_items)
    statuses.append(arxiv_status)

    gh_items, gh_status = fetch_github_trending()
    items.extend(gh_items)
    statuses.append(gh_status)

    report = render_report(items, statuses, today)
    dated = OUT_DIR / f"{today}.md"
    latest = OUT_DIR / "latest.md"
    dated.write_text(report, encoding="utf-8")
    latest.write_text(report, encoding="utf-8")

    try:
        subprocess.run([
            "osascript", "-e",
            f'display notification "今日 AI 资讯简报已更新：{dated}" with title "Hermes AI 简报"'
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5)
    except Exception:
        pass

    print(f"AI 简报已生成：{dated}")
    print(f"latest.md 已更新：{latest}")
    print(f"条目数：{len(items)}；来源状态数：{len(statuses)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
