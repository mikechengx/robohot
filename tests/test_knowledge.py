"""知识内容校验：content/knowledge.yaml 与 content/full/*.yaml 的结构是否完整、引用是否有效。"""
from pathlib import Path

import pytest
import yaml

from robohot.build import load_kb

FIELDS = ("analogy", "problem", "how", "rigor", "confuse", "pits", "quiz")
FULL_FILES = sorted(Path("content/full").glob("*.yaml"))


def _ids(kb):
    return [c["id"] for m in kb["modules"] for g in m["groups"] for c in g["concepts"]]


def test_knowledge_map_ids_and_links():
    kb = load_kb()
    ids = _ids(kb)
    assert len(ids) == len(set(ids)), "duplicate concept id"
    known = set(ids)
    for m in kb["modules"]:
        for g in m["groups"]:
            for c in g["concepts"]:
                for k in ("zh", "en", "one", "one_en"):
                    assert c.get(k), f"{c['id']} missing {k}"
                # 行内 {...} 里没加引号的英文逗号会把句子截断成多余的空键
                assert all(v is not None for v in c.values()), f"{c['id']} has a value cut at a comma; quote it"
                for r in c.get("rel", []):
                    assert r in known, f"{c['id']} links to unknown {r}"


@pytest.mark.parametrize("path", FULL_FILES, ids=lambda p: p.name)
def test_full_pages(path):
    known = set(_ids(load_kb()))
    full = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert full, f"{path} is empty"
    for cid, d in full.items():
        assert cid in known, f"{cid} not in knowledge.yaml"
        for lang in ("zh", "en"):
            x = d[lang]
            for f in FIELDS:
                assert x.get(f), f"{cid}.{lang} missing {f}"
            assert all(len(h) == 2 for h in x["how"]), f"{cid}.{lang} bad how step"
            assert all(len(c) == 2 for c in x["confuse"]), f"{cid}.{lang} bad confuse row"
            for q in x["quiz"]:
                assert len(q) == 4 and isinstance(q[1], list) and 0 <= q[2] < len(q[1]), f"{cid}.{lang} bad quiz"
        assert len(d["zh"]["quiz"]) == len(d["en"]["quiz"]), f"{cid} quiz count differs"
        assert len(d["zh"]["how"]) == len(d["en"]["how"]), f"{cid} how count differs"
        for row in d.get("tl") or []:
            assert len(row) == 4, f"{cid} bad timeline row"
