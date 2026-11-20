"""把数据注入页面模板，生成可直接发布的单文件 HTML。"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

MARK = "/*RH_DATA*/"


def build(items: list[dict], highlights: dict, template: str = "site/template.html",
          out: str = "site/index.html", updated: str | None = None) -> str:
    payload = {
        "updated": updated or datetime.now(timezone.utc).isoformat(timespec="minutes"),
        "highlights": highlights,
        "items": items,
    }
    html = Path(template).read_text(encoding="utf-8")
    if MARK not in html:
        raise ValueError(f"template is missing {MARK}")
    data = json.dumps(payload, ensure_ascii=False).replace("</", "<\\/")
    Path(out).write_text(html.replace(MARK, data), encoding="utf-8")
    return out
