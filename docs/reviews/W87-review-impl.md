# W87 review-impl —— 唤醒行

**裁决:通过(approve)。** 行为与契约逐条对上,与我 spec 时的参考实现一致。有一处结构上偏离契约字面(下面第一节),我判为可接受,写在这里请人类知悉。

## 偏离契约字面的一处:`whose-turn` 的判定没有"抽成函数"

- **契约原文**:判定抽成一个返回那一行的函数,`main()` 与 `whose-turn` 命令共用;命令输出不变。
- **dev 的做法**:判定仍在 `cmd_whose_turn` 里。新函数 `whose_turn_line` 用 `redirect_stdout` 截住命令自己打印的那一行,`print_wake` 用它。
- **理由**(笔记里写了):照字面搬动,会让 4 个锚在 `cmd_whose_turn` 那几句 `print("stop …")` 上的变异点失配,`test_变异点仍能匹配到源码` 会红。`mutation_check.py` 在评审阶段对 tester 也只能追加,改不了旧锚点。
- **我的判断:接受。** 契约这一格要防的是判定被抄成两份、两份迟早不一致。截输出的写法判定只有一份、命令输出不变,这个目的达到了;偏离的只是"谁调谁"。
  - 代价:`cmd_whose_turn` 以后如果往 stderr 写东西,或者多打一行,`whose_turn_line` 会跟着变。我查过它现在只往 stdout 打一行。
  - 人类如果要照字面做,得在 spec 阶段由 tester 改那 4 个锚点,另开一项。

## 查过的地方

- **配置**:`load_config` 缺省 `wake: False`;`init` 写 `"wake": False`;`verify-setup` 对非布尔值判失败;样板配置跟上(W85 的键超集用例守着)。
- **`main()` 一处判**:
  - 命令前的 HEAD 只在 `wake is True` 时取,关着时零开销。
  - 命令返回 0 或 `None` 才进 `print_wake`;被拒走 `die` 根本回不到这里;退出 2 的返回值非零,不打印。
  - HEAD 没变不打印;`whose-turn` 不是 `turn <X>` 不打印(`stop` 全部停机条件原样保留);X 是执行者不打印。
- **执行者**:`PAIR_ROLE=human` 单独认(`ratify`);其余走 `try_resolve_role`,它 `die` 时按认不出处理,不让一条已成功的命令在末尾失败。认不出时不打印 —— 偏保守,对。
- **格式**:`[pair-wake] 轮到 dev:W1 impl,提交 1a2b3c4。先跑 whose-turn,以它为准。`;没有工作项时 `- idle`。dev 把 `->` 读作"没有时写 `-`"、不是箭头,和开工前补记的读法③一致,笔记写明了。
- **短 sha**:取 `git rev-parse --short HEAD`,失败时退回前 7 位。
- **文档**:`protocol-spec` 配置表与校验表、`command-reference` 唤醒行一节、`troubleshooting` 两节、`architecture` 数据流、`rules.md` 补上 `[pair-wake]`、路线图 P2-6 ✅ 并写明与原提议的三处不同。
  - `troubleshooting` 里 Claude Code 的说法我查过:会话间消息由 `SendMessage`/`ListAgents` 收发、权限按会话算、被扣住的消息等人批准才送达,这些在[官方文档](https://code.claude.com/docs/en/cross-session-messaging)里有;
    `crossSessionInbound` 的取值(含 `refuse`)和"跳过权限的会话扣住来自普通模式会话的消息"只在第三方资料里见到([DevelopersDigest](https://www.developersdigest.tech/blog/claude-code-cross-session-messaging-2026)、[ClaudeLog](https://claudelog.com/faqs/what-is-cross-session-sendmessage-in-claude-code/)),没在官方摘录里看到设置名。不影响任何判定,只是文档的准确度。

## 契约没要求的事

- 说明行里带了对方角色名(`把下一行原样发给 dev 的会话`),契约只要求"发给对方会话"。多一点信息,不改变判定,不算越界。
- 说明行前多打一个空行。

## 变异点

登记契约列的 5 个,外加 2 个配置的(`唤醒行_` 前缀,共 7 个)。`--only 唤醒行_` 7 个全抓。

## 还没覆盖到的

- `discuss`、`resume`、`ratify` 翻转回合时的唤醒行没有单独的用例(`main()` 一处判,机制同交接)。
- `--short` 在仓库对象很多时可能多于 7 位,用例只要求 ≥ 7 位且是 HEAD 前缀,不受影响。
