"""抓取层：RSS / Atom、arXiv、GitHub、Hacker News、Reddit、Hugging Face Daily Papers、列表页。
只保存标题、摘要、链接和热度信号（点赞 / 星标 / 评论数），不保存全文。"""
from __future__ import annotations

import hashlib
import os
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse

from bs4 import BeautifulSoup
from dateutil import parser as dtparser

# GitHub Actions 里未设置的变量会以空字符串传入，所以用 or 兜底
UA = os.getenv("RH_USER_AGENT") or "RoboHotBot/0.2 (personal reader; RSS only, polite crawling)"
TIMEOUT = 20.0


@dataclass
class RawItem:
    source: str
    url: str
    title: str
    summary: str
    published: datetime
    lang: str
    weight: float = 1.0
    first_party: bool = False
    lane: str = "robotics"
    engagement: int = 0          # 点赞、星标、评论等热度信号
    extra: dict = field(default_factory=dict)
    image: str = ""              # 原文配图地址（只存链接，页面直接引用原站图片）

    @property
    def id(self) -> str:
        return hashlib.sha1(normalize_url(self.url).encode()).hexdigest()[:16]


TRACKING = re.compile(r"^(utm_|spm|from|share|ref|fbclid|gclid|mc_)", re.I)


def normalize_url(url: str) -> str:
    p = urlparse(url.strip())
    q = [(k, v) for k, v in parse_qsl(p.query) if not TRACKING.match(k)]
    return urlunparse((p.scheme.lower(), p.netloc.lower(), p.path.rstrip("/"), "", urlencode(q), ""))


def clean_text(html: str, limit: int = 800) -> str:
    text = BeautifulSoup(html or "", "html.parser").get_text(" ", strip=True)
    return re.sub(r"\s+", " ", text)[:limit]


def parse_date(value) -> datetime:
    if value in (None, ""):
        return datetime.now(timezone.utc)
    if isinstance(value, time.struct_time):
        return datetime(*value[:6], tzinfo=timezone.utc)
    if isinstance(value, (int, float)):
        return datetime.fromtimestamp(value, tz=timezone.utc)
    try:
        d = dtparser.parse(str(value))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (ValueError, OverflowError):
        return datetime.now(timezone.utc)


def resolve_url(url: str) -> str | None:
    """替换占位符：{RSSHUB} → RSSHUB_BASE；{since} → 7 天前日期。未配置 RSSHub 时返回 None 表示跳过。"""
    if "{RSSHUB}" in url:
        base = os.getenv("RSSHUB_BASE", "").rstrip("/")
        if not base:
            return None
        url = url.replace("{RSSHUB}", base)
    since = (datetime.now(timezone.utc) - timedelta(days=7)).strftime("%Y-%m-%d")
    return url.replace("{since}", since)


def _headers(url: str) -> dict:
    h = {"User-Agent": UA}
    if "api.github.com" in url and os.getenv("GITHUB_TOKEN"):
        h["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    return h


def _get(client, url: str):
    r = client.get(url, headers=_headers(url), timeout=TIMEOUT, follow_redirects=True)
    r.raise_for_status()
    return r


def _base(src: dict, **kw) -> RawItem:
    return RawItem(source=src["name"], lang=src.get("lang", "en"), weight=float(src.get("weight", 1.0)),
                   first_party=bool(src.get("first_party", False)), lane=src.get("lane", "robotics"),
                   extra={"type": src["type"]}, **kw)


IMG_EXT = re.compile(r"\.(jpe?g|png|webp|gif|avif)(\?|$)", re.I)
IMG_TAG = re.compile(r"<img[^>]+src=[\"']([^\"']+)[\"']", re.I)
IMG_SKIP = re.compile(r"gravatar|avatars?\.|/emoji|feedburner|pixel|tracking|1x1|spacer|\.gif(\?|$)", re.I)


def feed_image(e) -> str:
    """RSS 条目的配图：media:thumbnail → media:content → enclosure → 正文第一张 <img>。"""
    cands = [m.get("url") for m in e.get("media_thumbnail", []) or []]
    cands += [m.get("url") for m in e.get("media_content", []) or []
              if "image" in (m.get("type") or m.get("medium") or "") or IMG_EXT.search(m.get("url") or "")]
    cands += [l.get("href") for l in e.get("links", []) or [] if l.get("rel") == "enclosure" and "image" in (l.get("type") or "")]
    html = (e.get("summary") or "") + "".join(c.get("value", "") for c in e.get("content", []) or [])
    cands += IMG_TAG.findall(html)
    for u in cands:
        if u and u.startswith(("http://", "https://", "//")) and not IMG_SKIP.search(u):
            return "https:" + u if u.startswith("//") else u
    return ""


def fetch_feed(client, src: dict, url: str) -> list[RawItem]:
    """RSS / Atom / GitHub releases.atom / arXiv API。"""
    import feedparser
    feed = feedparser.parse(_get(client, url).content)
    items = []
    for e in feed.entries:
        title = clean_text(e.get("title", ""), 300)
        if src["type"] == "github_releases":
            title = f"{src['name'].replace(' Releases', '')} 发布 {title}"
        items.append(_base(src, url=e.get("link", ""), title=title,
                           summary=clean_text(e.get("summary", "") or e.get("description", "")),
                           published=parse_date(e.get("published_parsed") or e.get("updated_parsed") or e.get("published")),
                           image="" if src["type"] == "github_releases" else feed_image(e)))  # releases 的缩略图是作者头像
    return items


def fetch_crossref(client, src: dict, url: str) -> list[RawItem]:
    """已出版的期刊论文以 DOI 去重，日期优先采用在线发表日。"""
    since = (datetime.now(timezone.utc) - timedelta(days=14)).date()
    query = urlencode({
        "filter": f"type:journal-article,from-pub-date:{since}",
        "sort": "published",
        "order": "desc",
        "rows": 40,
        "select": "DOI,title,abstract,published-online,published-print,published",
    })
    works = _get(client, f"{url}?{query}").json()["message"]["items"]
    items = []
    for work in works:
        doi = work.get("DOI")
        titles = work.get("title") or []
        date = work.get("published-online") or work.get("published-print") or work.get("published") or {}
        parts = (date.get("date-parts") or [[]])[0]
        if not doi or not titles or len(parts) != 3:
            continue
        try:
            published = datetime(*parts, tzinfo=timezone.utc)
        except (TypeError, ValueError):
            continue
        items.append(_base(src, url=f"https://doi.org/{doi.lower()}", title=clean_text(titles[0], 300),
                           summary=clean_text(work.get("abstract", "")), published=published))
    return items


def fetch_hn(client, src: dict, url: str) -> list[RawItem]:
    """Hacker News（Algolia 官方搜索 API）。"""
    out = []
    for h in _get(client, url).json().get("hits", []):
        link = h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}"
        out.append(_base(src, url=link, title=h.get("title") or "", summary=f"HN {h.get('points', 0)} points, {h.get('num_comments', 0)} comments",
                         published=parse_date(h.get("created_at")),
                         engagement=int(h.get("points") or 0) + int(h.get("num_comments") or 0)))
    return out


def fetch_reddit(client, src: dict, url: str) -> list[RawItem]:
    """Reddit 公开 JSON。若被限流，可改用官方 OAuth API 或 RSSHub。"""
    out = []
    for ch in _get(client, url).json().get("data", {}).get("children", []):
        d = ch.get("data", {})
        out.append(_base(src, url="https://www.reddit.com" + d.get("permalink", ""), title=d.get("title", ""),
                         summary=clean_text(d.get("selftext", ""), 400) or d.get("url", ""),
                         published=parse_date(d.get("created_utc")),
                         engagement=int(d.get("score") or 0) + int(d.get("num_comments") or 0)))
    return out


def fetch_hf_papers(client, src: dict, url: str) -> list[RawItem]:
    """Hugging Face Daily Papers：社区点赞数是学术热度的好信号。"""
    out = []
    for row in _get(client, url).json():
        p = row.get("paper", row)
        pid = p.get("id", "")
        out.append(_base(src, url=f"https://huggingface.co/papers/{pid}", title=p.get("title", ""),
                         summary=clean_text(p.get("summary", ""), 800),
                         published=parse_date(p.get("publishedAt") or row.get("publishedAt")),
                         engagement=int(p.get("upvotes") or 0), image=row.get("thumbnail") or ""))
    return out


def fetch_github_search(client, src: dict, url: str) -> list[RawItem]:
    out = []
    for r in _get(client, url).json().get("items", []):
        out.append(_base(src, url=r.get("html_url", ""), title=f"{r.get('full_name')}：{r.get('description') or ''}"[:300],
                         summary=f"GitHub ★{r.get('stargazers_count', 0)}; topics: {', '.join(r.get('topics', [])[:8])}",
                         published=parse_date(r.get("created_at")),
                         engagement=int(r.get("stargazers_count") or 0)))
    return out


def fetch_html_list(client, src: dict, url: str) -> list[RawItem]:
    """没有 RSS 的站点：按 CSS 选择器解析列表页。"""
    import httpx
    sel = src.get("selectors", {})
    soup = BeautifulSoup(_get(client, url).content, "html.parser")
    items = []
    for node in soup.select(sel.get("item", "article")):
        t = node.select_one(sel["title"]) if sel.get("title") else node
        a = node.select_one(sel.get("link", "a"))
        d = node.select_one(sel["date"]) if sel.get("date") else None
        if not (t and a and a.get("href")):
            continue
        items.append(_base(src, url=str(httpx.URL(url).join(a["href"])), title=t.get_text(" ", strip=True)[:300],
                           summary="", published=parse_date((d.get("datetime") or d.get_text()) if d else None)))
    return items


FETCHERS = {"rss": fetch_feed, "arxiv": fetch_feed, "crossref": fetch_crossref, "github_releases": fetch_feed, "hn": fetch_hn,
            "reddit": fetch_reddit, "hf_papers": fetch_hf_papers, "github_search": fetch_github_search,
            "html_list": fetch_html_list}


def keyword_hit(item: RawItem, keywords: dict) -> bool:
    text = f"{item.title} {item.summary}".lower()
    return any(k.lower() in text for k in keywords.get("zh", []) + keywords.get("en", []))


def fetch_all(sources: list[dict], keywords: dict, polite_delay: float = 1.0, max_age_days: int = 7, log=print) -> list[RawItem]:
    import httpx
    out: list[RawItem] = []
    cutoff = datetime.now(timezone.utc) - timedelta(days=max_age_days)
    with httpx.Client() as client:
        for src in sources:
            url = resolve_url(src["url"])
            if url is None:
                log(f"  - {src['name']}: 跳过（未配置 RSSHUB_BASE）")
                continue
            try:
                got = FETCHERS[src["type"]](client, src, url)
                source_cutoff = cutoff if src["type"] != "crossref" else datetime.now(timezone.utc) - timedelta(days=14)
                got = [i for i in got if i.url.startswith(("https://", "http://")) and i.title and i.published >= source_cutoff]
                if src.get("filter"):
                    got = [i for i in got if keyword_hit(i, keywords)]
                got = got[: int(src.get("max_items", 100))]
                out.extend(got)
                log(f"  ✓ {src['name']}: {len(got)}")
            except Exception as exc:  # 单个信源失败不影响整体
                log(f"  ✗ {src['name']}: {exc.__class__.__name__}: {str(exc)[:120]}")
            time.sleep(polite_delay)
    return out
