# -*- coding: utf-8 -*-
"""W107:全量包含门禁时,门禁结论直接取全量的。

契约「门禁结论取自全量」:

- 新配置键 `full_includes_gate`,默认假;
- 键为真、`full_test_report` 已配、这次门禁命令就是 `test_cmd`,且全量日志最后一条记录的指纹等于当前内容配全量命令的指纹、
  全量报告哈希对得上(W58)、报告读得出且与退出码一致 → 门禁不执行;结论 = 全量报告里没有红,红用例列表取自全量报告;打印一行说明;
- 只有变异存活(报告无红、退出码非零)、报告读不出或被删、哈希对不上 → 照旧单独跑门禁;
- `PAIR_TEST_CMD` 覆盖、affected 收窄、`PAIR_FRESH_TESTS=1` → 照旧单独跑门禁;
- 键为真时的完成交接与 `verify-setup` 先跑全量,再走门禁(于是命中上一条);完成时其余全量检查(W59、W61)照常;
- 键为假或没配 → 行为与现在逐条一致。

**假的测试命令**(同 W59/W61 的写法):门禁 `test_cmd` 前面挂一个仓库外的计数脚本;全量命令也先计数,再读仓库里的 `suite/`
(文件名是用例名,内容 `green`/`red`/`skip`)写报告;仓库根有 `fullexit` 时用它的内容当退出码 —— 报告无红而退出码非零,
扮演"只有变异存活"。`suite/` 与 `fullexit` 由用例以人类身份提交。

门禁被 W57 复用时计数也不涨,所以要比"跑没跑门禁"的场景,先由人类提交一处改动,让门禁的指纹对不上上一次;
每个"门禁不执行"的断言都配一个键为假的对照组,证明同一场景下门禁原本会跑。
"""

import json
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

from harness import EVIDENCE, TEST_CMD, VERIFY_OK, PairTestCase, setup_report

FULL_RUNNER = r'''
import os, sys
open(sys.argv[1], "a").write("x\n")
report = sys.argv[2]
names = sorted(n for n in os.listdir("suite") if not n.startswith("."))
kind = {n: open(os.path.join("suite", n)).read().strip() for n in names}
cases = []
for n in names:
    body = {"red": '<failure message="red"/>', "skip": "<skipped/>"}.get(kind[n], "")
    cases.append('<testcase classname="suite" name="%s">%s</testcase>' % (n, body))
os.makedirs(os.path.dirname(report), exist_ok=True)
open(report, "w").write('<?xml version="1.0"?><testsuites><testsuite name="full">%s</testsuite></testsuites>' % "".join(cases))
rc = 1 if any(kind[n] == "red" for n in names) else 0
if os.path.exists("fullexit"):
    rc = int(open("fullexit").read().strip())
sys.exit(rc)
'''
COUNTER = r'''
import sys
open(sys.argv[1], "a").write("x\n")
'''

FULL_REPORT = ".pair/junit-full.xml"
NO_FRESH = {"PAIR_FRESH_TESTS": ""}


def count(path):
    try:
        return sum(1 for _ in open(path))
    except OSError:
        return 0


class GateFromFullBase(PairTestCase):
    """键为真;子类可以把 `includes` 改成 False / None(不写这个键)做对照组。"""

    includes = True

    def extra_config(self):
        return {}

    def setUp(self):
        self.outside = Path(tempfile.mkdtemp(prefix="pair-gatefull-"))
        self.addCleanup(shutil.rmtree, self.outside, True)
        (self.outside / "full.py").write_text(FULL_RUNNER, encoding="utf-8")
        (self.outside / "count.py").write_text(COUNTER, encoding="utf-8")
        self.gate = self.outside / "gate"
        self.fullc = self.outside / "full"
        self.affc = self.outside / "affected"
        q = lambda *a: " ".join(shlex.quote(str(x)) for x in a)
        self.gate_cmd = "%s && %s" % (q(sys.executable, self.outside / "count.py", self.gate), TEST_CMD)
        self.config = {
            "test_cmd": self.gate_cmd,
            "full_test_cmd": q(sys.executable, self.outside / "full.py", self.fullc, FULL_REPORT),
            "full_test_report": FULL_REPORT,
        }
        if self.includes is not None:
            self.config["full_includes_gate"] = self.includes
        self.config.update(self.extra_config())
        super().setUp()
        self.suite(A="green", B="green")

    # --- 场景 ---------------------------------------------------------
    def suite(self, **cases):
        for name, kind in cases.items():
            self.repo.write("suite/%s" % name, kind)
        self.repo.git("add", "suite")
        self.repo.git("commit", "-q", "-m", "chore: 全量套件的场景")

    def human_commit(self, rel, text="x"):
        self.repo.write(rel, text)
        self.repo.git("add", rel)
        self.repo.git("commit", "-q", "-m", "chore: 人类改了 %s" % rel)

    def pair(self, *args, role="tester", env=None):
        e = dict(NO_FRESH)
        e.update(env or {})
        return self.repo.run(*args, role=role, env=e)

    def verify(self, env=None):
        self.repo.write("docs/reviews/setup-verification-tester.md", setup_report("W1", "W2"))
        return self.pair(*VERIFY_OK, env=env)

    def dev_approve(self, env=None):
        return self.pair("handoff", "approve", "测试没问题", *EVIDENCE, role="dev", env=env)

    def gates(self):
        return count(self.gate)

    def fulls(self):
        return count(self.fullc)


# ---- 完成交接 ----------------------------------------------------------------------------------

class TestDoneUsesFull(GateFromFullBase):

    def setUp(self):
        super().setUp()
        self.repo.advance_to("review-test")
        self.human_commit("suite/C", "green")      # 内容变了:门禁的上一条记录对不上,原本要重跑

    def test_全量绿_完成交接时门禁一次都不执行(self):
        before_gate, before_full = self.gates(), self.fulls()
        r = self.dev_approve()
        self.assertEqual(r.code, 0, r)
        self.assertEqual(self.repo.state()["phase"], "idle")
        self.assertEqual(self.fulls() - before_full, 1, "全量照常跑一次")
        self.assertEqual(self.gates() - before_gate, 0, "门禁结论取自全量,不该再跑:\n%r" % r)

    def test_说明门禁结论取自全量(self):
        r = self.dev_approve()
        self.assertTrue(any("门禁" in ln and "全量" in ln for ln in r.text.splitlines()),
                        "要打印一行说明门禁结论取自全量:\n%r" % r)

    def test_全量报告有红_门禁_RED_按现有文案拒绝_门禁仍不执行(self):
        self.human_commit("suite/B", "red")
        before_gate = self.gates()
        r = self.dev_approve()
        self.assertRefused(r, "review-test 阶段结束时测试必须是 GREEN,现在是 RED")
        self.assertEqual(self.repo.state()["phase"], "review-test")
        self.assertEqual(self.gates() - before_gate, 0, "红的结论也取自全量")

    def test_只有变异存活_门禁单独跑一次且绿_完成_记下全量失败(self):
        self.human_commit("fullexit", "1")         # 报告无红、退出码非零
        before_gate = self.gates()
        r = self.dev_approve()
        self.assertEqual(self.repo.state()["phase"], "idle", "全量红只报告不阻断(退出码 2 是全量红的信号):\n%r" % r)
        self.assertEqual(self.gates() - before_gate, 1, "报告与退出码对不上,门禁要单独跑")
        self.assertTrue(self.repo.state()["last_full_failed"])

    def test_W61_照常_变成跳过的用例拦下完成(self):
        """完成时其余全量检查照常:先有一份基线(上一项完成时写的),这一次 B 变成跳过。"""
        self.assertAccepted(self.dev_approve())        # W1 完成,写下跑过的集合 A、B、C
        self.repo.advance_to("review-test", item="W2")
        self.human_commit("suite/B", "skip")
        r = self.dev_approve()
        self.assertRefused(r, "suite.B")
        self.assertEqual(self.repo.state()["phase"], "review-test")


class TestDoneControlKeyFalse(TestDoneUsesFull):
    """对照组:键为假,同一场景下门禁照旧跑。"""

    includes = False

    def test_全量绿_完成交接时门禁一次都不执行(self):
        before_gate = self.gates()
        r = self.dev_approve()
        self.assertEqual(r.code, 0, r)
        self.assertEqual(self.gates() - before_gate, 1, "键为假:门禁照旧单独跑")

    def test_说明门禁结论取自全量(self):
        r = self.dev_approve()
        self.assertFalse(any("门禁" in ln and "全量" in ln and "取" in ln for ln in r.text.splitlines()), r)

    def test_全量报告有红_门禁_RED_按现有文案拒绝_门禁仍不执行(self):
        """键为假:门禁(test_cmd)本身是绿的;全量的新红由 W59 拒绝,门禁跑了一次。"""
        self.human_commit("suite/B", "red")
        before_gate = self.gates()
        r = self.dev_approve()
        self.assertNotEqual(r.code, 0, r)
        self.assertNotIn("现在是 RED", r.text)
        self.assertEqual(self.gates() - before_gate, 1)


class TestDoneControlKeyMissing(TestDoneControlKeyFalse):
    """对照组:没写这个键 = 默认假。"""

    includes = None


class TestDoneAffectedNarrowing(GateFromFullBase):
    """affected 收窄时这次门禁命令不是 test_cmd,照旧单独跑(跑的是 affected 那条)。"""

    def extra_config(self):
        q = lambda *a: " ".join(shlex.quote(str(x)) for x in a)
        return {"affected_test_cmd": "%s && %s" % (q(sys.executable, self.outside / "count.py", self.affc), TEST_CMD)}

    def test_收窄时门禁单独跑(self):
        self.repo.advance_to("review-test")
        self.human_commit("suite/C", "green")
        before_aff, before_gate = count(self.affc), self.gates()
        r = self.dev_approve()
        self.assertEqual(r.code, 0, r)
        self.assertEqual(count(self.affc) - before_aff, 1, "收窄的门禁照旧单独跑:\n%r" % r)
        self.assertEqual(self.gates() - before_gate, 0, "前提:这次门禁命令是 affected 那条,不是 test_cmd")


# ---- verify-setup 与 status ---------------------------------------------------------------------

class TestVerifySetupUsesFull(GateFromFullBase):

    def test_verify_setup_先跑全量_门禁不执行_之后_status_也不跑(self):
        r = self.verify()
        self.assertAccepted(r)
        self.assertEqual(self.fulls(), 1)
        self.assertEqual(self.gates(), 0, "verify-setup:门禁结论取自全量\n%r" % r)
        st = self.pair("status")
        self.assertAccepted(st)
        self.assertIn("GREEN", st.out)
        self.assertEqual(self.gates(), 0, "verify-setup 之后的 status 不再跑门禁:\n%r" % st)
        self.assertEqual(self.fulls(), 1, "status 不跑全量")

    def test_全量红_status_报_RED_红用例取自全量报告_门禁不执行(self):
        self.suite(B="red")
        self.verify()
        st = self.pair("status")
        self.assertIn("RED", st.out)
        self.assertIn("红: suite.B", st.out)
        self.assertNotIn("红: suite.A", st.out)
        self.assertEqual(self.gates(), 0, st)

    def test_报告被删_status_单独跑门禁(self):
        self.assertAccepted(self.verify())
        (self.repo.dir / FULL_REPORT).unlink()
        self.assertAccepted(self.pair("status"))
        self.assertEqual(self.gates(), 1)

    def test_报告被改_哈希对不上_status_单独跑门禁(self):
        self.assertAccepted(self.verify())
        p = self.repo.dir / FULL_REPORT
        p.write_text(p.read_text(encoding="utf-8") + "<!-- 改过 -->", encoding="utf-8")
        self.assertAccepted(self.pair("status"))
        self.assertEqual(self.gates(), 1, "报告仍读得出、仍是绿的,但哈希对不上(W58)")

    def test_报告读不出_门禁单独跑(self):
        self.assertAccepted(self.verify())
        (self.repo.dir / FULL_REPORT).write_text("不是 XML", encoding="utf-8")
        self.assertAccepted(self.pair("status"))
        self.assertEqual(self.gates(), 1)

    def test_只有变异存活_verify_setup_单独跑门禁(self):
        self.human_commit("fullexit", "1")
        self.verify()
        self.assertEqual(self.gates(), 1, "报告无红、退出码非零:与退出码不一致,不认")

    def test_内容变了_全量记录对不上_status_单独跑门禁(self):
        self.assertAccepted(self.verify())
        self.human_commit("suite/C", "green")
        self.assertAccepted(self.pair("status"))
        self.assertEqual(self.gates(), 1)
        self.assertEqual(self.fulls(), 1, "status 不为了取结论去跑全量")

    def test_PAIR_TEST_CMD_覆盖_不认全量_即使与_test_cmd_相同(self):
        self.assertAccepted(self.verify())
        self.assertAccepted(self.pair("status", env={"PAIR_TEST_CMD": self.gate_cmd}))
        self.assertEqual(self.gates(), 1)

    def test_PAIR_FRESH_TESTS_门禁照旧单独跑(self):
        self.assertAccepted(self.verify(env={"PAIR_FRESH_TESTS": "1"}))
        self.assertEqual(self.gates(), 1)


class TestVerifySetupControlKeyFalse(GateFromFullBase):

    includes = False

    def test_verify_setup_门禁照旧跑一次_status_复用门禁自己的记录(self):
        self.assertAccepted(self.verify())
        self.assertEqual(self.gates(), 1)
        self.assertAccepted(self.pair("status"))
        self.assertEqual(self.gates(), 1, "W57 的复用照旧")

    def test_全量红_status_照旧_GREEN(self):
        self.suite(B="red")
        self.verify()
        st = self.pair("status")
        self.assertIn("GREEN", st.out)
        self.assertNotIn("红: suite.B", st.out)


ARTIFACT_RUNNER = r'''
import os, runpy, sys
p = os.path.join("tests", "artifact")
open(p, "a").write("又跑了一次\n")       # 每次长度都变:同一秒内等长改写会被 git 的 stat 缓存当成没变
sys.argv = sys.argv[1:]
runpy.run_path(sys.argv[0], run_name="__main__")
'''


class TestFullRewritesTrackedArtifact(GateFromFullBase):
    """全量改写一个被跟踪的产物(本仓库的 `mutation_check.py` 会改写 `tests/conformance/mutation-cache.json`):
    跑完之后内容指纹变了,全量记录对不上当前内容。门禁照旧单独跑(契约:指纹要相等),但全量不该因此再跑一遍 ——
    否则键为真反倒比键为假多跑一整套。"""

    def extra_config(self):
        (self.outside / "artifact.py").write_text(ARTIFACT_RUNNER, encoding="utf-8")
        q = lambda *a: " ".join(shlex.quote(str(x)) for x in a)
        return {"full_test_cmd": q(sys.executable, self.outside / "artifact.py",
                                   self.outside / "full.py", self.fullc, FULL_REPORT)}

    def setUp(self):
        super().setUp()
        self.human_commit("tests/artifact", "0\n")
        self.human_commit("src/artifact", "对应的实现\n")

    def test_verify_setup_全量只跑一次(self):
        r = self.verify()
        self.assertEqual(self.fulls(), 1, "全量改写了被跟踪的产物之后又被跑了一遍:\n%r" % r)

    def test_完成交接_全量只跑一次(self):
        self.repo.advance_to("review-test")
        self.human_commit("suite/C", "green")
        before = self.fulls()
        self.dev_approve()
        self.assertEqual(self.fulls() - before, 1)


class TestFullRewritesTrackedArtifactKeyFalse(TestFullRewritesTrackedArtifact):
    """对照组:键为假时本来就只跑一次。"""

    includes = False


class TestNeedsFullReport(GateFromFullBase):
    """键为真但没配 `full_test_report`:无从取结论,门禁照旧跑。"""

    def setUp(self):
        super().setUp()
        cfg_path = self.repo.dir / ".pair" / "config.json"
        cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
        cfg["full_test_report"] = None
        cfg_path.write_text(json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
        self.repo.git("add", ".pair/config.json")
        self.repo.git("commit", "-q", "-m", "chore: 人类去掉 full_test_report")

    def test_没配全量报告_门禁照旧跑(self):
        self.assertAccepted(self.verify())
        self.assertEqual(self.gates(), 1)


if __name__ == "__main__":
    import unittest
    unittest.main()
