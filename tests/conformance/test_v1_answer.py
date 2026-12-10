# -*- coding: utf-8 -*-
"""W93:`answer` —— 人类销账,或 agent 标明代录。

契约「answer 销账与代录」。`answer Q<n> "<答复>"` 或 `answer Q<n> --recommended`(两者必须且只能给一个)。
`PAIR_ROLE=human` 直接录;`tester`/`dev` 必须带非空的 `--on-behalf "<人类原话>"`;其他值或没设 → 拒绝。
先查:问题文件已提交且工作区无改动、`Q<n>` 存在、还没有 `## A<n>`。写入 `## A<n> — <答复>` 与 `- 答复方:`(代录时再加 `- 原话:`),
只提交问题文件;主题 `chore(pair): 人类答复 Q<n>`,正文第一行 `answer=Q<n> 代录=<角色>`(人类亲手录时 `代录=-`),不含 `role=`。不受回合与阶段限制。

问题由人类直接提交(W92:人类直接提交不管)。
"""

from harness import PairTestCase

QFILE = "docs/reviews/questions.md"
HUMAN = {"PAIR_ROLE": "human"}
REC = "返回空串"
Q1 = "# 待人类回答的问题\n\n## Q1 — 空输入该返回什么\n\n- 提问方: dev\n- 推荐答案: %s\n- 理由: 两种读法契约都容得下\n" % REC


class AnswerBase(PairTestCase):

    def setUp(self):
        super().setUp()
        self.repo.write(QFILE, Q1)
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "docs: 人类写的问题")

    def answer(self, *args, role=None, env=HUMAN):
        return self.repo.run("answer", *args, role=role, env=env)

    def as_agent(self, role, *args):
        return self.repo.run("answer", *args, role=role)

    def snapshot(self):
        return self.repo.commit_count(), self.repo.read(QFILE)

    def assertRefusedClean(self, r, before, *needles):
        self.assertRefused(r, *needles)
        self.assertEqual(self.snapshot(), before, "被拒之后不该写盘、不该提交")

    def head_files(self):
        out = self.repo.git("show", "--name-only", "--format=", "HEAD").stdout.decode("utf-8")
        return [ln for ln in out.splitlines() if ln.strip()]

    def head_subject(self):
        return self.repo.git("log", "-1", "--format=%s").stdout.decode("utf-8").strip()

    def head_body_first_line(self):
        body = self.repo.git("log", "-1", "--format=%b").stdout.decode("utf-8").strip("\n")
        return body.split("\n", 1)[0]

    def entry(self, n=1):
        text = self.repo.read(QFILE)
        i = text.index("## A%d — " % n)
        return text[i:]


class TestHumanAnswers(AnswerBase):

    def test_人类答复_追加_A1_答复方为人类_只提交问题文件_正文不含_role(self):
        r = self.answer("Q1", "可以")
        self.assertAccepted(r)
        e = self.entry()
        self.assertTrue(e.startswith("## A1 — 可以"), e)
        self.assertIn("答复方: 人类", e)
        self.assertNotIn("代录", e)
        self.assertEqual(self.head_files(), [QFILE])
        self.assertTrue(self.head_subject().startswith("chore(pair): 人类答复 Q1"), self.head_subject())
        first = self.head_body_first_line()
        self.assertIn("answer=Q1", first)
        self.assertIn("代录=-", first)
        self.assertNotIn("role=", first)

    def test_recommended_答复含推荐答案原文(self):
        self.assertAccepted(self.answer("Q1", "--recommended"))
        e = self.entry()
        self.assertIn("按推荐答案", e.splitlines()[0])
        self.assertIn(REC, e.splitlines()[0])

    def test_作废也用_answer(self):
        self.assertAccepted(self.answer("Q1", "作废:不再需要"))
        self.assertTrue(self.entry().startswith("## A1 — 作废:不再需要"))

    def test_答复与_recommended_同时给_被拒(self):
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "可以", "--recommended"), before)

    def test_答复与_recommended_都不给_被拒(self):
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1"), before)


class TestOnBehalf(AnswerBase):

    def test_dev_不带_on_behalf_被拒_文案说明只能代录(self):
        before = self.snapshot()
        self.assertRefusedClean(self.as_agent("dev", "Q1", "可以"), before, "on-behalf")

    def test_dev_带空的_on_behalf_被拒(self):
        before = self.snapshot()
        self.assertRefusedClean(self.as_agent("dev", "Q1", "可以", "--on-behalf", ""), before)

    def test_dev_带_on_behalf_代录_条目写明代录方与原话_正文代录等于_dev(self):
        r = self.as_agent("dev", "Q1", "--recommended", "--on-behalf", "按推荐的来")
        self.assertAccepted(r)
        e = self.entry()
        self.assertIn("由 dev 代录", e)
        self.assertIn("原话: 按推荐的来", e)
        self.assertEqual(self.head_files(), [QFILE])
        first = self.head_body_first_line()
        self.assertIn("代录=dev", first)
        self.assertNotIn("role=", first)

    def test_tester_代录也可以(self):
        self.assertAccepted(self.as_agent("tester", "Q1", "可以", "--on-behalf", "可以"))
        self.assertIn("由 tester 代录", self.entry())

    def test_PAIR_ROLE_是别的值_被拒(self):
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "可以", env={"PAIR_ROLE": "admin"}), before)

    def test_没设_PAIR_ROLE_被拒(self):
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "可以", env=None), before)

    def test_不受回合限制_spec_阶段_dev_也能代录(self):
        self.repo.advance_to("spec")
        self.assertAccepted(self.as_agent("dev", "Q1", "可以", "--on-behalf", "可以"))

    def test_ratify_不跟着放开_dev_跑_ratify_仍被拒(self):
        r = self.repo.run("ratify", "docs/proposals/x.md", "--on-behalf", "批了", role="dev")
        self.assertNotEqual(r.code, 0, r)
        r = self.repo.run("ratify", "docs/proposals/x.md", role="dev")
        self.assertRefused(r, "human")


class TestPreconditions(AnswerBase):

    def test_Q9_不存在_被拒(self):
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q9", "可以"), before, "Q9")

    def test_Q1_已答_再答被拒(self):
        self.assertAccepted(self.answer("Q1", "可以"))
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "改主意了"), before, "Q1")

    def test_问题文件工作区有改动_被拒(self):
        self.repo.write(QFILE, self.repo.read(QFILE) + "\n## Q2 — 还没提交的问题\n")
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "可以"), before)

    def test_问题文件还没提交_被拒(self):
        self.repo.git("rm", "-q", "--cached", QFILE)
        self.repo.git("commit", "-q", "-m", "docs: 撤出问题文件")
        before = self.snapshot()
        self.assertRefusedClean(self.answer("Q1", "可以"), before)

    def test_工作区另有未提交的文件_提交里没有它_它仍在工作区(self):
        self.repo.write("tests/草稿")
        self.assertAccepted(self.answer("Q1", "可以"))
        self.assertEqual(self.head_files(), [QFILE])
        self.assertTrue(self.repo.exists("tests/草稿"))
        status = self.repo.git("status", "--porcelain").stdout.decode("utf-8")
        self.assertIn("tests/", status)
