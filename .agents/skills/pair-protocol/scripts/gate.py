#!/usr/bin/env python3
"""验收:这次改动的测试,分得出对错吗。不留状态,不写 .git,不提交。macOS 和 Linux;Windows 用 WSL。

    gate.py --base main --test "<测试命令>" --breaks breaks.json

1. 现在的代码上,测试要绿。
2. 新测试放到旧代码上要红。加 --same(这次只重构或只补测试)则要绿。
3. 清单里每一处"改坏"都要让测试变红;还绿着,就是测试漏掉的一种错。
4. 最后再跑一遍现在的代码,还得是绿的,不然前面的红不算数。

breaks.json 是一个数组,一项一处:
    {"why": "错成这样会怎样", "file": "src/a.py", "old": "原文", "new": "换成"}
old 在文件里要恰好出现一次。明知测试抓不到、决定不补的,加一项 "accept": "理由"。
至少一处红要落在这次改过的文件里(加了 --same 不要求),不然算还没人拆过。语法错引起的红不算。退出码 0 只表示可以合。
直接在工作区里换内容,跑完逐字节还原,所以要先提交再跑;跑的时候别的会话不要动这个目录。
"""
import argparse, fnmatch, json, os, re, select, shlex, signal, subprocess, sys, tempfile, time, traceback
from collections import Counter
from contextlib import suppress
from pathlib import Path

OK, BAD, SEE = "通过  ", "不通过", "请人看"
KINDS = (r"(?i)(E +)?[^\w'\"]*(Syntax|Indentation|Tab)Error:"     # 语法错
         r"|(.*\d: *([./].*: *)?|(PHP )?Parse error: *)?(syntax error|parse error near)\b",
         r"(FAILED|ERROR) .+? - ",                                  # pytest 的小结
         r".+?[:(]\d+[\d:,)]* *(fatal )?error\b",                   # 编译器报错
         r"(E +)?[\w.]*(Error|Exception)\b",                        # 异常
         r"(?i)[^\w=]*(fail|error|not ok|thread .* panicked)")      # 失败的用例


def git(*args):
    p = subprocess.run(("git", "--no-optional-locks") + args, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode:
        told = p.stderr.decode("utf-8", "replace").strip()          # merge-base 找不到时一个字都不说
        sys.exit("git %s 失败:%s" % (args[0], told or "没有共同的祖先,浅克隆要先拉全历史"))
    return [os.fsdecode(x) for x in p.stdout.split(b"\0") if x] if "-z" in args else p.stdout


def dirty(untracked, skip=None):
    rows = git("status", "--porcelain", "-z", "--no-renames", "--untracked-files=" + untracked)
    return [x[3:] for x in rows if Path(x[3:]).resolve() != skip]


def hit(path, pats):
    return any(path.startswith(p.rstrip("/") + "/") or fnmatch.fnmatchcase(path, p) for p in pats)


def look(p):
    """文件现在的样子:(内容, 权限);软链接是 (指向, None);没有就是 None。"""
    if p.is_symlink():
        return os.readlink(p), None
    return (p.read_bytes(), p.stat().st_mode) if p.is_file() else None


def put(files, kept):
    """把这些文件变成给定的样子,边换边把原样记进 kept。先拿走再放回:目录和同名文件互换、只改大小写的改名才不会弄混。"""
    for p, what in sorted(files.items(), key=lambda kv: kv[1] is not None):
        kept[p] = now = look(p)
        was = p.stat().st_mtime if p.is_file() else 0
        if p.is_symlink() or now and (what is None or what[1] is None or not os.access(str(p), os.W_OK)):
            p.unlink()
        if what is None:
            with suppress(OSError):
                os.removedirs(p.parent)             # 空了的目录一起拿走
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        if what[1] is None:
            os.symlink(what[0], p)
        else:
            p.write_bytes(what[0])
            os.chmod(p, what[1])
            later = int(max(was, time.time())) + 1  # 时间戳每次至少往后走一秒:.pyc 和 make 靠它认出内容变了
            os.utime(p, (later, later))


def detached(work):
    """把活交给一个分出去的进程:自成会话、过继给 init,按进程组杀、按进程树杀都够不着它。
    调用者不管怎么没的(包括 kill -9),管道一断,它就停掉测试、还原文件再退出。"""
    (life, hold), (back, tell) = os.pipe(), os.pipe()   # 前一根报生死,后一根传结果。套接字不行:Codex 在 Linux 上拦
    child = os.fork()
    if child == 0:
        try:
            os.setsid()
            for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP):
                signal.signal(s, lambda *_: None)       # 不用 SIG_IGN:那会传给测试进程
            if os.fork() == 0:
                os.close(hold)
                os.dup2(life, 0)
                os.write(tell, bytes([work()]))
        except BaseException as e:
            print(e if isinstance(e, SystemExit) else traceback.format_exc(), file=sys.stderr, flush=True)
        finally:
            os._exit(0)
    os.waitpid(child, 0)
    os.close(tell)
    return (os.read(back, 1) or ["检查没跑完。再跑一遍:要是有没还原的文件,它会说怎么还原"])[0]


def reason(text, usual=""):
    """从输出里挑一行说明为什么红:照 KINDS 的次序找,都没有就用最后一行。绿的那一遍(usual)也有的行不会是原因,先不看。"""
    seen = {x.strip()[:500] for x in usual.splitlines()}                        # 切短:超长的一行会拖住正则
    lines = [y for x in text.splitlines() if (y := x.strip()[:500]) and y not in seen] or ["没有新的输出"]
    m = next((m for kind in KINDS for x in lines if (m := re.match(kind, x))), None)
    return m.string[max(0, m.end() - 100):][:150] if m else lines[-1][:150]     # 路径再长,也要看得到报的错


def trial(cmd, files, limit=float("inf")):
    """把这些文件换成给定的样子,跑一遍测试,再还原。返回 (红没红, 用了几秒, 输出)。"""
    kept, proc, start, took = {}, None, time.time(), 0
    with tempfile.TemporaryFile() as out:               # 不用管道接输出:测试留在后台的进程会一直占着它
        try:
            put(files, kept)
            proc = subprocess.Popen(cmd, shell=True, stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.STDOUT,
                                    start_new_session=True, env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
            while proc.poll() is None and took <= limit:
                if select.select([0], [], [], 0.05)[0]:
                    sys.exit("检查被叫停:测试已停掉,文件已还原")
                took = time.time() - start
        finally:
            if proc:
                with suppress(OSError):
                    os.killpg(proc.pid, signal.SIGKILL)  # 整组停掉,包括测试留在后台的
                proc.wait()
            put(kept, {})
        if took > limit:
            return True, took, "卡住了:超过 %d 秒没跑完。只是慢的话,用 --limit 放宽" % limit
        out.seek(0)
        return proc.returncode != 0, took, out.read().decode("utf-8", "replace")


def check(a, base, changed, breaks):
    tally = Counter()
    mine = [f for f in changed if not hit(f, a.tests) and Path(f).name != ".gitignore"]  # 换了它,.env 会冒出来
    fresh = {f for f in mine if changed[f][1][:3] == "100"}                              # 改过、还在的实现

    def say(mark, what, detail="", why=""):
        tally.update((mark, what))
        print("%s %s%s%s" % (mark, what, detail and ":" + detail, "    ← %s" % why if why else ""), flush=True)

    def before(f):
        if changed[f][4] == "A":
            return None
        data = git("cat-file", "--filters", "%s:%s" % (base, f))
        return (os.fsdecode(data), None) if changed[f][0] == "120000" else (data, int(changed[f][0][-3:], 8))

    def run(files):
        red, _, text = trial(a.test, files, limit)
        return red, reason(text, usual) if red else ""

    stop, took, usual = trial(a.test, {})
    say(BAD if stop else OK, "现在的代码上,测试是%s的(%.0f 秒)" % ("红" if stop else "绿", took), why=stop and reason(usual))
    if not stop:
        limit = a.limit or max(60, took * 10)
        red, why = run({Path(f): before(f) for f in mine})
        told = "%s放到旧代码上,是%s的" % ("同一批测试" if a.same else "新测试", "红" if red else "绿")
        say(BAD if red == a.same else OK, told, why=why or not a.same and "没在测这次的改动;不改行为的就加 --same")
        for b in breaks:
            p, ours = Path(b["file"]), a.same or not fresh or b["file"] in fresh
            now, mode = look(p)
            red, why = run({p: (now.replace(b["old"].encode(), b["new"].encode()), mode)})
            what = "%s(%s%s)" % (b["why"], b["file"], "" if ours else ",这次没改过")
            if re.match(KINDS[0], why):
                say(SEE, "红了但不算,多半是清单自己写坏了", what, why)
            elif red:
                say(OK, "改坏就红", what, why)
                tally["算数的红"] += ours
            elif b.get("accept"):
                say(SEE, "改坏还绿,决定不补", what, b["accept"])
            else:
                say(BAD, "改坏还绿,测试漏掉了这种错", what)
        if tally["改坏就红"]:                       # 哪一遍留下了旧数据库、旧编译结果,后面就会全红,那不是抓到了
            red, why = run({})
            say(BAD if red else OK, "最后再跑一遍现在的代码,%s" % ("变红了:前面的红不算数" if red else "还是绿的"), why=why)
    for row in git("diff-tree", "-r", "-z", "--no-renames", "--numstat", base, "HEAD"):
        gone, f = row.split("\t", 2)[1:]
        if hit(f, a.tests) and gone != "0" and changed[f][4] != "A":
            say(SEE, "旧测试删改了 %s 行" % gone.replace("-", "?"), f)
    for f in dirty("no"):
        say(BAD, "跑完后这个文件变了,多半是测试改的", f)
    bad, red, ours = tally[BAD], tally["改坏就红"], tally["算数的红"]
    end = ("先别合:%d 条不通过%s" % (bad, ",清单还没跑" if stop and breaks else "") if bad else "可以合" if ours else
           "红绿没问题,但红的都不在这次改过的文件里:新写的代码还没人拆过" if red else
           "红绿没问题,但还没人拆过:换一个没写过它的会话,列出 breaks.json 再跑")
    print("\n%s。%d 处改坏,%d 处红,%d 处决定不补" % (end, len(breaks), red, tally["改坏还绿,决定不补"]), flush=True)
    return 1 if bad or not ours else 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--base", required=True, help="从哪里分出来的:分支、标签或提交")
    ap.add_argument("--test", required=True, help="测试命令,在仓库根目录跑")
    ap.add_argument("--tests", nargs="+", default=["tests/"], help="哪些是测试文件:目录或通配,默认 tests/")
    ap.add_argument("--breaks", help="改坏清单")
    ap.add_argument("--same", action="store_true", help="这次不改行为:只重构,或只补测试")
    ap.add_argument("--limit", type=float, help="一遍最多跑几秒,超过就算卡住、算红。默认是第一遍的 10 倍,至少 60 秒")
    a = ap.parse_args()
    listed = Path(a.breaks).resolve() if a.breaks else None
    try:
        breaks = list(json.loads(listed.read_text(encoding="utf-8"))) if listed else []
    except (OSError, ValueError, TypeError) as e:
        return "清单读不了,它得是一个 JSON 数组:%s" % e
    os.chdir(os.fsdecode(git("rev-parse", "--show-toplevel")).rstrip("\n"))
    left = dirty("all", listed)
    if left:
        own = os.path.relpath(str(listed or ".."))              # 清单在仓库里又没提交,不能一起收走
        keep = "" if own.startswith("..") else " -- . " + shlex.quote(":!" + own)
        return ("有还没提交的改动。先提交再跑,不该进仓库的写进 .gitignore:\n  %s\n要是谁都没动过,多半是上次检查被强杀了。"
                "在仓库根目录跑这一行就能还原,收错了用 git stash pop 拿回来:\n  git stash -u%s" % ("\n  ".join(left), keep))
    base = git("merge-base", a.base, "HEAD").decode().strip()
    rows = git("diff-tree", "-r", "-z", "--no-renames", base, "HEAD")
    changed = {f: meta[1:].split() for meta, f in zip(rows[::2], rows[1::2])}   # 旧模式 新模式 旧sha 新sha 状态
    if not any(a.same or hit(f, a.tests) and how[4] != "D" for f, how in changed.items()):
        none = "新增或改过的测试(按 --tests %s 找的)。只重构就加 --same" % " ".join(a.tests)
        return "和 %s 比,没有%s" % (a.base, "任何改动" if a.same else none)
    tracked, wrong = set(git("ls-files", "-z")), []
    for i, b in enumerate(breaks, 1):
        if not isinstance(b, dict) or not all(isinstance(b.get(k), str) for k in ("why", "file", "old", "new")):
            wrong.append("第 %d 项:why、file、old、new 四项都要有,值都是文字" % i)
        elif hit(b["file"], a.tests):
            wrong.append("第 %d 项:%s 是测试文件,要改坏的是实现" % (i, b["file"]))
        else:
            now = look(Path(b["file"])) if b["file"] in tracked else None
            n = now[0].count(b["old"].encode()) if now and now[1] else 0
            if n != 1:
                wrong.append("第 %d 项:原文要在仓库里的 %s 恰好出现一次,现在是 %d 次" % (i, b["file"], n))
    return "清单要先改对:\n  " + "\n  ".join(wrong) if wrong else detached(lambda: check(a, base, changed, breaks))


if __name__ == "__main__":
    sys.exit(main())
