# -*- coding: utf-8 -*-
"""W115:被打回之后,`status` 说清楚这是打回。

契约「打回之后 `status` 说清楚」。上一次交接是评审打回或测试异议、且轮到自己时,阶段任务说明之前多一段:
从哪个阶段打回、那次的提交号、对方写的理由、那次提交在评审目录里改过的文件、第几次打回(带代办的异议说明不计入)。
其余时候没有这一段。措辞不钉死,只认阶段名、提交号、理由、路径、`第 N 次`、`不计`、`打回`。
"""

import re
import unittest

from harness import EVIDENCE, PairTestCase, with_loc

BAR = "=" * 52
BRIEFS = ("  写实现。", "  按 docs/CONTRACT.md 的接口签名写测试。", "  dev 对保护测试提了异议", "  审查对方的实现。", "  审查对方的测试。")
NTH = re.compile(r"第\s*(\d+)\s*次")
REFACTOR_PLAN = """# 规划

## 工作项

- [ ] **R1** [refactor] — 改名
  - 对应契约:`docs/CONTRACT.md` → W1
  - 保护测试: tests
"""


class ReboundBase(PairTestCase):

    # --- 动作 ---------------------------------------------------------
    def ok(self, *args, role):
        r = self.repo.run(*args, role=role)
        self.assertAccepted(r)
        return r

    def sha(self):
        return self.repo.git("rev-parse", "HEAD").stdout.decode().strip()

    def reject_impl(self, reason="空输入没有处理", review="docs/reviews/W1-review-impl.md"):
        """tester 在 review-impl 打回,返回那次提交。"""
        if review:
            self.repo.write(review, "# 打回\n\n空输入没有处理。\n")
        self.ok("handoff", "changes", with_loc(reason), role="tester")
        self.assertEqual(self.repo.state()["phase"], "impl")
        return self.sha()

    def dispute(self, reason="用例与契约矛盾", item="W1"):
        self.repo.write_dispute(item)
        self.ok("handoff", "changes", with_loc(reason), role="dev")
        self.assertEqual(self.repo.state()["phase"], "spec")
        return self.sha()

    def request(self):
        self.ok("request", "--path", "tests/W1", "把断言改成契约写的值", "--reason", "这是 tester 的路径", role="dev")

    # --- 观察 ---------------------------------------------------------
    def split(self, role):
        """(横幅与任务说明之间的文字, 任务说明)。"""
        out = self.ok("status", role=role).out
        at = [out.index(b) for b in BRIEFS if b in out]
        self.assertTrue(at, "没有找到阶段任务说明:\n%s" % out)
        i = min(at)
        return out[:i].rpartition(BAR)[2], out[i:].split(BAR, 1)[0]

    def para(self, role):
        return self.split(role)[0]

    def assertPoints(self, para, phase, sha, *needles):
        for n in (phase, "打回") + needles:
            self.assertIn(n, para)
        shas = re.findall(r"\b[0-9a-f]{7,40}\b", para)
        self.assertTrue([s for s in shas if sha.startswith(s)], "没有指出打回的那次提交 %s:\n%s" % (sha[:10], para))
        self.assertEqual([s for s in shas if not sha.startswith(s)], [], "指到了别的提交:\n%s" % para)

    def assertNth(self, para, n):
        self.assertEqual(NTH.findall(para), [str(n)], para)
        self.assertNotIn("不计", para)

    def assertSilent(self, role):
        para = self.para(role)
        self.assertNotIn("打回", para)
        self.assertNotIn("异议", para)


class TestRebound(ReboundBase):

    def test_review_impl_打回_dev_看到阶段_提交_理由_文件_次数(self):
        self.repo.advance_to("review-impl")
        sha = self.reject_impl()
        para = self.para("dev")
        self.assertPoints(para, "review-impl", sha, "空输入没有处理", "docs/reviews/W1-review-impl.md")
        self.assertNth(para, 1)

    def test_review_test_打回_tester_看到(self):
        self.repo.advance_to("review-test")
        self.repo.write("docs/reviews/W1-review-test.md", "# 打回\n\n缺边界。\n")
        self.ok("handoff", "changes", with_loc("缺一条边界用例"), role="dev")
        para = self.para("tester")
        self.assertPoints(para, "review-test", self.sha(), "缺一条边界用例", "docs/reviews/W1-review-test.md")
        self.assertNth(para, 1)

    def test_测试异议_tester_看到(self):
        self.repo.advance_to("impl")
        sha = self.dispute()
        para = self.para("tester")
        self.assertPoints(para, "impl", sha, "用例与契约矛盾", "docs/reviews/W1-dispute.md")
        self.assertNth(para, 1)

    def test_refactor_的异议_同样算(self):
        self.repo.write("tests/W1")
        self.repo.write("src/W1")
        self.repo.set_plan(REFACTOR_PLAN)
        self.ok("claim", "R1", role="tester")
        self.repo.write_archaeology("R1")
        sha = self.dispute("保护测试引用旧名", "R1")
        para = self.para("tester")
        self.assertPoints(para, "impl", sha, "保护测试引用旧名", "docs/reviews/R1-dispute.md")
        self.assertNth(para, 1)

    def test_理由有几段_每段都在(self):
        self.repo.advance_to("review-impl")
        self.ok("handoff", "changes", with_loc("两处问题") + "\n\n- 空输入没有处理\n- 超长输入会截断", role="tester")
        para = self.para("dev")
        for piece in ("两处问题", "空输入没有处理", "超长输入会截断"):
            self.assertIn(piece, para)

    def test_没写评审文件_不列路径(self):
        self.repo.advance_to("review-impl")
        sha = self.reject_impl(review=None)
        para = self.para("dev")
        self.assertPoints(para, "review-impl", sha)
        self.assertNotIn("docs/reviews/", para)

    def test_只列评审目录里的_中文文件名原样(self):
        self.repo.advance_to("review-impl")
        self.repo.write("docs/notes/W1.md", "# 笔记\n\n评审时记的。\n")
        self.reject_impl(review="docs/reviews/W1-review-impl-边界.md")
        para = self.para("dev")
        self.assertIn("docs/reviews/W1-review-impl-边界.md", para)
        self.assertNotIn("docs/notes/W1.md", para)

    def test_第二次打回_指向第二次(self):
        self.repo.advance_to("impl")
        self.dispute()
        self.repo.write("tests/W1", "按异议改过")
        self.ok("handoff", "按异议改", role="tester")
        self.repo.write("src/W1")
        self.ok("handoff", "实现", role="dev")
        self.repo.append_decision("W1")             # 第二次打回必须留一条结论
        sha = self.reject_impl("第二处问题")
        para = self.para("dev")
        self.assertPoints(para, "review-impl", sha, "第二处问题")
        self.assertNotIn("用例与契约矛盾", para)
        self.assertNth(para, 2)

    def test_连续两次从同一阶段打回_指向第二次(self):
        """最常见的情形:只按阶段分不开,要取最近一次 —— 取错了看到的是已经处理过的旧理由。"""
        self.repo.advance_to("review-impl")
        first = self.reject_impl("空输入没有处理")
        self.repo.write("src/W1", "处理了空输入")
        self.ok("handoff", "处理空输入", role="dev")
        self.repo.append_decision("W1")             # 第二次打回必须留一条结论
        sha = self.reject_impl("超长输入会截断", review="docs/reviews/W1-review-impl-2.md")
        self.assertNotEqual(first, sha)
        para = self.para("dev")
        self.assertPoints(para, "review-impl", sha, "超长输入会截断", "docs/reviews/W1-review-impl-2.md")
        self.assertNotIn("空输入没有处理", para)
        self.assertNotIn("docs/reviews/W1-review-impl.md", para)
        self.assertNth(para, 2)


class TestCarried(ReboundBase):

    def test_带着代办的异议_说明不计入_不报第几次(self):
        self.repo.advance_to("impl")
        self.request()
        sha = self.dispute()
        self.assertEqual(self.repo.state()["changes_count"], 0)
        para = self.para("tester")
        self.assertPoints(para, "impl", sha, "用例与契约矛盾", "不计")
        self.assertEqual(NTH.findall(para), [], para)

    def test_办完代办之后_照旧不计入(self):
        """代办办完就不再开着,但那次异议当时没计数,之后也没有补计。"""
        self.repo.advance_to("impl")
        self.request()
        sha = self.dispute()
        self.repo.write("tests/W1", "断言改成契约写的值")
        self.ok("fulfill", self.repo.state()["requests"][0]["id"], "已改", role="tester")
        self.assertEqual(self.repo.state()["changes_count"], 0)
        para = self.para("tester")
        self.assertPoints(para, "impl", sha, "不计")
        self.assertEqual(NTH.findall(para), [], para)

    def test_谢绝代办之后补计了_就报第几次(self):
        """谢绝被带过的代办,打回计数补加 1 —— 从这时起这次打回是计入的。"""
        self.repo.advance_to("impl")
        self.request()
        sha = self.dispute()
        rid = self.repo.state()["requests"][0]["id"]
        self.ok("decline", rid, "契约写的就是现在这个值", role="tester")
        self.assertEqual(self.repo.state()["changes_count"], 1)
        para = self.para("tester")
        self.assertPoints(para, "impl", sha)
        self.assertNth(para, 1)


    def test_早先的异议没计入_不影响后来这次计入(self):
        """同一项里先有一次带代办的异议(不计),办完之后又被评审打回:后一次是计入的,是第 1 次。"""
        self.repo.advance_to("impl")
        self.request()
        self.dispute()
        self.repo.write("tests/W1", "断言改成契约写的值")
        self.ok("fulfill", self.repo.state()["requests"][0]["id"], "已改", role="tester")
        self.ok("handoff", "按代办改", role="tester")
        self.repo.write("src/W1")
        self.ok("handoff", "实现", role="dev")
        sha = self.reject_impl()
        para = self.para("dev")
        self.assertPoints(para, "review-impl", sha)
        self.assertNth(para, 1)


class TestLaterCommits(ReboundBase):

    config = {"proposal_paths": ["docs/proposals"]}

    def test_之后人类又提交过_仍指向打回那次(self):
        self.repo.advance_to("review-impl")
        sha = self.reject_impl()
        self.repo.write("docs/reviews/人类的话.md", "人类补充的说明\n")
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "docs: 人类补充说明")
        para = self.para("dev")
        self.assertPoints(para, "review-impl", sha, "空输入没有处理", "docs/reviews/W1-review-impl.md")
        self.assertNotIn("人类的话", para)
        self.assertNotIn("人类补充说明", para)

    def test_中间讨论过_恢复之后仍指向打回那次(self):
        self.repo.advance_to("review-impl")
        sha = self.reject_impl()
        path = "docs/proposals/空输入.md"
        self.repo.write(path, "# 空输入\n\n## dev\n\n先对齐空输入怎么处理。\n")
        self.ok("discuss", "--proposal", path, "空输入怎么处理要先对齐", role="dev")
        self.repo.write(path, self.repo.read(path) + "\n## tester\n\n按契约返回空串。\n")
        self.ok("resume", "按契约返回空串", role="tester")
        self.assertEqual(self.repo.state()["phase"], "impl")
        para = self.para("dev")
        self.assertPoints(para, "review-impl", sha, "空输入没有处理")
        self.assertNth(para, 1)

    def test_讨论还没结束_不打这一段(self):
        """讨论期间上一次交接是讨论的发言,不是打回。"""
        self.repo.advance_to("review-impl")
        self.reject_impl()
        path = "docs/proposals/空输入.md"
        self.repo.write(path, "# 空输入\n\n## dev\n\n先对齐怎么处理。\n")
        self.ok("discuss", "--proposal", path, "怎么处理要先对齐", role="dev")
        out = self.ok("status", role="tester").out
        self.assertIn("讨论中", out)
        self.assertNotIn("打回", out.split("轮到你了")[0])

    def test_历史被截断_照样说是打回_不报错(self):
        """浅克隆之类找不到那次提交时,阶段与次数在状态里,照说;不能拿别的提交顶替。"""
        self.repo.advance_to("review-impl")
        self.reject_impl()
        self.assertEqual(self.repo.git("checkout", "-q", "--orphan", "cut").returncode, 0)
        self.assertEqual(self.repo.git("commit", "-q", "-m", "只剩一个提交").returncode, 0)
        para = self.para("dev")
        self.assertIn("review-impl", para)
        self.assertNth(para, 1)
        self.assertEqual(re.findall(r"\b[0-9a-f]{7,40}\b", para), [])


class TestSilent(ReboundBase):
    """不是打回,或没轮到自己:没有这一段。"""

    def test_正常走一遍_哪个阶段都没有(self):
        for phase, role in (("spec", "tester"), ("impl", "dev"), ("review-impl", "tester"), ("review-test", "dev")):
            with self.subTest(phase=phase):
                self.setUp()
                self.repo.advance_to(phase)
                self.assertSilent(role)

    def test_没轮到自己_没有(self):
        self.repo.advance_to("review-impl")
        self.reject_impl()
        out = self.ok("status", role="tester").out
        self.assertIn("现在不是你的回合", out)
        self.assertNotIn("打回", out)
        self.assertNotIn("空输入没有处理", out)

    def test_打回修好交出去之后_没有(self):
        self.repo.advance_to("review-impl")
        self.reject_impl()
        self.repo.write("src/W1", "处理了空输入")
        self.ok("handoff", "处理空输入", role="dev")
        self.assertSilent("tester")

    def test_上一项被打回过_下一项开头没有(self):
        self.repo.advance_to("review-impl")
        self.reject_impl()
        self.repo.write("src/W1", "处理了空输入")
        self.ok("handoff", "处理空输入", role="dev")
        self.ok("handoff", "approve", "修好了", *EVIDENCE, role="tester")
        self.ok("handoff", "approve", "覆盖够", *EVIDENCE, "--no-decision", "没有要留的", role="dev")
        self.ok("claim", "W2", role="tester")
        self.assertSilent("tester")

    def test_任务说明本身不变(self):
        self.repo.advance_to("impl")
        first = self.split("dev")[1]
        self.repo.write("src/W1")
        self.ok("handoff", "实现", role="dev")
        self.reject_impl()
        self.assertEqual(self.split("dev")[1], first)


if __name__ == "__main__":
    unittest.main()
