# -*- coding: utf-8 -*-
"""W98:契约纯追加不作废对方的开工前校验,改成在下一回合读到那几行。

契约「契约纯追加与开工前校验」。
- `verify-setup` 照旧记契约工作区内容的 sha,另把内容写进对象库,以后能按 sha 读回。
- 记录的那一版读得到、现在的契约相对它只有新增行、且新增行里没有 Markdown 标题 → 这个角色的校验照旧作数:
  `claim`、idle 的 `whose-turn`、dev 完成工作项(W50)都不拦;`status` 不打"不作数",改为列出新增的行;
  这个角色成功交接时把记账改成现在这一版。
- 有删改、新增行里有标题、记录的那一版读不到 → 照旧作废。

判据里的 sha 按 `git hash-object docs/CONTRACT.md` 比(`worktree_sha` 取的就是工作区 blob sha)。
"""

import json

from harness import EVIDENCE, PairTestCase, VERIFY_OK, setup_report

CONTRACT = "docs/CONTRACT.md"
PLAN = "docs/PLAN.md"
ADDED = "**补充** 空输入时返回空字符串。"
STALE = "不作数"


class AppendBase(PairTestCase):

    config = {"require_setup_verification": True}

    def setUp(self):
        super().setUp()
        self.repo.write("docs/DECISIONS.md", "# 决策记录\n")
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "人类先放一份决策记录")
        self.verify("tester")
        self.verify("dev")

    def verify(self, role):
        rel = "docs/reviews/setup-verification-%s.md" % role
        old = self.repo.read(rel) if self.repo.exists(rel) else ""
        self.repo.write(rel, (old + "\n## 补记\n\n重读了契约。\n") if old else setup_report("W1", "W2"))
        self.assertAccepted(self.repo.run(*VERIFY_OK, role=role))

    def contract_sha(self):
        return self.repo.git("hash-object", CONTRACT).stdout.decode("utf-8").strip()

    def record(self, role):
        return (self.repo.state().get("setup_verified_contract") or {}).get(role)

    def human_edits_contract(self, text):
        self.repo.set_plan(self.repo.read(PLAN), contract=text)

    def appends_as_tester_in_spec(self, line=ADDED):
        self.assertAccepted(self.repo.run("claim", "W1", role="tester"))
        self.repo.write("tests/W1")
        self.repo.write(CONTRACT, self.repo.read(CONTRACT) + "\n%s\n" % line)
        self.repo.append_decision(item="W1", title="空输入返回空串")
        r = self.repo.run("handoff", "写了 W1 的失败用例", "--doc-reason", "补一句",
                          "--contract-change", "docs/DECISIONS.md", role="tester")
        self.assertAccepted(r)

    def status(self, role):
        r = self.repo.run("status", role=role)
        self.assertEqual(r.code, 0, r)
        return r.out


class TestPureAppendKeepsVerification(AppendBase):

    def test_tester_纯追加之后_dev_的_status_列出那一句_不打不作数(self):
        self.appends_as_tester_in_spec()
        out = self.status("dev")
        self.assertIn(ADDED, out)
        self.assertNotIn(STALE, out)

    def test_dev_交接之后_记账改成新契约(self):
        self.appends_as_tester_in_spec()
        self.assertNotEqual(self.record("dev"), self.contract_sha(), "前提:dev 记的还是旧那一版")
        self.repo.write("src/W1")
        self.assertAccepted(self.repo.run("handoff", "实现 W1", role="dev"))
        self.assertEqual(self.record("dev"), self.contract_sha())

    def test_交接之后_status_不再列那一句(self):
        self.appends_as_tester_in_spec()
        self.repo.write("src/W1")
        self.assertAccepted(self.repo.run("handoff", "实现 W1", role="dev"))
        self.assertNotIn(ADDED, self.status("dev"))

    def test_走完整个工作项_dev_完成不被拒_回到_idle_后认领下一项不被拒(self):
        self.appends_as_tester_in_spec()
        self.repo.write("src/W1")
        self.assertAccepted(self.repo.run("handoff", "实现 W1", role="dev"))
        self.assertAccepted(self.repo.run("handoff", "approve", "查过无硬编码", *EVIDENCE, role="tester"))
        self.assertAccepted(self.repo.run("handoff", "approve", "覆盖够", *EVIDENCE, role="dev"))
        self.assertEqual(self.repo.state()["phase"], "idle")
        self.assertAccepted(self.repo.run("claim", "W2", role="tester"))

    def test_idle_时人类纯追加_两个角色都不必重跑_认领放行(self):
        self.human_edits_contract(self.repo.read(CONTRACT) + "\n%s\n" % ADDED)
        self.assertEqual(self.repo.run("whose-turn", role="tester").out.strip(), "turn tester")
        self.assertAccepted(self.repo.run("claim", "W1", role="tester"))

    def test_插在中间的纯追加也算(self):
        text = self.repo.read(CONTRACT)
        anchor = "tests/W1 存在时 src/W1 必须存在。\n"
        self.assertIn(anchor, text, "前提:模板里有这一句")
        self.human_edits_contract(text.replace(anchor, anchor + "\n%s\n" % ADDED, 1))
        self.assertAccepted(self.repo.run("claim", "W1", role="tester"))


    def test_校验时契约有人类未提交的改动_那一版也读得回(self):
        """记账记的是工作区内容;它可能从没进过提交,所以 verify-setup 要把它写进对象库。"""
        self.repo.write(CONTRACT, self.repo.read(CONTRACT) + "\n**补充** 人类先加了一句,还没提交。\n")
        self.verify("tester")
        self.verify("dev")
        self.repo.write(CONTRACT, self.repo.read(CONTRACT) + "\n%s\n" % ADDED)
        self.assertAccepted(self.repo.run("claim", "W1", role="tester"))


class TestDiscussTurnHandoffRestamps(AppendBase):
    """契约原文:"这个角色成功交接(**任何**会产生交接提交的 `handoff`)" —— 讨论回合的交接也算。"""

    config = {"require_setup_verification": True, "proposal_paths": ["docs/proposals"]}
    PROPOSAL = "docs/proposals/读懂存量.md"

    def test_讨论回合交接也把记账改成新契约(self):
        self.human_edits_contract(self.repo.read(CONTRACT) + "\n%s\n" % ADDED)
        self.repo.write(self.PROPOSAL, "# 读懂存量\n\n## tester\n\n我的独立理解:入口在 src。\n")
        self.assertAccepted(self.repo.run("discuss", "--understand", "--proposal", self.PROPOSAL,
                                          "读懂存量", role="tester"))
        self.assertIn(ADDED, self.status("dev"), "前提:dev 读得到那一句")
        self.repo.write(self.PROPOSAL, self.repo.read(self.PROPOSAL) + "\n## dev\n\n我的理解与交叉检查。\n")
        self.assertAccepted(self.repo.run("handoff", "dev 的理解与交叉检查", role="dev"))
        self.assertEqual(self.record("dev"), self.contract_sha())
        self.assertNotIn(ADDED, self.status("dev"))

class TestStillStale(AppendBase):

    def test_追加里有新小节标题_认领被拒(self):
        self.human_edits_contract(self.repo.read(CONTRACT) + "\n## 新小节\n\n%s\n" % ADDED)
        self.assertRefused(self.repo.run("claim", "W1", role="tester"), "verify-setup")

    def test_追加里有缩进的三级标题_也算标题(self):
        self.human_edits_contract(self.repo.read(CONTRACT) + "\n  ### 细则\n\n%s\n" % ADDED)
        self.assertRefused(self.repo.run("claim", "W1", role="tester"), "verify-setup")

    def test_改掉一行_照旧不作数(self):
        text = self.repo.read(CONTRACT)
        old = "tests/W1 存在时 src/W1 必须存在。"
        self.assertIn(old, text, "前提:模板里有这一句")
        self.human_edits_contract(text.replace(old, "tests/W1 存在时 src/W1 可以不存在。"))
        self.assertRefused(self.repo.run("claim", "W1", role="tester"), "verify-setup")
        self.assertIn(STALE, self.status("tester"))

    def test_记录的那一版读不到_照旧不作数(self):
        self.human_edits_contract(self.repo.read(CONTRACT) + "\n%s\n" % ADDED)
        st = self.repo.state()
        st["setup_verified_contract"] = {r: "0" * 40 for r in ("tester", "dev")}
        self.repo.write(".pair/state.json", json.dumps(st, indent=2))
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "人类改了状态里的记账")
        self.assertRefused(self.repo.run("claim", "W1", role="tester"), "verify-setup")
