# W91 review-impl —— `report` 单列 understand

**裁决:通过(approve)。** 三处改动与我 spec 时的参考实现同形。

## 查过的地方

- **计数**:只认主题 `understand:`、正文以 `understand=open ` 开头的提交。数法与 `discuss=open` 同形。
  讨论回合(`understand=reply`)与 `resume`(`understand=resume`)不算。
- **新行**:标签 `understand`,判定列 `—`,放在"讨论"之后。
- **问号**:条件改成 `not (discussions or understands or ratified)`。契约补充没有进条件。
- **"偏高"那一支原文不动**:只看讨论,已有锚点 `讨论频次_偏高不生效` 照旧匹配。
- **区间**:`understands` 在同一个循环里数,`--since` 的区间口径自然沿用。
- **文档**:`command-reference` 6.5 指标表加一行、改问号说明;开放条目 67 标 ✅。

## dev 不确定的那一条

本仓库的 `report` 从此显示 `understand 1`,问号消失。这是 #67 要的效果。路线图审计时双方都判过:问号该不该一直挂着,交给人类看报告时判断。不算缺陷。

## 契约没要求的事

没有。

## 变异点

登记契约列的 3 个(`report单列understand_` 前缀),`--only report单列understand_` 3 个全抓。

## 还没覆盖到的

- "偏高"误把 understand 算进去:用例没造 3 次以上的 understand,契约也没列。
