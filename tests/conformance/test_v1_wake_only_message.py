# -*- coding: utf-8 -*-
"""W86:入口段落写明"消息只用来唤醒"。

契约「消息只用来唤醒」。宿主陆续自带会话间消息,两个 agent 不经过协议就能私聊 —— 产出趋同,而且不进 git。
协议挡不住它,只能在入口文件(agent 没加载 skill 时也读得到的唯一位置)给出立场与更好的路:
讨论用 `discuss`,请对方动手用 `request`,收到消息先跑 `whose-turn`。

**只断言命令名,不断言句子**(契约原话)—— 措辞以后会改,改措辞不该失败。
样板入口文件与 `ACTIVATOR` 逐字节一致由 `test_v1_shipped` 的现有用例管。
"""

import unittest

from harness import BareRepo

BEGIN = "<!-- pair-protocol:begin -->"
END = "<!-- pair-protocol:end -->"
COMMANDS = ("discuss", "request", "whose-turn")

PY_PROJECT = {
    "pyproject.toml": "[project]\nname = \"legacy\"\n",
    "src/__init__.py": "",
    "tests/__init__.py": "",
    "tests/test_ok.py": ("import unittest\n\n"
                         "class T(unittest.TestCase):\n"
                         "    def test_ok(self):\n        self.assertTrue(True)\n"),
}


class TestEntryFilesNameTheCommands(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        bare = BareRepo(PY_PROJECT)
        try:
            r = bare.run("init")
            assert r.code == 0, r
            cls.agents_md = bare.read("AGENTS.md")
            cls.cursor_mdc = bare.read(".cursor/rules/pair.mdc")
        finally:
            bare.cleanup()

    def activator(self):
        text = self.agents_md
        self.assertIn(BEGIN, text, "前提:init 写的 AGENTS.md 有激活段落的起止标记")
        self.assertIn(END, text)
        return text[text.index(BEGIN):text.index(END)]

    def test_AGENTS_md_的激活段落写了三个命令名(self):
        section = self.activator()
        for cmd in COMMANDS:
            with self.subTest(cmd=cmd):
                self.assertIn(cmd, section)

    def test_cursor_规则写了三个命令名(self):
        for cmd in COMMANDS:
            with self.subTest(cmd=cmd):
                self.assertIn(cmd, self.cursor_mdc)
