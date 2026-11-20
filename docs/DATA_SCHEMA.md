# 数据结构

`data/seed.json` 和爬虫生成的 `data/items.json` 结构相同，页面模板同时兼容两者。

```json
{
  "updated": "2026-11-20T09:00+08:00",
  "highlights": {"society": {"zh": "", "en": ""}, "industry": {}, "capital": {}, "academic": {}, "tech": {}},
  "items": [{
    "id": "c123",
    "cat": "capital",                 // society | industry | capital | academic | tech
    "date": "2026-11-05",             // 最早一条报道的日期
    "tags": ["上市", "美国"],          // 中文短标签，页面英文模式按 TAG_EN 翻译
    "score": 88,                      // AI 评分 0-100
    "first_party": false,
    "title":   {"zh": "", "en": ""},
    "summary": {"zh": "", "en": ""},
    "reason":  {"zh": "", "en": ""},  // 推荐理由
    "sources": [{"name": "Bloomberg", "url": "https://..."}],
    "image": "https://...",           // 可选：原文配图地址（RSS 或 og:image），页面直接引用
    "orig": "Original headline",      // 可选：外文原标题，中文模式下显示在标题下方
    "translated": true,               // 可选：中文栏是机器翻译（页面标“机翻”）
    "mode": "rules",                  // 可选：rules 表示规则模式生成，页面显示“评分”而非“AI 评分”
    "eng": 500,                       // 可选：社区热度（点赞、星标、评论之和）
    "heat": 1883                      // 可选：缺省时页面按评分、来源数、热度、时效计算
  }]
}
```

SQLite（data/robohot.db）
- `raw`：每条原始报道；`triage` 列存初筛 JSON；`cluster_id` 指向事件
- `clusters`：每个事件；`data` 列存富化后的卡片 JSON；`dirty=1` 表示有新报道加入、需要重写
