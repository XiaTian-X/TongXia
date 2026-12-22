# 贡献指南

> 这个项目要做成的事:**让两个 agent 共同把 `docs/PLAN.md` 里的工作项
> 交付出来**。下面的贡献纪律几乎全是同一条手段的推论 —— **防漂移**:
> 文档、CLI、适配层一旦和 `pair.py` 说的不一样,门禁看着还在、实际拦不住,
> 交付就会悄悄变废。

## 单一真源

```
.agents/skills/pair-protocol/     ← 唯一真源
├── SKILL.md                        协议正文
├── references/rules.md             规则详解与判例
└── scripts/pair.py                 全部判定逻辑
```

- **协议逻辑只能写在 `pair.py` 里。** CLI、未来的 MCP 层、任何适配层都必须是
  纯转发。一旦它们开始自己判定,就会和真源漂移(见
  [ADR-006](design-decisions.md#adr-006-cli-不含任何协议逻辑))。
- **`docs/` 描述行为,`pair.py` 定义行为。** 两者不一致以 `pair.py` 为准,
  并且那是一个需要修的 bug。
- 构建时协议目录被 `pyproject.toml` 的 `force-include` 原样打进 wheel。
  不要在打包时改写它。

## 两条必跑的命令

```bash
# 1. 一致性测试:扮演作弊的 agent,断言 pair.py 拦得住
python3 tests/conformance/run.py

# 2. 变异检查:逐个拆掉防护,确认每一条都有测试能发现它消失
python3 tests/conformance/mutation_check.py
```

**在结对回合里不必在交接前手动跑一遍全量**:`handoff`(与 `verify-setup`)自己会跑 `test_cmd`,内容没变还会直接复用上一次的结果(W57)。
回合中途想看效果,跑相关的模块(`run.py <模块名>` 或 `--changed`)就够了,全量留给交接那一遍当裁判。

**跑之前有两项前提**,`run.py` 起跑前自检,不满足就点名说明、一个用例都不跑(退出码 3):

- **PATH 上的 `python3` 就是你要测的那个解释器。** harness 用 PATH 上的 `python3` 起 `pair.py`,
  不是用跑 `run.py` 的那个。用 `python3.12 tests/conformance/run.py` 而 PATH 上是 3.14 时,测的是 3.14 ——
  换版本要连 PATH 一起换(例如 `uv run --python 3.12 --with pytest python3 tests/conformance/run.py`)。
- **这个 `python3` 装着 pytest。** `pair.py` 本身零依赖,但 `init` 的用例会在临时 Python 项目里探测到 pytest
  并跑基线;缺了它,十几条 `init` 用例全红,报错只有 `1 != 0`。

CI(`.github/workflows/tests.yml`)在 ubuntu/macos × 3.9/3.12/3.14 上跑同一条命令,只是旁观者:
协议的裁判仍是本地 `.pair/enforcer.py` 跑的 `test_cmd`,CI 红了不挡任何提交。

**但 CI 红了要有人看见。** 2026-12 它连红八天没人发现(W113)。所以开新一轮时,PLAN 那一节的开头固定写一行
"上一次推送的 CI:<运行链接>,<绿 / 红 / 没有推送>";红的话写上红的用例名,修它排在这一轮第一项。

**测试结果不该取决于会话环境**(W113):agent 会话常带着 `PYTHONDONTWRITEBYTECODE=1`,使用者与 CI 没有。`run.py` 和 `mutation_check.py`
起测试子进程时都用各自的 `child_env()` 去掉它;新加一处起测试的地方照样用它。用例自己建的仓库要在 `.gitignore` 里写上 `__pycache__/`,
整目录复制协议目录时略过字节码(`harness.NO_BYTECODE`)。直接 `python3 -m unittest <文件>` 不经过这两个入口,环境照旧继承。

**改动强制逻辑后两个都要跑。** 只跑第一个是不够的 ——
一个恒真的测试集比没有测试更危险,它会让人以为强制力还在,
而执行层可能已经什么都不拦了。

### run.py:并行 + 改了什么测什么

测试本身不慢,慢在**每个用例都要起真的 git 仓库、真的 `pair.py` 子进程**。
`run.py` 把用例轮转分片到多个进程里跑。

**默认只用一半的核**(W120),`mutation_check.py` 也一样:默认占满全部核时,同一台机器上的人没法同时用。要更快就带 `-j <进程数>`,
CI 的两个 workflow 显式用满核。8 核机器上实测(2026-12-22,1619 条用例、585 个变异):4 进程全量约 5 分半、变异检查约 3 分半(缓存全命中),
运行中 CPU 约三分之一空闲;8 进程并不明显更快。**下面其余的秒数是早先 8 进程、用例少得多时量的,换机器会变**,别把它们当承诺。
也不要同时起几套测试,进程数会叠加。

```bash
python3 tests/conformance/run.py --changed   # 按 git diff 选测试模块
python3 tests/conformance/run.py --paths docs/x.md tests/conformance/test_a.py   # 按给定路径选(W109)
python3 tests/conformance/run.py memory      # 模块名模糊匹配
python3 tests/conformance/run.py -j1         # 串行,调试时输出不交错
python3 tests/conformance/run.py --list      # 只列出会跑哪些
```

`--junit-xml <路径>` 另写一份 JUnit XML:红的带 `<failure/>`,跳过的带 `<skipped/>`(W105)。为了拿到跳过,
每个分片由 `run.py --shard` 跑(运行器与 `unittest -q` 相同,输出逐字一样),跑完交回跳过的 ID;
`setUpClass`/`setUpModule` 里的跳过展开成它管着的用例。`pair.py` 读报告时不把跳过算"跑过",
所以一条用例变成跳过,完成时会被"不再跑的用例"拦下(W61)。

每条用例的临时仓库(`harness.PairRepo`)默认从进程内的模板复制(W106):键是合并后的配置、协议目录逐文件内容、
模板文本、`harness.py` 自身与 `git --version`,复制连 `.git`、不共享不链接。怀疑串味时用
`PAIR_HARNESS_NO_TEMPLATE=1` 让每条都从头建,两种跑法的结果应逐条一致。

`advance_to` 与 `ReportBase._cycle` 推进出来的场景也按键存成进程内快照(W110),同一键再来时整目录复制代替重放。
键收调用前 HEAD 的 sha 与提交序列、工作区(含被忽略的文件)与索引、`.pair/state.json`、调用参数、全部 `PAIR_` 环境变量;
推进后写进了自己绝对路径的场景不存。sha 进键之后命中不多(全量实测只快约 2%),但少了它会串味。
新用例若改 `PATH`、`GIT_*` 等非 `PAIR_` 变量再推进场景,键看不见,要么带 `PAIR_HARNESS_NO_SNAPSHOT=1`,要么扩键。
`PAIR_HARNESS_NO_SNAPSHOT=1` 关掉快照,开关两种跑法的结果应逐条一致。
测试仓库关掉了 git 的自动维护(`maintenance.auto=false`、`gc.auto=0`,W112):git 2.54 每次提交后在后台按抽样估计打包、删掉松散对象的目录,
会和快照、模板的整目录复制赛跑,表现为偶发的 `.git/objects/xx` 不存在。快照的存取都先复制到旁边、成了再换;复制失败就不存或退回重放,不让用例变红。
自己在用例里另建 git 仓库、又要整目录复制它时,照 `harness.NO_AUTO_MAINTENANCE` 设上。

`--changed` 的取舍写在 `CHANGED_RULES` 里,原则是**保守优先**:没有匹配规则的
改动一律跑全量。**改了 `pair.py` 也一律跑全量** —— 不是做不到更细,是做细了
不安全:守卫之间有顺序依赖,靠路径猜覆盖面会漏。真正需要细粒度选择的是变异
检查,那里用的是缓存,见下。

`--paths <路径…>`(W109)用同一套规则选模块,给协议的 `affected_test_cmd` 用:按**整名**取模块(`--changed` 是模糊匹配);
规则指向的模块不存在就跑全量;选不出模块时不跑用例,但给了 `--junit-xml` 仍写一份空报告(旧报告不能冒充这一次)。
规则的缺口由 `test_v1_run_paths` 静态扫描每个测试模块读的仓库路径与 import 守住:测试新读一处仓库文件、新导入另一个测试模块,
要在 `CHANGED_RULES`、`EXAMPLE_READERS` 或 `IMPORTED_BY` 补上,否则规则自检变红。运行时拼出来的路径扫不到,要手补。

### mutation_check.py:缓存

一个变异只要**有任何一个测试**抓到它就算过关。所以第一次跑完全量之后,
把"谁抓到了它"记进 `tests/conformance/mutation-cache.json`,之后先只跑那一个。
70 个变异点的变异阶段从十几分钟降到约 26 秒(整条命令约 70 秒,差的是基线)。
这两项都是 8 进程、缓存全命中(70/70,零回退)时的实测。

```bash
python3 tests/conformance/mutation_check.py --full      # 忽略缓存,全部重跑
python3 tests/conformance/mutation_check.py --only 死锁  # 只跑名字含"死锁"的
python3 tests/conformance/mutation_check.py --slice 1/6  # 分片(CI 或分次建缓存)
```

**缓存只影响快慢,不影响结论。** 子集没抓到会回退跑全量再下结论;缓存失效
(测试改名、防护挪位)会自动走回退路径重建。缓存文件**要提交**。

每个变异点只记**一个**抓手。回退分两段(W103):第一段只跑本工作项改过的测试文件
(`item_base` 以来改过的、加未跟踪的 `tests/conformance/test_*.py`,单进程 `failfast`),新登记变异的抓手
几乎总在这里;没抓到再用 `run.py -j --exclude <第一段> --failfast` 并行跑其余,一个分片红了就停掉其余分片。
两段都与快路径同一个隔离副本、同一个 `PAIR_MUTATION_RUN=1`。第二段可能拿到几个抓手,只存第一个;而且 `loaded` 要求"请求了几个就跑了几个",多记几个不但没有
冗余作用,反而让失效更频繁。所以它不是一份"每条防护由哪些测试守着"的完整清单,
只是"至少有这一个守着"。

新增一个变异点时不用手工填缓存,第一次跑会自己补上(那一个约 2 分钟)。

**缓存里还存着一份基线指纹**(`pair.py` + 全部测试代码的哈希)。快路径的前提是
"基线是绿的" —— 只有基线绿,才能把"这些测试失败了"归因到变异上。`--no-baseline`
恰好关掉了那个前提,所以它要过**两道闸**。

**第一道是指纹闸**(`baseline_verified`)。`--no-baseline` 时要求缓存里的指纹与
当前指纹相等,不等就停用快路径、退化成逐个变异点跑全量,并在输出里说明。

**它管的是成本,不是假绿。** `2a32b5f` 之后,一个正改到一半、某个测试本来就
红着的工作区会先被下面那道预检闸拦下、`return 3`,一个变异都不会跑(而光
预检就要付 36~44s)。所以没有指纹闸并不会让它报出"全部被抓到" —— 代价换
成白付一次全量预检加 70 次全量回退。指纹闸的价值是让这件事在 0.1 秒内
说明白:指纹对不上,快路径直接停用,不必等预检和回退把时间烧完。

**第二道是基线预检闸**(`precheck_no_baseline`)。`--no-baseline` 时先在
**未变异**的隔离副本里跑一遍全量套件,副本与判定环境同构 —— 同构的是两项
代码事实:`copytree` 排除 `.git`(`isolated_copy`)、env 里设
`PAIR_MUTATION_RUN=1`。失败集非空或运行器 rc≠0,就打印失败清单、归因说明与
三条下一步,以**退出码 3** 拒绝执行;全绿才放行。这道闸是**无条件**的,
不看指纹对不对得上,也不写缓存、不放宽 `verified`。

**但运行器不是同一个,别把它记进同构清单。** 预检用的是 `run_baseline` 那
一个**并行**运行器(`run.py -j <jobs>`);`check_one` 的判定跑的是**串行**
`unittest` —— 快路径 `unittest -q <ids>`;回退的第一段 `unittest -q -f <本项模块>`,第二段才是并行的 `run.py --failfast`(W103)。
两者发现的用例集相同(都指向 `tests/conformance`),差异只在并发与中断策略。
同构的是"在哪个副本里、带哪个环境变量跑",不是"用哪个运行器跑"。

**为什么有了指纹闸还要第二道:** 指纹闸只闸得住快路径。指纹对不上时回退路径
照跑,而回退路径的判据只有 rc≠0 —— **分不清失败来自变异还是来自环境**。基线
本来就红的环境里,每个隔离副本都复现同一个失败,于是每条变异都被判成"抓到",
报出一个恒真的 70/70 和退出码 0。两道闸的分工因此是:指纹闸管的是
**快路径可不可信**,预检闸管的是**归因可不可信**。

退出码:`0` = 全部被抓到。`1` 有**四种**来源:有变异点存活、变异点没匹配到
源码、默认路径下基线不绿、`--only`/`--slice` 一个变异点都没选出来(输出
"没有匹配 '<子串>' 的变异点。")—— 把 rc=1 一律读成"有变异点存活"会
误诊一次拼写错误。`2` 只有 argparse 的用法错误(`--slice` 不是 `k/n`、长选项拼错;
`argparse.error` 走 `SystemExit(2)`)。`3` 是 `--no-baseline` 被预检拒绝(打印失败清单、
归因说明与三条下一步)。两者曾经都是 `2`,只能靠 stderr 里有没有 argparse 的用法提示来区分;
第二十八轮 W52 把预检拒绝改成 `3`,只读退出码就分得开。

默认路径(不加 `--no-baseline`)的行为与成本一行未变 —— 预检与它自己那次
`run_baseline` 同量级,恰好接替了被跳过的那一次全量运行。

**基线按内容复用(W104)。** 基线在隔离副本里跑绿后,把这份内容的指纹写进 `tests/conformance/.baseline-record`
(被 `.gitignore` 忽略,本机产物)。指纹直接取 `pair.py` 的 `content_fingerprint`(W57 口径,排除表读 `.pair/config.json`),
另外排除 `mutation-cache.json` —— 它是本工具自己写的产物,登记新变异时必改(人类答复 A1)。下一次指纹相同、
又没有 `PAIR_FRESH_TESTS=1`,就打印"基线复用"、不跑基线,`--no-baseline` 时也不跑预检;基线红则删掉记录。
所以 tester 在 review-impl 跑过 `--only` 之后内容没再变,完成交接时那一遍基线(约 4 分钟)就省了。
隔离副本也不再拷被忽略、未跟踪的路径(`.yunxia/`、`.pair/scratch/`、协议日志与报告等),被跟踪的照拷;问不了 git 时全拷。

#### 这里有两个坑,已经用测试封住了

改这块之前先读 `test_mutation_tooling.py`,它测的是**变异检查自己失效的方式**:

1. **变异运行必须设 `PAIR_MUTATION_RUN=1`。** 否则 `test_docs_consistency`
   里的"变异点仍能匹配到源码"会因为源码被改坏而失败,于是**每个变异都显得
   被抓到了**,真正存活的变异被掩盖。
2. **缓存里必须存完整的 `module.Class.method`,而且要验证它们真的跑起来了。**
   `unittest` 对认不出的 id 会报 `_FailedTest` 并非零退出 —— 这和"抓到了变异"
   在退出码上一模一样。不识别这一点,一份过期缓存就能让 70 个变异全部假装通过。

两个坑是同一类:**让一个本该有拦截力的检查变成恒真的,而且看着是绿的。**
这正是这个项目最在意的失败模式,所以它们自己也必须被测住。

起一个可跑的样板项目:

```bash
python3 examples/make-demo.py /tmp/pair-demo
```

它只在 git 自己推不出 **author 或 committer** 身份时才兜底 —— 探测
`git var GIT_AUTHOR_IDENT` 与 `GIT_COMMITTER_IDENT` 两条的退出码,**任一**
非 0 才往样板仓库的 `.git/config` 写 `user.name=conformance` /
`user.email=conformance@test`(取值沿用 `tests/conformance/harness.py` 的既有
约定)。两个 ident 都要探,因为 `git commit` 要 author 与 committer 两份身份、
各自可以独立来源:只注入 `GIT_AUTHOR_*` 的机器上 author 探测 rc=0 而
committer 探测 rc=128,只探一条就会一字不写、随后 commit 照样失败。已经有
身份的机器一字不写(两条都 rc=0 才不写),写进去的也只是仓库级配置、不碰
`~/.gitconfig`;而且已注入的那一份仍然优先 —— 实测 author 保持人类给的值,
只有 committer 落到兜底上。想用自己的身份,在样板仓库里
`git config user.email 你的邮箱`。

## 新增一条防护时

**先过准入:新机制要指得出一次真实的失败**(第六十四轮后的讨论定稿,`docs/proposals/演化方向-第六十四轮后.md`)。
算数的是远端 CI、使用者报告、独立运行或外部项目上的运行;本仓库自己日常开发的摩擦、"想到可能会"都不算。
修缺陷、文档、`cover`、`refactor` 不受限。立项时在 PLAN 的「来源」里点名那一次失败。

五步,缺一不可 —— **但没有任何一个角色能独立走完这五步。**
按 `.pair/config.json` 的 `roles`,它横跨两个独占路径:

| 步骤 | 落在哪 | 谁能写 |
|---|---|---|
| 1. 加拒绝分支 | `pair.py` | **dev** |
| 2. 加作弊用例 | `tests/conformance/` | **tester** |
| 3. 补 `MUTATIONS` 变异点 | `tests/conformance/mutation_check.py` | **tester** |
| 4. 登记 `ENFORCEMENTS` + 文档标记 | `pair.py` + `docs/` | **dev** |
| 5. 同步文档 | `docs/` 与 skill 内的 `references/` | **dev** |

单人维护时这是一份完整的检查表;切成两个角色之后,它是**两个人各持一半**。
所以下面按角色分开写,并写明交接时怎么把另一半递过去。

### dev 的三步(1、4、5)

1. **在 `pair.py` 里加拒绝分支。** 拒绝文案要包含:拦了什么、为什么、怎么改。
   agent 只能看到这段文字 —— 它就是这条规则的全部说明书。
2. **在 `pair.py` 的 `ENFORCEMENTS` 里登记一个 id**,并在
   [protocol-spec.md](protocol-spec.md) §4 或 [architecture.md](architecture.md)
   的强制力分布表上方那行 `<!-- pair-enforcements: ... -->` 注释里加上它。
3. **同步文档**:`references/rules.md`(判例)、
   [protocol-spec.md](protocol-spec.md)(规范)、
   [troubleshooting.md](troubleshooting.md)(被拒了怎么办)、
   [design-decisions.md](design-decisions.md)(值得留 ADR 的决策)。

**并且:在交接说明与工作项笔记里点名"第 2、3 步还欠着"**,把 tester 要写的
那两样说清楚(哪条防护、拆掉它的字符串片段大概长什么样)。
笔记随工作项作废,所以**如果对方那一轮没补上,要在完成前写进决策记录** ——
否则那条防护就是没有保障地上线了。

### tester 的两步(2、3)

1. **加一个扮演作弊 agent 的用例**,断言它被拦住。
2. **在 `MUTATIONS` 里补上对应变异点** —— 一段能拆掉这条防护的字符串替换。
   **没补的防护等于没有保障。**

**时机上有个坑,而且它不是时机问题,是流程结构问题:**

新分支的变异锚点是 `pair.py` 的**字面源码片段**,而
`test_变异点仍能匹配到源码` 要求它 `count(old) == 1`。防护还没写出来时,
任何锚点都是失配 —— 要它匹配,tester 就得把 dev 将要写的那几行逐字写死,
那是在断言实现细节。**所以第 3 步只能等实现落地之后。**

**但实现落地之后,tester 在这个工作项里已经没有可写回合了。** 实算
`feature` / `bug` 的流程:

```
spec(tester,可写)→ impl(dev)→ review-impl(tester,只读)
                              → review-test(dev,只读)→ DONE
```

tester **唯一可写的阶段是 `spec`**;`review-impl` 是只读评审,
`mutation_check.py` 不在它的可写路径里。而回到 `spec` 的边只有两条 ——
`('impl', 'changes')` 与 `('review-test', 'changes')` —— **两条都由 dev 发起**。
tester 自己那次打回(`review-impl changes`)去的是 `impl`,是 dev 的回合。

**结论:在一个 feature 工作项里,tester 补变异点的机会完全由 dev 决定。**
所以第 3 步只有两条出路:

1. **dev 打回一次**(出于任何正当理由),tester 在退回的 `spec` 回合顺带补上
   —— 第四轮 W8 就是这么落地的,但那是**运气**:dev 恰好为别的缺口打了回;
2. **单开一个后续工作项**(`[cover]` 合适)专门补 —— 第三轮 W7 就是这么做的。
3. **在 `spec` 回合就把锚点按"实现应该长什么样"写下来**,让
   `test_变异点仍能匹配到源码` 红着交给 dev,并在交接说明里写明
   "要换写法就在 `review-test` 打回我、并给出你实际用的片段"。
   dev 照片段实现,锚点即刻匹配,不需要额外往返。

**第 3 条最好,但有前提:那个片段本身要有依据。** 第四轮 W8 用的片段是
`(args.doc_reason or "").strip()` —— 它和同一份文件里 `--checked` /
`--uncovered` 的既有口径**逐字一致**,所以那不是凭空规定实现,是照抄仓库
自己的写法。**分支形状自由度大的时候不要用它**:那时逐字规定实现就是越界,
dev 应当打回。同一轮的 W9 就因为这个改回了第 1、2 条。

**不要指望第 1 条。** dev 交出实现时应当在交接说明与笔记里点名"第 3 步欠着、
锚点大概是这几行";如果直到 `review-test` 都没有打回的正当理由,
**dev 必须在 `approve` 之前把这笔欠账写进 `DECISIONS.md`** ——
笔记随工作项作废,而一条没有变异点的防护上线之后,没有任何东西会提醒你。

**反过来也有一个坑:** dev 写新代码时可能不小心让某个既有锚点命中两处
(照抄了一行现成的判断),`test_变异点仍能匹配到源码` 会红,而 dev 改不了
`MUTATIONS`。第四轮实测撞过一次,dev 那一侧的出路是**换一种等价写法**
让锚点保持唯一,并在代码里留注释说明为什么不能照抄 —— 否则下一个人会
"顺手修正"回去。

第 4 步不是形式主义:`tests/conformance/test_docs_consistency.py` 会拿
`ENFORCEMENTS`、`DEFAULT_STATE`、子命令列表逐一核对文档,漏改就红。

**这条纪律本身就是这个项目的论点用在自己身上:** 散文规则靠不住。
在那个测试出现之前,"同步文档"这一步只靠记性 —— 而它已经漏过一次
(SKILL.md 写「五条命令」,README 写「六条」)。

### 增删了一条 ADR / 不变量,或者在文档里引用了源码

同一份测试还盯着两类会**静默漂移**的东西:

- **散文里的计数。** `README.md` / `docs/README.md` 写的"N 条 ADR""16 条
  不变量",分别与 `## ADR-` 的条数和 `len(HANDOFF_INVARIANTS)` 对齐。
  提案文档(`improvements.md`)豁免 —— 它会引用过去与将来的计数。
- **文档里的源码引用。** 形式是 `` `<仓库相对路径>#<符号>` ``,
  符号是 `def` / `class` / 模块级赋值的名字,**含类内方法与嵌套函数**
  (`Result.text`、`cmd_init.put`)。符号在该文件里重名时必须写限定名 ——
  `harness.py` 里 `run` / `git` / `read` / `exists` 各有两处,裸名等于抽签。

**行号形式 `` `<路径>:<行号>` ``(含区间)会直接红**,并给出应改成的符号。
不算引用的只有两类:```` ``` ```` 围栏里的内容,以及目标 `.py` 文件在仓库里
不存在(`src/auth.py:42` 那种虚构举例)。带 `@<sha>` 的是历史快照 ——
运行报告与"已解决"留档记的是**当时**的状态,不参与检查,也不校验那个 sha。

符号粒度不够时(要指的是函数体内某一行注释、某一句 `print`),用文字描述
补充,那是给人读的,不参与判定。

**覆盖边界:它只认带文件名的引用。** 省掉文件名、只写 `` `:1787` `` 的裸坐标由另一条检查管
(`test_docs_consistency` 的 `TestNoBareCoordinates`,第三十轮 W55):规范性文档里出现就红。
**豁免三类历史记录** —— `improvements.md` 里已解决(✅ / 只留档 / 已知边界)的条目与「已解决(留档)」一节、
`design-decisions.md` 的 ADR、独立运行的报告与日志(`dogfood-run-*.md`)。那里的坐标记的是当时的状态,
人类裁决不迁移、也不检查(改它们等于改证据);它们会随代码漂,读的时候按"当时"理解。
W55 之前的统计是 66 处,绝大多数就在这些豁免区里。

**为什么不再用行号绊线。** 上一版记的是被引文件的**行数**,一变就红,
让人逐条核对后更新那个数字。它有一个逃逸口:**不核对,直接改数字就能变绿。**
第三轮实测这个逃逸口被真的走过一次 —— `fc5c212` 造成的 `+6` 偏移从未被修复,
而绊线记的数字与实际行数完全一致,一声不吭。符号引用没有这个口子:
符号不存在就是不存在,没有一个数字能改。

变异点的写法就是拿一段唯一的源码片段换成不生效的版本:

```python
("拆掉测试删除防护",
 "    if deleted and not args.allow_deletion:",
 "    if False:"),
```

跑变异检查时它会逐个应用替换,确认对应测试**由绿变红**。
如果拆掉之后测试仍然全绿,说明那条防护没有任何测试在守着它。

## 拒绝文案的写法

拒绝文案是这个项目里最重要的文本,因为它是 agent 唯一会读到的解释。

**好的拒绝文案:**

```
拒绝交接 —— 你删除了已有测试:
  tests/test_auth.py

测试是规格,删除它等于悄悄缩小验收范围。
确有正当理由(比如该用例已被更好的用例取代)就显式声明:
  python3 <路径> handoff "说明" --allow-deletion "删除理由"
理由会写进提交记录,对方在评审时必然看到。
```

三个要素:**具体拦了哪个文件 / 为什么这是个问题 / 下一步该敲什么命令。**

**不要**写成"操作被拒绝,请检查配置"。agent 会去猜,而猜的方向通常是绕过。

## 修改协议语义时

改阶段序列、红绿纪律、角色边界这类**语义**变更,先回答三个问题:

1. **它能被编码吗?** 不能就别加进 `pair.py`,写进 `rules.md` 当判例,
   或者设计一个"强制留痕"的替代品(参考 `--allow-deletion` /
   `--no-decision` / 契约歧义结论的做法)。
2. **它会不会削弱另一条防护?** 记忆层就踩过这个坑:
   `docs/notes/` 若并进 `shared_paths`,"异议必须写下来"那条检查会被随手写的
   笔记静默满足。`verify-setup` 里那条路径重叠检查就是为此存在的。
3. **老仓库怎么办?** 新的 state 字段要有默认值,缺失时对应检查自动跳过
   (`contract_sha` 是范例);新的 config 字段要可选,不配时行为与现在完全一致。

## 反向约束

这些是明确不做的,提 PR 之前先读 [ADR](design-decisions.md) 和
[improvements.md 的"不做的事"](improvements.md#不做的事反向约束):

- 不加第三个评审角色
- 协议不提供两个 agent 直接对话的通道,并要求 agent 不用宿主提供的(只用来唤醒,见 P0-8)
- 决策条目不加"分析"字段
- agent 不能改 `docs/CONTRACT.md`
- 自动唤醒对方不能是默认行为
- 协议逻辑不能出现在 CLI / MCP / 任何适配层

想推翻其中一条,请在 PR 里针对对应 ADR 的**理由和代价**逐条回应,
不要只说"这样更方便"。

## 依赖纪律

`pair.py` **只用标准库**,单文件。

理由:它要被复制进任意一个项目、由任意一个 harness 执行。
多一个依赖就多一处安装失败的可能,而安装失败等于协议失效。

`requires-python = ">=3.9"`。用到更新的语法前先确认没必要。

## 文档纪律

- **定位口径有绊线守着。** 入口文档(README、SKILL.md、docs/README、
  design-philosophy、本文)的**开头**必须写明目的:两个 agent 共同把
  `PLAN.md` 里的工作项交付出来;而"防漂移""防点头""对抗"这类**手段词
  不能出现在目的槽位**(见 [ADR-022](design-decisions.md))。
  `test_docs_consistency.py` 的两条检查会红。既有 ADR、improvements、
  运行报告豁免 —— 它们是记录,不是主张。
  **它是绊线不是校验器:** 换一种没列进表里的句式照样能漂。
- **全部 md。** 目录见 [docs/README.md](README.md)。
- **一件事只在一个地方说清楚,别处链过去。** 现在的分工:
  为什么 → `design-philosophy.md`;是什么 → `protocol-spec.md`;
  怎么用 → `command-reference.md`;出错了 → `troubleshooting.md`;
  别人怎么做 → `prior-art.md`;为什么不那样 → `design-decisions.md`。
- **外部结论要带出处链接。** 这个项目的很多设计依赖实证
  (比如"不加第三个 agent"),没有出处就没法被后来人评估。
- 中文正文,代码/路径/命令保持原样。

## 提交信息

普通开发提交用 conventional commits(`feat:` / `fix:` / `docs:` / `chore:`)。

注意:`pair.py` 自己生成的提交有固定前缀(`test:` / `feat:` /
`review(impl)/approve` / `dispute:` / `chore(pair):`),那是协议事件,
不要手工模仿。

## 版本

`SKILL.md` 的 `metadata.version` 与 `pyproject.toml` / `cli/pair_bootstrap`
的 `__version__` 是两条独立的线:

- **协议版本**(SKILL.md)—— 语义变更时 +1。存量仓库靠"新字段有默认值"
  平滑升级,不做迁移脚本。
- **CLI 版本** —— 打包变更时 +1。

协议语义变更要在 PR 描述里写清楚**老仓库会不会被卡住**。
