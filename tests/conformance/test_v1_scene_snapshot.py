# -*- coding: utf-8 -*-
"""W110:场景快照 —— `advance_to` 与 `ReportBase._cycle` 复制代替重放。

契约「场景快照」:

- 一个工作进程里第一次以某个键推进场景:照现在的步骤重放,把推进后的仓库存成快照;
- 同一进程里同一个键:整个目录(连 `.git`)复制到本用例的仓库,不共享、不链接;
- 键:调用前 HEAD 的树与提交序列、工作区与索引的内容、`.pair/state.json`、调用参数、进程环境里全部 `PAIR_` 变量;
- `PAIR_HARNESS_NO_SNAPSHOT=1` 不用快照;快照内容不含写进绝对路径的文件。

**本实现的键比契约更严**(审查记录里说明):多收了调用前 HEAD 的 sha 与被忽略的文件(协议日志)。
sha 那一条有用例守着(`test_内容相同_sha_不同_不命中`):少了它,用例在推进前记下的 sha 会在复制来的仓库里找不到。

数命中用 `harness.snapshot_stats()`;每条用例开头清空本进程的快照,互不影响。
"""

import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import harness as H
from harness import PairRepo

HERE = Path(__file__).resolve().parent


class SnapBase(unittest.TestCase):

    def setUp(self):
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(H.NO_SNAPSHOT_ENV, None)
        self.reset()
        self.addCleanup(self.reset)

    def reset(self):
        """本进程的快照清空,旧根目录删掉(含假 pid 下建的那个 —— 它的 atexit 认的是假 pid,不会自己删)。"""
        if H._snapshots["root"] is not None:
            shutil.rmtree(str(H._snapshots["root"]), ignore_errors=True)
        H._snapshots.update(pid=None, root=None, by_key={}, hits=0, misses=0, unsafe=0)

    def repo(self):
        r = PairRepo()
        self.addCleanup(r.cleanup)
        return r

    def stats(self):
        return H.snapshot_stats()

    def head_log(self, r):
        return r.git("log", "--format=%T %s").stdout.decode("utf-8")

    def files(self, r):
        out = {}
        for p in sorted(r.dir.rglob("*")):
            if p.is_file() and ".git" not in p.relative_to(r.dir).parts:
                out[p.relative_to(r.dir).as_posix()] = p.read_bytes()
        return out


class TestHit(SnapBase):

    def test_同一进程同一键_第二次命中_结果与重放一致(self):
        a, b = self.repo(), self.repo()
        a.advance_to("review-impl")
        self.assertEqual(self.stats()["misses"], 1)
        b.advance_to("review-impl")
        self.assertEqual(self.stats()["hits"], 1, "同一个键第二次该命中")
        self.assertEqual(b.state(), a.state())
        self.assertEqual(self.head_log(b), self.head_log(a))
        self.assertEqual(self.files(b), self.files(a))
        self.assertEqual(b.git("status", "--porcelain").stdout, a.git("status", "--porcelain").stdout)

    def test_命中后的仓库照常能继续推进(self):
        a, b = self.repo(), self.repo()
        a.advance_to("review-impl")
        b.advance_to("review-impl")
        r = b.run("handoff", "approve", "实现没问题", *H.EVIDENCE, role="tester")
        self.assertEqual(r.code, 0, r)
        self.assertEqual(b.state()["phase"], "review-test")

    def test_整个目录连_git_复制_不共享不链接(self):
        a, b, c = self.repo(), self.repo(), self.repo()
        a.advance_to("impl")
        b.advance_to("impl")
        self.assertFalse(any(p.is_symlink() for p in b.dir.rglob("*")), "复制来的仓库里不该有链接")
        for snap in H._snapshots["by_key"].values():
            self.assertNotEqual(os.path.realpath(str(b.dir)), os.path.realpath(str(snap)))
        b.write("src/W1", "b 改了自己的仓库")
        b.git("add", "-A")
        b.git("commit", "-q", "-m", "b 的提交")
        c.advance_to("impl")
        self.assertEqual(self.stats()["hits"], 2)
        self.assertFalse(c.exists("src/W1"), "上一条用例改自己的仓库,不该影响下一条")
        self.assertEqual(self.head_log(c), self.head_log(a))
        self.assertNotIn("b 的提交", self.head_log(a))


class TestKey(SnapBase):
    """键里每一部分变了都不命中。每格先让 a 推进(存快照),再让 b 在差一处的起点上推进。
    推进到 spec(只认领):工作区里多出的文件不会被交接的越界检查拦下,差的那一处只影响键。"""

    def miss_after(self, prepare_b, phase="spec", item="W1", env_b=None):
        a, b = self.repo(), self.repo()
        a.advance_to("spec")
        prepare_b(b)
        if env_b:
            os.environ.update(env_b)
        b.advance_to(phase, item=item)
        return self.stats()["hits"]

    def test_对照_什么都不差_命中(self):
        self.assertEqual(self.miss_after(lambda b: None), 1)

    def test_工作区多一个未跟踪文件(self):
        self.assertEqual(self.miss_after(lambda b: b.write("docs/x.md", "多一个")), 0)

    def test_工作区已跟踪文件内容不同(self):
        self.assertEqual(self.miss_after(lambda b: b.write("AGENTS.md", b.read("AGENTS.md") + "改\n")), 0)

    def test_被忽略的文件内容不同(self):
        """协议日志被 .gitignore 忽略,但它决定下一条命令跑不跑测试(W57)。"""
        self.assertEqual(self.miss_after(lambda b: b.write(".pair/.last-test.log", "旧记录\n")), 0)

    def test_只差索引_同样内容一个暂存一个没暂存(self):
        """两边工作区逐字相同,只差 b 把文件暂存了。"""
        def prep(b):
            b.write("docs/y.md", "同样内容")
            b.git("add", "docs/y.md")
        a = self.repo()
        a.write("docs/y.md", "同样内容")
        a.advance_to("spec")
        b = self.repo()
        prep(b)
        b.advance_to("spec")
        self.assertEqual(self.stats()["hits"], 0)

    def test_state_json_不同(self):
        def prep(b):
            st = b.state()
            st["extra"] = "不同"
            b.write(".pair/state.json", __import__("json").dumps(st, indent=2))
            b.git("add", "-A")
            b.git("commit", "-q", "-m", "chore: 人类改了状态")
        self.assertEqual(self.miss_after(prep), 0)

    def test_参数不同_阶段(self):
        self.assertEqual(self.miss_after(lambda b: None, phase="impl"), 0)

    def test_参数不同_工作项(self):
        self.assertEqual(self.miss_after(lambda b: None, item="W2"), 0)

    def test_PAIR_环境变量不同(self):
        self.assertEqual(self.miss_after(lambda b: None, env_b={"PAIR_SOMETHING": "1"}), 0)

    def test_非_PAIR_环境变量不进键(self):
        self.assertEqual(self.miss_after(lambda b: None, env_b={"SOMETHING_ELSE_W110": "1"}), 1)

    def test_提交说明不同_树相同(self):
        def prep(b):
            b.git("commit", "-q", "--allow-empty", "-m", "chore: 一条空提交")
        a = self.repo()
        a.git("commit", "-q", "--allow-empty", "-m", "chore: 另一条空提交")
        a.advance_to("impl")
        b = self.repo()
        prep(b)
        b.advance_to("impl")
        self.assertEqual(self.stats()["hits"], 0)

    def test_内容相同_sha_不同_不命中(self):
        """比契约严的那一条:提交时间不同 → sha 不同。命中的话,b 在推进前记下的 HEAD 就不在复制来的仓库里了。"""
        def commit(r, date):
            env = dict(os.environ, GIT_COMMITTER_DATE=date, GIT_AUTHOR_DATE=date)
            subprocess.run(["git", "commit", "-q", "--allow-empty", "-m", "chore: 同一条"], cwd=str(r.dir),
                           env=env, check=True)
        a, b = self.repo(), self.repo()
        commit(a, "2020-01-01T00:00:00")
        commit(b, "2021-01-01T00:00:00")
        before = b.git("rev-parse", "HEAD").stdout.decode().strip()
        a.advance_to("impl")
        b.advance_to("impl")
        self.assertEqual(self.stats()["hits"], 0)
        self.assertEqual(b.git("cat-file", "-t", before).stdout.decode().strip(), "commit",
                         "推进前的 HEAD 要还在仓库里")


class TestSwitchAndSafety(SnapBase):

    def test_开关_PAIR_HARNESS_NO_SNAPSHOT_1_照旧重放(self):
        os.environ[H.NO_SNAPSHOT_ENV] = "1"
        a, b = self.repo(), self.repo()
        a.advance_to("impl")
        b.advance_to("impl")
        self.assertEqual(self.stats(), {"hits": 0, "misses": 0, "unsafe": 0})
        self.assertEqual(H._snapshots["by_key"], {})
        self.assertEqual(b.state()["phase"], "impl")

    def test_开关只认_1(self):
        os.environ[H.NO_SNAPSHOT_ENV] = "0"
        a, b = self.repo(), self.repo()
        a.advance_to("impl")
        b.advance_to("impl")
        self.assertEqual(self.stats()["hits"], 1)

    def test_快照目录里搜不到临时目录名(self):
        for phase in ("spec", "impl", "review-impl", "review-test"):
            self.repo().advance_to(phase)
        root = H._snapshots["root"]
        self.assertTrue(H._snapshots["by_key"], "前提:存下了快照")
        hits = subprocess.run(["grep", "-rl", "pair-conf-", str(root)], stdout=subprocess.PIPE).stdout
        self.assertEqual(hits, b"", "快照里有文件写进了临时目录名:\n%s" % hits.decode())

    def test_推进后写进了自己绝对路径的_不存快照_下次照旧重放(self):
        calls = []

        def replay(r):
            calls.append(r)
            r.write("docs/where.txt", str(r.dir))

        a, b = self.repo(), self.repo()
        H.with_snapshot(a, "自写路径", (), lambda: replay(a))
        H.with_snapshot(b, "自写路径", (), lambda: replay(b))
        self.assertEqual(len(calls), 2, "写进了绝对路径的场景不该被复用")
        self.assertEqual(self.stats()["unsafe"], 2)
        self.assertEqual(b.read("docs/where.txt"), str(b.dir))

    def test_新进程不沿用父进程的快照(self):
        a = self.repo()
        a.advance_to("impl")
        parent_root = H._snapshots["root"]          # 换 pid 后引用被替换(子进程不删父进程的),这里自己删
        self.addCleanup(shutil.rmtree, str(parent_root), True)
        with mock.patch.object(H.os, "getpid", return_value=os.getpid() + 100000):
            b = self.repo()
            b.advance_to("impl")
            self.assertEqual(self.stats(), {"hits": 0, "misses": 1, "unsafe": 0})

    def test_上限_淘汰最久没用的(self):
        with mock.patch.object(H, "SNAPSHOT_LIMIT", 2):
            for phase, item in (("spec", "W1"), ("spec", "W2"), ("impl", "W2")):
                self.repo().advance_to(phase, item=item)
            # impl/W2 重放时内部不经快照;存下的是三个外层键,上限 2 只留后两个
            self.assertEqual(len(H._snapshots["by_key"]), 2)
            self.repo().advance_to("spec", item="W1")       # 最早的那个已被淘汰
            self.assertEqual(self.stats()["hits"], 0)
            self.repo().advance_to("impl", item="W2")
            self.assertEqual(self.stats()["hits"], 1)


class TestCycleUsesSnapshot(SnapBase):
    """`ReportBase._cycle` 也走快照:名字与参数(工作项、bounce、note)进键。"""

    def test_cycle_走快照_参数进键(self):
        import test_v1_report as R
        seen = []
        real = H.with_snapshot

        def spy(repo, name, params, replay):
            seen.append((name, params))
            return real(repo, name, params, replay)

        with mock.patch.object(R, "with_snapshot", spy):
            t = R.ReportBase("setUp")
            t.setUp()
            try:
                t._cycle("W1", bounce=True)
            finally:
                t.doCleanups()
        self.assertIn(("ReportBase._cycle", ("W1", True, False)), seen)


if __name__ == "__main__":
    unittest.main()
