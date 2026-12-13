<div align="center">

<img src="https://raw.githubusercontent.com/XiaTian-X/xia-logo/68cef3f5ecb9789096b37f6aa6295c9aea0de72e/tongxia/releases/r1/layouts/primary.svg" alt="同夏 TóngXià" width="360">

# 同夏 TóngXià

这套结对编程协议让两个 AI Agent 分别写测试和实现，轮流交接、互相评审，共同完成 `docs/PLAN.md` 里的工作项。

[![tests](https://github.com/XiaTian-X/TongXia/actions/workflows/tests.yml/badge.svg)](https://github.com/XiaTian-X/TongXia/actions/workflows/tests.yml)
[![mutation](https://github.com/XiaTian-X/TongXia/actions/workflows/mutation.yml/badge.svg)](https://github.com/XiaTian-X/TongXia/actions/workflows/mutation.yml)
![python](https://img.shields.io/badge/python-%E2%89%A5%203.9-3776AB?logo=python&logoColor=white)
![协议运行依赖](https://img.shields.io/badge/协议运行依赖-仅标准库-2ea44f)

[快速开始](#快速开始) · [工作方式](#工作方式) · [为什么是这个设计](#为什么是这个设计) · [适用范围](#适用范围) · [命令](#命令)<br>
[文档](#文档) · [仓库结构](#仓库结构) · [开发](#开发) · [已知边界](#已知边界) · [许可与署名](#许可与署名)

</div>

---

你可以用 Claude Code、Codex、Cursor、Gemini CLI、Copilot、Goose 或 OpenCode 等工具，
也可以用同一款工具开两个会话。同夏以 [Agent Skill](https://agentskills.io) 形式分发，
由 `pair.py` 检查回合归属、写入路径、测试结果和评审证据。
所有工作项勾选且门禁测试通过后，若另配的全量测试仍有失败，协议会报告结果，交由你决定如何处理。

## 快速开始

### 1. 在目标仓库安装

准备好 Git、Python 3.9 或更高版本（命令为 `python3`）和 [uv（提供 `uvx`）](https://docs.astral.sh/uv/getting-started/installation/)。
目标项目须是可写的 Git 仓库，能正常提交，并且[基线测试全部通过](INSTALL.md#基线必须全绿)。
两个 Agent 都需要能执行 shell 命令。

**先检查目标目录，备份已有修改。** `pair init` 会先把 Skill 复制到目标仓库的
`.agents/skills/pair-protocol/`，覆盖同名文件。即使随后基线检查失败，这些文件也已写入。
检查通过后，初始化程序会在 `AGENTS.md` 等入口中插入或更新协议区块，保留区块外的内容。

在目标仓库根目录按测试环境选择一种安装方式。若测试依赖项目虚拟环境中的多个包，
可先激活该环境，再按[手动安装步骤](INSTALL.md#一条命令)接入。

使用 `python3 -m pytest` 的项目需要在 `uvx` 隔离环境中提供 `pytest`。

```bash
uvx --with pytest --from git+https://github.com/XiaTian-X/TongXia pair init .
```

若测试命令已能在 `uvx` 环境中直接运行，使用通用安装命令。

```bash
uvx --from git+https://github.com/XiaTian-X/TongXia pair init .
```

如果安装失败后只调整了测试环境，重试时在命令前加 `PAIR_FRESH_TESTS=1`，让协议重新运行基线测试。
看到「初始化完成」后，检查 `.pair/config.json` 中的测试命令和[角色可写路径](INSTALL.md#存量项目的布局)。

### 2. 写好规划和契约

首次初始化会生成 `docs/PLAN.md` 和 `docs/CONTRACT.md` 骨架。由项目维护者填写工作项、
验收标准和对应的契约小节，再检查并提交接入文件与这两份文档。[规划和契约的写法](INSTALL.md#写规划和契约)

### 3. 启动两个角色并校验

在两个终端中分别进入同一目标仓库的根目录，激活能运行项目测试的环境，再各执行一行。
这里以 `codex` 为例，可换成你使用的 Agent 启动命令。

```bash
PAIR_ROLE=tester codex  # 终端 1
PAIR_ROLE=dev codex     # 终端 2
```

依次向两个会话发送下面的开工指令，让每个角色独立审查契约。

> 请通读契约，逐一列出规划引用的契约小节，写明核对结果和歧义。将至少 120 字的审查结论写入
> `docs/reviews/setup-verification-<角色>.md`，用你的角色名 `tester` 或 `dev` 替换 `<角色>`。
>
> 如果你未参与起草契约，运行 `python3 .agents/skills/pair-protocol/scripts/pair.py verify-setup --drafter other`。
> 参与过起草则改用 `--drafter self`。

校验通过时，协议会提交该角色的审查结论和校验状态。你处理完歧义后，若契约有改动，两个角色都要重新校验。
看到「现在可以认领工作项了」后，告诉 `tester`「继续，认领第一个工作项」。[开工顺序](INSTALL.md#开工顺序) · [校验要求](docs/command-reference.md#5-verify-setup)

使用 GUI 或云端 Agent 时，参见[其他启动方式](INSTALL.md#启动两个-agent)。

## 工作方式

下图展示 `feature` 和 `bug` 工作项一次评审通过时的常规路径。

```text
claim ─► spec ────────────► impl ─────────────► review-impl ───────► review-test ───► 下一项
         tester 写失败测试    dev 实现至绿        tester 审实现          dev 审测试
         (首次交接 RED)      (实现交接 GREEN)    (给出评审裁决)      (给出评审裁决)
```

| 角色 | 默认负责的代码路径 | 职责 |
|---|---|---|
| `tester` | `tests/` | 把 PLAN 里的工作项翻译成**会失败**的测试 |
| `dev` | `src/` | 让失败的测试变绿 |

实际路径由 `.pair/config.json` 的 `roles` 指定，支持 glob 和以 `!` 开头的排除模式。
每回合先运行 `pair.py status`，结束时用 `pair.py handoff` 交接。
路径越界、测试结果不符合当前阶段要求或评审缺少证据时，交接会被拒绝。
补测试和重构的起始阶段见[适用范围](#适用范围)，打回与异议的具体路径见[类型与流程](docs/protocol-spec.md#32-类型与流程)。

## 为什么是这个设计

下面每一条都是手段,服务同一个目的:**让两个 agent 各自尽力,产出的东西
合起来是真的把 PLAN 做完了**,而不是看起来做完了。

**测试结果决定能否交接。** 新功能和缺陷修复的首次 `spec` 要交出失败用例，
`impl` 交付实现时要让测试通过。`handoff` 会按工作项类型、阶段和裁决检查测试结果。

**两个角色各自负责一组文件。** 开工校验检查两组路径是否重叠，交接时再检查实际改动。
这样，两个角色可以共用一个工作目录，在同一份代码上轮流工作。

**对抗性是结构性的,但它服务的是交付。** tester 的工作定义就是写出 dev
过不了的用例——这比"请评审一下"有效得多。评审的目的是保障交付质量:
既要真挑出问题,也不为了显得"没在互相点头"而制造无谓的打回——
后者会消耗掉该工作项三次打回额度里的一次(额度用尽即撞死锁闸、停轮转交
人类)、浪费至少两个回合、把交付往后拖。

**协议是可执行的,不是散文。** 不同模型对同一段 prose rules 的遵守程度差别很大。
把规则编码进 `pair.py`,才能保证"任意两个 harness"都受同样的约束。

**git 是唯一的事实来源,消息只用来唤醒。** 两个 agent 看不到对方的对话,上下文靠仓库重新推导——这恰好是
agent 擅长的,也比传递对话记录省得多。`pair.py inbox` 就是收件箱。
有些宿主能让两个会话互发消息,协议拦不住,所以入口文件写明:消息只用来说"轮到你了",
讨论走 `discuss`,请对方动手走 `request`。私聊不进 git,还会让两份产出趋同。

**记忆放在仓库里,不放在 agent 里。** 各家 agent 的私有记忆格式、召回机制都不一样,
统一不了,也不该去统一——你能统一"写什么",统一不了"什么时候被读出来"。
所以项目知识沉在 `docs/notes/`(工作项级的负空间:试过什么没成、否掉了什么)和
`docs/DECISIONS.md`(项目级结论,追加式),由 `status` 在每回合开头按路径相关性
注入。**存了没人读等于没存**,而 `status` 是协议里唯一强制、每个 harness 都会跑
的时刻——这是"仓库即记忆"能成立的地方。

## 适用范围

| 场景 | 工作项类型 | 契合度 |
|---|---|---|
| 新项目做功能 | `feature` | ✅ |
| **已完成项目修 bug** | `bug` | ✅ **最佳场景** —— 写复现测试 → 修绿,天然就是 TDD |
| 存量项目提覆盖率 | `cover` | ✅ 补测试后由 dev 评审，测试全程保持通过 |
| 存量项目还技术债 | `refactor` | ✅ 从实现开始，由 tester 评审行为是否改变。dev 提出异议时可转入 `spec` |

**两个角色可以用同一款工具和同一个模型。** 在 Aider 的编程基准中，Claude 3.5 Sonnet
单独编辑时的通过率为 77.4%，由同一模型分别负责设计和编辑时为 80.5%。[Aider 实验结果](https://aider.chat/2024/09/26/architect.html#full-results)

> [!NOTE]
> Aider 测的是同一回合中先设计、再编辑的效果。同夏让两个角色分别维护测试和实现并互相评审，
> 这种分工的效果需要另行评估。参见[改进提案](docs/improvements.md)的 P1-1。

布局上支持目录切分(`tests/` + `src/`)和同目录布局(Go 的 `*_test.go`、
JS 的 `*.test.ts`,靠 glob 负模式切分)。**Rust 的文件内单元测试不支持** ——
`#[cfg(test)] mod tests` 和实现在同一个文件里,目录切分物理上不成立。

## 命令

| 命令 | 谁跑 | 何时 |
|---|---|---|
| [`pair init`（CLI）](#快速开始) | 人类或第三方 agent | 接入或更新前先检查目标，已有 Skill 中的同名文件会被覆盖 |
| [`pair.py verify-setup --drafter …`](docs/command-reference.md#5-verify-setup) | tester 和 dev 各自执行 | 开工前及契约变更后，分别提交审查结论并声明是否参与起草 |
| `pair.py status` | 双方 | 每回合开头 |
| `pair.py claim <ID>` | tester | 认领工作项 |
| `pair.py handoff …` | 双方 | 每回合结尾。`changes` 用于评审打回和测试异议 |
| `pair.py inbox` | 双方 | 看对方做了什么 |
| `pair.py whose-turn` | 人类或脚本 | 一行输出:接下来该谁,或为什么该停 |
| `pair.py request` / `fulfill` / `decline` | 双方 | 请对方在它的路径里做一处机械改动,不交出回合、不计打回 |
| `pair.py discuss` / `resume` | 双方 | 挂起工作项进讨论,两方都发过言后恢复;推翻旧决策只在 `resume` 时写 |
| `pair.py sign` / `ratify` | 双方 / **人类** | 提案的签字与人类批准:PLAN 的改动、契约的改写走这条路 |
| `pair.py answer` | 人类，或由 agent 带 `--on-behalf` 代录 | 答复待答问题，代录时须保留人类的原话 |
| `pair.py report` | **人类** | 打回率等健康度指标。接近 0 = 互相点头 |
| `drive.py`(可选) | 人类 | 自动驱动两边,省掉来回敲。默认不开 |

每条命令的参数、被拒了怎么办、退出码见[命令参考](docs/command-reference.md)。

## 文档

完整文档在 [`docs/`](docs/),索引见 [docs/README.md](docs/README.md)。

| 文档 | 内容 |
|---|---|
| [设计理念](docs/design-philosophy.md) | 九条第一性原理,以及每条的代价 |
| [架构](docs/architecture.md) | 三层结构、回合数据流、**强制力分布表** |
| [协议规格](docs/protocol-spec.md) | 状态机、18 条不变量、配置与状态 schema |
| [命令参考](docs/command-reference.md) | 全部命令的参数、前置条件、退出码 |
| [同类工作调研](docs/prior-art.md) | the-pair / TDD Guard / AgentCoder / Adversarial Review / Spec Kit / BMAD …… |
| [决策记录](docs/design-decisions.md) | 25 条 ADR,多数写了否掉的方案(偏差登记在开头) |
| [改进提案](docs/improvements.md) | 从调研里提炼的路线图,以及明确不做的清单 |
| [故障排查](docs/troubleshooting.md) | 报错怎么办,以及那些不报错但更危险的现象 |
| [贡献指南](docs/contributing.md) | 单一真源纪律、新增防护的五步 |

## 仓库结构

```
.agents/skills/pair-protocol/     ← 产物。复制这个目录就能接入任何项目
├── SKILL.md                        协议正文(渐进式加载,不常驻上下文)
├── LICENSE.md                      单独安装 Skill 时随附的许可全文
├── references/                     按需加载的详解
│   ├── rules.md                      硬性规则详解与判例
│   ├── documents.md                  评审、异议、笔记、决策等文档的格式
│   ├── contract-templates.md         契约模板
│   └── brownfield.md                 存量项目接入(cover / refactor / bug)
└── scripts/
    ├── pair.py                       执行层。单文件,仅 stdlib
    └── drive.py                      可选的自动驱动,默认不用
.claude/skills/pair-protocol      ← Claude Code 的 Skill 入口，链接到同一份协议
.cursor/rules/pair.mdc            ← Cursor 的结对协议入口
.github/workflows/                ← 一致性测试与变异检查的 CI 配置
.pair/                            ← 本仓库的结对配置、回合状态与固定执行器
cli/pair_bootstrap/               ← 极薄 bootstrap:复制 skill → 调用 pair.py init
docs/                             ← 文档索引见 docs/README.md
tests/conformance/                ← 协议一致性测试 + 变异检查
examples/demo-project/            ← 样板项目模板
examples/make-demo.py             ← 从模板生成可运行的样板仓库
pyproject.toml                    ← Python 包元数据、CLI 入口与打包配置
AGENTS.md                         ← 本仓库的结对开发约定
INSTALL.md                        ← 怎么接入已有项目
LICENSE.md                        ← 仓库采用的允夏宽松许可证全文
PROJECT-RIGHTS.md                 ← 许可人、公开署名和逐文件授权范围
THIRD-PARTY.md                    ← 第三方与保留声明
AI-USAGE.md                       ← 项目的 AI 使用说明
```

CLI **不含任何协议逻辑**,只负责把 skill 搬进目标项目然后交给它。这条约束是
刻意的:一旦 CLI 里出现协议逻辑,它就会和 skill 漂移——而漂移会让 agent
读到的规则不再是被强制的规则,交付质量因此失去保障。

## 开发

在同夏仓库根目录运行下列命令。先确认 Git 可用，PATH 中的 `python3` 是要测试的解释器，
并且已为它安装 `pytest`。[测试环境准备](docs/contributing.md#两条必跑的命令)

```bash
python3 tests/conformance/run.py              # 全量,并行(8 进程约 3 分钟,1000 多条)
python3 tests/conformance/run.py --changed    # 只跑与本次改动相关的
python3 tests/conformance/run.py memory       # 只跑某几组
```

一致性测试**扮演作弊的 agent**——抢回合、篡改状态、越界写、评审夹带私货、
删测试——断言 `pair.py` 拦得住。

但全绿本身证明不了什么,一个恒真的测试集比没有测试更危险。所以还有变异检查:

```bash
python3 tests/conformance/mutation_check.py   # 缓存命中时约 1.5 分钟;--full 不用缓存,慢得多
```

它逐个拆掉 `pair.py` 里的防护,确认每一条都有测试能发现它消失了。
**修改协议的强制检查逻辑后，一致性测试和变异检查都要跑。** 新增防护时，在 `MUTATIONS` 里补上对应变异点。
上面两处时间都是 8 进程实测,换机器会变,别当承诺。

要试跑结对流程，选择一个空目录或尚不存在的路径。下面的脚本会在该目录创建独立的 Git 仓库并提交样板文件。

```bash
python3 examples/make-demo.py /tmp/pair-demo
```

<details>
<summary>样板仓库的 git 身份</summary>

git 推不出 author 或 committer 身份时(没配 `user.*`,hostname 又不是 FQDN),
它会给样板仓库的 `.git/config` 写一份兜底身份 `conformance` /
`conformance@test`——只碰这个仓库,不碰全局配置,已有身份的机器一字不写
(两条 ident 都推得出才不写)。想换掉就在样板仓库里跑
`git config user.email 你的邮箱`。

</details>

## 已知边界

- **默认由人推进回合。** 交接后，在另一个会话里说「继续」。支持会话间消息的宿主可启用
  [唤醒行](docs/command-reference.md#唤醒行wakew87默认关)，由当前会话转发给对方，对方先用 `whose-turn` 确认回合。
- **技能激活不是 100% 可靠。** 渐进式披露意味着 agent 自己判断要不要加载。
  入口文件里的激活器是硬命令,但如果某个 agent 没按协议走,第一件事是确认
  它到底有没有读到 SKILL.md。
- **不能执行 shell 命令的 harness 不在支持范围。** 执行层跑不起来,协议只能
  退化成纯 prose 约束,强制力归零。
- **基线必须全绿才能接入。** `impl` 阶段的 GREEN 要求依赖这一点,基线本来
  就红的话协议要么卡死、要么那条不变量形同虚设。`init` 会拒绝。
- **记忆层只解决"这一个工作项 + 约束它的前提",不解决"完全理解整个项目"。**
  没有方案能做到后者。协议本来就把范围收到一回合一个工作项 —— 正是这个收窄让
  "仓库即记忆"成立。如果某个工作项大到 agent 必须先理解全局意图才能动手,
  那是工作项切得太大了。
- **契约质量决定成败。** 两个角色依据 `docs/CONTRACT.md` 确认接口。
  如果契约含糊，tester 可能按 `login() -> token` 写测试，dev 却实现了
  `authenticate() -> Session`。开工前应先解决这类分歧。

## 许可与署名

本仓库已跟踪的原创内容及其在 `pair-protocol` Python 安装包中的副本已采用《允夏宽松许可证》。基准版和本次交付选用的版本均为 `2026.12.12`。许可人 夏 Xià 允许接收者在下列授权范围内完整选用该版或同一协议（`yunxia-license`）的任一后续正式版。第三方引文、徽章和其他第三方内容保留各自的许可和署名。

[许可全文](LICENSE.md) · [授权范围](PROJECT-RIGHTS.md) · [第三方与保留声明](THIRD-PARTY.md) · [AI 使用说明](AI-USAGE.md)

此前按 `2026.11.29` 版授予的许可在原范围内继续有效。[旧版全文](https://github.com/XiaTian-X/TongXia/blob/e4fabd8b79e354fd9abc1441af596f184c1767c8/LICENSE.md) · [原授权范围](https://github.com/XiaTian-X/TongXia/blob/e4fabd8b79e354fd9abc1441af596f184c1767c8/PROJECT-RIGHTS.md)

页首的 同夏 TóngXià 主标志（r1）按《允夏品牌标识展示许可证》`2026.12.12` 展示，署名为 夏 Xià。根据标志采用声明，接收者可在该声明的授权范围内完整选用此基准版或同一协议（`yunxia-brand-mark-display-license`）的任一后续正式版。

[图样来源](https://github.com/XiaTian-X/xia-logo/blob/68cef3f5ecb9789096b37f6aa6295c9aea0de72e/tongxia/releases/r1/layouts/primary.svg) · [标志采用声明](https://github.com/XiaTian-X/xia-logo/blob/6956e82be53fcbc9f6db488017f78422436dbae6/README.md#使用声明) · [展示许可全文](https://github.com/XiaTian-X/xia-logo/blob/6956e82be53fcbc9f6db488017f78422436dbae6/LICENSE.md)
