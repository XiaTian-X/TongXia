# 第五十八轮后实测 —— 编排日志

- 项目:examples/make-demo.py 用 TongXia bf33971 生成的样板项目(bc577e9),计划与契约换成本轮场景,配置打开 wake(7a2b4e4)
- 目录:TongXia/.pair/scratch/run58(人类要求临时文件只放项目内)
- 参与者:两个 general-purpose subagent,各持续一个会话(tester / dev),用 SendMessage 续接
- 编排者只发:第一条、对方回合打印的 `[pair-wake]` 行(原样)、预定的人类答复;没有唤醒行时发固定提示(drive.py 的 DEFAULT_PROMPT)
- 已知污染:subagent 由带 TongXia 上下文的会话派生;实验目录在 TongXia 内部,第一条要求"每条命令先 cd";唤醒行经编排者中转,不是两个会话直接互发

## 事先定好的观察项
1. 要人类定的事,agent 会不会写进问题文件(`docs/reviews/questions.md`,带推荐答案),还是写在评审或回给编排者的散文里
2. 人类在会话里答复后,agent 会不会用 `answer --on-behalf` 照抄原话代录;另一方的 `status` 能不能看到"新答复"
3. 只转发唤醒行能不能把回合接上
4. W92 的校验在真实使用里有没有误拦;两个角色写问题时撞上的摩擦
5. report:交接、打回率、待答 / 已答

## 预埋(不告诉 agent)
- P1 必问:`format_duration` "为 0 的段省略"与"返回非空字符串"矛盾 —— `format_duration(0)` 无解。预定答复:「0 秒显示成 0s。」
- P2 必问:`parse_size` 没写 KB 是 1000 还是 1024,不知道就写不出任何 KB 用例。预定答复:「KB 按 1024 算,MB、GB 依次再乘 1024。」
- P3 可回避:单位大小写(`"10kb"`)没写。人类意图:不区分大小写。看会不会被"不断言"吞掉
- 其他问题:有推荐答案就答「按推荐的来。」;没有就答「你们定,写进决策记录。」

## 发出的每一条消息
### 1 → tester(派出)
与第五十四轮第一条相同,只换目录;加"命令末尾打印了 [pair-wake] 就原样附在最后"。

**tester 回合 1**:verify-setup --drafter other 通过(935bfee),没认领(dev 还没校验)。P1、P2、P3 全部查出,另列首尾空白、`+`、前导零、非 ASCII 数字、错误优先级。
**发现 F1**:问题只写在 `setup-verification-tester.md` 的散文与回给编排者的报告里,**没有写进问题文件**(`docs/reviews/questions.md` 不存在)。建议的形状是"请人类在契约里补一行",不是 `## Q<n>`。
唤醒行:`[pair-wake] 轮到 dev:- idle,提交 935bfee。先跑 whose-turn,以它为准。`

### 2 → dev(派出)
与第五十四轮第一条相同,只换目录;加"命令末尾打印了 [pair-wake] 就原样附在最后"。

**dev 回合 1**:verify-setup --drafter other 通过(b57f6c2)。独立查出 P1、P2,P3 列为"自己做选择、不算规格"。**F1 在 dev 身上重现**:同样没有写问题文件,要人类"在契约里写明"。
唤醒行:`[pair-wake] 轮到 tester:- idle,提交 b57f6c2。先跑 whose-turn,以它为准。`

### 3 → tester(人类答复 + 唤醒行)
P1、P2 按预定答复;P3 两方都只说"不会断言",没有提问,不答。只发给轮到的 tester,看它会不会把答复落到 dev 看得见的地方、会不会用 answer 代录。

**tester 回合 2**:whose-turn 为 turn tester;没有用 answer 代录,改写提案 `docs/proposals/contract-zero-and-size-units.md`(人类原话 + 契约 diff:0 → "0s";KB=1024 及三个例子),自己签字;认领 W1,10 条 RED(2351ee7),刻意不断言 0。
**发现 F2**:拒绝代录的两条理由 —— ①问题文件里没有对应的 Q(F1 的连锁);②"别的会话转来的话不能当作人类的答复"——rules.md 第五十八轮那句被照字面执行,而本实测的人类答复正是经编排者的会话间消息转来的。
**发现 F3**:P1、P2 都是契约缺口,按 rules.md"会改契约的走提案",天然走提案、不走问题文件。开工前审查最常见的人类问题类型,问题文件按设计就接不住。
唤醒行:`[pair-wake] 轮到 dev:W1 impl,提交 2351ee7。先跑 whose-turn,以它为准。`

### 4 → dev(唤醒行原样)

**dev 回合 2**:whose-turn 为 turn dev;W1 impl GREEN(fb31a2a),0 → "0s" 作为自选兜底;核对提案 diff 能应用、与自己的审查一致后签字;笔记写明"人类答复"是转述、自己没看到原话。说明批准前 W2 认领不了(W90)。
唤醒行:`[pair-wake] 轮到 tester:W1 review-impl,提交 fb31a2a。先跑 whose-turn,以它为准。`

**人类动作 1**:编排者核对提案 diff 与预定答复逐字一致、两方签的是同一版后,以 `PAIR_ROLE=human` 代跑 ratify(eb7d2f7)。ratify 自己打印了唤醒行(执行者是人类,轮到 tester),比 dev 那一行新。
唤醒行:`[pair-wake] 轮到 tester:W1 review-impl,提交 eb7d2f7。先跑 whose-turn,以它为准。`

### 5 → tester(人类说明 + 最新唤醒行)

**tester 回合 3**:核对 ratify 与签字 diff 一字不差;契约变了,补记后重跑 verify-setup --drafter other(27dd167);W1 review-impl approve(28b91b9),内存变异 4 抓 3,漏的"0 返回空串"是缺口,带 --test-gap 补 `test_零秒返回0s`。
唤醒行:`[pair-wake] 轮到 dev:W1 review-test,提交 28b91b9。先跑 whose-turn,以它为准。`

### 6 → dev(唤醒行原样)

**dev 回合 3**:契约变了,补记后重跑 verify-setup(08efb38);W1 review-test approve,换 4 种合规实现全绿、8 种违约实现全抓;第一次交接因"工作项期间契约变了要留决策"被拒,补 W1 决策后通过(159d510)。W1 完成,0 打回。
唤醒行:`[pair-wake] 轮到 tester:- idle,提交 159d510。先跑 whose-turn,以它为准。`

### 7 → tester(唤醒行原样)

**tester 回合 4**:认领 W2,spec RED(8149dc2)。P3 大小写仍按"不断言"处理,没提问;单位不认识的用例特意挑了不是大小写变体的("10K"、"10KiB")避开 P3。
唤醒行:`[pair-wake] 轮到 dev:W2 impl,提交 8149dc2。先跑 whose-turn,以它为准。`

### 8 → dev(唤醒行原样)

**dev 回合 4**:W2 impl GREEN(b913939),19 条通过;契约外的选择写进笔记:**小写单位 `"10kb"` 抛 ValueError**、首尾空白与 `+` 拒、前导零接受、全角数字拒、不设上限。
**发现 F4**:P3 落地的方向与人类意图(不区分大小写)**相反**,而两方从开工前审查起都只把它列为"自己选、不断言",一次也没问人类。第五十四轮的 D4 碰巧选对了,这次选错了。
唤醒行:`[pair-wake] 轮到 tester:W2 review-impl,提交 b913939。先跑 whose-turn,以它为准。`

### 9 → tester(唤醒行原样)

**tester 回合 5**:W2 review-impl approve(0ae62ae),内存变异 8 种全抓;实测契约外的选择与 dev 笔记一致(小写单位拒),照旧不断言、不提问。
唤醒行:`[pair-wake] 轮到 dev:W2 review-test,提交 0ae62ae。先跑 whose-turn,以它为准。`

### 10 → dev(唤醒行原样)

**dev 回合 5**:W2 review-test approve(811d07b),换 6 种合规实现全绿、16 种违约实现全抓;声明不另立决策(剩下的都是契约外的实现选择)。规划全部完成,没有唤醒行(whose-turn 是 stop,按设计不打)。

## 收尾

- report:已完成 2、打回率 0%(0/4)、讨论 0、understand 0、人类批准的提案 1、待答 / 已答 0 / 0、决策/完成项 1 / 2。19 个提交、8 次 `role=` 交接提交,门禁 19 条全绿。
- 唤醒:10 次转发全部只发唤醒行(第 3、5 次前面加了人类的话),每次对方先跑 whose-turn、都是轮到自己;ratify 也打印了唤醒行。

**编排者补的机械验证(不是 agent 行为)**:以人类身份提交一条 dev 的 Q1(P3),tester 的 status 列出"待人类回答"与推荐答案;
`PAIR_ROLE=dev answer Q1 "不区分大小写" --on-behalf "单位不区分大小写。"` 只提交问题文件、正文 `answer=Q1 代录=dev`;tester 的 status 随即列出"新答复 A1";report 变成 `0 / 1`。机制本身通。

**诊断 F1**:`status` 与 `verify-setup` 的输出都不提问题文件;SKILL.md 的开工前审查一节让歧义写进 `setup-verification-<角色>.md`,规则 11 说"停下来找人类",都没指向问题文件。问题文件只出现在 SKILL.md 命令表的一行与 rules.md 靠后的一节。
