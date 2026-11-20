"""使用 requests 直接查询 Bing 并解析搜索结果（标题 / URL / 摘要）。

之前用 Selenium + Edge 的方案依赖浏览器和 WebDriver，经常因为
驱动版本不匹配、Selenium Manager 下载失败或浏览器启动失败而卡住，
这里改为直接抓 Bing 结果页，更快也更稳定。
"""
import re
import time
from html import unescape

import requests


_BING_URL = "https://www.bing.com/search"
_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}
_RESULT_RE = re.compile(r'<li\s+class=["\']b_algo[^"\']*["\'][^>]*>.*?</li>', re.S | re.I)
_TITLE_RE = re.compile(
    r'<h2[^>]*>\s*<a[^>]*href=["\']([^"\']+)["\'][^>]*>(.*?)</a>', re.S | re.I
)
_SNIPPET_RE = re.compile(
    r'<div\s+class=["\']b_caption["\'][^>]*>.*?<p[^>]*>(.*?)</p>', re.S | re.I
)
_TAG_RE = re.compile(r"<[^>]+>")


def _clean(text):
    """去掉标签、解码 HTML 实体、压缩空白。"""
    return re.sub(r"\s+", " ", unescape(_TAG_RE.sub("", text))).strip()


def _parse_results(html, max_results):
    results = []
    for item in _RESULT_RE.findall(html):
        m = _TITLE_RE.search(item)
        if not m:
            continue
        url = m.group(1).strip()
        title = _clean(m.group(2))
        if not title or not url:
            continue

        snippet = ""
        sm = _SNIPPET_RE.search(item)
        if sm:
            # Bing 截断摘要时会补一个省略号，去掉更干净
            snippet = _clean(sm.group(1)).rstrip("…").strip()

        results.append({"title": title, "url": url, "snippet": snippet})
        if len(results) >= max_results:
            break
    return results


def _format_results(results):
    if not results:
        return "未找到搜索结果（可能确实没有结果，或页面结构已变化/被拦截）"
    blocks = []
    for i, r in enumerate(results, 1):
        lines = [f"[{i}] {r['title']}", f"    URL: {r['url']}"]
        if r["snippet"]:
            lines.append(f"    摘要: {r['snippet']}")
        blocks.append("\n".join(lines))
    return "\n\n".join(blocks)


def _search(query, max_results):
    query = str(query).strip()
    try:
        max_results = int(max_results)
    except (TypeError, ValueError):
        max_results = 5
    if max_results <= 0:
        max_results = 5
    if not query:
        return "搜索失败：搜索关键词不能为空"

    resp = None
    for attempt in range(2):
        try:
            resp = requests.get(
                _BING_URL,
                params={"q": query, "setlang": "zh-CN", "cc": "CN"},
                headers=_HEADERS,
                timeout=(5, 15),
            )
            break
        except requests.RequestException as e:
            if attempt == 0:
                time.sleep(0.5)
                continue
            return f"搜索失败：{type(e).__name__}: {e}"

    if resp.status_code != 200:
        return f"搜索失败：HTTP {resp.status_code}"
    return _format_results(_parse_results(resp.text, max_results))


def register_search(reg):
    @reg.register(
        "web_search",
        "使用 Bing 搜索网页，返回结果的标题、URL 和摘要；需要打开某个结果时用 fetch_url",
        {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "搜索关键词"},
                "max_results": {"type": "integer", "description": "最多返回的结果条数，默认 5"},
            },
            "required": ["query"],
        },
        timeout=30,
    )
    def web_search(query, max_results=5):
        try:
            return _search(query, max_results)
        except Exception as e:
            return f"搜索失败：{type(e).__name__}: {e}"
