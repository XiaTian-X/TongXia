# -*- coding: utf-8 -*-
"""W105:`run.py` 的 JUnit 报告写出跳过。

契约「测试报告写出跳过」:

- 跳过的用例在报告里带 `<skipped/>`;失败或出错照旧 `<failure/>`;
- `pair.py` 读报告不改 —— `junit_executed` 本来就不把带 `<skipped/>` 的算跑过(W61);
- 端到端:一条用例变成跳过,完成交接被 W61 拦下。

跳过的几种来源都要认:方法上的 `skipIf`、方法里的 `skipTest`、类上的 `skip`、`setUpClass` 里抛 `SkipTest`、
`setUpModule` 里抛 `SkipTest`。后两种在 unittest 里只留一个占位(`setUpClass (模块.类)`),要展开成它管着的用例。
分片的输出要与原来的 `python -m unittest -q` 逐字一样(去掉耗时),`FAIL:` 行的解析、`run.py` 的汇总都靠它。
"""

import importlib.util
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

import run as runner
from harness import EVIDENCE, VERIFY_OK, PairTestCase, setup_report

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


def _load_pair():
    spec = importlib.util.spec_from_file_location(
        "pair_for_run_skipped", REPO / ".agents" / "skills" / "pair-protocol" / "scripts" / "pair.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PAIR = _load_pair()

SKIPPY = '''import unittest


class T(unittest.TestCase):

    def test_green(self):
        pass

    def test_red(self):
        self.assertEqual(1, 2)

    def test_boom(self):
        raise RuntimeError("出错")

    @unittest.skipIf(True, "方法上的 skipIf")
    def test_skip_decorator(self):
        pass

    def test_skip_inline(self):
        self.skipTest("方法里的 skipTest")

    def test_跳过_中文名(self):
        self.skipTest("中文 ID 也要写出")


@unittest.skip("类上的 skip")
class Whole(unittest.TestCase):

    def test_a(self):
        pass

    def test_b(self):
        pass


class SetupSkip(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        raise unittest.SkipTest("setUpClass 里跳过")

    def test_c(self):
        pass

    def test_d(self):
        pass
'''

MODULE_SKIP = '''import unittest


def setUpModule():
    raise unittest.SkipTest("setUpModule 里跳过")


class M(unittest.TestCase):

    def test_e(self):
        pass
'''

SKIPPED = {
    "test_skippy.T.test_skip_decorator", "test_skippy.T.test_skip_inline", "test_skippy.T.test_跳过_中文名",
    "test_skippy.Whole.test_a", "test_skippy.Whole.test_b",
    "test_skippy.SetupSkip.test_c", "test_skippy.SetupSkip.test_d",
    "test_zmodskip.M.test_e",
}
FAILED = {"test_skippy.T.test_red", "test_skippy.T.test_boom"}
GREEN = {"test_skippy.T.test_green"}


def cases(path):
    """{ID: "failure" | "skipped" | ""}"""
    out = {}
    for case in ET.parse(str(path)).getroot().iter("testcase"):
        kids = [c.tag for c in case]
        out["%s.%s" % (case.get("classname"), case.get("name"))] = kids[0] if kids else ""
    return out


class TestJunitXml(unittest.TestCase):

    def test_跳过的带_skipped_红的带_failure_其余空(self):
        xml = runner.junit_xml(["m.C.a", "m.C.b", "m.C.c"], {"m.C.b"}, {"m.C.c"})
        root = ET.fromstring(xml)
        got = {"%s.%s" % (c.get("classname"), c.get("name")): [k.tag for k in c] for c in root.iter("testcase")}
        self.assertEqual(got, {"m.C.a": [], "m.C.b": ["failure"], "m.C.c": ["skipped"]})

    def test_计数(self):
        suite = ET.fromstring(runner.junit_xml(["m.C.a", "m.C.b", "m.C.c", "m.C.d"], {"m.C.b"}, {"m.C.c", "m.C.d"})).find("testsuite")
        self.assertEqual((suite.get("tests"), suite.get("failures"), suite.get("skipped")), ("4", "1", "2"))

    def test_不给跳过集合时与原来一样(self):
        xml = runner.junit_xml(["m.C.a", "m.C.b"], {"m.C.b"})
        self.assertNotIn("<skipped", xml)
        self.assertIn("<failure/>", xml)

    def test_pair_py_读出的跑过集合不含跳过的(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "r.xml"
            p.write_text(runner.junit_xml(["m.C.a", "m.C.b", "m.C.c"], {"m.C.b"}, {"m.C.c"}), encoding="utf-8")
            self.assertEqual(sorted(PAIR.junit_executed(p)), ["m.C.a", "m.C.b"])
            self.assertEqual(PAIR.junit_failures(p), ["m.C.b"])


class FakeHolder:
    def __init__(self, tid):
        self._id = tid

    def id(self):
        return self._id


class TestSkippedIds(unittest.TestCase):

    SHARD = ["m.A.t1", "m.A.t2", "m.B.t3", "m2.C.t4", "m.AB.t5"]

    def test_普通跳过原样(self):
        self.assertEqual(runner.skipped_ids([(FakeHolder("m.A.t1"), "r")], self.SHARD), {"m.A.t1"})

    def test_setUpClass_占位展开成这个类的用例_不误伤同前缀的类(self):
        self.assertEqual(runner.skipped_ids([(FakeHolder("setUpClass (m.A)"), "r")], self.SHARD), {"m.A.t1", "m.A.t2"})

    def test_setUpModule_占位展开成这个模块的用例(self):
        self.assertEqual(runner.skipped_ids([(FakeHolder("setUpModule (m)"), "r")], self.SHARD),
                         {"m.A.t1", "m.A.t2", "m.B.t3", "m.AB.t5"})

    def test_没有跳过是空集(self):
        self.assertEqual(runner.skipped_ids([], self.SHARD), set())


class RunnerCopy(unittest.TestCase):
    """临时目录里的一份 `run.py` 加两个模块(同 W62 的写法,不往本仓库测试目录里放红用例)。"""

    def setUp(self):
        self.dir = Path(tempfile.mkdtemp(prefix="run-skipped-"))
        self.addCleanup(shutil.rmtree, self.dir, True)
        shutil.copy2(HERE / "run.py", self.dir / "run.py")
        (self.dir / "test_skippy.py").write_text(SKIPPY, encoding="utf-8")
        (self.dir / "test_zmodskip.py").write_text(MODULE_SKIP, encoding="utf-8")
        self.report = self.dir / "junit.xml"

    def run_runner(self, *args):
        proc = subprocess.run([sys.executable, str(self.dir / "run.py")] + list(args), cwd=str(self.dir),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return proc.returncode, proc.stdout.decode("utf-8", "replace")


class TestReportEndToEnd(RunnerCopy):

    def check(self, jobs):
        rc, text = self.run_runner("-j", str(jobs), "--junit-xml", str(self.report))
        self.assertEqual(rc, 1, text)
        got = cases(self.report)
        self.assertEqual({i for i, k in got.items() if k == "skipped"}, SKIPPED, text)
        self.assertEqual({i for i, k in got.items() if k == "failure"}, FAILED)
        self.assertEqual({i for i, k in got.items() if k == ""}, GREEN)

    def test_单进程(self):
        self.check(1)

    def test_多进程(self):
        self.check(4)

    def test_pair_py_读报告_跳过的不算跑过_与退出码一致(self):
        rc, _ = self.run_runner("-j", "3", "--junit-xml", str(self.report))
        self.assertEqual(sorted(PAIR.junit_executed(self.report)), sorted(FAILED | GREEN))
        failed, warning = PAIR.read_report(self.dir, "junit.xml", rc)
        self.assertIsNone(warning)
        self.assertEqual(set(failed), FAILED)

    def test_全绿加跳过_退出码零(self):
        (self.dir / "test_skippy.py").write_text(
            SKIPPY.replace("self.assertEqual(1, 2)", "pass").replace('raise RuntimeError("出错")', "pass"), encoding="utf-8")
        rc, text = self.run_runner("-j", "2", "--junit-xml", str(self.report))
        self.assertEqual(rc, 0, text)
        self.assertRegex(text, r"— 全绿")
        self.assertEqual({i for i, k in cases(self.report).items() if k == "skipped"}, SKIPPED)

    def test_failfast_停掉的分片不拖垮报告(self):
        """被停掉的分片没写跳过清单:报告照写,运行器不因缺文件而崩。慢模块保证确实有分片被停掉。"""
        import time
        (self.dir / "test_zzslow.py").write_text(
            "import time, unittest\n\nclass Z(unittest.TestCase):\n    def test_slow(self):\n        time.sleep(40)\n",
            encoding="utf-8")
        t0 = time.time()
        rc, text = self.run_runner("-j", "4", "--failfast", "--junit-xml", str(self.report))
        self.assertLess(time.time() - t0, 25, "前提:慢分片被停掉了")
        self.assertEqual(rc, 1, text)
        self.assertTrue(self.report.exists(), text)
        self.assertTrue(set(cases(self.report)) >= FAILED | GREEN | SKIPPED | {"test_zzslow.Z.test_slow"})


class TestShardOutputUnchanged(RunnerCopy):
    """分片换成 `run.py --shard` 之后,输出与 `python -m unittest -q` 逐字一样(去掉耗时那一行里的秒数)。"""

    @staticmethod
    def norm(text):
        return re.sub(r"Ran (\d+) tests? in [\d.]+s", r"Ran \1 tests in Xs", text)

    def test_有红有跳过时逐字一样(self):
        ids = sorted(SKIPPED | FAILED | GREEN)
        plain = subprocess.run([sys.executable, "-m", "unittest", "-q"] + ids, cwd=str(self.dir),
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        skips = self.dir / "skips.txt"
        shard = subprocess.run([sys.executable, str(self.dir / "run.py"), "--shard", str(skips)] + ids, cwd=str(self.dir),
                               stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(shard.returncode, plain.returncode)
        self.assertEqual(self.norm(shard.stdout.decode("utf-8")), self.norm(plain.stdout.decode("utf-8")))
        self.assertEqual(set(skips.read_text(encoding="utf-8").split()), SKIPPED)

    def test_全绿时退出码零_failfast_透传(self):
        ids = sorted(GREEN | SKIPPED)
        skips = self.dir / "skips.txt"
        shard = subprocess.run([sys.executable, str(self.dir / "run.py"), "--shard", str(skips), "-f"] + ids,
                               cwd=str(self.dir), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(shard.returncode, 0, shard.stdout)
        red = subprocess.run([sys.executable, str(self.dir / "run.py"), "--shard", str(skips), "-f",
                              "test_skippy.T.test_boom", "test_skippy.T.test_red"],
                             cwd=str(self.dir), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(red.returncode, 1)
        self.assertEqual(len(runner.failed_ids([red.stdout.decode("utf-8")])), 1, "-f:第一个红就停")


# ---- 端到端:一条用例变成跳过,完成交接被 W61 拦下 -------------------------------------------

CT = "ct"
SUITE = '''import os, unittest

HERE = os.path.dirname(os.path.abspath(__file__))


class S(unittest.TestCase):

    def test_a(self):
        pass

    @unittest.skipIf(os.path.exists(os.path.join(HERE, "SKIP_B")), "B 被关掉了")
    def test_b(self):
        pass
'''
FULL_REPORT = ".pair/junit-full.xml"


class TestSkipBecomesVanished(PairTestCase):
    """全量命令就是 `run.py --junit-xml`:用例 B 变成跳过,W61 拦下完成交接、点名 B。"""

    def setUp(self):
        q = lambda *a: " ".join(shlex.quote(str(x)) for x in a)
        self.config = {
            "full_test_cmd": q(sys.executable, "%s/run.py" % CT, "-j", "2", "--junit-xml", FULL_REPORT),
            "full_test_report": FULL_REPORT,
        }
        super().setUp()
        (self.repo.dir / CT).mkdir(exist_ok=True)
        shutil.copy2(HERE / "run.py", self.repo.dir / CT / "run.py")
        self.repo.write("%s/test_suite.py" % CT, SUITE)
        self.repo.write(".gitignore", self.repo.read(".gitignore") + "__pycache__/\n")    # 真项目由 init 写上(W113)
        self.repo.git("add", CT, ".gitignore")
        self.repo.git("commit", "-q", "-m", "chore: 全量套件")
        self.repo.write("docs/reviews/setup-verification-tester.md", setup_report("W1", "W2"))
        self.assertAccepted(self.repo.run(*VERIFY_OK, role="tester", env={"PAIR_FRESH_TESTS": ""}))
        self.repo.advance_to("review-test")

    def dev_approve(self):
        return self.repo.run("handoff", "approve", "测试没问题", *EVIDENCE, role="dev", env={"PAIR_FRESH_TESTS": ""})

    def test_B_变成跳过_完成被拒_点名_B(self):
        self.repo.write("%s/SKIP_B" % CT, "")
        self.repo.git("add", CT)
        self.repo.git("commit", "-q", "-m", "chore: 关掉 B")
        r = self.dev_approve()
        self.assertNotEqual(r.code, 0, r)
        self.assertIn("test_suite.S.test_b", r.text)
        self.assertNotIn("test_suite.S.test_a", r.text)
        self.assertEqual(self.repo.state()["phase"], "review-test")

    def test_对照组_都还在跑_完成放行(self):
        r = self.dev_approve()
        self.assertEqual(r.code, 0, r)
        self.assertEqual(self.repo.state()["phase"], "idle")


if __name__ == "__main__":
    unittest.main()
