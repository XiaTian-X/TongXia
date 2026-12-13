# -*- coding: utf-8 -*-
"""W95:`verify-setup` 提交问题文件也过同一道问题校验。

契约「verify-setup 过问题校验」。`verify-setup` 会把 `shared_paths` 下的改动一并提交,问题文件(缺省 `docs/reviews/questions.md`)
就在那里。它要在任何写盘之前对执行角色做与交接相同的问题校验(W92 的同一个函数):新增 `## A<n>`、Q 缺字段、编号重复、
提问方不是执行角色 → 拒绝,返回非零,状态文件与提交数不变。合规的新增 Q 随开工前校验的那一次提交落地。

执行角色用 dev(审查结论 `setup-verification-dev.md`);问题由人类先提交的场景用人类身份的普通 git 提交。
"""

from harness import PairTestCase, setup_report

QFILE = "docs/reviews/questions.md"
HEADER = "# 待人类回答的问题\n"


def q(n, asker, rec="保持现状", why="两种都说得通,要人类定", title="空输入该返回什么"):
    return "\n## Q%d — %s\n\n- 提问方: %s\n- 推荐答案: %s\n- 理由: %s\n" % (n, title, asker, rec, why)


def a(n, text="按推荐的来"):
    return "\n## A%d — %s\n\n- 答复方: 人类\n" % (n, text)


class VerifySetupQuestionsBase(PairTestCase):

    def human_commits(self, text):
        self.repo.write(QFILE, text)
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "docs: 人类写的问题")

    def append(self, text):
        old = self.repo.read(QFILE) if self.repo.exists(QFILE) else HEADER
        self.repo.write(QFILE, old + text)

    def snapshot(self):
        return self.repo.commit_count(), self.repo.read(".pair/state.json")

    def verify(self, role="dev"):
        self.repo.write("docs/reviews/setup-verification-%s.md" % role, setup_report("W1", "W2"))
        return self.repo.run("verify-setup", "--drafter", "other", role=role)

    def head_questions(self):
        return self.repo.git("show", "HEAD:%s" % QFILE).stdout.decode("utf-8")


class TestRefused(VerifySetupQuestionsBase):

    def test_新增_A1_被拒_输出指向_answer_状态与提交数不变(self):
        self.human_commits(HEADER + q(1, "dev"))
        self.append(a(1))
        before = self.snapshot()
        r = self.verify()
        self.assertRefused(r, "answer")
        self.assertEqual(self.snapshot(), before, "拒绝必须在写状态文件之前")

    def test_新增的_Q1_提问方是对方_被拒_输出含提问方(self):
        self.append(q(1, "tester"))
        before = self.snapshot()
        r = self.verify()
        self.assertRefused(r, "提问方")
        self.assertEqual(self.snapshot(), before)

    def test_新增的_Q_缺推荐答案_被拒(self):
        self.append("\n## Q1 — 空输入该返回什么\n\n- 提问方: dev\n- 理由: 要人类定\n")
        before = self.snapshot()
        r = self.verify()
        self.assertRefused(r, "推荐答案")
        self.assertEqual(self.snapshot(), before)

    def test_新增的_Q_编号与已有的重复_被拒(self):
        self.human_commits(HEADER + q(1, "dev"))
        self.append(q(1, "dev", title="另一个问题"))
        before = self.snapshot()
        r = self.verify()
        self.assertRefused(r, "Q1")
        self.assertEqual(self.snapshot(), before)

    def test_tester_执行时同样校验(self):
        self.human_commits(HEADER + q(1, "dev"))
        self.append(a(1))
        before = self.snapshot()
        self.assertRefused(self.verify(role="tester"), "answer")
        self.assertEqual(self.snapshot(), before)


class TestAccepted(VerifySetupQuestionsBase):

    def test_合规的_Q1_随开工前校验的提交落地(self):
        self.append(q(1, "dev"))
        r = self.verify()
        self.assertAccepted(r)
        self.assertIn("## Q1 — ", self.head_questions())

    def test_对照_没碰问题文件时照常通过(self):
        self.assertAccepted(self.verify())

    def test_对照_人类已提交的_A1_不回头查(self):
        self.human_commits(HEADER + q(1, "dev") + a(1))
        self.assertAccepted(self.verify())
