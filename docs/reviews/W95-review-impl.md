# W95 review-impl —— verify-setup 提交问题文件也过同一道校验

**裁决:通过(approve)。** 一行接入,位置对,文档两处跟上。

## 查过的地方

- **位置**:紧跟评审记录只追加检查之后、`state["setup_verified"] = True` 之前。
  - 再往下的 `save_executed`、`save_state`、`git add`/`commit` 都在它后面,拒绝时什么都没写。
  - 测试日志属于协议日志,不在判据里。
- **角色**:`try_resolve_role(root)[0]`,与下面记 `setup_verified_contract` 同一个来源。
  - 解析不出角色时传 `None`:新增 A 照样拒,新增 Q 因提问方对不上被拒。
  - 那种情形认领本来就过不去,不算开口子。
- **同一个函数**:没改 `_questions_guard`,文案"拒绝 verify-setup —— 问题文件 … 有问题",与另外四个入口同口径。
- **文档**:`command-reference` 第 5 节写明合规 Q 随这次提交落地,并指向"开工前审查查出要人类定的事就在这时写进问题文件"(衔接 W96);`protocol-spec` 的 verify-setup 表一行。

## 变异点

登记 2 个(`开工前校验问题_` 前缀),即契约列的两个:不查;放在写状态之后(整段挪到 `save_state` 之后)。`--only 开工前校验问题_` 2 个全抓。
