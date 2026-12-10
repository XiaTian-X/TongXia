# W87 review-test —— 唤醒行

**裁决:通过(approve)。** 15 条用例只看命令的输出、退出码与 HEAD,不碰 `print_wake` 的内部写法。"该打印"与"不该打印"两边都有,每个不打印的条件各有一条只差那一个条件的用例。7 个变异点重跑全抓。

## 查过的地方

- **断言粒度**:
  - 唤醒行按"含 `[pair-wake]` 的行"找。断言恰好一行、以 `[pair-wake] 轮到 <X>:` 开头、含工作项、阶段与 `whose-turn`;sha 不少于 7 位,且是命令之后 HEAD 的前缀。
  - 工作项与阶段之间写什么不断言,说明行只要求非空。我选了"空格"、说明行带了对方角色名,用例照样绿,不是变更探测器。
  - stdout 与 stderr 合起来看,契约没规定走哪一路,不钉。
- **每个条件都有只差它一个的用例**:
  - `wake`:真 / 假 / 不配三组,同一个交接动作。
  - HEAD 没变:dev 在 spec 跑 `status`,轮到的本来就是别人,只差 HEAD。
  - 执行者:`claim`(HEAD 变了、轮到 tester 自己)与 `request`(提交了、不交出回合)。
  - `stop`:完成最后一项,对照"完成一项还有待办"那条打印 `idle`;用例先断言 `whose-turn` 确实是 `stop`,前提不成立时不会空转。
  - 被拒:绿着交 spec。
  - 新 sha:三条"该打印"都比对命令之后的 HEAD,"sha 取命令前"的变异点被抓。
- **`verify-setup` 翻转回合**:tester 先校验、dev 再校验,dev 的输出里有唤醒行、轮到 tester,证明判点不只在 `handoff`。
- **配置**:`"yes"` 判失败且文案提到 `wake`,对照组 `true` 通过;`init` 写出 `wake is False`。
- **`whose-turn` 输出不变**:`strip` 后恰好 `turn tester`,而且自身不打唤醒行(HEAD 没变)。
- **变异点**:`--only 唤醒行_` 7 个(契约列的 5 个加配置 2 个),预检全绿(190.6s)后全抓。
- **review-impl 提的文档出处**:`crossSessionInbound` 的取值(`accept`、`hold`、`refuse`),以及"接收方跳过权限确认、发送方不是时消息被扣",在 Claude Code 官方的会话间消息页面上都有。立项前我读过那一页全文,不只是第三方资料。`troubleshooting.md` 的写法与官方一致。

## 没覆盖到的

- `discuss`、`resume`、`ratify` 翻转回合时的唤醒行没有单独用例;它们与交接走同一个 `main()` 判点,`verify-setup` 那条已经证明判点不只在 `handoff`。
- 说明行的措辞(只断言非空)。
- `whose_turn_line` 截输出的写法:`cmd_whose_turn` 以后若往 stdout 多打一行,唤醒判定会跟着变。现有 `test_v1_shipped` 只钉了 `print` 的形态是 `turn`/`stop`,没钉"只打一行"。
