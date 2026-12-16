# W57 内容指纹漏掉同秒等长改写:复现与立项建议(给人类)

> 来源:`docs/reviews/W107-review-impl.md` 最后一节"顺带发现的既有问题"。这份笔记只做调查,没有改代码、没有提交;
> 改 `pair.py` 走 PLAN。复现脚本跑在 `.pair/scratch/`,用完已删,步骤写在下面,可以照着重做。

## 结论

**推测成立,`shutil.copy2` 能修;`update-index --refresh` / `--really-refresh` 修不了。**

- `content_fingerprint`(`.agents/skills/pair-protocol/scripts/pair.py:869`)用 `shutil.copyfile` 复制真实索引当种子,
  临时索引的修改时间变成"复制的那一刻"。
- git 靠索引文件的修改时间判断 racy:条目的 mtime 不早于索引文件的 mtime,就不信 stat、重新读内容(写索引时还会把这类条目 smudge)。
  复制以后索引变"新"了,本来 racy 的条目都被当成可信,`add -A` 只比 stat。
- 本机 `/usr/bin/git`(Apple Git 2.54.0)**只比到整秒**:实测 mtime 差 1 µs 看不见、差 1 s 看得见,ctime 同秒也看不见。
  所以只要满足"真实索引最后一次写入、已跟踪文件被改写成等长内容,两件事在同一秒内,而指纹在下一秒或更晚才算",
  临时索引就给出改写之前的 blob,指纹不变,**W57 复用改写之前的结果**。
- 同一个函数也被 W107 的 `gate_from_full`(`pair.py:991`)用,那里漏判就会让过时的全量结论顶替门禁。
- W104 完成后(`f4ff7fe`)变异基线的复用也直接调它(`tests/conformance/mutation_check.py:2644` 的 `baseline_fingerprint`),
  漏判就会跳过本该重跑的基线。`pair.py` 一处修好,这里跟着好,不用另改。

## 复现(两种,都 100% 稳定)

被测的是从工作区 `pair.py` 用 `importlib` 加载的 `content_fingerprint` 本身;各修法变体是把这个函数的源码只改一行后在同一模块命名空间里执行出来的。
每个临时仓库一份,记录 = 改写前算的指纹,判定 = 改写后的指纹是否与之相等。

**A. 真实时序(不碰时间戳)**:等到整秒边界 → 写 `tests/artifact` = `0\n`、`git add -A`、`git commit`(真实索引在第 S 秒写下)
→ 算指纹(记录)→ 改写成 `1\n`(同 inode、等长、仍在第 S 秒)→ 等到下一个整秒 → 再算指纹。每次试验先核对"索引与文件的 mtime 同秒",不同秒就不计。

**B. 确定性(utime,不等秒边界,适合移植成用例)**:测试仓库设 `core.trustctime=false`(ctime 改不了,让它不参与);
取一个过去的整秒 T:写 `0\n` 后 `os.utime(art, ns=(T, T))` → `add`、`commit` → `os.utime(.git/index, ns=(T, T))`
→ 算指纹(记录)→ 写 `1\n` 后再 `os.utime(art, ns=(T, T))` → 再算指纹。纳秒也一并设成相同,所以比纳秒的 git 上也应成立(**未在那种 git 上实跑**)。

| 变体 | A 真实时序(8 次有效) | B 确定性 | 对照:改写跨秒 | 对照:同秒但变长 |
|---|---|---|---|---|
| `copyfile`(现状) | **8/8 复用旧结果** | **复用旧结果** | 正确 | 正确 |
| `copy2` | 0/8 | 正确 | 正确 | 正确 |
| `copyfile` + `update-index -q --refresh` | **8/8 复用** | **复用** | 正确 | 正确 |
| `copyfile` + `update-index -q --really-refresh` | **8/8 复用** | **复用** | 正确 | 正确 |
| 不播种(空临时索引) | 0/8 | 正确 | 正确 | 正确 |

两种复现里,真实索引上的 `git diff --quiet` 都看得见改动 —— 问题只出在复制那一步。

为什么 W107 评审那边是 6 次里 2 次、后来 12 次 0 次:harness 里提交与全量改写之间的时间不受控,落不落在同一秒、下一次指纹跨不跨秒都看运气;
这和机制一致,但那几次运行本身没有重跑核对。

## 修法比较

- **`shutil.copy2`(建议)**:临时索引的修改时间与真实索引相同(Python 用纳秒精度 `utime`),`add -A` 看到的 racy 集合和 git 在真实索引上看到的一样,
  等于把 git 自己的保证原样借过来。代价是多一次 `utime`。
- `--refresh` / `--really-refresh`:读的还是那份"变新了"的临时索引,racy 判定照样失效;`--really-refresh` 只是不理会 assume-unchanged,不强制重读内容。修不了。
- 不播种:正确,但每次重哈希整个工作区,丢掉了 docstring 里说的"大仓库也快"。不建议。
- 只改 `copyfile` 这一行即可,`os.unlink(tmp)`、失败返回 None 等其余逻辑不动。

## 立项建议(由人类决定是否、何时立项,编号与轮次也由人类定)

- [ ] **W1xx** [bug] — 内容指纹的临时索引保留真实索引的修改时间
  - **来源**:`docs/reviews/W107-review-impl.md` 末节;本笔记(复现 A/B)
  - 验收标准:①`content_fingerprint` 复制种子索引时保留修改时间(`copy2` 或等价),同一秒内被改成等长内容的已跟踪文件进指纹,W57 不复用改写前的结果,W107 的门禁不取过时的全量结论;
    ②端到端用例按复现 B 摆时间戳(不依赖真实时序):现状复用、修后重跑;改写跨秒、长度变化的对照照旧;③docstring 写明为什么要保留时间;`improvements.md` 补登开放条目(下一个是 82)并标 ✅
  - 对应契约:需要新增一条(例如"内容指纹不漏同秒等长改写"),措辞由 tester 在 spec 回合定

## 没核对的

- 比纳秒的 git(自己编译时开了 `USE_NSEC` 的版本)上没跑过;那上面靠真实时序几乎碰不到,复现 B 的预期是仍成立。
- `core.fsmonitor`、split index 下临时索引的行为没看(本仓库没开;只有 worktree 配置里的 `core.untrackedcache=true`,只影响未跟踪文件)。
- 没在协议命令层面(`status` / `verify-setup` / `handoff`)端到端跑,只测了函数;命令层的用例归 tester。
