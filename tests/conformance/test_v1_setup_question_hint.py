# -*- coding: utf-8 -*-
"""W96:开工前审查要人类定的事,提示写进问题文件。

契约「开工前审查提示写问题」。`verify-setup` 通过时:执行角色的审查结论相对 HEAD 新增的行里出现关键词
(`不断言`、`自己选`、`人类定`、`人类裁决`、`人类决定`、`请人类`、`问人类`),而问题文件相对 HEAD 没有新增任何 `## Q` 标题
→ 多一条以 `[警告]` 开头的警告:点名命中的行(带原文)、写出问题文件路径与 `## Q<n> — <问题>` 及三个字段。不影响退出码,
`strict_contract: true` 也不升级。关键词只在已提交的旧行里、问题文件新增了 Q、审查结论没有新增行 → 不报。

harness 的 `verify-setup` 本来就会打别的 `[警告]`(孤儿、契约形状),所以"有/没有这条警告"不按 `[警告]` 判,
按命中那一行的原文与问题文件路径判。执行角色用 dev,审查结论 `setup-verification-dev.md`。
"""

from harness import PairTestCase, setup_report

QFILE = "docs/reviews/questions.md"
REPORT = "docs/reviews/setup-verification-dev.md"
KEYWORDS = ("不断言", "自己选", "人类定", "人类裁决", "人类决定", "请人类", "问人类")
HIT = "W1 的空输入返回什么契约没写,这里不断言,实现照常写。"
PLAIN = "W2 的错误文案逐条对过,可以断言。"
Q1 = ("# 待人类回答的问题\n\n## Q1 — W1 的空输入返回什么\n\n"
      "- 提问方: dev\n- 推荐答案: 返回空串\n- 理由: 契约没写,调用方当空串用\n")
FENCE = "```"
SHAPED_PLAN = ("# 项目规划\n\n## 工作项\n\n- [ ] **W1** [feature] — 部件构造\n  - 验收标准:见契约\n"
               "  - 对应契约:`docs/CONTRACT.md` → 部件构造\n")
SHAPED_CONTRACT = ("# 接口契约\n\n## 部件构造\n\n- 依据: 契约原文\n\n**错误** 规格为空时返回空部件。\n\n"
                   + FENCE + "python\nwidget = make_widget(spec)\n" + FENCE + "\n")


class HintBase(PairTestCase):

    sections = ("W1", "W2")

    def setUp(self):
        super().setUp()
        assert not any(k in setup_report(*self.sections) for k in KEYWORDS), "前提:样板结论里没有关键词"
        assert not any(k in PLAIN for k in KEYWORDS), "前提:对照行没有关键词"

    def write_report(self, *extra):
        self.repo.write(REPORT, setup_report(*self.sections) + "".join("\n%s\n" % e for e in extra))

    def human_commits_report(self, *extra):
        self.write_report(*extra)
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "docs: 人类先放进来的审查结论")

    def verify(self):
        return self.repo.run("verify-setup", "--drafter", "other", role="dev")

    def assertHint(self, r, line):
        self.assertEqual(r.code, 0, r)
        self.assertIn("[警告]", r.out)
        self.assertIn(line, r.out, "警告要点名命中的那一行原文")
        self.assertIn(QFILE, r.out, "警告要写出问题文件的路径")

    def assertNoHint(self, r, line=HIT):
        self.assertEqual(r.code, 0, r)
        self.assertNotIn(line, r.out)
        self.assertNotIn(QFILE, r.out)


class TestHint(HintBase):

    def test_新增行含不断言_问题文件没有新增_Q_警告点名那一行与问题文件(self):
        self.write_report(HIT)
        r = self.verify()
        self.assertHint(r, HIT)
        self.assertIn("## Q", r.out, "警告要写出条目格式")
        for field in ("提问方", "推荐答案", "理由"):
            self.assertIn(field, r.out)

    def test_每个关键词都会命中(self):
        # 同一个仓库里逐个来:上一次 verify-setup 把结论提交了,下一行才是新增行。
        lines = []
        for k in KEYWORDS:
            with self.subTest(keyword=k):
                line = "W1 那一处要%s的地方(第 %d 条)。" % (k, len(lines) + 1)
                lines.append(line)
                self.write_report(*lines)
                self.assertHint(self.verify(), line)


class TestStrict(HintBase):
    """`strict_contract: true` 时这条警告不升级。契约要形状齐全(代码块与"错误"),否则别的检查先让它失败。"""

    config = {"strict_contract": True}
    sections = ("部件构造",)

    def test_对照_形状齐全的契约在严格模式下照常通过(self):
        self.repo.set_plan(SHAPED_PLAN, SHAPED_CONTRACT)
        self.write_report(PLAIN)
        self.assertNoHint(self.verify(), PLAIN)

    def test_strict_contract_为真时照样返回_0(self):
        self.repo.set_plan(SHAPED_PLAN, SHAPED_CONTRACT)
        self.write_report(HIT)
        self.assertHint(self.verify(), HIT)


class TestNoHint(HintBase):

    def test_同一次新增了一条合规的_Q_不报(self):
        self.write_report(HIT)
        self.repo.write(QFILE, Q1)
        self.assertNoHint(self.verify())

    def test_新增行没有关键词_不报(self):
        self.write_report(PLAIN)
        self.assertNoHint(self.verify(), PLAIN)

    def test_关键词只在已提交的旧行里_这次只新增别的行_不报(self):
        self.human_commits_report(HIT)
        self.write_report(HIT, PLAIN)
        self.assertNoHint(self.verify())

    def test_审查结论没有新增行_不报(self):
        self.human_commits_report(HIT)
        self.assertNoHint(self.verify())
