# -*- coding: utf-8 -*-
"""W99:`report` 把以答复为依据的契约追加单列;"偏高"只按其余的判。

契约「report 依据答复单列」。

- 交接正文 `契约变更(已声明): <依据>` 一行,按空白切开后有记号等于问题文件路径(可带 `:行号`),
  且有 `A<n>` 记号(`^A\\d+$`)→ 算一次"依据答复"。
- `--contract-change` 一行的值照旧是全部次数对完成项的比率;判定只按**不依据答复**的次数:大于完成项数时标 `!  偏高`。
- 紧跟其后新增一行,标签 `  其中依据答复`,值是依据答复的次数(整数),判定列 `—`。

场景:两个工作项真走完(完成项 = 2),契约变更的交接用人类提交的空提交凑 —— `report` 只读提交正文
(同 `test_v1_report_understand.py` 的写法)。
"""

from test_v1_report import ReportBase

QFILE = "docs/reviews/questions.md"
CC = "--contract-change"
BASIS_ROW = "其中依据答复"
HIGH = "偏高"


class AnswerBasisBase(ReportBase):

    def setUp(self):
        super().setUp()
        self._cycle("W1")
        self._cycle("W2")
        self.n = 0

    def declare(self, basis, times=1):
        """一次带声明的交接:正文里那一行与 handoff 写的一致。"""
        for _ in range(times):
            self.n += 1
            self.repo.git("commit", "-q", "--allow-empty", "-m", "test: 带契约补充的交接 %d" % self.n,
                          "-m", "role=tester phase=spec -> impl item=X%d\n契约变更(已声明): %s" % (self.n, basis))

    def table(self):
        """返回 (--contract-change 的 (值, 判定), 紧跟着那一行的 (标签, 值, 判定))。"""
        r = self.repo.run("report", role="tester")
        self.assertEqual(r.code, 0, r)
        lines = r.out.splitlines()
        idx = [i for i, l in enumerate(lines) if l.split() and l.split()[0] == CC]
        self.assertEqual(len(idx), 1, r.out)
        cc = self._cells(lines[idx[0]])
        nxt = self._cells(lines[idx[0] + 1]) if idx[0] + 1 < len(lines) else ("", "", "")
        self.out = r.out
        return cc[1:], nxt

    @staticmethod
    def _cells(line):
        parts = [p for p in line.strip().split("  ") if p.strip()]
        parts = [p.strip() for p in parts]
        while len(parts) < 3:
            parts.append("")
        return parts[0], parts[1], " ".join(parts[2:])

    def assertBasis(self, n, high, total):
        (value, verdict), (label, bvalue, bverdict) = self.table()
        self.assertEqual(value, "%.0f%% (%d/2)" % (50.0 * total, total), "值照旧是全部次数对完成项:\n" + self.out)
        if high:
            self.assertIn(HIGH, verdict, self.out)
        else:
            self.assertNotIn(HIGH, verdict, self.out)
        self.assertEqual(label, BASIS_ROW, "紧跟在 --contract-change 之后:\n" + self.out)
        self.assertEqual(bvalue, str(n), self.out)
        self.assertEqual(bverdict, "—", self.out)


class TestCountsAnswerBasis(AnswerBasisBase):

    def test_四次都依据答复_不打偏高_单列为_4(self):
        self.declare("%s A1" % QFILE, times=4)
        self.assertBasis(4, high=False, total=4)

    def test_三次都不引问题文件_照旧偏高_单列为_0(self):
        self.declare("docs/reviews/contract-change-W1.md", times=3)
        self.assertBasis(0, high=True, total=3)

    def test_一次都没有时单列行也在_为_0(self):
        self.assertBasis(0, high=False, total=0)

    def test_路径带行号也算(self):
        self.declare("%s:12 A2" % QFILE, times=3)
        self.assertBasis(3, high=False, total=3)

    def test_记号顺序与前后的说明不影响(self):
        self.declare("A3 依据人类答复 %s 补一句" % QFILE, times=3)
        self.assertBasis(3, high=False, total=3)


class TestHighJudgedOnRest(AnswerBasisBase):
    """"偏高"只按不依据答复的次数判:同样 5 次,其余 3 次 > 2 偏高,其余 2 次不偏高。"""

    def test_依据答复_2_其余_3_偏高(self):
        self.declare("%s A1" % QFILE, times=2)
        self.declare("docs/DECISIONS.md", times=3)
        self.assertBasis(2, high=True, total=5)

    def test_依据答复_3_其余_2_不偏高(self):
        self.declare("%s A1" % QFILE, times=3)
        self.declare("docs/DECISIONS.md", times=2)
        self.assertBasis(3, high=False, total=5)


class TestNotAnswerBasis(AnswerBasisBase):
    """两个记号缺一个,或不是独立的记号,都不算 —— 照旧计入"偏高"。"""

    def test_只写问题文件路径_不写_A_不算(self):
        self.declare(QFILE, times=3)
        self.assertBasis(0, high=True, total=3)

    def test_只写_A_不写问题文件路径_不算(self):
        self.declare("A1 人类答过", times=3)
        self.assertBasis(0, high=True, total=3)

    def test_A_不是独立记号_不算(self):
        for basis in ("%s A1。" % QFILE, "%s a1" % QFILE, "%s 答复A1" % QFILE):
            self.declare(basis)
        self.assertBasis(0, high=True, total=3)

    def test_路径不是独立记号_不算(self):
        for basis in ("%s,A1" % QFILE, "见%s A1" % QFILE, "%s.bak A1" % QFILE):
            self.declare(basis)
        self.assertBasis(0, high=True, total=3)

    def test_引的是别的评审文件_不算(self):
        self.declare("docs/reviews/W1-review-impl.md A1", times=3)
        self.assertBasis(0, high=True, total=3)


class TestFollowsConfiguredQuestionsFile(AnswerBasisBase):
    """问题文件路径跟配置走。"""

    config = {"questions_file": "docs/reviews/待答.md"}

    def test_配置了别的问题文件_认配置的路径(self):
        self.declare("docs/reviews/待答.md A1", times=3)
        self.assertBasis(3, high=False, total=3)

    def test_配置了别的问题文件_默认路径不算(self):
        self.declare("%s A1" % QFILE, times=3)
        self.assertBasis(0, high=True, total=3)
