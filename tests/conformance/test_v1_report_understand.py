# -*- coding: utf-8 -*-
"""W91:`report` 把 understand 单列;有 understand 或人类批准过提案时不打"从未讨论"。

契约「report 单列 understand」。

- 新行标签 `understand`,值 = 区间内进入 understand 的次数(主题 `understand:`、正文以 `understand=open ` 开头);讨论回合与 `resume` 不算。
- "? 从未讨论"只在讨论、understand、人类批准的提案三者都为 0 时打;"偏高"照旧只看讨论;`--contract-change` 不算讨论。

"讨论 / 认领"的判定要认领数 ≥ 5(`MIN_SAMPLE`)才下结论。认领数用人类提交的空提交凑
(`report` 只读提交主题与正文,同 `test_v1_report_anchored.py` 的写法);understand 走真实的 open → 讨论回合 → resume。
"""

import re

from harness import PairTestCase

PROPOSAL = "docs/proposals/读懂存量.md"
ROW_RE = re.compile(r"^\s*(understand|讨论 / 认领|讨论|人类批准的提案|--contract-change)\s{2,}(.*?)(?:\s{2,}(\S.*))?$")
NEVER = "从未讨论"


class ReportUnderstandBase(PairTestCase):

    config = {"proposal_paths": ["docs/proposals"]}

    def human_commit(self, subject, body="人类搭场景"):
        self.repo.git("commit", "-q", "--allow-empty", "-m", subject, "-m", body)

    def fake_claims(self, n=5):
        for i in range(n):
            self.human_commit("chore(pair): 认领工作项 X%d [feature]" % i)

    def say(self, role, text):
        old = self.repo.read(PROPOSAL) if self.repo.exists(PROPOSAL) else "# 读懂存量\n"
        self.repo.write(PROPOSAL, old + "\n## %s\n\n%s\n" % (role, text))

    def understand_open(self):
        self.say("tester", "我的独立理解:入口在 src,空输入返回空串。")
        self.assertAccepted(self.repo.run("discuss", "--understand", "--proposal", PROPOSAL,
                                          "读懂存量代码", role="tester"))

    def understand_reply(self):
        self.say("dev", "我的独立理解与交叉检查:同意入口那条。")
        self.assertAccepted(self.repo.run("handoff", "dev 的理解与交叉检查", role="dev"))

    def understand_resume(self):
        self.say("tester", "交叉检查:复核过,成立。")
        self.assertAccepted(self.repo.run("resume", "读懂了", "--no-draft", "只读懂,不立项", role="tester"))

    def rows(self):
        r = self.repo.run("report", role="tester")
        self.assertEqual(r.code, 0, r)
        found = {}
        for line in r.out.splitlines():
            m = ROW_RE.match(line)
            if m:
                found[m.group(1)] = (m.group(2).strip(), (m.group(3) or "").strip())
        return found

    def row(self, found, label):
        self.assertIn(label, found, "report 里没有「%s」这一行:%s" % (label, found))
        return found[label]


class TestUnderstandRow(ReportUnderstandBase):

    def test_只开过一次_understand_并_resume_讨论为_0_有_understand_行值为_1_且不打从未讨论(self):
        self.fake_claims()
        self.understand_open()
        self.understand_reply()
        self.understand_resume()
        found = self.rows()
        self.assertEqual(self.row(found, "讨论")[0], "0", "前提")
        self.assertEqual(self.row(found, "understand")[0], "1")
        verdict = self.row(found, "讨论 / 认领")[1]
        self.assertNotIn(NEVER, verdict)
        self.assertNotIn("偏高", verdict, "偏高只看讨论")

    def test_讨论回合交接与_resume_都不让_understand_计数增加(self):
        self.understand_open()
        self.assertEqual(self.row(self.rows(), "understand")[0], "1")
        self.understand_reply()
        self.assertEqual(self.row(self.rows(), "understand")[0], "1")
        self.understand_resume()
        self.assertEqual(self.row(self.rows(), "understand")[0], "1")

    def test_没开过_understand_时这一行是_0(self):
        self.assertEqual(self.row(self.rows(), "understand")[0], "0")


class TestNeverDiscussedMark(ReportUnderstandBase):

    def test_对照_讨论_understand_批准都为_0_照旧打从未讨论(self):
        self.fake_claims()
        found = self.rows()
        self.assertIn(NEVER, self.row(found, "讨论 / 认领")[1])

    def test_只有一次人类批准的提案_不打从未讨论(self):
        self.fake_claims()
        self.human_commit("chore(pair): 人类批准提案 %s" % PROPOSAL, "签字: tester、dev(sha256:0123456789abcdef)")
        found = self.rows()
        self.assertEqual(self.row(found, "人类批准的提案")[0], "1", "前提")
        self.assertEqual(self.row(found, "understand")[0], "0")
        self.assertNotIn(NEVER, self.row(found, "讨论 / 认领")[1])

    def test_只有契约补充时_照旧打从未讨论(self):
        self.fake_claims()
        self.human_commit("feat: 带契约补充的交接", "role=tester phase=spec -> impl item=X0\n契约变更(已声明): docs/reviews/contract-change-X0.md")
        # 这一行按完成项算比例,没有完成项时显示 —,所以不拿它当前提;变异"问号也看契约补充"由下一行抓。
        self.assertIn(NEVER, self.row(self.rows(), "讨论 / 认领")[1])
