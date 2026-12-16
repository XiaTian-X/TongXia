# 协议规格

> 规范性文档。描述 `pair.py` **实际**的行为。
> 与实现不一致时以 `pair.py` 为准,并且那是一个需要修的 bug。
>
> 关键词:**必须** / **不得** / **应当**。前两者由脚本强制,后者靠留痕与评审。

## 1. 角色

两个角色,`tester` 与 `dev`。

### 1.1 角色解析

按优先级依次尝试,先命中先用:

1. 环境变量 `PAIR_ROLE`
2. 文件 `.pair/whoami`(内容为角色名,首行)
3. 当前 git 分支名形如 `pair/<角色>`

三者都没有时脚本**停止**并要求 agent 去问人类。角色**不得**由 agent 自行假定。

### 1.2 默认写权限

| | tester | dev |
|---|---|---|
| 可写 | `tests/` | `src/` |
| 不得写 | `src/` | `tests/` |
| 职责 | 把工作项翻译成**会失败**的测试 | 让失败的测试变绿 |

实际路径以 `.pair/config.json` 的 `roles` 为准。两个角色的路径集合
**不得**存在交集 —— 这是零冲突保证的全部来源,`verify-setup` 会拿真实文件树
逐个试匹配并报出重叠。

## 2. 阶段与归属

| 阶段 | 归属 | 含义 |
|---|---|---|
| `idle` | tester | 无工作项在进行,等认领 |
| `spec` | tester | 写失败的测试 |
| `impl` | dev | 最小实现至绿 |
| `review-impl` | tester | 审实现是否作弊 |
| `review-test` | dev | 审测试是否过拟合 |
| `discuss` | 两方轮流(`discuss.turn`) | 讨论方向问题;工作项挂起,只写散文(§5.6,W67);`--understand` 时从 idle 进入、读懂存量代码(§5.6.1,W72) |

`review-impl` 与 `review-test` 是**评审阶段**,只读:本回合只能写
`shared_paths`(默认 `docs/reviews`)、记忆层路径与提案目录(`proposal_paths`,配了才有)。夹带任何代码改动都会被拒绝。

`impl` 是**异议阶段**:dev 在此可以用 `handoff changes` 打回,详见 §5.3。

## 3. 工作项

### 3.1 PLAN 格式

`docs/PLAN.md` 里的工作项**必须**是这一行形态,`claim` 靠它识别:

```markdown
- [ ] **W1** [feature] — 标题
  - 验收标准:<可观测的、能写成断言的条件>
  - 对应契约:`docs/CONTRACT.md` → <小节名>
```

- 类型标记可省略,缺省 `feature`。
- `对应契约` 那一行是**必须**的,`verify-setup` 会检查它指向的小节真实存在。
- 完成时由脚本把 `[ ]` 勾成 `[x]`。这是脚本的权限,不是 agent 的。

### 3.2 类型与流程

| 类型 | 起始阶段 | 转移 | 红绿要求 | 额外强制 |
|---|---|---|---|---|
| `feature` | `spec` | spec→impl→review-impl→review-test→DONE | spec=**RED**,其余=**GREEN** | — |
| `bug` | 同 `feature` | 同 `feature` | 同 `feature` | — |
| `cover` | `spec` | spec→review-test→DONE | 全程 **GREEN** | spec 回合**必须**新增或修改测试文件 |
| `refactor` | `impl` | impl→review-impl→DONE | **GREEN**;异议后的 spec 不判 | impl 回合**必须**交出考古记录 |

打回边:

| 从 | 裁决 | 到 |
|---|---|---|
| `review-impl` | `changes` | `impl` |
| `review-test` | `changes` | `spec` |
| `impl` | `changes`(异议) | `spec` |

`refactor` 也有 `impl` 的异议边(W84),它的 spec 只能经异议到达,普通交接回 `impl`,不判红绿。

不在表内的 `(阶段, 裁决)` 组合被拒绝,提示"状态可能已损坏"。

**只涉及测试的打回走捷径**(`feature` / `bug`):`review-test changes` 之后的 spec 回合,若交接时
**GREEN**、这一回合**实际没改**规划或契约、且契约与最近一次 review-impl approve 时的工作区内容相同,
下一阶段是 **review-test**,跳过 impl 与 review-impl —— 实现在那之后没有人能改过。
任一条件不满足、或状态里没有记录(老状态),照旧进 impl。死锁计数不因捷径清零。

### 3.3 认领

`claim <ID>` 的前置条件,任一不满足即拒绝:

- 执行者是 `tester`
- 当前阶段是 `idle`
- `require_setup_verification` 为真时,`state.setup_verified` 必须为真
- 同上为真时,**两个角色**上次通过校验时读的契约
  (`state.setup_verified_contract[<角色>]`,取**工作区内容**的 blob sha)都必须和现在
  工作区里的一致;记录缺失或契约读不到都算不一致 —— 契约改过就要重跑 `verify-setup`。
  **例外(W98)**:记账的那一版能从对象库读回,现在的契约相对它只有新增行、新增行里没有 Markdown 标题 → 算一致;
  该角色的 `status` 列出新增行,它下一次成功交接时记账更新到现在这一版
  拒绝文案点名是哪个角色,只有那个角色自己重跑才能解锁

**idle 时轮到谁**:门禁开着、tester 那一份作数而 dev 那一份不作数时,idle 的归属是 **dev**
(`whose-turn` 输出 `turn dev`,dev 的 `status` 给出重跑指引)—— 否则只有 dev 能解锁、
归属却是 tester,驱动器会反复调度 tester。tester 那一份不作数时照旧先轮到 tester。
**idle 时认领闸把路全堵死**(W83):裁判副本与正本不一致,或者每个未完成的工作项都过不了下面工作项级的认领检查
(类型合法、契约小节与 `依据`、待澄清标记、签完未批准的提案、refactor 保护测试,与 `claim` 同一个函数;
篡改与副本两条不在其中:篡改是角色级检查,副本单独先判),`whose-turn` 输出 `stop` 并逐项点名 `<ID>:<拒绝理由头一行>` ——
这些只有人类能解。至少一项能认领就照旧;工作项进行中不判。
**讨论阶段不判规划做完**(W89):PLAN 全部勾完时 `whose-turn` 输出 `stop`、`status` 提前收尾,但讨论阶段(含 understand)例外 ——
照常按讨论里轮到的一方输出 `turn`、给讨论简报;开工前校验、死锁闸、篡改三条 `stop` 照旧。
- 工作项存在于 PLAN、未完成、类型合法
- `state.json` 未被篡改
- 裁判副本 `.pair/enforcer.py` 与正本 `pair.py` 逐字节一致(只在 claim 查:工作项进行中 dev 正在改正本)
- 非 `cover` 项:`对应契约` 指向的小节(只看第一条)不重名、存在、写了 `依据`,且依据可断言
  (`人类定稿` 或 `考古观察@<sha>`)
- `feature` / `bug` 项(W82):同一小节的标题行、正文与子小节里,代码以外没有待澄清标记
  `[待澄清: <问题>]` / `[NEEDS CLARIFICATION: <问题>]`。冒号与问题可省,冒号认半角与全角,
  英文不分大小写、两词间任意空白,括号认 `[]`、`［］`、`【】`;问题文本不含右括号,没有右括号的不算。
  围栏代码块与行内代码(N 个反引号开、恰好 N 个关,不跨空行)里的不算,HTML 注释里的照算。
  拒绝文案原样列出标记,最多 5 条,超出写"另有 N 处"。cover 断言代码现状、refactor 由保护测试守行为,不拦
- `refactor` 项:声明了 `保护测试`,路径存在且属 tester
- 所有类型(W90):没有一份"两方都签了最后一个 diff 块、还没有它的批准行"的提案,会在应用后改动这一项 `对应契约` 指向的小节
  (连同子小节;被删掉也算)。块在内存里应用,不写盘、不调用 `git apply`;应用不上的块不算(`ratify` 同样会拒它)。
  拒绝文案点名提案与小节,写出两条出口:人类 `ratify`,或在提案末尾追加新的 diff 块(修订或撤回)让旧签字作废

成功后:写入 `item` / `item_type` / `phase`(该类型的起始阶段),
`changes_count` 归零,记录 `contract_sha`(契约文件当前的 git blob sha),
并**立即提交** —— 既是留痕,也让 state 文件回到"干净",
否则下一次 `handoff` 的篡改检测会误伤它。

## 4. 不变量

`handoff` 按以下顺序校验。任何一条不过即拒绝提交,**不得**绕过。

<!-- pair-enforcements: turn-ownership project-done state-untampered verdict-valid transition-valid request-closed write-boundary test-deletion new-tests review-test-gap review-naming dispute-evidence review-evidence archaeology-sha document-shape memory-gate red-green deadlock -->

| # | 不变量 | 触发条件 |
|---|---|---|
| 1 | 回合归属 | 执行者必须是当前阶段的归属角色 |
| 2 | 项目未结束 | PLAN 里还有未完成的工作项 |
| 3 | 状态未被篡改 | `.pair/state.json` 在工作区里未被改动。改动即还原为上次提交的版本并拒绝 |
| 4 | 裁决合法 | 评审阶段必须给 `approve`/`changes` 且理由非空;`approve` 只能出现在评审阶段 |
| 5 | 流程合法 | `(阶段, 裁决)` 在该类型的转移表里 |
| 6 | **代办已收口** | 发给执行者、还开着的代办必须先 `fulfill` 或 `decline`;会完成工作项的交接不能有任何开着的代办(§5.5) |
| 7 | 写权限边界 | 每个改动文件必须命中当前阶段的可写路径,不在 `frozen_paths` 下,且(配了 `scope` 时)落在 `scope` 内 —— 评审目录与记忆层对 `scope` 豁免。**评审目录顶层已提交的 `.md` 只能追加**:相对 HEAD 有删除行(含删除、改名)即拒绝,不分阶段、不分角色;`verify-setup` 对它那份结论同样判,且拒绝早于写状态 |
| 8 | 测试删除 | 删除 tester 路径下的文件必须带 `--allow-deletion "理由"`。改名按旧路径删除 + 新路径新增判 |
| 9 | 新增测试 | `cover` 的 spec 回合必须有非删除的测试文件改动;配了 `test_report` 时,门禁报告里还要有至少一条跑过的、认领时基线(`<item_base>` 那一刻的 `.pair/full-baseline.json`)里没有的、不是声明过的改名新名的用例,读不出就不判(W81,`cover-executed`) |
| 10 | **测试缺口** | 带 `--test-gap` 时:只能在 review-impl、只能在 review-impl 通过后还有 review-test 的流程(feature/bug)、说明去掉空白后非空 —— 这三条在流程合法之后就判;必须有非删除的 tester 路径改动且不在 `review_append_paths` 下;`changes --test-gap` 期望 RED。带了它,写权限边界对 tester 路径放开,只追加路径照旧只追加 |
| 11 | **评审目录命名** | 顶层 `.md` 的名字要对上 PLAN 里某个工作项,或是固定名;`questions_file` 也放行(W92) |
| 12 | 异议举证 | `impl` 阶段的 `changes` 必须在 `shared_paths` 下写了文件 |
| 13 | **评审证据** | `approve` 必须带 `--checked` 与 `--uncovered`;`changes` 的理由或本回合的评审文件里必须有一处 `路径:行号`,且路径真实存在 |
| 14 | **考古 sha** | `依据: 考古观察@<sha>` 的 sha 必须是真实 commit |
| 15 | **文档形状** | 异议必须存在且三小节;`contract-change-<ID>.md` 四小节;`baseline.md` 两小节 |
| 16 | 记忆层门禁 | 见 §6 |
| 17 | 红绿 | 按类型的 `expect`。**提异议那一回合全豁免**;**打回之后紧接着的 spec 回合只豁免 RED**(cover 的 GREEN 仍然强制),并另外要求本回合真的改动了 tester 路径下的文件 |
| 18 | 死锁闸 | 同一工作项 `changes_count` 达到 3 时停止轮转 |

### 4.1 路径归属判定

一个路径属于某模式集合,当且仅当:**命中至少一个正模式,且不命中任何负模式。**
以 `!` 开头的是负模式。

`.pair/.last-test.log` 与 `ignore_paths` 命中的路径完全不参与边界检查。

`proposal_paths`(W66)在除 idle 外的四个阶段对两个角色都可写;直接位于某个提案目录下的、已提交的 `.md` 只能追加,相对 HEAD 有删除行(含删除、改名)即拒绝,不分阶段、不分角色(与评审目录同一口径)。

`review_append_paths` 里评审阶段执行者名下的路径单独判:文件必须已在 HEAD 里、相对 HEAD 没有删除行,否则拒绝;满足就放行,不再走越界判定。

review-impl 带 `--test-gap`(W75)时,可写路径加上 `roles.tester`。只追加路径的判定排在前面,所以它们仍只追加。

支持的通配:`*`(不跨 `/`)、`**`(跨 `/`)、`?`、`[...]`。
不含通配字符的模式按**前缀目录**匹配(`tests` 匹配 `tests/a/b.py`)。

### 4.2 红绿判定

`run_tests()` 执行 `PAIR_TEST_CMD` 环境变量或 `config.test_cmd`,
输出重定向到 `.pair/.last-test.log`,**退出码为 0 即 GREEN**。

**同样的内容不跑第二次**(第三十一轮 W57)。执行之前先算指纹:实际要执行的命令 + 工作区内容(临时索引里每一项的模式与
blob 哈希,含未跟踪、尊重 `.gitignore`)+ 已跟踪路径的集合;排除 `.pair/state.json`、协议日志、评审目录(`shared_paths`)
与记忆层(memory 开着时的 `notes_dir`、`decisions_file`)。日志最后一行记 `[pair-test-record] <指纹> <退出码>`;
指纹与上一次相同就直接用记下的退出码,不执行、不改日志 —— 日志仍是产生这个结果的那次运行的输出。
`status`、`verify-setup`、`handoff`、`init` 都走这一条;`full_test_cmd` 用自己的日志、各记各的。
前提是测试确定、环境不变:被忽略的依赖目录、测试环境本身、HEAD 与提交历史都不在指纹里。
`PAIR_FRESH_TESTS=1` 或删掉日志即强制重跑。算不出指纹(`git add -A` 或 `ls-files` 失败)时照常执行、不写记录。

`cover` 类型在 GREEN 要求未满足时给出专门文案:测试变红说明发现了真实缺陷,
应当告诉人类改成 `[bug]` 类型,**不得**在 cover 回合里放宽断言让它变绿。

### 4.3 死锁闸

`changes_count` 绑定在工作项上,`claim` 时归零。达到 3 时:
写入 state、追加 `deadlock_hits` 留痕、单独提交一次、然后拒绝并要求交给人类。

`approve` 路径**不**被硬锁 —— 打回三次后一方说"我接受"是合理的收敛,
而且它带理由、进提交记录、人类看得见。

### 4.4 回合预算(W79)

死锁闸管打回,`discuss_limit` 管进讨论的次数;讨论回合内部的来回和以后任何不计数的旁路,由回合预算兜底。
`item_turns` 记本工作项已换手几次:`handoff`(含讨论回合里的那一种)、`discuss` 开场、`resume` 成功一次加 1;
`claim`、代办三件套、`sign`/`ratify`、空闲时的 understand 不加。`claim` 与完成时清零。

`item_turns >= max_item_turns`(配置,默认 20,0 = 不限)之后再换手即拒绝,判点在跑测试之前;目标是 `DONE` 的交接不拦。
第一次撞上时追加 `item_turn_budget_hits`(形如 `W3 x20`),只把状态文件单独提交一次,主题
`chore(pair): 工作项 <ID> 交接 <N> 次,用完回合预算`;同一工作项再撞不重复提交。工作区里本回合的改动原样留着。
它不在上表里:讨论的三个入口同样判它(`ENFORCEMENTS` 的 `item-turn-budget`)。

## 5. 命令契约

完整用法见 [command-reference.md](command-reference.md)。此处只列规范要点。

### 5.1 status

**必须**是每回合的第一条命令。**在跑它之前不得读代码、不得改任何文件。**

它输出:角色、当前阶段与归属、红绿、本阶段的具体任务,
并在轮到执行者时注入记忆(§6.3)。

`sync` 为真时先 `git pull --rebase`;失败会被上报。

### 5.2 handoff

```
pair.py handoff "说明"
pair.py handoff approve "摘要" --checked "…" --uncovered "…"   # 仅评审阶段
pair.py handoff changes "问题清单"     # 评审阶段,或 impl 阶段的异议
  [--allow-deletion "理由"]
  [--no-decision "理由"]
  [--test-gap "说明"]     # 仅 feature/bug 的 review-impl:tester 补自己的用例
  [--renamed "旧=新"]     # 可多次;仅 tester 的 spec,或带 --test-gap 的 review-impl:声明改了名的用例
```

提交信息格式:

```
<前缀>: <说明>

role=<角色> phase=<从> -> <到> item=<ID> type=<类型>
[删除测试(已声明): <理由>\n  <文件列表>]
[测试缺口: <说明>]
[改名(声明): <旧> → <新>]        # 每条一行
[新用例(跑过): <N> 条]            # cover 的 spec 回合,W81
[改名(对上了): <旧> → <新>]      # 完成时,每条一行
[未留决策(已声明): <理由>]
```

前缀:`test`(spec)、`feat`(impl)、`review(impl)`、`review(test)`,
带裁决时追加 `/approve` 或 `/changes`;异议路径固定为 `dispute`。

### 5.3 异议路径(dev 在 impl 阶段打回)

dev **不得**改或删测试,一条都不行。测试写错时的**唯一**出路:

1. 在 `docs/reviews/` 写清楚:哪条用例、和契约的哪一条矛盾、应该改成什么
2. `pair.py handoff changes "..."`

回合退回 tester 的 spec 阶段。该路径**豁免红绿不变量** —— dev 正是因为测试
写错、弄不绿才打回的,拿 GREEN 卡它等于逼它照错误断言写实现。
但边界仍然生效:只能写 `docs/reviews/`。

**带着代办异议不计数**(§5.5):dev 手上有自己发给 tester、还开着的代办时,这次异议不计入 `changes_count`,
那些代办记为被带过(`carried`);tester `decline` 其中一条就补计一次。

### 5.5 代办通道(request / fulfill / decline)

"知道该改成什么,但没权限"时,把一处落在对方路径里的机械改动交给对方(第三十六轮 W65)。

```
pair.py request --path <路径> [--path …] "<改什么,含具体值>" --reason "<为什么我改不了>"
pair.py fulfill R<n> ["说明"]
pair.py decline R<n> "<理由>"
```

- 三条都只在自己的回合执行,开头先查状态篡改;都只提交状态文件(窄提交),工作区里没提交的改动不动。
- `request` 只在 spec / impl 用。每个路径必须归对方角色;归自己的直接改;冻结或孤儿路径拒绝,交给人类(附可直接执行的 diff)。
  内容与理由不得为空。记进 `requests`,不改阶段、归属与 `changes_count`。提交信息 `chore(pair): 代办 R<n> …`,正文含内容、理由与路径。
- `fulfill` 只能由被请求方执行;请求的路径里至少一个自 `base` 起有改动(含工作区),否则拒绝。它是记账,不是执行。
- `decline` 只能由被请求方执行,理由不得为空。被异议带过的代办被拒,`changes_count` 补加 1,到上限照死锁闸处理(§4.3)。
- 收口见 §4 第 6 条;`claim` 清空 `requests`。`status` 列出发给自己、还开着的代办,`report` 有代办次数与被拒率。
- **不得用来表达分歧。** `--reason` 回答"为什么我改不了"(路径归属),不回答"为什么你错了";分歧走 `handoff changes`。

### 5.6 discuss 阶段:挂起与恢复(W67,P0-5 的 D2)

做的过程中暴露的方向问题,当场讨论清楚:工作项原样挂起、原样恢复。

```
pair.py discuss --proposal docs/proposals/<主题>.md "<为什么>"   # 进入
pair.py handoff "<说明>"                                          # 讨论回合交给对方
pair.py resume "<结论>"                                           # 结束讨论,原样恢复
```

- **进入**:只在自己的回合、有工作项进行时(四个工作阶段)。要配 `proposal_paths`;提案在提案目录下,且本回合在里面新写或追加了内容;工作区只能有散文改动(提案、评审目录、记忆层),否则拒绝并点名;同一工作项进入的次数不超过 `discuss_limit`(W69;默认 1、0 = 不允许;撞额度只拒绝这一次,不停轮转)。挂起现场(原 `phase`、`last_actor`、`after_rebound`、`rebound_from`)记进 `discuss.suspended`,`phase` 改为 `discuss`,轮到对方;`item`、`changes_count`、代办不动。提交主题 `discuss: …`。
- **讨论回合**:`handoff` 在 discuss 阶段走单独一支 —— 执行者必须是 `discuss.turn`,本回合必须在那份提案里追加,只能写散文,已提交的提案与评审只能追加;不判红绿、不计数、不碰 `after_rebound` 与 `rebound_from`。
- **退出**:`resume` 只在自己的讨论回合用,两个角色都发过言(本回合追加了提案算本回合这一方)才行;把挂起现场原样写回,结论进正文,工作项记进 `discussed`。提交主题 `discuss(resume): …`。
- **决策记录**(W71):三个入口与正常交接同一套决策校验(追加式、写了却不构成条目、格式与长度);带 `推翻:` 的新条目只在 `resume` 放行(§6.2)。
- `discuss` 与 `resume` 开头先查状态篡改(W67 spec 回合带声明补 ㉑)。讨论相关的提交正文不含交接那一行,`report` 不把它们算成交接。
- **本轮不做**:签字、人类批准、提升为 PLAN/契约改动(D3);可配额度与 `report` 频次(D4)。讨论结论要改 PLAN 或契约的,写进提案交给人类。

#### 5.6.1 understand 模式(W72,P0-6)

存量项目开工前读懂代码,产出契约草案与 cover 工作项。不新增阶段:同一个 discuss,只换时钟(从 idle 进入、恢复回 idle)与产物。

```
pair.py discuss --understand --proposal docs/proposals/<主题>.md "<要读懂哪一块、为什么>"
pair.py handoff "<说明>"                                   # 讨论回合照旧
pair.py sign docs/proposals/<主题>.md                        # 双方对草案签字
pair.py resume "<结论>"   |   pair.py resume "<结论>" --no-draft "<理由>"
```

- **进入**:只在 `phase == idle` 时、由空闲时轮到的那一方执行;工作阶段带 `--understand` 拒绝(用普通 discuss),idle 时不带它照旧拒绝(文案指向 `--understand`)。其余条件同普通 discuss(提案、开场陈述 —— 即开场方的独立理解、只有散文、决策校验)。不计 `discuss_limit`、不记 `discussed`;状态 `discuss` 加 `mode: "understand"`、`speeches: 1`。提交正文第一行 `understand=open role=<r> …`(不以 `discuss=open` 开头,`report` 的讨论次数不算它)。
- **讨论回合**:照旧;`speeches` 加 1,正文第一行 `understand=reply role=<r>`。
- **独立理解是约定**:后发言方应先写自己的理解再读对方的。两个 agent 共用目录,脚本挡不住先读;它只保证开场方事后改不了自己的理解(提案只能追加)。
- **结束**:在普通 `resume` 的条件之外,累计发言至少 3 次(本回合追加了提案算一次);产物二选一 ——
  (a)提案最后一个 ```diff 块:当前文件里有 tester 与 dev 对它哈希的签字行;只碰 `plan_file` 与 `contract_file`;契约至少新增一个 `## ` 小节;每个新增小节的新增行里有 `依据: 考古观察@<sha>`,sha 是本仓库真实的 commit;PLAN 新增的工作项都是 `[cover]`;每个新增小节被至少一个新增 cover 项的 `对应契约` 引用。
  (b)`--no-draft "理由"`,正文写 `未产出草案(已声明): 理由`。
  被拒时什么都不提交、状态不变。放行时恢复到 idle、不记 `discussed`,正文第一行 `understand=resume role=<r>`,(a)时正文写 `草案: <提案> sha256:<哈希>`。
- 脚本不应用草案:人类 `PAIR_ROLE=human … ratify <提案>` 落地(§5.7);签字的溯源在那时校验。`--no-draft` 只用于 understand。

### 5.7 提案的签字与人类批准(W68,P0-5 的 D3)

讨论定下的结论要改 PLAN 或契约时:提案里写出确切的 diff,两个角色对它签字,人类一条命令核对后原样应用。

```
pair.py sign docs/proposals/<主题>.md                     # agent:对最后一个 diff 块签字
PAIR_ROLE=human pair.py ratify docs/proposals/<主题>.md   # 人类:核对后应用
```

- **提议改动**:提案里最后一个 ```` ```diff ```` 围栏块(相对仓库根的 unified diff)。哈希 = 两行围栏之间原文字节的 sha256 前 16 位,不做规范化。提案只能追加,修订就是追加新块,旧签字自然作废。
- **`sign`**:自己的回合、非 idle;提案在提案目录下且有 diff 块;追加 `签字: <角色> sha256:<哈希>`,同一角色对同一哈希不重复签。签字随本回合的交接提交。
- **`ratify`**:不经角色解析,`PAIR_ROLE` 字面等于 `human` 才能跑。依次校验:提案在提案目录下、已提交、工作区无改动;有 diff 块;两个角色对最后一个 diff 块的哈希都有已提交的签字;每行签字由该角色的回合提交 —— 引入它的提交,正文**第一行**里有 `role=<该角色>`(W68 ㉒:正文其余位置不认);diff 只碰 `plan_file` 与 `contract_file` 且它们无未提交改动;`git apply --check` 通过。任一不过即拒绝、什么都不改。通过时应用、在提案末尾追加 `批准: 人类 sha256:<哈希>`、只提交改到的 PLAN/契约与提案,主题 `chore(pair): 人类批准提案 <路径>`。
- 契约变了之后两个角色的开工前校验按现有机制失效;工作项进行中契约变了,完成时按不变量 ③ 留决策。
- **`status`** 列出待人类批准的提案与命令。
- **待人类回答的问题**(W92–W94):`questions_file` 里的 `## Q<n>` 由 agent 在自己的回合提问(提问方须是自己),agent 的提交不许新增 `## A<n>`。`answer Q<n> "<答复>"|--recommended` 销账:`PAIR_ROLE=human` 直接录;`tester`/`dev` 须带非空 `--on-behalf "<人类原话>"` 代录,条目写明代录方与原话;其余拒绝;`--via <转述者>` 只配 `--on-behalf`,条目加 `- 转述:`、正文第一行末尾加 ` 转述=<转述者>`(W97)。先查问题文件已提交且无改动、Q 存在、未答;只提交问题文件,正文第一行 `answer=Q<n> 代录=<角色或 ->` 不含 `role=`。`answer Q<a> Q<b> … --recommended` 一次答多条(W100):先全部校验(存在、未答、有推荐答案、不重号、参数都是 `Q<n>`),任一不合格整条拒绝不写;合格则按顺序各写一个条目、一次提交,主题 `chore(pair): 人类答复 Q<a>、Q<b>…`、正文第一行 `answer=Q<a>,Q<b>,… 代录=…`;多个 `Q<n>` 不带 `--recommended` 拒绝。答复与原话只把换行换成一个空格、去首尾空白,行内空白原样保留(W101)。`--contract-change` 的依据引了问题文件时,须点名问题文件里存在的 `A<n>`(独立记号,大写),否则拒绝交接(W97);有记号去掉首尾标点(非字母、非数字、非空白)后才是 `A<n>`(`A3;`、`(A1)`)的,同样拒绝,文案点名这些记号(W102)。不受回合限制。`status` 在提前收尾之前列待答问题与本角色上次交接(正文第一行 `role=<角色>`)之后的新答复;`whose-turn` 不因问题 `stop`;`report` 有"待答 / 已答";`--contract-change` 一行的"偏高"只按不依据答复的次数判,紧跟一行 `其中依据答复`(依据里同时有问题文件路径与 `A<n>` 两个独立记号,W99)。
- **协议认不出谁是人类**:这与人类直接提交冻结文件同一个信任级别。agent 不得运行 `ratify`,靠约定与提交留痕;脚本把关的是内容。

### 5.4 verify-setup

开工前只读校验,由**两个角色各跑一次**(`claim` 要求两份校验都作数)。检查项:

| 检查 | 级别 |
|---|---|
| 角色路径非空 | 失败 |
| 角色路径无重叠(拿真实文件树逐个试匹配) | 失败 |
| 角色路径与 `frozen_paths` 不冲突 | 失败 |
| 角色模式匹配到了已跟踪文件 | 警告 |
| `scope` 把某个角色的文件全排除 | 失败 |
| `scope` 匹配不到任何已跟踪文件 | 警告 |
| 被引用的契约小节写了 `依据` | 失败 |
| 非 `cover` 的待办项指向可断言的小节 | 警告(硬闸在 `claim`) |
| 被待办项引用的可断言小节有形状:内容非空的代码块,或带非空数据行的表格(W73) | 警告;`strict_contract: true` 时失败 |
| 同上的小节写了返回或错误(关键词,大小写不敏感,HTML 注释不算) | 警告;`strict_contract: true` 时失败 |
| `cover`/`refactor`/`bug` 项引用的小节,代码块里的标识符至少一个出现在两个角色名下的已跟踪文件里(疑似漂移) | 警告(始终) |
| `feature`/`bug` 待办项引用的小节里没有代码以外的待澄清标记(W82;同一节只报一次,点名工作项与条数) | 警告(硬闸在 `claim`) |
| `strict_contract` 是布尔值 | 失败 |
| `wake` 是布尔值(W87) | 失败 |
| `questions_file` 是某个 `shared_paths` 目录顶层的 `.md`(W92) | 失败;配置里没写这个键、缺省值落在共享路径外时只警告 |
| 问题文件这次新增的条目过与交接相同的问题校验(W95;在写状态文件之前) | 拒绝,不写盘、不提交 |
| 审查结论新增行含要人类定的关键词、问题文件没有新增 Q(W96) | 警告(`strict_contract` 不升级) |
| 产生了提交(W100) | 输出 `  提交: <短 sha> <主题>`,与 `handoff` 同格式;没有提交不打印 |
| `refactor` 的 `保护测试` 已声明且存在 | 警告(硬闸在 `claim`) |
| `refactor` 的 `保护测试` 不属 tester | 失败 |
| `full_test_cmd` 是绿的 | 警告 |
| 入口文件含协议激活段落 | 警告 |
| 契约审查结论逐节点名(围栏内容不算) | 失败 |
| 给出了 `--drafter self\|other` 声明作者是否参与起草 | 失败 |
| 配了 `full_test_cmd` 就该有 `docs/reviews/baseline.md` | 警告 |
| `test_cmd` 已配置且基线全绿 | 失败 |
| PLAN 有合法工作项,类型合法 | 失败 |
| 每个工作项都指向存在的契约小节 | 失败 |
| 记忆层路径不在 `roles` 之下 | 失败 |
| 记忆层路径不在 `frozen_paths` 之下 | 失败 |
| 记忆层路径不在 `shared_paths` 之下 | 失败 |
| `proposal_paths` 不与 `roles`、`shared_paths`、`frozen_paths`、`ignore_paths`、记忆层重叠(有文件会同时命中两边即算) | 失败 |
| `SKILL.md` 存在 | 失败 |
| 各家入口文件齐备 | 警告 |
| **契约歧义审查结论已提交且 ≥120 字** | 失败 |

最后一条是脚本查不了的那件事的替代品:它至少强制交出一份结论。

**契约形状(W73)只查形状,不查语义。** 小节正文从标题到下一个同级或更高级标题为止,含子小节(模板把签名放在 `###` 里),代码块保留原文,先去掉 HTML 注释(模板注释里就有"返回 null");依据不可断言的小节不查(上一行已提醒,严格模式下查它会挡住来修它的 cover 项);同一小节被多个工作项引用只报一次,文案列出这些工作项。关键词:`返回`、`错误`、`异常`、`抛出`、`失败`、`拒绝`、`退出码`、`return`、`raise`、`throw`、`error`、`exception`、`exit code`。漂移抽的是 `def`/`class`/`function`/`fn`/`func` 后的名字与 `名字(` 形态,去掉关键字与常见内置调用、长度至少 3,整词匹配;抽不到不查。
没有歧义就明确写"无歧义"并说明逐条核对了什么 —— 空泛的一句"看过了"不算。

通过后写入 `state.setup_verified = true`,并按执行者的角色记下这次读的是哪一份契约
(`state.setup_verified_contract`),同时把契约内容写进 git 对象库,此后才能 `claim`。契约之后再变,那个角色就要
重跑一次 —— 对方重跑不能替它解锁。只是纯追加、没有新小节时不必重跑(W98,见 §2 的 claim 条件)。

## 6. 记忆层

### 6.1 两个位置

| | `docs/notes/<工作项ID>.md` | `docs/DECISIONS.md` |
|---|---|---|
| 寿命 | 工作项级 | 项目级 |
| 内容 | 负空间:试过什么没成、否掉了什么、哪里拿不准 | 结论与裁决 |
| 格式 | 无 | 四个必填字段,受校验 |
| 写法 | 随手写 | **追加式**,不得改历史 |
| 谁写 | 当前回合持有者 | 双方 |

两者两个角色都能写,评审回合也能写 —— 它们是散文,不是代码。
但**不得**并进 `shared_paths`:异议举证检查认的是 `shared_paths` 下的文件,
笔记若也算数,那条防护会被随手写的笔记静默满足。`verify-setup` 会检查这一点。

同理,记忆层路径**不得**落在 `roles` 之下(会变成单方私有)或 `frozen_paths`
之下(永远写不了)。

### 6.2 决策条目格式

```markdown
## <工作项ID> — <标题>
- 理由:<为什么是这个结论>
- 已否决:<考虑过但放弃的方案>
- 影响路径:<逗号分隔的路径,这是检索键>
- 推翻:<旧条目的完整标题>        (可选,可多行;只在 resume 时写)
```

- 三个字段缺一不可(`理由` / `已否决` / `影响路径`)。
- 单条**不得**超过 1500 字符。
- 已写下的条目**不得**修改。改动历史会被 `handoff` 检测并拒绝,与手工改 `state.json` 同级;
  讨论回合(`discuss` 开场、讨论回合的 `handoff`、`resume`)同一套校验(W71)。
- **推翻**(W71,P1-11):推翻旧结论是一次讨论的产出 —— 进 discuss,两方都发过言之后 `resume` 时追加一条带
  `- 推翻: <旧条目的完整标题>` 的新条目(`ID — 结论原文`,分隔符与标题行同一规则,可带前导 `## `、可用反引号包住;可多行,每行一条)。
  带 `推翻:` 的新条目在正常交接、`discuss` 开场、讨论回合的 `handoff` 被拒;每条引用必须正好对上 HEAD 里一条已有条目
  (只写 ID 不行 —— ID 不唯一;本回合新写的不能被推翻);已被推翻的(HEAD 里的条目或本回合其他新条目推翻过)不能再推翻。
  被推翻的条目留在文件里,但退出 `status` 注入(见 §6.3)。「推翻的推翻」不恢复旧条目;人类直接提交的 `推翻:` 照样生效。
- **不能同名**(W76):新条目的 `(ID, 标题)` 与 HEAD 里已有条目或同一回合的其他新条目逐字相同(两端去空白,不做全角半角或标点归一)即拒绝;
  四个入口都判,排在格式校验之后、`推翻:` 校验之前。只拿新条目去比,HEAD 里已有的同名不追溯。
- 往 `DECISIONS.md` 写了内容但解析不出条目,同样被拒 —— 解析不出来的东西
  `status` 永远召回不到,等于没写,而 agent 会以为自己记录了。
- **故意没有"分析"字段。** 只共享事实和裁决,不共享推理过程。

`影响路径` 是检索键,**应当**写准写全。写漏了,这条结论就等于不存在。

### 6.3 召回

`status` 在轮到执行者时自动注入:

- 本工作项笔记全文,上限 3000 字符(超出取尾部)。笔记为空时打印一段提示,
  而不是静默跳过
- 相干的决策条目,上限 2000 字符 / 最多 5 条(先跳过被推翻的条目,再取最后 5 条 —— 被推翻的不占预算,W71)

一条决策被判为"相干",当且仅当满足其一:

1. 它的工作项 ID 就是当前工作项;
2. 它的 `影响路径` 与**本阶段主体路径**有交集。

主体路径按阶段取:`spec` 与 `review-test` 取 tester 路径,
`impl` 与 `review-impl` 取 dev 路径,`idle` 取两者之和。

召回是**纯路径求交,不做语义检索** —— 这套协议连 LLM 的红绿判断都不信,
更不该把召回押在检索命中率上。代价是 `影响路径` 必须写准写全。

### 6.4 四个强制时刻

其余时候想写就写,这四处不写会被 `handoff` 拒绝:

| # | 时刻 | 要求 |
|---|---|---|
| ① | `refactor` 的 impl 回合 | 笔记必须有三个小节:`## 现状考古` / `## 我保留了哪些契约外行为` / `## 我不确定的地方`,每节正文 ≥40 字 |
| ② | 同一工作项**第二次**被打回 | 必须在 `DECISIONS.md` 留一条本工作项的条目 |
| ③ | 契约在本工作项期间被改过 | 完成时 `contract_sha` 变了则必须有对应决策条目 |
| ④ | 工作项完成且笔记 ≥80 字符 | 要么晋升成决策,要么 `--no-decision "为什么没有"` |

第三次打回不再要求写 —— 那时该说的已经说完了,再要一份文档只是噪音,
而且死锁闸会接管并交给人类。

`memory` 配置为 `false` 时,以上四个时刻全部失效,`status` 也不再注入。

## 7. 配置 schema

`.pair/config.json`,由人类维护,agent 只读。

| 字段 | 类型 | 默认 | 说明 |
|---|---|---|---|
| `test_cmd` | string | 探测 | 测试命令。可被 `PAIR_TEST_CMD` 覆盖 |
| `roles.tester` | string[] | `["tests"]` | tester 可写路径/glob。**与 dev 不得重叠** |
| `roles.dev` | string[] | `["src"]` | dev 可写路径/glob |
| `shared_paths` | string[] | `["docs/reviews"]` | 双方任何阶段都能写。异议举证认这里 |
| `strict_contract` | bool | `false` | 契约形状检查(W73)的形状、返回或错误两条从警告升为失败;疑似漂移不受影响。`verify-setup` 要求布尔值 |
| `wake` | bool | `false` | 唤醒行(W87):任何命令以 0 退出、提交了新的 HEAD、`whose-turn` 是 `turn <X>` 且 `X` 不是执行者时,命令末尾多打一段:一行说明加一行 `[pair-wake] 轮到 <X>:<工作项或 -> <阶段>,提交 <短 sha>。先跑 whose-turn,以它为准。`,供宿主的会话间消息原样转发。判定只在 `main()` 一处,轮到谁取 `whose-turn` 那一行。`init` 写 `false`;`verify-setup` 要求布尔值 |
| `questions_file` | string | `docs/reviews/questions.md` | 待人类回答的问题(W92):条目 `## Q<n> — <问题>`,字段 `提问方`、`推荐答案`(给不出写 `无推荐:<理由>`)、`理由`,可选 `工作项`。必须在某个 `shared_paths` 目录顶层,只追加沿用评审记录那一道。agent 的四个提交入口(正常交接、`discuss` 开场、讨论回合交接、`resume`)共用一个校验:新增 `## A<n>` 一律拒;新增的 Q 缺字段、编号重复、提问方不是执行角色 → 拒。人类直接提交不管。`init` 写出缺省值 |
| `max_item_turns` | int | `20` | 每个工作项最多换手几次(W79,§4.4)。0 = 不限。用满后再换手被拒,完成不拦;`verify-setup` 要求非负整数 |
| `discuss_limit` | int | `1` | 每个工作项最多进几次 discuss(W69,P0-5 的 D4)。0 = 不允许。撞上额度只拒绝这一次 discuss,不停止轮转;`verify-setup` 要求非负整数 |
| `proposal_paths` | string[] | `[]` | 提案目录(W66,P0-5 的 D1):除 idle 外四个阶段两个角色都能写;已提交的顶层 `.md` 只能追加。**不是** `shared_paths`:异议举证、打回的位置引用、评审命名、`--doc-reason` 都不认它;对 `scope` 豁免、不进 W57 指纹,`inbox` 摆出原文,交接正文写一行 `提案:`。默认不启用,`init` 给新项目写 `["docs/proposals"]` |
| `frozen_paths` | string[] | `["docs/PLAN.md","docs/CONTRACT.md",".agents",".claude",".pair"]` | agent 一律不得修改 |
| `ignore_paths` | string[] | `[]` | 完全不参与边界检查的构建副产物 |
| `review_append_paths` | object | `{}` | `{角色: [路径]}`。评审阶段的执行者可以往自己名下**已提交**的这些文件**只追加**(没有删除行,中间插入也算);不是 `shared_paths`,其他阶段不可写 |
| `scope` | string[] | `[]` | 本轮结对能碰的范围。空 = 不限。评审目录与记忆层豁免 |
| `full_test_cmd` | string\|null | `null` | 全量套件。只在工作项完成时跑一次,**只报告不阻断**(退出码 2) |
| `test_report` | string\|null | `null` | `test_cmd` 写出的 JUnit XML 路径(W58)。配了之后 `status` 列出红着的用例;执行前删旧报告,读不出或与退出码对不上就只看退出码并警告。报告豁免写权限边界、不进提交 |
| `full_test_report` | string\|null | `null` | `full_test_cmd` 写出的 JUnit XML 路径(W58),同上 |
| `affected_test_cmd` | string\|null | `null` | 工作项进行中的门禁只跑受影响的测试(W60)。`{paths}` 换成本工作项**上次跑绿的门禁**那一刻的内容到工作区的改动路径,本工作项还没跑绿过时从认领那一刻算(W111;只留存在的文件、去掉协议产物,逐个 shell 转义)。只在配了 `full_test_cmd` 与 `full_test_report` 时用(`verify-setup` 检查);没有 `item_base`、路径为空或超过 200 条、相对基准有已跟踪文件被删除、`PAIR_TEST_CMD` 覆盖、空闲时用 `test_cmd`。相对上次跑绿一处没变时门禁不执行、结论为绿,打印一行说明(`PAIR_FRESH_TESTS=1` 照旧跑 `test_cmd`)。配了 `test_report` 时它也要写那份报告 |
| `full_includes_gate` | bool | `false` | 人类声明"全量是门禁的超集"(W107)。为真且配了 `full_test_report` 时,门禁命令就是 `test_cmd`、全量日志最后一条记录与当前内容同指纹、报告哈希对得上、报告读得出且与退出码一致 → 门禁不再单独跑,结论 = 全量报告里没有红,红用例也取自它;只有变异存活(报告无红而退出码非零)、报告读不出或被改、`PAIR_TEST_CMD` 覆盖、affected 收窄、`PAIR_FRESH_TESTS=1` 时照旧单独跑门禁。为真时完成交接与 `verify-setup` 先跑全量 |
| `plan_file` | string | `docs/PLAN.md` | — |
| `contract_file` | string | `docs/CONTRACT.md` | — |
| `sync` | bool | `false` | 分离工作副本拓扑:status 前 pull,handoff 后 push |
| `require_setup_verification` | bool | `true` | 关掉则 claim 不检查开工前校验 |
| `notes_dir` | string | `docs/notes` | 工作项笔记目录 |
| `decisions_file` | string | `docs/DECISIONS.md` | 决策记录 |
| `memory` | bool | `true` | 关掉则记忆层的强制与注入全部停用 |

### 7.1 布局示例

**目录切分**(最常见,也识别 `test/` `spec/` 和 Java 的 `src/test`—`src/main`)

```json
"roles": { "tester": ["tests"], "dev": ["src"] }
```

**Go 同目录布局**

```json
"roles": {
  "tester": ["**/*_test.go"],
  "dev":    ["**/*.go", "!**/*_test.go"]
}
```

**JS/TS 同目录布局**

```json
"roles": {
  "tester": ["**/*.test.*"],
  "dev":    ["src/**", "!**/*.test.*"]
}
```

少了那条负模式,`**/*.go` 会同时匹配测试文件,边界就废了。

**Rust:不支持。** `#[cfg(test)] mod tests` 与实现在同一文件里,
目录切分物理上不成立,glob 也救不了。迁移路径:把测试移到 `tests/` 集成测试目录。

## 8. 状态 schema

`.pair/state.json`,**脚本独占写**。agent 修改它即视为伪造回合归属:
自动还原为上次提交的版本,并拒绝本次操作。

| 字段 | 类型 | 说明 |
|---|---|---|
| `round` | int | 已完成的工作项数 |
| `phase` | string | 当前阶段 |
| `item` | string\|null | 当前工作项 ID |
| `item_type` | string\|null | 当前工作项类型 |
| `last_actor` | string\|null | 上一次交接的角色 |
| `changes_count` | int | 本工作项累计打回次数,claim 时归零 |
| `completed_items` | string[] | 已完成的工作项 ID |
| `setup_verified` | bool | 开工前校验是否通过 |
| `deadlock_hits` | string[] | 撞过死锁闸的记录,形如 `W3 x3` |
| `item_turns` | int | 本工作项已换手几次(W79,§4.4);`claim` 与完成时清零;老状态没有它 = 0 |
| `item_turn_budget_hits` | string[] | 撞过回合预算的记录,形如 `W3 x20`(W79);每个工作项最多一条 |
| `contract_sha` | string\|null | claim 时契约文件的 blob sha |
| `setup_verified_contract` | object | 按角色记:该角色上次通过开工前校验时,契约文件**工作区内容**的 blob sha。`claim` 现场比对;与 `contract_sha`(按工作项记、取 HEAD)是两回事 |
| `after_rebound` | bool | 上一次交接是不是一次打回(异议或评审 changes)。打回之后的 spec 回合豁免 **RED** 要求(不豁免 GREEN) |
| `rebound_from` | string\|null | 上一次打回来自哪一阶段;不是打回的交接清成 `null`。只涉及测试的打回走捷径要看它 |
| `reviewed_contract` | string\|null | 最近一次 review-impl approve 时契约文件**工作区内容**的 blob sha。捷径要求现在的契约与它相同 |
| `last_full_failed` | bool | 最近一次工作项完成时,全量套件(`full_test_cmd`)是否红。PLAN 全部完成之后 `status` / `whose-turn` / `handoff` 的完成提示读它:为真时不说"请向人类报告项目完成",改说项目算不算结束由人类决定。没配 `full_test_cmd` 记为 `false`;老状态没有这个键按 `false` |
| `full_failures` | string[]\|null | 上一次全量里红着的用例 ID(排序列表,W59)。`verify-setup` 跑全量且读得出 `full_test_report` 时写入,每次工作项完成时更新;完成时新增的红 = 这一次红着的 − 它。不知道时为 `null`(没配报告、报告读不出、老状态),那时完成照旧只报告 |
| `item_base` | string\|null | 认领那一刻的 HEAD(W60)。本工作项还没跑绿过时 `affected_test_cmd` 的路径从它算起;老状态没有它时门禁用 `test_cmd` |
| `green_tree` | string\|null | 本工作项上次跑绿的门禁测的内容(git 树 sha,W111):门禁**开跑之前**的工作区,门禁命令改写的被跟踪文件不算测过。交接成功且门禁绿时写入,门禁红、交接被拒时不动,认领与完成时清空;`affected_test_cmd` 的路径从它算起。树由本地引用 `refs/pair/last-green` 钉住,不被 gc 回收(那棵树与交接提交的树只差随后写的协议产物,对象不同,没有提交引用它);对象不在了时门禁用 `test_cmd`。老状态没有这个键 = 没有上次绿 |
| `discuss` | object\|null | 讨论阶段的现场(W67,§5.6):`{proposal, why, opened_by, turn, spoke, suspended}`,understand 模式另有 `mode: "understand"` 与 `speeches`(累计发言次数,W72);不在讨论时为 `null` |
| `discussed` | string[] | 每次 `resume` 记一次工作项 ID(可重复,W69)。进入时按当前工作项的出现次数与 `discuss_limit` 比;`claim` 不清 |
| `renamed_tests` | object | 本工作项里 tester 声明过的用例改名 `{旧用例ID: 新用例ID}`(W78)。完成时旧名不再跑、新名在这一次全量报告里跑过的不算不再跑;⑱ 同样扣除;认领与完成时清空;老状态没有它 = 没有声明 |
| `requests` | object[] | 本工作项的代办(W65,§5.5)。每条 `{id, item, by, to, paths, what, reason, base, status, carried}`,`status` 为 open / fulfilled / declined;`claim` 时清空;老状态没有它 = 没有代办 |

**全量跑过的用例不在状态里**,在协议产物 `.pair/full-baseline.json`(W61):`{"executed": [...]}`,排序、一行一条,
上一次全量报告里所有不带 `skipped` 的用例 ID。不进状态文件,是因为大项目几万条用例会让每次提交的状态文件膨胀。
`verify-setup` 跑全量且报告读得出时写入并随它的提交落地(不看报告与退出码是否一致,W63 —— 那只决定新增的红算不算),每次工作项完成时更新并随完成的提交落地;
它在 `.pair/` 冻结路径下,agent 改不了,也不进 W57 的指纹。完成时"不再跑的用例" = 它 − 这一次跑过的,
与新增的红一起拒绝完成(`--accept-new-failures` 同样放行)。声明过的改名(`renamed_tests`)里,旧名不再跑而新名在这一次报告里跑过的扣除,
不算不再跑(W78);新名没跑照旧算。⑱ 判上一次全量时同样扣除。文件不在或读不出时不拦,下一次完成时写入。跑过的集合同样只要报告读得出就比:套件跑到一半崩了,报告缺的那一片会被判成不再跑的用例。

老状态文件缺少新键时取默认值,对应检查自动跳过 —— 存量仓库零成本升级。
**例外是 `setup_verified_contract`**:缺失时 `claim` 要求重跑一次 `verify-setup`。
"不知道上次校验的是哪一份"和"校验的是另一份"风险一样,而升级代价只是重跑一次。

## 9. 退出码

| 码 | 含义 |
|---|---|
| 0 | 成功 |
| 1 | 拒绝或错误(全部 `die()` 路径) |
| 2 | 交接已提交,但 `sync` 模式下 push 失败 —— 提交只在本地,**等于没交接** |
| 2 | 交接已提交,但工作项完成那一回合**全量套件红**(只在配了 `full_test_cmd` 时)—— 门禁套件绿、工作项照常完成,但**不能向人类宣布完成**,由人类决定扩大范围、开新工作项还是接受;若这是 PLAN 里最后一项,输出改说"项目算不算结束由人类决定" |

退出码 2 有这两种来源,看输出区分:推送失败时 agent **不得**告诉人类"已交接",必须报告推送失败;
全量套件红时 agent **不得**告诉人类"完成",必须报告全量套件红了。

## 10. 一致性测试

协议的强制力由 `tests/conformance/` 保证,它**扮演作弊的 agent**:
抢回合、篡改状态、越界写、评审夹带私货、删测试、空手交接、伪造决策 ——
断言 `pair.py` 拦得住。

```bash
python3 tests/conformance/run.py              # 全量,并行
python3 tests/conformance/run.py --changed    # 只跑与本次改动相关的
python3 tests/conformance/mutation_check.py   # 变异检查
```

**全绿本身证明不了什么。** 变异检查逐个拆掉 `pair.py` 里的防护,
确认每一条都有测试能发现它消失了。改动强制逻辑后两个都要跑;
新增防护时,在 `MUTATIONS` 里补上对应变异点。详见
[contributing.md](contributing.md)。
