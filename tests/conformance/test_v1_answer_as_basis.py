# -*- coding: utf-8 -*-
"""W97:已答的问题可作契约纯追加的依据;`answer` 记下经谁转述。

契约「答复作契约依据与转述」。
- 带 `--contract-change` 的交接,依据里出现问题文件路径时,还要有至少一个 `A<n>`(按空白切开后的独立记号,大小写敏感),
  且每个点名的 `A<n>` 都在问题文件(工作区)里有 `## A<n>` 标题;否则拒绝,文案以 `拒绝交接 —— ` 开头,写出正确写法。
  依据不引问题文件 → 照旧,只要指向一个真实文件。
- `answer` 的 `--via "<转述者>"`:只配 `--on-behalf`;条目在 `- 原话:` 之后加 `- 转述: <转述者>`,提交正文第一行末尾加 ` 转述=<转述者>`
  (仍不含 `role=`)。没带 `--on-behalf` 却带 `--via`(含人类亲手录)→ 拒绝;`--via` 为空串 → 拒绝。

契约纯追加的写法沿用 `test_v1_contract_tiers.py`:tester 在 spec 回合往契约里加一行,当场留决策,带 `--doc-reason` 与 `--contract-change`。
"""

from harness import PairTestCase

QFILE = "docs/reviews/questions.md"
CONTRACT = "docs/CONTRACT.md"
NOTE = "docs/notes/W1.md"
QA = ("# 待人类回答的问题\n\n## Q1 — 空输入该返回什么\n\n- 提问方: tester\n- 推荐答案: 返回空串\n- 理由: 契约没写\n"
      "\n## A1 — 按推荐答案:返回空串\n\n- 答复方: 人类\n")
ADDED = "\n**补充** 空输入时返回空字符串(见问题文件 A1)。\n"


class BasisBase(PairTestCase):

    def setUp(self):
        super().setUp()
        self.repo.write("docs/DECISIONS.md", "# 决策记录\n")
        self.repo.write(QFILE, QA)
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "人类先放决策记录,并提交 Q1 与 A1")
        self.assertAccepted(self.repo.run("claim", "W1", role="tester"))
        self.repo.write("tests/W1")                     # spec 结束时必须 RED
        self.repo.write(CONTRACT, self.repo.read(CONTRACT) + ADDED)
        self.repo.append_decision(item="W1", title="空输入返回空串,依人类对 Q1 的答复")

    def handoff(self, basis):
        return self.repo.run("handoff", "写了 W1 的失败用例", "--doc-reason", "按人类答复补一句",
                             "--contract-change", basis, role="tester")

    def snapshot(self):
        return self.repo.commit_count(), self.repo.read(".pair/state.json")

    def assertRefusedClean(self, basis):
        before = self.snapshot()
        r = self.handoff(basis)
        self.assertRefused(r, "拒绝交接 —— ", "--contract-change")
        self.assertEqual(self.snapshot(), before, "拒绝时提交数与状态文件都不变")
        return r

    def assertAcceptedInto(self, basis):
        r = self.handoff(basis)
        self.assertAccepted(r)
        self.assertEqual(self.repo.state()["phase"], "impl")
        self.assertIn(ADDED.strip(), self.repo.git("show", "HEAD:%s" % CONTRACT).stdout.decode("utf-8"))


class TestBasisCitesAnswer(BasisBase):

    def test_依据点名问题文件与存在的_A1_放行(self):
        self.assertAcceptedInto("%s A1" % QFILE)

    def test_依据只写问题文件路径_被拒_文案写出正确写法(self):
        r = self.assertRefusedClean(QFILE)
        self.assertIn(QFILE, r.text)

    def test_点名的_A9_不存在_被拒(self):
        self.assertRefusedClean("%s A9" % QFILE)

    def test_点名的多个_A_里有一个不存在_被拒(self):
        self.assertRefusedClean("%s A1 A9" % QFILE)

    def test_A_记号大小写敏感_小写_a1_不算_被拒(self):
        self.assertRefusedClean("%s a1" % QFILE)

    def test_A_记号要独立_粘在别的字上不算_被拒(self):
        self.assertRefusedClean("%s 见A1" % QFILE)


class TestBasisWithoutQuestions(BasisBase):

    def test_依据是本回合的笔记_不引问题文件_照旧放行(self):
        self.repo.write(NOTE, "# W1\n\n按人类对 Q1 的答复补了契约一句。\n")
        self.assertAcceptedInto(NOTE)


class ViaBase(PairTestCase):

    def setUp(self):
        super().setUp()
        self.repo.write(QFILE, QA.split("\n## A1")[0] + "\n")
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "docs: 人类写的问题")

    def answer(self, *args, role="dev", env=None):
        return self.repo.run("answer", "Q1", *args, role=role, env=env)

    def snapshot(self):
        return self.repo.commit_count(), self.repo.read(QFILE)

    def entry(self):
        text = self.repo.read(QFILE)
        return text[text.index("## A1 — "):]

    def first_body_line(self):
        return self.repo.git("log", "-1", "--format=%b").stdout.decode("utf-8").strip("\n").split("\n", 1)[0]


class TestVia(ViaBase):

    def test_dev_代录带_via_条目在原话之后写转述_正文第一行带转述且不含_role(self):
        r = self.answer("可以", "--on-behalf", "可以", "--via", "编排器")
        self.assertAccepted(r)
        e = self.entry()
        self.assertIn("转述: 编排器", e)
        self.assertLess(e.index("原话: 可以"), e.index("转述: 编排器"), "转述写在原话之后")
        first = self.first_body_line()
        self.assertIn("转述=编排器", first)
        self.assertIn("代录=dev", first)
        self.assertNotIn("role=", first)

    def test_对照_不带_via_时没有转述(self):
        self.assertAccepted(self.answer("可以", "--on-behalf", "可以"))
        self.assertNotIn("转述", self.entry())
        self.assertNotIn("转述=", self.first_body_line())

    def test_dev_带_via_不带_on_behalf_被拒(self):
        before = self.snapshot()
        self.assertRefused(self.answer("可以", "--via", "编排器"))
        self.assertEqual(self.snapshot(), before)

    def test_人类亲手录带_via_被拒_提交数不变(self):
        before = self.snapshot()
        self.assertRefused(self.answer("可以", "--via", "编排器", role=None, env={"PAIR_ROLE": "human"}))
        self.assertEqual(self.snapshot(), before)

    def test_via_为空串_被拒(self):
        before = self.snapshot()
        self.assertRefused(self.answer("可以", "--on-behalf", "可以", "--via", ""))
        self.assertEqual(self.snapshot(), before)
