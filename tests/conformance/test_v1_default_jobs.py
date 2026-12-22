# -*- coding: utf-8 -*-
"""W120:测试默认只用一半的核。

契约「测试默认只用一半的核」。`run.py` 与 `mutation_check.py` 不带 `-j` 时进程数是核数的一半(向下取整,至少 1),
拿不到核数时用 2;带 `-j N` 照旧用 N。变异检查同一时刻起的进程(工人数 × 每个工人回退时的分片数)不超过这个数。

真的调两个工具的 `main`,只把"起进程"那一步换成记账:默认值写在函数里、`main` 忘了用它,看函数是看不出来的。
"""

import contextlib
import io
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import mutation_check as MUT  # noqa: E402
import run as RUN  # noqa: E402

CORES = ((8, 4), (2, 1), (1, 1), (None, 2), (5, 2), (3, 1))


class Pool:
    """顶替 ProcessPoolExecutor:记下工人数,不起进程。"""

    seen = None

    def __init__(self, max_workers=None):
        Pool.seen = max_workers

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def map(self, fn, jobs):
        Pool.jobs = list(jobs)
        return [(j[0], "caught", ["t"], "首次") for j in Pool.jobs]


@contextlib.contextmanager
def patched(cores, module, **names):
    with mock.patch.object(os, "cpu_count", lambda: cores), contextlib.redirect_stdout(io.StringIO()):
        with mock.patch.multiple(module, **names):
            yield


class TestRunner(unittest.TestCase):

    def jobs(self, cores, *argv):
        got = []

        def fake(ids, jobs, junit=None, failfast=False):
            got.append(jobs)
            return 0

        with patched(cores, RUN, run=fake, check_env=lambda: [], all_test_ids=lambda patterns=None: ["test_x.T.test_a"]):
            self.assertEqual(RUN.main(list(argv)), 0)
        self.assertEqual(len(got), 1)
        return got[0]

    def test_不带_j_用一半的核(self):
        for cores, want in CORES:
            with self.subTest(cores=cores):
                self.assertEqual(self.jobs(cores), want)

    def test_带_j_用给定的数(self):
        for n in (1, 3, 8, 16):
            with self.subTest(n=n):
                self.assertEqual(self.jobs(8, "-j", str(n)), n)


class TestMutationCheck(unittest.TestCase):

    def check(self, cores, *argv, muts=20, no_baseline=False):
        """返回 (基线或预检用的 -j, 工人数, 每个工人回退时的 -j)。`-j` 从真正要起的命令行里读。"""
        cmds = []

        def fake_run(cmd, **kw):
            cmds.append(cmd)
            return mock.Mock(returncode=0, stdout=b"")

        Pool.seen = None
        with patched(cores, MUT, MUTATIONS=[("假%d" % i, "a", "b") for i in range(muts)],
                     ProcessPoolExecutor=Pool, isolated_copy=lambda tmp: Path(tmp),
                     fingerprint=lambda *a: "fp", baseline_fingerprint=lambda *a: None,
                     load_cache=lambda *a: ("", {}), save_cache=lambda *a: None,
                     item_test_modules=lambda *a: []):
            with mock.patch.object(MUT.subprocess, "run", fake_run):
                self.assertEqual(MUT.main((["--no-baseline"] if no_baseline else []) + list(argv)), 0)
                base = [c[c.index("-j") + 1] for c in cmds if "-j" in c]
                per = {j[-1] for j in Pool.jobs}
                self.assertEqual(len(base), 1, cmds)
                self.assertEqual(len(per), 1)
                cmds.clear()
                MUT.fallback(HERE, [], per.pop())
        inner = [c[c.index("-j") + 1] for c in cmds]
        return int(base[0]), Pool.seen, int(inner[0])

    def test_不带_j_基线与工人都用一半的核(self):
        for no_baseline in (False, True):
            for cores, want in CORES:
                with self.subTest(cores=cores, no_baseline=no_baseline):
                    self.assertEqual(self.check(cores, no_baseline=no_baseline), (want, want, 1))

    def test_带_j_用给定的数(self):
        for n in (1, 3, 8):
            with self.subTest(n=n):
                self.assertEqual(self.check(8, "-j", str(n)), (n, n, 1))

    def test_变异少于进程数时_总数也不超过(self):
        """变异少时每个工人回退可以多用几个分片,乘起来仍不超过上限。"""
        for cores, _ in CORES + ((16, 8),):
            limit = max(1, cores // 2) if cores else 2
            for muts in (1, 2, 3, 5):
                with self.subTest(cores=cores, muts=muts):
                    base, workers, inner = self.check(cores, muts=muts)
                    self.assertLessEqual(base, limit)
                    self.assertLessEqual(workers * inner, limit)
                    self.assertEqual(workers, min(limit, muts))


if __name__ == "__main__":
    unittest.main()
