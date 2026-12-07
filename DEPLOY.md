# 部署指南

两种方式任选其一。

## 方案 A：GitHub Pages（推荐先用，免服务器）

1. 在 GitHub 新建 `robohot` 仓库。用公开仓库可让读者免登录访问 GitHub Pages。
2. 推送项目的 Git 跟踪文件到仓库的 `main` 分支。
3. 仓库 Settings → Secrets and variables → Actions：
   - 可选：把 `ANTHROPIC_API_KEY` 加入 Secrets 以启用模型摘要。默认使用规则筛选。
   - 可选：设置 `RH_USER_AGENT` 和 `RSSHUB_BASE`。
4. Settings → Pages → Source 选择 **GitHub Actions**。
5. Actions 页面打开 `robohot` 工作流，点 **Run workflow** 发布首版。
6. 在运行记录中打开发布链接。之后每小时第 23 分钟触发抓取，第 53 分钟补偿检查；最近 50 分钟已成功发布时跳过重复抓取。抓取失败自动重试一次，持续失败则保留线上旧版。GitHub 调度可能延迟或丢弃任务，不能承诺严格的每小时 SLA。

> 第一轮数据库是空的，页面条目会偏少；跑满一两天后，过去 7 天的事件会补齐。
> 想上线前先看效果，可在本地运行 `python run.py seed`。

## 方案 B：自有服务器（Docker，带 RSSHub）

适合需要公众号、财联社、X 账号等 RSSHub 信源，或者部署在国内服务器的情况。

```bash
cp .env.example .env        # 填 ANTHROPIC_API_KEY 等
mkdir -p data site/public
docker compose up -d
docker compose logs -f crawler
```

网页在 `http://服务器IP:8080`，正式使用请在前面加 Nginx/Caddy 和 HTTPS，并绑定域名。
国内服务器对外提供网站需要 ICP 备案；同时确认服务器能访问 Anthropic API（不能直连时需要合规的出口方案）。

## 上线检查清单

- [ ] `python run.py check`：失效信源改地址或注释掉
- [ ] `RH_USER_AGENT` 已填写联系方式
- [ ] 前几天每天抽查评分 80 以上的条目，校准提示词
- [ ] 观察 API 用量，必要时提高 `min_quick_tech` 门槛或降低频率

## 项目入口与更新状态 / Links and update status

- 源码 / Source: https://github.com/mikechengx/robohot
- 公开网站 / Public site: https://mikechengx.github.io/robohot/
- Sites 网站 / Sites edition: https://robohot-radar.nvidia.chatgpt.site
- 抓取记录 / Update runs: https://github.com/mikechengx/robohot/actions/workflows/hourly-news.yml

每轮成功发布同时生成 `feed.json` 和 `status.json`，供 Sites 同步以及核对真实更新时间、条目数和运行链接。页面超过两小时未更新会提示查看运行记录。Sites 同步 GitHub 的发布数据，不依赖已暂停的 ChatGPT 抓取任务。

Successful editions publish `feed.json` and `status.json` for the Sites mirror and update verification. A backup schedule checks freshness before crawling, and failed crawls retry once without replacing the live edition. GitHub schedules may be delayed or dropped; strict hourly execution requires an independent scheduler.

定时入口为 `.github/workflows/hourly-news.yml`，它复用 `crawl.yml` 的抓取与发布步骤；后者仍可手动运行。两者权限相同，没有新增工作流管理权限。

The hourly timer calls the existing crawler as a reusable workflow. The crawler also remains available for manual runs, with the same execution permissions.
