#!/usr/bin/env python3
"""Fetch optional social/AI-news source signals for Sara's daily AI briefing.

This helper follows the Agent-Reach pattern: do not wrap every platform behind a
custom API; instead, detect and call proven upstream CLIs when they are installed
and authenticated.

Supported optional social sources:
- 小红书 via `xhs` from xiaohongshu-cli.
- X/Twitter is intentionally disabled per user preference; do not collect it.

The script is intentionally safe for unattended cron runs:
- No login prompts.
- No cookies or tokens are printed.
- If a CLI is missing or unauthenticated, it reports source status instead of
  fabricating results.
- Output is compact JSON for the cron agent to incorporate into the Markdown
  briefing.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import time
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, asdict
from html import unescape
from typing import Any, Dict, Iterable, List

TIMEOUT = 20
USER_AGENT = "Hermes-AI-News-Daily/1.0"
LOCAL_BIN = os.path.expanduser("~/.local/bin")
os.environ["PATH"] = f"{LOCAL_BIN}:{os.environ.get('PATH', '')}"

XHS_QUERIES = [
    "AI产品",
    "大模型 应用",
    "AI工具",
]

RSS_SOURCES = [
    {"name": "量子位/QbitAI", "url": "https://www.qbitai.com/feed"},
]


@dataclass
class Item:
    source: str
    title: str
    url: str = ""
    summary: str = ""
    published: str = ""
    query: str = ""


@dataclass
class SourceStatus:
    source: str
    status: str
    message: str


def run_cmd(args: List[str], timeout: int = TIMEOUT) -> subprocess.CompletedProcess:
    env = os.environ.copy()
    local_bin = os.path.expanduser("~/.local/bin")
    env["PATH"] = f"{local_bin}:{env.get('PATH', '')}"
    return subprocess.run(
        args,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
    )


def strip_text(text: str, limit: int = 260) -> str:
    text = unescape(" ".join((text or "").replace("\n", " ").split()))
    return text[:limit] + ("…" if len(text) > limit else "")


def fetch_url(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        return resp.read().decode("utf-8", errors="replace")


def fetch_rss() -> tuple[List[Item], List[SourceStatus]]:
    items: List[Item] = []
    statuses: List[SourceStatus] = []
    ns = {"atom": "http://www.w3.org/2005/Atom"}
    for src in RSS_SOURCES:
        try:
            raw = fetch_url(src["url"])
            root = ET.fromstring(raw)
            channel_items = root.findall(".//item")
            if channel_items:
                for node in channel_items[:8]:
                    title = strip_text(node.findtext("title") or "")
                    link = strip_text(node.findtext("link") or "", 500)
                    desc = strip_text(node.findtext("description") or "")
                    pub = strip_text(node.findtext("pubDate") or "")
                    if title:
                        items.append(Item(src["name"], title, link, desc, pub))
            else:
                for node in root.findall(".//atom:entry", ns)[:8]:
                    title = strip_text(node.findtext("atom:title", default="", namespaces=ns))
                    link_node = node.find("atom:link", ns)
                    link = link_node.attrib.get("href", "") if link_node is not None else ""
                    summary = strip_text(node.findtext("atom:summary", default="", namespaces=ns))
                    pub = strip_text(node.findtext("atom:updated", default="", namespaces=ns))
                    if title:
                        items.append(Item(src["name"], title, link, summary, pub))
            statuses.append(SourceStatus(src["name"], "ok", f"读取成功：{src['url']}"))
        except Exception as exc:
            statuses.append(SourceStatus(src["name"], "error", f"读取失败：{src['url']} ({type(exc).__name__}: {exc})"))
    return items, statuses


def parse_json_or_lines(output: str, source: str, query: str, limit: int = 5) -> List[Item]:
    output = output.strip()
    if not output:
        return []
    parsed: Any = None
    try:
        parsed = json.loads(output)
    except Exception:
        parsed = None

    records: Iterable[Any]
    if isinstance(parsed, list):
        records = parsed
    elif isinstance(parsed, dict):
        for key in ("items", "data", "results", "tweets", "notes"):
            val = parsed.get(key)
            if isinstance(val, list):
                records = val
                break
        else:
            records = [parsed]
    else:
        lines = [line.strip() for line in output.splitlines() if line.strip()]
        return [Item(source=source, title=strip_text(line), query=query) for line in lines[:limit]]

    items: List[Item] = []
    for rec in list(records)[:limit]:
        if isinstance(rec, dict):
            title = rec.get("title") or rec.get("text") or rec.get("content") or rec.get("desc") or rec.get("full_text") or ""
            url = rec.get("url") or rec.get("link") or rec.get("tweet_url") or rec.get("note_url") or ""
            author = rec.get("author") or rec.get("user") or rec.get("screen_name") or ""
            if isinstance(author, dict):
                author = author.get("nickname") or author.get("name") or author.get("username") or ""
            summary = f"作者：{author}" if author else ""
            if title:
                items.append(Item(source=source, title=strip_text(str(title)), url=str(url), summary=strip_text(summary), query=query))
        else:
            items.append(Item(source=source, title=strip_text(str(rec)), query=query))
    return items


def fetch_twitter() -> tuple[List[Item], SourceStatus]:
    return [], SourceStatus(
        "X/Twitter",
        "disabled",
        "按用户要求不采集 X/Twitter；每日简报不会读取或引用 Twitter/X 数据。",
    )


def fetch_xiaohongshu() -> tuple[List[Item], SourceStatus]:
    binary = shutil.which("xhs")
    if not binary:
        return [], SourceStatus(
            "小红书",
            "missing",
            "未安装 xhs-cli。参考 Agent-Reach：pipx install xiaohongshu-cli 或 uv tool install xiaohongshu-cli；登录后可搜索小红书 AI 产品/工具口碑。",
        )
    try:
        r = run_cmd(["xhs", "status"], timeout=10)
        output = (r.stdout or "") + (r.stderr or "")
        if not (r.returncode == 0 and "ok: true" in output):
            return [], SourceStatus("小红书", "warn", "xhs-cli 已安装但未登录或状态异常；运行 xhs login 后可启用")
    except Exception as exc:
        return [], SourceStatus("小红书", "warn", f"xhs-cli 检查失败：{type(exc).__name__}: {exc}")

    items: List[Item] = []
    for q in XHS_QUERIES:
        for args in (["xhs", "search", q, "--limit", "5"], ["xhs", "search", q]):
            try:
                r = run_cmd(args, timeout=TIMEOUT)
                if r.returncode == 0 and r.stdout.strip():
                    items.extend(parse_json_or_lines(r.stdout, "小红书", q, limit=5))
                    break
            except Exception:
                continue
        time.sleep(0.3)
    status = SourceStatus("小红书", "ok", "xhs-cli 已启用并完成搜索") if items else SourceStatus("小红书", "warn", "xhs-cli 可用但本次搜索没有返回可解析结果")
    return items[:12], status


def main() -> int:
    rss_items, rss_statuses = fetch_rss()
    twitter_items, twitter_status = fetch_twitter()
    xhs_items, xhs_status = fetch_xiaohongshu()
    payload: Dict[str, Any] = {
        "generated_at_epoch": int(time.time()),
        "items": [asdict(i) for i in [*rss_items, *twitter_items, *xhs_items]],
        "source_status": [asdict(s) for s in [*rss_statuses, twitter_status, xhs_status]],
        "agent_reach_reference": {
            "repo": "https://github.com/Panniantong/Agent-Reach",
            "pattern": "detect upstream channel CLIs; call them directly when configured; otherwise report status without fabricating social content",
            "x_twitter_backend": "twitter-cli (`twitter`) or legacy bird/birdx",
            "xiaohongshu_backend": "xiaohongshu-cli (`xhs`)",
        },
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
