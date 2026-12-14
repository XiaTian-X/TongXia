# W100 review-impl —— answer 一次答多条推荐答案;verify-setup 报提交号

**裁决:打回(changes)。** 代码没问题,缺的是 PLAN 验收标准③里的两处文档。

## 要补的

PLAN W100 验收标准③:"`command-reference`、`protocol-spec`、**SKILL.md 命令表**跟上;**开放条目 74–77 标 ✅**"。

1. `.agents/skills/pair-protocol/SKILL.md:52` 命令表 `answer Q<n>` 那一行没动 —— 没写多条 `--recommended` 一次答。
   (这次改的是 `references/rules.md`,不是 SKILL.md。)
2. `docs/improvements.md:2165`、`:2170`、`:2175`、`:2180` 的开放条目 74–77 都还没标 `✅ 已解决(第六十轮 W98/W99/W100)`。
   第五十九轮 W97 在实现回合把 72、73 标上了(`docs/improvements.md:2155`、`:2160`),同一个做法。

两个文件都在 dev 的路径里。不需要补用例。

## 查过、没问题的

- 分流:身份与 `--via` 校验之后,带 `--recommended` 且还有位置参数 → `_answer_many`;不带而位置参数里有 `Q<n>` → 拒绝;单条路径没动。
- `_answer_many`:非 `Q<n>` 参数、重号(`Q1 q1` 也算重号)、问题文件脏都在写盘前拒;逐条问题**收齐后**一并报、整条拒绝;
  全部合格才一次 `write_text`、一次 `commit`、只提交问题文件;条目拼法与单条一致;主题 `、` 分隔,正文第一行 `answer=Q1,Q2 代录=…[ 转述=…]`、不含 `role=`。
- `verify-setup`:只在 commit 分支里打印 `  提交: ` + `git log -1 --oneline`,与 `handoff` 同格式;没提交走 else 不打。
- `command-reference` §4.8 与 §5、`protocol-spec`、`rules.md` 写得对。

## 再审(fa429bb):通过

- SKILL.md 命令表 `answer` 一行写了 `answer Q4 Q5 Q6 --recommended` 一次答多条、写文字答复的一次一条。
- `docs/improvements.md` 开放条目 74–77 标了 ✅(74 → W98,75 → W99,76、77 → W100)。
- 变异登记 6 个,全部被抓:部分写入、多条不带推荐也放行、不查重号、丢转述、缺推荐也放行、开工前校验不打提交号。
  "一条一提交"不好写成单行替换,没登记;spec 回合的探针抓到过(见笔记)。
