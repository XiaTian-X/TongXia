# -*- coding: utf-8 -*-
"""W113:测试结果不取决于会话里有没有 `PYTHONDONTWRITEBYTECODE`。

契约「测试结果不取决于会话环境」:`run.py` 起分片、`mutation_check.py` 起基线 / 预检 / 快路径 / 回退两段时,
子进程环境里都没有这个变量(键不存在,不是空串),无论调用方带没带、值是什么;其余变量照旧传下去,
`PAIR_MUTATION_RUN` 在各处设与不设不变。

每一处都**真的起一次子进程**:被起的东西(分片里的用例、假的 `run.py`)把自己的环境写进仓库外的记录文件,用例读它。
只断言那个公共函数的话,哪一处忘了用它看不出来。
"""

import importlib.util
import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import harness as H  # noqa: E402
import mutation_check as MUT  # noqa: E402

VAR = "PYTHONDONTWRITEBYTECODE"
OTHER = "W113_OTHER"
DUMP = '''
import json, os
with open(os.environ["W113_MARK"], "a") as f:
    f.write(json.dumps({"who": %r, "env": dict(os.environ)}) + "\\n")
'''
FAKE_TEST = '''import unittest


class T(unittest.TestCase):
    def test_x(self):
''' + "".join("        %s\n" % ln if ln else "\n" for ln in (DUMP % "unittest").splitlines())


class EnvBase(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="w113-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.mark = self.tmp / "mark.jsonl"
        self.conf = self.tmp / "repo" / "tests" / "conformance"
        self.conf.mkdir(parents=True)
        (self.conf / "test_env.py").write_text(FAKE_TEST, encoding="utf-8")
        env = mock.patch.dict(os.environ, {"W113_MARK": str(self.mark), OTHER: "照旧传"})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("PAIR_MUTATION_RUN", None)

    def seen(self, action):
        """调用方带着这个变量的几种取值各跑一次 action,返回子进程记下的全部记录。"""
        out = []
        for value in ("1", "0", ""):
            self.mark.write_text("", encoding="utf-8")
            with mock.patch.dict(os.environ, {VAR: value}):
                action()
                self.assertEqual(os.environ.get(VAR), value, "调用方自己的环境不该被改")
            got = [json.loads(ln) for ln in self.mark.read_text(encoding="utf-8").splitlines()]
            self.assertTrue(got, "没有起子进程,这一处什么都没测到")
            out += got
        return out

    def assertClean(self, records, who, mutation_run):
        self.assertEqual({r["who"] for r in records}, set(who))
        for r in records:
            self.assertNotIn(VAR, r["env"], r["who"])
            self.assertEqual(r["env"].get(OTHER), "照旧传")
            self.assertEqual(r["env"].get("PAIR_MUTATION_RUN"), mutation_run)


class TestRunShards(EnvBase):

    def test_分片进程里没有这个变量_其余照旧(self):
        shutil.copy2(HERE / "run.py", self.conf / "run.py")
        spec = importlib.util.spec_from_file_location("w113_run", str(self.conf / "run.py"))
        runner = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(runner)
        for failfast in (False, True):
            with self.subTest(failfast=failfast), mock.patch.object(sys, "stdout", open(os.devnull, "w")) as null:
                self.addCleanup(null.close)
                self.assertClean(self.seen(lambda: self.assertEqual(
                    runner.run(["test_env.T.test_x"], 1, failfast=failfast), 0)), ["unittest"], None)


class TestMutationCheck(EnvBase):

    def setUp(self):
        super().setUp()
        (self.conf / "run.py").write_text(DUMP % "run.py", encoding="utf-8")
        self.root = self.tmp / "repo"
        # 基线与预检自己建隔离副本:换成把假仓库整份复制过去
        p = mock.patch.object(MUT, "isolated_copy", side_effect=self.fake_copy)
        p.start()
        self.addCleanup(p.stop)
        for name in ("save_cache", "save_baseline_record", "drop_baseline_record"):    # 不写真仓库里的记录
            p = mock.patch.object(MUT, name)
            p.start()
            self.addCleanup(p.stop)
        null = open(os.devnull, "w")
        self.addCleanup(null.close)
        p = mock.patch.object(sys, "stdout", null)
        p.start()
        self.addCleanup(p.stop)

    def fake_copy(self, tmp):
        dst = Path(tmp) / "repo"
        shutil.copytree(self.root, dst)
        return dst

    def test_基线(self):
        self.assertClean(self.seen(lambda: MUT.run_baseline(1)), ["run.py"], None)

    def test_no_baseline_预检(self):
        self.assertClean(self.seen(lambda: MUT.precheck_no_baseline(1)), ["run.py"], "1")

    def test_快路径_与全量单进程(self):
        self.assertClean(self.seen(lambda: MUT.run_suite(self.root, ["test_env.T.test_x"])), ["unittest"], "1")
        self.assertClean(self.seen(lambda: MUT.run_suite(self.root)), ["unittest"], "1")

    def test_回退两段(self):
        self.assertClean(self.seen(lambda: MUT.fallback(self.root, ["test_env"], 1)), ["unittest", "run.py"], "1")


class TestHarnessSkipsBytecode(unittest.TestCase):

    def test_真仓库里有字节码时_夹具仓库里没有(self):
        """别的进程正往 scripts/__pycache__ 写时整目录复制会撞上(同 W112 的形状);复制进去还会让夹具内容取决于谁先跑。"""
        tmp = Path(tempfile.mkdtemp(prefix="w113-skill-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        skill = tmp / "pair-protocol"
        shutil.copytree(H.SKILL_SRC, skill, ignore=H.NO_BYTECODE)
        (skill / "scripts" / "__pycache__").mkdir()
        (skill / "scripts" / "__pycache__" / "pair.cpython-399.pyc").write_bytes(b"x")
        with mock.patch.object(H, "SKILL_SRC", skill), mock.patch.dict(os.environ, {H.NO_TEMPLATE_ENV: "1"}):
            for make in (H.PairRepo, H.BareRepo):
                with self.subTest(make.__name__):
                    r = make()
                    self.addCleanup(r.cleanup)
                    self.assertTrue((r.dir / ".agents/skills/pair-protocol/scripts/pair.py").is_file())
                    self.assertEqual(list(r.dir.rglob("*.pyc")), [])


if __name__ == "__main__":
    unittest.main()
