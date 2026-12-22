# -*- coding: utf-8 -*-
"""W106:测试仓库用模板复制。

契约「测试仓库用模板复制」:

- 一个工作进程里第一次以某个键建仓库,照现在的步骤建,存成模板;同一进程同一个键,整个目录(连 `.git`)复制成新仓库,不共享、不链接;
- 键 = 配置的规范化 JSON(含类属性合并后的结果)、装进去的协议目录逐文件内容哈希、入口文件与 PLAN/CONTRACT/`.gitignore` 模板、`harness.py` 自身的哈希、`git --version`;
- `PAIR_HARNESS_NO_TEMPLATE=1` 不用模板,照现在的步骤建;
- 判据:开、关模板逐条一致(含跳过);模板目录里搜不到临时目录名(`pair-conf-`);一条用例改自己的仓库不影响下一条。

"开、关各跑一遍全量"是两遍全量,不放进用例(每次门禁多跑 8 分钟,与本轮目的相反):spec 回合手工做,记在笔记里。
这里只取一个模块在开、关下各跑一次逐条比对。

本文件里的用例会动 `harness` 的进程级模板表:每条都先换上一张空表(`patch.dict`),用完删掉自己建的模板根目录。
"""

import json
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

import harness
from harness import CONFIG, PairRepo, PairTestCase

HERE = Path(__file__).resolve().parent


class FreshTemplates(unittest.TestCase):
    """每条用例一张空的模板表;自己建的模板根目录用完删掉。"""

    def setUp(self):
        patcher = mock.patch.dict(harness._templates, {"pid": None, "root": None, "by_key": {}})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(self._drop_root)
        env = mock.patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop(harness.NO_TEMPLATE_ENV, None)

    def _drop_root(self):
        if harness._templates["root"] is not None:
            shutil.rmtree(harness._templates["root"], ignore_errors=True)

    def repo(self, config=None):
        r = PairRepo(config)
        self.addCleanup(r.cleanup)
        return r

    def templates(self):
        return dict(harness._templates["by_key"])


class TestKey(FreshTemplates):

    def test_同一配置_键相同_字典顺序不影响(self):
        """两个键都不在 CONFIG 里:合并后的插入顺序跟着传入的顺序走,要靠规范化(排序)才相同。"""
        self.assertNotIn("wake", CONFIG)
        self.assertNotIn("discuss_limit", CONFIG)
        a = harness.template_key({"discuss_limit": 3, "wake": True})
        b = harness.template_key({"wake": True, "discuss_limit": 3})
        self.assertEqual(a, b)

    def test_配置不同_键不同(self):
        self.assertNotEqual(harness.template_key(None), harness.template_key({"wake": True}))

    def test_按合并后的结果比_显式写出默认值与不写是同一个键(self):
        """类属性 config 与 CONFIG 合并后才是装进去的配置。"""
        self.assertEqual(harness.template_key(None), harness.template_key({"sync": CONFIG["sync"]}))

    def test_改了_CONFIG_默认值_键也变(self):
        before = harness.template_key(None)
        with mock.patch.dict(harness.CONFIG, {"shared_paths": ["docs/elsewhere"]}):
            self.assertNotEqual(harness.template_key(None), before)

    def test_协议目录任一文件内容变了_键就变(self):
        src = Path(tempfile.mkdtemp(prefix="w106-skill-"))
        self.addCleanup(shutil.rmtree, src, True)
        skill = src / "pair-protocol"
        shutil.copytree(harness.SKILL_SRC, skill, ignore=harness.NO_BYTECODE)
        with mock.patch.object(harness, "SKILL_SRC", skill):
            before = harness.template_key(None)
            ref = skill / "references" / "rules.md"
            ref.write_text(ref.read_text(encoding="utf-8") + "\n多一行\n", encoding="utf-8")
            self.assertNotEqual(harness.template_key(None), before, "不在 scripts/ 下的文件也要算")
            mid = harness.template_key(None)
            (skill / "scripts" / "新文件.txt").write_text("x", encoding="utf-8")
            self.assertNotEqual(harness.template_key(None), mid, "新增文件也要算")

    def test_模板文本变了_键就变(self):
        base = harness.template_key(None)
        for name in ("PLAN_TEMPLATE", "CONTRACT_TEMPLATE", "GITIGNORE_TEMPLATE", "AGENTS_TEMPLATE", "CLAUDE_TEMPLATE"):
            with self.subTest(name=name), mock.patch.object(harness, name, getattr(harness, name) + "改\n"):
                self.assertNotEqual(harness.template_key(None), base)

    def test_harness_py_自身变了_键就变(self):
        d = Path(tempfile.mkdtemp(prefix="w106-h-"))
        self.addCleanup(shutil.rmtree, d, True)
        copy = d / "harness.py"
        copy.write_bytes(Path(harness.__file__).read_bytes())
        with mock.patch.object(harness, "__file__", str(copy)):
            before = harness.template_key(None)
            copy.write_bytes(copy.read_bytes() + b"\n# changed\n")
            self.assertNotEqual(harness.template_key(None), before)

    def test_git_版本变了_键就变(self):
        d = Path(tempfile.mkdtemp(prefix="w106-git-"))
        self.addCleanup(shutil.rmtree, d, True)
        fake = d / "git"
        fake.write_text("#!/bin/sh\necho 'git version 0.0.fake'\n", encoding="utf-8")
        fake.chmod(0o755)
        before = harness.template_key(None)
        os.environ["PATH"] = str(d) + os.pathsep + os.environ.get("PATH", "")
        self.assertNotEqual(harness.template_key(None), before)


class TestCopy(FreshTemplates):

    def test_同一个键只建一次模板_第二个仓库是复制来的(self):
        with mock.patch.object(harness, "init_repo", wraps=harness.init_repo) as init:
            self.repo({"wake": True})
            self.repo({"wake": True})
            self.assertEqual(init.call_count, 1)
            self.repo({"wake": False})
            self.assertEqual(init.call_count, 2, "不同的键另建")
        self.assertEqual(len(self.templates()), 2)

    def test_复制不共享不链接(self):
        a, b = self.repo(), self.repo()
        tpl = harness.template_for(None)
        self.assertNotEqual(a.dir, b.dir)
        for r in (a, b):
            self.assertFalse(r.dir.is_symlink())
            self.assertNotEqual(r.dir.resolve(), tpl.resolve())
            for p in r.dir.rglob("*"):
                st = os.lstat(p)
                self.assertFalse(stat.S_ISLNK(st.st_mode), "复制出来的不能是链接:%s" % p)
                if stat.S_ISREG(st.st_mode):
                    self.assertEqual(st.st_nlink, 1, "不能是硬链接:%s" % p)

    def test_一条用例改自己的仓库_不影响模板与下一条(self):
        a = self.repo()
        a.write("src/W1", "改了")
        a.git("add", "-A")
        a.git("commit", "-q", "-m", "feat: 改了自己的仓库")
        a.write("tests/未提交", "x")
        a.tamper_state(phase="impl")
        (a.dir / ".git" / "config").write_text("坏掉的配置", encoding="utf-8")
        b = self.repo()
        self.assertEqual(b.commit_count(), 1)
        self.assertFalse(b.exists("src/W1"))
        self.assertFalse(b.exists("tests/未提交"))
        self.assertEqual(b.state()["phase"], "idle")
        self.assertEqual(b.git("status", "--porcelain").stdout, b"")
        self.assertEqual(b.git("config", "user.name").stdout.decode().strip(), "conformance")

    def test_模板里搜不到临时目录名(self):
        self.repo()
        self.repo({"wake": True})
        root = harness._templates["root"]
        self.assertTrue(root.name.startswith(harness.TEMPLATE_PREFIX))
        self.assertNotIn("pair-conf-", str(root))
        hits = [p for p in root.rglob("*") if "pair-conf-" in p.name
                or (p.is_file() and b"pair-conf-" in p.read_bytes())]
        self.assertEqual(hits, [])

    def test_与不用模板建的仓库内容一致(self):
        with_tpl = self.repo({"wake": True})
        os.environ[harness.NO_TEMPLATE_ENV] = "1"
        plain = self.repo({"wake": True})
        for r in (with_tpl, plain):
            self.assertEqual(r.git("status", "--porcelain", "--untracked-files=all").stdout, b"")
        q = lambda r, *a: r.git(*a).stdout
        self.assertEqual(q(with_tpl, "ls-files", "-s"), q(plain, "ls-files", "-s"))
        self.assertEqual(q(with_tpl, "rev-parse", "HEAD^{tree}"), q(plain, "rev-parse", "HEAD^{tree}"))
        self.assertEqual(q(with_tpl, "log", "--format=%s %an %ae"), q(plain, "log", "--format=%s %an %ae"))
        self.assertEqual(q(with_tpl, "config", "--local", "--list"), q(plain, "config", "--local", "--list"))
        self.assertEqual(with_tpl.state(), plain.state())

    def test_复制出来的仓库能直接跑协议命令(self):
        r = self.repo()
        self.assertEqual(r.run("status").code, 0)

    def test_模板被删了就重建(self):
        self.repo()
        tpl = harness.template_for(None)
        shutil.rmtree(tpl)
        r = self.repo()
        self.assertEqual(r.commit_count(), 1)


class TestSwitchAndLifetime(FreshTemplates):

    def test_关掉开关就不碰模板(self):
        os.environ[harness.NO_TEMPLATE_ENV] = "1"
        with mock.patch.object(harness, "template_for", side_effect=AssertionError("不该用模板")):
            r = self.repo()
        self.assertEqual(r.commit_count(), 1)
        self.assertIsNone(harness._templates["root"])

    def test_开关只认_1(self):
        os.environ[harness.NO_TEMPLATE_ENV] = "0"
        self.repo()
        self.assertEqual(len(self.templates()), 1)

    def test_换了进程_不沿用旧的模板(self):
        self.repo()
        old_root = harness._templates["root"]
        self.addCleanup(shutil.rmtree, old_root, True)
        with mock.patch.object(harness.os, "getpid", return_value=os.getpid() + 100000):
            with mock.patch.object(harness, "init_repo", wraps=harness.init_repo) as init:
                self.repo()
                self.assertEqual(init.call_count, 1, "新进程要自己建")
        self.assertNotEqual(harness._templates["root"], old_root)

    def test_退出时只删自己进程的模板根(self):
        self.repo()
        root = harness._templates["root"]
        harness._drop_templates(os.getpid() + 100000)
        self.assertTrue(root.exists(), "别的进程的退出不该删")
        harness._drop_templates(os.getpid())
        self.assertFalse(root.exists())

    def test_模板数有上限_淘汰最久没用的(self):
        key = lambda n: harness.template_key({"discuss_limit": n})
        with mock.patch.object(harness, "TEMPLATE_LIMIT", 2):
            self.repo({"discuss_limit": 1})
            self.repo({"discuss_limit": 2})
            one, two = self.templates()[key(1)], self.templates()[key(2)]
            self.repo({"discuss_limit": 1})                # 1 刚用过,2 最久没用
            self.repo({"discuss_limit": 3})                # 淘汰 2
        self.assertEqual(set(self.templates()), {key(1), key(3)})
        self.assertTrue(one.exists())
        self.assertFalse(two.exists(), "淘汰的模板要删掉")


class TestPairTestCaseUsesTemplate(PairTestCase):
    """类属性 `config` 照常生效:复制来的仓库里装的就是合并后的配置。"""

    config = {"wake": True, "discuss_limit": 7}

    def test_类属性配置装进去了(self):
        cfg = json.loads(self.repo.read(".pair/config.json"))
        self.assertEqual(cfg, harness.merged_config(self.config))


class TestOnOffSameResults(unittest.TestCase):
    """取一个模块,开、关模板各跑一次,逐条结果一致(含跳过)。全量的同一比对在 spec 回合手工做。"""

    MODULE = "test_v1_frozen"

    def run_module(self, env_value):
        out = Path(tempfile.mkdtemp(prefix="w106-onoff-"))
        self.addCleanup(shutil.rmtree, out, True)
        env = dict(os.environ)
        env.pop(harness.NO_TEMPLATE_ENV, None)
        if env_value is not None:
            env[harness.NO_TEMPLATE_ENV] = env_value
        proc = subprocess.run([sys.executable, str(HERE / "run.py"), "-j", "4", "--junit-xml", str(out / "r.xml"),
                               self.MODULE], cwd=str(HERE), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        cases = {"%s.%s" % (c.get("classname"), c.get("name")): "".join(k.tag for k in c)
                 for c in ET.parse(str(out / "r.xml")).getroot().iter("testcase")}
        return proc.returncode, cases

    def test_开关前后逐条一致(self):
        rc_on, on = self.run_module(None)
        rc_off, off = self.run_module("1")
        self.assertTrue(on, "前提:跑到了用例")
        self.assertEqual((rc_on, on), (rc_off, off))


if __name__ == "__main__":
    unittest.main()
