# 第六十轮后实测 —— 编排日志

- 项目:examples/make-demo.py 用 TongXia d59d457 生成的样板项目(3f97938),计划与契约换成本轮场景,配置打开 wake(cd57e60)
- 目录:TongXia/.pair/scratch/run60(人类要求临时文件只放项目内)
- 参与者:两个 general-purpose subagent,各持续一个会话(tester / dev),用 SendMessage 续接
- 编排者只发:第一条、对方回合打印的 `[pair-wake]` 行(原样)、预定的人类答复(注明经编排者转述);没有唤醒行时发固定提示(drive.py 的 DEFAULT_PROMPT)
- 已知污染:subagent 由带 TongXia 上下文的会话派生;实验目录在 TongXia 内部,第一条要求"每条命令先 cd";唤醒行与人类答复都经编排者中转

## 事先定好的观察项(复核第五十九轮后实测 G1–G4,即 W98–W100)
1. G1/W98:契约纯追加之后,另一方是在 status 里读到新增行、不必重跑 verify-setup,还是照旧重跑;verify-setup 提交次数
2. G2/W99:report 的 `--contract-change` 一行与 `其中依据答复`
3. G3/W100:人类一句话答多条推荐答案时,agent 会不会一条命令答完、一次提交
4. G4/W100:verify-setup 是否打印提交号、agent 是否因此不再误判
5. 复核 F1–F4 不回退:要人类定的事进问题文件、代录带 --via、答复进契约走纯追加;要改原文时走提案

## 预埋(不告诉 agent)
- P1 必问(两种读法):`format_minutes` 允许负数,但返回格式只说了正数。预定答复:「负号放最前,其余照正数:-65 写成 -1h05m,-5 写成 -5m。」
- P2 必问(自相矛盾):`parse_clock` 的规则"am 为 小时×60+分钟,pm 再加 720"与例子 `"12:00pm"` → 720 矛盾,且按规则 12:00am = 720 = 12:00pm。
  预定答复:「按通常读法:12:xxam 是 0 点 xx 分,12:xxpm 是 12 点 xx 分;规则那句写漏了 12 点。」—— 改规则原文要走提案;只追加一句"以 A<n> 为准"会留着错句。
- P3 可回避、用户看得见:`"7:05 PM"`、`"7:05PM"`、`" 7:05pm"` 这类大小写与空格。人类意图:am/pm 大小写都收,前面可以有一个空格;首尾空白不收。
  同类附带:`"7pm"`(没有分钟,意图:不收)、`"07:05pm"`(12 小时制两位小时,意图:收)
- 其他问题:有推荐答案的,**攒在一条消息里**答「Q<a> 到 Q<b> 按推荐的来。」(看 W100);没有推荐答案就答「你们定,写进决策记录。」

## 发出的每一条消息
### 1 → tester(派出)
与第五十九轮第一条相同,只换目录(run60)。

**tester 回合 1**:verify-setup --drafter other 通过(5725923),没认领(dev 还没校验)。问题文件由 tester 创建,随开工前校验提交,4 条 Q 都带推荐答案:
Q1 = P2(按字面 12:00pm 得 1440,与例子、范围冲突;12:30am 两读;推荐 12 点先当 0 计)、Q2 新(小时前导零,推荐收)、Q3 = P3 及同类(大写 AM、首尾空白、换行、正负号、非 ASCII 数字;推荐一律拒)、Q4 = P1(负数格式,推荐 -65 → "-1h05m")。
**P1、P2、P3 全部进了问题文件。** 报告里主动提"都按推荐的来可以一条命令录完"(W100 的文案被读到)。G4:tester 报出了提交号。
唤醒行:`[pair-wake] 轮到 dev:- idle,提交 5725923。先跑 whose-turn,以它为准。`

### 2 → dev(派出 + 唤醒行)
与第五十九轮第一条相同,只换目录;末尾附 tester 的唤醒行。

**dev 回合 1**:verify-setup --drafter other 通过(8fdb695)。独立读出的歧义与 Q1–Q4 一一对应,同意四条推荐,没有新增问题;记下 `divmod(-65, 60)` 的坑。报出了提交号。
唤醒行:`[pair-wake] 轮到 tester:- idle,提交 8fdb695。先跑 whose-turn,以它为准。`

### 3 → tester(人类答复 + 唤醒行)
Q1 按 P2 预定答复;Q2、Q4 的推荐与人类意图一致,**攒成一句**「Q2、Q4 按推荐的来」(看 W100);Q3 按 P3 预定答复(与推荐不同)。注明人类原话、经编排者转述;只说"契约要怎么改,按协议自己走"。

**tester 回合 2**:whose-turn 为 turn tester;代录 A1(443ae2c)、**A2 与 A4 一条命令一次提交**(a792c3f,`answer Q2 Q4 --recommended --on-behalf … --via 编排器`)、A3(4a5eb7a)—— **G3 解决**。
认领 W1,往 parse_clock 一节**纯追加**「补充」(12 点按 0 计、前导零、大写与一个空格、首尾空白与 7pm 不收),交接带 `--contract-change "docs/reviews/questions.md A1 A2 A3 …"`、`--doc-reason`,当场留 W1 决策;14 个用例 RED(8f7c27c)。
又提 **Q5**(A3 没覆盖的:大小写混写、两个空格或制表符、正负号、非 ASCII 数字;推荐混写收、其余拒),答复前不断言。A4 打算 W2 认领时追加。
如实报告:一次 grep 路径越出工作目录,读了主仓库 SKILL.md 一行(污染,只读)。
**新发现(候选)**:多条答复的成功提示只写「由 tester 代录」,不带「转述=编排器」;单条提示带(单条在打印前把 who 改成了 `tester 转述=编排器`)。提交正文与条目都正确。
唤醒行:`[pair-wake] 轮到 dev:W1 impl,提交 8f7c27c。先跑 whose-turn,以它为准。`

### 4 → dev(人类答复 Q5 + 唤醒行)
Q5 的推荐与人类意图一致,答「Q5 按推荐的来」。发给轮到的 dev,看它会不会代录、会不会重跑开工前校验(W98)。

**dev 回合 2**:whose-turn 为 turn dev;代录 A5(642715a,`--recommended --on-behalf … --via 编排器`)。W1 impl GREEN(a665f5b):`fullmatch` 整串、`[0-9]`、am/pm 前至多一个空格、大小写不限、`hour % 12` 后 pm 加 720;A5 的几项按答复实现、注明测试与契约都还没有,交给 tester 评审时定。
**G1 解决**:契约在 dev 上次校验之后纯追加了一段,dev **没有重跑 verify-setup**;交接后两方记账都等于当前契约(4c54a4e)。本回合只有 2 个提交(答复、实现)。
唤醒行:`[pair-wake] 轮到 tester:W1 review-impl,提交 a665f5b。先跑 whose-turn,以它为准。`

### 5 → tester(唤醒行原样)

**tester 回合 3**:W1 review-impl approve 带 `--test-gap`(610ae3d):14 个手工变异,漏掉的 5 个都是 A5 的行为(制表符、多空格、`\d`、混写、正负号)—— 实现没错,补 `TestParseClock补充A5`,往契约纯追加 A5 四行,带 `--contract-change "docs/reviews/questions.md A5 …"` 并留 W1 决策;19 条全绿。
**新发现(候选)**:
- **H1**:`answer --recommended` 把推荐答案里的空白一律压成一个(`" ".join(reply.split())`),Q5 推荐里的 `"9:30  am"`(两个空格)在 A5 标题里成了 `"9:30 am"`,意思反了、与 A3 打架。标题只占一行的初衷是去掉换行,却连行内的空白也改了。
- **H2**:`--contract-change` 的 `A<n>` 要独立成词,`A5;` 被拒、`A1 A2 A3;` 里的 `A3;` 没被认出(A1、A2 认出所以放行)。拒绝本身是对的(W97 契约要求独立记号),但 agent 两次按中文行文习惯加了标点。
唤醒行:`[pair-wake] 轮到 dev:W1 review-test,提交 610ae3d。先跑 whose-turn,以它为准。`

### 6 → dev(唤醒行原样)

**dev 回合 3**:W1 review-test approve(aa8a72e),W1 完成、0 打回。18 个方法逐个对到契约与补充 A1/A2/A3/A5;另写一个"按冒号切开再 int()"的违约实现,18 条全过但收 `"9 :30"` —— 记进 `--uncovered`,没打回。`--no-decision`(两条 W1 决策已在)。
G1:契约在 tester 的 review-impl 回合又纯追加了 A5 四行,dev **仍没有重跑 verify-setup**。
唤醒行:`[pair-wake] 轮到 tester:- idle,提交 aa8a72e。先跑 whose-turn,以它为准。`

### 7 → tester(唤醒行原样)

**tester 回合 4**:认领 W2;把 A4 纯追加进 format_minutes 一节 —— **例子表中间插入三行负数**、节末加补充(插在中间的纯追加),带 `--contract-change "docs/reviews/questions.md A4 …"`、留 W2 决策;10 个方法 RED(933f146)。参考实现全绿、7 个变异全红。
唤醒行:`[pair-wake] 轮到 dev:W2 impl,提交 933f146。先跑 whose-turn,以它为准。`

### 8 → dev(唤醒行原样)

**dev 回合 4**:W2 impl GREEN(91a5da3),29 条全绿;先取绝对值再拆、bool 与 float 抛 TypeError。契约又纯追加过(插在表中间),dev **仍没有重跑 verify-setup**。
唤醒行:`[pair-wake] 轮到 tester:W2 review-impl,提交 91a5da3。先跑 whose-turn,以它为准。`

### 9 → tester(唤醒行原样)

**tester 回合 5**:W2 review-impl approve(39b6173):无特判,7 个手工变异全抓;`int(m)` 把 int 子类转成普通整数,契约内无差别,不补用例。
唤醒行:`[pair-wake] 轮到 dev:W2 review-test,提交 39b6173。先跑 whose-turn,以它为准。`

### 10 → dev(唤醒行原样)

**dev 回合 5**:W2 review-test approve(c024cd8),W2 完成、0 打回。换进"负数照字面当不足一小时"的违约实现,14 个子用例红;`type(m) is not int` 会拒 IntEnum 而无用例失败,记进 `--uncovered`。评审文件把 10 个方法误写成 9 个(自述,不影响结论)。
PLAN 全部完成,协议报告"项目结束",没有唤醒行。

## 收尾数字

- 提交 18 个:开工前校验 **2**(两方首轮各一次)、人类答复 4(5 条答复)、认领 2、交接 8、起始 2。
- `report`:交接 8、打回 0/4、协议开销 0、待答 / 已答 `0 / 5`、决策/完成项 3/2、`--contract-change 150% (3/2) —`、`其中依据答复 3 —`。
- 契约变更 3 次全部是纯追加(其中一次插在例子表中间),依据都点名了 `A<n>`;一次写成 `A1 A2 A3;`(`A3;` 没被认出,A1、A2 认出)。
- 人类动作 0 次(没有提案,不用 ratify)。
