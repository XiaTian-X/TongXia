# -*- coding: utf-8 -*-
"""W114:完成工作项那次提交的正文记下真实的类型。

契约「完成提交记下真实的类型」:完成交接曾经先清空状态里的 `item_type` 再拼正文,于是 `bug` 记成 `feature`、
`cover` 与 `refactor` 记成 `?`。现在 `type=` 写认领时的类型;没标类型照旧 `feature`;中途的交接不变;完成之后状态照旧清空。
"""

import re
import unittest

from harness import EVIDENCE, PairTestCase

LINE = re.compile(r"^role=(\S+) phase=(\S+) -> (\S+) item=(\S+) type=(\S+)$", re.M)
ONE = """# 规划

## 工作项

- [ ] **%s**%s — 一个工作项
  - 对应契约:`docs/CONTRACT.md` → W1
%s"""


class TestDoneType(PairTestCase):

    def lines(self, item):
        """这个工作项从头到尾每次交接的 (来源阶段, 去向, 类型),按先后。"""
        out = []
        for body in self.repo.git("log", "--reverse", "--format=%b%x01").stdout.decode("utf-8").split("\x01"):
            m = LINE.search(body)
            if m and m.group(4) == item:
                out.append((m.group(2), m.group(3), m.group(5)))
        return out

    def handoff(self, *args, role):
        self.assertAccepted(self.repo.run("handoff", *args, role=role))

    def claim(self, item, label, extra=""):
        self.repo.set_plan(ONE % (item, label, extra))
        self.assertAccepted(self.repo.run("claim", item, role="tester"))

    def finish_w1(self):
        """存量代码:先做完 W1,cover 与 refactor 才有东西可守、可改。"""
        self.repo.advance_to("review-test")
        self.handoff("approve", "覆盖够", *EVIDENCE, role="dev")

    def red_green_item(self, item, label):
        self.claim(item, label)
        self.repo.write("tests/%s" % item)
        self.handoff("写了失败用例", role="tester")
        self.repo.write("src/%s" % item)
        self.handoff("实现", role="dev")
        self.handoff("approve", "查过无硬编码", *EVIDENCE, role="tester")
        self.handoff("approve", "覆盖够", *EVIDENCE, role="dev")

    def assertDone(self, item, wanted):
        got = self.lines(item)
        self.assertEqual(got[-1][1], "idle", "没有走到完成:%r" % got)
        self.assertEqual({t for _, _, t in got[:-1]}, {wanted}, "中途的交接:%r" % got)
        self.assertEqual(got[-1][2], wanted, "完成那次提交记错了类型:%r" % got)
        st = self.repo.state()
        self.assertEqual((st["phase"], st["item"], st["item_type"]), ("idle", None, None))

    def test_feature(self):
        self.red_green_item("F1", " [feature]")
        self.assertDone("F1", "feature")

    def test_bug(self):
        self.red_green_item("B1", " [bug]")
        self.assertDone("B1", "bug")

    def test_没标类型照旧记_feature(self):
        self.red_green_item("N1", "")
        self.assertDone("N1", "feature")

    def test_cover_由_dev_完成(self):
        self.finish_w1()
        self.claim("C1", " [cover]")
        self.repo.write_cover_note("C1")
        self.repo.write("tests/W1", "追加对已有行为的断言")
        self.handoff("补断言", role="tester")
        self.handoff("approve", "能发现回归", *EVIDENCE, "--no-decision", "可疑行为已在笔记里", role="dev")
        self.assertDone("C1", "cover")

    def test_refactor_由_tester_完成(self):
        self.finish_w1()
        self.claim("R1", " [refactor]", "  - 保护测试: tests\n")
        self.repo.write_archaeology("R1")
        self.repo.write("src/W1", "重构过")
        self.handoff("重构", role="dev")
        self.handoff("approve", "行为没变", *EVIDENCE, "--no-decision", "考古记录已在笔记里", role="tester")
        self.assertDone("R1", "refactor")

    def test_连着做两项_各记各的类型(self):
        """完成时记的是这一项的类型,不是上一项留下的。"""
        self.red_green_item("B1", " [bug]")
        self.red_green_item("F2", " [feature]")
        self.assertDone("B1", "bug")
        self.assertDone("F2", "feature")


if __name__ == "__main__":
    unittest.main()
