#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""一致性测试的并行运行器 —— 以及"改了什么测什么"。

    python3 tests/conformance/run.py              # 全量,默认用一半的核
    python3 tests/conformance/run.py --changed    # 只跑与本次改动相关的
    python3 tests/conformance/run.py --paths docs/x.md tests/conformance/test_a.py   # 按给定路径选(W109)
    python3 tests/conformance/run.py memory flows # 模糊匹配模块名
    python3 tests/conformance/run.py -j1          # 串行(调试用,输出不交错)
    python3 tests/conformance/run.py --list       # 只列出会跑哪些
    python3 tests/conformance/run.py --junit-xml .pair/junit.xml   # 另写一份 JUnit XML(W62)

为什么需要它:测试本身不慢,慢在**每个用例都要起真的 git 仓库、真的
pair.py 子进程**。这类负载是 I/O 密集的,不吃 GIL,分片并行近似线性加速。

`--changed` 的取舍:改了 pair.py 就跑全量。不是做不到更细,是**做细了不安全** ——
pair.py 里的守卫互相之间有顺序依赖,靠路径猜覆盖面会漏。真正需要细粒度选择的
是变异检查(它要把全套跑几十遍),那里用的是缓存机制,见 mutation_check.py。
"""

import argparse
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]

ALL = "__all__"

# 改动路径 → 相关测试模块。第一个命中的规则生效;没命中的一律跑全量。
# 保守优先:漏跑一个测试的代价,远大于多跑几秒。
# 测试模块之间的导入(W109):改了被导入的那个,导入它的也要跑。只列直接导入,选的时候取传递闭包。
# `test_v1_run_paths` 的规则自检扫每个模块的 import 与仓库路径,这张表漏一条就红。
IMPORTED_BY = {
    "test_v1_affected_tests": ["test_v1_affected_last_green"],
    "test_v1_decision_overturn": ["test_v1_decision_unique"],
    "test_v1_effective": ["test_v1_report_since"],
    "test_v1_full_vanished": ["test_v1_test_rename"],
    "test_v1_memory": ["test_v1_effective", "test_v1_report", "test_v1_report_since", "test_v1_validity"],
    "test_v1_report": ["test_v1_effective", "test_v1_report_answer_basis", "test_v1_scene_snapshot"],
    "test_v1_report_since": ["test_v1_report_anchored"],
    "test_v1_scene_snapshot": ["test_v1_snapshot_copy_fail"],
    "test_v1_scratch": ["test_v1_os_files"],
    "test_v1_setup": ["test_v1_multi_stack", "test_v1_os_files", "test_v1_scratch", "test_v1_shipped"],
    "test_v1_shipped": ["test_v1_os_files_list", "test_v1_scratch"],
}


def with_importers(name):
    """`name` 加上直接或间接导入它的测试模块。"""
    out, todo = [], [name]
    while todo:
        n = todo.pop()
        if n not in out:
            out.append(n)
            todo.extend(IMPORTED_BY.get(n, []))
    return out


# 读样板项目的模块(W109:原先 examples/ 映到空集,改了样板一条测试都不跑)。
EXAMPLE_READERS = ["test_docs_consistency", "test_v1_make_demo_git_fail", "test_v1_make_demo_tracked",
                   "test_v1_proposal_paths_complete", "test_v1_shipped"]

CHANGED_RULES = [
    (r"^tests/conformance/test_(\w+)\.py$",              lambda m: with_importers("test_" + m.group(1))),
    (r"^tests/conformance/(harness|run)\.py$",           lambda m: ALL),
    # test_mutation_tooling 直接测 mutation_check 的内部函数(run_suite/load_cache),
    # 改了那边最可能弄坏的就是它 —— 漏掉它,--changed 会全绿而防护已经坏了。其余几个导入或按路径加载它(W109 核对补上)。
    (r"^tests/conformance/mutation_check\.py$",
     lambda m: ["test_docs_consistency", "test_mutation_tooling", "test_mutation_exit_codes",
                "test_mutation_precheck", "test_v1_baseline_reuse", "test_v1_child_env", "test_v1_default_jobs",
                "test_v1_mutation_fallback"]),
    (r"^tests/conformance/mutation-cache\.json$",        lambda m: ["test_mutation_tooling"]),
    (r"^cli/",                                           lambda m: ["test_v1_cli", "test_docs_consistency"]),
    (r"^examples/",                                      lambda m: list(EXAMPLE_READERS)),
    # 个别文档另有模块直接读(W109 核对):放在通用的文档规则前面,第一个命中生效。
    (r"^docs/contributing\.md$",                         lambda m: ["test_docs_consistency", "test_mutation_exit_codes",
                                                                    "test_v1_run_env"]),
    (r"^docs/command-reference\.md$",                    lambda m: ["test_docs_consistency", "test_v1_unclaimable_stop"]),
    (r"^docs/protocol-spec\.md$",                        lambda m: ["test_docs_consistency", "test_v1_shipped"]),
    (r"^(docs/.*\.md|README\.md|INSTALL\.md)$",          lambda m: ["test_docs_consistency"]),
    (r"pair-protocol/references/contract-templates\.md$", lambda m: ["test_docs_consistency", "test_v1_prompts_match",
                                                                    "test_v1_contract_unclarified"]),
    (r"pair-protocol/references/rules\.md$",             lambda m: ["test_docs_consistency", "test_v1_done_questions",
                                                                    "test_v1_prompts_match"]),
    (r"pair-protocol/(SKILL\.md|references/)",           lambda m: ["test_docs_consistency", "test_v1_prompts_match"]),
    (r"pair-protocol/scripts/pair\.py$",                 lambda m: ALL),
]


def all_test_ids(patterns=None):
    """收集测试 id。patterns 为模块名的模糊匹配。"""
    loader = unittest.TestLoader()
    out = []

    def walk(suite):
        for t in suite:
            if isinstance(t, unittest.TestSuite):
                walk(t)
            elif isinstance(t, unittest.loader._FailedTest):
                sys.stderr.write("!! 无法导入:%s\n" % t.id())
                raise SystemExit(2)
            else:
                out.append(t.id())

    walk(loader.discover(str(HERE), top_level_dir=str(HERE)))
    if patterns:
        out = [i for i in out
               if any(p.lower() in i.split(".")[0].lower() for p in patterns)]
    return sorted(out)


def changed_files():
    """工作区里改动过的文件(含未跟踪),仓库根的相对路径。"""
    proc = subprocess.run(["git", "status", "--porcelain"], cwd=str(REPO),
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    files = []
    for line in proc.stdout.decode("utf-8", "replace").splitlines():
        if not line.strip():
            continue
        path = line[3:].strip().strip('"')
        if " -> " in path:                      # 重命名
            path = path.split(" -> ")[-1]
        if path.endswith("/"):                  # 未跟踪目录:展开
            for p in (REPO / path).rglob("*"):
                if p.is_file():
                    files.append(str(p.relative_to(REPO)))
        else:
            files.append(path)
    return files


def modules_for(files):
    """返回 (模块名集合, 说明行)。ALL 表示跑全量。"""
    picked, why = set(), []
    for f in files:
        if f.endswith((".pyc", ".DS_Store")) or "__pycache__" in f:
            continue
        for pat, fn in CHANGED_RULES:
            m = re.search(pat, f)
            if m:
                got = fn(m)
                if got is ALL:
                    return ALL, ["%s → 全量" % f]
                if got:
                    picked.update(got)
                    why.append("%s → %s" % (f, ", ".join(got)))
                break
        else:
            return ALL, ["%s → 无匹配规则,保守跑全量" % f]
    return picked, why


# `FAIL:` / `ERROR:` 行的两种形态(W62,开工前审查 ⑲):
#   3.11+  FAIL: test_x (module.Class.test_x)
#   3.10-  FAIL: test_x (module.Class)
# subTest 失败时括号之后还跟着参数,如 `(i=1)` —— 只取第一对括号。与 mutation_check.py 的 FAIL_RE 同一个口径。
FAIL_LINE = re.compile(r"^(?:FAIL|ERROR): (\w+) \(([\w.]+)\)", re.M)


def failed_ids(outputs):
    """各分片输出里红着的用例 ID(`模块.类.方法`)。"""
    out = set()
    for text in outputs:
        for method, path in FAIL_LINE.findall(text):
            out.add(path if path.endswith("." + method) else path + "." + method)
    return out


def junit_xml(ids, failed, skipped=frozenset()):
    """这一次收集到的用例写成 JUnit XML:`classname` = ID 去掉最后一段,`name` = 最后一段;红的带 `<failure/>`,
    跳过的带 `<skipped/>`(W105,契约「测试报告写出跳过」—— 跳过不是跑过,W61 的"不再跑的用例"靠它看得见)。
    红优先:同一条既红又跳过(不会发生)时写 `<failure/>`。"""
    from xml.sax.saxutils import quoteattr
    cases = []
    for i in ids:
        cls, _, name = i.rpartition(".")
        body = "<failure/>" if i in failed else "<skipped/>" if i in skipped else ""
        cases.append("  <testcase classname=%s name=%s>%s</testcase>" % (quoteattr(cls), quoteattr(name), body))
    n_fail = len(set(failed) & set(ids))
    n_skip = len((set(skipped) - set(failed)) & set(ids))
    return ('<?xml version="1.0" encoding="utf-8"?>\n<testsuites>\n'
            '<testsuite name="conformance" tests="%d" failures="%d" skipped="%d">\n'
            "%s\n</testsuite>\n</testsuites>\n" % (len(ids), n_fail, n_skip, "\n".join(cases)))


# 分片的跳过集合(W105)。`-q` 的输出里看不到哪条跳过,所以每个分片不再用 `python -m unittest -q`,
# 而是由本文件的 `--shard` 模式跑:运行器与 `-q` 相同(TextTestRunner,verbosity=0,输出逐字一样),
# 跑完把跳过的 ID 写进一个临时文件。
_HOLDER = re.compile(r"^\w+ \(([\w.]+)\)$")   # setUpClass (模块.类) / setUpModule (模块) 抛 SkipTest 时的占位


def skipped_ids(result_skipped, shard_ids):
    """unittest 的 `result.skipped` → 这个分片里被跳过的用例 ID 集合。
    类或模块级的跳过(`setUpClass`/`setUpModule` 里 `SkipTest`)只留一个占位,展开成它管着的那些用例。"""
    out = set()
    for test, _ in result_skipped:
        tid = test.id()
        m = _HOLDER.match(tid)
        if m:
            prefix = m.group(1) + "."
            out.update(i for i in shard_ids if i.startswith(prefix))
        else:
            out.add(tid)
    return out


def shard_main(argv):
    """`run.py --shard <跳过清单路径> [-f] <ID…>`:一个分片。退出码与 `python -m unittest -q` 相同(全绿 0,否则 1)。"""
    skips_path, rest = argv[0], list(argv[1:])
    failfast = bool(rest) and rest[0] == "-f"
    if failfast:
        rest = rest[1:]
    suite = unittest.defaultTestLoader.loadTestsFromNames(rest)
    result = unittest.TextTestRunner(verbosity=0, failfast=failfast).run(suite)
    Path(skips_path).write_text("\n".join(sorted(skipped_ids(result.skipped, rest))), encoding="utf-8")
    return 0 if result.wasSuccessful() else 1


def shard(ids, n):
    """轮转分片。按 id 轮转而不是按模块,因为模块之间用例数差 10 倍。"""
    return [ids[i::n] for i in range(n) if ids[i::n]]


def child_env():
    """分片进程的环境(W113):去掉 `PYTHONDONTWRITEBYTECODE`,其余照旧。agent 会话带着它,使用者与 CI 没有;带着跑就从不产生
    `__pycache__`,本地全绿证明不了别处也绿。对已经启动的解释器删环境变量无效,所以清在起子进程这里;不动调用方的 `os.environ`。"""
    env = dict(os.environ)
    env.pop("PYTHONDONTWRITEBYTECODE", None)
    return env


def run(ids, jobs, junit=None, failfast=False):
    if not ids:
        print("没有要跑的测试。")
        return 0
    jobs = max(1, min(jobs, len(ids)))
    shards = shard(ids, jobs)
    t0 = time.time()
    import tempfile
    skipdir = Path(tempfile.mkdtemp(prefix="run-skips-"))
    skipfiles = [skipdir / ("%d.txt" % k) for k in range(len(shards))]
    procs = [subprocess.Popen(
        [sys.executable, str(Path(__file__).resolve()), "--shard", str(f)] + (["-f"] if failfast else []) + s,
        cwd=str(HERE), env=child_env(), stdout=subprocess.PIPE, stderr=subprocess.STDOUT) for s, f in zip(shards, skipfiles)]
    if failfast:
        outs, codes = _first_failure(procs)
    else:
        outs = [p.communicate()[0].decode("utf-8", "replace") for p in procs]
        codes = [p.returncode for p in procs]
    elapsed = time.time() - t0
    skipped = set()
    for f in skipfiles:
        if f.exists():                         # 被 --failfast 停掉的分片没写
            skipped.update(x for x in f.read_text(encoding="utf-8").splitlines() if x)
    shutil.rmtree(str(skipdir), ignore_errors=True)

    bad = [o for o, c in zip(outs, codes) if c != 0]
    for o in bad:
        sys.stdout.write(o.rstrip() + "\n")

    if junit:
        path = Path(junit)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(junit_xml(ids, failed_ids(outs), skipped), encoding="utf-8")

    n_fail = sum(len(re.findall(r"^(?:FAIL|ERROR):", o, re.M)) for o in bad)
    print("\n%d 个测试 / %d 进程 / %.1fs — %s"
          % (len(ids), len(shards), elapsed,
             "全绿" if not bad else "失败 %d 项" % n_fail))
    return 0 if not bad else 1


def _first_failure(procs):
    """`--failfast`(W103 变异回退的第二段):任一分片红了就停掉其余分片。被停掉的分片不算红,输出照收。"""
    import threading
    outs, codes = [""] * len(procs), [None] * len(procs)
    failed = threading.Event()

    def reap(i, p):
        outs[i] = p.communicate()[0].decode("utf-8", "replace")
        codes[i] = p.returncode
        if p.returncode != 0 and not stopped[i]:
            failed.set()

    stopped = [False] * len(procs)
    threads = [threading.Thread(target=reap, args=(i, p)) for i, p in enumerate(procs)]
    for t in threads:
        t.start()
    while any(t.is_alive() for t in threads):
        if failed.wait(0.2):
            for i, p in enumerate(procs):
                if p.poll() is None:
                    stopped[i] = True
                    p.kill()
            break
    for t in threads:
        t.join()
    codes = [0 if stopped[i] else c for i, c in enumerate(codes)]
    return outs, codes


def check_env(python="python3"):
    """跑用例之前的两项前提(W40)。返回问题说明的列表;空列表表示都满足。

    harness 用 **PATH 上的 `python3`** 起 `pair.py`,`init` 的用例还要它跑 pytest 基线。它与跑 `run.py` 的解释器不是同一个版本时,
    测的就不是你以为的那个 Python(3.9 跑全绿、`pair.py` 其实是被 3.14 起的);它 import 不了 pytest 时,17 条 `init` 用例全红、
    报错只有 `1 != 0`。两件事都在起子进程之前查,不满足就不跑。
    """
    exe = shutil.which(python)
    if exe is None:
        return ["PATH 上找不到 %s —— harness 用它起 pair.py。" % python]
    problems = []
    mine = "%d.%d" % sys.version_info[:2]
    probe = subprocess.run([exe, "-c", "import sys; print('%d.%d' % sys.version_info[:2])"],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    theirs = probe.stdout.decode("utf-8", "replace").strip() or "(问不出版本)"
    if theirs != mine:
        problems.append(
            "PATH 上的 %s(%s)是 Python %s,跑 run.py 的是 Python %s(%s)。\n"
            "    harness 用 PATH 上的那个起 pair.py —— 测的会是 %s,不是 %s。\n"
            "    修法:让两者一致,比如用 PATH 上的 python3 跑:python3 tests/conformance/run.py"
            % (python, exe, theirs, mine, sys.executable, theirs, mine))
    has_pytest = subprocess.run([exe, "-c", "import pytest"],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    if not has_pytest:
        problems.append(
            "PATH 上的 %s(%s)import 不了 pytest —— init 的用例在 Python 项目里要它跑基线,缺了会红一片、只报 1 != 0。\n"
            "    修法:%s -m pip install pytest" % (python, exe, exe))
    return problems


def default_jobs():
    """不带 `-j` 时的进程数(W120):核数的一半,至少 1;拿不到核数时 2。
    用例都在起真的子进程,占满全部核时这台机器上的人没法同时用。与 `mutation_check.py` 里的那份同义。"""
    cores = os.cpu_count()
    return max(1, cores // 2) if cores else 2


def main(argv=None):
    ap = argparse.ArgumentParser(
        prog="run.py", description="一致性测试的并行运行器")
    ap.add_argument("patterns", nargs="*", help="模块名的模糊匹配,如 memory flows")
    ap.add_argument("-j", "--jobs", type=int, default=default_jobs(),
                    help="并行进程数(默认=核数的一半,至少 1)")
    ap.add_argument("--changed", action="store_true",
                    help="只跑与工作区改动相关的测试")
    ap.add_argument("--list", action="store_true", help="只列出会跑哪些,不执行")
    ap.add_argument("--failfast", action="store_true",
                    help="任一分片出现失败就停掉其余分片(W103 变异回退的第二段用)")
    ap.add_argument("--exclude", metavar="模块", action="append", default=[],
                    help="不跑这个模块(整名,可重复;W103 变异回退的第二段用)")
    ap.add_argument("--junit-xml", metavar="路径", default=None,
                    help="跑完另写一份 JUnit XML(W62);不给时输出与行为不变")
    ap.add_argument("--paths", metavar="路径", nargs="+", default=None,
                    help="按给定的改动路径(仓库根的相对路径)选模块,规则同 --changed(W109,给 affected_test_cmd 的 {paths} 用)")
    args = ap.parse_args(argv)

    patterns = list(args.patterns)
    exact = None                                    # --paths 选出的模块整名;None = 按 patterns 模糊匹配
    if args.paths is not None:
        if patterns or args.changed:
            ap.error("--paths 不能和 --changed 或模块名一起用")
        mods, why = modules_for(args.paths)
        for line in why[:12]:
            print("  %s" % line)
        if len(why) > 12:
            print("  …… 另有 %d 条" % (len(why) - 12))
        known = {i.split(".")[0] for i in all_test_ids()}
        if mods is not ALL and set(mods) - known:
            # 规则指向的模块不在了(删了或改了名):猜不出谁受影响,保守跑全量。
            print("  规则选中的模块不存在:%s → 保守跑全量" % " ".join(sorted(set(mods) - known)))
            mods = ALL
        if mods is ALL:
            print("→ 跑全量\n")
        elif not mods:
            print("→ 没有相关测试。")
            if args.junit_xml:                      # 旧报告不能留着冒充这一次
                path = Path(args.junit_xml)
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(junit_xml([], set()), encoding="utf-8")
            return 0
        else:
            exact = set(mods)
            print("→ 只跑:%s\n" % " ".join(sorted(exact)))
    if args.changed:
        if patterns:
            ap.error("--changed 不能和模块名一起用")
        files = changed_files()
        if not files:
            print("工作区没有改动 —— 没有要跑的测试。")
            return 0
        mods, why = modules_for(files)
        for line in why[:12]:
            print("  %s" % line)
        if len(why) > 12:
            print("  …… 另有 %d 条" % (len(why) - 12))
        if mods is ALL:
            print("→ 跑全量\n")
        elif not mods:
            print("→ 没有相关测试。")
            return 0
        else:
            patterns = sorted(mods)
            print("→ 只跑:%s\n" % " ".join(patterns))

    ids = all_test_ids(patterns) if exact is None else [i for i in all_test_ids() if i.split(".")[0] in exact]
    if args.exclude:
        drop = set(args.exclude)
        ids = [i for i in ids if i.split(".")[0] not in drop]
    if patterns and not ids:
        # --changed 选不出测试是正常的(改的是 examples/),那条路径在上面就返回了。
        # 走到这里说明是人手打的模式匹配不到东西 —— 多半是拼错了。
        # 这时候返回 0 等于告诉他"测试通过了",是最坏的一种假绿。
        sys.stderr.write("没有模块匹配 %s。可用模块:\n  %s\n"
                         % (" ".join(patterns),
                            "\n  ".join(sorted({i.split(".")[0]
                                                for i in all_test_ids()}))))
        return 2
    if args.list:
        for i in ids:
            print(i)
        print("\n共 %d 个" % len(ids))
        return 0
    problems = check_env()
    if problems:
        sys.stderr.write("运行环境不满足,没有跑任何用例:\n\n  - %s\n\n见 docs/contributing.md「两条必跑的命令」。\n"
                         % "\n  - ".join(problems))
        return 3
    return run(ids, args.jobs, junit=args.junit_xml, failfast=args.failfast)


if __name__ == "__main__":
    if sys.argv[1:2] == ["--shard"]:
        sys.exit(shard_main(sys.argv[2:]))
    sys.exit(main())
