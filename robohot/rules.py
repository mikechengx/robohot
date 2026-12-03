"""规则模式：不调用任何模型、不需要 API Key。

与 llm.triage / llm.enrich / llm.digest 接口相同，没有配置 ANTHROPIC_API_KEY 时自动启用（见 llm.mode）。
- 分类与打分：关键词 + 信源权重 + 社区热度
- 标题与摘要：用原文（截短）；外文用免费机器翻译生成中文栏（robohot/translate.py），英文栏保留原文
- 事件合并：不生成 event_key，只按标题相似度合并（跨语言报道不会合并）
"""
from __future__ import annotations

import math
import re
from functools import lru_cache
from pathlib import Path

# 每条规则：(类别, 标签, 正则)。按顺序匹配，第一条命中的决定类别；标签最多取 3 个。
# 标签必须是 site/template.html 里 TAG_EN 已有的词，英文模式才能翻译。
RULES = [
    # 注意：不用裸金额（$4.6M 也可能是借款、罚款），不用 policy（机器人里多指控制策略）
    ("capital", "融资", r"融资|估值|\braises?\b|\bfunding\b|series [a-f]\b|seed round|valuation"),
    ("capital", "上市", r"\bipo\b|上市|nasdaq|nyse|港交所|科创板|\bspac\b|goes public"),
    ("capital", "并购", r"acqui|收购|并购|merger"),
    ("capital", "财报", r"财报|earnings|营收|revenue|quarterly results|季度业绩"),
    ("society", "政策", r"政策|法规|监管|工信部|发改委|regulat|public policy|policymaker|legislat|\blaws?\b|congress|white house|白宫|欧盟|\bdmv\b|bans?\b|bars?\b"),
    ("society", "安全", r"\bsafety\b|安全事故|recall|召回|injur|lawsuit|诉讼"),
    ("society", "就业", r"\bjobs?\b|就业|layoffs?|裁员|workforce|\blabor\b|劳动力"),
    ("society", "军事", r"military|军方|军用|pentagon|defense contract|国防"),
    ("academic", "论文", r"arxiv|\bpaper\b|论文|preprint|\bicra\b|\biros\b|\bcorl\b|\brss 20"),
    ("academic", "开源", r"open[- ]source|开源|github\.com|★"),
    ("academic", "模型", r"foundation model|\bvla\b|vision-language-action|world model|世界模型|基础模型|benchmark|dataset|数据集"),
    ("industry", "量产", r"mass production|量产|deliver|交付|shipping|出货"),
    ("industry", "订单", r"\border|订单|contract|partnership|合作|deploy|部署|pilot|试点"),
    ("industry", "新品", r"launch|unveil|introduc|发布|推出|debut|亮相"),
]
_RULES = [(c, t, re.compile(p, re.I)) for c, t, p in RULES]

NOISE = re.compile(
    r"\bdeals?\b|discount|coupon|% off|促销|优惠|折扣|好价|black friday|黑五|双十一|gift guide|best .{0,40} to buy"
    r"|扫码|报名|嘉宾阵容|特别策划|大会.{0,6}(落地|开幕)|webinar|sponsored|^learn how|register (now|today)|podcast:|\bepisode \d+|第\s?\d+\s?期播客", re.I)
HEAD = 200  # 摘要只看开头：长摘要里零散出现的关键词会造成误判
ACADEMIC_SOURCES = re.compile(r"arxiv|papers", re.I)
ARXIV = re.compile(r"arxiv", re.I)
AGGREGATORS = re.compile(r"hacker news|reddit|github 新星", re.I)  # 搜索类信源：会命中正文或标签里顺带提到 robot 的内容（含刷星的垃圾仓库）
# 非机器人科技要闻的“价值”关键词：没有模型判断，只收 AI / 芯片 / 科技巨头 / 资本与监管相关的标题
VALUE = re.compile(
    r"\bai\b|人工智能|大模型|\bllms?\b|openai|anthropic|claude|\bgpt|gemini|deepseek|qwen|mistral|nvidia|英伟达|\bamd\b|intel|tsmc|台积电"
    r"|\bchips?\b|芯片|\bgpus?\b|semiconductor|半导体|算力|data ?cent(er|re)s?|数据中心|apple|苹果|google|谷歌|microsoft|微软|\bmeta\b"
    r"|amazon|亚马逊|tesla|特斯拉|spacex|\bxai\b|\bipo\b|上市|acqui|收购|antitrust|反垄断|regulat|监管|export control|出口管制"
    r"|quantum|量子|华为|小米|字节|腾讯|阿里|nasdaq|valuation|估值|raises \$", re.I)
TRAILER = re.compile(r"\s*(The post .{0,200} appeared first on .{0,80}|Continue reading.*|Read more.*|\[…\]|\[\.\.\.\])\s*$", re.I)


@lru_cache(maxsize=1)
def _keywords() -> re.Pattern:
    """中文关键词按子串匹配；英文按整词匹配（允许 s / es / ics / al 词尾），避免 isaac 命中 Isaacson。"""
    import yaml
    kw = yaml.safe_load(Path("config/sources.yaml").read_text(encoding="utf-8")).get("keywords", {})
    zh = [re.escape(k) for k in kw.get("zh", [])]
    en = [r"\b" + re.escape(k) + r"(s|es|ics|al)?\b" for k in kw.get("en", [])]
    return re.compile("|".join(zh + en), re.I)


def _robotic(text: str) -> bool:
    return bool(_keywords().search(text))


def classify(title: str, source: str = "", summary: str = "") -> tuple[str, list[str]]:
    """返回 (类别, 标签)。优先看标题；标题没命中再看摘要开头；都没命中归为 industry。"""
    hits = [(c, t) for c, t, rx in _RULES if rx.search(title)]
    if not hits and summary:
        hits = [(c, t) for c, t, rx in _RULES if rx.search(summary[:HEAD])]
    tags = list(dict.fromkeys(t for _, t in hits))[:3]
    if ACADEMIC_SOURCES.search(source):
        return "academic", (tags if "论文" in tags else ["论文"] + tags)[:3]
    return (hits[0][0] if hits else "industry"), tags


def _eng_bonus(engagement: int) -> float:
    return 3 * math.log1p(max(0, engagement or 0))


def triage(rows) -> list[dict]:
    out = []
    for r in rows:
        if r["lane"] == "journal":
            out.append({"id": r["id"], "relevant": True, "cat": "academic", "event_key": "",
                        "quick_score": 70, "mode": "rules"})
            continue
        head = f"{r['title']} {(r['summary'] or '')[:HEAD]}"
        if NOISE.search(head):
            out.append({"id": r["id"], "relevant": False, "cat": "tech", "event_key": "", "quick_score": 0})
            continue
        # 机器人垂直信源默认相关；综合科技信源和聚合站（HN 搜索会命中正文顺带提到 robot 的帖子）要求标题本身与机器人相关
        robotic = _robotic(r["title"]) if (AGGREGATORS.search(r["source"]) or r["lane"] != "robotics") else True
        if not robotic and "github" in r["source"].lower():  # GitHub 仓库不是新闻：与机器人无关就直接丢弃
            out.append({"id": r["id"], "relevant": False, "cat": "tech", "event_key": "", "quick_score": 0, "mode": "rules"})
            continue
        weight = r["weight"] or 1.0
        if robotic:
            cat, _ = classify(r["title"], r["source"], r["summary"] or "")
            score = 45 + 10 * weight + 10 * bool(r["first_party"]) + _eng_bonus(r["engagement"])
            if ARXIV.search(r["source"]):
                # arXiv 每天上百篇，规则无法判断价值：单独出现时低于门槛不上卡片；
                # 同一篇也出现在 Hugging Face 论文榜（社区点赞）时，会按标题合并进那个事件一起展示
                score = 35
        elif VALUE.search(r["title"]):
            # 非机器人科技要闻：标题须涉及 AI / 芯片 / 科技巨头 / 资本监管，再靠信源权重和社区热度过 tech 门槛（65）
            cat = "tech"
            score = 50 + 10 * weight + _eng_bonus(r["engagement"])
        else:
            out.append({"id": r["id"], "relevant": False, "cat": "tech", "event_key": "", "quick_score": 0, "mode": "rules"})
            continue
        out.append({"id": r["id"], "relevant": True, "cat": cat, "event_key": "",
                    "quick_score": int(min(95, score)), "mode": "rules"})
    return out


def _short(text: str, lang: str) -> str:
    """摘要只保留开头一两句：中文约 120 字，英文约 280 字符。"""
    text = TRAILER.sub("", (text or "").strip())
    if re.match(r"^HN \d+ points", text):  # HN 条目没有正文摘要
        return ""
    limit = 120 if lang == "zh" else 280
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(p) for p in ("。", "！", "？", ". ", "! ", "? "))
    return (cut[:end + 1] if end > limit * 0.4 else cut.rstrip() + "…").strip()


def enrich(members) -> dict:
    import json
    lead = members[0]  # store.members 已按 一手优先、权重高优先 排序
    lang = lead["lang"] or "en"
    title = lead["title"].strip()
    summary = next((s for s in (_short(m["summary"], m["lang"] or "en") for m in members) if s), "")
    tri = [json.loads(m["triage"]) for m in members if m["triage"]]
    cat = next((t["cat"] for t in tri if t.get("cat")), "industry")
    _, tags = classify(" ".join(m["title"] for m in members), lead["source"], lead["summary"] or "")
    best = max((t.get("quick_score", 0) for t in tri), default=0)
    title_zh, summary_zh, translated = title, summary, False
    if lang != "zh":  # 外文 → 中文；失败就保留原文
        from .translate import to_zh
        got = to_zh([title, summary])
        if got:
            title_zh, summary_zh, translated = got[0] or title, got[1] or summary, True
    return {
        "cat": cat,
        "tags": tags,
        "title": {"zh": title_zh, "en": title},
        "summary": {"zh": summary_zh, "en": summary},
        "translated": translated,
        "reason": {"zh": "", "en": ""},
        "score": int(min(95, best + 3 * (len(members) - 1))),
        "first_party": any(bool(m["first_party"]) for m in members),
        "lang": lang,
        "mode": "rules",
    }


def digest(items: list[dict]) -> dict:
    out = {}
    for cat in ("society", "industry", "capital", "academic", "tech"):
        mine = sorted((i for i in items if i["cat"] == cat), key=lambda i: i.get("heat", i.get("score", 0)), reverse=True)
        if not mine:
            out[cat] = {"zh": "本周暂无收录。", "en": "Nothing collected this week yet."}
            continue
        out[cat] = {"zh": f"本周收录 {len(mine)} 条，关注度最高：{mine[0]['title']['zh']}",
                    "en": f"{len(mine)} stories this week. Most watched: {mine[0]['title'].get('en') or mine[0]['title']['zh']}"}
    return out
