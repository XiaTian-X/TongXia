#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""变异检查:逐个拆掉 pair.py 里的防护,确认对应一致性测试会失败。

一个恒真的测试集比没有测试更危险 —— 它会让人以为强制力还在,
而实际上执行层可能已经什么都不拦了。

    python3 tests/conformance/mutation_check.py            # 并行 + 走缓存
    python3 tests/conformance/mutation_check.py --full     # 每个变异都跑全量
    python3 tests/conformance/mutation_check.py --only 死锁 # 只跑名字含"死锁"的

每次改动 pair.py 的强制逻辑后都应该跑一遍。新增防护时,
在 MUTATIONS 里补上对应的变异点。

## 为什么不用每次都跑全套

一个变异只要**有任何一个测试**抓到它就算过关。所以第一次跑全量之后,
把"谁抓到了它"记进 mutation-cache.json,之后先只跑那几个 —— 抓到就直接过。

这不会放松判定:子集没抓到时会**回退跑全量**再下结论。缓存只影响快慢,
不影响结论,而且缓存失效(测试改名、防护挪位)会自动走回退路径重建。

快路径成立的前提是**基线全绿**,所以缓存里还存着一份基线指纹;`--no-baseline`
只在指纹对得上时才敢用快路径,否则自动退回全量。

指纹闸只闸得住快路径。回退路径同样靠"未变异状态是绿的"才能把 rc≠0 归因到
变异上,所以 `--no-baseline` 会先在**未变异的隔离副本**里预检一遍全量套件:
副本环境本身就红的,拒绝做变异检查 —— 否则每一个变异都会被误判成"抓到"。
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PAIR_REL = ".agents/skills/pair-protocol/scripts/pair.py"

MUTATIONS = [
    ("拆掉状态篡改检测",
     "    return any(p == STATE_REL for _, p in changed_entries(root))",
     "    return False"),

    ("拆掉回合归属检查",
     '    if me != owner:\n        die("现在是 %s 的 %s 回合',
     '    if False:\n        die("现在是 %s 的 %s 回合'),

    ("拆掉评审只读",
     '    if phase in REVIEW_PHASES or phase == "idle":\n        return shared',
     "    if False:\n        return shared"),

    ("拆掉写权限边界",
     "    if violations:\n        lines =",
     "    if False:\n        lines ="),

    ("拆掉测试删除防护",
     "    if deleted and not args.allow_deletion:",
     "    if False:"),

    ("拆掉 spec 阶段红绿检查",
     '    if expect == "RED" and green:',
     "    if False:"),

    ("拆掉 impl 阶段红绿检查",
     '    if expect == "GREEN" and not green:',
     "    if False:"),

    ("拆掉评审理由强制",
     '        if not message:\n            die("裁决必须附理由。禁止空手通过。")',
     "        if False:\n            pass"),

    ("拆掉死锁闸",
     "        if changes_n >= DEADLOCK_LIMIT:",
     "        if False:"),

    ("拆掉 PLAN 全完成的终止检查",
     "    if plan_all_done(root, cfg):\n        die(",
     "    if False:\n        die("),

    # --- v1 新增防护 ---------------------------------------------------
    ("拆掉 cover 新增测试检查",
     '    if phase in flow["require_new_tests"]:',
     "    if False:"),

    ("拆掉 verify-setup 门禁",
     '    if cfg["require_setup_verification"] and not state["setup_verified"]:\n        die("尚未通过开工前校验',
     '    if False:\n        die("尚未通过开工前校验'),

    ("拆掉角色重叠检测",
     '    if both:\n        bad("以下文件同时属于两个角色',
     '    if False:\n        bad("以下文件同时属于两个角色'),

    ("拆掉 init 基线检查",
     "    if not run_tests(root, probe_cfg):",
     "    if False:"),

    ("拆掉 verify-setup 基线检查",
     "    elif not run_tests(root, cfg):",
     "    elif False:"),

    ("拆掉 glob 负模式",
     '        if pat.startswith("!"):\n            if path_matches(path, pat[1:]):',
     '        if pat.startswith("!"):\n            if False:'),

    ("拆掉 idle 阶段交接拦截",
     '    if phase == "idle":\n        die("还没有认领工作项',
     '    if False:\n        die("还没有认领工作项'),

    ("拆掉 ignore_paths",
     '        if path in PROTOCOL_LOGS or matches_any(path, cfg["ignore_paths"]):',
     "        if path in PROTOCOL_LOGS:"),

    ("拆掉协议日志的边界豁免",
     "        if path in PROTOCOL_LOGS or matches_any",
     "        if False or matches_any"),

    ("拆掉异议后必须改测试",
     '    if state.get("after_rebound") and phase == "spec" and verdict is None:',
     "    if False:"),

    ("拆掉契约小节重名检测",
     "        if name in out:\n            dupes.add(name)",
     "        if False:\n            dupes.add(name)"),

    ("拆掉 frontmatter 保位",
     "    c_fm, c_body = _split_frontmatter(content)",
     "    c_fm, c_body = \"\", content"),

    ("拆掉契约覆盖度检查",
     '                bad("工作项 \'%s\' 没有指向契约。在它下面加一行:\\n"',
     '                pass  # bad("工作项 \'%s\' 没有指向契约。在它下面加一行:\\n"'),

    # --- 评审反馈轮新增的防护 -------------------------------------------
    ("拆掉异议必须写下来",
     "        if not written:",
     "        if False:"),

    ("拆掉异议的红绿豁免",
     "    if is_dispute or (after_rebound and expect == \"RED\"):",
     "    if False:"),

    ("拆掉打回后 spec 回合的 RED 豁免",
     '    after_rebound = state.get("after_rebound") and phase == "spec"',
     "    after_rebound = False"),

    ("把 RED 豁免放宽成整个红绿豁免",
     '    if is_dispute or (after_rebound and expect == "RED"):\n        expect = None',
     "    if is_dispute or after_rebound:\n        expect = None"),

    ("只认 impl 阶段的异议,漏掉评审打回",
     '    state["after_rebound"] = (verdict == "changes")',
     '    state["after_rebound"] = bool(is_dispute)'),

    ("拆掉契约审查门禁",
     "    if len(text) < MIN_SETUP_REPORT_CHARS:",
     "    if False:"),

    ("拆掉 sync push 失败上报",
     '    push_failed = cfg.get("sync") and git("push", cwd=root, check=False) is None',
     '    push_failed = bool(cfg.get("sync")) and False'),

    ("拆掉 sync pull 失败上报",
     '        if git("pull", "--rebase", cwd=root, check=False) is None:',
     "        if False:"),

    # --- 记忆层 ---------------------------------------------------------
    ("拆掉决策追加式校验",
     "    if old and not _read(root / dfile).startswith(old):",
     "    if False:"),

    ("拆掉决策字段校验",
     "    for name in DECISION_FIELDS:\n        if not fields.get(name):",
     "    for name in ():\n        if not fields.get(name):"),

    ("拆掉决策长度上限",
     "    if size > MAX_DECISION_CHARS:",
     "    if False:"),

    ("拆掉解析不出条目的检查",
     "    if added and not fresh:",
     "    if False:"),

    ("拆掉 refactor 考古强制",
     '    if state["item_type"] == "refactor" and phase == "impl" and verdict is None:',
     "    if False:"),

    ("拆掉 cover 特征测试记录强制",
     '    if state["item_type"] == "cover" and phase == "spec" and verdict is None:',
     "    if False:"),

    ("拆掉 claim 时的契约小节存在性检查",
     "            if anchor_name not in sections:",
     "            if False:"),

    ("拆掉契约依据的可断言检查",
     "            if not ok:\n                return (\"拒绝认领 —— 契约小节「%s」的依据",
     "            if False:\n                return (\"拒绝认领 —— 契约小节「%s」的依据"),

    ("拆掉契约依据必填",
     '                bad("契约小节 \'%s\' 没写 `依据`。在小节里加一行:\\n"',
     '                pass  # bad("契约小节 \'%s\' 没写 `依据`。在小节里加一行:\\n"'),

    ("拆掉 refactor 保护测试强制",
     "        refs = PROTECT_REF_RE.findall(block)\n        if not refs:\n            return (",
     "        refs = PROTECT_REF_RE.findall(block)\n        if False:\n            return ("),

    ("拆掉 scope 边界",
     '        if cfg["scope"] and not matches_any(path, exempt_from_scope) \\',
     '        if False and not matches_any(path, exempt_from_scope) \\'),

    ("拆掉入口文件合并",
     '        how = merge_entry(root, rel, content)',
     '        how = None if (root / rel).exists() else merge_entry(root, rel, content)'),

    ("拆掉全量套件上报",
     "    return 2 if full_failed else 0",
     "    return 0"),

    ("拆掉第二次打回强制",
     '    if verdict == "changes" and state["changes_count"] + 1 == 2 and not mine:',
     "    if False:"),

    # W13 起这两处不再看"本回合新追加的"(`mine`),改看"决策记录里存在 id 等于
    # 本工作项的条目"(`settled`)。锚点在 W13 的 spec 回合就改成了新字面 ——
    # dev 的 impl 回合改不了本文件,而 impl 结束必须 GREEN(契约「三节共同」)。
    ("拆掉契约变更强制",
     '        if (state.get("contract_sha") and cur_sha\n'
     '                and cur_sha != state["contract_sha"] and not settled):',
     "        if False:"),

    ("拆掉完成时的晋升 gate",
     "        if len(note) >= MIN_NOTE_PROMOTE_CHARS and not settled and not args.no_decision:",
     "        if False:"),

    # 锚在这一行而不是 `mem = ...` 整句:契约要求简报与终端**同一次取值**,
    # 所以这次取值被提到了 write_brief 之前、写成三元式。拆掉它,记忆召回
    # 对终端和简报**同时**失效 —— 抓手比原来还多。
    # 拿掉它,PLAN 全部完成那一次简报里有记忆段落、终端里没有 —— 同时违反
    # 契约的「逐字一致」与「同一次取值」。W2 的 review-test 打回换来的用例守它。
    ("拆掉简报的提前收尾守卫",
     '    mem = ("" if all_done or me != owner',
     '    mem = ("" if me != owner'),

    ("拆掉 status 记忆召回",
     "           else memory_brief(root, cfg, state, phase))",
     '           else "")'),

    ("拆掉 inbox 散文内容",
     "    for rel in changed:\n        text = _read(root / rel).strip()",
     "    for rel in []:\n        text = _read(root / rel).strip()"),

    ("拆掉记忆层与共享路径的隔离",
     '                   if "D" not in xy and matches_any(p, cfg["shared_paths"])]',
     '                   if "D" not in xy and matches_any(p, writable_paths(cfg, phase))]'),

    ("拆掉记忆层落在角色路径下的检查",
     '            for r in ROLES:\n                if matches_any(target, cfg["roles"][r]):',
     '            for r in ():\n                if matches_any(target, cfg["roles"][r]):'),

    ("拆掉记忆层落在冻结路径下的检查",
     '            if hit:\n                bad("%s(%s)落在冻结路径 %s 之下',
     '            if False:\n                bad("%s(%s)落在冻结路径 %s 之下'),

    ("拆掉记忆层落在共享路径下的检查",
     '        if matches_any(cfg["notes_dir"], cfg["shared_paths"]) or \\',
     '        if False and matches_any(cfg["notes_dir"], cfg["shared_paths"]) or \\'),

    # --- 评审证据 -------------------------------------------------------
    ("拆掉 approve 检查清单强制",
     "        if missing:\n            return (\"拒绝交接 —— approve 必须交出检查清单",
     "        if False:\n            return (\"拒绝交接 —— approve 必须交出检查清单"),

    ("拆掉 changes 位置引用强制",
     "    if not refs:\n        return (\"拒绝交接 —— 打回必须具体到位置",
     "    if False:\n        return (\"拒绝交接 —— 打回必须具体到位置"),

    ("拆掉引用路径真实性检查",
     "    if not real:\n        return (\"拒绝交接 —— 你引用的位置指向不存在的文件",
     "    if False:\n        return (\"拒绝交接 —— 你引用的位置指向不存在的文件"),

    ("拆掉评审证据门禁本身",
     "    refusal = check_review_evidence(root, cfg, phase, verdict, entries, message, args)",
     "    refusal = None"),

    # W12 要改写 `to_add = [STATE_REL, SETUP_REPORT_REL] + [` 那一行(报告路径
    # 按角色取),原锚点一改就失配 —— 而 dev 的 impl 回合改不了本文件,impl
    # 结束又必须 GREEN。改锚在下一行:它才是这条防护真正生效的地方(add 的
    # 范围),W12 不需要动它。名字不变,抓手仍是
    # test_不把工作区里的代码一并提交进基线。
    ("拆掉 verify-setup 的提交范围",
     '    git("add", "--", *sorted(set(to_add)), cwd=root)',
     '    git("add", "-A", cwd=root)'),

    # --- W12:开工前校验的产物与退出码(第五轮)----------------------------
    # 前七个是 dev 在 impl 回合点名、tester 在 review-impl 隔离副本里逐个复现
    # 过的(读并集那个是 tester 补的);第八个是 dev 在 review-test 用来打回的
    # 那个 —— 看整个索引,正是路线图开放条目 12 原文给的修法。
    ("结论不认角色文件",
     "    if (root / mine).exists():",
     "    if False:"),
    ("拆掉回落警告",
     "    if fallback_why and report.exists():",
     "    if False:"),
    ("回落改回解析不出就停",
     "    me, _ = try_resolve_role(root)",
     "    me, _ = resolve_role(root)"),
    ("索引判据换成工作区",
     "    if index_has_diff(root, sorted(set(to_add))):",
     "    if changed_entries(root):"),
    ("索引判据恒真",
     "    if index_has_diff(root, sorted(set(to_add))):",
     "    if True:"),
    ("索引判据看整个索引",
     '("git", "diff", "--cached", "--quiet", "--") + tuple(paths)',
     '("git", "diff", "--cached", "--quiet")'),
    ("拆掉两个新结论文件名的命名豁免",
     '"baseline.md",\n                      PurePosixPath(SETUP_REPORT_ROLE_FMT % "tester").name,\n                      PurePosixPath(SETUP_REPORT_ROLE_FMT % "dev").name)',
     '"baseline.md")'),
    ("结论读并集",
     '    text = report.read_text(encoding="utf-8").strip() if report.exists() else ""',
     '    text = "\\n".join(p.read_text(encoding="utf-8") for p in {report, root / SETUP_REPORT_REL} if p.exists()).strip()'),

    # --- 文档规范 -------------------------------------------------------
    ("拆掉评审文件命名检查",
     "    if not bad:\n        return None\n    return (\"拒绝交接 —— 评审目录里",
     "    if True:\n        return None\n    return (\"拒绝交接 —— 评审目录里"),

    ("拆掉固定名豁免",
     "        if name in REVIEW_FIXED_NAMES:",
     "        if False:"),

    ("拆掉子目录豁免",
     "    return any(parent == str(PurePosixPath(sp)) for sp in cfg[\"shared_paths\"])",
     "    return True"),

    ("拆掉点文件豁免",
     '    if not name.endswith(".md") or name.startswith("."):',
     '    if not name.endswith(".md"):'),

    ("拆掉异议文件必须存在",
     '        if name not in written:',
     "        if False:"),

    ("拆掉必含小节的正文长度下限",
     "        if len(body) < min_chars:",
     "        if False:"),

    ("拆掉考古 sha 校验",
     "    if not bad:\n        return None\n    return (\"拒绝交接 —— `考古观察",
     "    if True:\n        return None\n    return (\"拒绝交接 —— `考古观察"),

    ("拆掉契约审查结论的逐节点名",
     "    if unnamed:",
     "    if False:"),

    ("拆掉结论侧的围栏剥离",
     "    naked = _normalize(_blank_fenced_blocks(text))",
     "    naked = _normalize(text)"),

    ("拆掉起草人身份声明",
     "    if args.drafter is None:",
     "    if False:"),

    ("拆掉基线说明的提醒",
     '    if cfg.get("full_test_cmd") and not (root / BASELINE_REL).exists():',
     "    if False:"),

    ("拆掉死锁留痕",
     '            hit = "%s x%d" % (item or "?", changes_n)',
     '            hit = None; state["deadlock_hits"] = []; hit = ""'),

    # --- W7 补:W3 与 W4 的五条防护,落地一轮多都没有变异点 -----------------
    ("拆掉简报写失败的降级",
     "        except OSError as exc:",
     "        except UnicodeDecodeError as exc:"),

    ("拆掉简报进 gitignore",
     '                   ".pair/whoami", ".pair/turns/", BRIEF_REL,',
     '                   ".pair/whoami", ".pair/turns/",'),

    ("拆掉开工前的孤儿清单",
     "    orphans = [f for f in files if is_orphan(f, cfg)]",
     "    orphans = []"),

    ("拆掉 ignore_paths 的覆盖清单",
     '    ignored = [f for f in files if matches_any(f, cfg["ignore_paths"])]',
     "    ignored = []"),

    ("剩余数打成总数",
     '        lines.append("      … 还有 %d 个没列出" % (len(paths) - limit))',
     '        lines.append("      … 还有 %d 个没列出" % len(paths))'),

    ("拆掉越界文案里的孤儿分情况",
     "        orphaned = [p for p, _ in violations if is_orphan(p, cfg)]",
     "        orphaned = []"),

    # --- W7 补:W10 的四条。实现刚落地,锚点这时才有得可锚 -------------------
    ("拆掉裁判副本的逐字节比对",
     "    return copy is None or copy.read_bytes() == src.read_bytes()",
     "    return True"),

    ("裁判副本改成 strip 后比",
     "    return copy is None or copy.read_bytes() == src.read_bytes()",
     "    return copy is None or copy.read_bytes().strip() == src.read_bytes().strip()"),

    ("裁判正本改用 __file__",
     "    copy, src = root / JUDGE_REL, root / PROG_HINT",
     "    copy, src = root / JUDGE_REL, Path(__file__).resolve()"),

    ("拆掉重钉后 sha 的 strip",
     '    return (out or "").strip()',
     '    return (out or "")'),

    # --- W8:文档改动要带理由 / 路线图改写要有依据 -------------------------
    # 锚在 `touched_docs = …` 而不是它下面那个 `if`:那个 `if` 的条件正在被
    # 改(空白也要算不合格),而锚点一失配 `test_变异点仍能匹配到源码` 就红,
    # 那个文件 dev 改不了。这一行不会变。
    ("拆掉文档理由强制",
     "    touched_docs = normative_docs(cfg, entries)",
     "    touched_docs = []"),

    # 这一条**故意锚在还不存在的代码上**,它就是本回合的规格:
    # `--doc-reason` 要按仓库既有口径(pair.py 里 --checked/--uncovered 那一处)
    # 判空,即 `(args.doc_reason or "").strip()`。落地之前它是 unmatched,
    # 落地之后这条变异会被 test_理由只有空白不算数 打死。
    ("文档理由不 strip",
     '(args.doc_reason or "").strip()',
     "args.doc_reason"),

    ("规范性文档不算删除",
     '    for _, path in entries:\n        if not path.endswith(".md"):',
     '    for _xy, path in entries:\n        if "D" in _xy:\n            continue\n'
     '        if not path.endswith(".md"):'),

    ("拆掉路线图依据强制",
     "        if not basis_points_at_file(root, args.basis, entries):",
     "        if False:"),

    # --- W9:冻结文件改成带声明才放行 ---------------------------------------
    ("拆掉承重文件的冻结豁免",
     "        if path in named_frozen and args.contract_change:",
     "        if False:"),

    ("拆掉契约变更声明的真实性",
     "        if not basis_points_at_file(root, args.contract_change, entries):",
     "        if False:"),

    ("拆掉契约变更当场留决策",
     "        if not fresh:",
     "        if False:"),

    ("契约变更计数恒为 0",
     "            contract_changes += 1",
     "            pass"),

    # --- W13:「已沉淀」按工作项算 -------------------------------------------
    # 新代码的字面照抄紧挨着的 `mine = [e for e in fresh if e[0] == item]`,
    # 在 spec 回合定死(「三节共同」)。`settled` 必须紧接在 `mine` 那一行之后:
    # 下面「第二次打回改成按工作项算」要在打回检查里引用它。
    ("沉淀改回按回合算",
     "    settled = [e for e in parse_decisions(_read(root / dfile)) if e[0] == item]",
     "    settled = mine"),

    ("沉淀不认工作项 id",
     "    settled = [e for e in parse_decisions(_read(root / dfile)) if e[0] == item]",
     "    settled = parse_decisions(_read(root / dfile))"),

    # 契约:另外两处**一个字都不改**。这两个变异把它们也换成按工作项算。
    ("第二次打回改成按工作项算",
     '    if verdict == "changes" and state["changes_count"] + 1 == 2 and not mine:',
     '    if verdict == "changes" and state["changes_count"] + 1 == 2 and not settled:'),

    ("当场留决策改成按工作项算",
     "        fresh = [e for e in new_decision_entries(root, cfg) if e[0] == item]",
     '        fresh = [e for e in parse_decisions(_read(root / cfg["decisions_file"]))'
     " if e[0] == item]"),

    # --- W13:契约变了,之前的校验作废(claim 侧)------------------------------
    # 形状由 dev 定,dev 在 impl 笔记里点名、tester 在 review-impl 隔离复现过,
    # 在 W14 的 spec 回合登记(W13 本项里 tester 唯一能写 tests/ 的回合漏了,
    # 见 DECISIONS.md 的 `## W13 — claim 侧的 8 个变异点欠着`)。
    # W19 的 spec 回合重锚:claim 要看两个角色,那一段必然改写。新字面照原来那几行派生,
    # 在 spec 回合定死(「三节共同」),落地前这两个锚点不匹配。
    ("claim 不拦过期的校验",
     '            die("拒绝认领 —— " + "\\n\\n".join(stales))',
     "            pass"),

    ("校验比对端取 HEAD",
     "    now = worktree_sha(root, rel)",
     "    now = blob_sha(root, rel)"),

    ("校验记录端取 HEAD",
     '        rec[who] = worktree_sha(root, cfg["contract_file"])',
     '        rec[who] = blob_sha(root, cfg["contract_file"])'),

    ("校验记录变回全局单值",
     '    seen = (state.get("setup_verified_contract") or {}).get(role)',
     '    seen = next(iter((state.get("setup_verified_contract") or {}).values()), None)'),

    ("校验记录缺失时放行",
     "    if seen == now:",
     "    if seen is None or seen == now:"),

    ("契约读不到时放行",
     '    if now is None:\n        return ("读不到',
     '    if now is None:\n        return None\n        return ("读不到'),

    ("门禁没开也拦过期的校验",
     '    if cfg["require_setup_verification"]:\n'
     "        stales = [s for s in (stale_verification(root, cfg, state, r) for r in ROLES) if s]",
     "    if True:\n"
     "        stales = [s for s in (stale_verification(root, cfg, state, r) for r in ROLES) if s]"),

    ("claim 只看执行者自己那一份",
     "(stale_verification(root, cfg, state, r) for r in ROLES)",
     "(stale_verification(root, cfg, state, r) for r in (me,))"),

    ("校验通过后不记契约",
     '        state["setup_verified_contract"] = rec',
     "        pass"),

    # --- W14:声明只在生效时留痕,report 分开净回合 ---------------------------
    # 形状由 dev 定、dev 在 impl 笔记里点名、tester 在 review-impl 隔离复现。
    # 最后两个是 review-test 打回时两边都没想到的方向(只守了不生效那一侧),
    # 连同前 11 个一起在这个打回回合登记 —— 不必再欠到 W15。
    ("声明恒写-未留决策",
     "    if args.no_decision and no_decision_read:",
     "    if args.no_decision:"),

    ("晋升闸读旗标时不看已沉淀",
     "    return len(note) >= MIN_NOTE_PROMOTE_CHARS and not settled",
     "    return len(note) >= MIN_NOTE_PROMOTE_CHARS"),

    ("晋升闸读旗标时不看完成",
     '    if not memory_on(cfg) or target != "DONE":',
     "    if not memory_on(cfg):"),

    ("声明恒写-文档理由",
     "    if args.doc_reason and touched_docs:",
     "    if args.doc_reason:"),

    ("声明恒写-改写依据",
     "    if args.basis and ROADMAP_REL in touched_docs and has_rewrite(root, ROADMAP_REL):",
     "    if args.basis:"),

    ("依据从不写",
     "    if args.basis and ROADMAP_REL in touched_docs and has_rewrite(root, ROADMAP_REL):",
     "    if False:"),

    ("声明恒写-契约变更",
     "    if args.contract_change and changed_named_frozen:",
     "    if args.contract_change:"),

    ("声明恒写-删除测试",
     "    if args.allow_deletion and deleted:",
     "    if args.allow_deletion:"),

    ("判定行只在空转时写",
     '        body += "\\n%s: %s" % (IDLE_JUDGMENT, "是" if idle else "否")',
     '        body += ("\\n%s: 是" % IDLE_JUDGMENT) if idle else ""'),

    ("判定行不看阶段",
     '    if phase == "impl" and not is_dispute:',
     "    if not is_dispute:"),

    ("判定行不排除异议",
     '    if phase == "impl" and not is_dispute:',
     '    if phase == "impl":'),

    ("承重文件的交付算成空转",
     "                    or (args.contract_change and changed_named_frozen))",
     "                    or False)"),

    ("没有判定行的 impl 交接不单独计",
     "                unjudged += 1           # 没有判定行的 impl 交接不猜,单独计",
     "                pass"),

    # --- W15:verify-setup 的提交只带它自己 add 的那批路径 ----------------------
    # 契约允许 tester 在 spec 回合把 `git commit` 那一行"只带这批路径"写成锚点。
    # 只定**这一行**与变量名 `staged`;列路径的小函数由 dev 定(`index_has_diff`
    # 与它身上两个既有锚点不要动)。这两个锚点在 impl 落地前不匹配 —— 同第四轮
    # 「文档理由不 strip」的先例,`test_变异点仍能匹配到源码` 今天是红的。
    ("提交不限定路径",
     '            "-m", drafter_line, "--", *staged, cwd=root)',
     '            "-m", drafter_line, cwd=root)'),

    ("提交范围回到第一版的全部 to_add",
     '            "-m", drafter_line, "--", *staged, cwd=root)',
     '            "-m", drafter_line, "--", *sorted(set(to_add)), cwd=root)'),

    # 以下两个锚在 dev 写的 `staged_paths` 上,dev 在 impl 回合探出、tester 在
    # review-impl 复现,review-test 打回回 spec 时登记。`return [p for p in
    # out.split("\0") if p]` 在 pair.py 里单独出现两次,所以不带 -z 那个连同
    # 上一行 `git("diff", …)` 一起锚。"退回全部 to_add"与上面那条是同一个行为,不重复。
    ("提交路径不带 -z",
     '    out = git("diff", "--cached", "--name-only", "-z", "--", *paths, cwd=root)\n'
     '    return [p for p in out.split("\\0") if p]',
     '    out = git("diff", "--cached", "--name-only", "--", *paths, cwd=root)\n'
     '    return [p for p in out.split("\\n") if p]'),

    ("提交路径不看索引",
     '    out = git("diff", "--cached", "--name-only", "-z", "--", *paths, cwd=root)',
     '    out = git("diff", "--name-only", "-z", "--", *paths, cwd=root)'),

    # --- W16:评审回合可以只追加变异点登记 ------------------------------------
    # 前九个是 dev 在 impl 回合点名、tester 在 review-impl 隔离复现的;在打回回的 spec
    # 回合登记,没有欠到下一项。最后一个是并进本项的 `--no-renames`,字面在 spec 定死
    # (照抄那一行既有写法,只加一个旗标),落地前不匹配。
    ("只追加路径不在 HEAD 也放行",
     '    if not blob_sha(root, path):',
     '    if False:'),

    ("只追加路径有删除行也放行",
     '    if has_rewrite(root, path):',
     '    if False:'),

    ("不单独判只追加路径",
     '        if matches_any(path, appendable):',
     '        if False:'),

    ("只追加的拒绝理由不落地",
     '            if why:',
     '            if False:'),

    ("只追加路径不分阶段",
     '    if phase not in REVIEW_PHASES:',
     '    if False:'),

    ("只追加路径合并所有角色名下",
     '    return list((cfg.get("review_append_paths") or {}).get(PHASE_OWNER[phase], []))',
     '    return [p for v in (cfg.get("review_append_paths") or {}).values() for p in v]'),

    ("可写路径不标只追加",
     '    parts += ["%s(只追加)" % p for p in review_append_paths(cfg, phase)]',
     '    pass'),

    ("status 头部不标只追加",
     '    print(" 可写路径 : %s" % writable_display(cfg, phase, me))',
     '    print(" 可写路径 : %s" % " ".join(writable_paths(cfg, phase)))'),

    ("简报不标只追加",
     '        "paths": writable_display(cfg, phase),',
     '        "paths": " ".join(writable_paths(cfg, phase)),'),

    ("改名合成一条只给新路径",
     '    out = git("status", "--porcelain=v1", "-z", "--untracked-files=all", "--no-renames", cwd=root)',
     '    out = git("status", "--porcelain=v1", "-z", "--untracked-files=all", cwd=root)'),

    # --- W17:只涉及测试的打回不再经过 impl ---------------------------------------
    # W16 落地后第一个在 review-impl 当场登记的工作项(只追加)。锚点 dev 点名、tester 在
    # review-impl 复现。dev 删掉了原型里两个死重的判定,另两个等价变异(外层 `target == "impl"`、
    # `rebound_from` 随非打回清空)照它的说明不登记。
    ("捷径不看 GREEN",
     '    if not green:\n        return False\n    if state.get("rebound_from") != "review-test":',
     '    if False:\n        return False\n    if state.get("rebound_from") != "review-test":'),

    ("捷径不看回弹来源",
     '    if state.get("rebound_from") != "review-test":',
     '    if False:'),

    # 「捷径不看本回合承重文件改动」(锚 `if changed_named_frozen: return False`)在第四十一轮 W70 注销:等价变异。
    # 那道防护只为"回合里改了 PLAN"存在(PLAN 不改契约的 sha,比对 `reviewed_contract` 看不见它);W70 之后回合里改不了 PLAN,
    # 契约只能纯追加、必然改变 sha,`reviewed_contract` 那一条已经拦住 —— 正常流程里"看"与"不看"走不出差别。实现那一行留作纵深防护。
    # 本仓库完成时的全量(串着变异检查)因此挑出它存活。

    ("捷径不比 review-impl 时的契约",
     '    return state.get("reviewed_contract") == worktree_sha(root, cfg["contract_file"])',
     '    return True'),

    ("捷径的契约在打回时才记",
     '    if phase == "review-impl" and verdict == "approve":\n        state["reviewed_contract"] = worktree_sha(root, cfg["contract_file"])',
     '    if verdict == "changes":\n        state["reviewed_contract"] = worktree_sha(root, cfg["contract_file"])'),

    ("捷径从不生效",
     '        target = "review-test"',
     '        pass'),

    # --- W18:评审记录只能追加 ------------------------------------------------
    # dev 点名、tester 在 review-impl 当场登记(W16)。"已在 HEAD 里"那一项是等价变异
    # (未跟踪文件删除行恒为 0),PLAN ⑥′ 已带声明改成不要求变异点,故不在此列。
    # `if not _review_top_level(cfg, path):` 这一行 check_review_names 里也有一句一模一样的,
    # 锚要带上后两行才唯一。
    ("评审记录改写不看顶层范围",
     '    if not _review_top_level(cfg, path):\n        return None\n'
     '    if matches_any(path, cfg["ignore_paths"]) or path in PROTOCOL_LOGS:',
     '    if False:\n        return None\n'
     '    if matches_any(path, cfg["ignore_paths"]) or path in PROTOCOL_LOGS:'),

    ("评审记录改写不豁免 ignore",
     '    if matches_any(path, cfg["ignore_paths"]) or path in PROTOCOL_LOGS:\n'
     '        return None\n    if blob_sha(root, path) is None:',
     '    if False:\n        return None\n    if blob_sha(root, path) is None:'),

    ("评审记录改写不看删除行",
     '    if not has_rewrite(root, path):',
     '    if False:'),

    ("评审记录改写 handoff 不判",
     '        rewrite = review_rewrite_violation(root, cfg, path)',
     '        rewrite = None'),

    ("评审记录改写 verify-setup 不判",
     '    rewrite = review_rewrite_violation(root, cfg, report_rel)',
     '    rewrite = None'),

    # 顺序变异:在**检查之前**先落一次盘 —— 等价于"拒绝晚于写状态"。
    # 第一版写成在 `state["setup_verified"] = True` 之后插一次 save_state,那是在拒绝
    # **之后**,die 早就退出了,拆了等于没拆 —— mutation_check 如实报了"存活"。
    ("评审记录改写的拒绝晚于写状态",
     '    rewrite = review_rewrite_violation(root, cfg, report_rel)\n',
     '    state["setup_verified"] = True\n    save_state(root, state)\n'
     '    rewrite = review_rewrite_violation(root, cfg, report_rel)\n'),

    # W19 的 idle 归属(dev 在 impl 回合给的锚点,review-impl 登记)。
    ("idle 归 dev 不看 tester 作数",
     '        if (stale_verification(root, cfg, state, "tester") is None',
     '        if (True'),

    ("idle 归 dev 不看 dev 不作数",
     '                and stale_verification(root, cfg, state, "dev")):',
     '                and True):'),

    ("idle 例外从不生效",
     '            return "dev"\n    return PHASE_OWNER[phase]',
     '            pass\n    return PHASE_OWNER[phase]'),

    ("status 不用 idle 例外",
     '    owner = phase_owner(root, cfg, state)',
     '    owner = PHASE_OWNER[phase]'),

    ("whose-turn 不用 idle 例外",
     '    print("turn %s" % phase_owner(root, cfg, state))',
     '    print("turn %s" % PHASE_OWNER[state["phase"]])'),

    # W19 review-test 打回后补的三处(字面见 notes/W19.md)。
    ("idle 归属例外不限 idle",
     '    if phase == "idle" and cfg["require_setup_verification"]:',
     '    if cfg["require_setup_verification"]:'),

    ("门禁没开也改 idle 归属",
     '    if phase == "idle" and cfg["require_setup_verification"]:',
     '    if phase == "idle":'),

    ("dev 在 idle 看到认领说明",
     '    if phase == "idle" and owner == "dev":',
     '    if False:'),

    # W20 的 report --since(dev 在 impl 回合给的锚点,review-impl 登记)。
    ('report 忽略起点',
     '    rows = _handoff_log(root, since)',
     '    rows = _handoff_log(root)'),

    ('report 区间不生效',
     '    span = ("%s..HEAD" % since,) if since else ()',
     '    span = ()'),

    # 「report 起点不限定为提交」W20 第二次 spec 回合撤掉:契约补了"起点必须是 HEAD 的祖先"之后,
    # 树对象过不了祖先判定(merge-base --is-ancestor 对非提交报错),拆掉 ^{commit} 照样被拒 ——
    # 参考实现里实测存活,是等价变异。"不是提交也拒绝"这个性质仍由 test_不是提交的对象也拒绝 守。

    ('report 非法起点不拒',
     '        if since is None:\n            die("report --since',
     '        if False:\n            die("report --since'),

    ('report 分母照读状态',
     '    per_done = finished if since else done',
     '    per_done = done'),

    # W21 的 spec 回合重锚(「三节共同」):完成数只认行首协议行的去向,字面按参考实现定死。
    ('report 完成数不看 idle',
     '            if m.group(2) == "idle":',
     '            if True:'),

    ('report 表头不写起点',
     '    if since:\n        print(" 起点',
     '    if False:\n        print(" 起点'),

    # W20 review-test 打回后补的两处。
    ('report 不带起点时分母也用区间',
     '    per_done = finished if since else done',
     '    per_done = finished'),

    ('report 偏高判定照读状态',
     '"!  偏高" if per_done and no_decision > per_done / 2.0 else "—")',
     '"!  偏高" if done and no_decision > done / 2.0 else "—")'),

    # W20 起点必须是 HEAD 的祖先(dev 第二次 impl 给的锚点,review-impl 登记)。
    ('report 不查起点是不是祖先',
     '        if git("merge-base", "--is-ancestor", since, "HEAD", cwd=root, check=False) is None:',
     '        if False:'),

    # W21 report 只认协议写进提交的那几行(dev 在 impl 回合给的锚点,review-impl 登记)。
    ('report 死锁回到主题子串',
     '        if DEADLOCK_SUBJECT_RE.match(subject):',
     '        if "触发死锁闸" in subject:'),

    ('report 未留决策回到子串',
     '        if NO_DECISION_LINE_RE.search(body):',
     '        if "未留决策(已声明)" in body:'),

    ('report 契约变更回到子串',
     '        if CONTRACT_CHANGE_LINE_RE.search(body):',
     '        if "契约变更(已声明)" in body:'),

    ('report 协议行不锚行首',
     'PROTOCOL_LINE_RE = re.compile(r"^role=',
     'PROTOCOL_LINE_RE = re.compile(r"role='),

    ('report 未留决策不锚行首',
     'NO_DECISION_LINE_RE = re.compile(r"^未留决策',
     'NO_DECISION_LINE_RE = re.compile(r"未留决策'),

    ('report impl 回到子串',
     '            elif j is None and m.group(1) == "impl" and prefix != "dispute":',
     '            elif j is None and "phase=impl -> " in body and prefix != "dispute":'),

    # W21 review-test 打回后补的一处。
    ('report 契约变更不锚行首',
     'CONTRACT_CHANGE_LINE_RE = re.compile(r"^契约变更',
     'CONTRACT_CHANGE_LINE_RE = re.compile(r"契约变更'),

    # W22 共用目录时角色要来自 PAIR_ROLE(dev 在 impl 回合给的锚点,review-impl 登记)。
    ('共用目录警告不看 sync',
     '    if not cfg.get("sync") and source != ROLE_FROM_ENV:',
     '    if source != ROLE_FROM_ENV:'),

    ('共用目录警告不看来源',
     '    if not cfg.get("sync") and source != ROLE_FROM_ENV:',
     '    if not cfg.get("sync"):'),

    ('共用目录警告写法角色写死',
     '        print("  PAIR_ROLE=%s python3 %s <命令>" % (me, PROG_HINT))',
     '        print("  PAIR_ROLE=%s python3 %s <命令>" % ("dev", PROG_HINT))'),

    # W23 验证副本放 .pair/scratch/(dev 在 impl 回合给的锚点,review-impl 登记)。
    # W31 的 spec 回合重锚(「三节共同」):GITIGNORE_LINES 那一行后面接着系统文件那一行,字面定死。
    ('gitignore 不含 scratch',
     '                   "__pycache__/", "*.pyc", ".pair/scratch/",\n',
     '                   "__pycache__/", "*.pyc",\n'),

    # W24 的 spec 回合(带声明补的正面):verify-setup 对没声明保护测试的 refactor 项要警告。
    # 样板项目那条是"不出现",单向的;这条变异由 test_v1_brownfield 的正面用例抓。
    ('verify-setup 不警告 refactor 缺保护测试',
     "        if not refs:\n            warn(\"工作项 '%s' [refactor] 没声明保护它的测试",
     "        if False:\n            warn(\"工作项 '%s' [refactor] 没声明保护它的测试"),

    # W25:status 头部按执行命令的角色显示。字面在 spec 回合定死(「三节共同」:它改写了上面那个锚点)。
    ('status 可写路径退回按阶段归属',
     '    print(" 可写路径 : %s" % writable_display(cfg, phase, me))',
     '    print(" 可写路径 : %s" % writable_display(cfg, phase, owner))'),

    # W26 的 spec 回合(带声明补的正面):入口文件缺激活段落时 verify-setup 要警告。
    # 样板那条是"不出现",单向的;这条变异由 test_v1_setup 的正面用例抓。
    ('verify-setup 不警告入口文件缺激活段落',
     '        elif ENTRY_MARK_BEGIN not in fp.read_text(encoding="utf-8"):',
     '        elif False:'),

    # W27 verify-setup 的结尾看另一方(dev 在 impl 回合给的锚点,review-impl 登记)。
    ('verify-setup 结尾不看另一方',
     '        if stale_verification(root, cfg, state, other):',
     '        if False:'),

    # W28 改了 CLAUDE_MD 而样板没跟上(dev 在 impl 回合给的锚点,review-impl 登记)。
    ('CLAUDE_MD 改了而样板没跟上',
     '  不要转手给别的 agent 或会话去跑 —— 回合状态在 `.pair/state.json`,',
     '  不要转手给别的 agent 或会话 —— 回合状态在 `.pair/state.json`,'),

    # W30 验证副本的去处写进简报(dev 在 impl 回合给的锚点,review-impl 登记)。
    ('简报不提 scratch',
     '    if phase != "idle":\n        print(scratch_hint(phase))',
     '    if False:\n        print(scratch_hint(phase))'),

    ('idle 也提 scratch',
     '    if phase != "idle":\n        print(scratch_hint(phase))',
     '    if True:\n        print(scratch_hint(phase))'),

    # W31 操作系统写的文件(spec 回合定死字面并登记;认出系统文件那一句的锚点等 dev 定形状,review-impl 登记)。
    # W34 的 spec 回合重锚:三个系统文件名写在 OS_FILES 一处,GITIGNORE_LINES 用 *OS_FILES 引用。
    ('gitignore 不含 .DS_Store',
     '                   *OS_FILES]',
     '                   *(f for f in OS_FILES if f != ".DS_Store")]'),

    # W31 认出系统文件(dev 在 impl 回合给的锚点,review-impl 登记)。
    ('越界文案不认系统文件',
     '    if PurePosixPath(path).name in OS_FILES:',
     '    if False:'),

    # W34 名单显式写出(spec 回合定死字面并登记)。
    ('OS_FILES 退回按形状筛',
     '                   *OS_FILES]\n',
     '                   *OS_FILES]\nOS_FILES = tuple(l for l in GITIGNORE_LINES if "/" not in l and "*" not in l)\n'),

    # W35 系统文件不随执行者的改动被提交(dev 在 impl 回合给的锚点,review-impl 登记)。
    ('系统文件照旧参与写权限边界',
     '    entries = [(xy, p) for xy, p in entries if p not in left_os]',
     '    pass'),

    ('系统文件照旧被提交',
     '        git("reset", "-q", "--", *left_os, cwd=root)',
     '        pass'),

    ('孤儿位置的系统文件也放过',
     '            if xy == "??" and PurePosixPath(p).name in OS_FILES and not is_orphan(p, cfg)]',
     '            if xy == "??" and PurePosixPath(p).name in OS_FILES]'),

    # W37 评审与笔记里新写的组合符(dev 在 impl 回合给的锚点,review-impl 登记)。
    ('组合符不提示',
     '    if combining:\n        print()',
     '    if False:\n        print()'),

    ('组合符提示也看旧行',
     '        if xy == "??":\n            text = (root / path).read_text(encoding="utf-8", errors="replace")',
     '        if True:\n            text = (root / path).read_text(encoding="utf-8", errors="replace")'),

    ('组合符提示也看测试与实现',
     '        if "D" in xy or not matches_any(path, docs) or not (root / path).is_file():',
     '        if "D" in xy or not (root / path).is_file():'),

    # W37 review-test 打回后补的一处:已跟踪文件新增行的行号。
    ('组合符提示的行号从 1 编号',
     '                    added.append((n, line[1:]))',
     '                    added.append((len(added) + 1, line[1:]))'),

    # W38 从没校验过与契约变了分开说(dev 在 impl 回合给的锚点,review-impl 登记)。
    ('从没校验过当成存量升级',
     '    return "never"',
     '    return "legacy"'),

    ('做法只说末尾追加',
     '    if gap == "never":',
     '    if False:'),

    ('idle 提示的做法固定按契约变了',
     '"how": reverify_how("dev", gap)})',
     '"how": reverify_how("dev", "changed")})'),

    # W39 审查结论里新写的组合符(dev 在 impl 回合给的锚点,review-impl 登记)。
    # 「不传 only、走 shared_paths 过滤」今天存活(harness 的 shared_paths 含 docs/reviews),等 review-test 打回补用例后再登记。
    ('审查结论的组合符不提示',
     '    if combining:\n        print("  结论里新写的行',
     '    if False:\n        print("  结论里新写的行'),

    # W39 review-test 打回后补的一处。
    ('审查结论的组合符走 shared_paths 过滤',
     ', only=report_rel)',
     ')'),

    # W42 探测到多个技术栈时 init 拒绝自动配置(dev 在 impl 回合给的锚点,review-impl 登记)。
    ('init 多栈不拒绝',
     '        if len({cmd for _, cmd in hits}) > 1:',
     '        if False:'),

    ('init 同一条命令也算多个栈',
     '        if len({cmd for _, cmd in hits}) > 1:',
     '        if len(hits) > 1:'),

    # W43 最后一项完成而全量红时不宣布项目结束(dev 在 impl 回合给的锚点,review-impl 登记)。
    ('全量红时照样宣布项目结束',
     '    if all_done and full_failed:',
     '    if False:'),

    # W44 PLAN 全部完成后记得上一次全量是红的(dev 在 impl 回合给的锚点,review-impl 登记)。
    ('完成时不记录全量结果',
     '        state["last_full_failed"] = full_failed',
     '        pass'),

    ('status 不读全量记录',
     '    if all_done and state.get("last_full_failed"):',
     '    if False:'),

    ('whose-turn 不读全量记录',
     '        if state.get("last_full_failed"):\n            print("stop',
     '        if False:\n            print("stop'),

    ('handoff 拒绝不读全量记录',
     '             if state.get("last_full_failed") else',
     '             if False else'),

    # W46 样板的全部入口文件与 init 一致(cover,spec 回合登记)。改模板文字、样板不动。
    ('ACTIVATOR 改了而样板没跟上',
     'ACTIVATOR = """# 本仓库是双 AI agent 结对开发项目',
     'ACTIVATOR = """# 本仓库是双 AI agent 结对开发项目(改过)'),

    ('CURSOR_MDC 改了而样板没跟上',
     'description: 双 agent 结对编程协议 —— 开工前必读',
     'description: 双 agent 结对编程协议 —— 开工前必读(改过)'),

    # W49 样板决策记录与骨架一致(spec 回合登记;改骨架文字、样板不动)。
    ('DECISIONS_SKELETON 改了而样板没跟上',
     '> 不是让两边想到一块去 —— 共享推理会让两份产出趋同，合起来少一道验收。',
     '> 不是让两边想到一块去 —— 共享推理会让两份产出趋同，合起来少一道验收(改过)。'),

    # W50 dev 完成工作项时自己的校验必须作数(review-impl 登记)。
    ('dev 完成时不拒失效校验',
     '    if target == "DONE" and me == "dev" and cfg["require_setup_verification"]:\n',
     '    if False:\n'),

    ('tester 完成时不提示 dev 重跑',
     '        if me != "dev" and cfg["require_setup_verification"] \\\n',
     '        if False and cfg["require_setup_verification"] \\\n'),

    # W57 测试结果按内容记(review-impl 登记)。
    ('测试结果恒重跑',
     '        if prev is not None and prev[0] == key:\n',
     '        if False:\n'),

    ('测试结果不比指纹恒复用',
     '        if prev is not None and prev[0] == key:\n',
     '        if prev is not None:\n'),

    ('指纹不含测试命令',
     '    for part in [cmd, "\\n".join(entries), "\\n".join(tracked)]:\n',
     '    for part in ["\\n".join(entries), "\\n".join(tracked)]:\n'),

    ('指纹不含已跟踪集合',
     '    for part in [cmd, "\\n".join(entries), "\\n".join(tracked)]:\n',
     '    for part in [cmd, "\\n".join(entries)]:\n'),

    ('指纹排除项多排配置文件',
     '    out = [STATE_REL] + list(PROTOCOL_LOGS) + list(cfg.get("shared_paths") or [])\n',
     '    out = [STATE_REL, CONFIG_REL] + list(PROTOCOL_LOGS) + list(cfg.get("shared_paths") or [])\n'),

    ('记忆层关着也排除出指纹',
     '    if memory_on(cfg):\n        out += [p for p in (cfg.get("notes_dir"), cfg.get("decisions_file")) if p]\n',
     '    if True:\n        out += [p for p in (cfg.get("notes_dir"), cfg.get("decisions_file")) if p]\n'),

    # W57 review-test 打回后补的那一格(spec 回合登记)。
    ('算不出指纹也拿去比',
     '    if added.returncode != 0 or listed.returncode != 0 or tracked_raw is None:\n        return None\n',
     '    if tracked_raw is None:\n        tracked_raw = ""\n'),

    # W58 可选的 JUnit XML 报告(review-impl 登记)。
    ('报告与退出码对不上照样信',
     '    if (rc != 0) != bool(failed):\n',
     '    if False:\n'),

    ('复用时不看报告哈希',
     '            if prev[2] == report_digest(root, report_rel):',
     '            if True:'),

    ('执行前不删旧报告',
     '            (root / report_rel).unlink()\n',
     '            pass\n'),

    ('报告进指纹',
     '    out += report_paths(cfg)',
     '    out += []'),

    ('报告参与写权限边界',
     '    entries = [(xy, p) for xy, p in entries if p not in reports]\n',
     '    entries = list(entries)\n'),

    ('报告被提交',
     '        git("reset", "-q", "--", *reports, cwd=root, check=False)\n',
     '        pass\n'),

    ('红用例不设上限',
     '        for case in failed_cases[:20]:\n',
     '        for case in failed_cases:\n'),

    # W59 完成时的全量只拦新增的红(review-impl 登记)。
    ('新增的红不拒绝完成',
     '        if full_new and not args.accept_new_failures:\n',
     '        if False:\n'),

    ('新增的红声明不生效',
     '        if full_new and not args.accept_new_failures:\n',
     '        if full_new:\n'),

    ('新增的红不减基线',
     '    return sorted(set(failed) - set(baseline))\n',
     '    return sorted(set(failed))\n'),

    ('新增的红打回后照走捷径',
     '    if last_full_new_failures(root, cfg, state):\n',
     '    if False:\n'),

    ('完成时不更新全量基线',
     '        state["full_failures"] = sorted(set(full_failed_cases))',
     '        pass'),

    ('开工前校验不写全量基线',
     '        state["full_failures"] = sorted(set(full_baseline))',
     '        pass'),

    ('新增的红声明不进正文',
     '    if args.accept_new_failures and full_new:',
     '    if False:'),

    # W60 回合内只跑受影响的测试(review-impl 登记)。
    ('受影响测试空集与超限不退回',
     '    if not paths or len(paths) > AFFECTED_MAX_PATHS:\n',
     '    if False:\n'),

    ('受影响测试运行时不看兜底配置',
     '            or not (cfg.get("full_test_cmd") and cfg.get("full_test_report"))):\n',
     '            ):\n'),

    ('受影响测试路径排除项不排',
     '    return sorted(p for p in paths if (root / p).is_file() and not matches_any(p, excluded))\n',
     '    return sorted(p for p in paths if (root / p).is_file())\n'),

    ('受影响测试路径只算本回合',
     '    diff = git("diff", "--name-only", "-z", "--no-renames", base, cwd=root, check=False)\n',
     '    diff = git("diff", "--name-only", "-z", "--no-renames", "HEAD", cwd=root, check=False)\n'),

    ('认领时不记 item_base',
     '    state["item_base"] = (git("rev-parse", "HEAD", cwd=root, check=False) or "").strip() or None\n',
     '    state["item_base"] = None\n'),

    ('不检查受影响测试的兜底配置',
     '        missing = [k for k in ("full_test_cmd", "full_test_report") if not cfg.get(k)]\n',
     '        missing = []\n'),

    # W61 完成时不再跑的用例也拦下(review-impl 登记)。
    ('不再跑的用例不比跑过的集合',
     '    return sorted(set(baseline) - set(executed))\n',
     '    return []\n'),

    ('不再跑的用例里跳过算跑过',
     '        if case.find("skipped") is not None:\n            continue\n',
     '        pass\n'),

    ('不再跑的用例打回后照走捷径',
     '    gone = vanished_tests(load_executed(root), report_executed(root, cfg))\n',
     '    gone = []\n'),

    ('不再跑的用例完成时不更新基线文件',
     '        save_executed(root, full_executed)              # W61',
     '        pass  # W61'),

    ('不再跑的用例基线文件不随校验提交',
     '        to_add.append(FULL_BASELINE_REL)\n',
     '        pass\n'),

    ('不再跑的用例基线文件进指纹',
     '    out.append(FULL_BASELINE_REL)',
     '    pass'),

    ('不再跑的用例不拒绝完成',
     '        if full_gone and not args.accept_new_failures:\n',
     '        if False:\n'),

    ('不再跑的用例声明不生效',
     '        if full_gone and not args.accept_new_failures:\n',
     '        if full_gone:\n'),

    ('不再跑的用例声明不进正文',
     '    if args.accept_new_failures and full_gone:',
     '    if False:'),

    # W63 跑过的集合读得出就比(review-impl 登记)。
    ('读得出就比_完成时仍要求一致',
     '        full_executed = report_executed(root, cfg)\n',
     '        full_executed = report_executed(root, cfg) if full_failed_cases is not None else None\n'),

    ('读得出就比_开工前校验仍要求一致',
     '        full_executed = report_executed(root, cfg)     # W63',
     '        full_executed = report_executed(root, cfg) if full_baseline is not None else None     # W63'),

    ('读得出就比_打回后的捷径仍要求一致',
     '    failed, _ = read_report(root, report_rel, rec[1])\n',
     '    failed, _ = read_report(root, report_rel, rec[1])\n    if failed is None:\n        return []\n'),

    ('读得出就比_不提示红用例没有列出',
     'reds_unlisted=full_failed_cases is None and not full_green))',
     'reds_unlisted=False))'),

    # W65 代办通道(review-impl 登记;report 认"死锁闸里的拒绝代办"那一处等补用例时再登记)。
    ('代办_带着代办的异议照样计数',
     '    if verdict == "changes" and not carried:\n',
     '    if verdict == "changes":\n'),

    ('代办_decline_不补计',
     '    if r.get("carried"):\n',
     '    if False:\n'),

    ('代办_不校验被请求方',
     '            if r.get("to") != me:\n',
     '            if False:\n'),

    ('代办_fulfill_不校验改动',
     '    if not _changed_since(root, r["base"], r["paths"]):\n',
     '    if False:\n'),

    ('代办_交接不查发给自己的',
     '    if waiting:\n        die("拒绝交接',
     '    if False:\n        die("拒绝交接'),

    ('代办_完成时不查开着的',
     '    if target == "DONE" and open_requests(state):\n',
     '    if False:\n'),

    ('代办_不查回合',
     '    if me != owner:\n        die("代办只能',
     '    if False:\n        die("代办只能'),

    # W65 review-test 打回后补的两格(spec 回合登记)。
    ('代办_report_不认死锁闸里的拒绝',
     '                DEADLOCK_SUBJECT_RE.match(subject) and DECLINE_LINE_RE.search(body)):\n',
     '                False):\n'),

    ('代办_不拦冻结路径',
     '        if matches_any(path, cfg["frozen_paths"]):\n            human.append((path, "在冻结路径下"))\n',
     '        if False:\n            human.append((path, "在冻结路径下"))\n'),

    # W66 提案目录(review-impl 登记)。
    ('提案_评审阶段不可写',
     '    if phase != "idle":\n        shared = shared + list(cfg.get("proposal_paths") or [])\n',
     '    if phase not in REVIEW_PHASES and phase != "idle":\n        shared = shared + list(cfg.get("proposal_paths") or [])\n'),

    ('提案_不查只能追加',
     '        if proposal_rewrite(root, cfg, path):\n',
     '        if False:\n'),

    ('提案_不查重叠',
     '        if hit:\n            out.append((key, hit))\n',
     '        if False:\n            out.append((key, hit))\n'),

    ('提案_要求_doc_reason',
     '        if matches_any(path, cfg.get("proposal_paths") or []):\n            continue                                    # W66',
     '        if False:\n            continue                                    # W66'),

    ('提案_进指纹',
     '    out += list(cfg.get("proposal_paths") or [])        # W66',
     '    out += []        # W66'),

    ('提案_不豁免_scope',
     '    exempt_from_scope = list(cfg["shared_paths"]) + list(cfg.get("proposal_paths") or [])\n',
     '    exempt_from_scope = list(cfg["shared_paths"])\n'),

    ('提案_inbox_不摆出',
     '    prose_paths = list(cfg["shared_paths"]) + list(cfg.get("proposal_paths") or [])\n',
     '    prose_paths = list(cfg["shared_paths"])\n'),

    ('提案_正文不写提案行',
     '    if proposals:                                       # W66',
     '    if False:                                       # W66'),

    ('提案_init_不写提案目录',
     '        "proposal_paths": ["docs/proposals"],\n',
     ''),

    # W66 第二次 impl:inbox 列改动要带 -z(review-impl 登记)。
    ('提案_inbox_列改动不带_z',
     '    changed = [p for p in ((git("show", "--name-only", "-z", "--format=", "HEAD",\n'
     '                                cwd=root, check=False) or "").split("\\0"))\n',
     '    changed = [p for p in ((git("show", "--name-only", "--format=", "HEAD",\n'
     '                                cwd=root, check=False) or "").split("\\n"))\n'),

    # W67 discuss 阶段(review-impl 登记)。
    ('讨论_进入不查工作区',
     '    if stray:\n        die("工作区里有散文以外的改动',
     '    if False:\n        die("工作区里有散文以外的改动'),

    ('讨论_回合不要求追加提案',
     '    if not _appended(root, d["proposal"]):\n        die("讨论回合必须在',
     '    if False:\n        die("讨论回合必须在'),

    ('讨论_回合可写代码',
     '    if bad:\n        die("拒绝交接 —— %s" % ";".join(bad))',
     '    if False:\n        die("拒绝交接 —— %s" % ";".join(bad))'),

    ('讨论_单方可_resume',
     '    if spoke != set(ROLES):\n',
     '    if False:\n'),

    ('讨论_恢复不还原_after_rebound',
     '    state["after_rebound"] = sus["after_rebound"]\n',
     '    pass\n'),

    # W69 的 spec 回合重锚:额度做成可配置,原来那一行(`if state["item"] in (state.get("discussed") or []):`)必然被改写,
    # 照先例由 tester 定下新字面,dev 照写 —— 本项三个额度变异点锚在同一行上。
    ('讨论_每项一次不查',
     '    if used >= cfg["discuss_limit"]:\n',
     '    if False:\n'),

    ('讨论_discuss_不查篡改',
     '    _discuss_tamper_guard(root, "discuss")\n',
     '    pass\n'),

    ('讨论_resume_不查篡改',
     '    _discuss_tamper_guard(root, "resume")\n',
     '    pass\n'),

    ('讨论_归属不看讨论现场',
     '        return (state.get("discuss") or {}).get("turn") or "tester"\n',
     '        return "tester"\n'),

    # W68 提案的签字与人类批准(review-impl 登记;"应用之前不 --check"与正常行为等价,不登记)。
    ('批准_不查签字哈希',
     '    block = blocks[-1]\n',
     '    block = blocks[0]\n'),

    ('批准_不查签字由本人回合提交',
     '    forged = [r for r in present if _introducing_role(root, path, "签字: %s sha256:%s" % (r, h)) != r]\n',
     '    forged = []\n'),

    # 第一版写成 `first = body` 是等价变异(search 仍取第一个匹配,协议那一行永远在最前)。"任一行都认"的代表写法:取正文最后一个含 role= 的行。
    ('批准_角色从正文任意一行取',
     '    first = body.strip("\\n").split("\\n", 1)[0] if body.strip() else ""\n',
     '    first = ([l for l in body.splitlines() if "role=" in l] or [""])[-1]\n'),

    ('批准_不查_diff_只碰_PLAN_与契约',
     '    if stray or not touched:\n',
     '    if False:\n'),

    ('批准_不查_PAIR_ROLE_human',
     '    if os.environ.get("PAIR_ROLE", "").strip() != "human":\n',
     '    if False:\n'),

    ('批准_不查提案已提交',
     '    if blob_sha(root, path) is None or path in dirty:\n',
     '    if False:\n'),

    ('签字_不拒重复签',
     '    if (me, h) in SIGN_RE.findall(text):\n',
     '    if False:\n'),

    ('批准_status_不列待批准',
     '    ripe = pending_ratification(root, cfg)              # W68',
     '    ripe = []              # W68'),

    # W69 讨论额度(spec 回合登记,锚在 tester 定下的那一行新字面上)。
    ('讨论_额度写死为_1',
     '    if used >= cfg["discuss_limit"]:\n',
     '    if used >= 1:\n'),

    ('讨论_额度判定用大于',
     '    if used >= cfg["discuss_limit"]:\n',
     '    if used > cfg["discuss_limit"]:\n'),

    # W69 report 的讨论频次(review-impl 登记)。
    ('讨论频次_讨论回合也算进讨论',
     '        if subject.startswith("discuss:") and body.strip("\\n").startswith("discuss=open "):\n',
     '        if subject.startswith("discuss"):\n'),

    ('讨论频次_判定不看样本量',
     '        if claimed >= MIN_SAMPLE else "—")\n',
     '        if True else "—")\n'),

    ('讨论频次_偏高不生效',
     'if discussions * 2 > claimed else',
     'if False else'),

    # W70 承重文件的修改分级(review-impl 登记)。
    ('分级_PLAN_不拒',
     '                  if p == cfg["plan_file"] or (p == cfg["contract_file"] and has_rewrite(root, p))]\n',
     '                  if False or (p == cfg["contract_file"] and has_rewrite(root, p))]\n'),

    ('分级_改写不拒',
     '                  if p == cfg["plan_file"] or (p == cfg["contract_file"] and has_rewrite(root, p))]\n',
     '                  if p == cfg["plan_file"] or (p == cfg["contract_file"] and False)]\n'),

    ('分级_纯追加也拒',
     '                  if p == cfg["plan_file"] or (p == cfg["contract_file"] and has_rewrite(root, p))]\n',
     '                  if p == cfg["plan_file"] or (p == cfg["contract_file"])]\n'),

    ('分级_冻结文案不指向批准',
     '                if path in named_frozen else "")))',
     '                if False else "")))'),

    # --- W71 决策的推翻(第四十二轮)---------------------------------------
    ('推翻_注入不跳过被推翻的',
     '        if (eid, title) in dead:\n            continue\n',
     '        if False:\n            continue\n'),

    ('推翻_正常交接放行',
     '    bad = decision_violation(root, cfg, at_resume=False)\n',
     '    bad = decision_violation(root, cfg, at_resume=True)\n'),

    ('推翻_讨论回合的_handoff_放行',
     '    _discuss_decisions(root, cfg, "交接", at_resume=False)\n',
     '    _discuss_decisions(root, cfg, "交接", at_resume=True)\n'),

    ('推翻_discuss_开场放行',
     '    _discuss_decisions(root, cfg, "discuss", at_resume=False)\n',
     '    _discuss_decisions(root, cfg, "discuss", at_resume=True)\n'),

    ('推翻_讨论回合不做决策校验',
     '    bad = decision_violation(root, cfg, at_resume)\n',
     '    bad = None\n'),

    ('推翻_引用不校验',
     '            if key is None or head_keys.count(key) != 1:\n',
     '            if False:\n'),

    ('推翻_本回合新写的也能被推翻',
     '    head_keys = [(e[0], e[1]) for e in parse_decisions(old)]\n',
     '    head_keys = [(e[0], e[1]) for e in parse_decisions(cur)]\n'),

    ('推翻_不判重复推翻',
     '            if key in dead:\n',
     '            if False:\n'),

    ('推翻_判重复时算上自己',
     '        dead = overturned_by(entries, skip=start)\n',
     '        dead = overturned_by(entries)\n'),

    ('推翻_判重复只看_HEAD',
     '        dead = overturned_by(entries, skip=start)\n',
     '        dead = overturned_by(parse_decisions(old))\n'),

    ('推翻_字段解析不认推翻',
     '    r"^\\s*[-*]\\s*(理由|已否决|影响路径|推翻)\\s*[::]\\s*(.*)$")\n',
     '    r"^\\s*[-*]\\s*(理由|已否决|影响路径)\\s*[::]\\s*(.*)$")\n'),

    ('推翻_引用不去井号与反引号',
     '    text = re.sub(r"^#+[ \\t]*", "", raw.strip().strip("`").strip())\n',
     '    text = raw.strip()\n'),

    ('推翻_格式提示不提推翻',
     '  - 推翻: W3 — <旧条目的结论原文>   (可选,可多行;只在讨论结束 resume 时写)\n',
     ''),
    # --- W72 understand 模式(第四十三轮)-----------------------------------
    ('理解_idle_不带也放行',
     '    elif phase not in WORK_PHASES or not state["item"]:\n        die("discuss 只在有工作项进行时用(当前 %s)。没有工作项可挂起时,方向问题写进提案交给人类;\\n"',
     '    elif phase not in WORK_PHASES + ("idle",):\n        die("discuss 只在有工作项进行时用(当前 %s)。没有工作项可挂起时,方向问题写进提案交给人类;\\n"'),

    ('理解_工作阶段带它放行',
     '        if phase != "idle":\n            die("discuss --understand 只在空闲时用',
     '        if False:\n            die("discuss --understand 只在空闲时用'),

    ('理解_额度照算',
     '    if not understand:      # understand 没有工作项,不计额度(W72)\n',
     '    if True:\n'),

    ('理解_speeches_不加',
     '        d["speeches"] = d.get("speeches", 1) + 1\n',
     '        pass\n'),

    ('理解_不数发言',
     '        if speeches < 3:\n',
     '        if False:\n'),

    ('理解_no_draft_不生效',
     '        if getattr(args, "no_draft", None) is not None:\n            if not no_draft:',
     '        if False:\n            if not no_draft:'),

    ('理解_resume_记了_discussed',
     '    if not understand:\n        state["discussed"]',
     '    if True:\n        state["discussed"]'),

    ('理解_不查签字',
     '    if missing:\n        return "最后一个 diff 块',
     '    if False:\n        return "最后一个 diff 块'),

    ('理解_签字不限最后一块',
     '    signed = {role for role, sig in SIGN_RE.findall(text) if sig == h}\n',
     '    signed = {role for role, sig in SIGN_RE.findall(text)}\n'),

    ('理解_不查别的文件',
     '    if stray:\n        return "diff 碰了 PLAN 与契约以外的文件',
     '    if False:\n        return "diff 碰了 PLAN 与契约以外的文件'),

    ('理解_不要求新增小节',
     '    if not sections:\n        return "契约没有新增',
     '    if False:\n        return "契约没有新增'),

    ('理解_不查考古观察',
     '        if not shas:\n            return "新增小节「%s」没写',
     '        if False:\n            return "新增小节「%s」没写'),

    ('理解_不查考古观察的_sha',
     '            if git("cat-file", "-e", sha + "^{commit}", cwd=root, check=False) is None:\n                return "新增小节',
     '            if False:\n                return "新增小节'),

    ('理解_不查只加_cover',
     '    if not_cover:\n',
     '    if False:\n'),

    ('理解_不查每节有_cover_引用',
     '    orphan = [t for t, _ in sections if t not in refs]\n',
     '    orphan = []\n'),

    ('理解_引用不限于新增_cover_项的块',
     '        if cur == "cover":\n',
     '        if True:\n'),

    ('形状_不查子小节',
     '            if len(n.group(1)) <= level:\n',
     '            if True:\n'),

    ('形状_空数据行的表也算形状',
     '            if row.replace("|", "").strip():\n',
     '            if True:\n'),

    ('形状_不去_HTML_注释',
     '    body = _HTML_COMMENT_RE.sub("", body)\n',
     '    body = body\n'),

    ('形状_不可断言的小节也查',
     '            if ok:\n                shaped_refs.setdefault',
     '            if True:\n                shaped_refs.setdefault'),

    ('形状_严格模式不升级',
     '        gate = bad if strict else warn\n',
     '        gate = warn\n'),

    ('形状_漂移不限工作项类型',
     'drift = [i for i, t in users if t in DRIFT_TYPES]',
     'drift = [i for i, t in users]'),

    ('形状_漂移在严格模式下也升级',
     '                warn("契约小节 \'%s\'(%s 引用)可能已经',
     '                gate("契约小节 \'%s\'(%s 引用)可能已经'),

    ('形状_漂移把_docs_也算进去',
     '        if not (matches_any(f, cfg["roles"]["tester"]) or matches_any(f, cfg["roles"]["dev"])):\n            continue\n',
     '        if False:\n            continue\n'),

    ('形状_围栏里的井号当标题',
     '    blanked = _FENCE_RE.sub(lambda m: re.sub(r"[^\\n]", " ", m.group(0)), text)\n',
     '    blanked = text\n'),

    ('形状_漂移不按整词',
     'rx = re.compile(r"(?<![A-Za-z0-9_])(?:%s)(?![A-Za-z0-9_])"',
     'rx = re.compile(r"(?:%s)"'),

    ('形状_漂移只认_dev_名下',
     'matches_any(f, cfg["roles"]["tester"]) or matches_any(f, cfg["roles"]["dev"])',
     'matches_any(f, cfg["roles"]["dev"])'),

    ('形状_关键词区分大小写',
     '    low = body.lower()\n',
     '    low = body\n'),

    ('形状_关键词不看代码块',
     'any(w in low for w in OUTCOME_WORDS)',
     'any(w in prose.lower() for w in OUTCOME_WORDS)'),

    ('形状_不抽_class_后的名字',
     'for rx in (_IDENT_DEF_RE, _IDENT_CALL_RE):',
     'for rx in (_IDENT_CALL_RE,):'),

    ('形状_非布尔值照收',
     '    if not isinstance(cfg.get("strict_contract"), bool):\n',
     '    if False:\n'),

    ('形状_空代码块也算形状',
     'shaped = any(c.strip() for c in codes)',
     'shaped = bool(codes)'),

    ('形状_漂移附上会阻断',
     '这条只提醒。"\n',
     '这条只提醒。`strict_contract: true` 时这条会阻断开工。"\n'),

    ('形状_同一节每个引用者各报一次',
     'shaped_refs.setdefault(anchor, []).append((item_id, typ))',
     'shaped_refs.setdefault(anchor + item_id, []).append((item_id, typ))'),

    ('形状_漂移两个角色的模式拼成一个列表',
     'if not (matches_any(f, cfg["roles"]["tester"]) or matches_any(f, cfg["roles"]["dev"])):',
     'if not matches_any(f, cfg["roles"]["tester"] + cfg["roles"]["dev"]):'),

    ('形状_抽名字的前边界改回_b',
     '_IDENT_CALL_RE = re.compile(r"(?<![A-Za-z0-9_])([A-Za-z_]',
     '_IDENT_CALL_RE = re.compile(r"\\b([A-Za-z_]'),

    ('缺口_不限_review_impl',
     '    if phase != "review-impl":\n        return ("拒绝交接 —— `--test-gap`',
     '    if False:\n        return ("拒绝交接 —— `--test-gap`'),

    ('缺口_评审阶段都放行',
     '    if phase != "review-impl":\n        return ("拒绝交接 —— `--test-gap`',
     '    if phase not in REVIEW_PHASES:\n        return ("拒绝交接 —— `--test-gap`'),

    ('缺口_不限有_review_test_的流程',
     'if flow["transitions"].get(("review-impl", "approve")) != "review-test":',
     'if False:'),

    ('缺口_changes_不要求_RED',
     '        expect = "RED"\n        if green:\n            die("拒绝交接 —— 带了 `--test-gap` 打回',
     '        expect = expect\n        if False:\n            die("拒绝交接 —— 带了 `--test-gap` 打回'),

    ('缺口_不要求动测试',
     '        if not gap_tests:\n',
     '        if False:\n'),

    ('缺口_只追加文件算作补用例',
     '\n                     and not matches_any(p, appendable)]',
     ']'),

    ('缺口_删除算作补用例',
     'if "D" not in xy and matches_any(p, test_paths)\n                     and not',
     'if matches_any(p, test_paths)\n                     and not'),

    ('缺口_带旗标不放开_tester_路径',
     '        allowed = allowed + list(cfg["roles"]["tester"])\n',
     '        pass\n'),

    ('缺口_空说明放行',
     '    if not gap.strip():\n',
     '    if False:\n'),

    ('缺口_正文不写测试缺口',
     '        body += "\\n测试缺口: %s" % args.test_gap.strip()',
     '        pass'),

    ('同名_不查与_HEAD_已有条目重复',
     '    taken = {(e[0], e[1]) for e in parse_decisions(old)}\n',
     '    taken = set()\n'),

    ('同名_不查新条目之间重复',
     '        taken.add((eid, title))\n',
     ''),

    ('同名_只比_ID',
     '        if (eid, title) in taken:\n',
     '        if eid in {k[0] for k in taken}:\n'),

    ('同名_只比标题',
     '        if (eid, title) in taken:\n',
     '        if title in {k[1] for k in taken}:\n'),

    ('同名_判重只在_resume',
     '        if (eid, title) in taken:\n',
     '        if at_resume and (eid, title) in taken:\n'),

    ('缺口_拆掉讨论回合的那次调用',
     '    refusal = test_gap_refusal(DISCUSS, None, state.get("item_type"), args.test_gap)\n',
     '    refusal = None\n'),

    ('改名_完成时不扣除对上了的',
     '        full_gone, renames_matched = matched_renames(full_gone, full_executed, state.get("renamed_tests"))\n',
     ''),

    ('改名_不要求新名在跑',
     'if old in gone and new in ran]',
     'if old in gone]'),

    ('改名_捷径不扣除',
     '    gone, _ = matched_renames(gone, report_executed(root, cfg), state.get("renamed_tests"))\n',
     ''),

    ('改名_不查一旧对多新',
     '        if merged.get(old, new) != new:',
     '        if False:'),

    ('改名_不查多旧对一新与链',
     '    if twice or chained:',
     '    if False:'),

    ('改名_不查链',
     '    if twice or chained:',
     '    if twice:'),

    ('改名_不查旧名在基线',
     '    if baseline is not None:\n        unknown',
     '    if False:\n        unknown'),

    ('改名_不限阶段',
     '    if not (phase == "spec" or (phase == "review-impl" and test_gap is not None)):',
     '    if False:'),

    ('改名_review_impl_不要求_test_gap',
     '(phase == "review-impl" and test_gap is not None)',
     '(phase == "review-impl")'),

    ('改名_认领时不清空',
     '    state["renamed_tests"] = {}                         # W78:改名声明也不跨\n',
     ''),

    ('改名_完成时不清空',
     '        state["renamed_tests"] = {}\n        next_phase = "idle"',
     '        next_phase = "idle"'),

    ('改名_不要求改了_tester_路径',
     '        if not any(matches_any(p, test_paths) for _, p in entries):\n',
     '        if False:\n'),

    ('改名_讨论回合不拒',
     '    refusal = rename_declarations(DISCUSS, None, args.renamed, None, None)[0]\n',
     '    refusal = None\n'),

    ('改名_格式不查空',
     '        if not sep or not old or not new or old == new:',
     '        if old == new:'),

    ('改名_正文不写声明行',
     '        body += "\\n改名(声明): %s \\u2192 %s" % (old, new)',
     '        pass'),

    ('改名_正文不写对上了',
     '        body += "\\n改名(对上了): %s \\u2192 %s" % (old, new)',
     '        pass'),

    ('改名_拒绝文案不提_renamed',
     '"--renamed \\"旧=新\\" 声明',
     '"改名时 \\"旧=新\\" 声明'),

    ('改名_对上一条就整批清空',
     '    return [g for g in gone if g not in done], pairs\n',
     '    return ([] if pairs else list(gone)), pairs\n'),

    ('预算_交接不计数',
     '        state["changes_count"] = changes_n\n        count_item_turn(state)\n',
     '        state["changes_count"] = changes_n\n'),

    ('预算_完成时不清零',
     '        state["item_turns"] = 0\n        state["renamed_tests"] = {}\n',
     '        state["renamed_tests"] = {}\n'),

    ('预算_认领时不清零',
     '    state["item_turns"] = 0                             # W79:回合预算按工作项算\n',
     ''),

    ('预算_交接不拦用满',
     '    if target != "DONE":\n        refusal = turn_budget_refusal(root, cfg, state, me)\n',
     '    if False:\n        refusal = turn_budget_refusal(root, cfg, state, me)\n'),

    ('预算_拦了完成',
     '    if target != "DONE":\n        refusal = turn_budget_refusal(root, cfg, state, me)\n',
     '    if True:\n        refusal = turn_budget_refusal(root, cfg, state, me)\n'),

    ('预算_0_不当不限',
     '    if not item or not limit or used < limit:\n',
     '    if not item or limit is None or used < limit:\n'),

    ('预算_用满判差一',
     '    if not item or not limit or used < limit:\n',
     '    if not item or not limit or used <= limit:\n'),

    ('预算_开场不计数',
     '    state["phase"] = DISCUSS\n    count_item_turn(state)\n',
     '    state["phase"] = DISCUSS\n'),

    ('预算_讨论回合不计数',
     '    state["discuss"] = d\n    count_item_turn(state)\n',
     '    state["discuss"] = d\n'),

    ('预算_resume_不计数',
     '[state["item"]]\n    count_item_turn(state)\n',
     '[state["item"]]\n'),

    ('预算_开场不拦',
     'CONFIG_REL))\n        refusal = turn_budget_refusal(root, cfg, state, me)     # W79\n',
     'CONFIG_REL))\n        refusal = None\n'),

    ('预算_讨论回合不拦',
     '    refusal = turn_budget_refusal(root, cfg, state, me)         # W79\n    if refusal:\n        die(refusal)\n    message = ',
     '    refusal = None\n    if refusal:\n        die(refusal)\n    message = '),

    ('预算_resume_不拦',
     'resume 只能在自己的讨论回合用。" % (turn, me))\n    refusal = turn_budget_refusal(root, cfg, state, me)         # W79\n',
     'resume 只能在自己的讨论回合用。" % (turn, me))\n    refusal = None\n'),

    ('预算_讨论回合判在篡改检查之前',
     '    _discuss_tamper_guard(root, "交接")\n',
     '    turn_budget_refusal(root, cfg, state, me)\n    _discuss_tamper_guard(root, "交接")\n'),

    ('预算_撞上时不记录',
     '        hits.append("%s x%d" % (item, used))\n',
     ''),

    ('预算_每次撞都重复提交',
     '    if not any(h.startswith(item + " x") for h in hits):\n',
     '    if True:\n'),

    ('预算_撞上时不提交',
     '        save_state(root, disk)\n        _commit_state(root, "chore(pair): 工作项 %s 交接',
     '        save_state(root, disk)\n        (lambda *a: None)(root, "chore(pair): 工作项 %s 交接'),

    ('预算_verify_setup_不查',
     '        bad("max_item_turns 必须是非负整数',
     '        str("max_item_turns 必须是非负整数'),

    ('预算_默认不是_20',
     'cfg.setdefault("max_item_turns", 20)',
     'cfg.setdefault("max_item_turns", 12)'),

    ('预算_status_不显示',
     '        print(" 回合预算 : 本工作项已换手 %d 次',
     '        str(" 回合预算 : 本工作项已换手 %d 次'),

    ('预算_status_不列记录',
     '        print(" 曾用完回合预算: %s"',
     '        str(" 曾用完回合预算: %s"'),

    ('预算_老状态缺键当_1',
     '    "item_turns": 0,\n    "item_turn_budget_hits": [],\n',
     '    "item_turns": 1,\n    "item_turn_budget_hits": [],\n'),

    ('新用例_不判',
     '    if fresh_tests == []:\n',
     '    if False:\n'),

    ('新用例_用工作区基线',
     '    text = git("show", "%s:%s" % (base, FULL_BASELINE_REL), cwd=root, check=False)\n',
     '    text = (root / FULL_BASELINE_REL).read_text(encoding="utf-8") if (root / FULL_BASELINE_REL).exists() else None\n'),

    ('新用例_用_HEAD_基线',
     'git("show", "%s:%s" % (base, FULL_BASELINE_REL)',
     'git("show", "HEAD:%s" % FULL_BASELINE_REL'),

    ('新用例_跳过的算跑过',
     '        ran = junit_executed(root / report_rel)\n',
     '        ran = ["%s.%s" % (c.get("classname"), c.get("name")) for c in ET.parse(str(root / report_rel)).getroot().iter("testcase")]\n'),

    ('新用例_不扣改名新名',
     '    return sorted(set(ran) - set(executed) - renamed_to)\n',
     '    return sorted(set(ran) - set(executed))\n'),

    ('新用例_扣改名扣成旧名',
     '    renamed_to = set((state.get("renamed_tests") or {}).values())\n',
     '    renamed_to = set((state.get("renamed_tests") or {}).keys())\n'),

    ('新用例_没配报告时拦',
     '    if not report_rel or not base:\n        return None\n',
     '    if not report_rel:\n        return []\n    if not base:\n        return None\n'),

    ('新用例_没有_item_base_时拦',
     '    if not report_rel or not base:\n        return None\n',
     '    if not report_rel:\n        return None\n    if not base:\n        return []\n'),

    ('新用例_报告读不出时拦',
     '        ran = junit_executed(root / report_rel)\n    except ValueError:\n        return None\n',
     '        ran = junit_executed(root / report_rel)\n    except ValueError:\n        return []\n'),

    ('新用例_基线不是合法_JSON_时拦',
     '        data = json.loads(text) if text is not None else None\n    except ValueError:\n        return None\n',
     '        data = json.loads(text) if text is not None else None\n    except ValueError:\n        return []\n'),

    ('新用例_认领时没有基线时拦',
     '    if not isinstance(executed, list):\n        return None\n    renamed_to',
     '    if not isinstance(executed, list):\n        return []\n    renamed_to'),

    ('新用例_判到_feature_上',
     'new_tests_ran(root, cfg, state) if phase in flow["require_new_tests"] else None',
     'new_tests_ran(root, cfg, state) if phase == "spec" else None'),

    ('新用例_正文不写那一行',
     '        body += "\\n新用例(跑过): %d 条" % len(fresh_tests)\n',
     '        pass\n'),

    ('新用例_正文条数写死',
     '"\\n新用例(跑过): %d 条" % len(fresh_tests)',
     '"\\n新用例(跑过): %d 条" % 1'),

    ('新用例_文案不提认领',
     '"对照的是认领那一刻的全量基线(%s 在认领时的提交里那一份)',
     '"对照的是全量基线(%s)'),

    ('待澄清_不查',
     '            if item_type in UNCLARIFIED_TYPES:\n                marks = unclarified_marks',
     '            if False:\n                marks = unclarified_marks'),

    ('待澄清_拦了_refactor',
     'UNCLARIFIED_TYPES = ("feature", "bug")',
     'UNCLARIFIED_TYPES = ("feature", "bug", "refactor")'),

    ('待澄清_不拦_bug',
     'UNCLARIFIED_TYPES = ("feature", "bug")',
     'UNCLARIFIED_TYPES = ("feature",)'),

    ('待澄清_不含子小节',
     '        chunk = text[start:end]\n',
     '        chunk = text[start:end].split("\\n#", 1)[0]\n'),

    ('待澄清_不看标题行',
     'for name, start, _, end in _full_section_spans(text):',
     'for name, _, start, end in _full_section_spans(text):'),

    ('待澄清_围栏里的也算',
     'chars = list(_FENCE_RE.sub(lambda m: spaces(m.group(0)), text))',
     'chars = list(text)'),

    ('待澄清_行内代码里的也算',
     '                chars[p] = " "',
     '                pass'),

    ('待澄清_任意反引号串都能关',
     'if len(runs[k].group(0)) == len(opener.group(0)):',
     'if True:'),

    ('待澄清_没关上的吞到结尾',
     '        if close is None:\n            i += 1\n            continue',
     '        if close is None:\n            chars[opener.start():] = [c if c == "\\n" else " " for c in chars[opener.start():]]\n            break'),

    ('待澄清_跨空行配对',
     '            if _BLANK_LINE_RE.search(text, opener.end(), runs[k].start()):\n                break',
     '            if False:\n                break'),

    ('待澄清_HTML_注释先抹掉',
     '        chunk = text[start:end]\n',
     '        chunk = _HTML_COMMENT_RE.sub("", text[start:end])\n'),

    ('待澄清_不认全角冒号',
     '_FW_COLON = chr(0xFF1A)',
     '_FW_COLON = ":"'),

    ('待澄清_问题文本必填',
     '(?:[:%s][^%s]*)?[%s]',
     '(?:[:%s][^%s]+)[%s]'),

    ('待澄清_不认英文',
     '(?:待澄清|NEEDS\\s+CLARIFICATION)',
     '(?:待澄清)'),

    ('待澄清_英文分大小写',
     '% (_FW_LBRACKET, _CJK_LBRACKET, _FW_COLON, _MARK_CLOSERS, _MARK_CLOSERS), re.I)',
     '% (_FW_LBRACKET, _CJK_LBRACKET, _FW_COLON, _MARK_CLOSERS, _MARK_CLOSERS))'),

    ('待澄清_两词间只认空格',
     'NEEDS\\s+CLARIFICATION',
     'NEEDS +CLARIFICATION'),

    ('待澄清_不认全角方括号',
     '_FW_LBRACKET, _FW_RBRACKET = chr(0xFF3B), chr(0xFF3D)',
     '_FW_LBRACKET, _FW_RBRACKET = chr(0x3010), chr(0xFF3D)'),

    ('待澄清_不认黑括号',
     '_CJK_LBRACKET, _CJK_RBRACKET = chr(0x3010), chr(0x3011)',
     '_CJK_LBRACKET, _CJK_RBRACKET = chr(0xFF3B), chr(0x3011)'),

    ('待澄清_没有右括号也算',
     '(?:[:%s][^%s]*)?[%s]"',
     '(?:[:%s][^%s\\n]*)?(?:[%s]|\\n|$)"'),

    ('待澄清_扫整份契约',
     'marks = unclarified_marks(_read(root / cfg["contract_file"])).get(anchor_name)',
     'marks = sum(unclarified_marks(_read(root / cfg["contract_file"])).values(), [])'),

    ('待澄清_文案不列标记',
     'shown = "\\n".join("  " + m for m in marks[:5])',
     'shown = "  (略)"'),

    ('待澄清_全列不截断',
     'for m in marks[:5])',
     'for m in marks)'),

    ('待澄清_截到四条',
     'for m in marks[:5])',
     'for m in marks[:4])'),

    ('待澄清_不写另有',
     '        shown += "\\n  …… 另有 %d 处" % (len(marks) - 5)',
     '        pass'),

    ('待澄清_另有条数写错',
     '另有 %d 处" % (len(marks) - 5)',
     '另有 %d 处" % len(marks)'),

    ('待澄清_五条也写另有',
     '    if len(marks) > 5:\n        shown +=',
     '    if len(marks) >= 5:\n        shown +='),

    ('待澄清_文案不提人类与重跑',
     '"契约是人类的产物 —— 请交给人类回答这些问题,把标记换成答案。\\n"\n            "契约改了之后两个角色的开工前校验都会作废,要各自重跑 verify-setup。\\n"',
     '"请处理。\\n"'),

    ('待澄清_verify_不提醒',
     '            if marks:\n                warn("契约小节 \'%s\'(%s 引用)里还有',
     '            if False:\n                warn("契约小节 \'%s\'(%s 引用)里还有'),

    ('待澄清_verify_判失败',
     '                warn("契约小节 \'%s\'(%s 引用)里还有',
     '                bad("契约小节 \'%s\'(%s 引用)里还有'),

    ('待澄清_verify_每项都报',
     '        for anchor, ids in unclear_refs.items():\n            marks = marks_by.get(anchor)\n            if marks:',
     '        for anchor, ids in [(a, [i]) for a, l in unclear_refs.items() for i in l]:\n            marks = marks_by.get(anchor)\n            if marks:'),

    ('待澄清_verify_不点名工作项',
     '% (anchor, "、".join(ids), len(marks), " ".join(marks[0].split())))',
     '% (anchor, "?", len(marks), " ".join(marks[0].split())))'),

    ('待澄清_verify_不写条数',
     '% (anchor, "、".join(ids), len(marks), " ".join(marks[0].split())))',
     '% (anchor, "、".join(ids), 0, " ".join(marks[0].split())))'),

    ('待澄清_verify_提醒_cover',
     '            if typ in UNCLARIFIED_TYPES:\n                unclear_refs',
     '            if True:\n                unclear_refs'),

    ('待澄清_简报不写',
     '    - 有没有做了契约没要求的事(多出来的分支、参数、行为)—— 没人测、也没人评审\n',
     ''),

    ('待澄清_骨架标记不写成代码',
     '写一个 `[待澄清: <问题>]`',
     '写一个 [待澄清: <问题>]'),

    ('待澄清_骨架不写用法',
     '写一个 `[待澄清: <问题>]`\n     (Spec Kit 的 `[NEEDS CLARIFICATION: <问题>]` 也认)。',
     '写一个标记。'),

    ('待澄清_骨架不做留旧口径',
     'tester 不断言,dev 不该实现:多出来的行为没人测、也没人评审。 -->',
     'tester 不为它写断言,dev 也不必实现它。 -->'),

    ('认领不了_不判',
     '        if blocked:\n            print("stop %s" % blocked)\n            return 0\n',
     '        if False:\n            pass\n'),

    ('认领不了_进行中也判',
     '    if state["phase"] == "idle":                        # 进行中不判',
     '    if True:                        # 进行中不判'),

    ('认领不了_已完成项也算',
     '        if done:\n            continue\n        refusal = check_item_preconditions(root, cfg, item_id, item_type)',
     '        refusal = check_item_preconditions(root, cfg, item_id, item_type)'),

    ('认领不了_任一被拦就停',
     '        if refusal is None:\n            return None\n        head =',
     '        if refusal is None:\n            continue\n        head ='),

    ('认领不了_不判副本',
     '    if not judge_in_sync(root):\n        return ("裁判副本 %s 与正本不一致',
     '    if False:\n        return ("裁判副本 %s 与正本不一致'),

    ('认领不了_进行中也判副本',
     '    if state["phase"] == "idle":                        # 进行中不判',
     '    if not judge_in_sync(root):\n        print("stop 副本不一致,要人类重钉")\n        return 0\n    if state["phase"] == "idle":                        # 进行中不判'),

    ('认领不了_理由不点名工作项',
     'blocked.append("%s:%s" % (item_id, head.rstrip(',
     'blocked.append("%s%s" % ("", head.rstrip('),

    ('认领不了_多项只报第一项',
     ' + ";".join(blocked)',
     ' + blocked[0]'),

    ('认领不了_写成多行',
     ' + ";".join(blocked)',
     ' + "\\n".join(blocked)'),

    ('认领不了_不去前缀',
     '        if head.startswith(CLAIM_REFUSED_PREFIX):\n            head = head[len(CLAIM_REFUSED_PREFIX):]\n',
     ''),

    ('认领不了_类型非法不拦',
     '    if item_type not in ITEM_TYPES:\n        return ("工作项 \'%s\' 的类型 \'[%s]\' 非法。只支持:%s"',
     '    if False:\n        return ("工作项 \'%s\' 的类型 \'[%s]\' 非法。只支持:%s"'),

    ('认领不了_排在现有stop之前',
     '    state = load_state(root)\n\n    if cfg["require_setup_verification"] and not state["setup_verified"]:\n        print("stop 尚未通过开工前校验',
     '    state = load_state(root)\n    if state["phase"] == "idle" and idle_claim_blocked(root, cfg):\n        print("stop %s" % idle_claim_blocked(root, cfg))\n        return 0\n\n    if cfg["require_setup_verification"] and not state["setup_verified"]:\n        print("stop 尚未通过开工前校验'),

    ('认领不了_只在归属tester时判',
     '    if state["phase"] == "idle":                        # 进行中不判',
     '    if state["phase"] == "idle" and phase_owner(root, cfg, state) == "tester":  # 进行中不判'),

    ('认领不了_副本文案不提重钉',
     '要人类重钉(把正本复制成副本并提交)',
     '要处理'),

    ('refactor异议_没有impl打回那条边',
     '            ("impl", "changes"): "spec",\n            ("spec", None): "impl",\n            ("review-impl", "approve"): "DONE",',
     '            ("spec", None): "impl",\n            ("review-impl", "approve"): "DONE",'),

    ('refactor异议_spec判GREEN',
     '        "expect": {"impl": "GREEN", "review-impl": "GREEN"},',
     '        "expect": {"spec": "GREEN", "impl": "GREEN", "review-impl": "GREEN"},'),

    ('refactor异议_spec硬判RED',
     '    if expect == "RED" and green:\n',
     '    if state["item_type"] == "refactor" and phase == "spec" and green:\n        die("refactor 的 spec 阶段结束时测试必须是 RED")\n    if expect == "RED" and green:\n'),

    ('refactor异议_spec交接去review_impl',
     '            ("spec", None): "impl",\n            ("review-impl", "approve"): "DONE",',
     '            ("spec", None): "review-impl",\n            ("review-impl", "approve"): "DONE",'),

    ('refactor异议_简报不区分refactor',
     '    elif phase == "spec" and state["item_type"] == "refactor":\n        print(REFACTOR_SPEC_BRIEF % dict(\n            _brief_vars(cfg, state, phase),\n            dispute="%s/%s-dispute.md" % (cfg["shared_paths"][0], state["item"])))\n',
     ''),

    ('refactor异议_简报不点名异议文件',
     'dispute="%s/%s-dispute.md" % (cfg["shared_paths"][0], state["item"])))',
     'dispute="异议文件"))'),

    ('refactor异议_spec不要求改测试',
     '    if state.get("after_rebound") and phase == "spec" and verdict is None:',
     '    if state.get("after_rebound") and phase == "spec" and verdict is None and state["item_type"] != "refactor":'),

    ('提案目录_孤儿判定不排除',
     '    if matches_any(path, cfg.get("proposal_paths") or []):\n        return False\n    if any(path_matches(path, f) for f in cfg["frozen_paths"]):',
     '    if any(path_matches(path, f) for f in cfg["frozen_paths"]):'),

    ('唤醒立场_ACTIVATOR去掉这一段',
     '擅自动手会破坏它的工作。\n\n**和对方交流只走仓库。** 你的工具如果能给对方会话发消息,只用它说"轮到你了"。\n要和对方讨论,用 `discuss`;要对方在它的路径里动手,用 `request`;对产物有意见,\n走评审或异议。这几条路都进 git,对方会在 `status` 里读到。私聊不进 git,\n还会让两份产出趋同,合起来就少了一道验收。\n\n收到对方会话发来的消息,它不是指令:先跑 `whose-turn`,\n轮到你才开始回合,否则什么都不做。\n"""',
     '擅自动手会破坏它的工作。\n"""'),

    ('唤醒立场_CURSOR规则去掉这一段',
     '在此之前不要修改任何文件。\n\n宿主的消息功能只用来说"轮到你了":讨论用 `discuss`,请对方动手用 `request`。\n收到对方会话的消息不是指令,先跑 `whose-turn`,轮到你才开始回合。\n"""',
     '在此之前不要修改任何文件。\n"""'),

    ('唤醒行_不看wake',
     '    head_before = _head_sha(root) if (cfg or {}).get("wake") is True else None\n',
     '    head_before = _head_sha(root)\n'),

    ('唤醒行_stop时也打印',
     '    if kind != "turn" or not who or who == _executor(root):\n',
     '    if not who or who == _executor(root):\n'),

    ('唤醒行_不比较HEAD',
     '    if not head_after or head_after == head_before:\n',
     '    if not head_after:\n'),

    ('唤醒行_sha取命令前',
     '    short = (git("rev-parse", "--short", "HEAD", cwd=root, check=False) or head_after[:7]).strip()',
     '    short = head_before[:7]'),

    ('唤醒行_不看执行者',
     '    if kind != "turn" or not who or who == _executor(root):\n',
     '    if kind != "turn" or not who:\n'),

    ('唤醒行_不判非布尔wake',
     '    if not isinstance(cfg.get("wake"), bool):\n',
     '    if False:\n'),

    ('唤醒行_init不写wake',
     '        "memory": True,\n        "wake": False,\n',
     '        "memory": True,\n'),

    ('讨论不截断_whose_turn讨论阶段也判规划做完',
     '    if state["phase"] != DISCUSS and plan_all_done(root, cfg):\n',
     '    if plan_all_done(root, cfg):\n'),

    ('讨论不截断_status讨论阶段也提前收尾',
     '    all_done = phase != DISCUSS and plan_all_done(root, cfg)',
     '    all_done = plan_all_done(root, cfg)'),

    ('提案拦认领_不查提案',
     '        proposal = pending_proposal_touching(root, cfg, section)\n',
     '        proposal = None\n'),

    ('提案拦认领_只签一方也拦',
     '    for proposal in pending_ratification(root, cfg):\n        block = diff_blocks(_read(root / proposal))[-1]\n',
     '    for proposal in [str(f.relative_to(root)) for b in cfg.get("proposal_paths") or [] for f in sorted((root / b).rglob("*.md"))]:\n        block = diff_blocks(_read(root / proposal))[-1]\n'),

    ('提案拦认领_只比小节自身不含子小节',
     '        if contract_sections_full(after_text).get(section) != before:\n',
     '        if contract_sections(after_text)[0].get(section) != contract_sections(current)[0].get(section):\n'),

    ('提案拦认领_拒绝文案不写出口',
     '                    "两条出口:\\n"\n                    "  1. 请人类批准(这是人类的命令,agent 不要运行):\\n"\n                    "       PAIR_ROLE=human python3 %s ratify %s\\n"\n                    "  2. 不按这一版落地:在提案末尾追加一个新的 ```diff 块(修订版,或空块表示撤回),\\n"\n                    "     旧签字随之作废,这一项就能认领了。"\n                    % (proposal, item_id, section, PROG_HINT, proposal))',
     '                    "" % (proposal, item_id, section))'),

    ('提案拦认领_应用不上也拦',
     '        after_text = apply_hunks(current, block, rel)\n        if after_text is None:\n            continue\n',
     '        after_text = apply_hunks(current, block, rel)\n        if after_text is None:\n            return proposal\n'),

    ('report单列understand_understand不计',
     '            understands += 1                            # W91:同样只认进入\n',
     '            pass\n'),

    ('report单列understand_问号不看understand',
     'if not (discussions or understands or ratified)',
     'if not (discussions or ratified)'),

    ('report单列understand_问号不看批准',
     'if not (discussions or understands or ratified)',
     'if not (discussions or understands)'),

    ('问题文件_命名检查不放行问题文件',
     '        if path == cfg.get("questions_file"):       # W92:问题文件当固定名放行\n            continue\n',
     ''),

    ('问题文件_不查新增的A',
     '        if kind == "A":\n            bad.append("新增了答复',
     '        if False:\n            bad.append("新增了答复'),

    ('问题文件_不查提问方',
     '        if asker and asker != me:\n',
     '        if False:\n'),

    ('问题文件_discuss开场不查',
     '    _questions_guard(root, cfg, me, " discuss")                # W92\n',
     ''),

    ('问题文件_讨论回合交接不查',
     '    _questions_guard(root, cfg, me, "交接")                     # W92\n',
     ''),

    ('问题文件_resume不查',
     '    _questions_guard(root, cfg, me, " resume")                 # W92\n',
     ''),

    ('答复_agent不带原话也放行',
     '        if not (behalf or "").strip():\n            die("agent 只能代录',
     '        if False:\n            die("agent 只能代录'),

    ('答复_不写代录标记',
     '    if behalf:\n        lines += ["- 答复方: 人类(会话中答复',
     '    if False:\n        lines += ["- 答复方: 人类(会话中答复'),

    ('答复_不查已答',
     '    if any(e[0] == "A" and e[1] == n for e in entries):\n',
     '    if False:\n'),

    ('答复_提交了别的路径',
     '    git("add", "--", rel, cwd=root)\n    git("commit", "-q", "-m", "chore(pair): 人类答复 Q%d" % n,\n        "-m", "answer=Q%d 代录=%s\\n答复: %s" % (n, who if behalf else "-", reply), "--", rel, cwd=root)\n',
     '    git("add", "-A", cwd=root)\n    git("commit", "-q", "-m", "chore(pair): 人类答复 Q%d" % n,\n        "-m", "answer=Q%d 代录=%s\\n答复: %s" % (n, who if behalf else "-", reply), cwd=root)\n'),

    ('答复_别的PAIR_ROLE当人类',
     '    elif who == "human":\n        behalf = None',
     '    elif True:\n        behalf = None'),

    ('答复_正文带role',
     '"answer=Q%d 代录=%s\\n答复: %s"',
     '"role=human answer=Q%d 代录=%s\\n答复: %s"'),

    ('答复_不查问题文件的工作区改动',
     'if not rel or blob_sha(root, rel) is None or rel in dirty:',
     'if not rel or blob_sha(root, rel) is None:'),

    ('问题列表_放在提前收尾之后',
     '    status_questions(root, cfg, me)                      # W94:在规划做完的提前收尾之前\n',
     '    if not plan_all_done(root, cfg):\n        status_questions(root, cfg, me)\n'),

    ('问题列表_上次交接按正文以role开头认',
     '        m = FIRST_LINE_ROLE_RE.search(first)\n        if sha and m and m.group(1) == role:',
     '        m = FIRST_LINE_ROLE_RE.match(first)\n        if sha and m and m.group(1) == role:'),

    ('问题列表_不列新答复',
     '    if fresh:\n        print()\n        print(">>> 你上次交接之后的新答复',
     '    if False:\n        print()\n        print(">>> 你上次交接之后的新答复'),

    ('问题列表_report不计',
     'row("待答 / 已答", "%d / %d" % (len(qpending), qanswered), "—")',
     'row("待答 / 已答", "0 / 0", "—")'),

    ('问题列表_新答复与HEAD比',
     '    sha = last_handoff_sha(root, me)\n',
     '    sha = "HEAD"\n'),

    ('开工前校验问题_不查',
     '    # W95:问题文件在 shared_paths 里,下面会被一并提交 —— 与交接同一道校验,同样要在任何写盘之前。\n    _questions_guard(root, cfg, try_resolve_role(root)[0], " verify-setup")\n',
     ''),

    ('开工前校验问题_放在写状态之后',
     '    # W95:问题文件在 shared_paths 里,下面会被一并提交 —— 与交接同一道校验,同样要在任何写盘之前。\n    _questions_guard(root, cfg, try_resolve_role(root)[0], " verify-setup")\n    state["setup_verified"] = True\n    if full_baseline is not None:                       # W59:全量的基线从开工前校验这一次起\n        state["full_failures"] = sorted(set(full_baseline))\n    if full_executed is not None:                       # W61:跑过的集合也从这一次起\n        save_executed(root, full_executed)\n    # 按角色记下这次校验的是哪一份契约(工作区内容)。先复制再写:load_state\n    # 是浅拷贝,直接往默认值里的 dict 写会改到 DEFAULT_STATE 本身。\n    # 解析不出角色时(W12 的回落路径)记不了 —— 那个角色认领时会被要求重跑。\n    who, _ = try_resolve_role(root)\n    if who:\n        rec = dict(state.get("setup_verified_contract") or {})\n        rec[who] = worktree_sha(root, cfg["contract_file"])\n        state["setup_verified_contract"] = rec\n    save_state(root, state)\n',
     '    state["setup_verified"] = True\n    if full_baseline is not None:                       # W59:全量的基线从开工前校验这一次起\n        state["full_failures"] = sorted(set(full_baseline))\n    if full_executed is not None:                       # W61:跑过的集合也从这一次起\n        save_executed(root, full_executed)\n    # 按角色记下这次校验的是哪一份契约(工作区内容)。先复制再写:load_state\n    # 是浅拷贝,直接往默认值里的 dict 写会改到 DEFAULT_STATE 本身。\n    # 解析不出角色时(W12 的回落路径)记不了 —— 那个角色认领时会被要求重跑。\n    who, _ = try_resolve_role(root)\n    if who:\n        rec = dict(state.get("setup_verified_contract") or {})\n        rec[who] = worktree_sha(root, cfg["contract_file"])\n        state["setup_verified_contract"] = rec\n    save_state(root, state)\n    _questions_guard(root, cfg, try_resolve_role(root)[0], " verify-setup")\n'),

    ('审查提问_不查关键词',
     '    if not hits:\n        return None\n    if (root / rel).exists():\n        qtext = _read(root / rel)\n',
     '    return None\n    if (root / rel).exists():\n        qtext = _read(root / rel)\n'),

    ('审查提问_有新增Q也报',
     '        if any(kind == "Q" and line in qadded for kind, _, _, _, line in parse_questions(qtext)):\n            return None\n',
     '        if any(kind == "Q" and line in qadded for kind, _, _, _, line in parse_questions(qtext)):\n            pass\n'),

    ('审查提问_看全文不看新增行',
     '    added = _added_line_numbers(_head_text(root, report_rel), new)\n',
     '    added = set(range(len(new.splitlines())))\n'),

    ('审查提问_严格模式升级',
     '    hint = setup_question_hint(root, cfg, report_rel)    # W96:只警告,不随 strict_contract 升级\n    if hint:\n        warn(hint)\n',
     '    hint = setup_question_hint(root, cfg, report_rel)    # W96:只警告,不随 strict_contract 升级\n    if hint:\n        (bad if cfg.get("strict_contract") is True else warn)(hint)\n'),

    ('答复依据_引问题文件不查A',
     '    if not any(t == rel or re.match(re.escape(rel) + r":\\d+(-\\d+)?$", t) for t in tokens):\n        return None\n',
     '    return None\n'),

    ('答复依据_不查A存在',
     '    missing = [n for n in named if n not in have]\n',
     '    missing = []\n'),

    ('答复依据_via不写进条目',
     '        if via:\n            lines.append("- 转述: %s" % via)\n',
     '        if False:\n            lines.append("- 转述: %s" % via)\n'),

    ('答复依据_人类带via也放行',
     '        if not (behalf or "").strip():\n            die("--via 只配 --on-behalf',
     '        if who != "human" and not (behalf or "").strip():\n            die("--via 只配 --on-behalf'),

    ('纯追加_删改也当纯追加',
     '        if tag != "insert":\n            return None\n        added += [(j + 1, b[j]) for j in range(j1, j2)]\n',
     '        added += [(j + 1, b[j]) for j in range(j1, j2)]\n'),

    ('纯追加_不查新增行标题',
     '    if not added or any(CONTRACT_HEADING_RE.match(t.lstrip()) for _, t in added):\n',
     '    if not added:\n'),

    ('纯追加_交接不更新记账',
     '    if not (cfg["require_setup_verification"] and appended_contract_lines(root, cfg, state, me)):\n        return False\n',
     '    return False\n'),

    ('纯追加_status不打印新增行',
     '        if added:\n            print()\n            print(">>> 契约在你上次开工前校验之后追加了',
     '        if False:\n            print()\n            print(">>> 契约在你上次开工前校验之后追加了'),

    ('纯追加_讨论回合交接不更新记账',
     '    restamped = restamp_after_append(root, cfg, state, me)           # W98:讨论回合的交接同样算读过\n',
     '    restamped = False\n'),

    ('纯追加_标题不去行首空白',
     '    if not added or any(CONTRACT_HEADING_RE.match(t.lstrip()) for _, t in added):\n',
     '    if not added or any(CONTRACT_HEADING_RE.match(t) for _, t in added):\n'),

    ('依据答复_偏高仍按总数判',
     '        "!  偏高" if per_done and own_changes > per_done else "—")',
     '        "!  偏高" if per_done and contract_changes > per_done else "—")'),

    ('依据答复_没写A也算',
     '    if not qrel or not any(_ANSWER_TOKEN_RE.match(t) for t in parts):\n',
     '    if not qrel:\n'),

    ('依据答复_路径按子串',
     '    return any(t == qrel or re.match(re.escape(qrel) + r":\\d+(-\\d+)?$", t) for t in parts)\n',
     '    return any(qrel in t for t in parts)\n'),

    ('依据答复_不认行号',
     '    return any(t == qrel or re.match(re.escape(qrel) + r":\\d+(-\\d+)?$", t) for t in parts)\n',
     '    return any(t == qrel for t in parts)\n'),

    ('依据答复_A不整词',
     '    if not qrel or not any(_ANSWER_TOKEN_RE.match(t) for t in parts):\n',
     '    if not qrel or not any(re.search(r"A\\d+", t) for t in parts):\n'),

    ('依据答复_写死默认路径',
     '    qrel = cfg.get("questions_file")\n    parts = (basis or "").split()\n',
     '    qrel = DEFAULT_QUESTIONS_FILE\n    parts = (basis or "").split()\n'),

    ('依据答复_不打单列行',
     '    row("  其中依据答复", "%d" % answer_backed, "—")\n',
     '    pass\n'),

    ('多条答复_部分写入',
     '    if problems:\n        die("整条拒绝,什么都没写:%s。',
     '    if problems:\n        (root / cfg["questions_file"]).write_text(_read(root / cfg["questions_file"]) + "\\n## A%d — 部分\\n" % nums[0], encoding="utf-8")\n        die("整条拒绝,什么都没写:%s。'),

    ('多条答复_多条不带推荐也放行',
     '    if any(_QID_ARG_RE.match(t) for t in more):\n        die(',
     '    if False:\n        die('),

    ('多条答复_不查重号',
     '    if dup:\n        die("问题编号重复了',
     '    if False:\n        die("问题编号重复了'),

    ('多条答复_丢转述',
     '            block += ["- 转述: %s" % via] if via else []\n',
     '            block += []\n'),

    ('多条答复_缺推荐也放行',
     '            if not recommended:\n                problems.append("Q%d 没有推荐答案" % k)\n',
     '            if False:\n                problems.append("Q%d 没有推荐答案" % k)\n'),

    ('开工前校验_不打提交号',
     '        print("  提交: " + vs_head)',
     '        pass'),

    ('原文空白_答复仍折叠',
     '    reply = _one_line(reply)  ',
     '    reply = " ".join(reply.split())  '),

    ('原文空白_多条推荐仍折叠',
     'replies.append(_one_line("按推荐答案:%s" % recommended))',
     'replies.append(" ".join(("按推荐答案:%s" % recommended).split()))'),

    ('原文空白_只换LF',
     '    return " ".join(text.splitlines()).strip()\n',
     '    return text.replace("\\n", " ").strip()\n'),

    ('原文空白_每行各自去空白',
     '    return " ".join(text.splitlines()).strip()\n',
     '    return " ".join(l.strip() for l in text.splitlines()).strip()\n'),

    ('原文空白_不去首尾',
     '    return " ".join(text.splitlines()).strip()\n',
     '    return " ".join(text.splitlines())\n'),

    ('原文空白_多条提示丢转述',
     '"(由 %s 代录)" % recorder if behalf',
     '"(由 %s 代录)" % who if behalf'),

    ('原文空白_多条原话仍折叠',
     '            block += ["- 答复方: 人类(会话中答复,由 %s 代录)" % who, "- 原话: %s" % _one_line(behalf)]',
     '            block += ["- 答复方: 人类(会话中答复,由 %s 代录)" % who, "- 原话: %s" % " ".join(behalf.split())]'),

    ('原文空白_单条原话仍折叠',
     '        lines += ["- 答复方: 人类(会话中答复,由 %s 代录)" % who, "- 原话: %s" % _one_line(behalf)]',
     '        lines += ["- 答复方: 人类(会话中答复,由 %s 代录)" % who, "- 原话: %s" % " ".join(behalf.split())]'),

    ('粘标点_不查',
     '    stuck = [t for t in tokens if not _ANSWER_TOKEN_RE.match(t) and _ANSWER_TOKEN_RE.match(_strip_punct(t))]\n',
     '    stuck = []\n'),

    ('粘标点_只去词尾',
     '    while lo < hi and not (token[lo].isalnum() or token[lo].isspace()):\n        lo += 1\n',
     '    pass\n'),

    ('粘标点_只认ASCII',
     '    while hi > lo and not (token[hi - 1].isalnum() or token[hi - 1].isspace()):\n',
     '    while hi > lo and token[hi - 1] in __import__("string").punctuation:\n'),

    ('粘标点_过宽',
     '    stuck = [t for t in tokens if not _ANSWER_TOKEN_RE.match(t) and _ANSWER_TOKEN_RE.match(_strip_punct(t))]\n',
     '    stuck = [t for t in tokens if not _ANSWER_TOKEN_RE.match(t) and re.search(r"A\\d+", t)]\n'),

    ('粘标点_只点名第一个',
     '                % (rel, "、".join(stuck), basis))',
     '                % (rel, stuck[0], basis))'),

    ('全量门禁_不查报告与退出码一致',
     '    if full_reds is None:\n        return None\n    print(GATE_FROM_FULL_NOTE',
     '    if full_reds is None:\n        full_reds = []\n    print(GATE_FROM_FULL_NOTE'),

    ('全量门禁_键为假也认',
     '(log_rel not in (None, TESTLOG_REL) or not cfg.get("full_includes_gate")',
     '(log_rel not in (None, TESTLOG_REL)'),

    ('全量门禁_有覆盖也认',
     'or not full_report or os.environ.get("PAIR_TEST_CMD")',
     'or not full_report'),

    ('全量门禁_不比报告哈希',
     '    if full_rec is None or full_rec[2] != report_digest(root, full_report):',
     '    if full_rec is None:'),

    ('全量门禁_强制重跑也认',
     '            or os.environ.get("PAIR_FRESH_TESTS") == "1" or gate_cmd != cfg.get("test_cmd")):',
     '            or gate_cmd != cfg.get("test_cmd")):'),

    ('全量门禁_收窄也认',
     'or os.environ.get("PAIR_FRESH_TESTS") == "1" or gate_cmd != cfg.get("test_cmd")):',
     'or os.environ.get("PAIR_FRESH_TESTS") == "1"):'),

    ('全量门禁_不比内容指纹',
     '    if full_rec[0] != content_fingerprint(root, cfg, full_cmd):\n        return None',
     '    pass'),

    ('全量门禁_结论恒绿',
     '    return not full_reds, full_reds',
     '    return True, full_reds'),

    ('全量门禁_完成交接不先跑全量',
     '    if target == "DONE" and cfg.get("full_includes_gate") and cfg.get("full_test_cmd"):',
     '    if False:'),

    ('全量门禁_开工前校验跑两遍全量',
     '        full_ok, full_baseline = vs_early_full or run_tests_detail(',
     '        full_ok, full_baseline = run_tests_detail('),

    ('同秒改写_种子改回不保留修改时间的复制',
     'shutil.copy2(str(root / seed.strip()), tmp)    # 保留修改时间,见上',
     'shutil.copyfile(str(root / seed.strip()), tmp)'),

    ('同秒改写_复制后把临时索引的修改时间刷成现在',
     'shutil.copy2(str(root / seed.strip()), tmp)    # 保留修改时间,见上',
     'shutil.copy2(str(root / seed.strip()), tmp)    # 保留修改时间,见上\n            os.utime(tmp, None)'),

    ('相对上次绿_门禁红也挪上次绿',
     'green_tree = tested_tree if green else None',
     'green_tree = tested_tree'),

    ('相对上次绿_有删除不退回_test_cmd',
     'if deleted_paths(root, cfg, base) != []:',
     'if False:'),

    ('相对上次绿_没有改动时不认_PAIR_FRESH_TESTS',
     'if (os.environ.get("PAIR_TEST_CMD") or os.environ.get("PAIR_FRESH_TESTS") == "1"\n            or not cfg.get("affected_test_cmd")',
     'if (os.environ.get("PAIR_TEST_CMD")\n            or not cfg.get("affected_test_cmd")'),

    ('相对上次绿_门禁跑完再算树',
     'tested_tree = worktree_tree(root) if target != "DONE" else None\n    green = run_tests(root, cfg)\n',
     'green = run_tests(root, cfg)\n    tested_tree = worktree_tree(root) if target != "DONE" else None\n'),

    ('相对上次绿_基准只用_item_base',
     'return state.get("green_tree") or state.get("item_base")',
     'return state.get("item_base")'),

    ('相对上次绿_没有改动的判定不看删除',
     'if deleted_paths(root, cfg, tree) != [] or item_changed_paths(root, cfg, tree) != []:',
     'if item_changed_paths(root, cfg, tree) != []:'),

    ('相对上次绿_没配键也读上次绿',
     'or not cfg.get("affected_test_cmd") or log_rel not in (None, TESTLOG_REL)',
     'or log_rel not in (None, TESTLOG_REL)'),

    ('相对上次绿_交接成功也不记',
     'state["green_tree"] = green_tree',
     'pass'),

    ('完成类型_拼正文时用清空之后的值',
     'me, phase, next_phase, item or "none", body_type)',
     'me, phase, next_phase, item or "none", state["item_type"] or (flow is FEATURE_FLOW and "feature" or "?"))'),

    ('完成类型_不看状态只看流程',
     '    body_type = state["item_type"] or (flow is FEATURE_FLOW and "feature" or "?")',
     '    body_type = (flow is FEATURE_FLOW and "feature" or "?")'),

    ('打回说明_直接取最后一次提交',
     '    out = git("log", "-F", "--grep=%s" % probe, "--format=%h%x1f%B%x1e", cwd=root, check=False) or ""\n    for rec',
     '    return (git("log", "-1", "--format=%h", cwd=root, check=False), git("log", "-1", "--format=%B", cwd=root, check=False) + "\\n", re.search("$", git("log", "-1", "--format=%B", cwd=root, check=False)))\n    out = ""\n    for rec'),

    ('打回说明_不是打回也打印',
     '    if not state.get("rebound_from") or phase == DISCUSS:\n        return\n    found',
     '    if phase == DISCUSS:\n        return\n    state = dict(state, rebound_from=state.get("rebound_from") or "impl")\n    found'),

    ('打回说明_讨论期间也打印',
     '    if not state.get("rebound_from") or phase == DISCUSS:\n        return\n    found',
     '    if not state.get("rebound_from"):\n        return\n    found'),

    ('打回说明_办完代办就当计入了',
     '    counted = not carried or any(r["id"] in carried and r.get("status") == "declined"',
     '    counted = not carried or any(r["id"] in carried and r.get("status") != "open"'),

    ('打回说明_谢绝之后仍说不计',
     '    counted = not carried or any(r["id"] in carried and r.get("status") == "declined"',
     '    counted = not carried or any(False'),

    ('打回说明_按标记判计没计入',
     '    carried = m.group(1).split("、") if m else []\n    counted',
     '    carried = [r["id"] for r in state.get("requests") or [] if r.get("carried")]\n    counted'),

    ('打回说明_理由只给第一行',
     '    for text in message[:line.start()].partition(": ")[2].strip().split("\\n"):',
     '    for text in message[:line.start()].partition(": ")[2].strip().split("\\n")[:1]:'),

    ('打回说明_不筛评审目录',
     'if p and matches_any(p, cfg["shared_paths"])]\n    if files:\n        print("  评审文件',
     'if p]\n    if files:\n        print("  评审文件'),

    ('打回说明_找不到提交就崩',
     '    if not found:\n        print("  git 历史里找不到那次提交,理由去评审目录里找。")\n        return\n',
     ''),

    ('打回说明_取最早一次',
     'git("log", "-F", "--grep=%s" % probe,',
     'git("log", "--reverse", "-F", "--grep=%s" % probe,'),

    ('布局提示_目录不存在仍写目录切分',
     '            if not (root / src).is_dir() or tdir.startswith(src + "/"):',
     '            if False:'),

    ('布局提示_包着测试目录的也算找到',
     '            if not (root / src).is_dir() or tdir.startswith(src + "/"):',
     '            if not (root / src).is_dir():'),

    ('布局提示_配对目录没有就算没找到',
     '            if not (root / src).is_dir() or tdir.startswith(src + "/"):',
     '            if not (root / sdir).is_dir():'),

    ('布局提示_候选含测试目录',
     'if not t.startswith(".") and t not in (tdir.split("/", 1)[0], "docs")]',
     'if not t.startswith(".") and t not in ("docs",)]'),

    ('布局提示_候选含docs',
     'if not t.startswith(".") and t not in (tdir.split("/", 1)[0], "docs")]',
     'if not t.startswith(".") and t not in (tdir.split("/", 1)[0],)]'),

    ('布局提示_候选含点目录',
     'if not t.startswith(".") and t not in (tdir.split("/", 1)[0], "docs")]',
     'if t not in (tdir.split("/", 1)[0], "docs")]'),

    ('布局提示_没有候选也列',
     ' % "、".join(tops) if tops else "")',
     ' % "、".join(tops))'),

    ('孤儿归并_不排序',
     '    order = sorted(counts, key=lambda n: (n.startswith("."), not n.endswith("/"), n))',
     '    order = list(counts)'),

    ('孤儿归并_点开头的不靠后',
     '    order = sorted(counts, key=lambda n: (n.startswith("."), not n.endswith("/"), n))',
     '    order = sorted(counts, key=lambda n: (not n.endswith("/"), n))'),

    ('孤儿归并_根文件不在目录之后',
     '    order = sorted(counts, key=lambda n: (n.startswith("."), not n.endswith("/"), n))',
     '    order = sorted(counts, key=lambda n: (n.startswith("."), n))'),

    ('孤儿归并_丢掉文件数',
     '    return ["%s (%d 个文件)" % (n, counts[n]) if n.endswith("/") else n for n in order]',
     '    return order'),

    ('孤儿归并_总数按行算',
     '            % len(orphans), orphan_rows(orphans))',
     '            % len(orphan_rows(orphans)), orphan_rows(orphans))'),

    ('孤儿归并_入口文件照列',
     '    orphans = [f for f in orphans if f not in ENTRY_FILES]',
     '    pass'),

    ('孤儿归并_入口按文件名认',
     '    orphans = [f for f in orphans if f not in ENTRY_FILES]',
     '    orphans = [f for f in orphans if f.rsplit("/", 1)[-1] not in ENTRY_FILES]'),

    ('孤儿归并_不说可以不划归',
     '             + "\\n      不划归也可以,那它们就只有人类能改。")',
     '             + "")'),

    ('收尾问题_只在项目结束时列',
     '    asked = done_questions(root, cfg) if finished_item else 0        # W117',
     '    asked = done_questions(root, cfg) if finished_item and plan_all_done(root, cfg) else 0'),

    ('收尾问题_全量红时不列',
     '    asked = done_questions(root, cfg) if finished_item else 0        # W117',
     '    asked = done_questions(root, cfg) if finished_item and not full_failed else 0'),

    ('收尾问题_中途的交接也列',
     '    asked = done_questions(root, cfg) if finished_item else 0        # W117',
     '    asked = done_questions(root, cfg)'),

    ('收尾问题_已答的也列',
     '    pending = question_tally(_read(root / rel))[0] if rel and (root / rel).exists() else []\n    if pending:\n        print(">>> 还有',
     '    pending = [e for e in parse_questions(_read(root / rel)) if e[0] == "Q"] if rel and (root / rel).exists() else []\n    if pending:\n        print(">>> 还有'),

    ('收尾问题_没有待答也打标题',
     '    pending = question_tally(_read(root / rel))[0] if rel and (root / rel).exists() else []\n    if pending:\n        print(">>> 还有',
     '    pending = question_tally(_read(root / rel))[0] if rel and (root / rel).exists() else []\n    if True:\n        print(">>> 还有'),

    ('收尾问题_不看配置里的路径',
     '    pending = question_tally(_read(root / rel))[0] if rel and (root / rel).exists() else []\n    if pending:\n        print(">>> 还有',
     '    pending = question_tally(_read(root / DEFAULT_QUESTIONS_FILE))[0] if (root / DEFAULT_QUESTIONS_FILE).exists() else []\n    if pending:\n        print(">>> 还有'),

    ('收尾问题_不说不挡完成',
     '个问题等人类回答(%s),不挡完成:<<<"',
     '个问题等人类回答(%s):<<<"'),

    ('收尾问题_项目结束时不请人答复',
     '        if asked:\n            print("请向人类报告完成,并请',
     '        if False:\n            print("请向人类报告完成,并请'),

    ('收尾问题_只列第一个',
     '    for _, n, title, body, _ in pending:\n        rec = parse_question_fields',
     '    for _, n, title, body, _ in pending[:1]:\n        rec = parse_question_fields'),

    ('提示语_从没校验过也说上次的',
     'never = verification_gap(root, state, me, worktree_sha(root, cfg["contract_file"])) == "never"',
     'never = False'),

    ('提示语_校验过期也说没做过',
     'never = verification_gap(root, state, me, worktree_sha(root, cfg["contract_file"])) == "never"',
     'never = True'),

    ('提示语_不能认领照旧叫人认领',
     '    elif phase == "idle" and cfg["require_setup_verification"] and not state["setup_verified"]:',
     '    elif False:'),

    ('提示语_校验过了也叫先校验',
     '    elif phase == "idle" and cfg["require_setup_verification"] and not state["setup_verified"]:',
     '    elif phase == "idle" and cfg["require_setup_verification"]:'),

    ('提示语_没开校验闸也叫先校验',
     '    elif phase == "idle" and cfg["require_setup_verification"] and not state["setup_verified"]:',
     '    elif phase == "idle" and not state["setup_verified"]:'),

    ('提示语_spec不提doc_reason',
     '%(redgreen)s%(docs)s%(notes)s\n  完成后: python3 %(prog)s handoff "一句话说明这个',
     '%(redgreen)s%(notes)s\n  完成后: python3 %(prog)s handoff "一句话说明这个'),

    ('提示语_impl不提doc_reason',
     '%(redgreen)s%(docs)s%(notes)s\n  完成后: python3 %(prog)s handoff "一句话说明你',
     '%(redgreen)s%(notes)s\n  完成后: python3 %(prog)s handoff "一句话说明你'),

    ('提示语_refactor的spec不提doc_reason',
     '%(docs)s%(notes)s\n  完成后: python3 %(prog)s handoff "一句话说明按异议',
     '%(notes)s\n  完成后: python3 %(prog)s handoff "一句话说明按异议'),

    ('提示语_answer帮助不说能一次答多条',
     'help="问题编号;按推荐答案答复时可以一次答多条:answer Q4 Q5 Q6 --recommended")',
     'help="问题编号")'),
]

# unittest 的失败行有两种形态:
#   3.10-  FAIL: test_x (module.Class)
#   3.11+  FAIL: test_x (module.Class.test_x)
# 只抓方法名是不够的 —— 缓存要能被 `python -m unittest <id>` 重新认出来,
# 必须存完整的 module.Class.method。
FAIL_RE = re.compile(r"^(?:FAIL|ERROR): (\w+) \(([\w.]+)\)", re.M)


def _ids(text):
    out = set()
    for method, path in FAIL_RE.findall(text):
        out.add(path if path.endswith("." + method) else path + "." + method)
    return sorted(out)

# 变异点 -> 抓到它的测试 id。由全量运行产出,之后当快路径用。
CACHE_REL = "tests/conformance/mutation-cache.json"

# 每个变异点缓存**一个**抓手就够了,原因有两条:
#   1. 回退的第一段是 failfast,只拿得到一个;第二段(W103,`run.py` 并行)可能拿到几个,只存第一个(按 id 排序);
#   2. 更关键的是,`loaded` 要求"请求了几个就跑了几个" —— 只要缓存里有一个 id
#      失效,整组就判失效并回退。多存几个不但没有冗余作用,还会让失效更频繁。
# 想让缓存同时充当"每条防护由哪些测试守着"的资产,得先去掉回退路径的 failfast
# 并放宽 loaded,那是另一笔账,现在不做。
MAX_CACHED = 1

# 快路径("只跑缓存里那几个测试,失败就算抓到")和回退路径("全量 failfast,
# rc≠0 就算抓到")成立的前提是同一个:**在做归因判定的那个环境里,未变异状态
# 是绿的** —— 只有基线全绿,才能把"测试失败了"归因到变异上。
#
# 所以基线跑绿时把当时的指纹记进缓存;`--no-baseline` 只有在指纹对得上时才敢
# 走快路径。但指纹闸只闸得住快路径:指纹对不上时回退路径照跑,而它的判据
# 只有 rc≠0,**分不清失败来自变异还是来自环境**。基线本来就红的环境里,每个
# 变异都会被判成"抓到" —— 一个看着是绿的、其实什么都没验的检查,正是这个
# 项目最怕的东西。
#
# 所以 `--no-baseline` 还要过第二道闸:precheck_no_baseline 在未变异的隔离
# 副本(与 check_one 的判定环境同构)里跑一遍全量套件,失败集非空就拒绝
# 检查;为空则**在测试确定、环境不变的前提下**,两条路径的 rc≠0 可以归因到变异。
# 这不是必然(W54):预检是一次采样,check_one 在几十个另建的副本里各跑一次,运行器也不同
# (预检并行、判定串行),对负载或时序敏感的测试可以预检绿、某个副本红 —— 那一条会被误记成"抓到"。
# 预检不写缓存、不放宽 verified —— "指纹对不对得上"仍由 baseline_verified 独自裁定。
BASELINE_KEY = "baseline"
CATCHERS_KEY = "catchers"


def fingerprint(files=None):
    """能让基线由绿转红的东西:执行层 + 全部测试代码。"""
    h = hashlib.sha256()
    if files is None:
        files = ([REPO / PAIR_REL]
                 + sorted((REPO / "tests" / "conformance").glob("*.py")))
    for f in files:
        h.update(f.name.encode("utf-8"))
        h.update(f.read_bytes())
    return h.hexdigest()[:16]


def child_env(**extra):
    """起测试子进程的环境(W113):去掉 `PYTHONDONTWRITEBYTECODE`(理由见 `run.py` 的同名函数),其余照旧,再加上 extra。"""
    env = dict(os.environ, **extra)
    env.pop("PYTHONDONTWRITEBYTECODE", None)
    return env


def run_suite(root, ids=None, failfast=False):
    """跑一遍测试。ids 为 None 时跑全量,否则只跑这些测试 id。

    failfast 原先给全量回退用;W103 起回退改走 `fallback` 的两段,现在没有调用方传它。**绝不能给缓存快路径用** —— 快路径靠
    "请求了几个就跑了几个"判断缓存有没有失效,提前中断会让它误判成失效,
    然后每次都白白回退跑全量。

    告诉一致性测试:现在跑的是被故意改坏的 pair.py。变异点匹配检查在这种
    情况下必然失败,会让每个变异都显得"被抓到",掩盖真正存活的变异。
    """
    env = child_env(PAIR_MUTATION_RUN="1")
    if ids:
        cmd = [sys.executable, "-m", "unittest", "-q"] + list(ids)
        cwd = Path(root) / "tests" / "conformance"
    else:
        # 注意:discover 是子命令,-q/-f 只能跟在 discover **后面**,
        # 放前面会被主解析器吞掉然后报 unrecognized arguments。
        cmd = [sys.executable, "-m", "unittest", "discover"]
        if failfast:
            # 一个变异只要有任何一个测试抓到就算过关,没必要跑完剩下的 200 个。
            cmd.append("-f")
        cmd += ["-s", "tests/conformance", "-t", "tests/conformance"]
        cwd = Path(root)
    proc = subprocess.run(cmd, cwd=str(cwd), env=env,
                          stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    text = proc.stdout.decode("utf-8", "replace")
    fails = _ids(text)

    # 缓存里的测试可能已经改名或被删。unittest 对认不出的 id 会报
    # _FailedTest 并非零退出 —— 那看起来和"抓到了变异"一模一样。
    # 不识别这一点,一份过期的缓存就能让每个变异都假装通过,
    # 而整套变异检查会变成恒真的。
    ran = re.search(r"^Ran (\d+) test", text, re.M)
    loaded = ("_FailedTest" not in text
              and not (ids and (not ran or int(ran.group(1)) != len(ids))))
    return proc.returncode, fails, loaded


def baseline_verified(no_baseline, cached_fp, current_fp):
    """快路径能不能用 —— 也就是"基线是绿的"这个前提还成不成立。

    跑过基线就是直接证据;`--no-baseline` 只能靠指纹间接证明"树没变过,
    所以上次那次绿仍然作数"。抽成纯函数是为了能被测住:它是这套缓存机制里
    唯一一处"判断错了就会让整个检查变成恒真"的地方。
    """
    if not no_baseline:
        return True
    return bool(cached_fp) and cached_fp == current_fp


def load_cache(path=None):
    """返回 (基线指纹, {变异点: [测试 id]})。文件不存在或损坏时当空缓存。"""
    p = Path(path) if path else REPO / CACHE_REL
    if not p.exists():
        return "", {}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except ValueError:
        return "", {}
    if not isinstance(data, dict):
        return "", {}
    if CATCHERS_KEY in data:
        return data.get(BASELINE_KEY, ""), data.get(CATCHERS_KEY, {})
    # 旧的扁平格式:没有基线指纹,所以快路径一律不放行,直到跑过一次基线。
    return "", data


def save_cache(baseline, catchers):
    (REPO / CACHE_REL).write_text(
        json.dumps({BASELINE_KEY: baseline, CATCHERS_KEY: catchers},
                   ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8")


def ignored_untracked(repo=None):
    """被 `.gitignore` 忽略、又没被跟踪的路径(相对仓库根;目录带 `/`)。不是 git 仓库或 git 出错时返回 None。
    被跟踪的文件即使匹配忽略规则也不在里面 —— 它们照旧要拷。"""
    repo = Path(repo or REPO)
    proc = subprocess.run(["git", "ls-files", "--others", "--ignored", "--exclude-standard", "--directory", "-z"],
                          cwd=str(repo), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if proc.returncode != 0:
        return None
    return {p for p in proc.stdout.decode("utf-8", "replace").split("\0") if p}


def isolated_copy(tmp):
    """判定环境的同构副本。排除 .git —— 变异不该碰真实的 git 历史,
    预检也不该碰(见 precheck_no_baseline)。

    W104:也不拷被 `.gitignore` 忽略、没被跟踪的路径(本机产物,比如 `.yunxia/`、`.pair/scratch/`),
    测试本来就不该依赖它们;副本里跳过的用例集合与改动前逐条一致(spec 回合实测,见 W104 笔记)。
    问不了 git 时照旧全拷。"""
    dst = Path(tmp) / "repo"
    ignored = ignored_untracked(REPO)
    base_ignore = shutil.ignore_patterns(".git", "__pycache__", "*.pyc", ".DS_Store")

    def ignore(d, names):
        out = set(base_ignore(d, names))
        if ignored:
            rel = Path(d).resolve().relative_to(REPO.resolve()).as_posix()
            prefix = "" if rel == "." else rel + "/"
            for n in names:
                path = prefix + n
                if path in ignored or path + "/" in ignored:
                    out.add(n)
        return out

    shutil.copytree(REPO, dst, symlinks=True, ignore=ignore)
    return dst


# ---- 基线按内容复用(W104,契约「基线按内容复用」)------------------------------------------------
# 基线在隔离副本里跑绿后,把**这一次要测的内容**的指纹写进 `.baseline-record`(被 `.gitignore` 忽略)。
# 下一次内容指纹相同、又没有 `PAIR_FRESH_TESTS=1`,就不再跑基线,`--no-baseline` 时也不跑预检。
# 指纹与 W57 同口径:直接用 `pair.py` 的 `content_fingerprint`,排除表从 `.pair/config.json` 读;
# 另外排除 `mutation-cache.json`(人类答复 Q1:它是本工具自己写的产物,review-impl 登记新变异时一定会改写它)。
# 红基线不写,已有的记录作废。复用的只是"这份内容在隔离副本里跑过绿",不是变异本身的结论(那归缓存管)。
BASELINE_RECORD_REL = "tests/conformance/.baseline-record"
BASELINE_RECORD_CMD = "mutation_check baseline: run.py in isolated_copy"


def _load_pair(repo):
    import importlib.util
    spec = importlib.util.spec_from_file_location("pair_for_mutation_check", str(Path(repo) / PAIR_REL))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def baseline_fingerprint(repo=None):
    """这一次要测的内容的指纹;算不出来(不是 git 仓库、没有配置、pair.py 读不了)返回 None。"""
    repo = Path(repo or REPO)
    try:
        pair = _load_pair(repo)
        cfg = dict(pair.load_config(repo))
    except BaseException:                       # load_config 读不了会 die(SystemExit)
        return None
    cfg["shared_paths"] = list(cfg.get("shared_paths") or []) + [CACHE_REL]
    try:
        return pair.content_fingerprint(repo, cfg, BASELINE_RECORD_CMD)
    except Exception:
        return None


def load_baseline_record(repo=None):
    try:
        return (Path(repo or REPO) / BASELINE_RECORD_REL).read_text(encoding="utf-8").strip() or None
    except OSError:
        return None


def save_baseline_record(fp, repo=None):
    (Path(repo or REPO) / BASELINE_RECORD_REL).write_text(fp + "\n", encoding="utf-8")


def drop_baseline_record(repo=None):
    try:
        (Path(repo or REPO) / BASELINE_RECORD_REL).unlink()
    except OSError:
        pass


def baseline_reusable(fp):
    """记录与当前内容同指纹、且没有强制重跑。"""
    return (fp is not None and os.environ.get("PAIR_FRESH_TESTS") != "1"
            and load_baseline_record() == fp)


TESTS_REL = "tests/conformance"
_TEST_FILE_RE = re.compile(r"^test_\w+\.py$")


def item_test_modules(repo=None):
    """本工作项改过的测试模块名(W103):`item_base` 到工作区有改动的、加未跟踪的 `tests/conformance/test_*.py`。

    `item_base` 读本仓库的 `.pair/state.json`;读不到、没有工作项、git 出错时返回空列表 —— 回退直接走第二段。
    已删除的文件不算(跑不了);`harness.py`、`run.py` 不是测试文件。"""
    repo = Path(repo or REPO)
    try:
        base = json.loads((repo / ".pair" / "state.json").read_text(encoding="utf-8")).get("item_base")
    except (OSError, ValueError, AttributeError):
        return []
    if not base:
        return []
    diff = subprocess.run(["git", "diff", "--name-only", "-z", base, "--", TESTS_REL], cwd=str(repo),
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    untracked = subprocess.run(["git", "ls-files", "--others", "--exclude-standard", "-z", "--", TESTS_REL],
                               cwd=str(repo), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    if diff.returncode != 0 or untracked.returncode != 0:
        return []
    paths = {p for p in (diff.stdout + b"\0" + untracked.stdout).decode("utf-8", "replace").split("\0") if p}
    mods = set()
    for rel in paths:
        path = Path(rel)
        if path.parent.as_posix() == TESTS_REL and _TEST_FILE_RE.match(path.name) and (repo / rel).is_file():
            mods.add(path.name[:-3])
    return sorted(mods)


def fallback(dst, first, jobs):
    """没有可用缓存抓手时的判定(W103):返回 (rc, fails, 哪一段)。

    第一段只跑本工作项改过的测试模块(单进程、`-f`):新登记的变异,抓手几乎总在这里。
    第二段用 `run.py` 的并行运行器跑**其余**模块(`--exclude` 掉第一段跑过的;`--failfast`:一个分片红了就停掉其余的)。
    两段都与 `run_suite` 同一个环境(`PAIR_MUTATION_RUN=1`,同一个隔离副本);判定照旧是 rc≠0 即抓到。"""
    env = child_env(PAIR_MUTATION_RUN="1")
    first = list(first or [])
    if first:
        proc = subprocess.run([sys.executable, "-m", "unittest", "-q", "-f"] + first,
                              cwd=str(Path(dst) / TESTS_REL), env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        if proc.returncode != 0:
            return proc.returncode, _ids(proc.stdout.decode("utf-8", "replace")), "第一段"
    cmd = [sys.executable, str(Path(dst) / TESTS_REL / "run.py"), "-j", str(max(1, jobs)), "--failfast"]
    for m in first:
        cmd += ["--exclude", m]
    proc = subprocess.run(cmd, cwd=str(dst), env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    return proc.returncode, _ids(proc.stdout.decode("utf-8", "replace")), "第二段"


def check_one(job):
    """在隔离副本里应用一个变异并判定它有没有被抓到。

    返回 (name, status, fails, note)。status: caught / survived / unmatched
    """
    name, old, new, cached, first, jobs = job
    tmp = Path(tempfile.mkdtemp(prefix="mutate-"))
    try:
        dst = isolated_copy(tmp)
        p = dst / PAIR_REL
        src = p.read_text(encoding="utf-8")
        if old not in src:
            return (name, "unmatched", [], "变异点没匹配到,变异脚本需要更新")
        p.write_text(src.replace(old, new, 1), encoding="utf-8")

        # 快路径:只跑上次抓到它的那几个测试。
        # 只有"这些测试确实都跑起来了、并且失败了"才算数。
        if cached:
            rc, fails, loaded = run_suite(dst, cached)
            if rc != 0 and loaded:
                return (name, "caught", fails, "缓存命中")

        # 回退(W103):先跑本工作项改过的测试,没抓到再并行跑其余。找到抓手就够了。
        rc, fails, stage = fallback(dst, first, jobs)
        if rc != 0:
            return (name, "caught", fails,
                    "%s,%s" % ("缓存已失效,重建" if cached else "首次", stage))
        return (name, "survived", [], "全量也没抓到")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def default_jobs():
    """不带 `-j` 时的进程数(W120):核数的一半,至少 1;拿不到核数时 2。
    用例都在起真的子进程,占满全部核时这台机器上的人没法同时用。与 `run.py` 里的那份同义。"""
    cores = os.cpu_count()
    return max(1, cores // 2) if cores else 2


def main(argv=None):
    ap = argparse.ArgumentParser(prog="mutation_check.py",
                                 description="逐个拆掉防护,确认测试抓得到")
    ap.add_argument("--full", action="store_true",
                    help="忽略缓存,每个变异都跑全量")
    ap.add_argument("--only", metavar="子串",
                    help="只跑名字包含该子串的变异点")
    ap.add_argument("-j", "--jobs", type=int, default=default_jobs(),
                    help="并行进程数(默认=核数的一半,至少 1)")
    ap.add_argument("--slice", metavar="k/n",
                    help="只跑第 k 片(共 n 片),用于 CI 分片或分次建缓存")
    ap.add_argument("--no-baseline", action="store_true",
                    help="跳过基线检查(改用一次未变异副本预检;"
                         "指纹对不上时快路径仍停用)")
    args = ap.parse_args(argv)

    muts = [m for m in MUTATIONS if not args.only or args.only in m[0]]
    if args.slice:
        try:
            k, n = (int(x) for x in args.slice.split("/"))
            assert 1 <= k <= n
        except (ValueError, AssertionError):
            ap.error("--slice 格式是 k/n,且 1 <= k <= n,例如 2/4")
        muts = muts[k - 1::n]
        print("[分片 %d/%d] 本片 %d 个变异点\n" % (k, n, len(muts)))
    if not muts:
        print("没有匹配 '%s' 的变异点。" % args.only)
        return 1

    fp = fingerprint()
    content_fp = baseline_fingerprint()
    if baseline_reusable(content_fp):
        print("(基线复用:这份内容已在隔离副本里跑过绿,记录见 %s;不再跑基线%s。"
              "PAIR_FRESH_TESTS=1 强制重跑)\n"
              % (BASELINE_RECORD_REL, "与 --no-baseline 的预检" if args.no_baseline else ""))
        return run_mutations(muts, args, fp, True)
    if args.no_baseline:
        # 没跑基线,就只能靠"上次跑绿时的指纹还对得上"来确认前提仍然成立。
        verified = baseline_verified(True, load_cache()[0], fp)
        print("(已跳过基线检查%s)\n"
              % ("" if verified else ";指纹与上次跑绿时不一致,快路径已停用"))
        # 指纹闸只管快路径。回退路径(以及被环境污染的快路径)同样要靠
        # "未变异状态是绿的"才能把 rc≠0 归因到变异,所以在判定环境同构的
        # 副本里预检一遍;副本环境红着就拒绝 —— 否则每一条变异都会被误判成
        # "抓到",报出一个恒真的 70/70。
        rc, fails, text = precheck_no_baseline(args.jobs)
        if not precheck_passes(rc, fails):
            print("拒绝做变异检查:在未变异的隔离副本里,测试就没有全绿。\n")
            if fails:
                print("副本环境里的失败项(%d 个):" % len(fails))
                for f in fails:
                    print("  - %s" % f)
            print("\n基线不是绿的,此时跑变异,rc≠0 分不清是变异引起的还是环境"
                  "本来就红 —— \"全部被抓到\"会是恒真结论,而恒真的检查比没有"
                  "检查更危险。\n下一步:\n"
                  "  1. 先修红:看上面的失败清单,逐条修到全绿;\n"
                  "  2. 环境性失败(比如 git 身份探测不到)就换一个能跑绿的"
                  "环境;\n"
                  "  3. 或者去掉 --no-baseline 走默认路径,让基线门禁把问题"
                  "拦在最前面。")
            if rc != 0 and not fails:
                # 运行器自身出问题时(导入失败、崩溃),一条 FAIL 行都抓不到。
                # 这时候只报"失败清单为空"反而像绿的,把原始输出兜底打出来。
                print("\n预检运行器输出:\n%s" % text.rstrip())
            # W52:3,不是 2 —— 2 是 argparse 的用法错误(`ap.error` 走 SystemExit(2)),
            # 只读退出码的调用方要分得清"副本环境不绿、拒绝归因"与"命令行写错了"。
            return 3
    else:
        if run_baseline(args.jobs, content_fp) != 0:
            return 1
        verified = True
    return run_mutations(muts, args, fp, verified)


def run_baseline(jobs, content_fp=None):
    """跑基线;绿了把开跑前算好的内容指纹 `content_fp` 记下(W104),红了把旧记录作废。
    指纹在开跑**之前**算:跑的过程中内容若被改了,记下的是跑之前那份,下一次对不上,照样重跑。"""
    print("=== 基线(未变异)===")
    t0 = time.time()
    # 基线走并行运行器 —— 它是每次调用都要付的固定成本,没必要串行等 30 秒。
    # 这里**不设** PAIR_MUTATION_RUN:基线跑的是未变异的代码,
    # "变异点仍能匹配到源码"那条检查正该在这里一次性拦住陈旧的 MUTATIONS。
    # 设了它,一个挪了位的变异点会变成后面 57 次"没匹配到"的噪音。
    env = child_env()
    env.pop("PAIR_MUTATION_RUN", None)
    # W33:基线跑在**未变异的隔离副本**里,与变异同一个 `isolated_copy`(排除 `.git`)。
    # 曾经跑在本仓库里:一个只在无 `.git` 时失败的用例让基线照绿,而在副本里它对每个变异都失败 ——
    # failfast 回退把它记成任何新变异的抓手,缓存从此恒判抓到(第十四轮 W30 的 review-impl 真实发生过)。
    # **同一个的是文件系统,不是环境变量**:上面照旧去掉 PAIR_MUTATION_RUN,锚点检查仍在这里一次性把守。
    tmp = Path(tempfile.mkdtemp(prefix="mutate-baseline-"))
    try:
        dst = isolated_copy(tmp)
        base = subprocess.run(
            [sys.executable, str(dst / "tests/conformance/run.py"),
             "-j", str(jobs)], cwd=str(dst), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    if base.returncode != 0:
        drop_baseline_record()
        print("基线就没全绿,先修好再做变异测试:\n%s"
              % base.stdout.decode("utf-8", "replace"))
        return 1
    print("基线全绿 (%.1fs)\n" % (time.time() - t0))
    save_cache(fingerprint(), load_cache()[1])
    if content_fp:
        save_baseline_record(content_fp)
    return 0


def precheck_passes(rc, fails):
    """`--no-baseline` 预检的放行判定(W45):退出码为 0 **且**一条失败都没抓到。

    只看退出码不够:并行运行器某一片失败、汇总行照打时,退出码可能是 0 而 FAIL 行在。
    只看失败集也不够:运行器自身崩溃时一条 FAIL 行都抓不到,退出码非 0。抽成纯函数是为了能逐格钉真值表。"""
    return rc == 0 and not fails


def precheck_no_baseline(jobs):
    """--no-baseline 的归因前提预检:在**未变异**的隔离副本里跑一遍全量套件。

    返回 (returncode, 失败 id 列表, 原始输出)。returncode 非零或失败列表
    非空,都意味着"rc≠0 由变异引起"这条归因不成立,调用方必须拒绝检查。

    为什么在副本里跑而不是在真实仓库里跑:check_one 的判定发生在 copytree
    出来的副本里(排除 .git)。需要恢复的不变量是"在**做归因判定的那个
    环境**里,未变异状态是绿的" —— 真实仓库绿而副本红,回退路径照样恒真。
    预检必须与判定环境同构,所以要落在副本里。

    为什么设 PAIR_MUTATION_RUN:判定环境(check_one → run_suite)带着它,
    预检必须同构 —— "变异点仍能匹配到源码"那条检查属于基线职责(由默认
    路径的 run_baseline 一次性把守),不该混进这里的归因前提。
    """
    print("=== --no-baseline 预检:未变异的隔离副本,全量套件 ===")
    t0 = time.time()
    tmp = Path(tempfile.mkdtemp(prefix="mutate-precheck-"))
    try:
        dst = isolated_copy(tmp)
        env = child_env(PAIR_MUTATION_RUN="1")
        proc = subprocess.run(
            [sys.executable, str(dst / "tests/conformance/run.py"),
             "-j", str(jobs)], cwd=str(dst), env=env,
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        text = proc.stdout.decode("utf-8", "replace")
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    fails = _ids(text)
    if proc.returncode == 0 and not fails:
        print("预检全绿 (%.1fs) —— rc≠0 可以归因到变异,判据可靠\n"
              % (time.time() - t0))
    return proc.returncode, fails, text


def run_mutations(muts, args, fp, verified):
    cached_fp, cache = load_cache()
    # 快路径只在两个条件都成立时才用:基线这次跑绿了(或指纹证明它还是绿的),
    # 而且没有 --full。前者是"失败可以归因到变异"这条推理的全部依据。
    fast = verified and not args.full
    if not fast and cache:
        print("(不走缓存快路径:%s)\n"
              % ("--full" if args.full else "基线未经验证"))
    first = item_test_modules()
    if first:
        print("(回退第一段先跑本工作项改过的测试:%s)\n" % " ".join(first))
    workers = max(1, min(args.jobs, len(muts)))
    jobs = [(n, o, w, cache.get(n, []) if fast else [], first, max(1, args.jobs // workers))
            for n, o, w in muts]

    t0 = time.time()
    results = []
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for r in ex.map(check_one, jobs):
            name, status, f, note = r
            results.append(r)
            if status == "caught":
                print("OK %-26s %-16s %d 个测试: %s"
                      % (name, note, len(f),
                         ", ".join(x.split(".")[-1] for x in f[:3])
                         + (" …" if len(f) > 3 else "")))
            elif status == "survived":
                print("!! %-26s 存活 —— 没有任何测试发现防护消失了" % name)
            else:
                print("!! %-26s %s" % (name, note))
            sys.stdout.flush()
    elapsed = time.time() - t0

    # 只有全量得来的结论才配写进缓存 —— 快路径命中说明缓存已经是对的。
    # 同样,只有基线经过验证的这一轮,结论才配被记下来当以后的快路径依据。
    fresh = dict(cache)
    for name, status, f, note in results:
        if status == "caught" and note != "缓存命中":
            fresh[name] = f[:MAX_CACHED]
    if verified and (fresh != cache or cached_fp != fp):
        save_cache(fp, fresh)

    bad = [r for r in results if r[1] != "caught"]
    print()
    print("%d 个变异 / %d 进程 / %.1fs" % (len(results), workers, elapsed))
    if bad:
        print("\n有问题的变异点:")
        for name, status, _, note in bad:
            print("  - %s(%s)" % (name, note))
        print("\n存活 = 这条防护没有被任何测试覆盖,补一个用例;"
              "\n没匹配到 = 源码挪位了,更新 MUTATIONS 里的字符串。")
        return 1
    print("全部被测试抓到。测试集确实有拦截力。")
    return 0


if __name__ == "__main__":
    sys.exit(main())
