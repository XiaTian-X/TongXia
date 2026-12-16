# -*- coding: utf-8 -*-
"""W108:内容指纹认得出同一秒内的等长改写。

契约「内容指纹认得出同一秒改写」:

- 已跟踪文件与真实索引同一秒写下,同一秒内被改写成等长的新内容,之后才算指纹 → 返回值与改写前不同
  (与 `git add -A` 进真实索引后的结果一致);
- 其余情形返回值与现在相同;真实索引只被读;算不出来照旧返回 None(那条由 `test_v1_test_reuse` 守)。

**怎么摆时序**(调查笔记 `docs/reviews/W57-fingerprint-racy-index.md` 的复现 B,确定性,不等秒边界):
仓库设 `core.trustctime=false`(ctime 改不了,让它不参与比较);取一个过去的整秒 T,把文件的修改时间设成 T、
`update-index --refresh` 让索引里记下 T,再把真实索引文件的修改时间也设成 T —— 这就是"文件与索引同一秒写下"。
改写成等长内容后把文件的修改时间设回 T:大小、inode、mtime 都与索引里记的一样,只有 git 的"同一秒要重读内容"能认出它。
纳秒一并设成相同,所以在比纳秒的 git 上也成立。

另有一条按真实时钟走的(对齐到一秒开头写入并提交、同一秒内改写、下一秒再算),每次先核对时序确实落在同一秒,
落不进就重来,不放过。

命令层:W57(`status` 复用门禁结果)、W104(变异基线复用,见 `test_v1_baseline_reuse` 的对照组)、
W107(门禁结论取自全量)三处都走 `content_fingerprint`,各摆一次同样的时序。
"""

import importlib.util
import json
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from harness import PairTestCase, TEST_CMD, setup_report, VERIFY_OK

HERE = Path(__file__).resolve().parent
PAIR_PY = HERE.parents[1] / ".agents" / "skills" / "pair-protocol" / "scripts" / "pair.py"
CMD = "python3 tests/run.py"
CONFIG = {
    "test_cmd": CMD,
    "roles": {"tester": ["tests"], "dev": ["src"]},
    "shared_paths": ["docs/reviews"],
    "frozen_paths": [".pair"],
}
NO_FRESH = {"PAIR_FRESH_TESTS": ""}


def load_pair():
    spec = importlib.util.spec_from_file_location("pair_w108_under_test", str(PAIR_PY))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


PAIR = load_pair()


def git(root, *args, check=True):
    return subprocess.run(("git",) + args, cwd=str(root), check=check,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def index_path(root):
    return Path(root) / git(root, "rev-parse", "--git-path", "index").stdout.decode().strip()


def past_second():
    """一个过去的整秒(纳秒),每次调用不同,免得几轮试验互相沾边。"""
    past_second.n = getattr(past_second, "n", 0) + 1
    return (int(time.time()) - 1000 - 10 * past_second.n) * 10 ** 9


def pin_same_second(root, rel):
    """把已跟踪文件 `rel` 与真实索引摆成"同一秒写下":索引里记的 mtime 与索引文件自己的 mtime 都是 T。返回 T。"""
    root = Path(root)
    git(root, "config", "core.trustctime", "false")
    t = past_second()
    os.utime(str(root / rel), ns=(t, t))
    git(root, "update-index", "-q", "--refresh", check=False)
    os.utime(str(index_path(root)), ns=(t, t))
    return t


def rewrite_same_second(root, rel, text, t):
    """同一秒内改写成等长的新内容:写完把 mtime 设回 T。"""
    p = Path(root) / rel
    old = p.read_bytes()
    new = text.encode("utf-8")
    assert len(old) == len(new), "前提:等长改写(%r → %r)" % (old, new)
    assert old != new, "前提:内容确实变了"
    p.write_bytes(new)
    os.utime(str(p), ns=(t, t))


class BareRepo(unittest.TestCase):
    """函数层:一个真 git 仓库,直接调工作区 pair.py 的 content_fingerprint。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="w108-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.root = self.tmp / "repo"
        for rel, text in (("src/a.py", "A = 0\n"), ("src/b.py", "B = 0\n"), ("src/c.py", "C = 0\n"),
                          ("tests/t.py", "T = 0\n"), ("docs/reviews/r.md", "评审\n"),
                          (".pair/config.json", json.dumps(CONFIG))):
            self.write(rel, text)
        git(self.root, "init", "-q")
        git(self.root, "config", "user.email", "w108@test")
        git(self.root, "config", "user.name", "w108")
        git(self.root, "config", "commit.gpgsign", "false")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "base")
        self.cfg = PAIR.load_config(self.root)

    def write(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def fp(self):
        return PAIR.content_fingerprint(self.root, self.cfg, CMD)

    def reference_fp(self):
        """改写后的内容正常进真实索引之后的指纹:真实索引里 add -A(git 自己的 racy 判定),再算。
        会改真实索引,所以只在被测的那次指纹算完之后调。"""
        git(self.root, "add", "-A")
        return self.fp()


class TestSameSecondRewrite(BareRepo):

    def test_同秒等长改写_指纹变了_与进真实索引后的结果一致(self):
        before = self.fp()
        t = pin_same_second(self.root, "src/a.py")
        self.assertEqual(self.fp(), before, "前提:只摆时间戳、内容没变,指纹不变")
        rewrite_same_second(self.root, "src/a.py", "A = 1\n", t)
        after = self.fp()
        self.assertNotEqual(after, before, "同一秒内的等长改写没进指纹:W57/W104/W107 会复用改写之前的结果")
        self.assertEqual(after, self.reference_fp(), "应与 git add -A 进真实索引后的结果一致")

    def test_每次都变_连做五轮(self):
        """不靠碰运气:五个文件、五轮,每轮都摆同样的时序。"""
        rels = ["src/a.py", "src/b.py", "src/c.py", "tests/t.py", "src/a.py"]
        for n, rel in enumerate(rels, 1):
            with self.subTest(轮=n, 文件=rel):
                before = self.fp()
                t = pin_same_second(self.root, rel)
                old = (self.root / rel).read_text(encoding="utf-8")
                rewrite_same_second(self.root, rel, old[:-2] + str(n) + "\n", t)
                after = self.fp()
                git(self.root, "add", "-A")                 # 先提交再断言:这一轮红了也不把改写留给下一轮
                git(self.root, "commit", "-q", "-m", "第 %d 轮" % n)
                self.assertNotEqual(after, before)

    def test_真实索引看得见改动_问题只在复制那一步(self):
        """对照:同样的时序下,git 在真实索引上认得出改动 —— 被测的是指纹有没有借到 git 自己的判定。"""
        t = pin_same_second(self.root, "src/b.py")
        rewrite_same_second(self.root, "src/b.py", "B = 9\n", t)
        before_index = index_path(self.root).read_bytes()
        self.fp()
        self.assertEqual(index_path(self.root).read_bytes(), before_index, "真实索引只被读(W57)")
        self.assertEqual(git(self.root, "diff", "--quiet", check=False).returncode, 1)


class TestSameSecondRealClock(BareRepo):
    """按真实时钟:对齐到一秒开头写入并提交,同一秒内等长改写,下一秒再算。不改任何时间戳。"""

    ROUNDS = 2
    TRIES = 4

    def one_round(self, n):
        rel = "src/c.py"
        for _ in range(self.TRIES):
            now = time.time()
            time.sleep(1 - (now - int(now)) + 0.01)                 # 下一秒开头
            self.write(rel, "C = %d\n" % (2 * n))
            git(self.root, "add", "-A")
            git(self.root, "commit", "-q", "-m", "第 %d 轮" % n)
            before = self.fp()
            self.write(rel, "C = %d\n" % (2 * n + 1))
            sec = lambda p: int(os.stat(str(p)).st_mtime)
            same = sec(index_path(self.root)) == sec(self.root / rel)
            if not same:
                continue                                            # 时序没落进同一秒:重来,不计
            now = time.time()
            time.sleep(1 - (now - int(now)) + 0.01)                 # 下一秒再算
            return before, self.fp()
        self.fail("连续 %d 次没能把提交与改写落进同一秒(机器太忙?)" % self.TRIES)

    def test_同一秒提交与改写_下一秒算_每轮都变(self):
        for n in range(1, self.ROUNDS + 1):
            with self.subTest(轮=n):
                before, after = self.one_round(n)
                self.assertNotEqual(after, before)


class TestOtherCasesUnchanged(BareRepo):
    """其余情形返回值与现在相同:这几格修之前就对,守的是修法别改坏它们。"""

    def test_没改写_指纹不变(self):
        before = self.fp()
        pin_same_second(self.root, "src/a.py")
        self.assertEqual(self.fp(), before)
        self.assertEqual(self.fp(), before)

    def test_同秒但长度变了_指纹变了(self):
        before = self.fp()
        t = pin_same_second(self.root, "src/a.py")
        p = self.root / "src/a.py"
        p.write_text("A = 10\n", encoding="utf-8")
        os.utime(str(p), ns=(t, t))
        self.assertNotEqual(self.fp(), before)

    def test_改写跨秒_指纹变了(self):
        before = self.fp()
        t = pin_same_second(self.root, "src/a.py")
        p = self.root / "src/a.py"
        p.write_text("A = 7\n", encoding="utf-8")
        os.utime(str(p), ns=(t + 10 ** 9, t + 10 ** 9))
        self.assertNotEqual(self.fp(), before)

    def test_真实索引的字节与修改时间都不动(self):
        t = pin_same_second(self.root, "src/a.py")
        idx = index_path(self.root)
        st, data = os.stat(str(idx)), idx.read_bytes()
        self.fp()
        rewrite_same_second(self.root, "src/a.py", "A = 5\n", t)
        self.fp()
        self.assertEqual(idx.read_bytes(), data)
        self.assertEqual(os.stat(str(idx)).st_mtime_ns, st.st_mtime_ns)

    def test_排除的路径同秒改写_仍不进指纹(self):
        """排除表不变:评审目录里的同秒改写照旧不影响指纹。"""
        before = self.fp()
        t = pin_same_second(self.root, "docs/reviews/r.md")
        rewrite_same_second(self.root, "docs/reviews/r.md", "评论\n", t)
        self.assertEqual(self.fp(), before)


# ---- 命令层 ------------------------------------------------------------------------------------

COUNTER = "import sys\nopen(sys.argv[1], 'a').write('x\\n')\n"


def count(path):
    try:
        return sum(1 for _ in open(path))
    except OSError:
        return 0


class TestStatusReuseW57(PairTestCase):
    """W57:`status` 复用门禁结果。同一秒内等长改写之后,门禁要重跑。

    这一条修之前就绿:`status` 算指纹之前会刷新真实索引,git 在那一步就把同秒改写的条目标脏了。留着它守的是修法别让这条路退步;
    W57 的复用本身由上面的函数层用例守(它就是 `content_fingerprint`),毛病真正露出来的命令层路径见 `TestGateFromFullW107`。"""

    def setUp(self):
        self.outside = Path(tempfile.mkdtemp(prefix="pair-w108-"))
        self.addCleanup(shutil.rmtree, self.outside, True)
        (self.outside / "count.py").write_text(COUNTER, encoding="utf-8")
        self.counter = self.outside / "runs"
        q = lambda *a: " ".join(shlex.quote(str(x)) for x in a)
        self.config = {"test_cmd": "%s && %s" % (q(sys.executable, self.outside / "count.py", self.counter), TEST_CMD)}
        super().setUp()
        self.repo.write("src/W9", "一")
        self.repo.git("add", "src/W9")
        self.repo.git("commit", "-q", "-m", "chore: 人类加了 src/W9")

    def status(self):
        r = self.repo.run("status", role="tester", env=NO_FRESH)
        self.assertAccepted(r)
        return r

    def test_同秒等长改写之后_status_重跑门禁(self):
        self.status()
        base = count(self.counter)
        # 摆时间戳与改写之间不能再跑命令:那会让 git 刷新真实索引、记下"T 秒时是旧内容",之后连 git 自己也认不出改写。
        # 真实情形里改写发生在当下,不会落后于索引;这里是把时间往回摆,只能一口气摆完。
        t = pin_same_second(self.repo.dir, "src/W9")
        rewrite_same_second(self.repo.dir, "src/W9", "二", t)
        self.status()
        self.assertEqual(count(self.counter), base + 1, "内容改了,status 却复用了改写之前的门禁结果")


FULL_RUNNER = r"""
import os, subprocess, sys
open(sys.argv[1], "a").write("x\n")
report = sys.argv[2]
# 全量改写一个被跟踪的产物(同本仓库 mutation_check 改写 mutation-cache.json),而且是"同一秒内的等长改写":
# 先把产物与真实索引摆成同一秒写下(过去的整秒 T),再改写成等长的另一份内容、修改时间设回 T。
art = os.path.join("tests", "artifact")
t = (int(open("racy-second").read()) if os.path.exists("racy-second") else 0)
if t:
    os.utime(art, ns=(t, t))
    subprocess.run(["git", "update-index", "-q", "--refresh"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    idx = subprocess.run(["git", "rev-parse", "--git-path", "index"], stdout=subprocess.PIPE).stdout.decode().strip()
    os.utime(idx, ns=(t, t))
old = open(art).read()
open(art, "w").write("1\n" if old == "0\n" else "0\n")
if t:
    os.utime(art, ns=(t, t))
names = sorted(n for n in os.listdir("suite") if not n.startswith("."))
cases = ['<testcase classname="suite" name="%s"></testcase>' % n for n in names]
os.makedirs(os.path.dirname(report), exist_ok=True)
open(report, "w").write('<?xml version="1.0"?><testsuites><testsuite name="full">%s</testsuite></testsuites>' % "".join(cases))
sys.exit(0)
"""
FULL_REPORT = ".pair/junit-full.xml"


class TestGateFromFullW107(PairTestCase):
    """W107:全量记录与当前内容同指纹才取它的结论。全量在跑的时候同一秒内等长改写了被跟踪的产物,
    跑完内容已不是记录里那份,门禁要单独跑(W107 review-impl 时随机出现过的那一种,这里把时序做成确定的)。

    为什么不用 `status` 前后夹着改写来测:`status` 算指纹之前会刷新真实索引,git 在那一步就把同秒改写的条目标脏了,
    碰不到这个毛病;毛病出在"改写之后、算指纹之前没有任何命令写过真实索引"的路径上,全量跑完直接取结论正是这一条。"""

    racy = True

    def setUp(self):
        self.outside = Path(tempfile.mkdtemp(prefix="pair-w108-"))
        self.addCleanup(shutil.rmtree, self.outside, True)
        (self.outside / "full.py").write_text(FULL_RUNNER, encoding="utf-8")
        (self.outside / "count.py").write_text(COUNTER, encoding="utf-8")
        self.gate = self.outside / "gate"
        self.fullc = self.outside / "full"
        q = lambda *a: " ".join(shlex.quote(str(x)) for x in a)
        self.config = {
            "test_cmd": "%s && %s" % (q(sys.executable, self.outside / "count.py", self.gate), TEST_CMD),
            "full_test_cmd": q(sys.executable, self.outside / "full.py", self.fullc, FULL_REPORT),
            "full_test_report": FULL_REPORT,
            "full_includes_gate": True,
        }
        super().setUp()
        self.repo.git("config", "core.trustctime", "false")
        for rel, text in (("suite/A", "green"), ("tests/artifact", "0\n"), ("src/artifact", "对应的实现\n")):
            self.repo.write(rel, text)
        if self.racy:
            self.repo.write("racy-second", str(past_second()))
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "chore: 全量套件的场景")

    def test_verify_setup_全量同秒等长改写了产物_门禁单独跑(self):
        self.repo.write("docs/reviews/setup-verification-tester.md", setup_report("W1", "W2"))
        r = self.repo.run(*VERIFY_OK, role="tester", env=NO_FRESH)
        self.assertAccepted(r)
        self.assertEqual(count(self.fullc), 1, "前提:verify-setup 跑了一次全量")
        self.assertEqual(count(self.gate), 1,
                         "全量跑完内容已变(产物被改写),全量记录不是这份内容的,门禁要单独跑;却取了全量结论:\n%r" % r)


class TestGateFromFullW107NotRacy(TestGateFromFullW107):
    """对照组:同样的改写不摆时间戳(落在当下),今天就认得出 —— 证明上面那条红只因为同一秒。"""

    racy = False


if __name__ == "__main__":
    unittest.main()
