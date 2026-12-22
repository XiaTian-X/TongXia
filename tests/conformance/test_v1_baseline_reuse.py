# -*- coding: utf-8 -*-
"""W104:同一内容已证明绿的基线不再跑;隔离副本不拷被忽略的路径。

契约「基线按内容复用」(人类答复 Q1:指纹另外排除 `tests/conformance/mutation-cache.json`):

- 基线在隔离副本里跑绿 → 把内容指纹写进 `tests/conformance/.baseline-record`(被 `.gitignore` 忽略);排除表与 W57 同口径,从 `.pair/config.json` 读;
- 下一次内容指纹与记录相同 → 不再跑基线;`--no-baseline` 时也不跑预检;输出说明是复用;
- 基线红 → 不写记录(已有的作废);`PAIR_FRESH_TESTS=1` → 照旧跑基线;
- 建隔离副本不拷 `.gitignore` 忽略的路径;副本里跳过的用例集合与改动前逐条一致(spec 回合手工比对,见笔记)。

**假仓库**:临时目录里一个真 git 仓库,装上真的 `pair.py`(指纹用它的 `content_fingerprint`)和一份配置;
`tests/conformance/run.py` 是假的 —— 每次运行往仓库外的记录文件追加一行(带 `PAIR_MUTATION_RUN` 的值,分得清基线与预检),
仓库根有 `BASE_RED` 时退出码 1。`MUT.REPO` 指向它;`MUTATIONS` 换成一条假的,`run_mutations` 换成只记参数的桩。
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mutation_check as MUT  # noqa: E402

REAL_REPO = HERE.parents[1]
FAKE_RUN = '''import os, sys
from pathlib import Path
root = Path(__file__).resolve().parents[2]
with open(os.environ["W104_MARK"], "a") as f:
    f.write("run %s\\n" % os.environ.get("PAIR_MUTATION_RUN", "-"))
sys.exit(1 if (root / "BASE_RED").exists() else 0)
'''
CONFIG = {
    "test_cmd": "true",
    "roles": {"tester": ["tests"], "dev": ["src"]},
    "shared_paths": ["docs/reviews"],
    "frozen_paths": [".pair"],
    "ignore_paths": [],
}


class FakeRepo(unittest.TestCase):

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="w104-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.repo = self.tmp / "repo"
        self.mark = self.tmp / "mark.log"
        self.mark.write_text("", encoding="utf-8")
        self.write(MUT.PAIR_REL, (REAL_REPO / MUT.PAIR_REL).read_text(encoding="utf-8"))
        self.write("tests/conformance/run.py", FAKE_RUN)
        self.write("tests/conformance/test_a.py", "# 一个测试文件\n")
        self.write("tests/conformance/mutation-cache.json", "{}\n")
        self.write("docs/reviews/r.md", "评审\n")
        self.write("src/x.py", "X = 1\n")
        self.write(".pair/config.json", json.dumps(CONFIG))
        self.write(".gitignore", "tests/conformance/.baseline-record\nbig/\n*.log\n__pycache__/\n")
        self.git("init", "-q")
        self.git("config", "user.email", "w104@test")
        self.git("config", "user.name", "w104")
        self.git("config", "commit.gpgsign", "false")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "base")
        for target, value in ((MUT, "REPO"),):
            p = mock.patch.object(target, value, self.repo)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(MUT, "MUTATIONS", [("假变异_一条", "X = 1", "X = 2")])
        p.start()
        self.addCleanup(p.stop)
        self.calls = []
        p = mock.patch.object(MUT, "run_mutations", side_effect=lambda muts, args, fp, verified: self.calls.append(verified) or 0)
        p.start()
        self.addCleanup(p.stop)
        env = mock.patch.dict(os.environ, {"W104_MARK": str(self.mark)})
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("PAIR_FRESH_TESTS", None)
        os.environ.pop("PAIR_MUTATION_RUN", None)

    def write(self, rel, text):
        p = self.repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def git(self, *args):
        return subprocess.run(("git",) + args, cwd=str(self.repo), check=True,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout.decode("utf-8")

    def runs(self):
        """[(基线|预检)] 按顺序:基线不带 PAIR_MUTATION_RUN,预检带。"""
        out = []
        for ln in self.mark.read_text(encoding="utf-8").splitlines():
            out.append("预检" if ln.split()[1] == "1" else "基线")
        return out

    def main(self, *extra):
        out = Path(self.tmp / "stdout.txt")
        with open(out, "w", encoding="utf-8") as f, mock.patch.object(sys, "stdout", f):
            rc = MUT.main(["--only", "假变异_", "-j", "1"] + list(extra))
        self.last_out = out.read_text(encoding="utf-8")
        return rc

    def record(self):
        p = self.repo / MUT.BASELINE_RECORD_REL
        return p.read_text(encoding="utf-8").strip() if p.exists() else None


class TestReuse(FakeRepo):

    def test_同内容跑两次_第二次不跑基线_输出说明是复用(self):
        self.assertEqual(self.main(), 0)
        self.assertEqual(self.runs(), ["基线"])
        self.assertEqual(self.main(), 0)
        self.assertEqual(self.runs(), ["基线"], "第二次不该再跑基线")
        self.assertIn("复用", self.last_out)
        self.assertEqual(self.calls, [True, True], "复用时基线算已证明:快路径照常可用")

    def test_记录是当前内容的指纹_写在被忽略的文件里(self):
        self.main()
        self.assertEqual(self.record(), MUT.baseline_fingerprint(self.repo))
        self.assertNotIn(".baseline-record", self.git("status", "--porcelain", "--untracked-files=all"),
                         "记录文件被忽略,不让工作区变脏")

    def test_改_pair_py_之后重跑(self):
        self.main()
        self.write(MUT.PAIR_REL, (self.repo / MUT.PAIR_REL).read_text(encoding="utf-8") + "\n# 改了\n")
        self.main()
        self.assertEqual(self.runs(), ["基线", "基线"])

    def test_改任一测试文件之后重跑(self):
        self.main()
        self.write("tests/conformance/test_a.py", "# 改了测试\n")
        self.main()
        self.assertEqual(self.runs(), ["基线", "基线"])

    def test_新增未跟踪的测试文件之后重跑(self):
        self.main()
        self.write("tests/conformance/test_new.py", "# 新的\n")
        self.main()
        self.assertEqual(self.runs(), ["基线", "基线"])

    def test_提交不改内容_照样复用(self):
        """指纹是内容,不是 HEAD:把已跟踪文件的改动提交掉,内容没变就还算同一份。
        (W57 口径还算"哪些文件被跟踪":把未跟踪的文件提交进去,集合变了,会重跑 —— 那条不在这里。)"""
        self.write("src/x.py", "X = 5\n")
        self.main()
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "只是提交")
        self.main()
        self.assertEqual(self.runs(), ["基线"])

    def test_W57_的排除项改了照样复用(self):
        self.main()
        self.write("docs/reviews/r.md", "评审改了\n")
        self.write(".pair/state.json", '{"phase": "impl"}')
        self.main()
        self.assertEqual(self.runs(), ["基线"])

    def test_变异缓存改了照样复用_Q1(self):
        self.main()
        self.write("tests/conformance/mutation-cache.json", '{"baseline": "x", "catchers": {}}\n')
        self.main()
        self.assertEqual(self.runs(), ["基线"])

    def test_排除表从配置读(self):
        """配置里把 src/ 也列进 shared_paths,改 src/ 就不触发重跑;同一改动在默认配置下会重跑(test_改任一…的对照)。"""
        cfg = dict(CONFIG, shared_paths=["docs/reviews", "src"])
        self.write(".pair/config.json", json.dumps(cfg))
        self.main()
        self.write("src/x.py", "X = 3\n")
        self.main()
        self.assertEqual(self.runs(), ["基线"])

    def test_对照组_默认配置下改_src_重跑(self):
        """W108:时序做成确定的 —— `src/x.py` 与真实索引同一秒写下、同一秒内改写成等长内容(`X = 1` → `X = 3`)。
        原先靠运气:落进同一秒时指纹沿用旧值、基线被复用,这条随机变红(第六十三轮 dev 开工前校验)。"""
        self.main()
        t = self.pin_same_second("src/x.py")
        self.write("src/x.py", "X = 3\n")
        os.utime(str(self.repo / "src/x.py"), ns=(t, t))
        self.main()
        self.assertEqual(self.runs(), ["基线", "基线"])

    def pin_same_second(self, rel):
        """同 `test_v1_fingerprint_same_second.pin_same_second`:文件与真实索引的修改时间都摆成同一个过去的整秒。"""
        self.git("config", "core.trustctime", "false")
        t = (int(time.time()) - 1000) * 10 ** 9
        os.utime(str(self.repo / rel), ns=(t, t))
        subprocess.run(["git", "update-index", "-q", "--refresh"], cwd=str(self.repo),
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        index = self.git("rev-parse", "--git-path", "index").strip()
        os.utime(str(self.repo / index), ns=(t, t))
        return t


class TestRedAndFresh(FakeRepo):

    def test_红基线不记录(self):
        self.write("BASE_RED", "")
        self.assertEqual(self.main(), 1)
        self.assertIsNone(self.record())
        self.assertEqual(self.calls, [], "基线红就不做变异")

    def test_红基线让已有记录作废(self):
        self.main()
        fp = self.record()
        self.assertIsNotNone(fp)
        # 内容先变(触发重跑)、跑红,再改回原样:原来那条记录若没作废,就会被拿来复用。
        self.write("BASE_RED", "")
        self.assertEqual(self.main(), 1)
        self.assertIsNone(self.record())
        (self.repo / "BASE_RED").unlink()
        self.assertEqual(MUT.baseline_fingerprint(self.repo), fp, "前提:内容改回了原样")
        self.main()
        self.assertEqual(self.runs(), ["基线", "基线", "基线"])

    def test_PAIR_FRESH_TESTS_强制重跑(self):
        self.main()
        os.environ["PAIR_FRESH_TESTS"] = "1"
        self.main()
        self.assertEqual(self.runs(), ["基线", "基线"])

    def test_PAIR_FRESH_TESTS_只认_1(self):
        self.main()
        os.environ["PAIR_FRESH_TESTS"] = "0"
        self.main()
        self.assertEqual(self.runs(), ["基线"])

    def test_算不出指纹时每次都跑_不写记录(self):
        shutil.rmtree(self.repo / ".git")
        self.main()
        self.main()
        self.assertEqual(self.runs(), ["基线", "基线"])
        self.assertIsNone(self.record())


class TestNoBaseline(FakeRepo):

    def test_有同内容的记录_不跑预检(self):
        self.main()
        self.assertEqual(self.main("--no-baseline"), 0)
        self.assertEqual(self.runs(), ["基线"], "预检也不该跑")
        self.assertIn("复用", self.last_out)
        self.assertEqual(self.calls[-1], True)

    def test_没有记录_照旧跑预检(self):
        self.assertEqual(self.main("--no-baseline"), 0)
        self.assertEqual(self.runs(), ["预检"])

    def test_预检不写记录(self):
        self.main("--no-baseline")
        self.assertIsNone(self.record(), "契约:只有基线跑绿才记录")

    def test_强制开关下照旧跑预检(self):
        self.main()
        os.environ["PAIR_FRESH_TESTS"] = "1"
        self.main("--no-baseline")
        self.assertEqual(self.runs(), ["基线", "预检"])


class TestIsolatedCopySkipsIgnored(FakeRepo):

    def copy(self):
        dst = MUT.isolated_copy(self.tmp / "copy")
        return {p.relative_to(dst).as_posix() for p in dst.rglob("*") if p.is_file()}

    def test_被忽略的未跟踪路径不进副本_其余照旧(self):
        self.write("big/blob.bin", "大文件")
        self.write("big/sub/more.bin", "更多")
        self.write("note.log", "日志")
        self.write("docs/untracked.md", "未跟踪、没被忽略")
        self.write("tests/conformance/.baseline-record", "abc\n")
        files = self.copy()
        self.assertFalse(any(f.startswith("big/") for f in files), files)
        self.assertNotIn("note.log", files)
        self.assertNotIn("tests/conformance/.baseline-record", files)
        self.assertIn("docs/untracked.md", files, "未跟踪但没被忽略的照旧拷")
        self.assertIn("src/x.py", files)
        self.assertIn("tests/conformance/run.py", files)
        self.assertFalse(any(f.startswith(".git/") for f in files))

    def test_被跟踪的文件即使匹配忽略规则也拷(self):
        self.write("kept.log", "被跟踪的日志")
        self.git("add", "-f", "kept.log")
        self.git("commit", "-q", "-m", "强行跟踪一个 .log")
        self.assertIn("kept.log", self.copy())

    def test_子目录里被忽略的也不拷(self):
        self.write("src/inner/x.log", "子目录里的日志")
        self.write("src/inner/keep.py", "K = 1\n")
        files = self.copy()
        self.assertNotIn("src/inner/x.log", files)
        self.assertIn("src/inner/keep.py", files)

    def test_不是_git_仓库时照旧全拷(self):
        self.write("big/blob.bin", "大文件")
        shutil.rmtree(self.repo / ".git")
        self.assertIn("big/blob.bin", self.copy())

    def test_原有的排除照旧(self):
        self.write("src/__pycache__/x.cpython.pyc", "字节码")
        self.write("src/.DS_Store", "x")
        files = self.copy()
        self.assertFalse(any("__pycache__" in f or f.endswith(".DS_Store") for f in files), files)


class TestRealRepoWiring(unittest.TestCase):
    """本仓库:记录文件确实被忽略;指纹算得出。"""

    def test_记录文件被本仓库的_gitignore_忽略(self):
        proc = subprocess.run(["git", "check-ignore", "-q", MUT.BASELINE_RECORD_REL], cwd=str(REAL_REPO))
        if proc.returncode == 128:
            self.skipTest("本仓库不是 git 检出(mutation_check 的隔离副本排除 .git)")
        self.assertEqual(proc.returncode, 0)

    def test_记录文件就在契约说的位置(self):
        self.assertEqual(MUT.BASELINE_RECORD_REL, "tests/conformance/.baseline-record")


if __name__ == "__main__":
    unittest.main()
