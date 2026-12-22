# -*- coding: utf-8 -*-
"""W85:样板配置带上 `init` 写的全部键,孤儿判定排除提案目录。

契约「提案目录在样板与孤儿判定里落全」。第五十四轮独立运行:
- `init` 写的配置有 `proposal_paths`,`make-demo.py` 复制的样板配置却没有,样板项目第一次 `discuss` 就被拒;
- `is_orphan` 没排除提案目录,批准落地的提案此后每次 `verify-setup` 都被报成"两个 agent 都写不了"的孤儿。

样板配置的键从一次真实 `init` 的产物里读,不在用例里抄一份键表 —— 抄的那份会和 `init` 一起过时。
"""

import json

from harness import REPO, BareRepo, PairTestCase, orphan_block, setup_report

DEMO_CONFIG = REPO / "examples" / "demo-project" / ".pair" / "config.json"
PY_PROJECT = {
    "pyproject.toml": "[project]\nname = \"legacy\"\n",
    "src/__init__.py": "",
    "tests/__init__.py": "",
    "tests/test_ok.py": ("import unittest\n\n"
                         "class T(unittest.TestCase):\n"
                         "    def test_ok(self):\n        self.assertTrue(True)\n"),
}

PROPOSAL = "docs/proposals/P1.md"
NESTED_PROPOSAL = "docs/proposals/archive/P0.md"
ORPHAN = "lib/helper"


class TestDemoConfigHasInitKeys(PairTestCase):

    def init_config(self):
        bare = BareRepo(PY_PROJECT)
        self.addCleanup(bare.cleanup)
        r = bare.run("init")
        self.assertEqual(r.code, 0, r)
        return json.loads(bare.read(".pair/config.json"))

    def demo_config(self):
        return json.loads(DEMO_CONFIG.read_text(encoding="utf-8"))

    def test_样板配置的键包含_init_写的全部键(self):
        init_keys = set(self.init_config())
        self.assertIn("proposal_paths", init_keys, "前提:init 写的配置里有 proposal_paths")
        missing = sorted(init_keys - set(self.demo_config()))
        self.assertEqual(missing, [], "样板配置缺 init 写的这些键:%s" % ", ".join(missing))

    def test_样板配置的提案目录是_docs_proposals(self):
        self.assertEqual(self.demo_config().get("proposal_paths"), ["docs/proposals"])


class OrphanBase(PairTestCase):

    REPORT = setup_report("W1", "W2")

    def verify(self):
        self.repo.write(PROPOSAL, "# 提案 P1\n\n已批准落地的提案。\n")
        self.repo.write(NESTED_PROPOSAL, "# 提案 P0\n\n归档的旧提案。\n")
        self.repo.write(ORPHAN, "谁都不拥有的文件")
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "人类提交:提案与一个孤儿")
        self.repo.write("docs/reviews/setup-verification.md", self.REPORT)
        r = self.repo.run("verify-setup", "--drafter", "other", role="dev")
        self.assertEqual(r.code, 0, r)
        rows = orphan_block(r.text)[1:]
        self.assertTrue(rows, "前提:这一轮真的检出了孤儿")
        return "\n".join(rows)              # W116:按顶层目录归并,所以下面看 `docs`、`lib` 在不在,不看完整路径


class TestProposalsAreNotOrphans(OrphanBase):

    config = {"require_setup_verification": True, "proposal_paths": ["docs/proposals"]}

    def test_提案目录下的已跟踪文件不算孤儿_真正的孤儿照报(self):
        rows = self.verify()
        self.assertIn("lib", rows)
        self.assertNotIn("docs", rows)

    def test_提案目录的子目录里的也不算(self):
        """只认直接放在提案目录下的话,归档那份会让 `docs` 重新出现。"""
        self.assertNotIn("docs", self.verify())


class TestControlWithoutProposalPaths(OrphanBase):
    """对照:同一份文件,没配 `proposal_paths` 时它确实是孤儿 —— 上面的"不提"不是因为孤儿判定压根没看到它。"""

    config = {"require_setup_verification": True}

    def test_没配提案目录时它被报成孤儿(self):
        rows = self.verify()
        self.assertIn("docs", rows)
        self.assertIn("lib", rows)
