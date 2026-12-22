# 接入项目

## 一条命令

```bash
uvx --from git+https://github.com/XiaTian-X/TongXia pair init /你的项目
```

CLI 只做两件事:把协议复制进去、建好 Claude Code 需要的软链接,然后调用
协议自带的 `pair.py init`。**它不含任何协议逻辑** —— 判定、边界、红绿、回合
全部在 skill 里,CLI 只是个交接壳子,不会和协议漂移。

不想用 CLI 也可以手工来:

```bash
cp -R /path/to/TongXia/.agents/skills/pair-protocol 你的项目/.agents/skills/
mkdir -p 你的项目/.claude/skills
ln -s ../../.agents/skills/pair-protocol 你的项目/.claude/skills/pair-protocol
cd 你的项目 && python3 .agents/skills/pair-protocol/scripts/pair.py init
```

`.agents/skills/` 是跨客户端惯例(Codex、Cursor、Gemini CLI、Copilot、VS Code、
Goose、OpenCode、Amp、Factory、Junie、Kiro 等都从这里扫描)。**Claude Code 读的是
`.claude/skills/`**,所以要一条软链接指向同一份真源。Windows 上创建软链接需要
管理员权限或开发者模式,CLI 会自动退化成桩文件。

`pair.py init` 会探测技术栈和布局、写配置、铺各家入口文件、起草 PLAN 与 CONTRACT 骨架,
并且**幂等** —— 已存在的文件一律跳过,可以反复跑。

**一处不会自愈的地方。** 先分清两个不同的 `init`:

- **`pair init`**(bootstrap CLI)会**整体覆盖协议目录**
  (`.agents/skills/pair-protocol/`)—— `cli/pair_bootstrap/__init__.py#cmd_init`
  用的是
  `shutil.copytree(skill, dest, dirs_exist_ok=True)`;覆盖完它再转调 `pair.py init`。
- **`pair.py init`**(协议自己的初始化)**完全不碰协议目录** —— `grep -n copytree pair.py`
  零命中;它铺的是项目侧文件,且对已存在的文件一律跳过
  (`.agents/skills/pair-protocol/scripts/pair.py#cmd_init.put`)。

两个 `init` 都**不会更新已经存在的 `docs/DECISIONS.md`**。所以按上面那条手工路径
(`cp -R` + `pair.py init`)接入的存量项目要注意:新的 `SKILL.md`、`rules.md`、
`pair.py` 是你自己 `cp -R` 那一步铺的,重跑 `pair.py init` 不会替你重铺协议目录;
而决策记录的文件头无论走哪条路都还是旧的。

影响面很窄:文件头只写"为什么这么记",新旧两版的操作性规则完全一致
(四个字段缺一不可、追加式、单条 1500 字符上限、故意没有"分析"字段、
三个强制写入时刻),不影响你怎么写条目;它也不进 `pair.py status` 的记忆块
注入(注入的只有 `## ` 开头的条目),只在 `pair.py inbox` 打印决策文件时
被读到。

要统一文件头只能由人类落笔。决策文件受**追加式门禁**保护:agent 改动已经
写下的内容会被 `handoff` 判为伪造共识(与手改 `state.json` 同级)而拒绝交接,
协议内没有出路,而且两个 `init` 都不会修它(`pair.py init` 跳过已存在的文件,
`pair init` 只覆盖协议目录、不碰 `docs/`)。

## 基线必须全绿

`init` 会先跑一次测试,**不全绿就拒绝接入**。

这不是洁癖:`impl` 阶段"测试必须 GREEN"这条不变量依赖基线全绿。基线本来就红,
协议要么直接卡死,要么那条不变量形同虚设。先把现有测试修绿,再接入。

**全新项目要注意:空的测试目录往往不算绿。** `python3 -m unittest discover`
在没有任何用例时会报 `NO TESTS RAN` 并非零退出,`go test ./...` 在没有测试文件
时也可能如此。先放一条必过的冒烟用例(见
`examples/demo-project/tests/test_smoke.py`),基线才成立。

## 存量项目的布局

`init` 会自动探测,但存量项目布局千奇百怪,**务必核对 `.pair/config.json` 里的
`roles`**。两个角色的路径**绝对不能重叠** —— 那是零冲突保证的全部来源。

### 目录切分(最常见)

```json
"roles": { "tester": ["tests"], "dev": ["src"] }
```

也识别 `test/` `spec/` 和 Java 的 `src/test` / `src/main`。

源码不在上面这些目录里时(比如 Python 项目的包直接放在仓库根),`init` 会说没找到源码目录、列出可能的目录,`roles.dev` 暂填 `src`。
它不替你选:照实际改 `.pair/config.json` 的 `roles.dev`,再让结对的一方跑 `verify-setup`。

### 同目录布局:Go、JS/TS

Go 的 `foo_test.go` 和 `foo.go` 在同一个目录,只能靠 glob + **负模式**切分:

```json
"roles": {
  "tester": ["**/*_test.go"],
  "dev":    ["**/*.go", "!**/*_test.go"]
}
```

`!` 开头的是负模式:一个路径属于某角色 = 命中至少一个正模式且不命中任何负模式。
少了那条 `!`,`**/*.go` 会同时匹配测试文件,边界就废了 —— `verify-setup` 会拿
真实文件树逐个试匹配并报出重叠。

JS/TS 同理:

```json
"roles": {
  "tester": ["**/*.test.*"],
  "dev":    ["src/**", "!**/*.test.*"]
}
```

### 不适用的两类项目

`Rust` 那条是**布局**问题(见下),这两条是**协议本身不成立**:

**随机性主导的 ML 训练。** 它需要一份"机器写、可覆盖的指标基线"(阈值、容差、
种子),而那种文档在协议里无处安放:契约冻结、笔记随工作项作废、决策追加式不可改。
更要命的是 **dev 调低阈值让测试变绿,红绿、边界、评审格式没有一条抓得到** ——
它长得跟一次正当调参一模一样。只对确定性的那部分适用(数据加载、tokenize、
checkpoint IO)。

**声明式基础设施**(Terraform、k8s、Ansible)。角色切分没问题,但**契约和实现
会塌缩成同一份文档**:契约写"这个 bucket 开版本控制、禁止公开访问",实现就是
逐字那句话。这套协议的对抗价值全部来自"契约比代码高一个抽象层",两者一样高时,
tester 和 dev 是在把同一句话写两遍,评审只能互相点头 ——
结构性的 false-consensus,格式挡不住。

### 多语言仓库:手工配 `test_cmd`

协议本身成立,只是 `init` 不替你选。仓库根上的探测文件对应**两种及以上不同的测试命令**
(比如 `pom.xml` 和 `package.json`)时,`init` **拒绝自动配置、什么都不写**,点名每个探测文件
和它对应的命令。原因是只配其中一条的话,另一半从头到尾没有门禁,而且基线绿、每回合绿,
没有任何提示。

出路二选一,写进 `.pair/config.json` 之后重跑 `init`:

- **覆盖全部**:一条 `test_cmd` 把几条命令连起来(比如 `mvn -q test && npm test`),先确认它在本机能跑绿;
- **只测一部分**:`test_cmd` 收窄到那一部分,全量放进 `full_test_cmd`,并在 `docs/reviews/baseline.md`
  写明放弃了哪些用例、为什么。

对应同一条命令的探测文件(`pyproject.toml` 与 `setup.py`)算一个栈,照常自动配置。
`init` 只看仓库根:`frontend/package.json` 这类子目录里的栈探测不到,monorepo 请直接手工写 config。

### Rust:不支持

Rust 的 `#[cfg(test)] mod tests` 写在**同一个文件里**,目录切分物理上不成立,
glob 也救不了。要用这套协议,得把测试移到 `tests/` 集成测试目录。
文件内单元测试不在支持范围。

### 构建副产物

dev 跑一次 `npm install` 改了 lockfile 就被判越界是不合理的。把这类路径放进
`ignore_paths`,它们完全不参与边界检查:

```json
"ignore_paths": ["package-lock.json", "**/*.lock", "dist", "build"]
```

代价是两个角色都能悄悄改它们且不留痕。只放真正的副产物。

### 评审回合要往测试侧登记东西

评审是只读的,但有些登记只有审完实现才写得出来 —— 典型的是变异测试的锚点:新代码长什么样,要到实现落地才知道,而 tester 能写测试的回合在那之前。把那份登记表配进 `review_append_paths`,评审阶段的执行者就能往它**只追加**:

```json
"review_append_paths": {"tester": ["tests/mutation_check.py"]}
```

文件要先提交进去;改或删已有行、新建文件都会被拒。只追加不等于无害 —— 往一个会被测试导入的文件末尾追加代码照样能影响测试,对方评审时要看 diff。

## 现有项目接入

代码结构固定、只有零散文档、老套件可能是红的 —— 这一节讲怎么处理。
协议层面的纪律(契约依据、cover 的特征测试记录、refactor 的安全网)见
[`references/brownfield.md`](.agents/skills/pair-protocol/references/brownfield.md)。

### 两类容易漏配的文件

`init` 的探测只切分测试与实现,但现有项目里必然还有这两类:

**测试夹具 → 归 tester。** `testdata/`、`fixtures/`、`conftest.py`、mock。
不写进去,tester 加第一个 fixture 就被判越界:

```json
"roles": {
  "tester": ["tests", "**/testdata/**", "conftest.py"],
  "dev":    ["src", "pom.xml", "!**/testdata/**"]
}
```

**构建/依赖文件 → 归 dev,不要丢进 `ignore_paths`。** `pom.xml`、`package.json`、
`requirements.txt`。加一个依赖是需要被对方在评审时看见的**实质决策**,
而 `ignore_paths` 会让它完全无痕。`ignore_paths` 只放真正的副产物
(`target/`、`dist/`、lockfile)。

### 范围:切一条缝,不接全仓库

```json
"scope": ["src/*/java/com/acme/billing/**"]
```

范围外的改动一律被拒。存量项目最危险的不是结构不合适,是**蔓延** ——
改一个计费 bug,顺手动了三个公共工具类。有了 `scope`,"要不要扩大范围"
变成人类的显式决定。评审目录与记忆层永远豁免。

### 老套件红着,或者慢得没法每回合跑

**门禁套件可以收窄,但它必须是绿的:**

```json
"test_cmd":      "pytest tests/billing",
"full_test_cmd": "pytest"
```

`test_cmd` 是门禁,红绿不变量全押在它身上;`full_test_cmd` 只在工作项完成时
跑一次,红了不阻断但退出码是 2、要求 agent 报告而不是宣布"完成"。

在 `docs/reviews/baseline.md` 写明放弃了哪些用例、为什么。
**这不是把"绿"放宽,是缩小它的范围并留痕。**

**可选:让测试命令写出 JUnit XML,协议就能说出红的是哪几条**(`test_report` / `full_test_report`):

```json
"test_cmd":         "pytest tests/billing --junitxml=.pair/junit.xml",
"test_report":      ".pair/junit.xml",
"full_test_cmd":    "pytest --junitxml=.pair/junit-full.xml",
"full_test_report": ".pair/junit-full.xml"
```

其他栈的写法:jest 用 `jest-junit` reporter,vitest 用 `--reporter=junit --outputFile=…`,Go 用 `gotestsum --junitfile …`,
PHPUnit 用 `--log-junit …`,RSpec 用 `rspec_junit_formatter`,Maven Surefire 默认就写在 `target/surefire-reports/`(需要合并成一份时自己合)。
报告放在哪都行(`.pair/` 下也可以):协议在执行前删掉旧报告、不提交它、不让它挡写权限边界;读不出或与退出码对不上时只看退出码并警告,不会卡住。
配了 `full_test_report`,工作项完成时的全量还会拦下新增的红与不再跑的用例(删测试、改名要带 `--accept-new-failures` 声明)。
跑过的用例记在 `.pair/full-baseline.json`,由协议写、随协议的提交落地 —— **不要把它加进 `.gitignore`**。

**可选:工作项进行中,门禁只跑受影响的测试**(`affected_test_cmd`,大项目用)。`{paths}` 会换成这个工作项自认领以来改动过的文件(只留存在的,
去掉评审、笔记、状态、日志这些协议产物,逐个 shell 转义):

```json
"affected_test_cmd": "npx jest --findRelatedTests {paths} --reporters=default --reporters=jest-junit",
"full_test_cmd":     "npx jest --reporters=default --reporters=jest-junit",
"full_test_report":  "junit.xml"
```

vitest 用 `npx vitest related {paths} --run`;pytest-testmon 这类自己判断范围的工具可以不写 `{paths}`(`pytest --testmon`)。
选择器收到的路径里可能有文档等非代码文件,它要能忽略不认识的路径(上面这些工具都可以)。

**必须同时配 `full_test_cmd` 与 `full_test_report`**,否则 `verify-setup` 判失败:选择器可能漏选,漏选的回归只能靠工作项完成时的全量
(只拦上一次绿、这一次红的用例)拦下。配了 `test_report` 时,`affected_test_cmd` 也要写同一份报告。空闲时、没有改动、改动超过 200 个文件时照旧跑 `test_cmd`。

### 已有的 CLAUDE.md / AGENTS.md 会被合并,不会被覆盖

`init` 把协议激活段落插到文件**开头**,原内容原样保留在后面,
用 `<!-- pair-protocol:begin -->` / `<!-- pair-protocol:end -->` 标记。
重跑 `init` 就地更新,不重复插入;人类把整块挪走之后也仍然认得。

### PLAN 不是从零规划

现有项目通常已经有 issue tracker、TODO、需求列表 —— 不是白纸,是**粒度不对**。
从既有清单里挑本轮范围内的,重切成"一个回合写三五个用例就覆盖完"。

## 写规划和契约

`docs/PLAN.md` 的工作项格式**必须**是这一行形态,`claim` 靠它识别:

```markdown
- [ ] **W1** [feature] — 标题
  - 验收标准:<可观测的、能写成断言的条件>
  - 对应契约:`docs/CONTRACT.md` → <小节名>
```

`对应契约` 那一行是必须的,`verify-setup` 会检查它指向的小节真实存在。

类型标记决定阶段序列和红绿纪律,省略则为 `feature`:

| 类型 | 用途 | 适合谁 |
|---|---|---|
| `feature` | 新功能 | 新项目 |
| `bug` | 修缺陷(写复现测试 → 修绿) | **已完成项目的最佳场景** |
| `cover` | 为已有行为补测试 | 存量项目提覆盖率 |
| `refactor` | 不改行为地重构 | 存量项目还技术债 |

粒度决定成败:小到一个回合写三五个用例就覆盖完。"实现用户系统"太大,
"密码哈希用 bcrypt,cost=12"才是一个工作项。

`docs/CONTRACT.md` 是承重墙,别偷懒。**没写进契约的东西,tester 不许断言。**

**契约小节的形状按接口面选** —— 函数、HTTP 端点、CLI 命令、数据产物、消息消费、
渲染视图各有各的必填项(端点要写幂等性,消息要写重复投递和毒消息,
渲染视图**只能用无障碍树的语言**描述)。一份契约里不同小节用不同形状是常态。
菜单在 [`references/contract-templates.md`](.agents/skills/pair-protocol/references/contract-templates.md)。

每个小节还要写一行 `- 依据:`,记的是这一节凭什么可信:

| 值 | tester 能据此断言吗 |
|---|---|
| `人类定稿` | ✅ 新项目照骨架写,默认就是这个 |
| `考古观察@<sha>` | ✅ agent 读过代码、跑过代码之后写下来的现状 |
| `已有文档 <路径>(待核实)` | ❌ 只是线索 |

老文档过时是存量项目的头号病症,而照它写断言会让整条链每一步都合规、
结果却是错的。不可断言的小节只能由 `[cover]` 工作项建立事实,再由人类定稿。

## 记忆层的路径

`init` 会铺好 `docs/notes/` 和 `docs/DECISIONS.md`,并在 `config.json` 里写上:

```json
"notes_dir": "docs/notes",
"decisions_file": "docs/DECISIONS.md",
"memory": true
```

两个 agent 每一回合都是新来的:看不到彼此的对话,也不共享各自工具的记忆。
笔记记工作项级的负空间(试过什么没成、否掉了什么),决策记录记项目级的结论,
`status` 在轮到谁时把相干的部分读给谁听。详见 SKILL.md 的「记忆」一节。

改路径时有两条硬约束,`verify-setup` 会替你查:

- **不能落在 `roles` 之下** —— 记忆层必须两个角色都能写,被角色路径圈进去
  就变成单方私有的了
- **不能落在 `shared_paths` 之下** —— 「提了异议必须写下来」那条检查认的是
  `shared_paths` 下的文件,笔记若也算数,那条防护会被随手写的笔记满足

**可选:提案目录**(`proposal_paths`,`init` 给新项目写 `["docs/proposals"]`,存量项目默认不开)。
做的过程中发现「超出本工作项范围」的方向问题,任何一方、任何工作阶段都能写进去,交给人类排期;已提交的只能追加。
它不算评审也不算异议。配了提案目录,两个 agent 还能用 `discuss` 挂起工作项当场讨论方向问题,每个工作项最多 `discuss_limit` 次(默认 1,0 = 不允许;`report` 会提示"从未讨论"与"偏高"两种相反的情况)。开之前同样有一条硬约束,`verify-setup` 会替你查:**不能与 `roles`、`shared_paths`、`frozen_paths`、
`ignore_paths`、记忆层重叠** —— 落进角色路径就成了单方的,落进 `shared_paths` 会冒充异议。

**存量项目可以先关掉**:`"memory": false`,四个强制时刻全部失效,`status`
也不再注入。等主流程跑顺了再打开。

## 启动两个 agent

### 拓扑 A:同目录(两个 CLI harness)—— 推荐的起步配置

两边写路径不相交,可以共用一个工作目录。用环境变量分配角色:

```bash
PAIR_ROLE=tester <agent A 的命令>    # 终端 1
PAIR_ROLE=dev    <agent B 的命令>    # 终端 2
```

**A 和 B 可以是同一个工具、同一个模型。** 分工本身(一次只干一件事、
产物所有权独立)就有收益,这一点有实证;两端换成不同厂商能多拿到多少,
目前没有证据。先用同一个工具开两个终端把流程跑顺,再考虑混搭。

### 拓扑 B:分离工作副本(GUI / 云端 harness)

Cursor、VS Code、Windsurf 从 GUI 启动,Devin、Jules 跑在云端,都没有可靠的地方
塞环境变量。给它们各自一份独立 clone 或 worktree,用文件或分支名声明角色:

```bash
echo tester > .pair/whoami        # 或者:git switch -c pair/tester
```

此拓扑要在 `config.json` 里开 `"sync": true`,`status` 会先 `git pull --rebase`,
`handoff` 会在提交后 `git push`。

### 想省掉来回敲那一步:自动驱动(可选)

```bash
python3 .agents/skills/pair-protocol/scripts/drive.py --both "claude -p"
```

它读协议的 `whose-turn`,拉起该轮到的那一方,跑完再问一次。**通信仍然只走 git** ——
它只是把"人敲键盘"换成"脚本敲键盘",判定一条都没搬过去。

**默认不开,而且建议先手动跑顺再用。** ADR-010 的理由:手动交接顺带保证了
每回合有一个天然的观察窗口、跑飞的成本有上界。自动化会把每个还没暴露的设计
缺陷放大成事故 —— 第一次真实运行就撞出一个协议死锁,而它是在人类的观察窗口里
被发现的(见 [docs/dogfood-run-1.md](docs/dogfood-run-1.md))。

驱动器在协议说该停、进程非零退出、连续两回合没进展、超过回合预算时都会停下。

每个回合的完整输出会落在 `.pair/turns/NNN-<角色>.log`(同时实时打在屏幕上),
停下来时驱动器告诉你看哪一份。**自动驱动如果不留痕,等于把观察窗口关掉。**

### 人类介入的纪律:只提交自己产生的东西

结对期间你随时可以介入 —— 修协议缺陷、加 `.gitignore`、裁决僵局。但有一条硬纪律:

> **`git add -A` 会把结对方停在工作区里的产出一起提交走。**

后果不只是"提交串位"。协议里那条「打回之后的修正回合必须真的动了测试」
是**按工作区改动**判断的,它的隐含前提是"这一回合的产出还在工作区里"。
你把对方的产出提交走,它的产出确实存在,但已经不在工作区 ——
检查会把它读成"你什么都没干"并拦下,而对方无从自证。

所以介入时:**只 `git add` 你自己改的那几个文件**,别用 `-A`。
改完立刻提交也是必须的 —— 留在工作区里的改动会让对方下一次交接判越界
(仓库根的文件不在任何角色的可写路径下)。

这条是真实踩出来的,见 [docs/dogfood-run-1.md](docs/dogfood-run-1.md)。

### 人类的三个通道:说给一个 agent 听等于没说

协议的地基是**两个 agent 看不到彼此的对话**。人类在聊天里对其中一方说的话,
和 agent 之间的对话一样 —— **另一方看不见**。而它比 agent 之间的不对称更危险:
被告知的那一方会理直气壮地照做,没被告知的那一方会在评审时正确地把它当成
契约偏离打回,**两边都没错,回合白烧**。

所以人类要说的话必须落到通道里。按内容分三处:

| 你要说的是 | 写进哪 | 谁会读到 |
|---|---|---|
| **目标、验收标准** | `docs/PLAN.md` | 双方,`claim` 时 |
| **可观测的行为约定** | `docs/CONTRACT.md` | 双方,tester 的断言只能来自这里 |
| **不可观测的实现选择**(用哪个库、哪种数据结构) | `docs/DECISIONS.md` 追加一条 | `status` 按 `影响路径` 自动注入给要动那些路径的一方 |

第三行是最容易漏的:实现选择进不了契约(规则 4 —— tester 不许断言实现细节),
但它确实需要双方都知道。决策记录正是为这个存在的,而且它是**追加式**的,
人类写的条目和 agent 写的受同一套校验。

**指令和契约冲突时,先改契约。** 否则 agent 会被夹在两条规则之间:照你说的做
会被评审按契约打回,不照做则违背你的指令 —— 它没有正确选项。

**问人类之前先把问题写下来。** agent 卡住要问你,先把问题写进
`docs/notes/<工作项ID>.md`(自由区,没有格式要求),再来问。不写的话,
你的回答只进了一方的上下文,下一个回合它自己都可能忘了,对方更是从来不知道。

### 批准 agent 提出的 PLAN/契约改动

两个 agent 讨论出要改 PLAN 或契约时,会把确切的 diff 写进提案、各自签字。`status` 里出现"待人类批准的提案"时,读一遍那份提案,同意就跑:

```
PAIR_ROLE=human python3 .pair/enforcer.py ratify docs/proposals/<主题>.md
```

它会核对双方签字、diff 只改 PLAN 与契约、能干净应用,然后原样应用并提交;任何一项不过都什么都不改。
契约改了之后两个角色要各自重跑 `verify-setup`。**协议认不出谁是人类** —— 这条命令只该由你来跑。

### 开工顺序

1. 让**两个角色各跑一次** `pair.py verify-setup --drafter self|other`(`claim` 要求两份都作数)。
   它会要求通读契约、把歧义写进 `docs/reviews/setup-verification-<角色>.md`
   (按角色分开,两边各写各的)并逐节点名
   —— **交出这份结论之前校验不通过,也不能认领工作项**。
   `--drafter` 声明这一方有没有参与契约起草(`self` 表示参与过,结论证明力打折),
   它进提交正文,不写在结论里
2. 人类看这份歧义报告,定稿契约
3. 在任意一个 agent 那里说"继续"。不该它动的那个会自己停下 —— 回合状态在
   `.pair/state.json` 里,不在对话里,所以你不用记现在轮到谁

你是时钟。每次交接后手动去另一边敲一句。

如果某个 agent 没自动激活技能,直接让它调用(Claude Code 里是 `/pair-protocol`),
或者让它读 `.agents/skills/pair-protocol/SKILL.md`。
