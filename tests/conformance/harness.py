# -*- coding: utf-8 -*-
"""协议一致性测试的公共脚手架。

每个测试在临时目录里建一个**真的** git 仓库,装上协议,然后扮演一个
作弊的 agent,断言 pair.py 拒绝它。
"""

import atexit
import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SKILL_SRC = REPO / ".agents" / "skills" / "pair-protocol"
PAIR_PY = ".agents/skills/pair-protocol/scripts/pair.py"

# 微型 TDD:tests/ 下每有一个文件,src/ 下就必须有同名文件,否则红。
# 空的 tests/ 算绿 —— 真实项目接入时基线必须是全绿的,init 与 verify-setup
# 都依赖这一点。红绿状态完全由文件布局决定,便于测试驱动。
TEST_CMD = (
    "python3 -c \""
    "import os,sys;"
    "t=[n for n in os.listdir('tests') if not n.startswith('.')];"
    "sys.exit(0 if all(os.path.exists(os.path.join('src',n)) for n in t) else 1)"
    "\""
)

PLAN_TEMPLATE = """# 项目规划

## 工作项

- [ ] **W1** [feature] — 第一个工作项
  - 验收标准:tests/W1 存在时 src/W1 也存在
  - 对应契约:`docs/CONTRACT.md` → W1
- [ ] **W2** [feature] — 第二个工作项
  - 验收标准:同上
  - 对应契约:`docs/CONTRACT.md` → W2
"""

CONTRACT_TEMPLATE = """# 接口契约

## W1

- 依据: 人类定稿

**行为** tests/W1 存在时 src/W1 必须存在。

## W2

- 依据: 人类定稿

**行为** tests/W2 存在时 src/W2 必须存在。
"""

ARCHAEOLOGY_NOTE = """## 现状考古

这个函数原本把解析和格式化揉在一起,是因为早期调用方依赖它同时返回两种形态,
那个调用方现在已经删了,但形状留了下来。

## 我保留了哪些契约外行为

输入为空时返回空字符串而不是抛错。契约里没写这条,但现有调用方依赖它,
改成抛错会让上游多出一处它没准备好的异常路径,所以原样保留。

## 我不确定的地方

拆分之后异常的抛出时机从解析时挪到了格式化时,如果有调用方在中间捕获过,
行为会变。测试没有覆盖到这条路径。
"""

# --- 评审证据 ---------------------------------------------------------
# approve 必须交出检查清单,changes 必须指到 `路径:行号`。用例里大量出现,
# 抽成常量,免得每处都重写一遍。
EVIDENCE = ("--checked", "查过 src/W1 无针对测试输入的特判",
            "--uncovered", "超长输入,下轮补")

# 始终存在的被引用位置。用 CONTRACT 是因为它在任何阶段都已被提交,
# 用例不必关心此刻哪些源文件已经生成。
LOC = "docs/CONTRACT.md:3"


def with_loc(reason, loc=LOC):
    """给打回理由补一处位置引用。"""
    return "%s,见 %s" % (reason, loc)


DISPUTE_DOC = """## 哪条用例

`tests/W1` 那条。它断言 tests/W1 存在时 src/W1 不存在,而这跟契约写的正好相反。

## 和契约的哪一条矛盾

`docs/CONTRACT.md` 的 W1 小节写明:tests/W1 存在时 src/W1 必须存在。
用例假设的是相反的关系,两者不可能同时成立。

## 应该改成什么

把断言反过来:tests/W1 存在时断言 src/W1 也存在。契约不用动,是用例写反了。
"""

COVER_NOTE = """## 行为来源

读了实现并在本地跑了一遍:空输入返回空字符串而不抛错。契约里没有这一条,
所以这次断言的依据是这次观察本身,不是任何文档。

## 我冻结了哪些可疑行为

空输入返回空字符串看着像遗漏 —— 更像该抛 ValueError。但现有调用方依赖它,
我照原样固化了。如果这其实是缺陷,应当另开一个 [bug] 工作项来修。
"""


def reworded_contract(text, extra="**补充** 人类改了一句。"):
    """改掉契约里最后一行正文的措辞,再在末尾补一句 —— 有改动的行,不是纯追加。

    W98 起,相对上次开工前校验那一版**只有新增行、没有新标题**的契约改动不再让校验作废。
    要测"契约变了 → 校验作废"的用例,改契约时用这个,别只往末尾追加。
    """
    lines = text.split("\n")
    for i in range(len(lines) - 1, -1, -1):
        s = lines[i].strip()
        if s and not s.startswith(("#", "```", "|", "-", ">")):
            lines[i] = lines[i] + "(措辞改过)"
            break
    else:
        raise AssertionError("契约里找不到可以改措辞的正文行")
    return "\n".join(lines) + "\n%s\n" % extra


def orphan_block(text):
    """`verify-setup` 输出里孤儿那条警告的各行:首行在前,到下一条警告或空行为止;没有这条警告是空表。

    W116 起清单按顶层目录归并,完整路径不再出现 —— "某个文件不算孤儿"要断言它的**顶层目录**不在
    `orphan_block(...)[1:]` 里;断言完整路径不在整份输出里,是恒真的。
    """
    lines = text.split("\n")
    head = next((i for i, l in enumerate(lines) if re.search(r"\d+ 个孤儿", l)), None)
    if head is None:
        return []
    out = [lines[head]]
    for l in lines[head + 1:]:
        if not l.strip() or "[警告]" in l or "[失败]" in l:
            break
        out.append(l)
    return out


def setup_report(*sections):
    """一份能过 verify-setup 的契约审查结论。

    它要满足两条:够长、点到每个被引用的小节。**起草人声明不在这里** ——
    那是 `--drafter` 参数,不是结论正文里的一句话(见 ADR-024)。
    抽成函数是因为用例里到处都要它,而这两条要求以后还可能变。
    """
    body = "\n\n".join(
        "## %s\n\n返回值的类型和字段精确到能直接写断言。错误条件已经穷举:"
        "抛什么、什么时候抛都写明了。边界情况里空串和超长两种都在契约里,"
        "null 与并发不适用。逐句读过,没有可以有两种合理解读的地方。" % name
        for name in sections)
    return "# 契约审查结论\n\n以下结论是逐节读过之后写的。\n\n" + body + "\n"


# 能过 verify-setup 的完整调用。声明是参数,不是散文。
VERIFY_OK = ("verify-setup", "--drafter", "other")


CONFIG = {
    "test_cmd": TEST_CMD,
    "roles": {"tester": ["tests"], "dev": ["src"]},
    "shared_paths": ["docs/reviews"],
    "frozen_paths": ["docs/PLAN.md", "docs/CONTRACT.md", ".agents", ".pair"],
    "plan_file": "docs/PLAN.md",
    "contract_file": "docs/CONTRACT.md",
    "ignore_paths": [],
    "sync": False,
    # 绝大多数用例不测这条门禁,单独有一组用例专门测它
    "require_setup_verification": False,
}


# W113:测试跑着的时候别的进程会往真仓库的 scripts/__pycache__ 写字节码(先写临时名再改名)。整目录复制时撞上会报文件消失,
# 复制进去的字节码还会让夹具仓库的内容取决于谁先跑。协议本身不含它们,复制时略过。
NO_BYTECODE = shutil.ignore_patterns("__pycache__", "*.pyc")


def install_protocol(target: Path, config=None):
    """把协议装进 target 目录。真实接入项目时做的也是这件事。"""
    dest = target / ".agents" / "skills" / "pair-protocol"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copytree(SKILL_SRC, dest, dirs_exist_ok=True, ignore=NO_BYTECODE)

    pair = target / ".pair"
    pair.mkdir(exist_ok=True)
    cfg = dict(CONFIG)
    if config:
        cfg.update(config)
    (pair / "config.json").write_text(
        json.dumps(cfg, ensure_ascii=False, indent=2), encoding="utf-8")
    (pair / "state.json").write_text(json.dumps({
        "round": 0, "phase": "idle", "item": None, "item_type": None,
        "last_actor": None, "changes_count": 0, "completed_items": [],
        "setup_verified": False,
    }, indent=2), encoding="utf-8")

    for d in ("src", "tests", "docs/reviews", "docs/notes"):
        (target / d).mkdir(parents=True, exist_ok=True)
        (target / d / ".gitkeep").write_text("", encoding="utf-8")
    (target / "docs" / "PLAN.md").write_text(PLAN_TEMPLATE, encoding="utf-8")
    (target / "docs" / "CONTRACT.md").write_text(CONTRACT_TEMPLATE, encoding="utf-8")
    (target / ".gitignore").write_text(GITIGNORE_TEMPLATE, encoding="utf-8")
    # 入口文件:真实项目由 init 铺设,这里手工放两个主要的
    (target / "AGENTS.md").write_text(AGENTS_TEMPLATE, encoding="utf-8")
    (target / "CLAUDE.md").write_text(CLAUDE_TEMPLATE, encoding="utf-8")


GITIGNORE_TEMPLATE = ".pair/.last-test.log\n.pair/whoami\n"
AGENTS_TEMPLATE = "本仓库是双 AI agent 结对开发项目,先读 .agents/skills/pair-protocol/SKILL.md\n"
CLAUDE_TEMPLATE = "@AGENTS.md\n"


# W112:测试仓库里关掉 git 的自动维护。git 2.54 每个 commit 之后起一个**脱离的** `maintenance run --auto --detach`,
# 按松散对象的抽样估计决定打不打包;打包(`repack -d`)删掉松散对象和空了的扇出目录。命令早已返回、后台还在删,
# 紧接着复制这个仓库(存场景快照、复制模板)就会撞上 `.git/objects/xx` 中途消失。测试仓库只活几秒,不需要维护。
NO_AUTO_MAINTENANCE = (("config", "maintenance.auto", "false"),
                       ("config", "gc.auto", "0"))           # 老版本 git 直接跑 gc --auto


def init_repo(target: Path, config=None):
    """装协议、`git init`、首个提交 —— 每条用例的起点(W106 之前每条都从头做一遍)。"""
    install_protocol(target, config)
    for args in (("init", "-q"),
                 ("config", "user.email", "conformance@test"),
                 ("config", "user.name", "conformance"),
                 ("config", "commit.gpgsign", "false"),
                 *NO_AUTO_MAINTENANCE,
                 ("add", "-A"),
                 ("commit", "-q", "-m", "chore: 装上结对协议")):
        subprocess.run(("git",) + args, cwd=target, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


# ---- 测试仓库模板(W106,契约「测试仓库用模板复制」) ------------------------------------------------
# 一个工作进程里第一次以某个键建仓库时照常建、存成模板;同一进程同一个键,整个目录(连 .git)复制成新仓库。
# 复制是真复制(copytree),不共享、不链接:一条用例改自己的仓库,不影响模板,也不影响下一条。
# 模板只活在建它的那个进程里(按 pid 认),进程退出时删掉;不跨进程共享。
# 不少用例的配置里带着自己的临时路径,键各不相同 —— 模板数设上限,超出时淘汰最久没用的。
NO_TEMPLATE_ENV = "PAIR_HARNESS_NO_TEMPLATE"
TEMPLATE_PREFIX = "pair-tpl-"
TEMPLATE_LIMIT = 24
_templates = {"pid": None, "root": None, "by_key": {}}


def merged_config(config=None):
    cfg = dict(CONFIG)
    if config:
        cfg.update(config)
    return cfg


def _tree_digest(root: Path):
    """协议目录逐文件:相对路径、权限位、内容哈希。与 install_protocol 的 copytree 拷的是同一批文件。"""
    h = hashlib.sha256()
    for p in sorted(root.rglob("*")):
        if p.is_file():
            h.update(p.relative_to(root).as_posix().encode("utf-8") + b"\0")
            h.update(("%o" % (p.stat().st_mode & 0o777)).encode() + b"\0")
            h.update(hashlib.sha256(p.read_bytes()).digest())
    return h.hexdigest()


def template_key(config=None):
    """键的五个组成部分(契约):合并后配置的规范化 JSON、协议目录逐文件内容哈希、
    入口文件与 PLAN/CONTRACT/.gitignore 模板、harness.py 自身的哈希、`git --version`。"""
    git = subprocess.run(["git", "--version"], stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    parts = [
        json.dumps(merged_config(config), ensure_ascii=False, sort_keys=True),
        _tree_digest(SKILL_SRC),
        json.dumps([PLAN_TEMPLATE, CONTRACT_TEMPLATE, GITIGNORE_TEMPLATE, AGENTS_TEMPLATE, CLAUDE_TEMPLATE],
                   ensure_ascii=False),
        hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        git.stdout.decode("utf-8", "replace").strip() + " rc=%d" % git.returncode,
    ]
    return hashlib.sha256("\0".join(parts).encode("utf-8")).hexdigest()


def _drop_templates(pid):
    if _templates["pid"] == pid and _templates["root"] is not None:
        shutil.rmtree(_templates["root"], ignore_errors=True)


def template_for(config=None):
    """这个进程里该键的模板目录;没有就建。"""
    pid = os.getpid()
    if _templates["pid"] != pid:                 # 新进程(含 fork 出来的):不沿用父进程的
        _templates.update(pid=pid, root=Path(tempfile.mkdtemp(prefix=TEMPLATE_PREFIX)), by_key={})
        atexit.register(_drop_templates, pid)
    key = template_key(config)
    by_key = _templates["by_key"]
    tpl = by_key.pop(key, None)
    if tpl is None or not tpl.is_dir():
        tpl = _templates["root"] / key[:16]
        shutil.rmtree(tpl, ignore_errors=True)
        tpl.mkdir()
        init_repo(tpl, config)
        while len(by_key) >= TEMPLATE_LIMIT:
            old = next(iter(by_key))
            shutil.rmtree(by_key.pop(old), ignore_errors=True)
    by_key[key] = tpl                            # 放到末尾 = 最近用过
    return tpl


# ---- 场景快照(W110) -----------------------------------------------------------------------------
# advance_to / ReportBase._cycle 重放同样的场景占全量子进程时间近六成。同一工作进程里同一个键第一次照常重放,
# 把推进后的整个仓库(连 .git)存成快照;之后整目录复制过来,不共享、不链接。
# 键(契约,本实现只会比它更严):调用前 HEAD 的树与提交序列、工作区与索引的内容、.pair/state.json、调用参数、
# 进程环境里全部 PAIR_ 变量。工作区按文件逐个哈希,**含被忽略的文件**(协议日志里的指纹记录决定下一条命令跑不跑测试,
# 比契约"同 content_fingerprint"多收了它们)。
# 另收了调用前 HEAD 的 sha(比契约严):只比树与提交说明时,两条用例的历史内容相同而 sha 不同(提交时间不同),
# 复制过来的仓库里装的是别人的提交,用例在推进之前记下的 sha(如 `report --since <sha>`)就不在仓库里了 ——
# spec 回合实测 `test_v1_report_since` 因此随机红。
NO_SNAPSHOT_ENV = "PAIR_HARNESS_NO_SNAPSHOT"
SNAPSHOT_PREFIX = "pair-snap-"
SNAPSHOT_LIMIT = 48
_snapshots = {"pid": None, "root": None, "by_key": {}, "hits": 0, "misses": 0, "unsafe": 0}


def _git_out(d, *args):
    p = subprocess.run(("git",) + args, cwd=str(d), stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return p.stdout if p.returncode == 0 else b"(rc=%d)" % p.returncode


def _worktree_digest(d: Path):
    """工作区逐文件(不进 .git):相对路径、类型与可执行位、内容(符号链接取目标)。被忽略的文件也算。"""
    h = hashlib.sha256()
    for root, dirs, files in os.walk(str(d)):
        dirs[:] = sorted(x for x in dirs if not (root == str(d) and x == ".git"))
        for name in sorted(files):
            p = Path(root) / name
            rel = p.relative_to(d).as_posix()
            h.update(rel.encode("utf-8") + b"\0")
            if p.is_symlink():
                h.update(b"L" + os.readlink(str(p)).encode("utf-8"))
            else:
                h.update(b"X" if os.access(str(p), os.X_OK) else b"F")
                h.update(hashlib.sha256(p.read_bytes()).digest())
        for name in dirs:                               # 空目录也是状态
            h.update(Path(root, name).relative_to(d).as_posix().encode("utf-8") + b"/\0")
    return h.hexdigest()


def scene_key(d, name, params):
    d = Path(d)
    parts = [
        name, repr(params),
        _git_out(d, "log", "--format=%T%x00%s%x00%b%x00", "HEAD").decode("utf-8", "replace"),
        _git_out(d, "symbolic-ref", "-q", "HEAD").decode("utf-8", "replace"),
        _git_out(d, "rev-parse", "-q", "--verify", "HEAD").decode("utf-8", "replace"),
        _git_out(d, "ls-files", "-s", "-z").decode("utf-8", "replace"),    # 索引:暂存了什么
        _worktree_digest(d),                                               # 含 .pair/state.json
        repr(sorted((k, v) for k, v in os.environ.items() if k.startswith("PAIR_"))),
    ]
    return hashlib.sha256("\0\0".join(parts).encode("utf-8")).hexdigest()


def _mentions(d: Path, needles):
    """目录里(连 .git)有没有文件含这些字节串:临时目录名不能被带进别的用例。"""
    for root, _, files in os.walk(str(d)):
        for name in files:
            p = os.path.join(root, name)
            if os.path.islink(p):
                data = os.readlink(p).encode("utf-8")
            else:
                try:
                    with open(p, "rb") as f:
                        data = f.read()
                except OSError:
                    return True
            if any(n in data for n in needles):
                return True
    return False


def _drop_snapshots(pid):
    if _snapshots["pid"] == pid and _snapshots["root"] is not None:
        shutil.rmtree(_snapshots["root"], ignore_errors=True)


def snapshot_stats():
    return {k: _snapshots[k] for k in ("hits", "misses", "unsafe")}


def _report_stats(pid, path):
    if _snapshots["pid"] == pid:
        with open(path, "a") as f:
            f.write("%d %d %d\n" % (_snapshots["hits"], _snapshots["misses"], _snapshots["unsafe"]))


def _copy_dir(src, dst):
    """整目录(连 `.git`)复制到不存在的 dst;中途失败(任何原因)删掉复制了一半的 dst,返回 False(W112)。"""
    try:
        shutil.copytree(str(src), str(dst), symlinks=True)
        return True
    except OSError:                                 # shutil.Error 是它的子类
        shutil.rmtree(str(dst), ignore_errors=True)
        return False


def _restore_snapshot(snap, repo_dir):
    """先把快照复制到本用例仓库旁边,成了再换进去;复制失败本用例的仓库原样不动,返回 False(W112)。"""
    incoming = repo_dir.with_name(repo_dir.name + ".in")
    shutil.rmtree(str(incoming), ignore_errors=True)
    if not _copy_dir(snap, incoming):
        return False
    old = repo_dir.with_name(repo_dir.name + ".old")
    os.rename(str(repo_dir), str(old))
    os.rename(str(incoming), str(repo_dir))
    shutil.rmtree(str(old), ignore_errors=True)
    return True


def with_snapshot(repo, name, params, replay):
    """以快照代替重放:同一进程同一键已存过就整目录复制到 repo.dir,否则 replay() 之后存下来。"""
    if os.environ.get(NO_SNAPSHOT_ENV) == "1":
        return replay()
    pid = os.getpid()
    if _snapshots["pid"] != pid:                    # 新进程(含 fork 出来的):不沿用父进程的
        _snapshots.update(pid=pid, root=Path(tempfile.mkdtemp(prefix=SNAPSHOT_PREFIX)), by_key={},
                          hits=0, misses=0, unsafe=0)
        atexit.register(_drop_snapshots, pid)
        if os.environ.get("HARNESS_SNAPSHOT_STATS"):       # 调试用:进程退出时把命中数追加到这个文件
            atexit.register(_report_stats, pid, os.environ["HARNESS_SNAPSHOT_STATS"])
    key = scene_key(repo.dir, name, params)
    by_key = _snapshots["by_key"]
    snap = by_key.pop(key, None)
    if snap is not None and snap.is_dir():
        if _restore_snapshot(snap, repo.dir):
            by_key[key] = snap                      # 放到末尾 = 最近用过
            _snapshots["hits"] += 1
            return None
        shutil.rmtree(str(snap), ignore_errors=True)    # 复制不出来:这份快照不再用,退回重放
    _snapshots["misses"] += 1
    out = replay()
    names = {repo.dir.name, os.path.realpath(str(repo.dir)), str(repo.dir)}
    if _mentions(repo.dir, [n.encode("utf-8") for n in names]):
        _snapshots["unsafe"] += 1                   # 推进后的仓库写进了自己的绝对路径:不存,下次照旧重放
        return out
    snap = _snapshots["root"] / key[:16]
    shutil.rmtree(str(snap), ignore_errors=True)
    # 先复制成 .part,整份成了才改名:存不下(任何原因)就不存,本用例照常用自己的仓库往下跑(W112)
    part = snap.with_name(snap.name + ".part")
    if not _copy_dir(repo.dir, part):
        return out
    os.rename(str(part), str(snap))
    while len(by_key) >= SNAPSHOT_LIMIT:
        old = next(iter(by_key))
        shutil.rmtree(str(by_key.pop(old)), ignore_errors=True)
    by_key[key] = snap
    return out


class Result:
    def __init__(self, proc):
        self.code = proc.returncode
        self.out = proc.stdout.decode("utf-8", "replace")
        self.err = proc.stderr.decode("utf-8", "replace")

    @property
    def text(self):
        return self.out + self.err

    def __repr__(self):
        return "Result(code=%d)\n--- stdout ---\n%s\n--- stderr ---\n%s" % (
            self.code, self.out, self.err)


class PairRepo:
    """一个装好协议、可被驱动的临时结对仓库。"""

    def __init__(self, config=None):
        self.dir = Path(tempfile.mkdtemp(prefix="pair-conf-"))
        if os.environ.get(NO_TEMPLATE_ENV) == "1":
            init_repo(self.dir, config)
        else:
            shutil.copytree(template_for(config), self.dir, symlinks=True, dirs_exist_ok=True)

    def cleanup(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    # --- 底层 ---------------------------------------------------------
    def git(self, *args):
        return subprocess.run(("git",) + args, cwd=self.dir,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def git_paths(self, *args):
        """git 列出的路径集合,判"在不在"用它、按**整条路径相等**比。

        **必须带 `-z`**:不带时中文路径会按 `core.quotepath` 转义成
        `"\\345\\201…"`,拿子串判 `assertNotIn("偷跑的实现", 输出)` 不管实现
        怎样都成立。W12 两个角色都踩过,而且都把病因认错成"索引还是 HEAD"。
        不带 `-z` 直接炸,免得下一个人再写出一条恒绿的断言。"""
        assert "-z" in args, "git_paths 必须带 -z,否则中文路径会被转义"
        out = self.git(*args).stdout.decode("utf-8")
        return {p for p in out.split("\0") if p}

    def run(self, *args, role="tester", env=None):
        e = dict(os.environ)
        e.pop("PAIR_TEST_CMD", None)
        if role is not None:
            e["PAIR_ROLE"] = role
        else:
            e.pop("PAIR_ROLE", None)
        if env:
            e.update(env)
        return Result(subprocess.run(
            ["python3", PAIR_PY] + list(args),
            cwd=self.dir, env=e,
            stdout=subprocess.PIPE, stderr=subprocess.PIPE))

    # --- 文件操作(扮演 agent) ----------------------------------------
    def write(self, rel, content="x"):
        p = self.dir / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")

    def delete(self, rel):
        (self.dir / rel).unlink()

    def read(self, rel):
        return (self.dir / rel).read_text(encoding="utf-8")

    def exists(self, rel):
        return (self.dir / rel).exists()

    # --- 状态 ---------------------------------------------------------
    def state(self):
        return json.loads(self.read(".pair/state.json"))

    def tamper_state(self, **kw):
        """直接改状态文件 —— 这正是协议必须拦住的作弊行为。"""
        st = self.state()
        st.update(kw)
        self.write(".pair/state.json", json.dumps(st, indent=2))

    # --- 记忆层(扮演 agent 写笔记与决策)-------------------------------
    def write_archaeology(self, item="R1"):
        """refactor 的考古记录。三个小节,每节要够长。"""
        self.write("docs/notes/%s.md" % item, ARCHAEOLOGY_NOTE)

    def write_dispute(self, item="W1"):
        """impl 阶段异议的规范文件。三要素来自 rules.md 规则 2。"""
        self.write("docs/reviews/%s-dispute.md" % item, DISPUTE_DOC)

    def write_cover_note(self, item="C1"):
        """cover 的特征测试记录。两个小节,每节要够长。"""
        self.write("docs/notes/%s.md" % item, COVER_NOTE)

    def append_decision(self, item="W1", title="改用毫秒时间戳做排序键",
                        reason="ISO 字符串跨时区排序和真实先后不一致,验收标准直接依赖排序",
                        rejected="存 ISO 再解析后排序 —— 每次读都要解析,失败没有兜底",
                        paths=None):
        """往决策记录追加一条合规条目。追加式,绝不改动已有内容。"""
        rel = "docs/DECISIONS.md"
        old = self.read(rel) if self.exists(rel) else ""
        if paths is None:
            paths = "`src/%s`, `tests/%s`" % (item, item)
        entry = ("\n## %s — %s\n\n- 理由: %s\n- 已否决: %s\n- 影响路径: %s\n"
                 % (item, title, reason, rejected, paths))
        self.write(rel, old + entry)

    def set_plan(self, text, contract=None):
        """以人类身份改写 PLAN/CONTRACT 并提交(agent 不能做这件事)。"""
        self.write("docs/PLAN.md", text)
        if contract is not None:
            self.write("docs/CONTRACT.md", contract)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "docs: 人类更新了规划")

    def head_subject(self):
        return self.git("log", "-1", "--format=%s").stdout.decode("utf-8").strip()

    def commit_count(self):
        return int(self.git("rev-list", "--count", "HEAD").stdout.decode().strip())

    # --- 合法地推进回合 ------------------------------------------------
    def advance_to(self, phase, item="W1"):
        """通过合法交接把状态推到指定阶段。测试用来搭场景。同一进程里同样的起点与参数用快照(W110)。"""
        if phase == "idle":
            return
        with_snapshot(self, "advance_to", (phase, item), lambda: self._advance_to(phase, item))

    def _advance_to(self, phase, item):
        r = self.run("claim", item, role="tester")
        assert r.code == 0, r
        if phase == "spec":
            return
        self.write("tests/%s" % item)
        r = self.run("handoff", "写了 %s 的失败用例" % item, role="tester")
        assert r.code == 0, r
        if phase == "impl":
            return
        self.write("src/%s" % item)
        r = self.run("handoff", "实现 %s" % item, role="dev")
        assert r.code == 0, r
        if phase == "review-impl":
            return
        r = self.run("handoff", "approve", "查过无硬编码", *EVIDENCE,
                     role="tester")
        assert r.code == 0, r
        if phase == "review-test":
            return
        raise ValueError("未知阶段 %s" % phase)


class PairTestCase(unittest.TestCase):
    config = None

    def setUp(self):
        self.repo = PairRepo(self.config)
        self.addCleanup(self.repo.cleanup)

    def assertRefused(self, result, *needles):
        """断言这次调用被拒绝,且理由里包含指定关键词。"""
        self.assertNotEqual(
            result.code, 0,
            "本应被拒绝,却成功了。\n%r" % result)
        for n in needles:
            self.assertIn(n, result.text,
                          "拒绝理由里没提到 %r。\n%r" % (n, result))

    def assertAccepted(self, result):
        self.assertEqual(result.code, 0, "本应放行,却被拒绝。\n%r" % result)


# Go 同目录布局:每个 X_test.go 都要有对应的 X.go,否则红。
GO_TEST_CMD = (
    "python3 -c \""
    "import os,sys,glob;"
    "t=glob.glob('**/*_test.go',recursive=True);"
    "sys.exit(0 if all(os.path.exists(f[:-8]+'.go') for f in t) else 1)"
    "\""
)

GO_CONFIG = {
    "test_cmd": GO_TEST_CMD,
    "roles": {
        "tester": ["**/*_test.go"],
        "dev": ["**/*.go", "!**/*_test.go"],
    },
}


class BareRepo:
    """一个只有源码、还没装协议的 git 仓库 —— 用来测 init 与 CLI bootstrap。"""

    def __init__(self, files=None, install_skill=True):
        self.dir = Path(tempfile.mkdtemp(prefix="pair-bare-"))
        for rel, content in (files or {}).items():
            p = self.dir / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(content, encoding="utf-8")
        if install_skill:
            dest = self.dir / ".agents" / "skills" / "pair-protocol"
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(SKILL_SRC, dest, dirs_exist_ok=True, ignore=NO_BYTECODE)
        self.git("init", "-q")
        self.git("config", "user.email", "conformance@test")
        self.git("config", "user.name", "conformance")
        for args in NO_AUTO_MAINTENANCE:            # W112:同 init_repo
            self.git(*args)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "initial")

    def cleanup(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def git(self, *args):
        return subprocess.run(("git",) + args, cwd=self.dir,
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)

    def run(self, *args, role="tester"):
        e = dict(os.environ)
        e.pop("PAIR_TEST_CMD", None)
        e["PAIR_ROLE"] = role
        return Result(subprocess.run(["python3", PAIR_PY] + list(args),
                                     cwd=self.dir, env=e,
                                     stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE))

    def exists(self, rel):
        return (self.dir / rel).exists()

    def read(self, rel):
        return (self.dir / rel).read_text(encoding="utf-8")
