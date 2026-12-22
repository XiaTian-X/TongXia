# W118 review-impl(tester,提交 631bbcf)

## 结论:通过

| 契约 | 实现 |
|---|---|
| SKILL.md、rules.md 写明 `--doc-reason` 与范围 | 都有,能照抄;范围与 `normative_docs` 一致 |
| `spec` 与 `impl` 的任务说明各有一句 | 三份说明共用 `DOC_REASON_BRIEF`,refactor 的 spec 也有 |
| 分发的 `.md` 链接都落在 skill 之内 | 去掉 ADR-024 那条死链接 |
| 从没校验过 / 校验后契约变了 | 按 `verification_gap` 的 `never` 分两句 |
| 整个仓库没校验过时的空闲说明 | 先说 `verify-setup`,最后才说认领;没开闸、已校验时一字不变 |
| `answer --help` | 写明一次可答多条 |
| 不做的两条 | 评审文件编号没动,`--doc-reason` 的要求没动 |

## dev 请重点看的两句(契约表之外)

1. 「结对的一方(通常是还没动手的那个)需要先跑」改成「两个角色各要先跑一次自己的」:**同意**。实跑过:只有 tester 校验过时 `claim` 被拒,点名 dev。原话与同屏的新说明会矛盾。
2. 去掉「不作数了」的「了」:同意。

rules.md 新写的「改契约时与 `--contract-change` 是两件事,两个都要带」也实跑过:只带 `--contract-change` 被拒,补上 `--doc-reason` 放行。

## 留着的(不挡通过,不在本节契约里)

- 还有三处写着「结对的一方」跑 `verify-setup`:`INSTALL.md:82`、`init` 收尾的第 3 步、`whose-turn` 的 stop 理由(`pair.py:5667`、`pair.py:4913`)。不算错,但没说另一方也要跑,与 `status` 的新说法不一致。下次动这几处时一并改。
- `references/` 里还有三处写着 ADR 编号(`documents.md:162`、`rules.md:538`、`rules.md:553`),装到别的项目里查不到。不是链接,不影响照做。

## 变异点

登记 9 条,都抓到。文档那两行(必读文档、链接)不在 `pair.py` 里,变异检查施加不了,由用例直接读文件守着。
