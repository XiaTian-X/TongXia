# -*- coding: utf-8 -*-
"""W117:工作项完成时,把还没答的问题再列一次。

契约「没答的问题在收尾时再提一次」。第六十五轮外部运行:一条标着"影响 W1"的问题没答,W1 照样完成,宣布「项目结束」时也没提。
完成工作项的那次交接列出全部待答问题(编号、标题、推荐答案)并写明不挡完成;项目结束时请人类连同完成报告一起答复;
全量红、不宣布完成的那条路径同样列。没有待答问题时输出一字不差;退出码不变。
"""

import re
import unittest
from pathlib import Path

from harness import EVIDENCE, PLAN_TEMPLATE, SKILL_SRC, PairTestCase

QFILE = "docs/reviews/questions.md"
RED = "python3 -c \"import sys; sys.exit(1)\""
ONLY_W1 = PLAN_TEMPLATE.split("- [ ] **W2**", 1)[0]
REFACTOR = """# 规划

## 工作项

- [ ] **R1** [refactor] — 重构
  - 对应契约:`docs/CONTRACT.md` → W1
  - 保护测试: tests
"""


def q(n, title, rec):
    return "## Q%d — %s\n\n- 提问方: dev\n- 推荐答案: %s\n- 理由: 两种读法都容得下\n\n" % (n, title, rec)


def a(n, text):
    return "## A%d — %s\n\n- 答复方: 人类\n\n" % (n, text)


HEAD = "# 待人类回答的问题\n\n"
MIXED = (HEAD + q(1, "空输入返回什么", "返回空串") + q(2, "超长输入截不截", "截到上限") + q(3, "大小写分不分", "不区分")
         + q(12, "时区按哪个", "无推荐:要看部署在哪") + a(1, "按推荐") + a(3, "作废:不做这个功能了"))
ANSWERED = HEAD + q(1, "空输入返回什么", "返回空串") + a(1, "按推荐")


class DoneBase(PairTestCase):

    plan = None

    def setUp(self):
        super().setUp()
        if self.plan:
            self.repo.set_plan(self.plan)

    def questions(self, text, path=QFILE):
        self.repo.write(path, text)
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "docs: 人类写的问题")

    def finish(self, code=0):
        self.repo.advance_to("review-test")
        r = self.repo.run("handoff", "approve", "测试没问题", *EVIDENCE, role="dev")
        self.assertEqual(r.code, code, r)
        self.assertEqual(self.repo.state()["phase"], "idle")
        return r.out

    def assertListed(self, out):
        for n, title, rec in ((2, "超长输入截不截", "截到上限"), (12, "时区按哪个", "要看部署在哪")):
            self.assertRegex(out, r"\bQ%d\b" % n)
            self.assertIn(title, out)
            self.assertIn(rec, out)
        self.assertRegex(out, "不(挡|拦|影响|阻塞)")
        for gone in ("空输入返回什么", "大小写分不分"):
            self.assertNotIn(gone, out, "答过的、作废的不列")
        self.assertNotRegex(out, r"\bQ[13]\b")


class TestListed(DoneBase):

    def test_还有下一项_列出全部待答的_已答与作废的不列(self):
        self.questions(MIXED)
        out = self.finish()
        self.assertListed(out)
        self.assertIn("轮到 tester", out)

    def test_完成这一回合才提的问题也列(self):
        """问题随完成交接一起提交,列的是交接之后的问题文件。"""
        self.repo.advance_to("review-test")
        self.repo.write(QFILE, HEAD + q(1, "空输入返回什么", "返回空串"))
        r = self.repo.run("handoff", "approve", "测试没问题", *EVIDENCE, role="dev")
        self.assertAccepted(r)
        self.assertRegex(r.out, r"\bQ1\b")
        self.assertIn("空输入返回什么", r.out)

    def test_中途的交接不列(self):
        """只在完成时提;中途由 `status` 列着。"""
        self.questions(MIXED)
        self.assertAccepted(self.repo.run("claim", "W1", role="tester"))
        self.repo.write("tests/W1")
        r = self.repo.run("handoff", "写了失败用例", role="tester")
        self.assertAccepted(r)
        self.assertNotIn("超长输入截不截", r.out)


class TestProjectEnd(DoneBase):

    plan = ONLY_W1

    def test_项目结束时列出_请人类连同完成报告一起答复(self):
        self.questions(MIXED)
        out = self.finish()
        self.assertIn("项目结束", out)
        self.assertListed(out)
        self.assertRegex(out, "(连同|一起|一并)", "要请人类连同完成报告一起答复")


class TestRefactorByTester(DoneBase):

    plan = REFACTOR

    def test_tester_完成的_refactor_同样列(self):
        self.repo.write("tests/W1")
        self.repo.write("src/W1")
        self.questions(MIXED)
        self.assertAccepted(self.repo.run("claim", "R1", role="tester"))
        self.repo.write_archaeology("R1")
        self.repo.write("src/W1", "重构过")
        self.assertAccepted(self.repo.run("handoff", "重构", role="dev"))
        r = self.repo.run("handoff", "approve", "行为没变", *EVIDENCE, "--no-decision", "记录已在笔记里", role="tester")
        self.assertAccepted(r)
        self.assertListed(r.out)


class TestFullRed(DoneBase):

    config = {"full_test_cmd": RED}

    def test_全量红_还有下一项_同样列_退出码照旧_2(self):
        self.questions(MIXED)
        out = self.finish(code=2)
        self.assertIn("全量套件红", out)
        self.assertListed(out)


class TestFullRedLast(DoneBase):

    config = {"full_test_cmd": RED}
    plan = ONLY_W1

    def test_最后一项全量红_同样列_照旧不宣布完成(self):
        self.questions(MIXED)
        out = self.finish(code=2)
        self.assertIn("算不算结束", out)
        self.assertListed(out)
        self.assertNotIn("项目结束", out)
        self.assertNotIn("完成报告", out)


class TestWakeStaysLast(DoneBase):

    config = {"wake": True}

    def test_唤醒行仍是最后一行(self):
        self.questions(MIXED)
        out = self.finish()
        self.assertListed(out)
        self.assertTrue(out.strip().splitlines()[-1].startswith("[pair-wake]"), out)


NEXT_TAIL = "  工作项「W1」已完成并双向通过。\n\n现在请告诉人类:轮到 tester 了。然后停止工作。\n\n"
END_TAIL = "  工作项「W1」已完成并双向通过。\n\n>>> docs/PLAN.md 里的工作项已全部完成。项目结束。<<<\n请向人类报告完成,不要继续轮转。\n\n"


class TestUnchanged(DoneBase):
    """没有待答问题:从「已完成」起一字不差。"""

    def assertTail(self, out, want):
        self.assertEqual(out[out.index("  工作项「W1」已完成"):], want)

    def test_没有问题文件(self):
        self.assertFalse(self.repo.exists(QFILE))
        self.assertTail(self.finish(), NEXT_TAIL)

    def test_问题都答过了(self):
        self.questions(ANSWERED)
        self.assertTail(self.finish(), NEXT_TAIL)

    def test_项目结束_问题都答过了(self):
        self.repo.set_plan(ONLY_W1)
        self.questions(ANSWERED)
        self.assertTail(self.finish(), END_TAIL)


class TestNotConfigured(TestUnchanged):

    config = {"questions_file": ""}

    def test_没配问题文件_文件在也不列(self):
        self.questions(MIXED)
        self.assertTail(self.finish(), NEXT_TAIL)


class TestCustomPath(DoneBase):

    config = {"questions_file": "docs/reviews/待答.md"}

    def test_按配置里的路径读(self):
        self.questions(MIXED, "docs/reviews/待答.md")
        self.questions(HEAD + q(7, "缺省路径里的不算", "无"))
        out = self.finish()
        self.assertListed(out)
        self.assertNotIn("缺省路径里的不算", out)


class TestRules(unittest.TestCase):

    def test_rules_写明推荐答案与契约冲突时按契约做(self):
        text = (Path(SKILL_SRC) / "references" / "rules.md").read_text(encoding="utf-8")
        # 代码块里有 `## Q3` 样例,小节不能在那里截断
        body = re.split(r"\n## (?!Q\d)", text.split("## 要人类回答的事", 1)[1], maxsplit=1)[0]
        hits = [b for b in re.split(r"\n(?=- )", body) if "推荐答案" in b and "冲突" in b and "契约" in b]
        self.assertTrue(hits, "「要人类回答的事」一节没说推荐答案与契约冲突时怎么办")
        self.assertTrue(any(re.search("(按|照|听)契约", b) and "答复" in b for b in hits), hits)


if __name__ == "__main__":
    unittest.main()
