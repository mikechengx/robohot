"""离线测试：不联网、不调用 API（用假模型替换 llm）。运行：pytest -q"""
import json
from datetime import datetime, timedelta, timezone

import pytest

from robohot import llm, pipeline
from robohot.build import MARK, build
from robohot.fetch import RawItem, keyword_hit, normalize_url, resolve_url
from robohot.store import Store

NOW = datetime.now(timezone.utc)


def fake_triage(rows):
    out = []
    for r in rows:
        t = r["title"]
        if "deal" in t:
            out.append({"id": r["id"], "relevant": False, "cat": "tech", "event_key": "noise", "quick_score": 10})
        elif "chip" in t:
            out.append({"id": r["id"], "relevant": True, "cat": "tech", "event_key": "chip-export-rule", "quick_score": 72})
        else:
            out.append({"id": r["id"], "relevant": True, "cat": "capital", "event_key": "agility-nasdaq-listing", "quick_score": 85})
    return out


def fake_enrich(members):
    t = members[0]["title"]
    return {"cat": "tech" if "chip" in t else "capital", "tags": [], "title": {"zh": t, "en": t},
            "summary": {"zh": "", "en": ""}, "reason": {"zh": "", "en": ""}, "score": 80, "first_party": False}


@pytest.fixture
def store(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "triage", fake_triage)
    monkeypatch.setattr(llm, "enrich", fake_enrich)
    return Store(str(tmp_path / "t.db"))


def test_normalize_url_strips_tracking():
    assert normalize_url("https://Ex.com/a/?utm_source=x&id=3#f") == "https://ex.com/a?id=3"


def test_keyword_hit():
    item = RawItem("s", "https://a", "Unitree 发布新机器人", "", NOW, "zh")
    assert keyword_hit(item, {"zh": ["机器人"], "en": []})


def test_resolve_rsshub(monkeypatch):
    monkeypatch.delenv("RSSHUB_BASE", raising=False)
    assert resolve_url("{RSSHUB}/cls/telegraph") is None
    monkeypatch.setenv("RSSHUB_BASE", "http://localhost:1200/")
    assert resolve_url("{RSSHUB}/cls/telegraph") == "http://localhost:1200/cls/telegraph"


def test_pipeline_clusters_filters_and_scores(store):
    items = [
        RawItem("Bloomberg", "https://b.com/agility", "Agility goes public on Nasdaq", "", NOW - timedelta(days=1), "en", 1.3),
        RawItem("Hacker News", "https://h.com/agility", "Agility Robotics goes public on Nasdaq", "", NOW, "en", 0.8, engagement=500),
        RawItem("The Verge", "https://v.com/gpu", "Big chip export rule tightens", "", NOW, "en", 1.1, lane="tech"),
        RawItem("Engadget", "https://e.com/deal", "Best headphone deal today", "", NOW, "en", 0.8, lane="tech"),
    ]
    assert store.add_raw(items) == 4
    assert store.add_raw(items[:1]) == 0  # 去重
    log = lambda *a: None
    pipeline.run_triage(store, log=log)
    pipeline.run_cluster(store, log=log)
    pipeline.run_enrich(store, log=log)
    out = {e["cat"]: e for e in pipeline.export_items(store)}
    assert set(out) == {"capital", "tech"}          # 促销被过滤
    assert len(out["capital"]["sources"]) == 2      # 两条报道合并为一个事件
    assert out["capital"]["eng"] == 500
    assert out["capital"]["heat"] > out["tech"]["heat"]


def test_mode_auto(monkeypatch):
    monkeypatch.delenv("RH_LLM", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    assert llm.mode() == "rules"
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
    assert llm.mode() == "anthropic"
    monkeypatch.setenv("RH_LLM", "rules")
    assert llm.mode() == "rules"


def test_rules_robotic_whole_word():
    from robohot.rules import _robotic
    assert _robotic("Robotics enters a new era") and _robotic("Two humanoids walk") and _robotic("宇树发布新品")
    assert not _robotic("Walter Isaacson on curiosity in the age of AI")


def test_rules_classify():
    from robohot.rules import classify
    assert classify("Figure raises $1B Series C")[0] == "capital"
    assert classify("工信部发布人形机器人标准")[0] == "society"
    assert classify("A new VLA benchmark", "arXiv cs.RO") == ("academic", ["论文", "模型"])
    assert classify("Unitree unveils new humanoid")[0] == "industry"


def test_pipeline_rules_mode(tmp_path, monkeypatch):
    """不配 Key 时整条流水线用规则跑通：促销被过滤，同一事件合并，非机器人普通新闻被 tech 门槛挡住。"""
    monkeypatch.delenv("RH_LLM", raising=False)
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    store = Store(str(tmp_path / "r.db"))
    long = "Agility Robotics listed its shares on Nasdaq on Tuesday. " * 10 + "The post X appeared first on Y."
    items = [
        RawItem("The Robot Report", "https://r.com/a", "Agility Robotics goes public on Nasdaq", long, NOW, "en", 1.1),
        RawItem("Humanoids Daily", "https://h.com/a", "Agility Robotics goes public on the Nasdaq", "", NOW, "en", 1.2),
        RawItem("CNBC", "https://c.com/x", "Bank earnings beat estimates", "", NOW, "en", 1.1, lane="tech"),
        RawItem("CNBC", "https://c.com/y", "Humanoid robot startup raises $300 million", "", NOW, "en", 1.1, lane="tech"),
        RawItem("Engadget", "https://e.com/d", "Best robot vacuum deals for Black Friday", "", NOW, "en", 0.8, lane="tech"),
    ]
    store.add_raw(items)
    log = lambda *a: None
    pipeline.run_triage(store, log=log)
    pipeline.run_cluster(store, log=log)
    pipeline.run_enrich(store, log=log)
    out = pipeline.export_items(store)
    titles = [i["title"]["en"] for i in out]
    assert len(out) == 2 and not any("deal" in t or "Bank" in t for t in titles)
    agility = next(i for i in out if "Agility" in i["title"]["en"])
    assert agility["cat"] == "capital" and "上市" in agility["tags"] and len(agility["sources"]) == 2
    assert len(agility["summary"]["en"]) <= 281 and "appeared first" not in agility["summary"]["en"]
    assert llm.digest(out)["capital"]["zh"].startswith("本周收录")


def test_rules_triage_gates(monkeypatch):
    """arXiv 单独出现不上卡片；聚合站标题须与机器人相关；非机器人科技新闻须涉及价值关键词。"""
    from robohot import rules

    def row(source, title, lane="robotics", eng=0, weight=1.0):
        return {"id": title, "source": source, "title": title, "summary": "", "lane": lane,
                "engagement": eng, "weight": weight, "first_party": 0}

    out = {t["id"]: t for t in rules.triage([
        row("arXiv cs.RO", "A VLA paper"),
        row("Hugging Face Daily Papers", "A VLA paper", eng=40),
        row("Hacker News · robot", "IEA says cooling overtakes heating"),
        row("Hacker News 首页", "PostgreSQL 19", lane="tech", eng=400, weight=0.9),
        row("Hacker News 首页", "Anthropic debuts on Nasdaq", lane="tech", eng=900, weight=0.9),
    ])}
    assert out["A VLA paper"]["quick_score"] > 40  # 后一条（HF）覆盖了同 id；单独检查 arXiv：
    assert rules.triage([row("arXiv cs.RO", "Another VLA paper")])[0]["quick_score"] < 40
    assert out["IEA says cooling overtakes heating"]["relevant"] is False or out["IEA says cooling overtakes heating"]["cat"] == "tech"
    assert out["PostgreSQL 19"]["relevant"] is False
    assert out["Anthropic debuts on Nasdaq"]["cat"] == "tech" and out["Anthropic debuts on Nasdaq"]["quick_score"] >= 65


def test_translate_glossary_and_offline():
    from robohot import translate
    assert translate.fix_terms("HINT-WAM：世界行动模式的事后知情培训") == "HINT-WAM：世界动作模型的后见信息训练"
    assert translate.fix_terms("类人机器人与实体智能") == "人形机器人与具身智能"
    assert translate.fix_terms("训练后体现 VLM 代理") == "训练后具身 VLM 代理"
    assert translate.fix_terms("学习具体代理的推理") == "学习具身智能体的推理"
    assert translate.fix_terms("重新利用视频扩散变压器") == "重新利用视频扩散 Transformer"
    assert translate.fix_terms("克劳德解决了问题") == "Claude解决了问题"
    assert translate.to_zh(["hello"]) is None  # conftest 关闭了翻译：返回 None，调用方保留原文


def test_feed_image():
    from robohot.fetch import feed_image
    assert feed_image({"media_thumbnail": [{"url": "https://a.com/x.jpg"}]}) == "https://a.com/x.jpg"
    assert feed_image({"summary": '<p><img src="//cdn.b.com/y.png"></p>'}) == "https://cdn.b.com/y.png"
    assert feed_image({"summary": '<img src="https://secure.gravatar.com/avatar/1">'}) == ""


def test_og_image():
    assert pipeline._og_image('<meta property="og:image" content="https://c.com/z.jpg">') == "https://c.com/z.jpg"
    assert pipeline._og_image('<meta content="https://c.com/t.jpg" name="twitter:image">') == "https://c.com/t.jpg"


def test_build_injects_data(tmp_path):
    tpl = tmp_path / "t.html"
    tpl.write_text(f"<script>{MARK}</script>", encoding="utf-8")
    out = build([{"id": "x", "title": {"zh": "</script>"}}], {}, template=str(tpl), out=str(tmp_path / "o.html"))
    html = open(out, encoding="utf-8").read()
    assert MARK not in html and "<\\/script>" in html


def test_seed_schema():
    seed = json.load(open("data/seed.json", encoding="utf-8"))
    cats = {"society", "industry", "capital", "academic", "tech"}
    for i in seed["items"]:
        assert i["cat"] in cats
        for f in ("title", "summary", "reason"):
            assert i[f]["zh"] and i[f]["en"]
        assert i["sources"] and all(s["url"].startswith("http") for s in i["sources"])
    assert set(seed["highlights"]) == cats


def test_github_spam_needs_robot_title():
    from robohot import rules
    row = lambda t: {"id": t, "source": "GitHub 新星仓库", "title": t, "summary": "topics: robotics", "lane": "robotics",
                     "engagement": 500, "weight": 0.7, "first_party": 0}
    out = {t["id"]: t for t in rules.triage([row("someone/descript-win：Descript - AI-powered video editor for Windows"),
                                             row("podomy/weld：modern robotics middleware")])}
    assert out["someone/descript-win：Descript - AI-powered video editor for Windows"]["relevant"] is False
    assert out["podomy/weld：modern robotics middleware"]["relevant"] is True


def test_build_knowledge_and_index(tmp_path):
    from robohot.build import build_knowledge, kb_index, load_kb
    kb = load_kb()
    idx = kb_index(kb)
    ids = [k["id"] for k in idx]
    assert len(ids) == len(set(ids)) >= 100
    assert any("GR00T 2" in k["aka"] for k in idx)
    tpl = tmp_path / "k.html"
    tpl.write_text('<script id="rh-kb" type="application/json">/*RH_KB*/</script>', encoding="utf-8")
    out = build_knowledge([{"id": "c1", "date": "2026-11-23", "title": {"zh": "a", "en": "a"}, "sources": [{"name": "s", "url": "https://x"}]}],
                          kb=kb, template=str(tpl), out=str(tmp_path / "o.html"))
    data = json.loads(open(out, encoding="utf-8").read().split(">", 1)[1].rsplit("<", 1)[0])
    assert len(data["modules"]) == 8 and data["news"][0]["url"] == "https://x"
