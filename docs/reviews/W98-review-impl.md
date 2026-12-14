# W98 review-impl —— 契约纯追加不作废对方的开工前校验

**裁决:打回(changes)。** 只有一处,其余都对。

## 要改的一处:讨论回合的交接不更新记账

- **契约**「契约纯追加与开工前校验」第四行:这个角色**成功交接(任何会产生交接提交的 `handoff`)**,把它的记账改成现在这一版。
- **现在**:记账只在 `.agents/skills/pair-protocol/scripts/pair.py:3536` 那一段更新。
  - 讨论阶段的交接在更早的 `.agents/skills/pair-protocol/scripts/pair.py:3081` 就转去 `discuss_handoff`(`pair.py:4040`)返回了,走不到那里。
  - 讨论回合的交接是会产生交接提交的 `handoff`(正文 `understand=reply role=dev` 这类)。
- **后果**:讨论期间对方纯追加了契约,这个角色在讨论里交接之后,记账还是旧的,`status` 每回合都重复打印那几行。
  - 契约变异点里"交接不更新记账(`status` 每回合重复打印)"说的正是这个现象。
- **实测**:idle 时人类纯追加,tester 开 understand,dev 在讨论回合交接 —— dev 的记账不等于新契约的 sha,`status` 还列那一句。
- **补的用例**(`--test-gap`):`test_v1_append_keeps_verification.py` 的 `TestDiscussTurnHandoffRestamps.test_讨论回合交接也把记账改成新契约`,现在是红的,原因正是记账没变。
- **建议**:把"纯追加 → 更新记账"抽成一个小函数,`cmd_handoff` 与 `discuss_handoff` 各调一次(后者在它自己的 `save_state` 之前)。

## 查过、没问题的

- `appended_contract_lines`:
  - `git cat-file blob <sha>` 读回旧版,读不到返回 None。
  - `difflib` 只要有一个非 equal 操作不是 insert 就返回 None。
  - 新增行 `lstrip()` 后按 `^#{1,6}\s` 判标题。
  - 行号是现在契约里的行号。
- `stale_verification`:在原有 `gap is None` 之后加两行,claim、idle 归属、W50、完成提示一处改全覆盖;锚点行没动。
- `status`:`stale` 为空才算新增行;最多 20 行、超出写"另有 N 行";写明下一次交接记账会更新。
- `verify-setup`:`store_contract_blob` 加在 W95 锚点段之后。
- 文档:`rules.md`、`command-reference` 第 5 节、`protocol-spec` §2 与 §5。

## 再审(4fa9758):通过

- `restamp_after_append` 抽出,`cmd_handoff` 原处调它,`discuss_handoff` 在 `save_state` 之前调一次,输出同一句说明(`RESTAMP_NOTE`)。
- `resume` 不调:它不是交接,契约写的是"会产生交接提交的 handoff",同意。
- `TestDiscussTurnHandoffRestamps` 转绿。
- 变异登记 6 个(`纯追加_` 前缀),全部被抓:删改也当纯追加、不查新增行标题、交接不更新记账、status 不打印新增行、讨论回合交接不更新记账、标题不去行首空白。
