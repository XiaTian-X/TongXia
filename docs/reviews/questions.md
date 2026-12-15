# 待人类回答的问题

## Q1 — 变异检查的基线复用记录,指纹要不要排除 mutation-cache.json

- 提问方: tester
- 工作项: W104
- 推荐答案: 排除 `tests/conformance/mutation-cache.json`;它是变异工具自己写的产物,与 W57 排除报告和日志同一个理由。它对用例的影响(`test_mutation_tooling` 读它)由门禁每次在仓库里跑全量时照常检查。
- 理由: 契约写"排除表与 W57 同口径",字面上这个被跟踪的缓存在指纹里;tester 在 review-impl 用 `--only` 登记新变异时一定会改写它,于是完成交接时的指纹对不上 tester 留下的记录,完成时的基线照跑 —— 讨论稿里 T2b 主要想省的正是这一次(约 4 分钟/项)。不排除的话,复用只发生在两个角色先后 `verify-setup` 与同一内容的重跑上。

## A1 — 按推荐答案:排除 `tests/conformance/mutation-cache.json`;它是变异工具自己写的产物,与 W57 排除报告和日志同一个理由。它对用例的影响(`test_mutation_tooling` 读它)由门禁每次在仓库里跑全量时照常检查。

- 答复方: 人类(会话中答复,由 tester 代录)
- 原话: Q1 按推荐答：排除 mutation-cache.json
