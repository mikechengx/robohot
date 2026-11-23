# 架构一页纸

RoboHot = **一个 Python 爬虫流水线** + **两个单文件网页**。没有服务器、没有数据库服务、没有构建工具，本地一条命令跑完。

```
./update.sh  ──►  run.py all
                    │
   ┌────────────────┼──────────────────────────────────────────────┐
   │ 1 抓取 fetch    47 个信源（RSS / arXiv / HN / HF 论文 / GitHub）   │  robohot/fetch.py
   │                 只取 标题·摘要·链接·配图地址·热度          ─► SQLite  │  config/sources.yaml
   │ 2 初筛 triage   相关吗？哪一类？粗打分                           │  rules.py（免费）或 llm.py（有 Key）
   │ 3 聚类 cluster  同一事件的多篇报道合并                           │  pipeline.py
   │ 4 富化 enrich   标题/摘要（外文机翻成中文）、标签、评分           │  rules.py + translate.py
   │ 5 补图          RSS 没图的读原文 og:image                       │  pipeline.fill_images
   │ 6 导出 build    近 14 天事件 + 热度 → 注入网页模板               │  pipeline.export_items, build.py
   └────────────────┼──────────────────────────────────────────────┘
                    ▼
     site/index.html   新闻页（数据内嵌在页面里，双击即可打开）
     site/knowledge.html  知识栏（内容目前写在页面 JS 里，独立于爬虫）
```

## 两种加工模式（自动切换）

| | 规则模式（当前） | 模型模式 |
|---|---|---|
| 触发 | 没有 `ANTHROPIC_API_KEY` | `.env` 里填了 Key |
| 费用 | 0 | 按 API 用量 |
| 分类打分 | 关键词 + 信源权重 + 社区热度 | Haiku 初筛、Sonnet 写卡片 |
| 中文 | 免费机翻（Google 公开接口 → MyMemory → 保留原文） | 模型直接写中英双语 |
| 缺什么 | 推荐理由；不同标题的同一事件不合并 | — |

切换不用改代码：`robohot/llm.py` 的 `mode()` 决定走哪条路，`rules.py` 提供同样的三个函数（triage / enrich / digest）。

## 文件地图

| 路径 | 作用 | 常改吗 |
|---|---|---|
| `update.sh` | 一键：抓取 → 处理 → 生成 → 打开浏览器 | 否 |
| `run.py` | 命令入口：`check` 查信源、`all` 全流程、`seed` 用样例数据生成 | 少 |
| `config/sources.yaml` | **信源和关键词**，加减信源只改这里 | 常 |
| `robohot/fetch.py` | 各类信源的抓取器 | 少 |
| `robohot/rules.py` | **规则模式**：分类关键词、噪音过滤、门槛 | 常（调质量） |
| `robohot/translate.py` | 机翻 + **术语表**（遇到错译往这里加） | 常 |
| `robohot/pipeline.py` | 初筛 / 聚类 / 富化 / 补图 / 热度 / 导出 | 少 |
| `robohot/llm.py` | 模型模式的提示词与调用 | 有 Key 后 |
| `robohot/store.py` | SQLite：`raw` 原始条目，`clusters` 事件卡片 | 否 |
| `site/template.html` | 新闻页模板（样式、卡片、热点榜） | 改页面时 |
| `site/knowledge.html` | 知识栏（10 个概念页样板） | 写知识时 |
| `data/robohot.db` | 数据库（自动生成，不提交） | — |
| `tests/` | 离线测试：`.venv/bin/pytest -q` | 改代码后跑 |

暂不使用：`DEPLOY.md`、`Dockerfile`、`docker-compose.yml`、`.github/workflows/`（上线部署方案，等需要时再用）。

## 产品构想 ↔ 实现进度

| 构想（docs/产品构想_v0.2.md） | 状态 |
|---|---|
| 新闻五类 + 热点榜 + 多源聚合（第 3 节） | ✅ 可用（规则模式） |
| 论文精读与展望（3.7） | ⬜ 未做 |
| 知识栏 L1/L2/L3、关联图谱、术语表（第 4 节） | 🟡 M3 一个模块的样板 |
| 能力图谱 / 技能树 / 观点库（4.6–4.8） | ⬜ 未做 |
| 机器人模型热度榜（第 5 节） | ⬜ 未做 |
| 企业库与竞争专栏（第 6 节） | ⬜ 未做 |
| 播客专区（第 7 节） | ⬜ 未做 |
| 自动定时更新 / 上线 | ⬜ 暂不做（本地手动 `./update.sh`） |
