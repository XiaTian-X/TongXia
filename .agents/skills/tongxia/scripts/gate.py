#!/usr/bin/env python3
"""验收:这次改动的测试,分得出对错吗。不留状态,不写 .git,不提交。退出码 0 只表示可以合。macOS 和 Linux;Windows 用 WSL。
依次跑:现在的代码,要绿;新测试放到旧代码上,要红(加 --same 则要绿);清单里每一处改坏,都要红,至少一处落在这次改过的文件里;最后再跑一遍现在的代码,还得是绿的。
直接在工作区里换内容,跑完逐字节还原:先提交再跑,跑的时候谁都不要动这个目录。清单怎么写、每句话什么意思,见旁边的 SKILL.md。"""
import argparse, collections, fcntl, fnmatch, json, os, re, select, shlex, signal, subprocess, sys, tempfile, time, traceback
from contextlib import suppress
from pathlib import Path

OK, BAD, SEE, LATE, tally = "通过  ", "不通过", "请人看", ".edited-during-check-", collections.Counter()
KINDS = (r"(?i)(E +)?[^\w'\"]*(Syntax|Indentation|Tab)Error:"     # 语法错
         r"|(.*\d: *([./].*: *)?)?(syntax errors?|parse error near)\b|(PHP )?Parse error: .* on line \d",
         r"(FAILED|ERROR) .+? - ", r".+?[:(]\d+[\d:,)]*[ -]*(fatal )?error\b",                       # pytest 的小结;编译器报错
         r"(E +)?[\w.]*(Error|Exception)\b", r"(?i)[^\w=]*(fail|error|not ok|thread .* panicked)")   # 异常;失败的用例


def git(*args):
    p = subprocess.run(("git", "--no-optional-locks") + args, capture_output=True)
    if p.returncode:                                    # merge-base 找不到时一个字都不说
        sys.exit("git %s 失败:%s" % (args[0], p.stderr.decode("utf-8", "replace").strip() or "没有共同的祖先,浅克隆要先拉全历史"))
    return [os.fsdecode(x) for x in p.stdout.split(b"\0") if x] if "-z" in args else p.stdout


def dirty(untracked, skip):
    return sorted({x[3:] for x in git("status", "--porcelain", "-z", "--no-renames", "-u" + untracked) if Path(x[3:]).resolve() != skip})


def hit(path, pats):
    return any(path.startswith(p.rstrip("/") + "/") or any(fnmatch.fnmatchcase(path, x) for x in (p, p.rstrip("/") + "/*")) or
               "**/" in p and hit(path, (p.replace("**/", "", 1), p.replace("**/", "*/", 1))) for p in pats)    # **/ 可以是零层


def say(mark, what, detail="", why=""):
    tally.update((mark, what))
    print("%s %s%s%s" % (mark, what, detail and ":" + detail, "    ← %s" % why if why else ""), flush=True)


def look(p):
    """文件现在的样子:(内容, 权限);软链接是 (指向, None);没有就是 None。"""
    return (os.readlink(p), None) if p.is_symlink() else (p.read_bytes(), p.stat().st_mode) if p.is_file() else None


def put(files, kept):
    """把这些文件变成给定的样子,边换边把原样记进 kept。先拿走再放回:目录和同名文件互换、只改大小写的改名才不会弄混。"""
    for p, what in sorted(files.items(), key=lambda kv: kv[1] is not None):
        kept[p] = now = look(p)
        was = p.stat().st_mtime if p.is_file() else 0
        if p.is_symlink() or now and (what is None or what[1] is None or not os.access(str(p), os.W_OK)):
            p.unlink()
        if what: p.parent.mkdir(parents=True, exist_ok=True)
        if what is None:
            with suppress(OSError): os.removedirs(p.parent)     # 空了的目录一起拿走
        elif what[1] is None:
            os.symlink(what[0], p)
        else:
            p.write_bytes(what[0])
            os.chmod(p, what[1])
            os.utime(p, (int(max(was, time.time())) + 1,) * 2)      # 每次至少往后走一秒:.pyc 和 make 靠它认出内容变了


def back(ours, kept):
    """还原,返回别人趁这时候动过的(和 ours,也就是当初放上去的,不一样)。新写的挪到旁边,别盖掉;有一个不顺,别的照样还原。"""
    late = []
    for p, what in sorted(kept.items(), key=lambda kv: kv[1] is not None):      # 要拿走的先来,边比边还原:同一个文件可能有两个名字(大小写、软链接)
        with suppress(OSError):
            if p.is_file() and not p.is_symlink() and not os.access(p, os.R_OK): os.chmod(p, 0o600)     # 被人改成读不了的
            now, stuck = (look(p) or [None])[0], what and p.is_dir() and not p.is_symlink()     # 该放文件的地方是个清不空的目录:有人往里放过东西
            if stuck or ours and now != (ours[p] or [None])[0]:
                aside = next(x for i in range(1, 9999) if not os.path.lexists(x := "%s%s%d" % (p, LATE, i)))
                with suppress(OSError):
                    if stuck or now not in (None, (what or [None])[0]): os.rename(p, aside)
                late.append(aside if os.path.lexists(aside) else str(p))
            put({p: what}, {})
    return [x for x in late if LATE not in x or os.path.lexists(x)]     # 跟着目录一起挪走的,说目录就够了


def detached(work):
    """把活交给一个分出去的进程:自成会话、过继给 init,按进程组杀、按进程树杀都够不着它。
    调用者不管怎么没的(包括 kill -9),管道一断,它就停掉测试、还原文件再退出。"""
    (life, hold), (back, tell) = os.pipe(), os.pipe()   # 前一根报生死,后一根传结果。套接字不行:Codex 在 Linux 上拦
    if os.fork() == 0:
        try:
            os.setsid()
            for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP): signal.signal(s, lambda *_: None)      # 不用 SIG_IGN:那会传给测试进程
            if os.fork() == 0:
                os.close(hold)
                os.dup2(life, 0)
                os.write(tell, bytes([work()]))
        except BaseException as e:
            print(e if isinstance(e, SystemExit) else traceback.format_exc(), file=sys.stderr, flush=True)
        finally:
            os._exit(0)
    os.wait()
    os.close(tell)
    return (os.read(back, 1) or ["检查没跑完。再跑一遍:要是有没还原的文件,它会说怎么还原"])[0]


def reason(text, usual=""):
    """从输出里挑一行说明为什么红,再说是不是语法错。照 KINDS 的次序找,都没有就用最后一行;绿的那一遍(usual)也有的行不会是原因。"""
    cut = lambda s: [x.strip()[:500] for x in re.sub(r"\x1b\[[\d;?]*[a-zA-Z]", "", s).splitlines()]   # 去掉颜色;超长的一行会拖住正则
    seen = {"", *cut(usual)}
    lines = [x for x in cut(text) if x not in seen] or ["没有新的输出"]
    kind, m = next(((k, m) for k in KINDS for x in lines if (m := re.match(k, x))), ("", None))
    return (m.string[max(0, m.end() - 100):] if m else lines[-1])[:150], kind == KINDS[0]       # 路径再长,也要看得到报的错


def trial(cmd, files, limit, usual=""):
    """把这些文件换成给定的样子,跑一遍测试,再还原。返回 (红没红, 为什么红, 像不像语法错, 用了几秒, 输出)。换上去的文件有人动过,这一遍就不算,红没红是 None。"""
    kept, ours, proc, start, took = {}, {}, None, time.monotonic(), 0       # 不看墙上的钟:电脑睡一觉,它会往前跳
    dirs = {d: d.stat().st_mode for p in files for d in p.parents if d.is_dir()}
    with tempfile.TemporaryFile() as out:               # 不用管道接输出:测试留在后台的进程会一直占着它
        try:
            put(files, kept)
            ours = files                                # 都放上去了,还原时才好拿来比
            proc = subprocess.Popen(cmd, shell=True, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                    start_new_session=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
            while proc.poll() is None and took <= limit:
                if select.select([0], [], [], 0.05)[0]: sys.exit("检查被叫停:测试已停掉,文件已还原")
                took = time.monotonic() - start
        finally:
            if proc:
                with suppress(OSError): os.killpg(proc.pid, signal.SIGKILL)     # 整组停掉,包括测试留在后台的
                proc.wait()
            late = back(ours, kept)
            for d, mode in sorted(dirs.items()):        # 目录也照原样:权限不变,本来空着的还在
                with suppress(OSError):
                    d.mkdir(exist_ok=True)
                    if d.stat().st_mode != mode: os.chmod(d, mode)
            for x in late:                              # 都还原了再说:没人在听的时候,说话会报错
                say(BAD, "跑的时候有人动过这个文件", x, "这一遍不算,原样已还原。%s。每次都这样,就是测试自己动的:让它别动,或者把原文件和原来的 tests/ 一起写进 --tests" % (
                    "写的那份挪到了这里,交给写的人:它照着的是临时换上的代码,只挑回新写的,别整份拷回去" if LATE in x else "可能是删了、换回了原样,或者写的那份留不下;挪走、stash 走的是临时换上的代码"))
        out.seek(0)
        text = "卡住了:超过 %d 秒没跑完。只是慢的话,用 --limit 放宽" % limit if took > limit else out.read().decode("utf-8", "replace")
        red = None if late else took > limit or proc.returncode != 0
        return (red, *(reason(text, usual) if red else ("", False)), took, text)


def check(a, base, changed, breaks):
    spot = lambda: git("rev-parse", "HEAD") + git("reflog", "-1", "--date=raw")         # 换走又换回来,HEAD 没变,记录会多一条
    lock = Path(os.fsdecode(git("rev-parse", "--git-path", "index.lock")).rstrip("\n"))     # 有人正在提交、钩子还没跑完,HEAD 还没动,只看得见它
    began, head, broken = time.time(), spot(), [(b, Path(b["file"]), *look(Path(b["file"]))) for b in breaks]   # 先读好:轮到它之前被人删了、改了,也照样弄坏原来那份
    # 除了测试,还有几种不换:.gitignore(换了它,.env 会冒出来);git 里没有、换了再被强杀就找不回来的(清单、移出了 git 但本地还留着的)
    mine = [f for f in changed if not hit(f, a.tests) and Path(f).name != ".gitignore" and Path(f).resolve() != a.breaks
            and not (changed[f][4] == "D" and look(Path(f)) and git("--literal-pathspecs", "ls-files", "-z", "-o", "--", f))]
    fresh = {f for f in mine if changed[f][1][:3] == "100"}                              # 改过、还在的实现

    def before(f):
        kind, data = changed[f][0], changed[f][4] != "A" and git("cat-file", "--filters", "%s:%s" % (base, f))
        return None if data is False else (os.fsdecode(data), None) if kind == "120000" else (data, int(kind[-3:], 8))
    try:
        stop, why, _, took, usual = trial(a.test, {}, a.limit or float("inf"))
        say(BAD if stop else OK, "现在的代码上,测试是%s的(%.0f 秒)" % ("红" if stop else "绿", took), why=why)
        if not stop:
            limit = a.limit or max(60, took * 10)
            red, why, *_ = trial(a.test, {Path(f): before(f) for f in mine}, limit, usual)
            if red is not None:                         # 不算数的那一遍,不下结论
                say(BAD if red == a.same else OK, "%s放到旧代码上,是%s的" % ("同一批测试" if a.same else "新测试", "红" if red else "绿"),
                    why=why or not a.same and "没在测这次的改动;不改行为的就加 --same")
            for b, p, now, mode in broken:
                red, why, slip, *_ = trial(a.test, {p: (now.replace(b["old"].encode(), b["new"].encode()), mode)}, limit, usual)
                ours, skip = a.same or not fresh or b["file"] in fresh, b.get("accept", "").strip()
                what = "%s(%s%s)" % (b["why"], b["file"], "" if ours else ",这次没改过")
                if red is not None:
                    say(*(SEE, "红了但不算,多半是清单自己写坏了", what, why) if slip else (OK, "改坏就红", what, why) if red else
                        (SEE, "改坏还绿,决定不补", what, skip) if skip else (BAD, "改坏还绿,测试漏掉了这种错", what))
                    tally["算数的红"] += red and ours and not slip
            if tally["改坏就红"]:                       # 哪一遍留下了旧数据库、旧编译结果,后面就会全红,那不是抓到了
                red, why, *_ = trial(a.test, {}, limit, usual)
                say(BAD if red else OK, "最后再跑一遍现在的代码,%s" % ("变红了:前面的红不算数" if red else "还是绿的"), why=why)
    finally:                                            # 被叫停也要说
        for _ in range(100): lock.exists() and time.sleep(0.1)      # 等他提交完。别一见就报:git status 也会短短占一下
        if lock.exists() or spot() != head:
            say(BAD, "跑的时候有人提交过、换过分支或 stash 过(也可能还没提交完,等他完了再看),里面可能有临时换上的代码。原样在开跑时的提交 %s 里,逐行核对" % head[:9].decode(),
                "git log --cc --all --reflog --since=%d" % began)
    for gone, f in (row.split("\t", 2)[1:] for row in git("diff-tree", "-r", "-z", "--no-renames", "--numstat", base, head.split()[0])):
        if hit(f, a.tests) and gone != "0" and changed[f][4] != "A":
            say(SEE, "旧测试删改了 %s 行" % gone.replace("-", "?"), f)
    for f in dirty("no", a.breaks):
        say(BAD, "跑完后这个文件变了", f, "测试改的,有人写过、暂存过,或者没能还原。看 git status -vv:里面可能有临时换上的代码。只有暂存区不对的,重新 git add 一遍")
    end = ("先别合:%d 条不通过%s" % (tally[BAD], ",清单还没跑" if stop and breaks else "") if tally[BAD] else "可以合" if tally["算数的红"] else
           "红绿没问题,但红的都不在这次改过的文件里:新写的代码还没人拆过" if tally["改坏就红"] else
           "红绿没问题,但还没人拆过:换一个没写过它的会话,列出 breaks.json 再跑")
    print("\n%s。%d 处改坏,%d 处红,%d 处决定不补" % (end, len(breaks), tally["改坏就红"], tally["改坏还绿,决定不补"]), flush=True)
    return end != "可以合"


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, help="从哪里分出来的:分支、标签或提交")
    ap.add_argument("--test", required=True, help="测试命令,在仓库根目录跑")
    ap.add_argument("--tests", nargs="+", action="extend", help="哪些是测试文件:目录或通配,从仓库根目录写起,默认 tests/")
    ap.add_argument("--breaks", type=lambda x: Path(x).resolve(), help="改坏清单")
    ap.add_argument("--same", action="store_true", help="这次不改行为:只重构,或只补测试")
    ap.add_argument("--limit", type=float, help="一遍最多跑几秒,超过就算卡住、算红。默认是第一遍的 10 倍,至少 60 秒")
    a = ap.parse_args()
    a.tests = a.tests or ["tests/"]
    try:
        breaks = list(json.loads(a.breaks.read_text(encoding="utf-8"))) if a.breaks else []
    except (OSError, ValueError, TypeError) as e:
        return "清单读不了,它得是一个 JSON 数组:%s" % e
    os.chdir(os.fsdecode(git("rev-parse", "--show-toplevel")).rstrip("\n"))
    try:                                                # 锁住这个目录,不建文件。守着还原的进程也拿着它,还原完才放开
        fcntl.flock(os.open(".", os.O_RDONLY), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:                                # 有的网络盘锁不了,那就不锁
        if isinstance(e, BlockingIOError): return "这个目录里已经有一份检查在跑,等它跑完再来:两份会互相换文件"
    if left := dirty("all", a.breaks):                  # 不能一起收走的:上次留下的那几份,没提交的清单(被忽略的本来就收不走,提了 git 反而报错)
        keep = "".join(" " + shlex.quote(":!" + f) for f in {*dirty("all", None)} - {*left} | {"*%s*" % LATE for f in left if LATE in f})
        left = "\n  ".join(f + "    ← 上次检查时有人写的。是你写的,挑回新写的再删;不是,交给写的人" * (LATE in f) for f in left)
        return ("有还没提交的改动:\n  %s\n先看 git status -vv,是哪一种:\n- 你写的:提交了再跑,不该进仓库的写进 .gitignore。\n- 只有暂存区里是旧代码或改坏的代码(上次检查时有人 add 过):重新 git add 一遍。\n"
                "- 目录里就是旧代码或改坏的代码(上次检查被强杀,没来得及还原):在仓库根目录跑这行还原,收错了去 git stash list 里找:\n  git stash -u%s\n- 都不是:别提交也别收走,可能是别的会话正在写,先问人" % (left, keep and " -- ." + keep))
    base = git("merge-base", a.base, "HEAD").decode().strip()
    rows = git("diff-tree", "-r", "-z", "--no-renames", base, "HEAD")
    changed = {f: meta[1:].split() for meta, f in zip(rows[::2], rows[1::2])}   # 旧模式 新模式 旧sha 新sha 状态
    if not any(a.same or hit(f, a.tests) and how[4] != "D" for f, how in changed.items()):
        return "和 %s 比,没有%s" % (a.base, "任何改动" if a.same else "新增或改过的测试(按 --tests %s 找的)。只重构就加 --same" % " ".join(a.tests))
    tracked = set(git("ls-files", "-z"))                # 写了却一个文件都对不上,多半是写错了:不说的话,那里的测试会被当成实现
    wrong = ["--tests 里的 %s 一个文件都对不上" % p for p in a.tests if p != "tests/" and not any(hit(f, [p]) for f in tracked | {*changed})]

    def slip(b):
        if not isinstance(b, dict) or b.get("old") == b.get("new") or not all(
                isinstance({"accept": "", **b}.get(k), str) for k in ("why", "file", "old", "new", "accept")):
            return "why、file、old、new 四项都要有,old 和 new 不能一样,值都是文字(accept 也是)"
        now = look(Path(b["file"])) if b["file"] in tracked else None
        n = now[0].count(b["old"].encode()) if now and now[1] else 0
        return ("%s 是测试文件,要改坏的是实现" % b["file"] if hit(b["file"], a.tests) else
                n != 1 and "原文要在仓库里的 %s 恰好出现一次,现在是 %d 次" % (b["file"], n))
    wrong += ["第 %d 项:%s" % (i, x) for i, x in enumerate(map(slip, breaks), 1) if x]
    return "要先改对:\n  " + "\n  ".join(wrong) if wrong else detached(lambda: check(a, base, changed, breaks))


if __name__ == "__main__": sys.exit(main())
