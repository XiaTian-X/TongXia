# -*- coding: utf-8 -*-
"""W94:列出待答问题与新答复,`report` 计数。

契约「待答问题的列出与报告」。
- `status` 紧跟"待人类批准的提案"之后、规划做完的提前收尾之前,两个角色、任何阶段都打:
  有未答的 Q 时打"待人类回答"一段(每条 `Q<n> <问题> —— 推荐:<推荐答案>`,外加给人类的命令与代录说明);
  "你上次交接之后的新答复":本角色最近一次交接提交(正文第一行任意位置有 `role=<本角色>`,讨论回合也算)时问题文件里的
  `## A<n>` 集合,与工作区比较,多出来的逐条列 `A<n> <答复>`;没有交接过时以空集比较。
- `whose-turn` 不因问题输出 `stop`;`report` 新增"待答 / 已答"一行,值 `<未答> / <已答>`。

问题由人类直接提交(W92:人类直接提交不管),答复用 `PAIR_ROLE=human answer`(W93)。
段落按标题里的关键字切:从含关键字的那一行起,到下一个含 `>>>` 或以 `===` 开头的行为止。
"""

from harness import PLAN_TEMPLATE, PairTestCase

QFILE = "docs/reviews/questions.md"
PROPOSAL = "docs/proposals/读懂存量.md"
TITLE = "空输入该返回什么"
REC = "返回空串"
Q1 = ("# 待人类回答的问题\n\n## Q1 — %s\n\n- 提问方: dev\n- 推荐答案: %s\n- 理由: 两种读法契约都容得下\n"
      % (TITLE, REC))
PENDING = "待人类回答"
NEW = "新答复"
REPLY = "按这个来办"
DONE_PLAN = PLAN_TEMPLATE.replace("- [ ] **W1**", "- [x] **W1**").replace("- [ ] **W2**", "- [x] **W2**")
REPORT_LABEL = "待答 / 已答"


def section(out, key):
    """从含 key 的那一行起到下一个段落标题为止;没有这一段返回 None。"""
    lines = out.splitlines()
    for i, ln in enumerate(lines):
        if key in ln:
            body = []
            for nxt in lines[i + 1:]:
                if ">>>" in nxt or nxt.lstrip().startswith("==="):
                    break
                body.append(nxt)
            return "\n".join([ln] + body)
    return None


class StatusBase(PairTestCase):

    config = {"proposal_paths": ["docs/proposals"]}

    def human_commits_q(self, text=Q1):
        self.repo.write(QFILE, text)
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "docs: 人类写的问题")

    def human_answers(self, n=1, text=REPLY):
        r = self.repo.run("answer", "Q%d" % n, text, role=None, env={"PAIR_ROLE": "human"})
        self.assertEqual(r.code, 0, r)

    def status(self, role):
        r = self.repo.run("status", role=role)
        self.assertEqual(r.code, 0, r)
        return r.out

    def assertPendingListed(self, out):
        sec = section(out, PENDING)
        self.assertIsNotNone(sec, "没有\"待人类回答\"这一段:\n" + out)
        self.assertIn("Q1", sec)
        self.assertIn(TITLE, sec)
        self.assertIn("推荐", sec)
        self.assertIn(REC, sec)
        return sec

    def assertNotPending(self, out):
        sec = section(out, PENDING)
        self.assertTrue(sec is None or "Q1" not in sec, "Q1 已答,不该还在\"待人类回答\"里:\n" + (sec or ""))

    def new_answers(self, out):
        return section(out, NEW) or ""

    # --- understand ------------------------------------------------------
    def say(self, role, text):
        old = self.repo.read(PROPOSAL) if self.repo.exists(PROPOSAL) else "# 读懂存量\n"
        self.repo.write(PROPOSAL, old + "\n## %s\n\n%s\n" % (role, text))

    def understand_open(self):
        self.say("tester", "我的独立理解:入口在 src,空输入返回空串。")
        r = self.repo.run("discuss", "--understand", "--proposal", PROPOSAL, "读懂存量", role="tester")
        self.assertEqual(r.code, 0, r)

    def discuss_turn(self, role, text):
        self.say(role, text)
        r = self.repo.run("handoff", "%s 的发言" % role, role=role)
        self.assertEqual(r.code, 0, r)


class TestPendingListed(StatusBase):

    def setUp(self):
        super().setUp()
        self.human_commits_q()

    def test_tester_的_status_列出未答问题与推荐答案_外加给人类的命令(self):
        sec = self.assertPendingListed(self.status("tester"))
        self.assertIn("answer", sec)
        self.assertIn("--recommended", sec)
        self.assertIn("--on-behalf", sec)

    def test_dev_的_status_也列出(self):
        self.assertPendingListed(self.status("dev"))

    def test_工作项进行中_非回合方也列出(self):
        self.repo.advance_to("impl")
        self.assertPendingListed(self.status("tester"))

    def test_人类答复之后_不再列在待人类回答里(self):
        self.human_answers()
        self.assertNotPending(self.status("tester"))
        self.assertNotPending(self.status("dev"))

    def test_whose_turn_不因未答问题输出_stop_输出不变(self):
        before = self.repo.run("whose-turn", role="tester")
        self.repo.write(QFILE, Q1 + "\n## Q2 — 又一个问题\n\n- 提问方: tester\n- 推荐答案: 不改\n- 理由: 看不出要改\n")
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "docs: 人类又写了一个问题")
        after = self.repo.run("whose-turn", role="tester")
        self.assertEqual((after.code, after.out), (before.code, before.out))
        self.assertNotIn("stop", after.out)


class TestPlanDone(StatusBase):

    def setUp(self):
        super().setUp()
        self.repo.set_plan(DONE_PLAN)
        self.human_commits_q()

    def test_规划全部勾选时_列表在提前收尾之前打出(self):
        for role in ("tester", "dev"):
            out = self.status(role)
            self.assertIn("已全部完成", out, "前提:规划全部勾选,status 提前收尾")
            self.assertPendingListed(out)
            self.assertLess(out.index(PENDING), out.index("已全部完成"), role)

    def test_对照_规划全部勾选时新答复也列(self):
        self.human_answers()
        self.assertIn("A1", self.new_answers(self.status("dev")))


class TestNewAnswers(StatusBase):

    def setUp(self):
        super().setUp()
        self.human_commits_q()

    def test_没交接过时以空集比较_答复出现在提问方的新答复里(self):
        self.human_answers()
        sec = self.new_answers(self.status("dev"))
        self.assertIn("A1", sec)
        self.assertIn(REPLY, sec)

    def test_对照_没有答复时不列新答复(self):
        self.assertNotIn("A1", self.new_answers(self.status("dev")))

    def test_提问方正常交接之后_新答复不再列它(self):
        self.repo.advance_to("impl")
        self.human_answers()
        self.assertIn("A1", self.new_answers(self.status("dev")), "前提:dev 交接之前看得到")
        self.repo.write("src/W1")
        r = self.repo.run("handoff", "实现 W1", role="dev")
        self.assertEqual(r.code, 0, r)
        self.assertNotIn("A1", self.new_answers(self.status("dev")))

    def test_答复在对方上次交接之后_对方也看得到(self):
        self.repo.advance_to("impl")             # tester 的 spec 交接在答复之前
        self.human_answers()
        self.assertIn("A1", self.new_answers(self.status("tester")))

    def test_最近一次交接是讨论回合交接_以那一次为界(self):
        self.understand_open()
        self.discuss_turn("dev", "我的独立理解与交叉检查:同意入口那条。")
        self.human_answers()
        self.assertIn("A1", self.new_answers(self.status("dev")), "前提:dev 上次发言在答复之前")
        self.discuss_turn("tester", "回应:复核过入口那条。")
        self.discuss_turn("dev", "再回应:没有新分歧。")
        self.assertNotIn("A1", self.new_answers(self.status("dev")))

    def test_答复提交本身不算交接_代录的那一方仍看得到(self):
        self.repo.advance_to("impl")
        r = self.repo.run("answer", "Q1", "--recommended", "--on-behalf", "按推荐的来", role="dev")
        self.assertEqual(r.code, 0, r)
        self.assertIn("A1", self.new_answers(self.status("dev")))


class TestReport(StatusBase):

    def report_value(self):
        r = self.repo.run("report", role="tester")
        self.assertEqual(r.code, 0, r)
        for line in r.out.splitlines():
            s = line.strip()
            if s.startswith(REPORT_LABEL):
                return s[len(REPORT_LABEL):].strip().split("  ")[0].strip()
        self.fail("report 里没有「%s」这一行:\n%s" % (REPORT_LABEL, r.out))

    def test_一条未答_为_1_over_0_答复后为_0_over_1(self):
        self.human_commits_q()
        self.assertEqual(self.report_value(), "1 / 0")
        self.human_answers()
        self.assertEqual(self.report_value(), "0 / 1")

    def test_没有问题文件_为_0_over_0(self):
        self.assertEqual(self.report_value(), "0 / 0")
