"""LLM 层：Haiku 级模型做初筛与事件键，Sonnet 级模型写双语摘要、推荐理由与评分。"""
from __future__ import annotations

import json
import os
import re

TRIAGE_MODEL = os.getenv("RH_TRIAGE_MODEL", "claude-haiku-5-5")
ENRICH_MODEL = os.getenv("RH_ENRICH_MODEL", "claude-sonnet-5-5")
CATS = ["society", "industry", "capital", "academic", "tech"]

_client = None


def mode() -> str:
    """RH_LLM=anthropic | rules | auto（默认）。auto：有 ANTHROPIC_API_KEY 用模型，没有就用规则模式（robohot/rules.py）。"""
    m = os.getenv("RH_LLM", "auto").lower()
    if m == "auto":
        return "anthropic" if os.getenv("ANTHROPIC_API_KEY") else "rules"
    return m


def client():
    global _client
    if _client is None:
        import anthropic
        _client = anthropic.Anthropic()  # 读取环境变量 ANTHROPIC_API_KEY
    return _client


def _json(text: str):
    """从模型输出中取出第一个 JSON 对象或数组。"""
    text = re.sub(r"```(?:json)?", "", text).strip()
    m = re.search(r"(\[.*\]|\{.*\})", text, re.S)
    if not m:
        raise ValueError("no JSON in model output")
    return json.loads(m.group(1))


def _ask(model: str, system: str, user: str, max_tokens: int = 2000):
    msg = client().messages.create(model=model, max_tokens=max_tokens, system=system,
                                   messages=[{"role": "user", "content": user}])
    return _json("".join(b.text for b in msg.content if b.type == "text"))


TRIAGE_SYSTEM = """你是 RoboHot 的新闻编辑，平台聚焦机器人与具身智能，同时收录少量真正重要的科技要闻。对每条输入判断：
1. relevant（布尔值）：
   - 与机器人、具身智能、物理 AI、机器人学习/仿真、自动驾驶、相关芯片与零部件、相关产业资本直接相关 → true；
   - 不涉及机器人，但属于高价值科技要闻 → true，cat 记为 tech。高价值指：前沿大模型发布、AI 芯片与算力、科技巨头战略与人事、重大融资/上市/并购、影响科技产业的政策与监管、里程碑式研究；
   - 一般产品评测、促销、手机/游戏/影视资讯、传闻八卦、软文 → false。
   lane_hint 只是信源类型提示，以内容为准。
2. cat：归入一个类别——
   society 社会看点：政策法规、标准、安全伦理、就业、公众活动、军事用途、国际关系；
   industry 行业看点：产品发布、量产交付、部署落地、合作订单、供应链、企业动态与高管观点；
   capital 资本：融资、并购、上市、财报、估值、股价、机构研报、公司治理；
   academic 学术：论文、模型发布、开源项目、基准评测、会议、研究进展；
   tech 科技热点：不涉及机器人的高价值科技要闻（见上）。
3. event_key：用 3-6 个英文小写单词和连字符描述“同一事件”，不同媒体报道同一事件时必须给出相同的键，例如 agility-nasdaq-listing、miit-humanoid-standards-batch。
4. quick_score：0-100，粗略的重要程度。engagement 是社区热度（点赞、星标、评论），可作为参考但不能替代价值判断。
只输出 JSON 数组，每个元素 {"id","relevant","cat","event_key","quick_score"}，不要任何其他文字。"""


def triage(rows) -> list[dict]:
    if mode() == "rules":
        from . import rules
        return rules.triage(rows)
    payload = [{"id": r["id"], "source": r["source"], "lane_hint": r["lane"], "engagement": r["engagement"],
                "title": r["title"], "summary": r["summary"][:400]} for r in rows]
    out = _ask(TRIAGE_MODEL, TRIAGE_SYSTEM, json.dumps(payload, ensure_ascii=False), max_tokens=4000)
    return [o for o in out if isinstance(o, dict) and o.get("id")]


ENRICH_SYSTEM = """你是 RoboHot 的编辑，读者是关注机器人与具身智能的研究者、工程师和投资人。
根据同一事件的多条报道（标题、摘要、来源），写一条资讯卡片。要求：
- 只使用输入里出现的事实，不补充、不推测；数字写清楚口径；厂商自称的成绩注明“自称/公司称”。
- 中文和英文各写一版，英文不是逐字翻译，而是自然的英文新闻写法。
- title：不超过 30 个汉字 / 14 个英文单词，说清谁做了什么。
- summary：1-2 句，补充最关键的数字与背景。
- reason（推荐理由）：一句话说清读者看完能得到什么。
- score：0-100，按 一手程度20%、信息增量25%、影响面20%、可验证性15%、实用性20% 综合打分。
- cat 取 society / industry / capital / academic / tech 之一（tech 仅用于不涉及机器人的科技要闻）；tags 给 1-3 个中文短标签（如 政策、量产、融资、上市、论文、模型、开源、观点）。
- first_party：输入中是否包含官方或作者本人发布的信源。
只输出 JSON：{"cat","tags","title":{"zh","en"},"summary":{"zh","en"},"reason":{"zh","en"},"score","first_party"}"""


def enrich(members) -> dict:
    if mode() == "rules":
        from . import rules
        return rules.enrich(members)
    payload = [{"source": m["source"], "first_party": bool(m["first_party"]), "title": m["title"],
                "summary": m["summary"][:600], "published": m["published"][:10]} for m in members]
    data = _ask(ENRICH_MODEL, ENRICH_SYSTEM, json.dumps(payload, ensure_ascii=False), max_tokens=1500)
    if data.get("cat") not in CATS:
        data["cat"] = "industry"
    return data


DIGEST_SYSTEM = """根据本周排名靠前的资讯，为五个类别各写一句话的本周速览（中文不超过 70 字，英文不超过 40 词），
只依据输入内容。只输出 JSON：{"society":{"zh","en"},"industry":{"zh","en"},"capital":{"zh","en"},"academic":{"zh","en"},"tech":{"zh","en"}}"""


def digest(items: list[dict]) -> dict:
    if mode() == "rules":
        from . import rules
        return rules.digest(items)
    brief = [{"cat": i["cat"], "title": i["title"]["zh"], "summary": i["summary"]["zh"]} for i in items[:60]]
    return _ask(ENRICH_MODEL, DIGEST_SYSTEM, json.dumps(brief, ensure_ascii=False), max_tokens=1200)
