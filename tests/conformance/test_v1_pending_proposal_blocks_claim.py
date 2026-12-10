# -*- coding: utf-8 -*-
"""W90:签完未批准的提案改到某项的契约小节时,拦认领这一项。

契约「未批准的提案拦认领」。判定:两个角色都签了最后一个 diff 块、没有这个块的批准行;
块里契约文件的改动应用到当前契约后,某项 `对应契约` 指向的小节(连同子小节)全文变了(包括被删掉)→ 拒绝认领这一项。

提议改动用真的 `git diff` 造(同 `test_v1_ratify.py`):把契约改成新内容、取 diff、再还原。
多数场景的提案由人类直接提交(签字行照 `sign` 的格式写),只测认领检查本身;
"人类 ratify 之后放行"走一遍真实的 sign → ratify,因为 `ratify` 会核对签字是不是本人的回合提交的。
"""

import hashlib

from harness import CONTRACT_TEMPLATE, EVIDENCE, PLAN_TEMPLATE, PairTestCase

PROPOSAL = "docs/proposals/改契约.md"
HUMAN = {"PAIR_ROLE": "human"}
W1_RULE = "**行为** tests/W1 存在时 src/W1 必须存在。"
W2_RULE = "**行为** tests/W2 存在时 src/W2 必须存在。"

SUB_CONTRACT = CONTRACT_TEMPLATE.replace(
    W1_RULE + "\n", W1_RULE + "\n\n### 边界\n\n空输入返回空串。\n")

COVER_PLAN = PLAN_TEMPLATE + """- [ ] **C1** [cover] — 给存量解析器补特征测试
  - 验收标准:空输入返回空字符串
  - 对应契约:`docs/CONTRACT.md` → 解析器的现状
"""
COVER_CONTRACT = CONTRACT_TEMPLATE + """
## 解析器的现状

- 依据: 人类定稿

**行为** 空输入返回空字符串。
"""


def digest(block):
    return hashlib.sha256(block.encode("utf-8")).hexdigest()[:16]


class PendingBase(PairTestCase):

    config = {"proposal_paths": ["docs/proposals"]}

    # --- 造提议改动 -------------------------------------------------------
    def block_for(self, new_contract):
        """契约从当前文本改成 new_contract 的 diff 原文。"""
        rel = "docs/CONTRACT.md"
        old = self.repo.read(rel)
        self.repo.write(rel, new_contract)
        d = self.repo.git("diff", "--", rel).stdout.decode("utf-8")
        self.repo.write(rel, old)
        return d

    def contract(self):
        return self.repo.read("docs/CONTRACT.md")

    def proposal(self, block, signers=("tester", "dev"), approved=False, later_block=None):
        text = "# 改契约\n\n讨论定下:契约这样改。\n\n```diff\n%s```\n" % block
        for role in signers:
            text += "签字: %s sha256:%s\n" % (role, digest(block))
        if approved:
            text += "批准: 人类 sha256:%s\n" % digest(block)
        if later_block is not None:
            text += "\n修订:\n\n```diff\n%s```\n" % later_block
        return text

    def commit_proposal(self, text):
        """以人类身份提交提案(测试搭场景,不走 sign)。"""
        self.repo.write(PROPOSAL, text)
        self.repo.git("add", "-A")
        self.repo.git("commit", "-q", "-m", "docs: 提案")

    def snapshot(self):
        return self.repo.commit_count(), self.repo.read(".pair/state.json")

    def claim(self, item="W1"):
        return self.repo.run("claim", item, role="tester")

    def assertClaimRefused(self, item, *needles):
        before = self.snapshot()
        r = self.claim(item)
        self.assertRefused(r, "拒绝认领 —— ", *needles)
        self.assertEqual(self.snapshot(), before, "被拒之后提交数与状态文件都不该变")
        return r


class TestRefused(PendingBase):

    def test_双方签了改_W1_小节的块_未批准_认领_W1_被拒_文案点名提案小节与两条出口(self):
        block = self.block_for(self.contract().replace(W1_RULE, "**行为** tests/W1 存在时 src/W1 必须存在且非空。"))
        self.commit_proposal(self.proposal(block))
        r = self.assertClaimRefused("W1", PROPOSAL, "W1", "ratify", "追加")
        self.assertNotIn("已认领", r.text)

    def test_块删掉了_W1_小节_认领_W1_被拒(self):
        old = self.contract()
        start, end = old.index("## W1"), old.index("## W2")
        block = self.block_for(old[:start] + old[end:])
        self.commit_proposal(self.proposal(block))
        self.assertClaimRefused("W1", PROPOSAL)

    def test_块改了_W1_下的三级子小节_认领_W1_被拒(self):
        self.repo.set_plan(PLAN_TEMPLATE, contract=SUB_CONTRACT)
        block = self.block_for(self.contract().replace("空输入返回空串。", "空输入返回 None。"))
        self.commit_proposal(self.proposal(block))
        self.assertClaimRefused("W1", PROPOSAL)

    def test_认领_cover_项_其对应契约小节被改_被拒(self):
        self.repo.set_plan(COVER_PLAN, contract=COVER_CONTRACT)
        block = self.block_for(self.contract().replace("**行为** 空输入返回空字符串。", "**行为** 空输入返回 None。"))
        self.commit_proposal(self.proposal(block))
        self.assertClaimRefused("C1", PROPOSAL, "解析器的现状")


class TestAllowed(PendingBase):

    def test_同一提案改的是_W2_小节_认领_W1_放行(self):
        block = self.block_for(self.contract().replace(W2_RULE, "**行为** tests/W2 存在时 src/W2 必须存在且非空。"))
        self.commit_proposal(self.proposal(block))
        self.assertAccepted(self.claim("W1"))

    def test_只有_tester_签了_放行(self):
        block = self.block_for(self.contract().replace(W1_RULE, "**行为** 改了。"))
        self.commit_proposal(self.proposal(block, signers=("tester",)))
        self.assertAccepted(self.claim("W1"))

    def test_签完后追加了新的_diff_块_放行(self):
        block = self.block_for(self.contract().replace(W1_RULE, "**行为** 改了。"))
        later = self.block_for(self.contract().replace(W1_RULE, "**行为** 又改了一版。"))
        self.commit_proposal(self.proposal(block, later_block=later))
        self.assertAccepted(self.claim("W1"))

    def test_块只在_W1_小节之后新增一个二级小节_认领_W1_放行(self):
        old = self.contract()
        new = old.replace("## W2", "## W1b\n\n- 依据: 人类定稿\n\n**行为** 新增的一节。\n\n## W2")
        self.assertIn(old[old.index("## W1"):old.index("## W2")], new, "前提:W1 小节原文一字不变")
        self.commit_proposal(self.proposal(self.block_for(new)))
        self.assertAccepted(self.claim("W1"))

    def test_块应用不上当前契约_放行(self):
        stale_base = self.contract().replace(W1_RULE, "**行为** 早就不存在的旧文本。")
        old = self.contract()
        self.repo.write("docs/CONTRACT.md", stale_base)
        self.repo.git("add", "docs/CONTRACT.md")
        self.repo.write("docs/CONTRACT.md", stale_base.replace("早就不存在的旧文本", "基于旧文本的改动"))
        block = self.repo.git("diff", "--", "docs/CONTRACT.md").stdout.decode("utf-8")
        self.repo.git("reset", "-q", "--", "docs/CONTRACT.md")
        self.repo.write("docs/CONTRACT.md", old)
        self.assertIn("早就不存在的旧文本", block, "前提:块的上下文是旧文本")
        self.assertNotIn("早就不存在的旧文本", self.contract())
        self.commit_proposal(self.proposal(block))
        self.assertAccepted(self.claim("W1"))

    def test_已有这个块的批准行_放行(self):
        block = self.block_for(self.contract().replace(W1_RULE, "**行为** 改了。"))
        self.commit_proposal(self.proposal(block, approved=True))
        self.assertAccepted(self.claim("W1"))


class TestRatifyReleases(PendingBase):
    """真实流程:W1 进行中双方各在自己的回合签一个改 W2 小节的块;W1 完成后认领 W2 被拒;人类 ratify 后放行。"""

    def test_人类_ratify_之后_认领放行(self):
        block = self.block_for(self.contract().replace(W2_RULE, "**行为** tests/W2 存在时 src/W2 必须存在且非空。"))
        self.assertAccepted(self.claim("W1"))
        self.repo.write(PROPOSAL, "# 改契约\n\n讨论定下:W2 的契约这样改。\n\n```diff\n%s```\n" % block)
        self.assertAccepted(self.repo.run("sign", PROPOSAL, role="tester"))
        self.repo.write("tests/W1")
        self.assertAccepted(self.repo.run("handoff", "写了 W1 的失败用例", role="tester"))
        self.assertAccepted(self.repo.run("sign", PROPOSAL, role="dev"))
        self.repo.write("src/W1")
        self.assertAccepted(self.repo.run("handoff", "实现 W1", role="dev"))
        self.assertAccepted(self.repo.run("handoff", "approve", "查过无硬编码", *EVIDENCE, role="tester"))
        self.assertAccepted(self.repo.run("handoff", "approve", "覆盖够", *EVIDENCE, role="dev"))
        self.assertEqual(self.repo.state()["phase"], "idle", "前提")

        self.assertClaimRefused("W2", PROPOSAL, "W2")
        self.assertAccepted(self.repo.run("ratify", PROPOSAL, role=None, env=HUMAN))
        self.assertAccepted(self.claim("W2"))


class TestWhoseTurn(PendingBase):

    def test_W1_W2_都被拦时_whose_turn_是_stop_并点名两项(self):
        new = self.contract().replace(W1_RULE, "**行为** 改了 W1。").replace(W2_RULE, "**行为** 改了 W2。")
        self.commit_proposal(self.proposal(self.block_for(new)))
        r = self.repo.run("whose-turn", role="tester")
        self.assertEqual(r.code, 0, r)
        line = r.out.strip()
        self.assertTrue(line.startswith("stop "), line)
        self.assertIn("W1", line)
        self.assertIn("W2", line)

    def test_对照_只拦一项时_whose_turn_仍是_turn_tester(self):
        block = self.block_for(self.contract().replace(W1_RULE, "**行为** 改了 W1。"))
        self.commit_proposal(self.proposal(block))
        self.assertEqual(self.repo.run("whose-turn", role="tester").out.strip(), "turn tester")
