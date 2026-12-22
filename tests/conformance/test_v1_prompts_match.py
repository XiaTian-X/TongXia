# -*- coding: utf-8 -*-
"""W118:文档与提示语对上协议的实际行为。

契约「文档与提示语对上实际」。第六十五轮外部运行:改规范性文档必须带 `--doc-reason`,必读文档与任务说明都没提,两方各被拒一次;
随 skill 分发的文档链接指到 skill 之外,装进别的项目就是死的;第一次来的角色看到「你上次的开工前校验已经不作数了」;
还不能认领时同一屏叫人「挑一个认领」;`answer --help` 只写一个 `Q<n>`。

任务说明一律只看「轮到你了。本阶段任务:」之后那一段(W119:在整份输出里找字会被别的段落顺带满足)。
"""

import re
import unittest
from pathlib import Path

from harness import SKILL_SRC, VERIFY_OK, BareRepo, PairTestCase, reworded_contract, setup_report

SKILL = Path(SKILL_SRC)
FLAG = "--doc-reason"
MARK = ">>> 轮到你了。本阶段任务:"
COVER_PLAN = "# 规划\n\n## 工作项\n\n- [ ] **C1** [cover] — 补测试\n  - 对应契约:`docs/CONTRACT.md` → W1\n"
REFACTOR_PLAN = ("# 规划\n\n## 工作项\n\n- [ ] **R1** [refactor] — 改名\n  - 对应契约:`docs/CONTRACT.md` → W1\n"
                 "  - 保护测试: tests\n")
CLAIM_BRIEF = ("\n\n  当前没有进行中的工作项。从 docs/PLAN.md 挑一个认领:\n\n    python3 %s claim <ID>\n\n"
               "  认领后会根据工作项类型进入对应的起始阶段。\n\n")


class TestDocs(unittest.TestCase):

    def test_必读文档写明带_doc_reason_以及哪些文档算(self):
        """范围照代码的定义:所有 `.md`,减去笔记、决策记录、评审记录、提案。"""
        for rel in ("SKILL.md", "references/rules.md"):
            with self.subTest(rel=rel):
                text = (SKILL / rel).read_text(encoding="utf-8")
                near = [text[max(0, m.start() - 400):m.end() + 400] for m in re.finditer(re.escape(FLAG), text)]
                self.assertTrue(near, "没提 " + FLAG)
                self.assertTrue([w for w in near if all(k in w for k in
                                 ("规范性文档", ".md", "笔记", "决策", "评审", "提案", "交接"))],
                                "提到了 %s,旁边没说清哪些文档算、哪些不算" % FLAG)
                self.assertRegex(text, r'--doc-reason "[^"]+"', "要给出能照抄的写法")

    def test_随_skill_分发的文档_相对链接都落在_skill_目录里且存在(self):
        docs = sorted(SKILL.rglob("*.md"))
        self.assertGreater(len(docs), 3)
        bad, seen = [], 0
        for doc in docs:
            for target in re.findall(r"\]\(([^)\s]+)", doc.read_text(encoding="utf-8")):
                if re.match(r"[a-z][a-z0-9+.-]*:", target) or target.startswith("#"):
                    continue
                seen += 1
                real = (doc.parent / target.split("#", 1)[0]).resolve()
                if SKILL.resolve() not in real.parents or not real.exists():
                    bad.append("%s -> %s" % (doc.relative_to(SKILL), target))
        self.assertGreater(seen, 5, "一条链接都没认出来,下面那句就是恒真的")
        self.assertEqual(bad, [])

    def test_answer_help_写明按推荐答案可以一次答多条(self):
        repo = BareRepo({"a.txt": "x"})
        self.addCleanup(repo.cleanup)
        r = repo.run("answer", "--help", role="human")
        self.assertEqual(r.code, 0, r)
        text = "".join(r.out.split())               # argparse 会在任意位置折行
        self.assertRegex(text, "(一次|同时|一条命令).{0,20}[多几][条个]|[多几][条个].{0,20}(一次|同时|一条命令)")
        self.assertIn("推荐", text)


class BriefBase(PairTestCase):

    def status(self, role):
        r = self.repo.run("status", role=role)
        self.assertEqual(r.code, 0, r)
        return r.out

    def brief(self, role):
        head, mark, rest = self.status(role).partition(MARK)
        self.assertTrue(mark, head)
        return rest.partition("=" * 52)[0]


class TestBriefReminder(BriefBase):
    """`spec` 与 `impl` 的任务说明各有一句提醒。"""

    def assertReminds(self, role):
        brief = self.brief(role)
        self.assertIn(FLAG, brief)
        self.assertIn("规范性文档", brief)

    def test_feature_的_spec(self):
        self.repo.advance_to("spec")
        self.assertReminds("tester")

    def test_feature_的_impl(self):
        self.repo.advance_to("impl")
        self.assertReminds("dev")

    def test_cover_的_spec(self):
        self.repo.set_plan(COVER_PLAN)
        self.assertAccepted(self.repo.run("claim", "C1", role="tester"))
        self.assertReminds("tester")

    def test_refactor_的_impl_与异议之后的_spec(self):
        """refactor 的 spec 用另一份任务说明(W84),别漏了它。"""
        self.repo.write("tests/W1")
        self.repo.write("src/W1")
        self.repo.set_plan(REFACTOR_PLAN)
        self.assertAccepted(self.repo.run("claim", "R1", role="tester"))
        self.assertReminds("dev")
        self.repo.write_archaeology("R1")
        self.repo.write_dispute("R1")
        self.assertAccepted(self.repo.run("handoff", "changes", "保护测试引用旧名,见 docs/CONTRACT.md:3", role="dev"))
        self.assertReminds("tester")


class VerifyBase(BriefBase):

    config = {"require_setup_verification": True}

    def verify(self, role, addendum=""):
        rel = "docs/reviews/setup-verification-%s.md" % role
        text = self.repo.read(rel) if self.repo.exists(rel) else setup_report("W1", "W2")
        self.repo.write(rel, text + addendum)
        self.assertAccepted(self.repo.run(*VERIFY_OK, role=role))

    def change_contract(self):
        self.repo.set_plan(self.repo.read("docs/PLAN.md"),
                           contract=reworded_contract(self.repo.read("docs/CONTRACT.md")))


class TestNeverVersusExpired(VerifyBase):

    def assertNever(self, out):
        self.assertIn("还没有做过开工前校验", out)
        self.assertNotIn("已经不作数", out)
        self.assertNotRegex(out, "上次的?开工前校验")

    def assertExpired(self, out):
        self.assertIn("你上次的开工前校验已经不作数了", out)
        self.assertNotIn("还没有做过开工前校验", out)

    def test_dev_从没校验过_tester_校验过了(self):
        self.verify("tester")
        self.assertNever(self.status("dev"))

    def test_tester_从没校验过_dev_校验过了(self):
        self.verify("dev")
        self.assertNever(self.status("tester"))

    def test_校验过_之后契约变了_照旧说上次的不作数(self):
        self.verify("tester")
        self.verify("dev")
        self.change_contract()
        self.assertExpired(self.status("tester"))
        self.assertExpired(self.status("dev"))

    def test_作数时两句都没有(self):
        self.verify("tester")
        self.verify("dev")
        for role in ("tester", "dev"):
            out = self.status(role)
            self.assertNotIn("不作数", out)
            self.assertNotIn("还没有做过开工前校验", out)


class TestIdleBrief(VerifyBase):

    def test_整个仓库还没校验过_先说跑_verify_setup(self):
        brief = self.brief("tester")
        self.assertIn("verify-setup --drafter", brief)
        self.assertNotIn("挑一个认领", brief.split("verify-setup", 1)[0], "先说校验,再说认领")
        self.assertNotIn("claim", brief.split("verify-setup", 1)[0])

    def test_两方都校验过_照旧叫人认领(self):
        self.verify("tester")
        self.verify("dev")
        brief = self.brief("tester")
        self.assertIn("挑一个认领", brief)
        self.assertNotIn("verify-setup", brief)


class TestIdleBriefWithoutGate(BriefBase):
    """没开这道闸时,空闲阶段的说明一字不差。"""

    def test_照旧(self):
        brief = self.brief("tester")
        self.assertEqual(re.sub(r"python3 \S+ claim", "python3 X claim", brief), CLAIM_BRIEF % "X")


if __name__ == "__main__":
    unittest.main()
