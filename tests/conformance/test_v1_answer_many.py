# -*- coding: utf-8 -*-
"""W100:`answer` 一次答多条推荐答案;`verify-setup` 报提交号。

契约「answer 多条与 verify-setup 提交号」。

- `answer Q<a> Q<b> … --recommended`(可带 `--on-behalf`、`--via`,规则同单条):第一个之后的位置参数都必须是 `Q<n>`。
  **先全部校验**(存在、未答、有推荐答案、编号不重复),任一不合格 → 整条拒绝,问题文件与提交数都不变。
- 全部合格:按命令里的顺序各追加 `## A<n> — 按推荐答案:<推荐答案>`,条目内容与单条一样;**一次提交**,只提交问题文件;
  主题 `chore(pair): 人类答复 Q<a>、Q<b>…`;正文第一行 `answer=Q<a>,Q<b>,… 代录=<角色或 ->`(带 `--via` 末尾加 ` 转述=<转述者>`),不含 `role=`。
- 多个 `Q<n>` 不带 `--recommended` → 拒绝,什么都不写。只有一个 `Q<n>` → 与现在一样(由 `test_v1_answer.py` 守)。
- `verify-setup` 产生了提交 → 输出多一行 `  提交: <短 sha> <主题>`(与 `handoff` 同格式);没有提交时不打印。

问题由人类直接提交(W92:人类直接提交不管),所以 Q4 可以没有推荐答案。
"""

from harness import PairTestCase, VERIFY_OK, setup_report

QFILE = "docs/reviews/questions.md"
HUMAN = {"PAIR_ROLE": "human"}
REC = {1: "返回空串", 2: "抛 ValueError", 3: "保留原顺序"}


def question(n, rec=True):
    lines = ["## Q%d — 第 %d 个问题" % (n, n), "", "- 提问方: dev"]
    if rec:
        lines.append("- 推荐答案: %s" % REC[n])
    lines.append("- 理由: 契约两种读法都容得下")
    return "\n".join(lines) + "\n"


QUESTIONS = "# 待人类回答的问题\n\n" + "\n".join(question(n) for n in (1, 2, 3)) + "\n" + question(4, rec=False)


class ManyBase(PairTestCase):

    def setUp(self):
        super().setUp()
        self.repo.write(QFILE, QUESTIONS)
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "docs: 人类写的问题")

    def answer(self, *args, role=None, env=HUMAN):
        return self.repo.run("answer", *args, role=role, env=env)

    def snapshot(self):
        return self.repo.commit_count(), self.repo.read(QFILE)

    def assertRefusedClean(self, r, before):
        self.assertRefused(r)
        self.assertEqual(self.snapshot(), before, "被拒之后不该写盘、不该提交")

    def head_subject(self):
        return self.repo.git("log", "-1", "--format=%s").stdout.decode("utf-8").strip()

    def head_first_line(self):
        body = self.repo.git("log", "-1", "--format=%b").stdout.decode("utf-8").strip("\n")
        return body.split("\n", 1)[0]

    def head_files(self):
        out = self.repo.git("show", "--name-only", "--format=", "HEAD").stdout.decode("utf-8")
        return [ln for ln in out.splitlines() if ln.strip()]

    def entry(self, n):
        """`## A<n>` 那一条,到下一个 `## ` 为止。"""
        text = self.repo.read(QFILE)
        i = text.index("## A%d — " % n)
        j = text.find("\n## ", i + 1)
        return (text[i:] if j < 0 else text[i:j + 1]).rstrip("\n") + "\n"


class TestHumanAnswersMany(ManyBase):

    def test_人类一次答三条_三个条目_一次提交_主题与正文第一行(self):
        before = self.repo.commit_count()
        self.assertAccepted(self.answer("Q1", "Q2", "Q3", "--recommended"))
        for n in (1, 2, 3):
            e = self.entry(n)
            self.assertEqual(e.splitlines()[0], "## A%d — 按推荐答案:%s" % (n, REC[n]))
            self.assertIn("- 答复方: 人类", e)
            self.assertNotIn("代录", e)
        self.assertEqual(self.repo.commit_count(), before + 1, "一次提交")
        self.assertEqual(self.head_files(), [QFILE])
        self.assertEqual(self.head_subject(), "chore(pair): 人类答复 Q1、Q2、Q3")
        first = self.head_first_line()
        self.assertTrue(first.startswith("answer=Q1,Q2,Q3 "), first)
        self.assertIn("代录=-", first)
        self.assertNotIn("role=", first)

    def test_条目按命令里的顺序追加(self):
        self.assertAccepted(self.answer("Q3", "Q1", "--recommended"))
        text = self.repo.read(QFILE)
        self.assertLess(text.index("## A3 — "), text.index("## A1 — "))
        self.assertNotIn("## A2 — ", text)
        self.assertEqual(self.head_subject(), "chore(pair): 人类答复 Q3、Q1")
        self.assertTrue(self.head_first_line().startswith("answer=Q3,Q1 "), self.head_first_line())

    def test_条目内容与单条一样(self):
        """同一份问题,单条答 Q1 与多条里的 A1 逐字一样。"""
        self.assertAccepted(self.answer("Q1", "Q2", "--recommended"))
        many = self.entry(1)
        self.repo.git("reset", "-q", "--hard", "HEAD~1")
        self.assertAccepted(self.answer("Q1", "--recommended"))
        self.assertEqual(self.entry(1), many)

    def test_答完的问题之后不再能答(self):
        self.assertAccepted(self.answer("Q1", "Q2", "--recommended"))
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q2", "--recommended"), before)


class TestRefusedWhole(ManyBase):
    """任一不合格整条拒绝 —— 不合格的放在最后,先写前面的实现就会留下 A1、A2。"""

    def test_其中一条已答_整条拒绝(self):
        self.assertAccepted(self.answer("Q2", "--recommended"))
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "Q2", "Q3", "--recommended"), before)

    def test_最后一条已答_整条拒绝_前面的也不写(self):
        self.assertAccepted(self.answer("Q3", "--recommended"))
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "Q2", "Q3", "--recommended"), before)

    def test_最后一条不存在_整条拒绝(self):
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "Q2", "Q9", "--recommended"), before)

    def test_最后一条没有推荐答案_整条拒绝(self):
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "Q2", "Q4", "--recommended"), before)

    def test_编号重复_整条拒绝(self):
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "Q2", "Q1", "--recommended"), before)

    def test_后面的位置参数不是_Q_记号_整条拒绝(self):
        before = self.snapshot()
        for extra in ("可以", "Q", "Q2x", "A2"):
            self.assertRefusedClean(self.answer("Q1", extra, "--recommended"), before)

    def test_多条不带_recommended_带文字_被拒(self):
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "Q2", "可以"), before)

    def test_多条不带_recommended_不带文字_被拒(self):
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "Q2"), before)

    def test_agent_多条不带_on_behalf_被拒(self):
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "Q2", "--recommended", role="dev", env=None), before)

    def test_多条带_via_不带_on_behalf_被拒(self):
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "Q2", "--recommended", "--via", "编排器"), before)

    def test_问题文件有未提交改动_多条被拒(self):
        self.repo.write(QFILE, self.repo.read(QFILE) + "\n人类还在改。\n")
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "Q2", "--recommended"), before)


class TestAgentRelaysMany(ManyBase):

    def test_dev_带_on_behalf_与_via_多条_每个条目有原话与转述(self):
        r = self.answer("Q1", "Q2", "--recommended", "--on-behalf", "Q1 Q2 按推荐的来",
                        "--via", "编排器", role="dev", env=None)
        self.assertAccepted(r)
        for n in (1, 2):
            e = self.entry(n)
            self.assertEqual(e.splitlines()[0], "## A%d — 按推荐答案:%s" % (n, REC[n]))
            self.assertIn("由 dev 代录", e)
            self.assertIn("- 原话: Q1 Q2 按推荐的来", e)
            self.assertIn("- 转述: 编排器", e)
            self.assertLess(e.index("- 原话: "), e.index("- 转述: "))
        first = self.head_first_line()
        self.assertTrue(first.startswith("answer=Q1,Q2 "), first)
        self.assertIn("代录=dev", first)
        self.assertTrue(first.endswith(" 转述=编排器"), first)
        self.assertNotIn("role=", first)

    def test_tester_代录不带_via_正文没有转述(self):
        self.assertAccepted(self.answer("Q2", "Q3", "--recommended", "--on-behalf", "都按推荐",
                                        role="tester", env=None))
        first = self.head_first_line()
        self.assertTrue(first.startswith("answer=Q2,Q3 "), first)
        self.assertIn("代录=tester", first)
        self.assertNotIn("转述", first)
        self.assertNotIn("转述", self.entry(2))


class TestVerifySetupPrintsCommit(PairTestCase):

    REPORT = "docs/reviews/setup-verification-tester.md"

    def verify(self):
        r = self.repo.run(*VERIFY_OK, role="tester")
        self.assertAccepted(r)
        return r

    def commit_lines(self, r):
        return [ln for ln in r.out.splitlines() if ln.startswith("  提交: ")]

    def test_有提交时打印短_sha_与主题_与_handoff_同格式(self):
        self.repo.write(self.REPORT, setup_report("W1", "W2"))
        before = self.repo.commit_count()
        r = self.verify()
        self.assertEqual(self.repo.commit_count(), before + 1, "前提:这次 verify-setup 产生了提交")
        short = self.repo.git("rev-parse", "--short", "HEAD").stdout.decode("utf-8").strip()
        oneline = self.repo.git("log", "-1", "--oneline").stdout.decode("utf-8").strip()
        self.assertIn(short, r.out)
        self.assertEqual(self.commit_lines(r), ["  提交: %s" % oneline], r.out)

    def test_没有提交时不打印(self):
        self.repo.write(self.REPORT, setup_report("W1", "W2"))
        self.verify()
        before = self.repo.commit_count()
        r = self.verify()
        self.assertEqual(self.repo.commit_count(), before, "前提:第二次什么都没变,不产生提交")
        self.assertEqual(self.commit_lines(r), [], r.out)
