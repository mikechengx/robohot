"""流水线：初筛 → 事件聚类 → 双语富化 → 导出。"""
from __future__ import annotations

import json
import math
import re
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher

from . import llm, rules


def _days_ago(n: int) -> str:
    return (datetime.now(timezone.utc) - timedelta(days=n)).isoformat()


def run_triage(store, days: int = 7, batch: int = 25, max_rounds: int | None = None, log=print):
    """每轮最多取 400 条。模型模式默认只跑 1 轮（控制单次成本，剩下的下次再处理）；
    规则模式免费，一直跑到全部处理完（遇到整轮无进展就停，防止死循环）。"""
    if max_rounds is None:
        max_rounds = 1 if llm.mode() != "rules" else 20
    total = 0
    for _ in range(max_rounds):
        rows = store.untriaged(_days_ago(days), journal_since=_days_ago(max(days, 14)))
        if not rows:
            break
        done = 0
        for i in range(0, len(rows), batch):
            chunk = rows[i:i + batch]
            try:
                journal = [r for r in chunk if r["lane"] == "journal"]
                news = [r for r in chunk if r["lane"] != "journal"]
                results = rules.triage(journal)
                if news:
                    results.extend(llm.triage(news))
                for t in results:
                    store.set_triage(t["id"], t)
                    done += 1
            except Exception as exc:
                log(f"  triage batch failed: {exc}")
            store.commit()
        total += done
        if not done:
            break
    log(f"  triaged {total} items")


def _norm(s: str) -> str:
    return "".join(ch.lower() for ch in s if ch.isalnum())


def run_cluster(store, window_days: int = 5, sim: float = 0.82, log=print):
    """同一 event_key 或标题高度相似、且时间相近的条目归为同一事件。"""
    recent = [dict(c) for c in store.clusters_since(_days_ago(window_days + 7))]
    titles = {}
    for c in recent:
        titles[c["id"]] = [_norm(m["title"]) for m in store.members(c["id"])]
    made = 0
    for r in store.unclustered():
        tri = json.loads(r["triage"])
        target = None
        for c in recent:
            close = abs(datetime.fromisoformat(c["first_seen"]) - datetime.fromisoformat(r["published"])) <= timedelta(days=window_days)
            if not close:
                continue
            if c["event_key"] and c["event_key"] == tri.get("event_key"):
                target = c["id"]; break
            if any(SequenceMatcher(None, _norm(r["title"]), t).ratio() >= sim for t in titles.get(c["id"], [])):
                target = c["id"]; break
        if target is None:
            target = store.new_cluster(tri.get("event_key", ""), r["published"], tri.get("cat", "industry"))
            recent.append({"id": target, "event_key": tri.get("event_key"), "first_seen": r["published"]})
            titles[target] = []
            made += 1
        store.assign(r["id"], target)
        titles[target].append(_norm(r["title"]))
    store.commit()
    log(f"  clusters created: {made}")


def run_enrich(store, min_quick: int = 40, min_quick_tech: int = 65, hot_engagement: int = 300, log=print):
    """机器人相关门槛低（求全），科技要闻门槛高（只要火爆或有价值的）；社区热度很高的条目放宽门槛。"""
    done = 0
    for c in store.dirty_clusters():
        members = store.members(c["id"])
        best = max((json.loads(m["triage"]).get("quick_score", 0) for m in members), default=0)
        eng = sum(m["engagement"] or 0 for m in members)
        bar = min_quick_tech if c["cat"] == "tech" else min_quick
        if eng >= hot_engagement:
            bar -= 15
        if best < bar:
            store.save_cluster(c["id"], {"skip": True, "score": best, "cat": c["cat"]})
            continue
        try:
            data = llm.enrich(members)
            store.save_cluster(c["id"], data)
            done += 1
        except Exception as exc:
            log(f"  enrich failed for cluster {c['id']}: {exc}")
    store.commit()
    log(f"  enriched {done} clusters")


def heat(d: dict, members) -> int:
    """热度 = 价值（AI 评分）+ 传播面（加权报道源数）+ 社区热度（对数）+ 时效。"""
    age = (datetime.now(timezone.utc) - datetime.fromisoformat(min(m["published"] for m in members))).total_seconds() / 86400
    spread = sum(m["weight"] or 1 for m in members)
    eng = sum(m["engagement"] or 0 for m in members)
    return round(d.get("score", 0) * 10 + spread * 150 + math.log1p(eng) * 60 + max(0, 7 - age) * 60)


NO_OG = ("arxiv.org", "huggingface.co/papers", "github.com", "news.ycombinator.com", "reddit.com")
OG_IMAGE = re.compile(r"<meta[^>]+(?:property|name)=[\"'](?:og:image|twitter:image)(?::src)?[\"'][^>]*>", re.I)
CONTENT = re.compile(r"content=[\"']([^\"']+)[\"']", re.I)


def _og_image(html: str) -> str:
    for tag in OG_IMAGE.findall(html):
        m = CONTENT.search(tag)
        if m and m.group(1).startswith(("http://", "https://")):
            return m.group(1)
    return ""


def fill_images(store, days: int = 14, limit: int = 60, delay: float = 1.0, log=print):
    """RSS 没给配图的事件：读原文网页 <head> 里的 og:image（只取图片地址，不保存正文）。
    只处理已上卡片的事件，遵守 robots.txt；找不到记为 '-'，以后不再请求。"""
    import time
    from urllib import robotparser
    from urllib.parse import urlparse

    import httpx

    from .fetch import UA, _headers

    robots: dict[str, robotparser.RobotFileParser | None] = {}

    def allowed(client, url: str) -> bool:
        host = "{0.scheme}://{0.netloc}".format(urlparse(url))
        if host not in robots:
            try:
                r = client.get(host + "/robots.txt", headers=_headers(host), timeout=10, follow_redirects=True)
                rp = robotparser.RobotFileParser()
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
                robots[host] = rp
            except Exception:
                robots[host] = None
        rp = robots[host]
        return rp is None or rp.can_fetch(UA, url)

    todo = []
    for c in store.clusters_since(_days_ago(days)):
        if not c["data"] or json.loads(c["data"]).get("skip"):
            continue
        members = store.members(c["id"])
        if any((m["image"] or "") not in ("", "-") for m in members):
            continue
        lead = next((m for m in members if not m["image"] and not any(d in m["url"] for d in NO_OG)), None)
        if lead:
            todo.append(lead)
    found = 0
    with httpx.Client() as client:
        for m in todo[:limit]:
            img = "-"
            try:
                if allowed(client, m["url"]):
                    with client.stream("GET", m["url"], headers=_headers(m["url"]), timeout=15, follow_redirects=True) as r:
                        head = b""
                        for chunk in r.iter_bytes():  # og:image 在 <head> 里，读前 200KB 足够
                            head += chunk
                            if len(head) > 200_000 or b"</head>" in head:
                                break
                    img = _og_image(head.decode("utf-8", "ignore")) or "-"
            except Exception:
                pass
            store.set_image(m["id"], img)
            found += img != "-"
            time.sleep(delay)
    store.commit()
    log(f"  images: {found}/{len(todo[:limit])} filled from og:image")


def export_items(store, days: int = 14) -> list[dict]:
    items = []
    for c in store.clusters_since(_days_ago(days)):
        if not c["data"]:
            continue
        d = json.loads(c["data"])
        if d.get("skip"):
            continue
        members = store.members(c["id"])
        d["id"] = f"c{c['id']}"
        d["published"] = min(m["published"] for m in members)
        d["date"] = d["published"][:10]
        d["sources"] = [{"name": m["source"], "url": m["url"]} for m in members]
        journals = [m["source"] for m in members if m["lane"] == "journal"]
        if journals:
            d["cat"] = "academic"
            d["journals"] = list(dict.fromkeys(journals))
        img = next((m["image"] for m in members if (m["image"] or "") not in ("", "-")), "")
        if img:
            d["image"] = img
        lead = members[0]
        if (lead["lang"] or "en") != "zh":  # 外文原标题：中文模式下显示在译文下方
            d["orig"] = lead["title"]
        d["eng"] = sum(m["engagement"] or 0 for m in members)
        d["heat"] = heat(d, members)
        items.append(d)
    items.sort(key=lambda x: (x["date"], x.get("score", 0)), reverse=True)
    return items
