# 待人类回答的问题

## Q1 — 变异检查的基线复用记录,指纹要不要排除 mutation-cache.json

- 提问方: tester
- 工作项: W104
- 推荐答案: 排除 `tests/conformance/mutation-cache.json`;它是变异工具自己写的产物,与 W57 排除报告和日志同一个理由。它对用例的影响(`test_mutation_tooling` 读它)由门禁每次在仓库里跑全量时照常检查。
- 理由: 契约写"排除表与 W57 同口径",字面上这个被跟踪的缓存在指纹里;tester 在 review-impl 用 `--only` 登记新变异时一定会改写它,于是完成交接时的指纹对不上 tester 留下的记录,完成时的基线照跑 —— 讨论稿里 T2b 主要想省的正是这一次(约 4 分钟/项)。不排除的话,复用只发生在两个角色先后 `verify-setup` 与同一内容的重跑上。

## A1 — 按推荐答案:排除 `tests/conformance/mutation-cache.json`;它是变异工具自己写的产物,与 W57 排除报告和日志同一个理由。它对用例的影响(`test_mutation_tooling` 读它)由门禁每次在仓库里跑全量时照常检查。

- 答复方: 人类(会话中答复,由 tester 代录)
- 原话: Q1 按推荐答：排除 mutation-cache.json

## Q2 — W60 的变异"受影响测试路径含已删除的"在 W111 之后成了等价变异,怎么退役

- 提问方: tester
- 工作项: W111
- 推荐答案: 由人类提交一处改动,从 `tests/conformance/mutation_check.py` 的 `MUTATIONS` 里删掉"受影响测试路径含已删除的"那一条(锚点是 `item_changed_paths` 末行的 `(root / p).is_file() and`);dev 之后可以顺手把这一处成了死代码的判断去掉。
- 理由: W111 让"相对基准有已跟踪文件删除"先退回 `test_cmd`,`item_changed_paths` 再也收不到已删除的路径(未跟踪的一律是文件,`--untracked-files=all`),这条变异改了什么都抓不到,全量的变异检查会一直报它存活。tester 在评审回合对 `mutation_check.py` 只能追加,dev 改不了测试路径,协议里没有退役变异点的流程;下一个 tester 的 spec 回合也能删,但那要等到下一轮。

## A2 — 按推荐答案:由人类提交一处改动,从 `tests/conformance/mutation_check.py` 的 `MUTATIONS` 里删掉"受影响测试路径含已删除的"那一条(锚点是 `item_changed_paths` 末行的 `(root / p).is_file() and`);dev 之后可以顺手把这一处成了死代码的判断去掉。

- 答复方: 人类(会话中答复,由 dev 代录)
- 原话: 都同意
