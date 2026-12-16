# -*- coding: utf-8 -*-
"""W111:受影响测试相对上次绿选。

契约「受影响测试相对上次绿」:

- 交接时门禁绿(全量或收窄的都算)→ 把这次门禁测的内容记进状态,作为"上次绿";门禁红、交接被拒、豁免红绿的回合门禁红 → 不动;认领 → 清空;
- 工作项进行中、配了 `affected_test_cmd`:`{paths}` 换成"上次绿"(没有时 `item_base`)到工作区的改动加未跟踪文件,排除表与 W57 同口径;
- 相对基准有已跟踪路径被删除 → 跑 `test_cmd`;
- 相对"上次绿"没有改动 → 门禁不执行,结论为绿,打印一行说明;`PAIR_FRESH_TESTS=1` 时照旧跑 `test_cmd`;
- 相对 `item_base` 没有改动、超过 200 条、`PAIR_TEST_CMD`、空闲、全量日志 → 与现在相同(`test_v1_affected_tests` 守);
- 没配 `affected_test_cmd` → 行为与现在逐条一致,"上次绿"照记但不读。

**观察方式**同 `test_v1_affected_tests`(W60):假选择器把收到的路径写到仓库外,门禁 `test_cmd` 往仓库外计数。
状态里"上次绿"存在哪个键、存什么格式不断言 —— 只看它对选择的影响。

**场景**:`W1` 走 spec(tester 写 `tests/W1`,RED)→ impl(dev 写 `src/W1`,GREEN,"上次绿"从这里起)→ review-impl。
harness 的 `TEST_CMD` 判"`tests/` 下每个文件在 `src/` 下都有同名文件",所以改 `tests/W1` 的内容仍绿,新增 `tests/W2` 是红。
"""

import json
import shlex
import sys

from harness import EVIDENCE
from test_v1_affected_tests import AffectedBase


class LastGreenBase(AffectedBase):

    def to_review_impl(self):
        self.assertAccepted(self.pair("claim", "W1"))
        self.repo.write("tests/W1", "W1 的用例\n")
        self.assertAccepted(self.pair("handoff", "写了 W1 的失败用例"))
        self.repo.write("src/W1", "W1 的实现\n")
        self.assertAccepted(self.pair("handoff", "实现 W1", role="dev"))
        self.assertEqual(self.repo.state()["phase"], "review-impl")

    def counts(self):
        return len(self.calls()), self.gate_runs()

    def approve(self, *extra, role="tester"):
        return self.pair("handoff", "approve", "没问题", *EVIDENCE, *extra, role=role)

    def approve_gap(self):
        """review-impl 是只读评审;tester 要改测试得带 --test-gap(W75),approve 时套件须绿。"""
        self.repo.write("docs/reviews/W1-review-impl.md", "# W1 评审\n\n通过。\n")
        return self.approve("--test-gap", "补一条断言:原来没覆盖空输入")


class TestPathsFromLastGreen(LastGreenBase):

    def test_impl_交接后_review_impl_只改一个文件_路径只有它(self):
        self.to_review_impl()
        self.repo.write("tests/W1", "W1 的用例,补了一条断言\n")
        self.status()
        self.assertEqual(self.last_call(), ["tests/W1"],
                         "相对上次跑绿那次(dev 的 impl 交接)只改了 tests/W1;src/W1 是上次绿之前的改动")

    def test_收窄的门禁绿也算上次绿(self):
        """review-impl 的 approve 走选择器(收窄)且绿:之后 dev 的 status 相对它没有改动。"""
        self.to_review_impl()
        self.repo.write("tests/W1", "W1 的用例,补了一条断言\n")
        calls = len(self.calls())
        self.assertAccepted(self.approve_gap())
        self.assertEqual(len(self.calls()), calls + 1, "前提:approve 的门禁走了选择器(收窄)")
        before = self.counts()
        st = self.status(role="dev")
        self.assertEqual(self.counts(), before, "相对上次绿没有改动,门禁不该执行:\n%r" % st)
        self.assertIn("GREEN", st.out)

    def test_review_test_回合改一个文件_路径只有它(self):
        self.to_review_impl()
        self.repo.write("tests/W1", "W1 的用例,补了一条断言\n")
        self.assertAccepted(self.approve_gap())
        self.repo.write("src/W1", "W1 的实现,dev 在 review-test 里没法改它 —— 只用来看路径\n")
        self.status(role="dev")
        self.assertEqual(self.last_call(), ["src/W1"])


class TestNoChangeSinceLastGreen(LastGreenBase):

    def test_交接刚完成后的_status_一个测试命令都不执行(self):
        self.to_review_impl()
        before = self.counts()
        st = self.status()
        self.assertEqual(self.counts(), before,
                         "dev 交接时门禁绿,内容没变,tester 的 status 不该再跑选择器或门禁:\n%r" % st)
        self.assertIn("GREEN", st.out)

    def test_打印一行说明(self):
        self.to_review_impl()
        st = self.status()
        self.assertTrue(any("上次" in ln and "绿" in ln for ln in st.text.splitlines()),
                        "要打印一行说明门禁因相对上次绿没有改动而不执行:\n%r" % st)

    def test_PAIR_FRESH_TESTS_1_照旧跑_test_cmd(self):
        self.to_review_impl()
        calls, gates = self.counts()
        self.status(env={"PAIR_FRESH_TESTS": "1"})
        self.assertEqual(self.gate_runs(), gates + 1, "强制重跑时没有改动 → 跑 test_cmd")
        self.assertEqual(len(self.calls()), calls, "没有改动时不该交给选择器(空路径)")


class TestRedDoesNotMove(LastGreenBase):

    def test_门禁红被拒后_下一次的路径仍含被拒那次的改动(self):
        self.to_review_impl()
        self.repo.write("tests/W1", "W1 的用例,补了一条断言\n")
        self.repo.write("tests/W2", "没有实现的用例\n")            # 红
        calls = len(self.calls())
        self.assertRefused(self.approve_gap())
        self.assertEqual(len(self.calls()), calls + 1, "前提:被拒的那次交接跑过门禁(红)")
        self.assertEqual(self.repo.state()["phase"], "review-impl")
        st = self.status()
        self.assertIn("RED", st.out, "门禁红不该挪动上次绿;挪了的话这里会因'没有改动'直接判绿:\n%r" % st)
        self.assertEqual(sorted(self.last_call()), ["tests/W1", "tests/W2"])

    def test_交接被拒_门禁绿_也不动上次绿(self):
        """门禁绿但交接因别的理由被拒:feature 的 spec 回合要求 RED,套件却是绿的(人类事先放好了实现)。
        不记上次绿:之后只改其中一个文件,路径仍含另一个(相对 item_base)。记了的话,路径只剩改的那个。"""
        self.repo.write("src/W1", "实现\n")
        self.repo.write("src/W1b", "实现\n")
        self.human_commit("src/W1", "src/W1b")
        self.assertAccepted(self.pair("claim", "W1"))
        self.repo.write("tests/W1", "用例\n")
        self.repo.write("tests/W1b", "用例\n")
        calls = len(self.calls())
        r = self.pair("handoff", "写了 W1 的用例")
        self.assertRefused(r, "RED")
        self.assertEqual(len(self.calls()), calls + 1, "前提:被拒的那次交接跑过门禁(绿):\n%r" % r)
        self.repo.write("tests/W1b", "用例,改了\n")
        self.status()
        self.assertEqual(sorted(self.last_call()), ["tests/W1", "tests/W1b"])


class TestDeletionFallsBack(LastGreenBase):

    def test_相对上次绿删了已跟踪文件_跑_test_cmd(self):
        self.to_review_impl()
        self.repo.delete("tests/W1")                                 # 上次绿(dev 的 impl 交接)里有它
        calls, gates = self.counts()
        self.status()
        self.assertEqual(self.gate_runs(), gates + 1, "相对基准有删除 → test_cmd")
        self.assertEqual(len(self.calls()), calls)

    def test_没有上次绿时_相对_item_base_有删除_也跑_test_cmd(self):
        self.repo.write("src/old")
        self.human_commit("src/old")
        self.assertAccepted(self.pair("claim", "W1"))
        self.repo.write("tests/W1")
        self.repo.delete("src/old")
        calls, gates = self.counts()
        self.status()
        self.assertEqual(self.gate_runs(), gates + 1)
        self.assertEqual(len(self.calls()), calls)


class TestClaimClears(LastGreenBase):

    def finish_w1(self):
        self.to_review_impl()
        self.repo.write("docs/reviews/W1-review-impl.md", "# W1 评审\n\n通过。\n")
        self.assertAccepted(self.approve())
        self.assertAccepted(self.approve(role="dev"))
        self.assertEqual(self.repo.state()["phase"], "idle")

    def test_新认领的工作项从_item_base_算(self):
        """W1 完成后人类提交了一处改动,再认领 W2:路径从 W2 的认领算,不含人类那处(上次绿若没清空,会从 W1 的最后一次绿算)。"""
        self.finish_w1()
        self.repo.write("src/human", "人类的改动\n")
        self.human_commit("src/human")
        self.assertAccepted(self.pair("claim", "W2"))
        self.repo.write("tests/W2", "W2 的用例\n")
        self.status()
        self.assertEqual(self.last_call(), ["tests/W2"])

    def test_认领之后没有改动_照旧跑_test_cmd(self):
        """W60:相对 item_base 没有改动 → test_cmd。上次绿若没清空,这里会判'没有改动'而不执行。"""
        self.finish_w1()
        self.repo.write("src/human", "人类的改动\n")
        self.human_commit("src/human")
        self.assertAccepted(self.pair("claim", "W2"))
        calls, gates = self.counts()
        self.status()
        self.assertEqual(self.gate_runs(), gates + 1)


class TestWithoutAffectedKey(LastGreenBase):
    """没配 `affected_test_cmd`:行为与现在一致。"""

    def setUp(self):
        super().setUp()
        cfg = json.loads(self.repo.read(".pair/config.json"))
        cfg.pop("affected_test_cmd", None)
        self.repo.write(".pair/config.json", json.dumps(cfg, ensure_ascii=False, indent=2))
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "chore: 人类去掉 affected_test_cmd")

    def test_交接刚完成后的_status_照旧跑门禁(self):
        """dev 交接把 src/W1 提交进去,已跟踪集合变了(W57 ⑯),status 照旧重跑门禁;上次绿不读。"""
        self.to_review_impl()
        gates = self.gate_runs()
        self.status()
        self.assertEqual(self.gate_runs(), gates + 1)
        self.assertEqual(self.calls(), [])


REWRITER = r"""
import sys
# 门禁跑的时候改写一个被跟踪的产物(本仓库的 mutation_check 改写 mutation-cache.json 就是这一类)。每次变长,不碰同秒等长(W108)。
open(sys.argv[1], "a").write("又跑了一次\n")
"""


class TestGreenIsWhatWasTested(LastGreenBase):
    """review-impl 测试缺口(W111 review-impl):"上次绿"要记**这次门禁测的内容**,不是门禁跑完之后的内容。
    门禁跑的时候改写了被跟踪的文件,改写后的内容没被测过;记成上次绿,下一次 status 就判"没有改动"直接给绿。"""

    def setUp(self):
        super().setUp()
        (self.outside / "rewrite.py").write_text(REWRITER, encoding="utf-8")
        cfg = json.loads(self.repo.read(".pair/config.json"))
        rewrite = " ".join(shlex.quote(str(x)) for x in (sys.executable, self.outside / "rewrite.py", "src/artifact"))
        cfg["affected_test_cmd"] = "%s && %s" % (rewrite, cfg["affected_test_cmd"])
        self.repo.write(".pair/config.json", json.dumps(cfg, ensure_ascii=False, indent=2))
        self.repo.write("src/artifact", "0\n")
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "chore: 人类配了会改写产物的选择器")

    def test_门禁改写了被跟踪的文件_之后的_status_要再测改写后的内容(self):
        self.to_review_impl()                      # dev 的 impl 交接:选择器跑了一次,src/artifact 被改写、随交接提交
        calls = len(self.calls())
        st = self.status()
        self.assertEqual(len(self.calls()), calls + 1,
                         "src/artifact 改写后的内容没被测过,status 不该判'自上次绿没有改动':\n%r" % st)
        self.assertIn("src/artifact", self.last_call())


if __name__ == "__main__":
    import unittest
    unittest.main()
