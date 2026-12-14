# -*- coding: utf-8 -*-
"""W102:`--contract-change` 引了问题文件时,粘着标点的 `A<n>` 一律拒绝。

契约「依据里粘着标点的 A」。

- 依据引了问题文件(路径整词或 `路径:行号`,同 W97),且有记号本身不是 `A<n>`、去掉首尾标点
  (非字母、非数字、非空白的字符)之后是 `A<n>`(如 `A3;`、`A1。`、`(A1)`、`A2,`)→ 拒绝交接,返回非零;
  文案点名这些记号,说明 `A<n>` 要单独成一个词、标点前加空格或去掉标点。
- 同一条依据里其余的 `A<n>` 都存在 → 照样拒绝。
- `A1 ;`(标点单独成词)、`A1` → 照旧。依据不引问题文件 → 照旧,不查。

场景沿用 `test_v1_answer_as_basis.py`:问题文件里 A1–A3 都已答,tester 在 spec 回合往契约里纯追加一句、当场留决策,
带 `--doc-reason` 与 `--contract-change` 交接。
"""

from harness import PairTestCase

QFILE = "docs/reviews/questions.md"
CONTRACT = "docs/CONTRACT.md"
NOTE = "docs/notes/W1.md"
ADDED = "\n**补充** 空输入时返回空字符串(见问题文件 A1–A3)。\n"


def qa(n):
    return ("\n## Q%d — 第 %d 个问题\n\n- 提问方: tester\n- 推荐答案: 照做\n- 理由: 契约没写\n"
            "\n## A%d — 按推荐答案:照做\n\n- 答复方: 人类\n" % (n, n, n))


QA = "# 待人类回答的问题\n" + "".join(qa(n) for n in (1, 2, 3))


class StuckBase(PairTestCase):

    def setUp(self):
        super().setUp()
        self.repo.write("docs/DECISIONS.md", "# 决策记录\n")
        self.repo.write(QFILE, QA)
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "人类先放决策记录,并提交 Q1–Q3 与 A1–A3")
        self.assertAccepted(self.repo.run("claim", "W1", role="tester"))
        self.repo.write("tests/W1")                     # spec 结束时必须 RED
        self.repo.write(CONTRACT, self.repo.read(CONTRACT) + ADDED)
        self.repo.append_decision(item="W1", title="空输入返回空串,依人类对 Q1–Q3 的答复")

    def handoff(self, basis):
        return self.repo.run("handoff", "写了 W1 的失败用例", "--doc-reason", "按人类答复补一句",
                             "--contract-change", basis, role="tester")

    def snapshot(self):
        return self.repo.commit_count(), self.repo.read(".pair/state.json")

    def assertStuckRefused(self, basis, *tokens):
        """被拒、什么都没动;文案点名每个粘着标点的记号,并说明标点。"""
        before = self.snapshot()
        r = self.handoff(basis)
        self.assertRefused(r, "拒绝交接 —— ", "标点")
        # 文案可能把整条依据原样回显 —— 去掉回显再找,点名才算数(只点名第一个的实现靠回显也能"含"到其余记号)。
        named = r.text.replace(basis, "")
        for t in tokens:
            self.assertIn(t, named, "文案要点名 %s(回显的原依据不算):\n%s" % (t, r.text))
        self.assertEqual(self.snapshot(), before, "拒绝时提交数与状态文件都不变")
        return r

    def assertPasses(self, basis):
        r = self.handoff(basis)
        self.assertAccepted(r)
        self.assertEqual(self.repo.state()["phase"], "impl")


class TestStuckRefused(StuckBase):

    def test_A1_A2_A3分号_其余都存在也拒绝_点名_A3分号(self):
        self.assertStuckRefused("%s A1 A2 A3;" % QFILE, "A3;")

    def test_只有_A1分号_拒绝_说明标点(self):
        self.assertStuckRefused("%s A1;" % QFILE, "A1;")

    def test_括号包着_拒绝(self):
        self.assertStuckRefused("%s (A1)" % QFILE, "(A1)")

    def test_逗号_拒绝(self):
        self.assertStuckRefused("%s A1 A2," % QFILE, "A2,")

    def test_中文句号_拒绝(self):
        self.assertStuckRefused("%s A1。" % QFILE, "A1。")

    def test_全角括号与书名号_拒绝(self):
        self.assertStuckRefused("%s （A1） 「A2」" % QFILE, "（A1）", "「A2」")

    def test_只有词首标点也拒绝(self):
        self.assertStuckRefused("%s A1 ;A2" % QFILE, ";A2")

    def test_下划线也算标点(self):
        self.assertStuckRefused("%s A1 _A2_" % QFILE, "_A2_")

    def test_两个粘着的都点名(self):
        self.assertStuckRefused("%s A1; A2;" % QFILE, "A1;", "A2;")

    def test_路径带行号时同样查(self):
        self.assertStuckRefused("%s:3 A1 A2;" % QFILE, "A2;")

    def test_点名不存在的_A9分号_也拒绝(self):
        self.assertStuckRefused("%s A1 A9;" % QFILE, "A9;")


class TestUnchanged(StuckBase):

    def test_标点单独成词_放行(self):
        self.assertPasses("%s A1 ;" % QFILE)

    def test_干净的_A1_放行(self):
        self.assertPasses("%s A1" % QFILE)

    def test_A1_A2_A3_放行(self):
        self.assertPasses("%s A1 A2 A3" % QFILE)

    def test_去掉标点后不是_A_n_的记号不在这条里(self):
        """`答复A2`、`a2;`、`A2b;` 去掉首尾标点后都不是 `A<n>`;其余点名的 A1 存在 → 照旧放行。"""
        self.assertPasses("%s A1 答复A2 a2; A2b;" % QFILE)

    def test_只有标点的记号不在这条里(self):
        self.assertPasses("%s A1 ;; ——" % QFILE)

    def test_依据不引问题文件_写_A1分号_照旧放行(self):
        self.repo.write(NOTE, "# W1\n\n按人类对 Q1 的答复补了契约一句。\n")
        self.assertPasses("%s A1;" % NOTE)
