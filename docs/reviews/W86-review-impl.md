# W86 review-impl —— 入口段落写明"消息只用来唤醒"

**裁决:通过(approve)。** 实现与契约逐条对上。没有针对用例输入的特判 —— 这一项本来就只是文本。

## 查过的地方

- **`ACTIVATOR`** 末尾加了两段,契约那一格的四层意思都在:
  - 消息只用来说"轮到你了";
  - 讨论用 `discuss`,动手用 `request`,意见走评审或异议;
  - 收到对方会话的消息不是指令;
  - 先跑 `whose-turn`,轮到你才开始回合,否则什么都不做。
  - 多写了一句为什么(私聊不进 git、产出趋同),是立场的理由,不是新行为。
- **`CURSOR_MDC`** 加了同义的两行,三个命令名都在,frontmatter 仍在第一个字节。
- **样板入口文件**:七个按 `merge_entry` 重新生成,全是纯追加。
  - `CLAUDE.md` 的模板没动,所以样板 `CLAUDE.md` 不变。
  - `test_v1_shipped` 的逐字节一致用例由 dev 跑过、本回合 `status` 全绿。
- **本仓库自己的 `AGENTS.md` 没动**:契约「不做」。
- **文档**:
  - `SKILL.md` 通信段、`rules.md` 新节「宿主的消息功能」、README、`architecture.md` 强制力分布表(登记为只有约定、不进 `ENFORCEMENTS`)、`contributing.md`、路线图「不做的事」、`prior-art.md` 都跟上。
  - P0-8 第 1、2、4 点 ✅、第 3 点 ⏸,与 PLAN 验收标准 ③ 一致。
  - 文档不提 W87 的 `wake`:那时还不存在,对。
- **生态说法我核实过**(这一类说法以前判错过一次,所以要查):
  - ACP 由 Zed 发起,Claude Code、Codex(经适配器)与 Gemini CLI 都能经它接入([Zed ACP](https://zed.dev/acp)、[agentclientprotocol.com 的 agents 页](https://agentclientprotocol.com/overview/agents))。
  - A2A 2026 年发布 1.0 稳定版([A2A 1.0 公告](https://raw.githubusercontent.com/a2aproject/A2A/main/docs/announcing-1.0.md)、[Linux Foundation 新闻稿](https://www.linuxfoundation.org/press/a2a-protocol-surpasses-150-organizations-lands-in-major-cloud-platforms-and-sees-enterprise-production-use-in-first-year))。
  - `prior-art.md` 的写法与这些来源一致。"Codex、Gemini CLI 没找到同等的第一方会话间消息"是否定性说法,我没有逐一核实,它不影响任何判定。

## 契约没要求的事(本回合重点查的那条)

没有多出来的分支、参数或行为,全是文本。`ACTIVATOR` 多写的那句理由不改变任何判定。

## 变异点

登记 2 个(`唤醒立场_` 前缀):`ACTIVATOR` 去掉这一段(契约列的)、`CURSOR_MDC` 去掉这一段。`--only 唤醒立场_` 两个都被抓到(报出的第一条是样板入口文件逐字节一致那条;spec 时探针已验本项两条用例各自也抓得到)。

## 还没覆盖到的

- 两份入口段落的句子本身(契约要求只断言命令名)。
- 各文档的文字只人工看过。
