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
6. 在运行记录中打开发布链接。之后每小时抓取并重新发布，GitHub 排队可能推迟开始时间。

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
