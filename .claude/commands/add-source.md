为 config/sources.yaml 添加信源：$ARGUMENTS

步骤：
1. 找到该站点的官方 RSS / Atom 地址；没有的话考虑 RSSHub 路由、WeWe RSS 或 html_list 选择器。
2. 选择合适的 type、lane（robotics 或 tech）、weight、first_party、filter、max_items，放进对应分组。
3. 用 `python run.py check` 验证能访问；抓几条样例看标题和摘要是否正常。
4. 如果新增了信源类型，在 robohot/fetch.py 实现并在 tests/ 里加夹具测试，最后运行 pytest -q。
