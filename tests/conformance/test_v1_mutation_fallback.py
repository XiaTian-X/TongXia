# -*- coding: utf-8 -*-
"""W103:新变异的回退分两段 —— 先跑本工作项改过的测试文件,没抓到再用 `run.py` 并行跑其余。

契约「新变异的回退分两段」。

- 变异没有缓存抓手、`.pair/state.json` 有 `item_base`:第一段只跑本工作项改过的测试文件(`item_base` 到工作区的改动,加未跟踪的测试文件);有失败即抓到。
- 第一段没抓到,或没有 `item_base`、本项没改测试文件:第二段用 `run.py` 的并行运行器跑其余测试文件;有失败即抓到。
- 抓到:缓存记抓到的测试,格式不变。两段都没失败:报存活。基线、预检、指纹闸、隔离副本不变(W33)。

"第二段没跑"从调用记录看:假的隔离副本里每个测试模块跑起来就往一个记录文件里追加一行(模块名与 `PAIR_MUTATION_RUN` 的值)。
`run.py` 是真的那一份,复制进假副本;它按自己所在目录收集用例。
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mutation_check as MUT  # noqa: E402

PAIR_REL = MUT.PAIR_REL
TESTS_REL = "tests/conformance"

# 每个假模块:跑起来就记一行;副本里的 pair.py 含 `CATCH_<模块>` 时失败(扮演"抓到了变异")。
MODULE = '''import os, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
class T(unittest.TestCase):
    def test_x(self):
        with open(os.environ["W103_MARK"], "a") as f:
            f.write("%s %s\\n" % (__name__, os.environ.get("PAIR_MUTATION_RUN", "-")))
        src = (ROOT / {pair!r}).read_text(encoding="utf-8")
        self.assertNotIn("CATCH_" + __name__, src)
'''


class FakeCopy(unittest.TestCase):
    """一份假的隔离副本:pair.py 一行、三个测试模块、真的 run.py。"""

    MODULES = ("test_mine", "test_other", "test_third")

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="w103-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.dst = self.tmp / "repo"
        self.mark = self.tmp / "mark.log"
        self.mark.write_text("", encoding="utf-8")
        (self.dst / PAIR_REL).parent.mkdir(parents=True)
        self.pair("# 未变异\nOLD = 1\n")
        tests = self.dst / TESTS_REL
        tests.mkdir(parents=True)
        shutil.copy(str(HERE / "run.py"), str(tests / "run.py"))
        for m in self.MODULES:
            (tests / ("%s.py" % m)).write_text(MODULE.format(pair=PAIR_REL), encoding="utf-8")
        patcher = mock.patch.dict(os.environ, {"W103_MARK": str(self.mark)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def pair(self, text):
        (self.dst / PAIR_REL).write_text(text, encoding="utf-8")

    def ran(self):
        """[(模块, PAIR_MUTATION_RUN)] 按跑的顺序。"""
        return [tuple(ln.split()) for ln in self.mark.read_text(encoding="utf-8").splitlines() if ln.strip()]

    def modules_ran(self):
        return [m for m, _ in self.ran()]


class TestFallbackStages(FakeCopy):

    def test_抓手在本项文件里_只跑第一段(self):
        self.pair("CATCH_test_mine\n")
        rc, fails, stage = MUT.fallback(self.dst, ["test_mine"], 2)
        self.assertNotEqual(rc, 0)
        self.assertEqual(stage, "第一段")
        self.assertEqual(fails, ["test_mine.T.test_x"])
        self.assertEqual(self.modules_ran(), ["test_mine"], "第二段不该跑")

    def test_抓手在别处_第二段抓到_第一段的模块不重跑(self):
        self.pair("CATCH_test_other\n")
        rc, fails, stage = MUT.fallback(self.dst, ["test_mine"], 2)
        self.assertNotEqual(rc, 0, "第二段的失败要算抓到")
        self.assertEqual(stage, "第二段")
        self.assertEqual(fails, ["test_other.T.test_x"])
        ran = self.modules_ran()
        self.assertEqual(ran[0], "test_mine", "先跑第一段")
        self.assertEqual(ran.count("test_mine"), 1, "第一段的不在第二段重跑")
        self.assertIn("test_other", ran)

    def test_两段都没失败_返回零(self):
        rc, fails, _ = MUT.fallback(self.dst, ["test_mine"], 2)
        self.assertEqual(rc, 0)
        self.assertEqual(fails, [])
        self.assertEqual(sorted(self.modules_ran()), ["test_mine", "test_other", "test_third"])

    def test_本项没改测试文件_直接第二段(self):
        self.pair("CATCH_test_mine\n")
        rc, fails, stage = MUT.fallback(self.dst, [], 2)
        self.assertNotEqual(rc, 0)
        self.assertEqual(stage, "第二段")
        self.assertEqual(fails, ["test_mine.T.test_x"])
        self.assertIn("test_mine", self.modules_ran())

    def test_两段都带_PAIR_MUTATION_RUN(self):
        MUT.fallback(self.dst, ["test_mine"], 2)
        self.assertEqual({v for _, v in self.ran()}, {"1"}, self.ran())
        self.assertEqual(len(self.ran()), 3, "两段都跑过")

    def test_第一段有两个模块_都在第一段跑(self):
        self.pair("CATCH_test_other\n")
        rc, fails, stage = MUT.fallback(self.dst, ["test_mine", "test_other"], 2)
        self.assertEqual(stage, "第一段")
        self.assertNotIn("test_third", self.modules_ran())


class TestCheckOneUsesFallback(FakeCopy):
    """`check_one` 把第一段的模块名与第二段的进程数交给回退;快路径与判定不变。"""

    def setUp(self):
        super().setUp()
        self.pair("# 未变异\nGUARD = True\n")
        patcher = mock.patch.object(MUT, "isolated_copy", self.fresh_copy)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fresh_copy(self, tmp):
        dst = Path(tmp) / "repo"
        shutil.copytree(str(self.dst), str(dst))
        return dst

    def test_没有缓存_第一段抓到_缓存记抓到的测试(self):
        name, status, fails, note = MUT.check_one(
            ("m", "GUARD = True", "GUARD = False  # CATCH_test_mine", [], ["test_mine"], 2))
        self.assertEqual(status, "caught")
        self.assertEqual(fails, ["test_mine.T.test_x"])
        self.assertIn("第一段", note)
        self.assertEqual(self.modules_ran(), ["test_mine"])

    def test_没有缓存_第二段抓到(self):
        name, status, fails, note = MUT.check_one(
            ("m", "GUARD = True", "GUARD = False  # CATCH_test_third", [], ["test_mine"], 2))
        self.assertEqual(status, "caught")
        self.assertEqual(fails, ["test_third.T.test_x"])
        self.assertIn("第二段", note)

    def test_两段都没抓到_报存活(self):
        name, status, fails, note = MUT.check_one(
            ("m", "GUARD = True", "GUARD = False", [], ["test_mine"], 2))
        self.assertEqual(status, "survived")

    def test_缓存抓手还抓得到_不走回退(self):
        name, status, fails, note = MUT.check_one(
            ("m", "GUARD = True", "GUARD = False  # CATCH_test_other", ["test_other.T.test_x"], ["test_mine"], 2))
        self.assertEqual((status, note), ("caught", "缓存命中"))
        self.assertEqual(self.modules_ran(), ["test_other"])

    def test_缓存抓手抓不到了_回退两段(self):
        name, status, fails, note = MUT.check_one(
            ("m", "GUARD = True", "GUARD = False  # CATCH_test_third", ["test_other.T.test_x"], ["test_mine"], 2))
        self.assertEqual(status, "caught")
        self.assertIn("缓存已失效", note)
        self.assertIn("第二段", note)
        self.assertEqual(fails, ["test_third.T.test_x"])

    def test_变异点没匹配到_照旧报没匹配到(self):
        name, status, fails, note = MUT.check_one(("m", "NO SUCH LINE", "x", [], ["test_mine"], 2))
        self.assertEqual(status, "unmatched")
        self.assertEqual(self.ran(), [])


class TestItemTestModules(unittest.TestCase):
    """本工作项改过的测试文件:`item_base` 到工作区的改动,加未跟踪的;只认 `tests/conformance/test_*.py`。"""

    def setUp(self):
        self.repo = Path(tempfile.mkdtemp(prefix="w103-repo-"))
        self.addCleanup(shutil.rmtree, self.repo, True)
        self.git("init", "-q")
        self.git("config", "user.email", "w103@test")
        self.git("config", "user.name", "w103")
        self.git("config", "commit.gpgsign", "false")
        for name in ("test_a.py", "test_c.py", "test_keep.py", "harness.py"):
            self.write("%s/%s" % (TESTS_REL, name), "# v1\n")
        self.write(".gitignore", "%s/test_ignored.py\n" % TESTS_REL)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        self.base = self.git("rev-parse", "HEAD").strip()
        self.state({"item": "W1", "item_base": self.base})

    def git(self, *args):
        return subprocess.run(("git",) + args, cwd=str(self.repo), check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode("utf-8")

    def write(self, rel, text):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def state(self, st):
        self.write(".pair/state.json", json.dumps(st))

    def test_改过的_未跟踪的_基线之后提交的都算(self):
        self.write("%s/test_e.py" % TESTS_REL, "# 新\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "spec 回合提交了 test_e")
        self.write("%s/test_a.py" % TESTS_REL, "# v2\n")         # 工作区改动
        self.write("%s/test_b.py" % TESTS_REL, "# 未跟踪\n")      # 未跟踪
        self.assertEqual(MUT.item_test_modules(self.repo), ["test_a", "test_b", "test_e"])

    def test_不是测试文件的不算(self):
        self.write("%s/harness.py" % TESTS_REL, "# v2\n")
        self.write("%s/notes.py" % TESTS_REL, "# 未跟踪\n")
        self.write("%s/sub/test_d.py" % TESTS_REL, "# 子目录\n")
        self.write("tests/test_elsewhere.py", "# 别的目录\n")
        self.assertEqual(MUT.item_test_modules(self.repo), [])

    def test_删掉的不算(self):
        (self.repo / TESTS_REL / "test_c.py").unlink()
        self.assertEqual(MUT.item_test_modules(self.repo), [])

    def test_被忽略的未跟踪文件不算(self):
        self.write("%s/test_ignored.py" % TESTS_REL, "# 被忽略\n")
        self.assertEqual(MUT.item_test_modules(self.repo), [])

    def test_没有_item_base_返回空(self):
        self.write("%s/test_a.py" % TESTS_REL, "# v2\n")
        self.state({"item": None, "item_base": None})
        self.assertEqual(MUT.item_test_modules(self.repo), [])

    def test_没有状态文件返回空(self):
        (self.repo / ".pair" / "state.json").unlink()
        self.assertEqual(MUT.item_test_modules(self.repo), [])

    def test_item_base_不存在的提交_返回空(self):
        self.write("%s/test_a.py" % TESTS_REL, "# v2\n")
        self.state({"item": "W1", "item_base": "0" * 40})
        self.assertEqual(MUT.item_test_modules(self.repo), [])


SLOW = '''import os, time, unittest
class T(unittest.TestCase):
    def test_x(self):
        time.sleep(40)
        with open(os.environ["W103_MARK"], "a") as f:
            f.write("%s -\\n" % __name__)
'''


class TestSecondStageStopsAtFirstFailure(FakeCopy):
    """第二段"有失败即抓到":一个分片红了就停掉其余分片,不等整套跑完(`run.py --failfast`)。

    假副本里多一个要睡 40 秒的模块;第二段被别的模块抓到时,它不该跑完。"""

    def setUp(self):
        super().setUp()
        (self.dst / TESTS_REL / "test_zz_slow.py").write_text(SLOW, encoding="utf-8")

    def test_第二段抓到后不等慢分片(self):
        import time
        self.pair("CATCH_test_other\n")
        t0 = time.time()
        rc, fails, stage = MUT.fallback(self.dst, ["test_mine"], 4)
        self.assertLess(time.time() - t0, 25, "慢分片被等完了")
        self.assertNotEqual(rc, 0)
        self.assertEqual((stage, fails), ("第二段", ["test_other.T.test_x"]))
        self.assertNotIn("test_zz_slow", self.modules_ran())

    def test_run_py_failfast_停掉其余分片_退出码仍是红(self):
        import time
        self.pair("CATCH_test_mine\n")
        t0 = time.time()
        proc = subprocess.run([sys.executable, str(self.dst / TESTS_REL / "run.py"), "-j", "4", "--failfast"],
                              cwd=str(self.dst), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertLess(time.time() - t0, 25)
        self.assertEqual(proc.returncode, 1, proc.stdout.decode("utf-8"))
        self.assertEqual(MUT._ids(proc.stdout.decode("utf-8")), ["test_mine.T.test_x"])


class TestRunPyExclude(FakeCopy):

    def listed(self, *args):
        out = subprocess.run([sys.executable, str(self.dst / TESTS_REL / "run.py"), "--list"] + list(args),
                             cwd=str(self.dst), stdout=subprocess.PIPE, stderr=subprocess.STDOUT).stdout
        return sorted({ln.split(".")[0] for ln in out.decode("utf-8").splitlines() if ln.startswith("test_")})

    def test_exclude_去掉整名对得上的模块(self):
        self.assertEqual(self.listed("--exclude", "test_other"), ["test_mine", "test_third"])

    def test_exclude_可以重复(self):
        self.assertEqual(self.listed("--exclude", "test_other", "--exclude", "test_mine"), ["test_third"])

    def test_exclude_不做模糊匹配(self):
        self.assertEqual(self.listed("--exclude", "test_oth"), ["test_mine", "test_other", "test_third"])

    def test_不带_exclude_照旧全列(self):
        self.assertEqual(self.listed(), ["test_mine", "test_other", "test_third"])


if __name__ == "__main__":
    unittest.main()
