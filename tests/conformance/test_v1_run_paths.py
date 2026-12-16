# -*- coding: utf-8 -*-
"""W109:`run.py --paths` 按给定路径选测试;依赖规则逐条核对。

契约「按给定路径选测试」:

- `run.py --paths <路径…>` 按 `CHANGED_RULES` 选模块,与 `--changed` 同一套规则、同一个"第一个命中生效、无匹配跑全量"的口径;
- 选中全量就跑全量;选不出模块时不跑用例,给了 `--junit-xml` 仍写一份空的报告(旧报告不能留着冒充这一次),以 0 退出;
- 规则核对:每个测试模块读的仓库路径都被规则映射到该模块或全量;`examples/` 的缺口补上;核对由用例守住;
- 不给 `--paths` 时行为与现在逐条一致。

**选出来的是模块整名**:`--changed` 把规则的结果当模糊匹配(`test_v1_report` 会带上 `test_v1_report_understand` 等),
`--paths` 按整名取 —— 给测试文件"只跑它所在模块"(加上导入它的模块,见下)。规则本身两边共用 `modules_for`。

**规则核对怎么做**:静态扫描每个 `tests/conformance/test_*.py`,找两类"读":
① 由仓库根拼出的路径(`REPO / "examples" / …`、`HERE.parents[1] / …`、`Path(__file__).resolve().parents[2]`,
以及由它们赋值得来的常量,`from harness import REPO` 也认);② `import`/`from … import` 同目录的模块(导入就是读它的源码)。
每一条读到的路径交给 `modules_for`,结果必须是全量或含这个模块。
扫描做不到完备:运行时拼出来的路径(循环里的字符串、函数参数)看不见,这类靠完成时的全量兜底(契约「受影响测试相对上次绿」"不做"一栏)。
"""

import ast
import contextlib
import io
import posixpath
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path.insert(0, str(HERE))
import run as RUN  # noqa: E402

CONF_REL = "tests/conformance"
PAIR_REL = ".agents/skills/pair-protocol/scripts/pair.py"
# harness 导出的、指向真实仓库的名字(`from harness import REPO` 之后 `REPO / "examples"` 也是读仓库)。
HARNESS_NAMES = {"REPO": "", "SKILL_SRC": ".agents/skills/pair-protocol"}


# ---- 静态扫描 ---------------------------------------------------------------------------------

def _norm(p):
    p = posixpath.normpath(p)
    return "" if p == "." else p


def module_reads(path, conf_rel=CONF_REL):
    """一个测试模块读的仓库路径(仓库根的相对路径)。`path` 是模块文件,`conf_rel` 是它所在目录相对仓库根的位置。"""
    path = Path(path)
    own = posixpath.join(conf_rel, path.name)
    tree = ast.parse(path.read_text(encoding="utf-8"))
    env = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "harness":
            for a in node.names:
                if a.name in HARNESS_NAMES:
                    env[a.asname or a.name] = HARNESS_NAMES[a.name]

    def ev(node):
        if isinstance(node, ast.Name):
            return own if node.id == "__file__" else env.get(node.id)
        if isinstance(node, ast.Call):
            f = node.func
            if isinstance(f, ast.Name) and f.id == "Path" and len(node.args) == 1:
                return ev(node.args[0])
            if isinstance(f, ast.Attribute) and f.attr in ("resolve", "absolute") and not node.args:
                return ev(f.value)
            if isinstance(f, ast.Attribute) and f.attr == "joinpath":
                base = ev(f.value)
                parts = [a.value for a in node.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
                if base is not None and parts and len(parts) == len(node.args):
                    return _norm(posixpath.join(base, *parts))
            return None
        if isinstance(node, ast.Attribute) and node.attr == "parent":
            b = ev(node.value)
            return None if b is None else _norm(posixpath.dirname(b))
        if (isinstance(node, ast.Subscript) and isinstance(node.value, ast.Attribute)
                and node.value.attr == "parents"):
            b, k = ev(node.value.value), node.slice
            if b is not None and isinstance(k, ast.Constant) and isinstance(k.value, int):
                for _ in range(k.value + 1):
                    b = posixpath.dirname(b)
                return _norm(b)
            return None
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Div):
            b = ev(node.left)
            if b is not None and isinstance(node.right, ast.Constant) and isinstance(node.right.value, str):
                return _norm(posixpath.join(b, node.right.value))
        return None

    for node in ast.walk(tree):                     # 先收常量:REPO = …、DEMO = REPO / "examples" / …
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            v = ev(node.value)
            if v is not None:
                env[node.targets[0].id] = v
    out = set()
    for node in ast.walk(tree):
        if isinstance(node, (ast.BinOp, ast.Call)):
            v = ev(node)
            if v:
                out.add(v)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for n in names:
                if n and (path.parent / (n + ".py")).exists():
                    out.add(posixpath.join(conf_rel, n + ".py"))
    out.discard(own)
    return out


def rule_gaps(conf_dir, modules_for, conf_rel=CONF_REL):
    """{读到的路径: [读它、却没被规则选中的模块]}。空 = 核对通过。"""
    gaps = {}
    for f in sorted(Path(conf_dir).glob("test_*.py")):
        for p in sorted(module_reads(f, conf_rel)):
            picked, _ = modules_for([p])
            if picked is RUN.ALL or f.stem in picked:
                continue
            gaps.setdefault(p, []).append(f.stem)
    return gaps


# ---- 在进程里调 run.main ------------------------------------------------------------------------

def main(*argv):
    """进程内调 `run.main`;真跑用例的出口(`run`)换成报错的桩 —— 这里只测选择,误入全量会在进程里跑一整套。"""
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), \
            mock.patch.object(RUN, "run", side_effect=AssertionError("进程内不该真跑用例:%r" % (argv,))):
        try:
            rc = RUN.main(list(argv))
        except SystemExit as e:
            rc = e.code
    return rc, out.getvalue(), err.getvalue()


def listed_modules(*paths):
    rc, out, err = main("--paths", *paths, "--list")
    assert rc == 0, (rc, out, err)
    return {ln.split(".")[0] for ln in out.splitlines() if re.match(r"^test_\w+\.\w+\.\w+", ln)}


def all_modules():
    """全部测试模块。不在导入时算:discover 正在导入本模块时再 discover 一遍,会把本模块漏掉。"""
    return {i.split(".")[0] for i in RUN.all_test_ids()}


class TestPathsSelect(unittest.TestCase):

    def test_给测试文件_只跑它所在模块(self):
        self.assertEqual(listed_modules("tests/conformance/test_v1_cli.py"), {"test_v1_cli"})

    def test_按整名取_不按模糊匹配(self):
        """`test_v1_report` 作模糊匹配会带上 `test_v1_report_understand` 等;--paths 只取它和导入它的。"""
        got = listed_modules("tests/conformance/test_v1_report.py")
        self.assertEqual(got, set(RUN.with_importers("test_v1_report")))
        fuzzy = {m for m in all_modules() if "test_v1_report" in m}
        self.assertTrue(fuzzy - got, "前提:模糊匹配确实会多选")

    def test_被导入的测试模块_导入它的也跑_取传递闭包(self):
        got = listed_modules("tests/conformance/test_v1_effective.py")
        self.assertIn("test_v1_report_since", got)
        self.assertIn("test_v1_report_anchored", got, "test_v1_report_anchored 经 test_v1_report_since 间接导入它")

    def test_给_pair_py_跑全量(self):
        self.assertEqual(listed_modules(PAIR_REL), all_modules())

    def test_命中全量的路径与别的路径一起给_仍跑全量(self):
        self.assertEqual(listed_modules("tests/conformance/test_v1_cli.py", PAIR_REL), all_modules())
        self.assertEqual(listed_modules(PAIR_REL, "tests/conformance/test_v1_cli.py"), all_modules())

    def test_没有匹配规则的路径_跑全量(self):
        self.assertEqual(listed_modules("某个/没有规则的/文件.txt"), all_modules())

    def test_examples_下的路径_选中读样板项目的模块(self):
        got = listed_modules("examples/demo-project/docs/PLAN.md")
        for m in ("test_v1_shipped", "test_v1_proposal_paths_complete", "test_v1_make_demo_tracked"):
            self.assertIn(m, got)
        self.assertNotEqual(got, all_modules())

    def test_多个路径_选中的并起来(self):
        got = listed_modules("tests/conformance/test_v1_cli.py", "tests/conformance/test_v1_os_files_list.py")
        self.assertEqual(got, {"test_v1_cli", "test_v1_os_files_list"})

    def test_规则选中的模块不存在_保守跑全量(self):
        rules = [(r"^gone/", lambda m: ["test_不存在的模块"])] + RUN.CHANGED_RULES
        with mock.patch.object(RUN, "CHANGED_RULES", rules):
            self.assertEqual(listed_modules("gone/x"), all_modules())

    def test_与_changed_或模块名一起用_是用法错误(self):
        self.assertEqual(main("--paths", "a", "--changed")[0], 2)
        self.assertEqual(main("test_v1_cli", "--paths", "a")[0], 2)

    def test_与_changed_同一套规则(self):
        """两边都走 `modules_for`:把规则换成一条,--paths 的选择跟着变。"""
        rules = [(r".*", lambda m: ["test_v1_os_files_list"])]
        with mock.patch.object(RUN, "CHANGED_RULES", rules):
            self.assertEqual(listed_modules(PAIR_REL), {"test_v1_os_files_list"})


class TestPathsNothingSelected(unittest.TestCase):
    """选不出模块:不跑用例,报告照写(空的),退出码 0。现有规则里没有映到空集的了(examples/ 补上了),用一条假规则造。"""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="w109-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        rules = [(r"^nothing/", lambda m: [])] + RUN.CHANGED_RULES
        p = mock.patch.object(RUN, "CHANGED_RULES", rules)
        p.start()
        self.addCleanup(p.stop)

    def test_写空报告_覆盖旧报告_退出码_0(self):
        report = self.tmp / "junit.xml"
        report.write_text('<testsuites><testsuite><testcase classname="old" name="t"><failure/></testcase>'
                          '</testsuite></testsuites>', encoding="utf-8")
        rc, out, err = main("--paths", "nothing/x", "--junit-xml", str(report))
        self.assertEqual(rc, 0, out + err)
        root = ET.parse(str(report)).getroot()
        self.assertEqual(root.findall(".//testcase"), [], "报告该是空的,不是旧的那份")

    def test_报告目录不存在也写(self):
        report = self.tmp / "sub" / "dir" / "junit.xml"
        rc, _, _ = main("--paths", "nothing/x", "--junit-xml", str(report))
        self.assertEqual(rc, 0)
        self.assertTrue(report.exists())

    def test_没给_junit_xml_不写文件_退出码_0(self):
        rc, out, _ = main("--paths", "nothing/x")
        self.assertEqual(rc, 0)
        self.assertIn("没有相关测试", out)


class TestPathsEndToEnd(unittest.TestCase):
    """真跑一次:子进程 `run.py --paths <测试文件> --junit-xml`,报告里只有那个模块,用例数与 --list 一致。"""

    def test_只跑选中的模块_报告与_list_一致(self):
        tmp = Path(tempfile.mkdtemp(prefix="w109-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        report = tmp / "junit.xml"
        target = "tests/conformance/test_v1_os_files_list.py"
        proc = subprocess.run([sys.executable, str(HERE / "run.py"), "-j", "2", "--paths", target,
                               "--junit-xml", str(report)], cwd=str(REPO),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.assertEqual(proc.returncode, 0, proc.stdout.decode("utf-8", "replace"))
        names = {c.get("classname").split(".")[0] for c in ET.parse(str(report)).getroot().iter("testcase")}
        self.assertEqual(names, {"test_v1_os_files_list"})
        expect = [i for i in RUN.all_test_ids() if i.startswith("test_v1_os_files_list.")]
        self.assertEqual(len(list(ET.parse(str(report)).getroot().iter("testcase"))), len(expect))


class TestWithoutPathsUnchanged(unittest.TestCase):
    """不给 --paths:模块名仍是模糊匹配,--changed 的出口不变。"""

    def test_模块名仍按模糊匹配(self):
        rc, out, _ = main("test_v1_report", "--list")
        self.assertEqual(rc, 0)
        got = {ln.split(".")[0] for ln in out.splitlines() if re.match(r"^test_\w+\.\w+\.\w+", ln)}
        self.assertEqual(got, {m for m in all_modules() if "test_v1_report" in m})

    def test_changed_选不出时不写报告_照旧(self):
        """`--changed` 选不出模块时的出口不动(契约:不改 --changed)。"""
        tmp = Path(tempfile.mkdtemp(prefix="w109-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        report = tmp / "junit.xml"
        rules = [(r".*", lambda m: [])]
        with mock.patch.object(RUN, "CHANGED_RULES", rules), \
                mock.patch.object(RUN, "changed_files", return_value=["x"]):
            rc, out, _ = main("--changed", "--junit-xml", str(report))
        self.assertEqual(rc, 0)
        self.assertFalse(report.exists())


# ---- 规则核对 ----------------------------------------------------------------------------------

class TestRulesCoverEveryRead(unittest.TestCase):

    def test_每个模块读的仓库路径_都被规则选中该模块或全量(self):
        gaps = rule_gaps(HERE, RUN.modules_for)
        self.assertEqual(gaps, {}, "下面这些路径改了,读它的模块却不会被选中;在 run.py 的 CHANGED_RULES "
                                   "(或 IMPORTED_BY / EXAMPLE_READERS)里补上:\n%s"
                         % "\n".join("  %s → 漏 %s" % (p, " ".join(m)) for p, m in gaps.items()))

    def test_examples_缺口补上了(self):
        picked, _ = RUN.modules_for(["examples/make-demo.py"])
        self.assertTrue(picked is RUN.ALL or "test_v1_shipped" in picked, picked)

    def test_IMPORTED_BY_没有多余的条目(self):
        """表里的每一条都是真的导入:多余的只多跑几秒,但会让人以为扫描看见了它。"""
        for name, importers in RUN.IMPORTED_BY.items():
            for imp in importers:
                with self.subTest(被导入=name, 导入者=imp):
                    reads = module_reads(HERE / (imp + ".py"))
                    self.assertIn("%s/%s.py" % (CONF_REL, name), reads)


class TestScannerSeesReads(unittest.TestCase):
    """扫描本身不能退化成什么都看不见(那样核对恒绿)。几条已知的读:"""

    def test_已知的读都扫得到(self):
        cases = {
            "test_v1_shipped": ["examples/make-demo.py", "examples/demo-project/docs/PLAN.md"],
            "test_mutation_exit_codes": ["tests/conformance/mutation_check.py", "docs/contributing.md"],
            "test_v1_report_since": ["tests/conformance/test_v1_effective.py"],
            "test_v1_proposal_paths_complete": ["examples/demo-project/.pair/config.json"],
        }
        for mod, paths in cases.items():
            reads = module_reads(HERE / (mod + ".py"))
            for p in paths:
                with self.subTest(模块=mod, 路径=p):
                    self.assertIn(p, reads)

    def test_新增读取路径却没补规则_核对变红(self):
        """造一个只读 `examples/新样板` 的假模块:按现有规则它不在 EXAMPLE_READERS 里,核对报出来。"""
        tmp = Path(tempfile.mkdtemp(prefix="w109-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "test_fake_reader.py").write_text(
            "from pathlib import Path\n"
            "REPO = Path(__file__).resolve().parents[2]\n"
            "SAMPLE = REPO / 'examples' / '新样板' / 'a.md'\n"
            "from harness import REPO as R2\n"
            "DOC = R2 / 'docs' / 'contributing.md'\n",
            encoding="utf-8")
        gaps = rule_gaps(tmp, RUN.modules_for)
        self.assertEqual(gaps.get("examples/新样板/a.md"), ["test_fake_reader"])
        self.assertEqual(gaps.get("docs/contributing.md"), ["test_fake_reader"])

    def test_新增导入却没补规则_核对变红(self):
        tmp = Path(tempfile.mkdtemp(prefix="w109-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / "test_base_x.py").write_text("X = 1\n", encoding="utf-8")
        (tmp / "test_user_y.py").write_text("from test_base_x import X\n", encoding="utf-8")
        gaps = rule_gaps(tmp, RUN.modules_for)
        self.assertEqual(gaps.get("tests/conformance/test_base_x.py"), ["test_user_y"])


if __name__ == "__main__":
    unittest.main()
