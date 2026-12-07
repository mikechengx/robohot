# RoboHot

[公开网站 / Public site](https://mikechengx.github.io/robohot/) · [Sites 版 / Sites edition](https://robohot-radar.nvidia.chatgpt.site) · [每小时更新记录 / Hourly runs](https://github.com/mikechengx/robohot/actions/workflows/hourly-news.yml)

机器人 / 具身智能的新闻热点与知识平台。用 Claude Code 开发时，项目说明在 CLAUDE.md，路线图在 docs/ROADMAP.md。

## 爬虫

把机器人 / 具身智能的新闻、论文、开源动态抓下来，用 Claude 聚合同一事件、写中英文摘要和推荐理由、打分，按**社会看点、行业看点、资本、学术**四类输出机器人资讯，另设**科技热点**收录不涉及机器人、但真正火爆或有价值的科技要闻，生成 RoboHot 新闻页。

部署见 [DEPLOY.md](DEPLOY.md)。

## 快速开始

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=sk-ant-...

python run.py seed      # 不联网、不调 API：用 data/seed.json 生成 site/index.html，先看效果
pytest -q               # 离线测试（先 pip install -r requirements-dev.txt）
python run.py check     # 逐个检查信源地址是否可访问
python run.py all       # 抓取 → 初筛 → 聚类 → 富化 → 生成页面
```

生成的 `site/index.html` 是单文件页面，可直接部署到任意静态托管。

## 流水线

| 步骤 | 做什么 | 模型 |
|---|---|---|
| fetch | 抓 RSS / Atom、arXiv、GitHub、Hacker News、Reddit、Hugging Face 论文榜、列表页；记录点赞/星标等热度信号；URL 去追踪参数后去重 | 无 |
| triage | 判断是机器人相关、高价值科技要闻还是无关；归类；生成事件键 event_key；粗打分 | Haiku 级（`RH_TRIAGE_MODEL`） |
| cluster | 相同 event_key 或标题高度相似、且 5 天内的报道合并为一个事件（跨语言也能合并） | 无 |
| enrich | 机器人类门槛 40 分、科技热点门槛 65 分（社区热度高可放宽）；写中英文标题、摘要、推荐理由、标签、评分 | Sonnet 级（`RH_ENRICH_MODEL`） |
| build | 导出近 14 天的事件，生成四个看点的本周速览，注入页面模板 | Sonnet 级 |

## 文件

```
config/sources.yaml   信源与关键词（加信源只改这里）
robohot/fetch.py      抓取
robohot/store.py      SQLite 存储（data/robohot.db）
robohot/llm.py        提示词与模型调用
robohot/pipeline.py   初筛、聚类、富化、导出
robohot/build.py      把数据注入 site/template.html
data/seed.json        2026-11-20 人工核对的种子数据（46 条）
Dockerfile / docker-compose.yml / scripts/loop.sh   自有服务器部署
.github/workflows/    GitHub Actions：每小时抓取并发布到 GitHub Pages
```

## 加信源

- 有 RSS：在 `sources.yaml` 加一行 `type: rss`。
- GitHub 项目：用 `https://github.com/<org>/<repo>/releases.atom`。
- 公众号类（机器之心、量子位、高工机器人等）：自建 WeWe RSS 订阅后填生成的地址。
- 财联社、第一财经、X 账号等：自建 RSSHub，设置 `RSSHUB_BASE` 后自动启用。
- 没有 RSS 的网站：用 `type: html_list` 配 CSS 选择器。

## 成本参考

每小时一轮、每天约 3,000 条原始条目时：初筛按 25 条一批送 Haiku 级模型，富化只对达到阈值的事件调用 Sonnet 级模型。如需进一步省钱，可把 triage 改为 Message Batches 接口，并对固定的系统提示词开启 prompt caching。具体价格以 https://docs.claude.com 为准。

## 合规原则

- 只保存标题、摘要和原文链接，不保存、不展示全文。
- 遵守各站点 robots.txt 与服务条款，`polite_delay` 默认每个信源间隔 1 秒；请在 `fetch.py` 的 `UA` 里填写你的联系方式。
- 厂商自称的成绩由模型标注“公司称”，评分高的条目建议人工复核后再推送。
