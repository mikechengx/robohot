# RoboHot

机器人 / 具身智能的「新闻热点 + 系统知识」平台，对标 aihot.news。
架构一页纸见 docs/ARCHITECTURE.md；产品全貌见 docs/产品构想_v0.2.md；当前进度与待办见 docs/ROADMAP.md；关键决定见 docs/DECISIONS.md。

## 目录
- `run.py` 命令行入口；`robohot/` 爬虫包（fetch → store → llm → pipeline → build）
- `config/sources.yaml` 全部信源（加信源只改这里）
- `site/template.html` 新闻页模板（数据注入到 `/*RH_DATA*/`）；`site/knowledge.template.html` 知识栏模板（注入 `/*RH_KB*/`），生成 `site/knowledge.html`
- `content/knowledge.yaml` 知识地图（模块 → 主题 → 概念；别名 aka 用于搜索和挂新闻）；`content/full/<模块>.yaml` 完整版概念页（格式见 m2.yaml 文件头）。M3 有 10 个完整版在模板 JS 里，其余在 m3.yaml。knowledge.yaml 是行内 {...} 写法，英文值里有逗号必须加引号
- `data/seed.json` 人工核对过的种子数据，结构见 docs/DATA_SCHEMA.md
- `tests/` 离线测试，不联网、不调 API

## 常用命令
- `pip install -r requirements-dev.txt`
- `pytest -q`：改完代码必须跑
- `./update.sh`：日常用这个，一键抓取、处理、生成并打开网页
- `python run.py seed`：不联网生成 site/index.html，用浏览器打开检查
- `python run.py check`：真跑每个抓取器，报告条数与最新日期
- `python run.py all`：完整流程。`.env` 有 ANTHROPIC_API_KEY 用模型；没有则用免费的规则模式（robohot/rules.py + translate.py 机翻）。`RH_LLM=anthropic|rules`、`RH_TRANSLATE=google|mymemory|none` 可强制
- 小规模试跑：`python run.py all --config config/sources.p0.yaml --db data/p0.db`

## 约定（务必遵守）
- 面向用户的内容一律中英双语：`{"zh": ..., "en": ...}`；英文是自然英文，不是逐字翻译。中文里的术语首次出现要带英文注释。
- 五个类别固定：society 社会看点 / industry 行业看点 / capital 资本 / academic 学术 / tech 科技热点（不涉及机器人的高价值科技要闻）。
- 版权：只存储和展示标题、摘要、原文链接，绝不抓取或展示全文；引用原话要短。配图只存地址、直接引用原站，不下载转存。
- 事实：摘要只用信源里出现的事实；厂商自报成绩标注“公司称”；数字写清口径。不确定就不写。
- 观点中立：观点库与争议话题只呈现各方论据，不替用户下结论。
- 前端：单文件、无构建步骤；颜色用 :root 变量并支持深浅色；移动端优先；只从 cdnjs / jsdelivr 加载固定版本的库。
- 设计语言：浅灰白底、石墨色文字、工业安全黄 #F2B705 为唯一强调色；类别色见模板里的 CSS 变量。
- 模型名通过环境变量 RH_TRIAGE_MODEL / RH_ENRICH_MODEL 配置，不要写死在别处。
- 抓取要礼貌：保留 polite_delay，遵守 robots.txt，User-Agent 带联系方式。
