# -*- coding: utf-8 -*-
"""W116:`init` 找不到源码目录就说;`verify-setup` 的孤儿警告按顶层目录归并、源码目录排在前面。

契约「`init` 猜不准就说」。第六十五轮外部运行:源码在根目录 `tomlkit/`、没有 `src/`,`init` 把 dev 定为不存在的 `src`,
说明写「目录切分:tests / src」;孤儿清单前 10 个全是点文件与 `init` 自己生成的入口文件,真正的源码目录没露面。
措辞不钉死:只认「源码目录」「核对」「不划归」「人类」这几个契约里的词,其余看路径与数字。
"""

import json
import re
import unittest

from harness import BareRepo, PairTestCase, orphan_block, setup_report

PYPROJECT = "[project]\nname = \"demo\"\nversion = \"0\"\n"
TEST = "def test_ok():\n    assert True\n"
ENTRIES = ("AGENTS.md", "GEMINI.md", "CONVENTIONS.md", ".clinerules", ".windsurfrules",
           ".github/copilot-instructions.md", "CLAUDE.md", ".cursor/rules/pair.mdc")


class TestInit(unittest.TestCase):

    def init(self, files, tests="tests", prepare=None):
        repo = BareRepo(dict({"pyproject.toml": PYPROJECT, tests + "/test_x.py": TEST}, **files))
        self.addCleanup(repo.cleanup)
        if prepare:
            prepare(repo)
        r = repo.run("init", role="human")
        self.assertEqual(r.code, 0, r)
        return repo, r.out

    def region(self, out):
        """从「角色路径」那一行到基线检查之前。"""
        i = out.index("  角色路径:")
        return out[i:out.index("  基线检查: 正在跑", i)]

    def roles(self, repo):
        return json.loads(repo.read(".pair/config.json"))["roles"]

    # --- 源码目录不存在 ----------------------------------------------------
    def test_没有源码目录_说没找到_暂填什么_请人核对_配置照旧填默认值(self):
        repo, out = self.init({"tomlkit/__init__.py": ""})
        self.assertNotIn("目录切分", out)
        text = self.region(out)
        for word in ("源码目录", "src", "核对", "tomlkit"):
            self.assertIn(word, text)
        self.assertEqual(self.roles(repo), {"tester": ["tests"], "dev": ["src"]})

    def test_另几种测试目录_同样提醒(self):
        for tests in ("test", "spec"):
            with self.subTest(tests=tests):
                repo, out = self.init({"pkg/a.py": ""}, tests=tests)
                self.assertNotIn("目录切分", out)
                self.assertIn("源码目录", self.region(out))
                self.assertIn("pkg", self.region(out))
                self.assertEqual(self.roles(repo), {"tester": [tests], "dev": ["src"]})

    def test_填的目录只是包着测试目录_也算没找到(self):
        """`src/test` 没有 `src/main`:填的 `src` 虽然存在,里面只有测试。"""
        repo, out = self.init({"app/A.java": ""}, tests="src/test")
        self.assertNotIn("目录切分", out)
        text = self.region(out)
        self.assertIn("源码目录", text)
        self.assertIn("核对", text)
        self.assertIn("app", text)
        self.assertEqual(self.roles(repo), {"tester": ["src/test"], "dev": ["src"]})

    def test_候选_只列有已跟踪文件的顶层目录_不含测试_点目录_docs(self):
        def untracked(repo):
            (repo.dir / "mnode").mkdir()
            (repo.dir / "mnode" / "x.js").write_text("x", encoding="utf-8")

        _, out = self.init({"aaa/deep/er/x.py": "", "zzz/y.py": "", "源码/z.py": "", "docs/guide.md": "x",
                            ".github/workflows/ci.yml": "x", "setup.cfg": ""}, prepare=untracked)
        text = self.region(out)
        for name in ("aaa", "zzz", "源码"):
            self.assertIn(name, text)
        for name in ("docs", ".github", ".agents", "mnode", "setup.cfg", "pyproject.toml", "deep"):
            self.assertNotIn(name, text)
        at = [text.index(n) for n in ("aaa", "zzz", "源码")]
        self.assertNotIn("tests", text[min(at):max(at)], "候选里不该有测试目录")

    def test_没有候选就不列(self):
        """只有测试与 docs:照样说没找到、请人核对,不留一个空的候选清单。"""
        _, out = self.init({"docs/guide.md": "x", "tomlkit.py": ""})
        text = self.region(out)
        self.assertIn("源码目录", text)
        self.assertIn("核对", text)
        self.assertNotIn("docs", text)
        self.assertNotIn("tomlkit", text)
        # 不看措辞:有一个候选时的说明抠掉候选名,若与没有候选时一样,就是把引导语留下来空着了。
        _, one = self.init({"docs/guide.md": "x", "tomlkit.py": "", "qqq/a.py": ""})
        self.assertIn("qqq", self.region(one))
        self.assertNotEqual("".join(self.region(one).replace("qqq", "").split()), "".join(text.split()), "候选是空的就别列")

    # --- 不变的 ------------------------------------------------------------
    def test_源码目录存在_一字不变(self):
        for tests, src in (("tests", "src"), ("test", "src"), ("spec", "lib"), ("src/test", "src/main")):
            with self.subTest(tests=tests):
                repo, out = self.init({src + "/a.py": "", "tomlkit/b.py": ""}, tests=tests)
                self.assertEqual(self.region(out), "  角色路径: tester=['%s']  dev=['%s']   (目录切分:%s / %s)\n"
                                 % (tests, src, tests, src))
                self.assertEqual(self.roles(repo), {"tester": [tests], "dev": [src]})

    def test_配对的目录没有_但填的_src_存在_照旧算找到(self):
        repo, out = self.init({"src/a.py": "", "tomlkit/b.py": ""}, tests="spec")
        self.assertEqual(self.region(out), "  角色路径: tester=['spec']  dev=['src']   (目录切分:spec / src)\n")
        self.assertEqual(self.roles(repo), {"tester": ["spec"], "dev": ["src"]})

    def test_已有配置时重跑_不变(self):
        repo, _ = self.init({"tomlkit/__init__.py": ""})
        before = repo.read(".pair/config.json")
        r = repo.run("init", role="human")
        self.assertEqual(r.code, 0, r)
        self.assertEqual(self.region(r.out), "  角色路径: tester=['tests']  dev=['src']   (已有 config)\n")
        self.assertEqual(repo.read(".pair/config.json"), before)


class OrphanBase(PairTestCase):

    # `.gitignore` 是 harness 铺的,划给 dev,清单里就只剩用例自己造的
    config = {"require_setup_verification": True, "roles": {"tester": ["tests"], "dev": ["src", ".gitignore"]}}

    def verify(self, *paths):
        for p in paths:
            self.repo.write(p, "x")
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "人类提交")
        self.repo.write("docs/reviews/setup-verification.md", setup_report("W1", "W2"))
        r = self.repo.run("verify-setup", "--drafter", "other", role="dev")
        self.assertAccepted(r)
        return r.text

    def block(self, text):
        out = orphan_block(text)
        self.assertTrue(out, "没有孤儿警告:\n%s" % text)
        return out

    def total(self, block):
        return int(re.search(r"(\d+) 个孤儿", block[0]).group(1))

    def at(self, block, name):
        """列出 `name` 的那一行的下标;没有列出来是 None。"""
        return next((i for i, l in enumerate(block) if re.match(r"\s*%s(/|\s|$)" % re.escape(name), l)), None)

    def numbers(self, line):
        return [int(n) for n in re.findall(r"\d+", line)]


class TestOrphanListing(OrphanBase):

    def test_同一个顶层目录归成一行_写文件数_总数按文件算(self):
        block = self.block(self.verify("lib/a.py", "lib/b.py", "lib/deep/c.py", "源码/x.py", "源码/y.py"))
        self.assertEqual(self.total(block), 5)
        self.assertEqual(self.numbers(block[self.at(block, "lib")]), [3])
        self.assertEqual(self.numbers(block[self.at(block, "源码")]), [2])
        self.assertNotIn("a.py", "\n".join(block))
        self.assertEqual(len([l for l in block if "lib" in l]), 1)

    def test_目录在前_根文件其次_点开头的最后(self):
        block = self.block(self.verify(".aaa.toml", ".bbb/x.yml", "aaa.cfg", "zzz/a.py", "Makefile"))
        order = [self.at(block, n) for n in ("zzz", "aaa.cfg", "Makefile", ".aaa.toml", ".bbb")]
        self.assertNotIn(None, order, "\n".join(block))
        zzz, cfg, make, dotfile, dotdir = order
        self.assertLess(zzz, min(cfg, make))
        self.assertLess(max(cfg, make), min(dotfile, dotdir))
        self.assertEqual(self.numbers(block[dotdir]), [1])

    def test_外部运行那种仓库_源码目录露面_其余报剩余行数(self):
        """12 个点文件曾经把前 10 个占满;剩余数按归并之后的行算,不按文件算。"""
        dots = [".dot%s" % c for c in "abcdefghijkl"]
        block = self.block(self.verify(*(dots + ["tomlkit/m%d.py" % i for i in range(20)] + ["README.rst"])))
        self.assertEqual(self.total(block), 33)
        self.assertEqual(self.numbers(block[self.at(block, "tomlkit")]), [20])
        self.assertIsNotNone(self.at(block, "README.rst"))
        listed = [n for n in dots + ["tomlkit", "README.rst"] if self.at(block, n) is not None]
        self.assertEqual(len(listed), 10, "\n".join(block))
        rest = [l for l in block[1:] if self.numbers(l) and "tomlkit" not in l]
        self.assertEqual([self.numbers(l) for l in rest], [[4]], "14 行列 10 行,剩 4 行:\n%s" % "\n".join(block))

    def test_正好十行_不写剩余(self):
        block = self.block(self.verify(*["d%s/x" % c for c in "abcdefghij"]))
        self.assertEqual([self.numbers(l) for l in block[1:] if self.numbers(l)], [[1]] * 10, "\n".join(block))

    def test_入口文件不进清单与总数(self):
        """`init` 生成的 8 个不算;同目录下别的文件照算。"""
        self.verify(*ENTRIES)
        block = self.block(self.verify(".github/workflows/ci.yml", "lib/a.py", "lib/AGENTS.md"))
        self.assertEqual(self.total(block), 3)
        self.assertEqual(self.numbers(block[self.at(block, ".github")]), [1])
        self.assertEqual(self.numbers(block[self.at(block, "lib")]), [2])
        for name in ("AGENTS.md", "GEMINI.md", "CONVENTIONS.md", "CLAUDE.md", ".clinerules", ".windsurfrules", ".cursor"):
            self.assertIsNone(self.at(block, name), name)

    def test_只剩入口文件_没有这条警告(self):
        text = self.verify(*ENTRIES)
        self.assertNotRegex(text, r"\d+ 个孤儿")

    def test_末尾说明不划归也可以_那就只有人类能改(self):
        block = self.block(self.verify("lib/a.py", ".x"))
        tail = "\n".join(block[max(self.at(block, "lib"), self.at(block, ".x")) + 1:])
        self.assertIn("不划归", tail)
        self.assertIn("人类", tail)


class TestIgnoredListingUnchanged(OrphanBase):
    """「不受边界保护」那份清单共用同一个打印函数,它不归并。"""

    config = dict(OrphanBase.config, ignore_paths=["build"])

    def test_不受保护的清单照旧逐个列(self):
        text = self.verify("build/a.json", "build/b.json")
        self.assertIn("2 个文件不受边界保护", text)
        self.assertIn("      build/a.json\n      build/b.json", text)
        self.assertNotIn("不划归", text)


if __name__ == "__main__":
    unittest.main()
