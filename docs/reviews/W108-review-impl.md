# W108 review-impl(tester)

`pair.py` 的 `content_fingerprint` 只改一行:种子索引由 `shutil.copyfile` 改成 `shutil.copy2`,docstring 写明为什么要保留修改时间。
这正是 spec 回合我在隔离副本里试过、让 12 条新用例与 `test_v1_baseline_reuse` 全绿的那一行;dev 的提交与我的试改逐字一致。

## 逐行对契约

| 契约 | 实现 | 守着的用例 |
|---|---|---|
| 同秒等长改写后返回值与改写前不同,与进真实索引后的结果一致 | `copy2` 让临时索引的修改时间等于真实索引的,git 的同秒判定在临时索引上照常生效 | `TestSameSecondRewrite`、`TestSameSecondRealClock` |
| 其余情形与现在相同 | 指纹组成、排除表、`add -A`/`ls-files` 都不动;条目是内容的哈希,与修改时间无关 | `TestOtherCasesUnchanged` |
| 真实索引只被读 | 仍是复制到临时文件,`GIT_INDEX_FILE` 指向副本 | `test_真实索引的字节与修改时间都不动` |
| 算不出照旧返回 None | `added`/`listed` 的判定不动 | `test_v1_test_reuse` 的 `TestFingerprintUnavailable` |
| W57、W104、W107 三处 | 三处都调这一个函数;W104 的对照组、W107 的命令层用例修后绿 | `test_v1_baseline_reuse` 对照组、`TestGateFromFullW107` |

看过的一处边角:`copy2` 比 `copyfile` 多一步 `copystat`(权限、修改时间、macOS 上的 flags)。临时文件在系统临时目录,`copystat` 在常见文件系统上不会失败;
即使抛错,与 `copyfile` 抛错的去向相同(都不在 try 的捕获范围,命令报错而不是静默复用),不引入"漏判"方向的风险。不要求改。

## 变异点(登记进 `mutation_check.py`,前缀 `同秒改写_`)

- 契约 1 个:种子改回不保留修改时间的复制(`copyfile`)。
- 自设 1 个:`copy2` 之后把临时索引的修改时间刷成现在(`os.utime(tmp, None)`)—— 等价的退化,守的是"保留的修改时间不能在别处被冲掉"。

`--only 同秒改写_`:先跑一遍基线(内容变了,不复用),2 个**全部抓到,都在 W103 的第一段**(本项改过的测试文件),变异部分 10.5 秒。

## 结论

通过。一行修法与契约逐行对得上;spec 回合的 12 条新用例与 W104 对照组修后全绿;2 个变异点都被抓到。

## 未覆盖

- 比纳秒的 git(自编译开 `USE_NSEC`)没跑过;用例连纳秒一起摆,预期照样成立,本机 Apple Git 只比整秒。
- `status` 路径碰不到这个毛病(它先写真实索引,git 在那一步就把同秒改写的条目抹成大小 0),`TestStatusReuseW57` 修前修后都绿,只守不退步。
- `core.fsmonitor`、split index 下临时索引的行为没看(本仓库没开)。
