# -*- coding: utf-8 -*-
"""W84:refactor 的 impl 能提异议 —— 去 spec 由 tester 改测试,再回 impl。

契约「refactor 的异议」。第五十四轮独立运行:refactor 要把一个名字改掉、不留别名,而保护测试导入的正是旧名。
只改名则测试红,refactor 的 impl 要求 GREEN,流程里又没有 impl 打回 —— 无路可走。

- refactor 的 impl `handoff changes` 是异议,与 feature 同一套检查,成功后进 spec、归 tester;
- refactor 的 spec 不判红绿,必须改动测试路径,发给它的代办先办;普通交接进 impl;
- 之后的 impl 照旧要求 GREEN 与考古记录;`status` 在 refactor 的 spec 回合给专门的简报。

harness 的测试命令是"`tests/` 下每个文件在 `src/` 下有同名文件"。所以:
dev 改名 = 删 `src/W1`、加 `src/W1_new`(红);tester 按异议改测试 = 删 `tests/W1`、加 `tests/W1_new`(绿,删除要显式声明)。
"""

from harness import EVIDENCE, PairTestCase, with_loc

REFACTOR_PLAN = """# 规划

## 工作项

- [ ] **R1** [refactor] — 把 W1 改名为 W1_new,不留别名
  - 对应契约:`docs/CONTRACT.md` → W1
  - 保护测试: tests
"""

WHAT = "保护测试 tests/W1 引用的是旧名 W1,请改成 W1_new"
WHY = "这是 tester 的路径,我改不了;改名不留别名是本项的目的"


class RefactorBase(PairTestCase):

    def setUp(self):
        super().setUp()
        # 人类:已有一条保护测试和它保护的实现,再开一个 refactor 项
        self.repo.write("tests/W1", "断言 W1 的行为")
        self.repo.write("src/W1", "W1 的实现")
        self.repo.set_plan(REFACTOR_PLAN)
        r = self.repo.run("claim", "R1", role="tester")
        self.assertEqual(r.code, 0, r)
        self.assertEqual(self.repo.state()["phase"], "impl", "refactor 认领后起点照旧是 impl")
        # 考古记录先写好:契约没说异议那一回合要不要它,用例不依赖这一点
        self.repo.write_archaeology("R1")

    # --- dev ------------------------------------------------------------
    def rename_impl(self):
        """dev 改名、不留别名 —— 保护测试因此红。"""
        self.repo.delete("src/W1")
        self.repo.write("src/W1_new", "W1 的实现(改名后)")

    def request(self):
        return self.repo.run("request", "--path", "tests/W1", WHAT, "--reason", WHY, role="dev")

    def dispute(self, write_file=True):
        if write_file:
            self.repo.write_dispute("R1")       # docs/reviews/R1-dispute.md,三小节齐
        return self.repo.run("handoff", "changes", with_loc("保护测试引用了要删的旧名"), role="dev")

    def to_spec(self, carried=True):
        """dev 改名、(可选)发代办、提异议 → 进 spec。"""
        self.rename_impl()
        if carried:
            self.assertEqual(self.request().code, 0)
        r = self.dispute()
        self.assertEqual(r.code, 0, r)
        self.assertEqual(self.repo.state()["phase"], "spec")

    # --- tester ---------------------------------------------------------
    def fix_tests(self):
        """tester 按异议把测试改成新名 —— 套件转绿。"""
        self.repo.delete("tests/W1")
        self.repo.write("tests/W1_new", "断言 W1_new 的行为")

    def spec_handoff(self, *extra):
        return self.repo.run("handoff", "按异议把保护测试改成新名", *extra, role="tester")

    def requests(self):
        return self.repo.state().get("requests") or []


class TestDispute(RefactorBase):
    """① refactor 的 impl `handoff changes` 是异议。"""

    def test_带代办的异议成功_进_spec_归_tester_不计数_代办被带过(self):
        self.rename_impl()
        self.assertEqual(self.request().code, 0)
        before = self.repo.state()["changes_count"]
        r = self.dispute()
        self.assertAccepted(r)
        st = self.repo.state()
        self.assertEqual(st["phase"], "spec")
        self.assertEqual(st["changes_count"], before)
        self.assertTrue(self.requests()[0]["carried"])
        self.assertEqual(self.repo.run("whose-turn", role="tester").out.strip(), "turn tester")

    def test_异议那一回合红着也放行(self):
        """dev 正是因为弄不绿才提异议的 —— 与 feature 的异议同一条豁免。"""
        self.rename_impl()
        self.assertAccepted(self.dispute())

    def test_不带代办的异议_计数加一(self):
        self.rename_impl()
        before = self.repo.state()["changes_count"]
        self.assertAccepted(self.dispute())
        self.assertEqual(self.repo.state()["changes_count"], before + 1)

    def test_没写异议文件_拒绝_阶段不变(self):
        self.rename_impl()
        r = self.dispute(write_file=False)
        self.assertRefused(r)
        self.assertEqual(self.repo.state()["phase"], "impl")

    def test_dev_不能借异议改测试(self):
        self.rename_impl()
        self.repo.write("tests/W1", "dev 顺手改了保护测试")
        self.assertRefused(self.dispute(), "越界")
        self.assertEqual(self.repo.state()["phase"], "impl")


class TestSpec(RefactorBase):
    """② refactor 的 spec 回合:不判红绿,必须改测试,代办先办,交接进 impl。"""

    def test_按异议改测试_fulfill_绿着交接_进_impl_归_dev(self):
        self.to_spec()
        self.fix_tests()
        self.assertAccepted(self.repo.run("fulfill", "R1", "保护测试改成引用 W1_new", role="tester"))
        r = self.spec_handoff("--allow-deletion", "改名:tests/W1 改成 tests/W1_new")
        self.assertAccepted(r)
        self.assertEqual(self.repo.state()["phase"], "impl")
        self.assertEqual(self.repo.run("whose-turn", role="tester").out.strip(), "turn dev")

    def test_红着交接也成功(self):
        """tester 认为测试没错、不按异议改时套件是红的 —— 要求 GREEN 会把它卡死。"""
        self.to_spec(carried=False)
        self.repo.write("tests/W1", "断言 W1 的行为(补了一句说明,仍引用旧名)")
        self.repo.write("docs/reviews/R1-spec.md", "不按异议改:旧名是公开接口,契约要求保留。")
        r = self.spec_handoff()
        self.assertAccepted(r)
        self.assertEqual(self.repo.state()["phase"], "impl")

    def test_绿着交接也成功(self):
        """要求 RED 也没有意义:改对之后整体就是绿的。"""
        self.to_spec(carried=False)
        self.fix_tests()
        r = self.spec_handoff("--allow-deletion", "改名:tests/W1 改成 tests/W1_new")
        self.assertAccepted(r)
        self.assertEqual(self.repo.state()["phase"], "impl")

    def test_一个测试都不改_拒绝(self):
        self.to_spec(carried=False)
        self.repo.write("docs/reviews/R1-spec.md", "我看过了,先不改测试。")
        r = self.spec_handoff()
        self.assertRefused(r, "没有改动任何测试")
        self.assertEqual(self.repo.state()["phase"], "spec")

    def test_发给它的代办开着时交接被拒(self):
        self.to_spec()
        self.fix_tests()
        r = self.spec_handoff("--allow-deletion", "改名")
        self.assertRefused(r, "R1")
        self.assertEqual(self.repo.state()["phase"], "spec")

    def test_decline_被带过的代办_计数补加一(self):
        self.to_spec()
        before = self.repo.state()["changes_count"]
        r = self.repo.run("decline", "R1", "旧名是公开接口,契约要求保留", role="tester")
        self.assertAccepted(r)
        self.assertEqual(self.requests()[0]["status"], "declined")
        self.assertEqual(self.repo.state()["changes_count"], before + 1)


class TestAfterSpec(RefactorBase):
    """③ 之后的 impl 照旧要求 GREEN 与考古记录,普通交接进 review-impl。"""

    def back_to_impl(self):
        self.to_spec(carried=False)
        self.fix_tests()
        r = self.spec_handoff("--allow-deletion", "改名:tests/W1 改成 tests/W1_new")
        self.assertEqual(r.code, 0, r)
        self.assertEqual(self.repo.state()["phase"], "impl")

    def test_GREEN_交接进_review_impl(self):
        self.back_to_impl()
        self.repo.write("src/W1_new", "W1 的实现(改名后,顺手整理)")
        r = self.repo.run("handoff", "改名完成,保护测试已跟上", role="dev")
        self.assertAccepted(r)
        self.assertEqual(self.repo.state()["phase"], "review-impl")

    def test_红着交接照旧被拒(self):
        self.back_to_impl()
        self.repo.delete("src/W1_new")
        r = self.repo.run("handoff", "又改坏了", role="dev")
        self.assertRefused(r, "GREEN")
        self.assertEqual(self.repo.state()["phase"], "impl")

    def test_review_impl_approve_照旧完成(self):
        self.back_to_impl()
        self.repo.write("src/W1_new", "W1 的实现(改名后,顺手整理)")
        self.assertEqual(self.repo.run("handoff", "改名完成", role="dev").code, 0)
        self.repo.append_decision("R1", title="W1 改名为 W1_new,不留别名")
        r = self.repo.run("handoff", "approve", "行为未变,保护测试已跟上新名", *EVIDENCE, role="tester")
        self.assertAccepted(r)
        self.assertEqual(self.repo.state()["phase"], "idle")


class TestBrief(RefactorBase):
    """④ `status` 在 refactor 的 spec 回合给专门的简报。"""

    def halves(self):
        """(任务说明之前的, 任务说明)。W115 的打回说明在前一半,也打印异议文件名 —— 断言任务说明只能看后一半(W119)。"""
        self.to_spec()
        r = self.repo.run("status", role="tester")
        self.assertEqual(r.code, 0, r)
        head, mark, rest = r.out.partition(">>> 轮到你了。本阶段任务:")
        self.assertTrue(mark, r.out)
        return head, rest.partition("=" * 52)[0]

    def test_简报说异议_点名异议文件_不要求_RED(self):
        _, brief = self.halves()
        self.assertIn("异议", brief)
        self.assertIn("R1-dispute.md", brief)
        self.assertNotIn("必须是 RED", brief)
        self.assertNotIn("接口签名", brief)

    def test_打回说明与任务说明各自点名异议文件(self):
        """两处都要有,谁也不能替谁:打回说明的内容不混进任务说明那一段。"""
        head, brief = self.halves()
        self.assertIn("R1-dispute.md", head)
        self.assertIn("保护测试引用了要删的旧名", head)
        self.assertIn("R1-dispute.md", brief)
        self.assertNotIn("保护测试引用了要删的旧名", brief)


class TestFeatureUnchanged(PairTestCase):
    """feature 的流程一条不变。"""

    def test_feature_的_impl_异议照旧回_spec(self):
        self.repo.advance_to("impl")
        self.repo.write_dispute()
        self.assertAccepted(self.repo.run("handoff", "changes", with_loc("测试与契约矛盾"), role="dev"))
        self.assertEqual(self.repo.state()["phase"], "spec")

    def test_feature_的_spec_照旧要求_RED(self):
        self.repo.write("src/W1")       # 人类先放好实现:tester 写完用例整体是绿的
        self.repo.set_plan(self.repo.read("docs/PLAN.md"))
        self.repo.advance_to("spec")
        self.repo.write("tests/W1")
        r = self.repo.run("handoff", "W1 的用例", role="tester")
        self.assertRefused(r, "RED")

    def test_feature_的_spec_简报照旧要求_RED(self):
        self.repo.advance_to("spec")
        r = self.repo.run("status", role="tester")
        self.assertIn("必须是 RED", r.out)
