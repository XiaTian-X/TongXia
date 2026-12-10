# -*- coding: utf-8 -*-
"""W87:唤醒行 —— 交接后轮到对方时,打印一行可以原样转发的唤醒消息(默认关)。

契约「唤醒行」。判定一条都不能搬出 `pair.py`:由脚本决定打不打印、打印什么,agent 只负责原样转发。

打印的条件(在 `main()` 一处判):`wake` 为真、命令退出 0、命令前后 HEAD 变了、`whose-turn` 是 `turn <X>` 且 `X` 不是执行者。
唤醒段两行:一行说明,一行 `[pair-wake] 轮到 <X>:…,提交 <新 HEAD 的短 sha>。先跑 whose-turn,以它为准。`

固定格式里工作项与阶段之间那一段(`<工作项,没有时写 -> <阶段>`)可以两读,用例只断言两者都在那一行,不断言中间写什么。
输出走 stdout 还是 stderr 契约没说,用例两条合起来看。
"""

import json
import re

from harness import EVIDENCE, BareRepo, PairTestCase, setup_report

WAKE = "[pair-wake]"
SHA_RE = re.compile(r"提交 ([0-9a-f]+)")

PY_PROJECT = {
    "pyproject.toml": "[project]\nname = \"legacy\"\n",
    "src/__init__.py": "",
    "tests/__init__.py": "",
    "tests/test_ok.py": ("import unittest\n\n"
                         "class T(unittest.TestCase):\n"
                         "    def test_ok(self):\n        self.assertTrue(True)\n"),
}

ONLY_W1_PLAN = """# 项目规划

## 工作项

- [ ] **W1** [feature] — 唯一的工作项
  - 验收标准:tests/W1 存在时 src/W1 也存在
  - 对应契约:`docs/CONTRACT.md` → W1
"""


class WakeBase(PairTestCase):

    config = {"wake": True}

    def head(self):
        return self.repo.git("rev-parse", "HEAD").stdout.decode().strip()

    def wake_lines(self, r):
        return [ln.strip() for ln in r.text.splitlines() if WAKE in ln]

    def assertNoWake(self, r):
        self.assertEqual(self.wake_lines(r), [], "不该打印唤醒段:\n%s" % r.text)

    def assertWake(self, r, to, *needles):
        """恰好一行唤醒行,轮到 `to`,含 needles 与新 HEAD 的短 sha;上一行是非空的说明行。"""
        lines = self.wake_lines(r)
        self.assertEqual(len(lines), 1, "应当恰好一行唤醒行:\n%s" % r.text)
        line = lines[0]
        self.assertTrue(line.startswith("%s 轮到 %s:" % (WAKE, to)), line)
        for n in needles + ("whose-turn",):
            self.assertIn(n, line)
        m = SHA_RE.search(line)
        self.assertIsNotNone(m, "唤醒行里没有「提交 <sha>」:%r" % line)
        self.assertGreaterEqual(len(m.group(1)), 7)
        self.assertTrue(self.head().startswith(m.group(1)),
                        "唤醒行的 sha %s 不是命令之后的 HEAD %s" % (m.group(1), self.head()))
        all_lines = [ln.strip() for ln in r.text.splitlines()]
        i = all_lines.index(line)
        self.assertGreater(i, 0)
        self.assertTrue(all_lines[i - 1], "唤醒行上面应当紧跟一行说明")
        return line


class TestWakePrinted(WakeBase):

    def test_tester_交_spec_成功_轮到_dev_打印唤醒行(self):
        self.repo.advance_to("spec")
        self.repo.write("tests/W1")
        r = self.repo.run("handoff", "W1 的失败用例", role="tester")
        self.assertAccepted(r)
        self.assertWake(r, "dev", "W1", "impl")

    def test_dev_交_impl_成功_轮到_tester_打印唤醒行(self):
        self.repo.advance_to("impl")
        self.repo.write("src/W1")
        r = self.repo.run("handoff", "实现 W1", role="dev")
        self.assertAccepted(r)
        self.assertWake(r, "tester", "W1", "review-impl")

    def test_完成一项_还有待办_轮到_tester_打印唤醒行(self):
        """对照下面"完成最后一项"那条:同样是完成,whose-turn 是 turn tester 而不是 stop。"""
        self.repo.advance_to("review-test")
        r = self.repo.run("handoff", "approve", "覆盖够", *EVIDENCE, role="dev")
        self.assertAccepted(r)
        self.assertWake(r, "tester", "idle")


class TestWakeNotPrinted(WakeBase):

    def test_交接被拒_不打印(self):
        self.repo.advance_to("spec")
        r = self.repo.run("handoff", "一个用例都没写", role="tester")     # 绿着交 spec
        self.assertRefused(r)
        self.assertNoWake(r)

    def test_完成最后一项_whose_turn_是_stop_不打印(self):
        self.repo.set_plan(ONLY_W1_PLAN)
        self.repo.advance_to("review-test")
        r = self.repo.run("handoff", "approve", "覆盖够", *EVIDENCE, role="dev")
        self.assertAccepted(r)
        self.assertTrue(self.repo.run("whose-turn", role="dev").out.startswith("stop "), "前提:全部完成")
        self.assertNoWake(r)

    def test_不是自己回合的一方跑_status_HEAD_没变_不打印(self):
        """spec 阶段 dev 跑 status:轮到的是 tester、不是执行者,只差 HEAD 没变。"""
        self.repo.advance_to("spec")
        r = self.repo.run("status", role="dev")
        self.assertEqual(r.code, 0, r)
        self.assertNoWake(r)

    def test_认领_HEAD_变了但轮到的是执行者自己_不打印(self):
        r = self.repo.run("claim", "W1", role="tester")
        self.assertAccepted(r)
        self.assertNoWake(r)

    def test_request_提交了但不交出回合_不打印(self):
        self.repo.advance_to("impl")
        r = self.repo.run("request", "--path", "tests/W1", "把期望值改成 42",
                          "--reason", "那是 tester 的路径", role="dev")
        self.assertAccepted(r)
        self.assertNoWake(r)

    def test_whose_turn_的输出不变(self):
        self.repo.advance_to("spec")
        r = self.repo.run("whose-turn", role="dev")
        self.assertEqual(r.code, 0, r)
        self.assertEqual(r.out.strip(), "turn tester")
        self.assertNoWake(r)


class TestWakeOff(WakeBase):

    config = {"wake": False}

    def test_wake_为假_交接成功也不打印(self):
        self.repo.advance_to("spec")
        self.repo.write("tests/W1")
        r = self.repo.run("handoff", "W1 的失败用例", role="tester")
        self.assertAccepted(r)
        self.assertNoWake(r)


class TestWakeDefaultOff(WakeBase):

    config = {}

    def test_不配_wake_时缺省不打印(self):
        self.repo.advance_to("spec")
        self.repo.write("tests/W1")
        r = self.repo.run("handoff", "W1 的失败用例", role="tester")
        self.assertAccepted(r)
        self.assertNoWake(r)


class TestVerifySetupWakes(WakeBase):

    config = {"wake": True, "require_setup_verification": True}

    def verify(self, role):
        self.repo.write("docs/reviews/setup-verification-%s.md" % role, setup_report("W1", "W2"))
        return self.repo.run("verify-setup", "--drafter", "other", role=role)

    def test_dev_校验通过_轮到_tester_打印唤醒行(self):
        self.assertAccepted(self.verify("tester"))
        r = self.verify("dev")
        self.assertAccepted(r)
        self.assertEqual(self.repo.run("whose-turn", role="dev").out.strip(), "turn tester", "前提")
        self.assertWake(r, "tester", "idle")


class TestWakeConfigValue(WakeBase):

    def verify(self):
        self.repo.write("docs/reviews/setup-verification-dev.md", setup_report("W1", "W2"))
        return self.repo.run("verify-setup", "--drafter", "other", role="dev")

    def set_wake(self, value):
        cfg = json.loads(self.repo.read(".pair/config.json"))
        cfg["wake"] = value
        self.repo.write(".pair/config.json", json.dumps(cfg, ensure_ascii=False, indent=2))
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "人类改配置")

    def test_对照_wake_是布尔值时校验通过(self):
        self.set_wake(True)
        self.assertAccepted(self.verify())

    def test_wake_不是布尔值时_verify_setup_失败(self):
        self.set_wake("yes")
        r = self.verify()
        self.assertRefused(r, "wake")

    def test_init_写出的配置里_wake_是_false(self):
        bare = BareRepo(PY_PROJECT)
        self.addCleanup(bare.cleanup)
        r = bare.run("init")
        self.assertEqual(r.code, 0, r)
        cfg = json.loads(bare.read(".pair/config.json"))
        self.assertIn("wake", cfg)
        self.assertIs(cfg["wake"], False)
