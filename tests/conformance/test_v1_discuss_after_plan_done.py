# -*- coding: utf-8 -*-
"""W89:讨论阶段不被"规划做完"截断。

契约「讨论阶段不被规划做完截断」。规划全勾之后空闲时开 understand 是正常路径;
讨论阶段 `whose-turn` 不判规划做完、输出 `turn <讨论里轮到的一方>`,`status` 不提前收尾;
未过开工前校验、死锁闸、状态被改照旧 `stop`;不在讨论阶段时与现在完全一致。

规划全勾用 `set_plan` 以人类身份把两项都写成 `- [x]`。`resume` 回到 idle 后应重新是 `stop … 已全部完成`。
"""

from harness import PLAN_TEMPLATE, PairTestCase

PROPOSAL = "docs/proposals/读懂存量.md"
WHY = "规划做完之后读懂存量代码"
DONE = "已全部完成"
WAKE = "[pair-wake]"

DONE_PLAN = PLAN_TEMPLATE.replace("- [ ] **W1**", "- [x] **W1**").replace("- [ ] **W2**", "- [x] **W2**")


class AfterDoneBase(PairTestCase):

    config = {"proposal_paths": ["docs/proposals"]}

    def setUp(self):
        super().setUp()
        assert DONE_PLAN != PLAN_TEMPLATE and "- [ ]" not in DONE_PLAN.split("## W1")[0], "前提:两项都勾上"
        self.repo.set_plan(DONE_PLAN)

    def say(self, role, text):
        old = self.repo.read(PROPOSAL) if self.repo.exists(PROPOSAL) else "# 读懂存量\n"
        self.repo.write(PROPOSAL, old + "\n## %s\n\n%s\n" % (role, text))

    def open(self, role="tester"):
        self.say(role, "我的独立理解:存量代码的入口在 src,空输入返回空串。")
        return self.repo.run("discuss", "--understand", "--proposal", PROPOSAL, WHY, role=role)

    def reply(self, role="dev"):
        self.say(role, "我的独立理解与交叉检查:同意入口那条,另外读到重试不幂等。")
        return self.repo.run("handoff", "%s 的理解与交叉检查" % role, role=role)

    def turn(self, role="tester"):
        r = self.repo.run("whose-turn", role=role)
        self.assertEqual(r.code, 0, r)
        return r.out.strip()


class TestPrecondition(AfterDoneBase):

    def test_对照_空闲且规划全勾时_whose_turn_是_stop_已全部完成(self):
        self.assertTrue(self.turn().startswith("stop "), "前提")
        self.assertIn(DONE, self.turn())


class TestWhoseTurn(AfterDoneBase):

    def test_开_understand_后_whose_turn_是_turn_dev(self):
        self.assertAccepted(self.open())
        self.assertEqual(self.turn(), "turn dev")
        self.assertEqual(self.turn(role="dev"), "turn dev")

    def test_dev_讨论回合交接后_whose_turn_是_turn_tester(self):
        self.assertAccepted(self.open())
        self.assertAccepted(self.reply())
        self.assertEqual(self.turn(), "turn tester")

    def test_resume_回到_idle_后_重新是_stop_已全部完成(self):
        self.assertAccepted(self.open())
        self.assertAccepted(self.reply())
        self.say("tester", "交叉检查:重试那条我复核过,成立。")
        self.assertAccepted(self.repo.run("resume", "读懂了", "--no-draft", "只读懂,不立项", role="tester"))
        self.assertEqual(self.repo.state()["phase"], "idle", "前提")
        line = self.turn()
        self.assertTrue(line.startswith("stop "), line)
        self.assertIn(DONE, line)

    def test_讨论阶段手改状态文件_仍是_stop_被改动过(self):
        self.assertAccepted(self.open())
        st = self.repo.state()
        d = dict(st["discuss"], turn="tester")
        self.repo.tamper_state(discuss=d)
        line = self.turn()
        self.assertTrue(line.startswith("stop "), line)
        self.assertIn("被改动过", line)
        self.assertNotIn(DONE, line)


class TestSetupGateStillFirst(AfterDoneBase):

    config = {"proposal_paths": ["docs/proposals"], "require_setup_verification": True}

    def test_未过开工前校验时_讨论阶段仍是_stop_尚未通过开工前校验(self):
        self.assertAccepted(self.open())
        self.assertEqual(self.repo.state()["phase"], "discuss", "前提")
        line = self.turn()
        self.assertTrue(line.startswith("stop "), line)
        self.assertIn("开工前校验", line)


class TestStatus(AfterDoneBase):

    def test_轮到的_dev_跑_status_拿到讨论简报_没有已全部完成(self):
        self.assertAccepted(self.open())
        r = self.repo.run("status", role="dev")
        self.assertEqual(r.code, 0, r)
        self.assertIn("独立", r.out)
        self.assertNotIn(DONE, r.text)

    def test_不是自己回合的_tester_跑_status_不是你的回合_没有已全部完成(self):
        self.assertAccepted(self.open())
        r = self.repo.run("status", role="tester")
        self.assertEqual(r.code, 0, r)
        self.assertIn("不是你的回合", r.out)
        self.assertNotIn(DONE, r.text)

    def test_resume_之后_status_重新提前收尾(self):
        self.assertAccepted(self.open())
        self.assertAccepted(self.reply())
        self.say("tester", "交叉检查:重试那条我复核过,成立。")
        self.assertAccepted(self.repo.run("resume", "读懂了", "--no-draft", "只读懂,不立项", role="tester"))
        self.assertIn(DONE, self.repo.run("status", role="tester").text)


class TestWake(AfterDoneBase):

    config = {"proposal_paths": ["docs/proposals"], "wake": True}

    def test_wake_为真时_开_understand_打印唤醒行_轮到_dev(self):
        r = self.open()
        self.assertAccepted(r)
        lines = [ln.strip() for ln in r.text.splitlines() if WAKE in ln]
        self.assertEqual(len(lines), 1, r.text)
        self.assertTrue(lines[0].startswith("%s 轮到 dev:" % WAKE), lines[0])

    def test_wake_为真时_讨论回合交接打印唤醒行_轮到_tester(self):
        self.assertAccepted(self.open())
        r = self.reply()
        self.assertAccepted(r)
        lines = [ln.strip() for ln in r.text.splitlines() if WAKE in ln]
        self.assertEqual(len(lines), 1, r.text)
        self.assertTrue(lines[0].startswith("%s 轮到 tester:" % WAKE), lines[0])


class TestPlanNotDone(PairTestCase):
    """回归对照:规划没做完时的讨论,行为与现在一致。"""

    config = {"proposal_paths": ["docs/proposals"]}

    def test_规划没做完时_普通讨论_whose_turn_是讨论里轮到的一方(self):
        self.repo.advance_to("spec")
        self.repo.write(PROPOSAL, "# 方向\n\n## tester\n\nW1 的期望值该不该含时区,先讨论。\n")
        self.assertAccepted(self.repo.run("discuss", "--proposal", PROPOSAL, "W1 的时区口径", role="tester"))
        self.assertEqual(self.repo.run("whose-turn", role="tester").out.strip(), "turn dev")
        self.assertNotIn(DONE, self.repo.run("status", role="tester").text)
