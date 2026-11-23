"""免费机器翻译（外文 → 中文），规则模式用。不需要 API Key。

RH_TRANSLATE=google（默认）| mymemory | none
- google：Google 翻译浏览器插件用的公开接口，质量好，支持批量；非官方接口，可能被限流或封禁
- mymemory：MyMemory 官方免费接口，匿名每天约 5000 字符（设 RH_TRANSLATE_EMAIL 可提到约 5 万）
google 失败时自动退到 mymemory；都失败返回 None，调用方保留原文。
"""
from __future__ import annotations

import os
import re
import time

GOOGLE = "https://clients5.google.com/translate_a/t?client=dict-chrome-ex&sl=auto&tl=zh-CN"
MYMEMORY = "https://api.mymemory.translated.net/get"

# 机翻常见的术语错误：(错误译法, 正确译法)。按需补充。
GLOSSARY = [
    (r"世界行动模[式型]", "世界动作模型"),
    (r"视觉[-－]?语言[-－]?行动", "视觉-语言-动作"),
    (r"人形机器人机器人", "人形机器人"),
    (r"体现(式)?(人工)?智能|具体化智能|具身化智能|实体智能", "具身智能"),
    (r"类人机器人", "人形机器人"),
    (r"人物(机器人|AI|公司)", r"Figure \1"),
    (r"体现(?=\s*(VLM|VLA|代理|智能体|模型|AI|推理|大脑|导航|策略))", "具身"),
    (r"具体(?=\s*(代理|智能体|AI))", "具身"),
    (r"(具身|AI|人工智能|前沿|自主|编码)\s?代理", r"\1智能体"),
    (r"机车操纵|运动操纵", "移动操作"),
    (r"(扩散|视频|视觉)\s?变压器", r"\1 Transformer"),
    (r"克劳德", "Claude"),
    (r"双子座(?=\s*\d|\s*(机器人|模型|AI))", "Gemini"),
    (r"人择(公司)?", "Anthropic"),
    (r"灵巧的手", "灵巧手"),
    (r"模拟到真实|模拟到现实", "仿真到真机（sim-to-real）"),
    (r"远程操作", "遥操作"),
    (r"事后知情培训", "后见信息训练"),
    (r"(?<=[模型策略])培训", "训练"),
    (r"培训(?=[数据集模型策略])", "训练"),
]
_GLOSSARY = [(re.compile(a), b) for a, b in GLOSSARY]
_disabled_until = 0.0  # 接口连续失败后暂停一段时间，避免每条都等超时


def fix_terms(text: str) -> str:
    for rx, rep in _GLOSSARY:
        text = rx.sub(rep, text)
    return text


def _google(client, texts: list[str]) -> list[str]:
    r = client.post(GOOGLE, data={"q": texts}, timeout=15)
    r.raise_for_status()
    out = r.json()
    if len(out) != len(texts):
        raise ValueError("google: length mismatch")
    # sl=auto 时每项是 [译文, 源语言]，否则是字符串
    return [o[0] if isinstance(o, list) else o for o in out]


def _mymemory(client, texts: list[str]) -> list[str]:
    out = []
    for t in texts:
        params = {"q": t[:500], "langpair": "en|zh-CN"}
        if os.getenv("RH_TRANSLATE_EMAIL"):
            params["de"] = os.environ["RH_TRANSLATE_EMAIL"]
        d = client.get(MYMEMORY, params=params, timeout=15).json()
        if d.get("responseStatus") != 200 or d.get("quotaFinished"):
            raise ValueError(f"mymemory: {d.get('responseDetails')}")
        out.append(d["responseData"]["translatedText"])
        time.sleep(0.3)
    return out


def to_zh(texts: list[str]) -> list[str] | None:
    """批量翻译成中文；空字符串原样返回。失败返回 None。"""
    global _disabled_until
    provider = os.getenv("RH_TRANSLATE", "google").lower()
    if provider == "none" or time.time() < _disabled_until:
        return None
    idx = [i for i, t in enumerate(texts) if t and t.strip()]
    if not idx:
        return list(texts)
    import httpx
    order = {"google": [_google, _mymemory], "mymemory": [_mymemory]}.get(provider, [_google, _mymemory])
    with httpx.Client(headers={"User-Agent": "Mozilla/5.0 (RoboHot translator)"}) as client:
        for fn in order:
            try:
                got = fn(client, [texts[i] for i in idx])
                out = list(texts)
                for i, g in zip(idx, got):
                    out[i] = fix_terms(g.strip())
                return out
            except Exception:
                continue
    _disabled_until = time.time() + 300
    return None
