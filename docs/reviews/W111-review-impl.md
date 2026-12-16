# W111 review-impl(tester)

## 结论:打回(带测试缺口)

`pair.py:3544` 的 `green_tree = worktree_tree(root) if green else None` 在门禁**跑完之后**才把工作区写成树。
契约写的是"把**这次门禁测的内容**记进状态";门禁命令跑的时候若改写了被跟踪的文件(本仓库的 `mutation_check` 改写 `mutation-cache.json`,
W107 的 `TestFullRewritesTrackedArtifact` 守的也是这一类),记下的是改写**之后**、从没被测过的内容。下一次 `status` 相对它"没有改动",
`unchanged_since_green` 直接判绿 —— W57 原本会因为内容变了而重跑,W111 在这里开了一个口子。

新用例 `test_v1_affected_last_green.TestGreenIsWhatWasTested`:选择器跑的时候往被跟踪的 `src/artifact` 追加一行(每次变长,避开 W108 的同秒等长),
dev 的 impl 交接之后 tester 的 `status` 应当再交给选择器一次、路径含 `src/artifact`。现状红。

隔离副本里把树改在 `run_tests` 之前算(`tested_tree = worktree_tree(root)`,门禁绿才用它)后,这条与 `test_v1_affected*`、`test_v1_gate_from_full`、`test_v1_test_reuse` 共 82 条全绿。

## 其余逐行对契约(都对)

| 契约 | 实现 |
|---|---|
| 门禁绿记上次绿,随交接落盘 | 交接成功时写 `state.green_tree`,另用 `refs/pair/last-green` 钉住树(它比交接提交的树少随后写的协议产物,不钉会被 gc)—— 契约写"随交接提交进历史",实现改用本地引用,理由成立,我认 |
| 门禁红、交接被拒、豁免回合门禁红不动 | `green_tree` 只是局部变量,被拒时不落盘;红时为 None |
| 认领清空 | `cmd_claim` 置 None;完成时也置 None |
| `{paths}` 从上次绿(没有时 `item_base`)算 | `affected_base` |
| 相对基准有删除 → `test_cmd` | `deleted_paths(base) != []`,比不出来(None)也退回 —— 保守 |
| 相对上次绿没有改动 → 不执行、绿、一行说明;`PAIR_FRESH_TESTS=1` 照跑 | `unchanged_since_green` 在 `run_tests` / `run_tests_detail` 入口 |
| 没配键 | `unchanged_since_green` 与 `gate_command` 都先查键 |

## 要人类定的(已写进问题文件 Q2)

dev 交接时点名的 W60 变异"受影响测试路径含已删除的":我核对过,W111 之后它是等价变异 —— 删除先退回 `test_cmd`,
`item_changed_paths` 收不到已删除的路径,未跟踪的条目一律是文件。评审回合我对 `mutation_check.py` 只能追加,删不了;推荐由人类提交删掉那一条。

## 文档

`protocol-spec`(配置表、状态表加 `green_tree`)、`command-reference` §1、`references/documents.md`、`docs/contributing.md`(W109 `--paths` 与规则自检、W110 快照与开关)、
`improvements` 83 —— 读过,与实现一致。修了上面那处之后,`protocol-spec` 状态表里 `green_tree` 的说明请写明"门禁开跑前的内容"。

---

# W111 review-impl 第二轮(tester,提交 9a73ad0)

## 结论:通过

`pair.py` `cmd_handoff`:`tested_tree = worktree_tree(root) if target != "DONE" else None` 在 `run_tests` 之前,`green_tree = tested_tree if green else None`。
`TestGreenIsWhatWasTested` 转绿;完成交接不算树(完成时清空,算了也不用),对。`protocol-spec` 状态表写明"门禁开跑之前",DECISIONS 有记录。

## 变异点(登记 8 条,全部第一段抓到)

门禁红也挪上次绿、有删除不退回 `test_cmd`、没有改动时不认 `PAIR_FRESH_TESTS=1`、门禁跑完再算树、基准只用 `item_base`、
没有改动的判定不看删除、没配键也读上次绿、交接成功也不记。

**没登记的两条:** "认领不清空"与"完成不清空"互为兜底 —— 工作项只有 DONE 一个出口,DONE 已清空,认领时就不会有残留;反过来认领清空,
DONE 不清也读不到。各自单独去掉都抓不到(实测"认领不清空"存活),一次去掉两处 `MUTATIONS` 表达不了。`TestClaimClears` 两条守的是两处一起没了。

## 顺带发现,不属于 W111:W110 快照在全量并行里偶发复制失败

这一回合跑变异检查,基线(未变异)两次各红一条,不同用例(`test_v1_full_vanished`、`test_v1_executed_any_report`),同一处:
`harness.with_snapshot` 存快照时 `copytree(repo.dir, snap)` 报源仓库 `.git/objects/xx` 不存在 —— 复制途中源仓库的对象目录没了。
单独反复跑这两个模块全绿;关掉快照(`PAIR_HARNESS_NO_SNAPSHOT=1`)后基线全绿。排除了 git 自动维护(本机 2.54,`maintenance run --auto` 在几百个松散对象时不动)、
线程、按前缀清临时目录;根因未定位。评审回合我改不了 `harness.py`,请人类决定是否作为下一项立项(tester 的 spec 回合修)。
