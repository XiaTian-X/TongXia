# -*- coding: utf-8 -*-
"""W101:`answer` 只去换行,保留答复与原话里的行内空白;多条的提示带转述。

契约「答复保留原文空白」。

- `## A<n> — <答复>` 标题(文字答复或 `按推荐答案:<推荐答案>`,单条与多条)与 `- 原话:` 行:只把换行
  (`str.splitlines()` 认的那些)换成一个空格、去掉首尾空白;**行内的空格与制表符原样保留**。
- 提交正文里的 `答复: …` / `答复 Q<n>: …` 与标题里的答复文字相同。
- 多条带 `--via` 成功时,提示与单条同写法:`(由 <角色> 代录 转述=<转述者>)`。`--via` 的值照旧按空白归一。

"推荐答案跨两行"是问题文件里的字段续行,`parse_question_fields` 把续行 `strip()` 后用一个空格接上;
换行替换本身用文字答复与 `--on-behalf` 里带换行的参数测。
"""

import re

from harness import PairTestCase

QFILE = "docs/reviews/questions.md"
HUMAN = {"PAIR_ROLE": "human"}
TAB = chr(0x09)
LS = chr(0x2028)                  # LINE SEPARATOR:str.splitlines() 认它是行边界
REC1 = "9:30  am"                 # 两个空格
REC2 = "上午" + TAB + "九点"

QUESTIONS = """# 待人类回答的问题

## Q1 — 几点开会

- 提问方: dev
- 推荐答案: %s
- 理由: 两种读法都容得下

## Q2 — 用什么分隔

- 提问方: dev
- 推荐答案: %s
- 理由: 原样保留制表符

## Q3 — 推荐答案写了两行

- 提问方: dev
- 推荐答案: 第一段
  第二段
- 理由: 续行

## Q4 — 文字答复

- 提问方: dev
- 推荐答案: 随便
- 理由: 用来写文字答复
""" % (REC1, REC2)


class WhitespaceBase(PairTestCase):

    def setUp(self):
        super().setUp()
        self.repo.write(QFILE, QUESTIONS)
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "docs: 人类写的问题")

    def answer(self, *args, role=None, env=HUMAN):
        r = self.repo.run("answer", *args, role=role, env=env)
        self.assertAccepted(r)
        return r

    def title(self, n):
        for line in self.repo.read(QFILE).splitlines():
            if line.startswith("## A%d — " % n):
                return line[len("## A%d — " % n):]
        self.fail("没有 ## A%d:\n%s" % (n, self.repo.read(QFILE)))

    def field(self, n, name):
        text = self.repo.read(QFILE)
        i = text.index("## A%d — " % n)
        j = text.find("\n## ", i + 1)
        for line in (text[i:] if j < 0 else text[i:j]).splitlines():
            if line.startswith("- %s: " % name):
                return line[len("- %s: " % name):]
        self.fail("A%d 里没有 %s" % (n, name))

    def body(self):
        return self.repo.git("log", "-1", "--format=%b").stdout.decode("utf-8")

    def body_lines(self):
        return self.body().splitlines()


class TestRecommendedKeepsSpaces(WhitespaceBase):

    def test_单条推荐答案保留两个空格_正文答复行相同(self):
        self.answer("Q1", "--recommended")
        self.assertEqual(self.title(1), "按推荐答案:" + REC1)
        self.assertIn("答复: 按推荐答案:" + REC1, self.body_lines())

    def test_单条推荐答案保留制表符(self):
        self.answer("Q2", "--recommended")
        self.assertEqual(self.title(2), "按推荐答案:" + REC2)

    def test_多条推荐答案保留空白_正文每条答复行相同(self):
        self.answer("Q1", "Q2", "--recommended")
        self.assertEqual(self.title(1), "按推荐答案:" + REC1)
        self.assertEqual(self.title(2), "按推荐答案:" + REC2)
        lines = self.body_lines()
        self.assertIn("答复 Q1: 按推荐答案:" + REC1, lines)
        self.assertIn("答复 Q2: 按推荐答案:" + REC2, lines)

    def test_推荐答案跨两行_标题只占一行_两段之间一个空格(self):
        self.answer("Q3", "--recommended")
        self.assertEqual(self.title(3), "按推荐答案:第一段 第二段")

    def test_多条里推荐答案跨两行也一样(self):
        self.answer("Q3", "Q1", "--recommended")
        self.assertEqual(self.title(3), "按推荐答案:第一段 第二段")


class TestTextAnswerOnlyNewlines(WhitespaceBase):
    """文字答复:换行换成一个空格,其余空白原样,去首尾。"""

    def check(self, given, expected):
        self.answer("Q4", given)
        self.assertEqual(self.title(4), expected)
        self.assertIn("答复: " + expected, self.body_lines())

    def test_行内两个空格保留(self):
        self.check("可以  就这样", "可以  就这样")

    def test_一个换行换成一个空格(self):
        self.check("第一行\n第二行", "第一行 第二行")

    def test_CRLF_是一个换行_换成一个空格(self):
        self.check("第一行\r\n第二行", "第一行 第二行")

    def test_splitlines_认的行分隔符也换成空格(self):
        self.check("第一行" + LS + "第二行", "第一行 第二行")

    def test_连续两个换行得两个空格(self):
        self.check("前\n\n后", "前  后")

    def test_换行前的空格保留(self):
        self.check("前  \n后", "前   后")

    def test_去首尾空白(self):
        self.check("  \n可以" + TAB + "就这样 \n ", "可以" + TAB + "就这样")

    def test_标题只占一行_后面的条目照常解析(self):
        self.answer("Q4", "第一行\n## 第二行")
        text = self.repo.read(QFILE)
        self.assertEqual(sum(1 for l in text.splitlines() if l.startswith("## A4 — ")), 1)
        self.assertNotIn("\n## 第二行", text)


class TestOnBehalfKeepsSpaces(WhitespaceBase):

    def test_单条原话保留两个空格(self):
        self.answer("Q1", "--recommended", "--on-behalf", "Q1  按推荐的来", role="dev", env=None)
        self.assertEqual(self.field(1, "原话"), "Q1  按推荐的来")

    def test_多条原话保留两个空格(self):
        self.answer("Q1", "Q2", "--recommended", "--on-behalf", "Q1  Q2 按推荐的来", role="dev", env=None)
        self.assertEqual(self.field(1, "原话"), "Q1  Q2 按推荐的来")
        self.assertEqual(self.field(2, "原话"), "Q1  Q2 按推荐的来")

    def test_原话里的换行换成一个空格_去首尾(self):
        self.answer("Q4", "可以", "--on-behalf", " 可以\n就这样  ", role="tester", env=None)
        self.assertEqual(self.field(4, "原话"), "可以 就这样")

    def test_via_照旧按空白归一(self):
        self.answer("Q1", "--recommended", "--on-behalf", "按推荐", "--via", "编  排器", role="dev", env=None)
        self.assertEqual(self.field(1, "转述"), "编 排器")


class TestManyMessageCarriesVia(WhitespaceBase):
    """契约写"与单条同写法",又给了字面 `(由 <角色> 代录 转述=<转述者>)`;而现在单条实际打的是
    `(由 dev 转述=编排器 代录)`。判据只要求含 `转述=编排器`。所以这里断言:多条含 `转述=编排器`,
    且多条与单条括号里那一段逐字相同 —— 不锁定字面顺序(见 W101 笔记)。"""

    VIA = ("--on-behalf", "按推荐", "--via", "编排器")

    @staticmethod
    def paren(out):
        m = re.search(r"\(由 [^)]*\)", out)
        return m.group(0) if m else None

    def test_多条带_via_成功提示带转述(self):
        r = self.answer("Q1", "Q2", "--recommended", *self.VIA, role="dev", env=None)
        self.assertIn("转述=编排器", r.out)

    def test_多条与单条的提示同写法(self):
        single = self.paren(self.answer("Q1", "--recommended", *self.VIA, role="dev", env=None).out)
        self.assertIsNotNone(single, "前提:单条提示里有 (由 … ) 那一段")
        self.repo.git("reset", "-q", "--hard", "HEAD~1")
        many = self.paren(self.answer("Q1", "Q2", "--recommended", *self.VIA, role="dev", env=None).out)
        self.assertEqual(many, single)

    def test_多条不带_via_提示里没有转述(self):
        r = self.answer("Q1", "Q2", "--recommended", "--on-behalf", "都按推荐", role="dev", env=None)
        self.assertIn("(由 dev 代录", r.out)
        self.assertNotIn("转述=", r.out)
