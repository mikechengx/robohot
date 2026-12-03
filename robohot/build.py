"""把数据注入页面模板，生成可直接打开的单文件 HTML。

- site/template.html            + 新闻条目 + 知识索引   → site/index.html
- site/knowledge.template.html  + 知识内容 + 新闻摘录   → site/knowledge.html
两页互相引用对方的数据：新闻搜索能搜到知识概念，概念页能显示相关的最新动态。
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile

MARK = "/*RH_DATA*/"
KB_MARK = "/*RH_KB*/"
KB_PATH = "content/knowledge.yaml"


def _inject(template: str, mark: str, payload, out: str) -> str:
    html = Path(template).read_text(encoding="utf-8")
    if mark not in html:
        raise ValueError(f"{template} is missing {mark}")
    data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    target = Path(out)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=target.parent, delete=False) as temp:
        staged = Path(temp.name)
        temp.write(html.replace(mark, data))
    try:
        staged.chmod(0o644)
        staged.replace(target)
    finally:
        staged.unlink(missing_ok=True)
    return out


def load_kb(path: str = KB_PATH, full_dir: str = "content/full") -> dict:
    """读取知识地图；content/full/<模块>.yaml 里写了完整版的概念，挂到对应概念的 full 字段。"""
    import yaml
    p = Path(path)
    kb = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {"modules": []}
    full = {}
    for f in sorted(Path(full_dir).glob("*.yaml")):
        full.update(yaml.safe_load(f.read_text(encoding="utf-8")) or {})
    for m in kb.get("modules", []):
        for g in m["groups"]:
            for c in g["concepts"]:
                if c["id"] in full:
                    c["full"] = full[c["id"]]
    return kb


def kb_index(kb: dict) -> list[dict]:
    """新闻页用的精简知识索引：只要能搜索、能链接的字段。"""
    out = []
    for m in kb.get("modules", []):
        for g in m["groups"]:
            for c in g["concepts"]:
                out.append({"id": c["id"], "m": m["id"], "zh": c["zh"], "en": c["en"], "abbr": c.get("abbr", ""),
                            "aka": c.get("aka", []), "one": c["one"], "one_en": c["one_en"]})
    return out


def build(items: list[dict], highlights: dict, template: str = "site/template.html",
          out: str = "site/index.html", updated: str | None = None, kb: dict | None = None) -> str:
    kb = load_kb() if kb is None else kb
    payload = {
        "updated": updated or datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "highlights": highlights,
        "items": items,
        "kindex": kb_index(kb),
    }
    return _inject(template, MARK, payload, out)


def build_knowledge(items: list[dict], kb: dict | None = None, template: str = "site/knowledge.template.html",
                    out: str = "site/knowledge.html") -> str:
    """概念页的“最新动态”只需要标题、日期、类别和链接。"""
    kb = load_kb() if kb is None else kb
    news = [{"id": i["id"], "date": i.get("date", ""), "cat": i.get("cat", ""),
             "title": i.get("title", {}), "orig": i.get("orig", ""),
             "summary": {k: (v or "")[:160] for k, v in (i.get("summary") or {}).items()},
             "url": (i.get("sources") or [{}])[0].get("url", ""), "src": (i.get("sources") or [{}])[0].get("name", "")}
            for i in items]
    return _inject(template, KB_MARK, {"modules": kb.get("modules", []), "news": news}, out)
