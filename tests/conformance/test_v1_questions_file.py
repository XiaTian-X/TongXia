# -*- coding: utf-8 -*-
"""W92:问题文件与提问校验(开放条目 60)。

契约「问题文件与提问校验」。问题文件缺省 `docs/reviews/questions.md`(harness 的 `shared_paths` 是 `docs/reviews`);
条目 `## Q<n> — <问题>` 带 `- 提问方:`、`- 推荐答案:`、`- 理由:`。agent 的四个提交入口(正常交接、`discuss` 开场、
讨论回合交接、`resume`)共用一个校验:新增 `## A<n>` 一律拒;新增的 Q 缺字段、编号重复、提问方不等于执行角色 → 拒。
人类直接提交不管。

讨论入口在 understand 下造(空闲时可进,不受额度限制)。
"""

import json

from harness import BareRepo, PairTestCase, setup_report

QFILE = "docs/reviews/questions.md"
PROPOSAL = "docs/proposals/读懂存量.md"

PY_PROJECT = {
    "pyproject.toml": "[project]\nname = \"legacy\"\n",
    "src/__init__.py": "",
    "tests/__init__.py": "",
    "tests/test_ok.py": ("import unittest\n\n"
                         "class T(unittest.TestCase):\n"
                         "    def test_ok(self):\n        self.assertTrue(True)\n"),
}


def q(n, asker, rec="保持现状", why="两种都说得通,要人类定", omit=None, title="空输入该返回什么"):
    fields = [("提问方", asker), ("推荐答案", rec), ("理由", why)]
    lines = ["", "## Q%d — %s" % (n, title), ""]
    lines += ["- %s: %s" % (k, v) for k, v in fields if k != omit]
    return "\n".join(lines) + "\n"


def a(n, text="按推荐的来"):
    return "\n## A%d — %s\n\n- 答复方: 人类\n" % (n, text)


class QuestionsBase(PairTestCase):

    config = {"proposal_paths": ["docs/proposals"]}

    def append_q(self, text):
        old = self.repo.read(QFILE) if self.repo.exists(QFILE) else "# 待人类回答的问题\n"
        self.repo.write(QFILE, old + text)

    def human_commits_q(self, text):
        self.append_q(text)
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "docs: 人类写的问题")

    def snapshot(self):
        return self.repo.commit_count(), self.repo.read(".pair/state.json")

    def assertRefusedClean(self, r, before, *needles):
        self.assertRefused(r, *needles)
        self.assertEqual(self.snapshot(), before, "被拒之后提交数与状态文件都不该变")

    # --- 正常交接:dev 在 impl ---------------------------------------------
    def dev_handoff(self, qtext):
        self.repo.advance_to("impl")
        self.repo.write("src/W1")
        self.append_q(qtext)
        before = self.snapshot()
        return self.repo.run("handoff", "实现 W1", role="dev"), before

    # --- understand ------------------------------------------------------
    def say(self, role, text):
        old = self.repo.read(PROPOSAL) if self.repo.exists(PROPOSAL) else "# 读懂存量\n"
        self.repo.write(PROPOSAL, old + "\n## %s\n\n%s\n" % (role, text))

    def open_understand(self):
        self.say("tester", "我的独立理解:入口在 src,空输入返回空串。")
        return self.repo.run("discuss", "--understand", "--proposal", PROPOSAL, "读懂存量", role="tester")

    def reply(self):
        self.say("dev", "我的独立理解与交叉检查:同意入口那条。")
        return self.repo.run("handoff", "dev 的理解与交叉检查", role="dev")


class TestAsk(QuestionsBase):

    def test_dev_在自己的回合追加合规的_Q1_交接放行_问题文件进了提交(self):
        r, _ = self.dev_handoff(q(1, "dev"))
        self.assertAccepted(r)
        head = self.repo.git("show", "HEAD:%s" % QFILE).stdout.decode("utf-8")
        self.assertIn("## Q1 — ", head)

    def test_tester_在讨论回合追加合规的_Q_放行(self):
        self.human_commits_q(q(1, "dev"))
        self.say("tester", "我的独立理解:入口在 src。")
        self.append_q(q(2, "tester"))
        self.assertAccepted(self.repo.run("discuss", "--understand", "--proposal", PROPOSAL, "读懂存量", role="tester"))

    def test_缺推荐答案_被拒(self):
        r, before = self.dev_handoff(q(1, "dev", omit="推荐答案"))
        self.assertRefusedClean(r, before, "Q1", "推荐答案")

    def test_推荐答案为空_被拒(self):
        r, before = self.dev_handoff(q(1, "dev", rec=""))
        self.assertRefusedClean(r, before, "Q1", "推荐答案")

    def test_编号与已有的_Q_重复_被拒(self):
        self.human_commits_q(q(1, "dev"))
        r, before = self.dev_handoff(q(1, "dev", title="另一个问题"))
        self.assertRefusedClean(r, before, "Q1")

    def test_dev_替_tester_提问_被拒(self):
        r, before = self.dev_handoff(q(1, "tester"))
        self.assertRefusedClean(r, before, "Q1", "提问方")


class TestAnswerRefused(QuestionsBase):

    def setUp(self):
        super().setUp()
        self.human_commits_q(q(1, "dev"))

    def test_正常交接追加_A1_被拒_文案指向_answer(self):
        r, before = self.dev_handoff(a(1))
        self.assertRefusedClean(r, before, "answer")

    def test_discuss_开场追加_A1_被拒(self):
        self.append_q(a(1))
        before = self.snapshot()
        self.assertRefusedClean(self.open_understand(), before, "answer")

    def test_讨论回合交接追加_A1_被拒(self):
        self.assertAccepted(self.open_understand())
        self.append_q(a(1))
        before = self.snapshot()
        self.assertRefusedClean(self.reply(), before, "answer")

    def test_resume_时追加_A1_被拒(self):
        self.assertAccepted(self.open_understand())
        self.assertAccepted(self.reply())
        self.say("tester", "交叉检查:复核过,成立。")
        self.append_q(a(1))
        before = self.snapshot()
        r = self.repo.run("resume", "读懂了", "--no-draft", "只读懂,不立项", role="tester")
        self.assertRefusedClean(r, before, "answer")

    def test_对照_人类直接提交_A1_不管(self):
        self.human_commits_q(a(1))
        self.assertIn("## A1 — ", self.repo.git("show", "HEAD:%s" % QFILE).stdout.decode("utf-8"))
        r, _ = self.dev_handoff(q(2, "dev"))
        self.assertAccepted(r)


class TestAppendOnly(QuestionsBase):

    def test_改写已提交的问题文件_被拒(self):
        self.human_commits_q(q(1, "dev"))
        self.repo.advance_to("impl")
        self.repo.write("src/W1")
        self.repo.write(QFILE, self.repo.read(QFILE).replace("保持现状", "改成别的"))
        before = self.snapshot()
        self.assertRefusedClean(self.repo.run("handoff", "实现 W1", role="dev"), before)


class TestConfig(PairTestCase):

    def verify(self):
        self.repo.write("docs/reviews/setup-verification-dev.md", setup_report("W1", "W2"))
        return self.repo.run("verify-setup", "--drafter", "other", role="dev")

    def set_cfg(self, **kw):
        cfg = json.loads(self.repo.read(".pair/config.json"))
        cfg.update(kw)
        self.repo.write(".pair/config.json", json.dumps(cfg, ensure_ascii=False, indent=2))
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "人类改配置")

    def test_对照_缺省配置时_verify_setup_通过(self):
        self.assertAccepted(self.verify())

    def test_指向共享路径以外_verify_setup_失败(self):
        self.set_cfg(questions_file="docs/notes/questions.md")
        self.assertRefused(self.verify(), "questions_file")

    def test_在共享路径的子目录里_不是顶层_verify_setup_失败(self):
        self.set_cfg(questions_file="docs/reviews/sub/questions.md")
        self.assertRefused(self.verify(), "questions_file")

    def test_init_写出_questions_file_为缺省路径(self):
        bare = BareRepo(PY_PROJECT)
        self.addCleanup(bare.cleanup)
        self.assertEqual(bare.run("init").code, 0)
        cfg = json.loads(bare.read(".pair/config.json"))
        self.assertEqual(cfg.get("questions_file"), "docs/reviews/questions.md")
