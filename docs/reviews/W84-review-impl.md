# W84 review-impl —— refactor 的 impl 能提异议:去 spec 由 tester 改测试,再回 impl

**裁决:通过(approve)。** 实现与契约逐条对上,与我在 spec 回合写的参考实现同形。没有针对用例输入的特判。

## 查过的地方

- **流程表**:refactor 的 `transitions` 加了 `("impl", "changes"): "spec"` 与 `("spec", None): "impl"`,`expect` 不给 spec 填值,所以 spec 不判红绿。
  - 认领起点仍是 `impl`。
  - review-impl 的 `approve` → DONE、`changes` → impl 原样。
  - `FEATURE_FLOW` 与 cover 一字未动。
- **异议走通用逻辑**:`DISPUTE_PHASES = ("impl",)` 不分类型,所以下面这几样都不用另写:
  - 异议文件三小节;
  - 豁免红绿;
  - 带开着的代办不计数、decline 补计;
  - 死锁闸;
  - 打回后修正回合必须动测试、代办先办。
- **考古记录**:`pair.py:1731` 只在 refactor 的 impl **普通交接**(`verdict is None`)时要求。
  - 异议那一回合不要求,契约没说要,不冲突。
  - 之后的 impl 普通交接照旧要求。
- **refactor 专有分支**我逐个看过(`pair.py` 里 `"refactor"` 的六处),没有哪处假设"refactor 不会在 spec":
  - 考古记录(impl);
  - 简报的 notes(impl);
  - 新简报(spec);
  - 认领的保护测试;
  - `DRIFT_TYPES`;
  - 样板 PLAN 检查。
  - W17 的捷径只认 `rebound_from == "review-test"`,refactor 没有 review-test,碰不到。
- **简报**:`REFACTOR_SPEC_BRIEF` 只在 `phase == "spec"` 且类型是 refactor 时打。
  - 变量复用 `_brief_vars` 加异议文件路径。
  - 没有"必须是 RED"、没有"接口签名"。
  - 写明先办代办、必须动测试、删除要 `--allow-deletion`、本回合不判红绿。
- **文档**:
  - `rules.md` 的 refactor 一节加了"例外是异议"那段,代办一节注明 refactor 同样适用。
  - `SKILL.md` 类型表、`protocol-spec` 流程表与打回边、`architecture` 流程表都跟上。
  - 开放条目 63 标 ✅。

## 契约没要求的事(本回合重点查的那条)

没有多出来的分支、参数或行为。新增的只有契约要的两条边和一段简报。

- 简报里"认为测试没错也要落到测试文件上,理由写进评审目录",是对我补记里那处措辞张力按判据收口。
  - 契约简报原文是"按异议改测试或在评审目录写明为什么不改",dev 把"写明"并到"也要动测试"里。
  - 与现有检查、判据一致,`rules.md` 同一说法。这是把契约里两处说法对齐,不是新行为。

## 变异点

登记 7 个(`refactor异议_` 前缀),`--only refactor异议_` 全被抓到,基线全绿:

| 变异点 | 抓到它的用例(之一) |
|---|---|
| 没有 impl 打回那条边 | `test_GREEN_交接进_review_impl` 等异议用例 |
| spec 判 GREEN | `test_红着交接也成功` |
| spec 硬判 RED | `test_GREEN_交接进_review_impl`(经 `test_绿着交接也成功` 那条路) |
| spec 交接去 review-impl | `test_GREEN_交接进_review_impl` |
| 简报不区分 refactor | `test_简报说异议_点名异议文件_不要求_RED` |
| 简报不点名异议文件 | 同上 |
| spec 不要求改测试 | `test_一个测试都不改_拒绝` |

- 契约列的"带代办的异议也计数"与 W65 登记的同一处锚点完全相同,没有重复登记。本项的 `test_带代办的异议成功_…` 对它同样会红(spec 时探针已验)。
- "spec 判 RED"走 `expect` 表是等价变异(spec 只能经异议进入,打回后的 RED 豁免必然生效),登记的是硬判写法,dev 笔记里同意。

## 还没覆盖到的

- `--renamed` 在 refactor 的 spec 回合照常可用:要造 junit 报告与基线,没写用例(补记里说过)。
- refactor 的异议打到第 3 次撞死锁闸:与 feature 同一份计数,没另造。
- 异议回合不要求考古记录这一点没有用例钉住:契约没说,任何一种都不违约。
- `rules.md`、`SKILL.md`、`protocol-spec`、`architecture` 的文字只人工看过。
