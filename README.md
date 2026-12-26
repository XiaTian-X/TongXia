<div align="center">

<img src="https://raw.githubusercontent.com/XiaTian-X/xia-logo/68cef3f5ecb9789096b37f6aa6295c9aea0de72e/tongxia/releases/r1/layouts/primary.svg" alt="同夏 TóngXià" width="360">

# 同夏 TóngXià

让几方一起把一次代码改动做对：一个 AI 会话写，另一个全新的会话把它故意改坏、看测试抓不抓得到，工具自带的评审也来找错，最后由一条命令判断能不能合。

[![tests](https://github.com/XiaTian-X/TongXia/actions/workflows/tests.yml/badge.svg)](https://github.com/XiaTian-X/TongXia/actions/workflows/tests.yml)
![python](https://img.shields.io/badge/python-%E2%89%A5%203.9-3776AB?logo=python&logoColor=white)
![运行依赖](https://img.shields.io/badge/运行依赖-仅标准库-2ea44f)

[快速开始](#快速开始) · [它查什么](#它查什么) · [适用范围](#适用范围) · [从旧版换过来](#从旧版换过来) · [开发](#开发) · [许可与署名](#许可与署名)

</div>

---

测试全绿，只说明测试没发现问题。谁写的测试，谁就很难看出它漏了什么。

同夏把这件事交给一个没写过这段代码的会话。它照着需求和代码，列出最可能做错的地方，再由脚本把代码逐一改成那样。
测试没有变红的，就是漏洞。

工具自带的评审也接得上。它说的每一条，拆的会话都会实际跑一遍，真错就变成一条测试。

它是一个 [Agent Skill](https://agentskills.io)，只有一页说明和一个脚本。没有配置文件，没有状态文件，也不往 `.git` 里写东西。
能执行 shell 命令的 AI 编程工具都可以用，两个会话可以来自不同的工具。

## 快速开始

### 1. 放进你的项目

需要 Git 和 Python 3.9 或更高版本（命令为 `python3`），系统为 macOS 或 Linux。Windows 请用 WSL。

在项目根目录执行下面的命令。项目里已有 `.agents/skills/tongxia/` 时，同名文件会被覆盖。
用过旧版的项目，先看[从旧版换过来](#从旧版换过来)。

```bash
git clone --depth 1 https://github.com/XiaTian-X/TongXia.git .tongxia-tmp
mkdir -p .agents/skills
cp -R .tongxia-tmp/.agents/skills/tongxia .agents/skills/
rm -rf .tongxia-tmp
```

使用 Claude Code 时，再加一条链接，让它在自己的目录里找到这个 Skill。已有的同名链接会被换掉。

```bash
mkdir -p .claude/skills
ln -sfn ../../.agents/skills/tongxia .claude/skills/tongxia
```

最后把这些新文件提交一次。检查只在没有未提交的改动时才跑。

### 2. 让一个会话做

> 用 tongxia 技能做这个需求：（写下你的需求）。做完派一个全新的子任务去拆。

工具不认得这个技能时，把开头换成「照 `.agents/skills/tongxia/SKILL.md` 做这个需求」。

它写好测试和实现，提交到一个分支上。没写明的地方它多半自己定，写在提交说明里，**合并前请看一眼那几条**。

### 3. 让另一个全新的会话拆

能派子任务的工具，会照上面那句话派一个没看过这段代码的去拆，你不用传话。
不能派，或者你想换一家的工具来拆（先跟它说一声），就在同一个目录里新开一个会话，把它填好的这句话贴过去。

> 用 tongxia 技能（`.agents/skills/tongxia/SKILL.md`）拆这次改动。需求在：（位置）。从 main 分出来的。测试命令：（命令）。

拆的会话会列出改坏清单，再请工具自带的评审看一遍，然后跑检查，补上漏掉的测试。
说明里目前只写了怎么请 Claude Code 的 `code-review`，别的工具会跳过这一步。不想用它，就在那句话后面说一声。

检查跑完，你会看到这样的结果。

```text
通过   现在的代码上,测试是绿的(2 秒)
通过   新测试放到旧代码上,是红的    ← FAILED tests/test_quota.py::test_over - assert not True
通过   改坏就红:超了也放行(src/quota.py)    ← FAILED tests/test_quota.py::test_over - assert not True
不通过 改坏还绿,测试漏掉了这种错:刚好用完额度时也被拦下(src/quota.py)
通过   最后再跑一遍现在的代码,还是绿的

先别合:1 条不通过。2 处改坏,1 处红,0 处决定不补
```

结果交回第一个会话修一轮，直到最后一行是「可以合」。还有分歧时，由你决定。

## 它查什么

| 问题 | 不通过说明什么 |
|---|---|
| 现在的代码上，测试是绿的吗 | 还没做完 |
| 新测试放到旧代码上，是红的吗 | 测试没在测这次的改动 |
| 每一处「改坏」都会让测试变红吗 | 测试漏掉了这种错 |
| 最后再跑一遍现在的代码，还是绿的吗 | 前面有一遍留下了东西，那些红不算数 |

重构和补测试时，第二条反过来：同一批测试在旧代码上也要是绿的。
只弄坏没改过的旧代码不算拆过，至少一处变红的要落在这次改过的文件里。
旧测试被删改了几行、哪些漏洞决定不补、哪一处像是清单自己写坏了，也会列出来给人看。

脚本只核对，不会自己发现问题。**清单想得多周全，结果就多可信。**
完整的做法和命令见 [SKILL.md](.agents/skills/tongxia/SKILL.md)。

## 适用范围

- **适合**：写功能、修 bug、重构、补测试，只要项目有一条能跑的测试命令，用什么语言都可以。
- **代价**：比只写代码大约多花 16 到 23 分钟，其中等评审 4 到 7 分钟；AI 的输出用量约是 2.5 到 3.5 倍。这是在一个外部项目上分开量了再加起来的，还没有整条跑过。改动越大越久：拿它验收自己的整个新版，光拆就用了 55 分钟。改一两行的小事不值得走。
- **测试很慢时**：测试会跑「清单条数 + 3」遍。检查时只跑和改动有关的那几个，全套另外跑。
- **不适合**：测试和实现写在同一个文件里（如 Rust 的内联测试），以及带子模块的改动。
- **检查期间不要动这个目录**：脚本在工作区里原地换文件，跑完还原。中途被终止，它也会还原；万一来不及，下次会拒绝运行，并告诉你怎么恢复。
- **为什么还要自带评审**：它专门找代码里的错，同夏专门查测试漏了什么，各找到过对方漏掉的。只在两份改动上比过，见[踩过的坑](docs/lessons.md)。

## 从旧版换过来

旧版让两个角色轮流写测试和实现，由 `pair.py` 管理回合，已经停止开发。[为什么换掉它](docs/lessons.md)
旧版的技能叫 `pair-protocol`，新版改叫 `tongxia`。旧的不删，两个技能会同时在。

换用新版前，在你的项目里删掉三样东西，再按[快速开始](#快速开始)安装。

1. `.pair/` 目录。
2. `.agents/skills/pair-protocol/` 目录，和指向它的 `.claude/skills/pair-protocol` 链接。
3. 各家工具的入口文件里，从 `<!-- pair-protocol:begin -->` 到 `<!-- pair-protocol:end -->` 的内容。
   旧版最多写了 8 个这样的文件，先删完前两样，再用下面的命令找出来。

```bash
git grep -l "pair-protocol:begin"
```

删完没剩下别的内容的，整个文件删掉。`.cursor/rules/pair.mdc` 是旧版建的，直接删掉。
`docs/` 下的规划、契约和评审记录是你的项目资料，去留由你决定。

## 开发

```bash
python3 tests/test_gate.py
```

只用标准库，约十秒。改动照同夏自己的流程走：一个会话做，另一个拆。
脚本不超过 230 行，说明不超过 6 KB，想加一样就先删一样。[开发约定](AGENTS.md) · [踩过的坑](docs/lessons.md)

## 许可与署名

本仓库[授权范围](PROJECT-RIGHTS.md)内的原创内容及其在 [独立 Skill](.agents/skills/tongxia/NOTICE.md) 中的副本已采用[《允夏宽松许可证》](LICENSE.md)。基准版和本次选用版均为 `2026.12.12`。许可人和公开署名均为 夏 Xià。接收者可完整选用该版或同一协议（`yunxia-license`）的任一后续正式版。

第三方引文、徽章和其他第三方内容保留各自的许可和署名。[第三方与保留声明](THIRD-PARTY.md) · [AI 使用说明](AI-USAGE.md)

此前交付的旧版项目及其 Python 安装包继续适用各自的原授权。
[精简前的授权范围及选版声明](https://github.com/XiaTian-X/TongXia/blob/d4250de52d39bf0c1cb1b02a2e3b8ee3cad27d76/PROJECT-RIGHTS.md) · [`2026.11.29` 版全文](https://github.com/XiaTian-X/TongXia/blob/e4fabd8b79e354fd9abc1441af596f184c1767c8/LICENSE.md) · [该版授权范围](https://github.com/XiaTian-X/TongXia/blob/e4fabd8b79e354fd9abc1441af596f184c1767c8/PROJECT-RIGHTS.md)

页首的 同夏 TóngXià 主标志（r1）按《允夏品牌标识展示许可证》`2026.12.12` 展示，署名为 夏 Xià。根据标志采用声明，接收者可在该声明的授权范围内完整选用此基准版或同一协议（`yunxia-brand-mark-display-license`）的任一后续正式版。

[图样来源](https://github.com/XiaTian-X/xia-logo/blob/68cef3f5ecb9789096b37f6aa6295c9aea0de72e/tongxia/releases/r1/layouts/primary.svg) · [标志采用声明](https://github.com/XiaTian-X/xia-logo/blob/6956e82be53fcbc9f6db488017f78422436dbae6/README.md#使用声明) · [展示许可全文](https://github.com/XiaTian-X/xia-logo/blob/6956e82be53fcbc9f6db488017f78422436dbae6/LICENSE.md)
