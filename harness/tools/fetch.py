"""获取网页正文内容的工具（基于 requests + 标准库 HTML 解析）。"""
import re
from html.parser import HTMLParser

import requests


class _HTMLTextExtractor(HTMLParser):
    """把 HTML 压成可读纯文本，并收集页面里的链接。"""

    _SKIP_TAGS = {"script", "style", "noscript", "svg", "template", "head"}
    _BLOCK_TAGS = {
        "address", "article", "aside", "blockquote", "br", "dd", "div", "dl",
        "dt", "fieldset", "figcaption", "figure", "footer", "form", "h1", "h2",
        "h3", "h4", "h5", "h6", "header", "hr", "li", "main", "nav", "ol", "p",
        "pre", "section", "table", "tbody", "td", "th", "thead", "tr", "ul",
    }

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._chunks = []
        self._links = []
        self._href = None
        self._anchor_buf = []

    def handle_starttag(self, tag, attrs):
        if tag in self._SKIP_TAGS:
            self._skip_depth += 1
            return
        if self._skip_depth:
            return
        if tag == "a":
            self._href = next((v for k, v in attrs if k == "href" and v), None)
            self._anchor_buf = []
        elif tag == "img":
            alt = next((v for k, v in attrs if k == "alt" and v), None)
            if alt:
                self._chunks.append(f"[图片: {alt}] ")
        if tag in self._BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_startendtag(self, tag, attrs):
        # <br/> 这类自闭合标签默认会走 starttag + endtag，这里只补一个换行
        if tag == "br" and not self._skip_depth:
            self._chunks.append("\n")

    def handle_endtag(self, tag):
        if tag in self._SKIP_TAGS:
            if self._skip_depth:
                self._skip_depth -= 1
            return
        if self._skip_depth:
            return
        if tag == "a" and self._href:
            text = "".join(self._anchor_buf).strip()
            if self._href.startswith(("http://", "https://")):
                self._links.append((text, self._href))
            self._href = None
            self._anchor_buf = []
        if tag in self._BLOCK_TAGS:
            self._chunks.append("\n")

    def handle_data(self, data):
        if self._skip_depth:
            return
        text = data.strip()
        if not text:
            return
        self._chunks.append(text)
        self._chunks.append(" ")
        if self._href is not None:
            self._anchor_buf.append(text)

    def get_text(self):
        raw = "".join(self._chunks)
        lines = [re.sub(r"\s+", " ", ln).strip() for ln in raw.splitlines()]
        text = "\n".join(ln for ln in lines if ln).strip()
        if self._links:
            seen = set()
            link_lines = []
            for label, href in self._links:
                if href in seen:
                    continue
                seen.add(href)
                link_lines.append(f"- {label or '(无文字)'} -> {href}")
            if link_lines:
                text = (text + "\n\n## 页面链接\n" + "\n".join(link_lines)).strip()
        return text


_CONTAINER_KEYWORDS = ("article", "post", "entry", "content", "main", "body")
_NEGATIVE_TOKENS = {
    "nav", "navigation", "menu", "sidebar", "footer", "header", "comment",
    "comments", "ad", "ads", "related", "share", "breadcrumb", "pagination",
    "tag", "tags", "meta", "social", "widget",
}
_TAG_RE = re.compile(r"<(div|main|article|section)\b([^>]*)>", re.I)
_ATTR_RE = re.compile(r"\b(class|id)\s*=\s*[\"']([^\"']*)[\"']", re.I)
_TOKEN_RE = re.compile(r"<\s*(/?)\s*([a-zA-Z][a-zA-Z0-9]*)\b[^>]*>", re.I)


def _attrs_of(attrs):
    return [(m.group(1).lower(), m.group(2).strip()) for m in _ATTR_RE.finditer(attrs)]


def _find_main_container(html):
    """找出最可能承载正文的容器，返回 (标签名, class/id 值) 或 None。"""
    for tag in ("main", "article"):
        if re.search(r"<" + tag + r"\b", html, re.I):
            return tag, None
    for keyword in _CONTAINER_KEYWORDS:
        for m in _TAG_RE.finditer(html):
            for _, value in _attrs_of(m.group(2)):
                tokens = set(re.split(r"[^a-z0-9]+", value.lower()))
                if keyword in tokens and not (tokens & _NEGATIVE_TOKENS):
                    return m.group(1).lower(), value
    return None


def _slice_container(html, tag, attr_value):
    """按标签嵌套深度截取容器的 HTML 片段。"""
    for m in _TAG_RE.finditer(html):
        if m.group(1).lower() != tag:
            continue
        if attr_value is not None and attr_value not in [
            v for _, v in _attrs_of(m.group(2))
        ]:
            continue
        depth = 0
        for t in _TOKEN_RE.finditer(html, m.start()):
            closing, name = t.group(1), t.group(2).lower()
            if name != tag:
                continue
            if closing:
                depth -= 1
                if depth == 0:
                    return html[m.start():t.end()]
            elif t.group(0).rstrip().endswith("/>"):
                if depth == 0:
                    return html[m.start():t.end()]
            else:
                depth += 1
        return html[m.start():]
    return None


def _html_to_text(html):
    extractor = _HTMLTextExtractor()
    try:
        extractor.feed(html)
        extractor.close()
    except Exception:
        # 解析失败时退化为原始文本，总比没有内容好
        pass
    return extractor.get_text()


def _decode(resp):
    """优先按 UTF-8 解码，失败再退回 requests 的探测编码。

    requests 对没有 charset 的 text/html 会默认用 ISO-8859-1，
    这会把 UTF-8 中文/特殊符号变成乱码，所以这里显式处理。
    """
    raw = resp.content
    if not raw:
        return ""
    for enc in ("utf-8", resp.apparent_encoding or "utf-8"):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def _fetch(url, max_chars):
    if not isinstance(url, str) or not url.strip().startswith(("http://", "https://")):
        return "获取失败：只支持 http:// 或 https:// 链接"
    url = url.strip()
    try:
        max_chars = int(max_chars)
    except (TypeError, ValueError):
        max_chars = 8000
    if max_chars <= 0:
        max_chars = 8000

    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
        ),
        "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
    }

    try:
        resp = requests.get(url, headers=headers, timeout=(10, 30), allow_redirects=True)
    except Exception as e:
        return f"获取失败：{type(e).__name__}: {e}"

    if resp.status_code >= 400:
        return f"获取失败：HTTP {resp.status_code} {resp.reason}（{resp.url}）"

    content_type = resp.headers.get("Content-Type", "")
    text = _decode(resp)
    if "html" in content_type.lower():
        container = _find_main_container(text)
        if container:
            chunk = _slice_container(text, *container)
            if chunk:
                text = chunk
        text = _html_to_text(text)

    if not text:
        return f"获取成功（HTTP {resp.status_code}），但页面没有可提取的文本内容。"

    total = len(text)
    if max_chars and total > max_chars:
        text = text[:max_chars] + f"\n\n[内容已截断：共 {total} 字符，仅显示前 {max_chars} 字符]"

    return f"URL: {resp.url}\nHTTP: {resp.status_code}\n\n{text}"


def register_fetch(reg):
    @reg.register(
        "fetch_url",
        "获取指定网页的正文内容，自动提取可读文本并列出页面链接",
        {
            "type": "object",
            "properties": {
                "url": {"type": "string", "description": "要获取的网页地址（http:// 或 https://）"},
                "max_chars": {"type": "integer", "description": "最多返回的正文长度，默认 8000"},
            },
            "required": ["url"],
        },
        timeout=45,
    )
    def fetch_url(url, max_chars=8000):
        try:
            return _fetch(url, max_chars)
        except Exception as e:
            return f"获取失败：{type(e).__name__}: {e}"
