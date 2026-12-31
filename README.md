<div align="center">

<img src="https://raw.githubusercontent.com/XiaTian-X/xia-logo/68cef3f5ecb9789096b37f6aa6295c9aea0de72e/tongxia/releases/r1/layouts/primary.svg" alt="同夏 TóngXià" width="360">

# 同夏 TóngXià

合并代码前，让另一个 AI 会话故意改坏实现，看看你的测试能不能发现。

[![tests](https://github.com/XiaTian-X/TongXia/actions/workflows/tests.yml/badge.svg)](https://github.com/XiaTian-X/TongXia/actions/workflows/tests.yml)
![Python 3.9 及以上](https://img.shields.io/badge/python-%E2%89%A5%203.9-3776AB?logo=python&logoColor=white)
![Python 依赖仅用标准库](https://img.shields.io/badge/Python_依赖-仅标准库-2ea44f)

[快速开始](#快速开始) · [它查什么](#它查什么) · [适用范围](#适用范围) · [从旧版换过来](#从旧版换过来) · [开发](#开发) · [许可与署名](#许可与署名)

</div>

---

假设额度是 10，用到 10 应该放行。把拒绝条件从 `用量 > 10` 改成 `用量 >= 10`，只测 9 和 11 的用例仍然全绿。补上用量为 10 的测试，就能抓到这个错误。

同夏是一个 [Agent Skill](https://agentskills.io)。一个会话负责**做**，写测试和实现。另一个全新的会话负责**拆**，先读需求，列出可能的错法，再用脚本逐一验证。工具自带的评审也可以参与。第一个会话修一轮，是否合并由你决定。

## 快速开始

### 1. 放进你的项目

需要 Git 和 Python 3.9 或更高版本（命令为 `python3`），系统为 macOS 或 Linux。Windows 请用 WSL。检查脚本只用 Python 标准库。

项目要有 Git 提交历史和一条能跑通的测试命令。选用能读写项目文件、执行 shell 命令的 AI 编程工具。

在**你的项目根目录**运行。用过旧版的项目先看[从旧版换过来](#从旧版换过来)。

- 命令会把当前版本装到 `.agents/skills/tongxia/`，包括许可正文和[独立 Skill 声明](.agents/skills/tongxia/NOTICE.md)。**更新会覆盖同名文件**，其他文件仍会保留。如有本地修改或符号链接，先移到仓库外备份。
- 命令会创建临时目录 `.tongxia-tmp`，复制成功后将它删除。如果临时路径已存在，或安装路径中有符号链接，安装会停止。

```bash
(
set -e
if [ -e .tongxia-tmp ] || [ -L .tongxia-tmp ]; then
    echo ".tongxia-tmp 已存在，停止安装" >&2
    exit 1
fi
if [ -L .agents ] || [ -L .agents/skills ] || [ -L .agents/skills/tongxia ]; then
    echo "安装路径含符号链接，停止安装" >&2
    exit 1
fi
if [ -d .agents/skills/tongxia ]; then
    links=$(find .agents/skills/tongxia -type l -print)
    [ -z "$links" ] || { echo "已有安装含符号链接，请先核对" >&2; exit 1; }
fi
git clone --depth 1 https://github.com/XiaTian-X/TongXia.git .tongxia-tmp
mkdir -p .agents/skills
cp -R .tongxia-tmp/.agents/skills/tongxia .agents/skills/
rm -rf .tongxia-tmp
python3 .agents/skills/tongxia/scripts/gate.py --help
)
```

看到 `--base` 和 `--test` 等选项，说明脚本可以启动。

**使用 Claude Code 时**，安装成功后在同一项目根目录再建一个链接。命令会替换 `.claude/skills/tongxia` 的同名链接。若入口被普通文件或目录占用，或上级目录是符号链接，命令会停止。

```bash
(
set -e
if [ -L .claude ] || [ -L .claude/skills ]; then
    echo "Claude 入口的上级目录是符号链接，停止安装" >&2
    exit 1
fi
if [ -e .claude/skills/tongxia ] && [ ! -L .claude/skills/tongxia ]; then
    echo "Claude 入口已被占用，请先核对" >&2
    exit 1
fi
mkdir -p .claude/skills
ln -sfn ../../.agents/skills/tongxia .claude/skills/tongxia
)
```

用 `git status` 核对安装内容，把 Skill 目录和新建的链接提交到项目。若安装中断，先检查临时目录和目标目录，确认哪些文件是本次写入的，再清理或重试。

### 2. 让一个会话做

[安装](#1-放进你的项目)后，把示例需求换成你的任务，发给第一个会话。**检查会临时替换工作区文件并运行你的测试命令**，开始前先提交改动，检查期间不要让其他人或工具编辑这个目录。

> 用 tongxia 技能做这个需求：允许用户刚好用完额度，超过额度才拒绝。把需求写进提交说明。做完后，派一个不带本次对话上下文的全新会话来拆。

工具找不到技能时，请它直接读 [`.agents/skills/tongxia/SKILL.md`](.agents/skills/tongxia/SKILL.md)。涉及公开参数、文件格式、默认行为或删除数据的未决问题，先由你确认。会话会在分支上提交测试和实现，把自行决定的事项写在提交说明里。

### 3. 让另一个全新的会话拆

可以由工具自动交接，也可以换一家工具。手动交接时，在[已安装同夏](#1-放进你的项目)的同一工作区、同一分支上新开会话。**检查会临时替换文件，请先暂停其他写入。**

下面以从 `main` 分支开始、使用 pytest 的项目为例。请换成实际的需求位置、分支点和测试命令。

> 用 tongxia 技能（`.agents/skills/tongxia/SKILL.md`）拆这次改动。需求在本次改动的提交说明里。从 main 分出来的。测试命令是 `python3 -m pytest -q -x`。

拆的会话先看需求，在仓库根目录的 `breaks.json` 里写下可能出错的原因，再看改动、手试边界输入、补全清单。它还会请工具自带的评审找错（如 Claude Code 的 `code-review`），等评审结束后再跑检查。没有实现改动、评审不可用或你要求跳过时，只省略自带评审。

下面的结果说明，测试抓住了超额放行，却漏掉了刚好用完时被拒绝的情况。

```text
通过   现在的代码上,测试是绿的(2 秒)
通过   新测试放到旧代码上,是红的    ← FAILED tests/test_quota.py::test_over - assert not True
通过   改坏就红:超了也放行(src/quota.py)    ← FAILED tests/test_quota.py::test_over - assert not True
不通过 改坏还绿,测试漏掉了这种错:刚好用完额度时也被拦下(src/quota.py)
通过   最后再跑一遍现在的代码,还是绿的

先别合:1 条不通过。2 处改坏,1 处红,0 处决定不补
```

拆的会话补上漏测的用例，把发现和清单交回第一个会话。第一个会话修一轮，用同一份清单复查。看到「可以合」后删掉临时清单，合并前再看提交说明和「请人看」的项目。还有分歧就停下来，由你决定。

## 它查什么

| 检查 | 你要看什么 |
| --- | --- |
| 先跑当前版本 | 测试要先通过。第一遍就失败，清单还没跑。 |
| 保留新测试，换回旧实现 | 改变行为时，新测试应该失败。核对失败原因，确认测到了这次改动。 |
| 每次只改坏一处 | 测试仍通过，就检查是否漏了用例，或两种写法实际等价。清单自己造成的语法错误不能算抓到漏洞。 |
| 还原后再跑当前版本 | 如果改坏后有测试失败，脚本会再跑一次原样的代码。此时若失败，前面的结果不算数。 |

### 手动复查

按[快速开始](#快速开始)安装，提交实现和测试，在项目根目录准备好 [`breaks.json` 清单](.agents/skills/tongxia/SKILL.md#检查命令)。清单不用提交。**脚本会原地替换文件，运行期间不要编辑或并行检查同一工作区。**

- 把 `main` 和 pytest 命令换成实际的基准分支和测试命令。直接在主分支上改动时，`--base` 填动手前的提交号。
- 默认把根目录的 `tests/` 当作测试。测试分散在多处时，用 `--tests` 列全，例如 `--tests tests/ 'src/**/*.test.ts'`。漏写的测试可能会被当作实现一起换回旧版。
- 只重构或补测试、行为不变时，加 `--same`。此时同一批测试在旧实现上也要通过。

```bash
python3 .agents/skills/tongxia/scripts/gate.py --base main --test "python3 -m pytest -q -x" --breaks breaks.json
```

退出码为 `0` 才表示「可以合」。至少要有一处改坏能让测试失败。默认要求其中一处落在本次改动且仍存在的实现文件里。加了 `--same` 或没有这类文件时，也可以改坏其他实现。具体判定和「请人看」的提示见 [SKILL.md](.agents/skills/tongxia/SKILL.md)。

## 适用范围

- **适合**写功能、修 bug、重构和补测试。项目可以用不同语言，只要能用一条命令运行测试。测试和实现写在同一个文件里的改动（如 Rust 内联测试）、涉及 Git 子模块的改动不适用。
- **测试耗时**取决于清单长度。每项改坏各跑一次测试，另有最多三次对照检查。测试慢时先跑相关用例，全套另跑。用时不稳定的测试要先修好。
- **中断恢复**时，先用 `git status` 核对工作区。脚本会尝试还原文件。若下次检查报告工作区有改动，先分清自己的工作和检查留下的改动，再按提示处理。
- **实际代价**因项目而异。两次外部试用比只写代码多花了 12 到 16 分钟，AI 输出量约为 2 到 3 倍。另测的自带评审用了 4 到 7 分钟。验收同夏自己的整个新版时，光拆就用了 55 分钟。小改动可以省去这套流程。[试用记录](docs/lessons.md)

## 从旧版换过来

旧版由 `pair.py` 管理回合，技能名是 `pair-protocol`。新版用 `tongxia`，安装时不会自动替换旧版。[为什么换掉它](docs/lessons.md)

**先结束旧回合，备份还要用的配置、记录和本地修改。** `.pair/` 可能有 Git 没有跟踪的日志和试验文件，删除后无法靠 Git 找回。备份请放在仓库外，保留仍有用的忽略规则。

在你的 Git 项目根目录查找旧版可能写入的入口文件。下面的命令只列文件名，也会检查这些路径中未跟踪或被忽略的文件。它不会跟随符号链接，入口是链接时请单独核对目标文件。

```bash
git grep --untracked --no-exclude-standard -l -F pair-protocol -- AGENTS.md CLAUDE.md GEMINI.md CONVENTIONS.md .clinerules .windsurfrules .github/copilot-instructions.md .cursor/rules/pair.mdc
```

1. 逐一核对命中的文件。有成对标记时，只移除从 `<!-- pair-protocol:begin -->` 到 `<!-- pair-protocol:end -->` 的旧指令块。更早的版本可能没有标记，请按内容核对。保留项目自己的正文和 YAML 文件头，包括 `.cursor/rules/pair.mdc` 里的自定义规则。确认文件只属于旧版时，才整份移除。
2. 确认停用后，移走 `.pair/` 和 `.agents/skills/pair-protocol/`。检查 `.claude/skills/pair-protocol`，它可能是链接，也可能是含有转向说明的目录。只移除确认属于旧版的入口。
3. 保留 `docs/` 下的规划、契约和评审记录。核对变更后按[快速开始](#快速开始)安装新版。

## 开发

要修改同夏本身，按[环境要求](#1-放进你的项目)准备好 Git 和 Python，在**同夏仓库根目录**运行全套测试。测试会在 `tests/.tmp/` 下创建临时 Git 仓库，结束时清理。

```bash
python3 tests/test_gate.py
```

看到「跑了 60 条,共 60 条:全过」即通过。改动照同夏自己的流程走，一个会话做，另一个拆，修一轮。脚本不超过 230 行，说明不超过 6 KB，想加一样就先删一样。[开发约定](AGENTS.md) · [踩过的坑](docs/lessons.md)

## 许可与署名

本仓库[授权范围](PROJECT-RIGHTS.md)内的原创内容及其在 [独立 Skill](.agents/skills/tongxia/NOTICE.md) 中的副本已采用[《允夏宽松许可证》](LICENSE.md)。基准版和本次选用版均为 `2026.12.12`。许可人和公开署名均为 夏 Xià。接收者可完整选用该版或同一协议（`yunxia-license`）的任一后续正式版。

第三方引文、徽章和其他第三方内容保留各自的许可和署名。[第三方与保留声明](THIRD-PARTY.md) · [AI 使用说明](AI-USAGE.md)

此前交付的旧版项目及其 Python 安装包继续适用各自的原授权。
[精简前的授权范围及选版声明](https://github.com/XiaTian-X/TongXia/blob/31956e4637c06f495a047c7dedc5ae2fd210a24a/PROJECT-RIGHTS.md) · [`2026.11.29` 版全文](https://github.com/XiaTian-X/TongXia/blob/1aff7367621c6caa00e4078ad03f069055de2c24/LICENSE.md) · [该版授权范围](https://github.com/XiaTian-X/TongXia/blob/1aff7367621c6caa00e4078ad03f069055de2c24/PROJECT-RIGHTS.md)

页首的 同夏 TóngXià 主标志（r1）按《允夏品牌标识展示许可证》`2026.12.12` 展示，署名为 夏 Xià。根据标志采用声明，接收者可在该声明的授权范围内完整选用此基准版或同一协议（`yunxia-brand-mark-display-license`）的任一后续正式版。

[图样来源](https://github.com/XiaTian-X/xia-logo/blob/68cef3f5ecb9789096b37f6aa6295c9aea0de72e/tongxia/releases/r1/layouts/primary.svg) · [标志采用声明](https://github.com/XiaTian-X/xia-logo/blob/6956e82be53fcbc9f6db488017f78422436dbae6/README.md#使用声明) · [展示许可全文](https://github.com/XiaTian-X/xia-logo/blob/6956e82be53fcbc9f6db488017f78422436dbae6/LICENSE.md)
