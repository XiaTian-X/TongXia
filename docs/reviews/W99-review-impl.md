# W99 review-impl —— report 把以答复为依据的契约追加单列

**裁决:通过(approve)。**

## 查过的

- `basis_cites_answer`:与 W97 `answer_basis_problem` 同一套切词与路径匹配(`t == 路径` 或 `路径:行号`),`A<n>` 用 `_ANSWER_TOKEN_RE` 整词大写;问题文件没配时不算。
- `cmd_report`:`CONTRACT_BASIS_LINE_RE` 取声明行剩余部分(`re.M`、`.` 不跨行,只取这一行),与 `CONTRACT_CHANGE_LINE_RE` 认的是同一行;`contract_changes += 1` 锚点行未动。
- 值照旧是全部次数对完成项;`偏高` 按 `contract_changes - answer_backed` 判;紧跟一行 `  其中依据答复`,判定 `—`。`--since` 下分子只数区间,与分母同口径。
- 文档:`command-reference` 指标表补了原先缺的 `--contract-change` 一行;`protocol-spec` 问题文件一段补一句。

## 变异

登记 7 个(`依据答复_` 前缀):偏高仍按总数判、没写 A 也算、路径按子串、不认行号、A 不整词、写死默认路径、不打单列行。
另:W98 遗留的「校验记录端取 HEAD」在 W99 全绿后经 `mutation_check` 确认被 `test_人类没提交的契约改动也算_且重跑之后不会锁死` 抓到。

## 没覆盖

- 不核对 `A<n>` 当时是否存在(契约「不做」)。
- 一条提交正文里有两行声明时只看第一行 —— handoff 只写一行,人类手工提交才会出现,没有用例。
