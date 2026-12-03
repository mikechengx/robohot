"""RoboHot 爬虫命令行入口。

python run.py check     检查每个信源能否访问
python run.py fetch     抓取新条目入库
python run.py process   初筛 + 聚类 + 富化（需要 ANTHROPIC_API_KEY）
python run.py build     导出 data/items.json 并生成 site/index.html
python run.py all       依次执行 fetch、process、build
python run.py seed      用 data/seed.json 直接生成页面（不需要网络和 API）
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import yaml

from robohot.build import build, build_knowledge


def load_dotenv(path: str = ".env"):
    """本地运行时读取 .env（KEY=VALUE 每行一个）；已存在的环境变量优先，CI / Docker 不受影响。"""
    import os
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            v = v.strip().strip('"').strip("'")
            if v:
                os.environ.setdefault(k.strip(), v)


def load_cfg(path: str = "config/sources.yaml"):
    cfg = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if "keywords" not in cfg:  # 试跑配置只列信源，关键词沿用主配置
        cfg["keywords"] = load_cfg()["keywords"]
    return cfg


def cmd_check(cfg):
    """真正跑一遍抓取器：只看 HTTP 200 不够，返回 HTML 页面或空 feed 也是 200。"""
    import time
    import httpx
    from robohot import fetch
    bad = 0
    with httpx.Client() as c:
        for s in cfg["sources"]:
            url = fetch.resolve_url(s["url"])
            if url is None:
                print(f"- 跳过  {s['name']}（未配置 RSSHUB_BASE）")
                continue
            try:
                got = fetch.FETCHERS[s["type"]](c, s, url)
                newest = max((i.published for i in got), default=None)
                ok = bool(got)
                print(f"{'✓' if ok else '!'} {len(got):>4} 条  最新 {newest.date() if newest else '-'}  {s['name']}")
            except Exception as exc:
                ok = False
                print(f"✗ ERR  {s['name']}: {exc.__class__.__name__}: {str(exc)[:80]}")
            bad += not ok
            time.sleep(3 if "arxiv.org" in url else 1)  # 礼貌间隔；arXiv API 要求 ≥3 秒
    print(f"\n{bad} 个信源无数据或出错")


def cmd_fetch(cfg, store):
    from robohot import fetch
    items = fetch.fetch_all(cfg["sources"], cfg.get("keywords", {}))
    if not items:
        raise SystemExit("本轮没有抓取到可用条目，保留上次生成的页面。")
    print(f"new raw items: {store.add_raw(items)} / fetched {len(items)}")


def cmd_process(store):
    from robohot import llm, pipeline
    print(f"加工模式：{llm.mode()}" + ("（未配置 ANTHROPIC_API_KEY：关键词规则分类，摘要用原文，外文免费机翻成中文）" if llm.mode() == "rules" else ""))
    pipeline.run_triage(store)
    pipeline.run_cluster(store)
    pipeline.run_enrich(store)
    pipeline.fill_images(store)


def cmd_build(store):
    from robohot import llm, pipeline
    items = pipeline.export_items(store)
    Path("data/items.json").write_text(json.dumps(items, ensure_ascii=False, indent=1), encoding="utf-8")
    top = sorted(items, key=lambda x: x.get("score", 0), reverse=True)
    try:
        highlights = llm.digest(top)
    except Exception as exc:
        print(f"digest failed, keeping previous: {exc}")
        prev = Path("data/highlights.json")
        highlights = json.loads(prev.read_text(encoding="utf-8")) if prev.exists() else {}
    Path("data/highlights.json").write_text(json.dumps(highlights, ensure_ascii=False, indent=1), encoding="utf-8")
    print("built", build(items, highlights), build_knowledge(items))


def cmd_seed():
    seed = json.loads(Path("data/seed.json").read_text(encoding="utf-8"))
    print("built", build(seed["items"], seed["highlights"], updated=seed.get("updated")), build_knowledge(seed["items"]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["check", "fetch", "process", "build", "all", "seed"])
    ap.add_argument("--config", default="config/sources.yaml", help="信源配置，小规模试跑可用 config/sources.p0.yaml")
    ap.add_argument("--db", default="data/robohot.db", help="SQLite 路径；试跑建议用单独的库")
    a = ap.parse_args()
    load_dotenv()
    if a.cmd == "seed":
        return cmd_seed()
    cfg = load_cfg(a.config)
    if a.cmd == "check":
        return cmd_check(cfg)
    from robohot.store import Store
    store = Store(a.db)
    if a.cmd in ("fetch", "all"):
        cmd_fetch(cfg, store)
    if a.cmd in ("process", "all"):
        cmd_process(store)
    if a.cmd in ("build", "all"):
        cmd_build(store)


if __name__ == "__main__":
    main()
