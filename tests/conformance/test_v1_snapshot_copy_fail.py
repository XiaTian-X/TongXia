# -*- coding: utf-8 -*-
"""W112:场景快照不再偶发复制失败。

契约「快照复制不偶发失败」:

- 根因(查清,写进笔记):git 2.54 的每个 `commit` 之后起一个**脱离的**后台维护(`maintenance run --auto --detach`),
  它按松散对象的抽样估计决定要不要打包;打包(`repack -d`)会删掉松散对象和空了的扇出目录。harness 紧接着
  `copytree` 同一个仓库存快照,复制途中 `.git/objects/xx` 没了 —— 用例假红。测试仓库里关掉自动维护。
- 存快照这一步失败(任何原因):不让用例变红,不存、不留残缺目录,本用例照常用自己的仓库往下跑;
- 命中快照、复制到本用例时失败:退回重放,结果与不开快照相同。

确定复现不靠并行:在存快照的复制途中(复制第一个松散对象之前)对源仓库真跑一次 `git repack -a -d` —— 就是后台维护做的那件事。
"""

import hashlib
import os
import shutil
import subprocess
import unittest
from pathlib import Path
from unittest import mock

import harness as H
from harness import PairRepo
from test_v1_scene_snapshot import SnapBase

REAL_COPYTREE = shutil.copytree


def blobs_with_prefix(prefix, n):
    """n 份内容,各自的 git blob 哈希以 prefix 开头。"""
    out, i = [], 0
    while len(out) < n:
        data = ("抽样 %d\n" % i).encode("utf-8")
        if hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest().startswith(prefix):
            out.append(data)
        i += 1
    return out


def objects_dir_of(p):
    """p 是不是某个仓库 `.git/objects/<两位>/` 下的松散对象。"""
    parts = Path(p).parts
    return len(parts) >= 4 and parts[-4] == ".git" and parts[-3] == "objects" and len(parts[-2]) == 2


def hooked_copytree(when, action):
    """`shutil.copytree` 的替身:`when(src, dst)` 为真的那一次,每复制一个文件前先调 `action(src_root, 文件路径)`。"""
    def copytree(src, dst, *a, **kw):
        if not when(Path(src), Path(dst)):
            return REAL_COPYTREE(src, dst, *a, **kw)
        real_copy = kw.pop("copy_function", shutil.copy2)

        def copy(s, d, *ca, **ckw):
            action(Path(src), s)
            return real_copy(s, d, *ca, **ckw)
        return REAL_COPYTREE(src, dst, *a, copy_function=copy, **kw)
    return copytree


def into_snapshot_root(src, dst):
    root = H._snapshots["root"]
    return root is not None and Path(dst).parent == Path(root)


def from_snapshot_root(src, dst):
    root = H._snapshots["root"]
    return root is not None and Path(src).parent == Path(root)


class CopyFailBase(SnapBase):

    def snapshot_root_entries(self):
        root = H._snapshots["root"]
        return sorted(os.listdir(str(root))) if root is not None and Path(root).is_dir() else []

    def plain(self, phase="impl", item="W1"):
        """不开快照的同一场景,作对照。"""
        with mock.patch.dict(os.environ, {H.NO_SNAPSHOT_ENV: "1"}):
            r = self.repo()
            r.advance_to(phase, item=item)
        return r

    def assertSameScene(self, got, want):
        self.assertEqual(self.head_log(got), self.head_log(want))
        self.assertEqual(self.files(got), self.files(want))
        fsck = got.git("fsck", "--no-progress")
        self.assertEqual(fsck.returncode, 0, fsck.stderr.decode("utf-8", "replace"))


class TestRootCauseBackgroundMaintenance(unittest.TestCase):
    """根因:测试仓库里提交不再起后台维护(模板与不用模板两条路)。"""

    def repos(self):
        for no_tpl in ("", "1"):
            with mock.patch.dict(os.environ, {H.NO_TEMPLATE_ENV: no_tpl}):
                r = PairRepo()
            self.addCleanup(r.cleanup)
            yield no_tpl, r

    def test_提交之后不起自动维护(self):
        for no_tpl, r in self.repos():
            with self.subTest(不用模板=bool(no_tpl)):
                r.write("src/x", "x\n")
                r.git("add", "-A")
                p = subprocess.run(["git", "commit", "-q", "-m", "x"], cwd=str(r.dir),
                                   env=dict(os.environ, GIT_TRACE="1"), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
                self.assertEqual(p.returncode, 0, p.stderr)
                self.assertNotIn(b"maintenance run", p.stderr, "提交之后还会起 git maintenance run --auto")

    def test_抽样目录里有两个松散对象时_提交也不打包(self):
        """现场的触发条件:自动维护只数 `.git/objects/17` 里的松散对象来估计总数,两个就够(本机 git 2.54 实测)。
        造出两个哈希以 17 开头的对象再提交;前台跑(`autoDetach=false`)才确定。关掉自动维护后提交不该动对象库。"""
        for no_tpl, r in self.repos():
            with self.subTest(不用模板=bool(no_tpl)):
                names = []
                for content in blobs_with_prefix("17", 2):
                    name = "src/sample%d" % len(names)
                    (r.dir / name).write_bytes(content)
                    names.append(name)
                r.git("config", "maintenance.autoDetach", "false")
                r.git("add", "-A")
                self.assertGreaterEqual(len(os.listdir(str(r.dir / ".git/objects/17"))), 2, "没造出抽样条件")
                r.git("commit", "-q", "-m", "y")
                packs = [n for n in os.listdir(str(r.dir / ".git/objects/pack")) if n.endswith(".pack")]
                self.assertEqual(packs, [], "提交之后对象被打包了 —— 自动维护还开着")


class TestStoreFails(CopyFailBase):

    def test_存快照的复制途中源仓库被打包_用例照常往下跑_不留残缺快照(self):
        """确定复现:复制第一个松散对象之前,对源仓库真跑 `git repack -a -d`(后台维护做的就是这件事)。"""
        done = []

        def repack(src, path):
            if not done and objects_dir_of(path):
                done.append(path)
                subprocess.run(["git", "repack", "-a", "-d", "-q"], cwd=str(src), check=True)

        r = self.repo()
        with mock.patch.object(H.shutil, "copytree", hooked_copytree(into_snapshot_root, repack)):
            r.advance_to("impl")
        self.assertTrue(done, "复制途中没有碰到松散对象 —— 复现没有发生")
        self.assertEqual(r.state()["phase"], "impl")
        self.assertSameScene(r, self.plain())
        self.assertEqual(self.snapshot_root_entries(), [], "存了一半的快照留在快照根里")
        self.assertEqual(H._snapshots["by_key"], {})

    def test_存快照失败_任何原因_不变红_下一次照旧重放(self):
        def boom(src, path):
            raise OSError("磁盘满了")

        r = self.repo()
        with mock.patch.object(H.shutil, "copytree", hooked_copytree(into_snapshot_root, boom)):
            r.advance_to("impl")
        self.assertEqual(r.state()["phase"], "impl")
        self.assertEqual(self.snapshot_root_entries(), [])
        self.repo().advance_to("impl")                 # 没存下 → 这一次重放并存下
        self.assertEqual(self.stats(), {"hits": 0, "misses": 2, "unsafe": 0})
        self.repo().advance_to("impl")
        self.assertEqual(self.stats()["hits"], 1, "失败之后的那一次没存下快照")


class TestHitCopyFails(CopyFailBase):

    def test_复制到本用例途中失败_退回重放_结果与不开快照相同(self):
        self.repo().advance_to("impl")                 # 存下快照
        count = []

        def fail_midway(src, path):
            count.append(path)
            if len(count) == 5:                         # 复制了几个文件之后才失败:本用例的仓库不能是半新半旧
                raise OSError("复制到一半")

        r = self.repo()
        with mock.patch.object(H.shutil, "copytree", hooked_copytree(from_snapshot_root, fail_midway)):
            r.advance_to("impl")
        self.assertGreaterEqual(len(count), 5, "没有走到命中快照的复制")
        self.assertEqual(r.state()["phase"], "impl")
        self.assertSameScene(r, self.plain())

    def test_复制失败之后_本用例仓库里没有别的目录残留(self):
        self.repo().advance_to("impl")

        def boom(src, path):
            raise OSError("坏了")

        r = self.repo()
        before = set(os.listdir(str(r.dir.parent)))
        with mock.patch.object(H.shutil, "copytree", hooked_copytree(from_snapshot_root, boom)):
            r.advance_to("impl")
        leftovers = {n for n in set(os.listdir(str(r.dir.parent))) - before if r.dir.name in n}
        self.assertEqual(leftovers, set(), "复制失败留下了半成品目录")


if __name__ == "__main__":
    unittest.main()
