"""gate.py 的测试。每条自己建一个小仓库,放在 tests/.tmp/ 下(已忽略),跑完就删。

    python3 tests/test_gate.py                          全部,四条一起跑
    python3 -m unittest tests.test_gate.拒跑            只跑一组
"""
import hashlib, importlib.util, json, os, re, signal, subprocess, sys, tempfile, time, unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path

signal.signal(signal.SIGINT, signal.default_int_handler)    # 用 & 放后台跑时它是被忽略的,还会传给检查命令,就测不了中断

HERE = Path(__file__).resolve().parent
GATE = HERE.parent / ".agents/skills/tongxia/scripts/gate.py"
PY = sys.executable
RUN = '"%s" tests/t.py' % PY
HEAD = "import os, sys, time\nsys.path[:0] = ['.']\nimport app\n"

OLD = "def low(n):\n    return max(n, 0)\n"
NEW = OLD + "\ndef up(n):\n    if n < 0:\n        return 0\n    return n + 1\n"
WRONG = {"why": "多加了一", "file": "app.py", "old": "n + 1", "new": "n + 2"}
WRONG_NEGATIVE = {"why": "负数没拦住", "file": "app.py", "old": "if n < 0:", "new": "if n < -99:"}
SAME_THING = {"why": "换个写法", "file": "app.py", "old": "n + 1", "new": "1 + n"}
WRONG_OLD = {"why": "弄坏老代码", "file": "app.py", "old": "max(n, 0)", "new": "n"}


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def wait(what, seconds=15):
    end = time.time() + seconds
    while time.time() < end:
        with suppress(OSError):                         # 正看着的文件、目录可能正被换掉
            got = what()
            if got:
                return got
        time.sleep(0.02)
    raise AssertionError("等了 %d 秒也没等到" % seconds)


class Repo(unittest.TestCase):
    """起点:main 上有旧代码;当前分支 work 上有一次提交,加了 up() 和它的测试。"""

    def setUp(self):
        (HERE / ".tmp").mkdir(exist_ok=True)
        tmp = tempfile.TemporaryDirectory(dir=str(HERE / ".tmp"))
        self.addCleanup(tmp.cleanup)
        self.out = Path(tmp.name)                       # 仓库外面:记号、日志放这里
        self.root = self.out / "仓 库"
        self.root.mkdir()
        who = {"GIT_%s_%s" % (a, b): "t@t" for a in ("AUTHOR", "COMMITTER") for b in ("NAME", "EMAIL")}
        self.env = {k: v for k, v in os.environ.items() if not k.startswith(("GIT_", "PYTHON"))}
        self.env.update(who, GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM="1", MARK=str(self.out / "记号"))
        self.git("init", "-q", "-b", "main")
        self.commit({"app.py": OLD, "tests/t.py": HEAD + "assert app.low(-1) == 0\n"})
        self.git("checkout", "-q", "-b", "work")

    def git(self, *args):
        return subprocess.run(("git",) + args, cwd=str(self.root), env=self.env, check=True, stdout=subprocess.PIPE).stdout

    def write(self, files):
        for name, text in files.items():
            p = self.root / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(text if isinstance(text, bytes) else text.encode())

    def commit(self, files=None):
        self.write(files or {})
        self.git("add", "-A")
        # 提交触发的后台维护可能在检查期间才删掉 .git/objects/maintenance.lock。
        self.git("-c", "maintenance.auto=false", "commit", "-q", "-m", "x")

    def add_up(self, asserts="assert app.up(1) == 2\nassert app.up(-5) == 0\n"):
        self.commit({"app.py": NEW, "tests/t.py": HEAD + "assert app.low(-1) == 0\n" + asserts})

    LATE = ".edited-during-check-"                      # 别人写的那份,挪到旁边叫什么
    clock = ""                                          # 要给检查命令换一个假钟时,写在这里
    SKIP = "mark, was = os.environ['MARK'], time.monotonic\ntime.monotonic = time.perf_counter = lambda: was() + (os.path.exists(mark) and os.path.getsize(mark))"

    def args(self, breaks, extra, test, base):
        """用 SKIP 这个假钟时,测试往记号里写几个字节,就当过了几秒:不用真等,机器再忙也不会误判。"""
        fake = ["-c", "import os, runpy, sys, time\n%s\nsys.argv = sys.argv[1:]\n"
                      "runpy.run_path(sys.argv[0], run_name='__main__')" % self.clock] if self.clock else []
        args = [PY] + fake + [str(GATE), "--base", base, "--test", test] + list(extra)
        if breaks is not None:
            (self.out / "breaks.json").write_text(json.dumps(breaks), encoding="utf-8")
            args += ["--breaks", str(self.out / "breaks.json")]
        return args

    def gate(self, breaks=None, *extra, test=RUN, base="main", cwd="."):
        p = subprocess.run(self.args(breaks, extra, test, base), cwd=str(self.root / cwd), env=self.env, timeout=60,
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        return p.returncode, p.stdout.decode()

    def tree(self, skip=(".git",)):
        """每个文件的种类、权限、内容。"""
        got = {}
        for p in sorted(self.root.rglob("*")):
            name = p.relative_to(self.root).as_posix()
            if name.split("/")[0] in skip or "__pycache__" in name:
                continue
            got[name] = os.readlink(str(p)) if p.is_symlink() else (oct(p.stat().st_mode), "目录" if p.is_dir() else p.read_bytes())
        return got


class 查什么(Repo):
    def test_都查过了_可以合_最后一行报数(self):
        self.add_up()
        code, out = self.gate([WRONG, WRONG_NEGATIVE])
        self.assertEqual((code, out.strip().splitlines()[-1]), (0, "可以合。2 处改坏,2 处红,0 处决定不补"), out)
        self.assertIn("改坏就红:多加了一(app.py)    ←", out)

    def test_现在的代码是红的_停下(self):
        self.add_up("open(os.environ['MARK'], 'a').write('跑')\nassert app.up(1) == 3\n")
        code, out = self.gate([WRONG])
        self.assertEqual(code, 1)
        self.assertRegex(out, r"现在的代码上,测试是红的.*    ← AssertionError")
        self.assertIn("先别合:1 条不通过,清单还没跑", out.splitlines()[-1])
        self.assertEqual((self.out / "记号").read_text(), "跑", "红了还往下跑")
        self.assertIn("清单还没跑", self.gate([WRONG], "--same")[1])
        self.assertNotIn("清单还没跑", self.gate()[1])                  # 没给清单,就没有没跑的

    def test_新测试在旧代码上也绿_不通过(self):
        self.add_up("assert app.low(3) == 3\n")
        code, out = self.gate([dict(WRONG, old="max(n, 0)", new="n")])
        self.assertEqual(code, 1)
        self.assertIn("不通过 新测试放到旧代码上,是绿的", out)
        self.assertIn("--same", out)
        self.assertNotIn("清单还没跑", out)

    def test_没有新测试_不跑(self):
        self.commit({"app.py": NEW})
        code, out = self.gate([WRONG], test="echo 跑了")
        self.assertEqual(code, 1)
        self.assertIn("没有新增或改过的测试", out)
        self.assertNotIn("通过", out)
        self.git("rm", "-q", "tests/t.py")                  # 只删测试,也不算有新测试
        self.commit()
        self.assertIn("没有新增或改过的测试", self.gate([WRONG])[1])

    def test_改坏还绿_点名(self):
        self.add_up("assert app.up(1) == 2\n")
        code, out = self.gate([WRONG, WRONG_NEGATIVE])
        self.assertEqual(code, 1)
        self.assertIn("不通过 改坏还绿,测试漏掉了这种错:负数没拦住(app.py)\n", out)
        self.assertIn("先别合:1 条不通过。2 处改坏,1 处红,0 处决定不补", out)

    def test_决定不补的_列给人看_不拦_理由不能是空的(self):
        self.add_up()
        code, out = self.gate([WRONG, dict(SAME_THING, accept="改了等于没改")])
        self.assertEqual(code, 0, out)
        self.assertIn("请人看 改坏还绿,决定不补:换个写法(app.py)    ← 改了等于没改", out)
        self.assertIn("可以合。2 处改坏,1 处红,1 处决定不补", out)
        for nothing in ("", "  ", True):                    # 理由是空的,照样拦
            code, out = self.gate([WRONG, dict(SAME_THING, accept=nothing)])
            self.assertEqual(code, 1, "理由写成 %r 也放行了" % nothing)
            self.assertNotIn("Traceback", out)

    def test_没拆过_不算过(self):
        self.add_up()
        for breaks in (None, [], [dict(SAME_THING, accept="改了等于没改")]):
            code, out = self.gate(breaks)
            self.assertEqual(code, 1, out)
            self.assertIn("还没人拆过", out.splitlines()[-1])
            self.assertNotIn("清单还没跑", out)

    def test_红的都不在这次改过的文件里_还没人拆过(self):
        self.write({"new.py": "def two():\n    return 2\n"})
        os.chmod(str(self.root / "new.py"), 0o755)          # 可执行的脚本也是新代码
        self.commit({"tests/t.py": HEAD + "import new\nassert app.low(-1) == 0\nassert new.two()\n"})
        missed = {"why": "弄坏新代码", "file": "new.py", "old": "return 2", "new": "return 3"}
        for breaks in ([WRONG_OLD], [WRONG_OLD, dict(missed, accept="懒得补")]):
            code, out = self.gate(breaks)
            self.assertEqual(code, 1, out)
            self.assertIn("改坏就红:弄坏老代码(app.py,这次没改过)", out)
            self.assertIn("红的都不在这次改过的文件里", out.splitlines()[-1])
            self.assertIn(",1 处红,", out.splitlines()[-1])
        code, out = self.gate([WRONG_OLD, dict(missed, new="return 0")])
        self.assertEqual(code, 0, out)
        self.assertIn("改坏就红:弄坏新代码(new.py)    ←", out)

    def test_没有新代码可弄坏的_弄坏老代码也算(self):
        self.git("checkout", "-q", "main")
        self.commit({"gone.py": "x = 1\n"})
        self.git("checkout", "-q", "-B", "work")
        self.git("rm", "-q", "gone.py")
        asserts = "assert app.low(-1) == 0\nassert not os.path.exists('gone.py')\n"
        self.commit({"tests/t.py": HEAD + asserts})
        code, out = self.gate([WRONG_OLD])                  # 只删了文件
        self.assertEqual(code, 0, out)
        self.git("branch", "-f", "main")
        self.commit({"说明.md": "补测试时顺手改的\n", "tests/t.py": HEAD + asserts + "assert app.low(7) == 7\n"})
        code, out = self.gate([WRONG_OLD], "--same")        # 只补了测试
        self.assertEqual(code, 0, out)
        self.assertNotIn("这次没改过", out)

    def test_卡死_算红_不会一直等(self):
        """修死循环的改动:新测试放到旧代码上跑不完,改坏了也跑不完。转一圈当过了一秒。"""
        self.clock = self.SKIP
        loop = ("import os, time\nend = time.time() + 10\n\ndef down(n):\n    while n > 0 and time.time() < end:\n        time.sleep(0.01)\n"
                "        with open(os.environ['MARK'], 'a') as f:\n            f.write('.')\n        n -= %d\n"
                "    if n > 0:\n        open(os.environ['MARK'] + '没停掉', 'w').close()\n    return n\n")
        self.commit({"app.py": loop % 0, "tests/t.py": HEAD})
        self.git("branch", "-f", "main")
        self.commit({"app.py": loop % 1, "tests/t.py": HEAD + (
            "import signal\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)     # 好好说停不下来的,也得停\nassert app.down(2) == 0\n")})
        code, out = self.gate([{"why": "不往前走", "file": "app.py", "old": "n -= 1", "new": "n -= 0"}], "--limit", "15")
        self.assertEqual(code, 0, out)
        self.assertFalse((self.out / "记号没停掉").exists(), "说是停掉了,其实一直等到它自己跑完")
        self.assertIn("新测试放到旧代码上,是红的    ← 卡住了", out)
        self.assertIn("改坏就红:不往前走(app.py)    ← 卡住了:超过 15 秒没跑完", out)
        code, out = self.gate([], "--limit", "15", test='printf %020d 0 >> "$MARK"; sleep 5')
        self.assertIn("← 卡住了", out.splitlines()[0], "说的是一遍最多跑几秒,第一遍也算")

    def test_旧测试删改了几行_列给人看(self):
        self.git("checkout", "-q", "main")
        self.commit({"tests/more.py": "a = 1\nb = 2\nc = 3\n", "tests/same.py": "a = 1\n", "tests/样本.bin": b"\0\1"})
        self.git("checkout", "-q", "-B", "work")
        self.git("rm", "-q", "tests/more.py", "tests/样本.bin")
        self.commit({"app.py": NEW, "tests/t.py": HEAD + "assert app.up(1) == 2\n"})
        code, out = self.gate([WRONG])
        self.assertEqual(code, 0, out)
        self.assertIn("请人看 旧测试删改了 3 行:tests/more.py", out)
        self.assertIn("请人看 旧测试删改了 1 行:tests/t.py", out)
        self.assertIn("请人看 旧测试删改了 ? 行:tests/样本.bin", out)       # 二进制的,git 数不出行
        self.assertNotIn("same.py", out)

    def test_只重构_加_same(self):
        self.git("mv", "tests/t.py", "t.py")                # 没有 tests/ 目录的项目,也不必写 --tests
        self.commit()
        self.git("branch", "-f", "main")
        self.commit({"app.py": "def low(n):\n    return n if n > 0 else 0\n"})
        breaks = [{"why": "负数没拦住", "file": "app.py", "old": "n > 0", "new": "True"}]
        code, out = self.gate(breaks, "--same", test='"%s" t.py' % PY)
        self.assertEqual(code, 0, out)
        self.assertIn("通过   同一批测试放到旧代码上,是绿的", out)

    def test_只补测试_加_same(self):
        self.commit({"tests/t.py": HEAD + "assert app.low(-1) == 0\nassert app.low(7) == 7\n"})
        code, out = self.gate([{"why": "一律返回零", "file": "app.py", "old": "max(n, 0)", "new": "0"}], "--same")
        self.assertEqual(code, 0, out)

    def test_说是不改行为_其实改了(self):
        self.add_up()
        code, out = self.gate([WRONG], "--same")
        self.assertEqual(code, 1)
        self.assertIn("不通过 同一批测试放到旧代码上,是红的", out)

    def test_main_往前走了_还是和分叉点比(self):
        self.add_up()
        self.git("checkout", "-q", "main")
        self.commit({"app.py": NEW, "later.txt": "main 上后来的\n"})
        self.git("checkout", "-q", "work")
        code, out = self.gate([WRONG])
        self.assertEqual(code, 0, out)

    def test_测试文件和实现放在一起_用通配认(self):
        self.git("rm", "-q", "tests/t.py")                  # 搬走了的旧测试,写在 --tests 里也算对得上
        self.commit({"app.py": NEW, "tests_util.py": "two = 2\n",
                     "src/pkg/app_test.py": HEAD + "import tests_util\nassert app.up(1) == tests_util.two\n"})
        test = '"%s" src/pkg/app_test.py' % PY
        ours = {"why": "名字像测试的实现", "file": "tests_util.py", "old": "2", "new": "3"}
        for tests in (("*_test.py", "--tests", "tests"),              # 写两次 --tests 是两样都要
                      ("src/*/", "tests/"),                         # 目录也能带通配,像 packages/*/tests/
                      ("**/pkg/**/*_test.py",), ("**/src/**/app_test.py",)):    # ** 可以是零层,有两个时各算各的
            code, out = self.gate([WRONG, ours], "--tests", *tests, test=test)
            self.assertEqual(code, 0, "%s\n%s" % (tests, out))
        for tests in ("./src/pkg/", "src/{pkg,web}/", "scr/pkg/"):     # 一个文件都对不上,多半是写错了:不说的话,那里的测试会被当成实现
            code, out = self.gate([WRONG], "--tests", "*_test.py", tests, test=test)
            self.assertEqual(code, 1, out)
            self.assertIn(tests + " 一个文件都对不上", out)
        out = self.gate([dict(WRONG, file="src/pkg/app_test.py", old="== tests", new="!= tests"), dict(WRONG, file="tests/t.py", old="app.low")],
                        "--tests", "*_test.py", test=test)[1]
        self.assertIn("src/pkg/app_test.py 是测试文件", out)
        self.assertNotIn("tests/t.py 是测试文件", out)                 # 自己写了 --tests,就不再算上默认的 tests/

    def slow(self, fast, rebuilt):
        """没变就秒回、变了要重新编译:原样的代码跑 fast 秒,别的跑 rebuilt 秒。"""
        self.add_up("open(os.environ['MARK'], 'a').write('.' * (%d if 'n + 1' in open('app.py').read() else %d))\nassert app.up(1) == 2\n" % (fast, rebuilt))
        return self.gate([SAME_THING])

    def test_第一遍吃了缓存_改坏后要重新编译_慢不等于卡死(self):
        """go test、cargo 都这样。慢却跑得完、又是绿的,就得说还绿。"""
        self.clock = self.SKIP
        code, out = self.slow(0, 45)
        self.assertIn("不通过 改坏还绿", out)
        self.assertEqual(code, 1)

    def test_本来就慢的测试_时限跟着变长(self):
        """第一遍 20 秒,改坏后重新编译 100 秒:不到 10 倍就不算卡死,得说还绿。"""
        self.clock = self.SKIP
        self.assertIn("不通过 改坏还绿", self.slow(20, 100)[1])
        self.clock = "real = time.time\ntime.time = lambda: real() + 60 * (os.path.exists(os.environ['MARK']) and os.path.getsize(os.environ['MARK']))"
        self.assertIn("不通过 改坏还绿", self.slow(0, 61)[1], "合上盖子睡了一小时,也当成卡住了")

    def test_旧代码留下的东西让后面全红_不算抓到(self):
        """旧代码那一遍留下了旧的数据库、旧的编译结果,之后每一遍都红,和改坏无关。"""
        self.commit({".gitignore": "数据/\n", "app.py": NEW, "tests/t.py": HEAD + (
            "if not hasattr(app, 'up'):\n    os.makedirs('数据', exist_ok=True)\n    open('数据/旧版', 'w').close()\n"
            "assert not os.path.exists('数据/旧版')\nassert app.up(1) == 2\n")})
        code, out = self.gate([SAME_THING])
        self.assertEqual(code, 1, out)
        self.assertNotIn("清单还没跑", out)

    def test_写了理由却红了_按红算(self):
        self.add_up()
        code, out = self.gate([dict(WRONG, accept="以为抓不到")])
        self.assertEqual(code, 0, out)
        self.assertIn("可以合。1 处改坏,1 处红,0 处决定不补", out)

    def test_旧测试只加不删_不列(self):
        self.add_up()
        self.commit({"tests/新样本.bin": b"\0\1"})             # 二进制的,git 数不出删了几行
        self.assertNotIn("请人看", self.gate([WRONG])[1])


class 拒跑(Repo):
    def setUp(self):
        super().setUp()
        self.add_up()

    def refused(self, out):
        self.assertNotIn("通过", out, "拒跑之前不该跑测试")

    def test_有没提交的改动(self):
        self.write({"app.py": NEW + "# 改了一半\n"})
        self.git("mv", "tests/t.py", "tests/改名.py")
        code, out = self.gate([WRONG])
        self.assertEqual(code, 1)
        for name in ("app.py", "tests/t.py", "tests/改名.py"):
            self.assertIn(name, out)
        self.assertRegex(out.splitlines()[-1], "别提交也别收走.*先问人")        # 常有会话只照最后一行做:最后一行不能是收走别人东西的命令
        self.refused(out)
        self.assertTrue((self.root / "app.py").read_text(encoding="utf-8").endswith("# 改了一半\n"))

    def test_有没跟踪的文件_哪怕在新目录里(self):
        self.write({"新 目录/忘了提交.py": ""})
        code, out = self.gate([WRONG])
        self.assertEqual(code, 1)
        self.assertIn("新 目录/忘了提交.py", out)
        self.refused(out)

    def test_清单放在仓库里不用提交(self):
        self.write({"breaks.json": json.dumps([WRONG]), "sub/a.txt": ""})
        self.git("add", "sub")
        self.git("commit", "-q", "-m", "x")
        code, out = self.gate(None, "--breaks", "../breaks.json", cwd="sub")
        self.assertEqual(code, 0, out)
        self.git("add", "breaks.json")                      # 顺手 add 过
        code, out = self.gate(None, "--breaks", "breaks.json")
        self.assertEqual(code, 0, out)
        self.git("commit", "-q", "-m", "x")                 # 早先提交过,这次又改了
        self.write({"breaks.json": json.dumps([WRONG, WRONG_NEGATIVE])})
        code, out = self.gate(None, "--breaks", "breaks.json", test='cat breaks.json >> "$MARK"; ' + RUN)
        self.assertEqual(code, 0, out)
        self.assertEqual((self.out / "记号").read_text(), json.dumps([WRONG, WRONG_NEGATIVE]) * 5, "跑旧代码时把清单也换掉了:再被强杀,没提交的几项就没了")

    def test_清单写错_一次说全(self):
        os.symlink("app.py", str(self.root / "link.py"))
        self.commit({".gitignore": "装的/\n", "两处.py": "a\na\n"})
        self.write({"装的/x.py": "n + 1\n"})
        breaks = [WRONG, {"why": "缺项", "file": "app.py", "old": "n + 1"}, "不是对象", dict(WRONG, old=1),
                  dict(WRONG, file="tests/t.py", old="import app"), dict(WRONG, old="没有这句"),
                  dict(WRONG, file="两处.py", old="a"), dict(WRONG, file="没有.py"), dict(WRONG, file="装的/x.py"),
                  dict(WRONG, file="link.py"), dict(WRONG, file="../breaks.json", old="缺项"), dict(WRONG, old=""), dict(WRONG, new=WRONG["old"])]
        code, out = self.gate(breaks)
        self.assertEqual(code, 1)
        self.refused(out)
        self.assertEqual([x.split(":")[0].strip() for x in out.splitlines()[1:]], ["第 %d 项" % i for i in range(2, 14)], out)
        self.assertIn("tests/t.py 是测试文件", out)
        self.assertIn("现在是 2 次", out)

    def test_不是仓库_说清楚(self):
        code, out = self.gate([WRONG], base="没有这个分支")
        self.assertEqual(code, 1)
        self.assertIn("git merge-base 失败", out)
        self.refused(out)
        self.env["GIT_CEILING_DIRECTORIES"] = str(self.out)     # 不许往上找到同夏自己的仓库
        (self.out / "别处").mkdir()
        code, out = self.gate([WRONG], cwd="../别处")
        self.assertEqual(code, 1)
        self.assertIn("git rev-parse 失败", out)
        self.assertNotIn("Traceback", out)

    def test_没有共同的祖先_说清楚(self):
        """CI 默认只拉一层历史,就会这样;git 自己一个字都不说。"""
        self.git("checkout", "-q", "--orphan", "另起")
        self.commit({"app.py": NEW})
        code, out = self.gate([WRONG])
        self.assertEqual(code, 1)
        self.assertIn("没有共同的祖先", out)
        self.refused(out)

    def test_说是不改行为_却什么都没改(self):
        code, out = self.gate([WRONG], "--same", base="work")
        self.assertEqual(code, 1)
        self.assertIn("没有任何改动", out)
        self.refused(out)

    def test_别处同名的清单_照样算没提交(self):
        self.write({"sub/breaks.json": "[]"})
        code, out = self.gate([WRONG])
        self.assertEqual(code, 1)
        self.assertIn("sub/breaks.json", out)
        self.refused(out)

    def test_清单读不了_说一句话_不甩一屏堆栈(self):
        self.write({"breaks.json": '[{"why": "多一个逗号",}]', "数字.json": "5"})
        for name in ("breaks.json", "没有这个文件.json", "数字.json"):
            code, out = self.gate(None, "--breaks", name)
            self.assertEqual(code, 1)
            self.refused(out)
            self.assertNotIn("Traceback", out)
            self.assertIn("清单读不了", out)


class 不留痕迹(Repo):
    def messy(self):
        """各种花样的改动:换行符、权限、软链接、新增、删除、文件和目录互换。"""
        self.git("checkout", "-q", "main")
        self.commit({"中 文.txt": b"a\r\nb\r\n\0\xff", "run.sh": "old\n", "plain.sh": "same\n", "gone/deep/x.txt": "删掉\n",
                     "thing": "本来是文件\n", "folder/x.txt": "本来是目录\n", "to_link": "本来是文件\n", "要能执行.sh": "same\n"})
        os.chmod(str(self.root / "run.sh"), 0o755)
        for name, to in (("old_link", "run.sh"), ("dir_link", "tests"), ("moved_link", "run.sh")):
            os.symlink(to, str(self.root / name))
        self.commit()
        self.git("checkout", "-q", "-B", "work")
        for name in ("gone", "folder", "thing", "to_link", "old_link", "dir_link", "moved_link"):
            self.git("rm", "-rq", name)
        self.write({"app.py": NEW, "tests/t.py": HEAD + "assert app.up(1) == 2\n", "中 文.txt": b"a\r\nc\r\n\0\xfe",
                    "run.sh": "new\n", "thing/y.txt": "变成目录\n", "folder": "变成文件\n", "added/deep/z.txt": "新增\n"})
        for name, to in (("to_link", "run.sh"), ("moved_link", "app.py"), ("new_link", "tests")):
            os.symlink(to, str(self.root / name))
        os.chmod(str(self.root / "要能执行.sh"), 0o755)          # 内容没变,这次只加了可执行位
        self.commit()
        os.chmod(str(self.root / "run.sh"), 0o744)
        os.chmod(str(self.root / "plain.sh"), 0o600)
        os.chmod(str(self.root / "app.py"), 0o640)

    def test_逐字节还原_花样再多也一样(self):
        self.messy()
        before = self.tree()
        code, out = self.gate([WRONG, {"why": "不是 UTF-8 的文件", "file": "中 文.txt", "old": "c", "new": "d", "accept": "没有测试管它"}])
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.git("status", "--porcelain"), b"")

    def test_旧代码那一遍_和真的检出旧代码一样(self):
        self.messy()
        self.add_probe()
        self.gate([WRONG], test=self.probe + RUN)
        seen = json.loads((self.out / "记号").read_text(encoding="utf-8").splitlines()[1])
        subprocess.run(["git", "clone", "-q", "-b", "main", str(self.root), str(self.out / "旧")], env=self.env, check=True)
        subprocess.run(self.probe + "true", shell=True, cwd=str(self.out / "旧"), env=self.env, check=True)
        want = json.loads((self.out / "记号").read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual({k: v for k, v in seen.items() if not k.startswith("tests")},
                         {k: v for k, v in want.items() if not k.startswith("tests")})
        self.assertIn("thing", want)

    def test_新增的文件_权限也还原(self):
        self.git("checkout", "-q", "main")
        self.commit({"数据/深/.gitkeep": ""})
        self.git("checkout", "-q", "-B", "work")
        self.git("rm", "-q", "数据/深/.gitkeep")
        self.commit({"app.py": NEW, "tests/t.py": HEAD + "assert app.up(1) == 2\n", "added.txt": "新增\n", "私人/k.txt": "新增\n"})
        os.chmod(str(self.root / "added.txt"), 0o600)
        before = self.tree()
        self.assertEqual(self.gate([WRONG])[0], 0)
        self.assertEqual(self.tree(), before)
        os.chmod(str(self.root / "私人"), 0o700)              # 目录也一样:只给自己看的还是只给自己看
        (self.root / "数据/深").mkdir(parents=True)           # 本来就在的空目录还在,有几层就还有几层
        before = self.tree()
        self.assertEqual(self.gate([WRONG])[0], 0)
        self.assertEqual(self.tree(), before)

    def test_只读的文件_照样换_照样还原(self):
        self.add_up()
        os.chmod(str(self.root / "app.py"), 0o444)
        before = self.tree()
        code, out = self.gate([WRONG])
        self.assertEqual(code, 0, out)
        self.assertEqual(self.tree(), before)

    def test_只改大小写的改名_文件名也还原(self):
        """macOS 默认不分大小写,git status 看不出文件名变了,可是 import 认。旧代码那一遍要换成旧名字,跑完再换回来。"""
        self.git("checkout", "-q", "main")
        self.commit({"Helper.py": "x = 1\n", "app.py": "import Helper\n" + NEW, "tests/t.py": HEAD + "assert app.up(1) == 2\n"})
        self.git("checkout", "-q", "-B", "work")
        self.git("mv", "Helper.py", "helper.py")
        self.commit({"app.py": "import helper\n" + NEW})
        code, out = self.gate([SAME_THING], "--same")
        self.assertIn("放到旧代码上,是绿的", out)
        self.assertIn("helper.py", os.listdir(str(self.root)))
        self.assertNotIn("改坏就红", out)
        self.assertNotIn("有人", out)
        self.assertEqual(self.git("status", "--porcelain"), b"")
        out = self.gate([SAME_THING], "--same", test="ls | grep -qx Helper.py && echo '# 别人写的' >> Helper.py; " + RUN)[1]
        self.assertEqual(re.findall("有人动过这个文件:(.*?)    ←", out), ["Helper.py" + self.LATE + "1"])
        self.assertIn("helper.py", os.listdir(str(self.root)))

    def test_换行符由_git_转换的仓库_旧代码也转换(self):
        self.git("config", "core.autocrlf", "true")
        self.add_up("open(os.environ['MARK'], 'a').write(str(open('app.py', 'rb').read().count(b'\\r\\n') > 0) + ' ')\nassert app.up(1) == 2\n")
        for name in ("app.py", "tests/t.py"):
            (self.root / name).unlink()
        self.git("checkout", "-q", "--", ".")
        before = self.tree()
        self.assertEqual(self.gate([WRONG])[0], 0)
        self.assertEqual((self.out / "记号").read_text(), "True " * 4)
        self.assertEqual(self.tree(), before)

    def add_probe(self):
        (self.out / "probe.py").write_text(
            "import json, os\ngot = {}\n"
            "for d, ds, fs in os.walk('.'):\n"
            "    ds[:] = [x for x in ds if x not in ('.git', '__pycache__')]\n"
            "    for x in fs + ds:\n"
            "        p = os.path.join(d, x)\n"
            "        got[p[2:]] = os.readlink(p) if os.path.islink(p) else '目录' if os.path.isdir(p) else "
            "[os.access(p, os.X_OK), open(p, 'rb').read().hex()]\n"
            "open(os.environ['MARK'], 'a', encoding='utf-8').write(json.dumps(got) + '\\n')\n", encoding="utf-8")
        self.probe = '"%s" "%s"; ' % (PY, self.out / "probe.py")

    def test_不写_git_目录(self):
        self.add_up()
        look = lambda: {str(p): (p.stat().st_mtime_ns, p.stat().st_size) for p in (self.root / ".git").rglob("*")}
        before = look()
        self.assertEqual(self.gate([WRONG])[0], 0)
        self.assertEqual(look(), before)

    def shown(self, out, after="有人提交过.*?", cwd="."):
        """把它给的那条查看命令照跑一遍。"""
        told = re.search(after + r"(git [-=\w ]+)", out, re.ASCII)
        self.assertTrue(told, "一个字没提:\n" + out)
        return subprocess.run(told.group(1), shell=True, cwd=str(self.root / cwd), env=self.env, check=True, stdout=subprocess.PIPE).stdout.decode()

    def killed(self, how, old=False):
        """跑到一半(改坏了,或换上了旧代码)的时候杀掉。文件要还原,测试进程要停。"""
        self.messy()
        test = HEAD + ("" if old else "app.up\n") + (
            "if getattr(app, 'up', int)(1) != 2:\n    open(os.environ['MARK'], 'w').write(str(os.getpid()))\n    time.sleep(600)\n")
        self.commit({"tests/t.py": test})
        os.chmod(str(self.root / "app.py"), 0o640)
        os.chmod(str(self.root / "added"), 0o700)
        before = self.tree()
        p = subprocess.Popen(self.args([WRONG], (), RUN, "main"), cwd=str(self.root), env=self.env, start_new_session=True,
                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        mark = self.out / "记号"
        test_pid = int(wait(lambda: mark.exists() and mark.read_text()))
        self.assertNotEqual(self.tree(), before, "还没换上就动手了,这条测试没测到东西")
        if old:
            self.assertNotIn("git stash", self.gate([WRONG])[1], "正换着文件,却教人把它们收走")
        with open(str(self.root / "app.py"), "a", encoding="utf-8") as f:
            f.write("# 别的会话写的\n")
        p.stdout.close()                                    # 听的人也没了:这时说话会报错,不能耽误还原
        how(p.pid)
        p.wait(10)
        wait(lambda: not alive(test_pid))
        wait(lambda: {k: v for k, v in self.tree().items() if k != "app.py" + self.LATE + "1"} == before)
        self.assertIn("# 别的会话写的\n", (self.root / ("app.py" + self.LATE + "1")).read_text(encoding="utf-8"))

    def test_强杀_单个进程_整个进程组(self):
        self.killed(lambda pid: os.kill(pid, signal.SIGKILL))
        self.doCleanups()
        self.setUp()
        self.killed(lambda pid: os.killpg(pid, signal.SIGKILL))

    def test_强杀整个进程组_在旧代码那一遍(self):
        self.killed(lambda pid: os.killpg(pid, signal.SIGKILL), old=True)

    def test_强杀整棵进程树(self):
        def tree(pid):
            kids = subprocess.run(["pgrep", "-P", str(pid)], stdout=subprocess.PIPE).stdout.split()
            return [x for k in kids for x in tree(int(k))] + [pid]
        self.killed(lambda pid: [os.kill(x, signal.SIGKILL) for x in tree(pid)])

    def test_连还原的进程一起被强杀_照它说的做就还原(self):
        """Codex 在 Linux 上的沙箱会这样。清单没被忽略,也不能跟着收走。"""
        self.git("checkout", "-q", "main")
        self.commit({"页/本地.cfg": "早先误提交的旧内容\n"})
        self.messy()
        self.git("rm", "-q", "--cached", "页/本地.cfg")
        self.commit({"tests/t.py": HEAD + "if not hasattr(app, 'up'):\n    open(os.environ['MARK'], 'w').write(str(os.getpid()))\n"
                                          "    time.sleep(600)\nassert app.up(1) == 2\n", "页/[id].txt": "新增\n", "页/.gitignore": ".env\n*.cfg\n"})
        self.write({"清 单.json": json.dumps([WRONG]), "页/.env": "这次才忽略的,旧代码那一遍它又冒出来了\n", "页/本地.cfg": "git 里没有这一份\n"})
        listed = ("--breaks", str(self.root / "清 单.json"))
        p = subprocess.Popen(self.args(None, listed, RUN, "main"), cwd=str(self.root), env=self.env,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        mark = self.out / "记号"
        test_pid = int(wait(lambda: mark.exists() and mark.read_text()))
        subprocess.run(["pkill", "-KILL", "-f", "gate.py.*%s" % self.out.name], check=True)
        p.wait(10)
        os.kill(test_pid, signal.SIGKILL)
        self.assertIn(b"folder/x.txt", self.git("status", "--porcelain", "-uall"), "旧代码没留在原地,这条测试没测到东西")
        self.do_as_told(None, *listed)
        self.assertEqual(self.git("status", "--porcelain", "-uall", "-z").decode(), "?? 清 单.json\0")
        self.assertTrue((self.root / "页/.env").exists(), "人的 .env 被一起收走了")
        self.assertEqual((self.root / "页/本地.cfg").read_text(encoding="utf-8"), "git 里没有这一份\n", "移出 git、本地还留着的,被旧内容盖掉了")
        self.assertEqual(self.gate(None, *listed, test="true")[0], 1)
        self.assertNotIn("没提交", self.gate(None, *listed, test="true")[1])

    def test_人没提交的改动_照它说的做也丢不了(self):
        self.commit({"app.py": NEW, "tests/t.py": HEAD + "assert app.up(1) == 2\n", "旧的.txt": "要删\n", "原名.txt": "要改名\n"})
        (self.root / "旧的.txt").unlink()
        self.git("mv", "原名.txt", "新名.txt")
        self.write({"app.py": NEW + "# 改了一半\n", "新 目录/[草稿].txt": "还没提交\n"})
        self.write({"很多/%d.txt" % i: "" for i in range(30)})
        before = self.tree()
        self.do_as_told([WRONG])                            # 清单在仓库外面,命令里就不能提它
        self.assertEqual(self.git("status", "--porcelain"), b"")
        self.git("stash", "pop", "-q")
        self.assertEqual(self.tree(), before)
        self.commit({".gitignore": "/breaks.json\n"})        # 清单已被忽略:本来就收不走,命令里再提它,git 反而报错
        self.write({"app.py": NEW + "# 又改了一半\n", "breaks.json": json.dumps([WRONG])})
        self.do_as_told(None, "--breaks", "breaks.json")
        self.assertEqual(self.git("status", "--porcelain"), b"")
        self.assertTrue((self.root / "breaks.json").exists())

    def do_as_told(self, breaks, *extra):
        """它拒跑,再把它给的那行恢复命令原样执行一遍。"""
        code, out = self.gate(breaks, *extra)
        self.assertEqual(code, 1)
        self.assertNotIn("git checkout", out)               # 那会丢掉人没提交的改动
        told = re.search(r"git stash -.*", out).group()
        subprocess.run(told, shell=True, cwd=str(self.root), env=self.env, check=True, stdout=subprocess.DEVNULL)

    def test_停止_关终端_中断(self):
        for s in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
            with self.subTest(s):
                self.doCleanups()
                self.setUp()
                self.killed(lambda pid: os.killpg(pid, s))

    def test_第一遍就被停下_测试也停(self):
        self.add_up("open(os.environ['MARK'], 'w').write(str(os.getpid()))\ntime.sleep(600)\n")
        p = subprocess.Popen(self.args([WRONG], (), RUN, "main"), cwd=str(self.root / "tests"), env=self.env, start_new_session=True,
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        mark = self.out / "记号"
        test_pid = int(wait(lambda: mark.exists() and mark.read_text()))
        self.addCleanup(lambda: alive(test_pid) and os.kill(test_pid, signal.SIGKILL))
        code, out = self.gate([WRONG], test="true")         # 同一个目录里又来一个:两份互相换,会把旧代码留在工作区
        self.assertEqual(code, 1)
        self.assertIn("已经有一份检查在跑", out)
        self.assertNotIn("现在的代码上", out)
        os.killpg(p.pid, signal.SIGKILL)
        p.wait(10)
        wait(lambda: not alive(test_pid))
        wait(lambda: "现在的代码上" in self.gate([WRONG], test="true")[1])      # 前一份没了,就又能跑
        self.clock = "import fcntl\ndef no(*_):\n    raise OSError(45, '这种盘不支持')\nfcntl.flock = no"
        self.assertIn("现在的代码上", self.gate([WRONG], test="true")[1], "锁不了的网络盘上,一次都跑不了")

    def test_按名字停止(self):
        """信号直接发到守着还原的那个进程上。"""
        for s in ("-TERM", "-HUP", "-INT"):
            with self.subTest(s):
                self.doCleanups()
                self.setUp()
                self.killed(lambda pid: subprocess.run(["pkill", s, "-f", "gate.py.*%s" % self.out.name], check=True))

    def test_测试进程里_标准输入是空的_停止信号照常_打印什么编码都行(self):
        self.add_up("import select, signal\nsys.stdout.buffer.write(b'\\xff\\xfe\\n')\n"
                    "assert select.select([0], [], [], 5)[0] and not sys.stdin.read(), '标准输入没关上,读它的测试会一直等'\n"
                    "assert signal.getsignal(signal.SIGINT) == signal.default_int_handler, '中断被忽略了'\n"
                    "assert signal.getsignal(signal.SIGTERM) == signal.getsignal(signal.SIGHUP) == signal.SIG_DFL, '停止信号被忽略了'\n"
                    "assert app.up(1) == 2\nassert app.up(-5) == 0\n")
        code, out = self.gate([WRONG])
        self.assertEqual(code, 0, out)

    def test_依赖在被忽略的目录里(self):
        self.commit({".gitignore": "装的/\n", "app.py": NEW, "tests/t.py": HEAD.replace("'.'", "'.', '装的'") + "import dep\nassert app.up(1) == dep.two\n"})
        self.write({"装的/dep.py": "two = 2\n"})
        code, out = self.gate([WRONG])
        self.assertEqual(code, 0, out)

    def test_导入路径指着原来的目录(self):
        self.add_up()
        text = (self.root / "tests/t.py").read_text(encoding="utf-8").replace("'.'", repr(str(self.root)))
        self.commit({"tests/t.py": text})
        code, out = self.gate([WRONG])
        self.assertEqual(code, 0, out)

    def test_测试留在后台的进程_不等它_也不留下它(self):
        self.add_up()
        start = time.time()
        code, out = self.gate([WRONG], test='%s; r=$?; sleep 600 & echo $! >> "$MARK"; exit $r' % RUN)
        self.assertEqual(code, 0, out)
        self.assertLess(time.time() - start, 20)
        pids = (self.out / "记号").read_text().split()
        self.assertEqual(len(pids), 4)                  # 现在的、旧的、改坏的,最后再跑一遍现在的
        wait(lambda: not any(alive(int(x)) for x in pids))

    def test_跑的时候有人动过被换掉的文件_说出来_写的留在旁边(self):
        """同一个目录里常有别的会话在写。分不清是谁动的,就都当成人动的:原文件照样还原,新写的一个字不丢,这一遍不算数。"""
        long = "x" * 240 + ".py"                          # 再接上一截就超过 255 个字:挪不成
        self.git("checkout", "-q", "main")
        names = "换回原样.txt", "删掉.txt", "锁/不让写.txt", "只动权限.txt", "只动时间.txt"
        self.commit(dict.fromkeys(names + ("这次删的.txt",), "旧\n"))
        self.git("checkout", "-q", "-B", "work")
        self.git("rm", "-q", "这次删的.txt")
        self.add_up()
        self.commit({**dict.fromkeys(names, "新\n"), long: "x = 1\n", "包/新的.py": "x = 1\n"})
        os.chmod(str(self.root / "锁"), 0o555)            # 目录不让写,里面的文件还能改:也挪不成
        self.addCleanup(os.chmod, str(self.root / "锁"), 0o755)
        before = self.tree()
        (self.out / "别人.py").write_text(
            "import os\nmine = '# 别的会话写的\\n'\ntext = open('app.py', encoding='utf-8').read()\n"
            "if 'n + 1' not in text:\n    open('app.py', 'a', encoding='utf-8').write(mine)\n"
            "if 'def up' not in text:\n    os.makedirs('包', exist_ok=True)\n    os.remove('删掉.txt')\n"
            "    open('换回原样.txt', 'w', encoding='utf-8').write('新\\n')\n"
            "    os.chmod('只动权限.txt', 0o600)\n    os.utime('只动时间.txt', (1.5, 1.5))\n"
            "    for name in ('包/新的.py', '这次删的.txt', '锁/不让写.txt', %r):\n        open(name, 'a', encoding='utf-8').write(mine)\n" % long, encoding="utf-8")
        code, out = self.gate([WRONG], test='"%s" "%s"; %s' % (PY, self.out / "别人.py", RUN))
        after = self.tree()
        self.assertEqual({k: after.pop(k)[1].decode() for k in sorted(set(after) - set(before))}, {
            "app.py" + self.LATE + "1": OLD + "# 别的会话写的\n",                                 # 换上旧代码的时候
            "app.py" + self.LATE + "2": NEW.replace("n + 1", "n + 2") + "# 别的会话写的\n",       # 改坏的时候,又撞上一回
            "包/新的.py" + self.LATE + "1": "# 别的会话写的\n",                                   # 旧代码里没有的文件,这时存了一份
            "这次删的.txt" + self.LATE + "1": "旧\n# 别的会话写的\n"})                            # 这次删掉的,旧代码那一遍又冒出来
        self.assertEqual(after, before)
        self.assertEqual(code, 1)
        told = [x.split("有人动过这个文件:")[1].split("    ← ") for x in out.splitlines() if "有人动过这个文件:" in x]
        self.assertEqual(sorted(x for x, why in told if re.search("写的那份.*这里.*交给写的人.*临时换上的代码.*只挑回新写的", why)), sorted(set(self.tree()) - set(before)))
        self.assertEqual(sorted(x for x, why in told if "交给写的人" not in why), sorted(["换回原样.txt", "删掉.txt", "锁/不让写.txt", long]))
        self.assertTrue(all(re.search("原样已还原.*测试自己动的.*--tests", why) for _, why in told), out)
        self.assertIn("先别合:8 条不通过", out)           # 只动权限、只动时间的不算
        self.assertNotRegex(out, "放到旧代码上|改坏就红|改坏还绿")      # 两遍都有人动过,就都不下结论
        late = set(self.tree()) - set(before)
        self.write({"app.py": OLD})                       # 当作后来又全被强杀了一次,旧代码也留在原地
        out = self.gate([WRONG])[1]
        self.assertRegex(out, r"app\.py%s2    ← .*你写的.*挑回新写的再删.*不是.*交给写的人" % re.escape(self.LATE))      # 下一次拒跑,也要说得出这是什么,别替人删
        self.assertIn("-def up(n):", self.shown(out, "先看 "))
        told = re.search("git stash -.*", out)
        if told:
            subprocess.run(told.group(), shell=True, cwd=str(self.root), env=self.env, check=True, stdout=subprocess.DEVNULL)
        self.assertEqual(late - set(self.tree()), set(), "照它说的还原,把别人写的那几份也收走了")

    def test_跑的时候有人提交_换分支_说出来(self):
        self.git("checkout", "-q", "main")
        self.commit({"tests/老的.py": "a = 1\n"})
        self.git("checkout", "-q", "-B", "work")
        self.add_up()
        commit, start = "git add -A && git -c maintenance.auto=false commit -qm 顺手; ", self.git("rev-parse", "HEAD").decode()
        code, out = self.gate([WRONG], test="grep -q 'n + 2' app.py && echo 1 | tee 别的.txt > tests/老的.py && " + commit + RUN)
        self.assertEqual(code, 1)
        self.assertNotIn("Traceback", out)
        self.assertIn("+    return n + 2", self.shown(out))
        self.assertIn("原样在开跑时的提交 %s 里" % start[:9], out)      # 不能说"目录里的才是原样":接着再 stash 一下,目录就跟着坏提交走了
        self.assertEqual((self.root / "app.py").read_text(encoding="utf-8"), NEW)
        self.commit()
        code, out = self.gate([WRONG], test='echo >> "$MARK"; [ $(wc -l < "$MARK") = 4 ] && echo 2 > 别的.txt && ' + commit + RUN)
        self.assertEqual(code, 1, "最后一遍里提交的,目录是干净的,可要合的已经不是查过的那个提交")
        self.shown(out)
        code, out = self.gate([WRONG], test="git checkout -q main; false")
        self.assertRegex(out, "测试是红的(.|\n)*换过分支")     # 换回了旧的提交,第一遍就红:得让人知道为什么
        self.git("checkout", "-q", "work")
        self.commit({"新的.py": "two = 2\n"})
        with self.subTest("第一遍里换了分支,那边没有后面要改坏的文件"):
            out = self.gate([dict(WRONG, file="新的.py", old="two", new="three")], test=RUN + " && git checkout -q main")[1]
            self.assertIn("换过分支", out)
            self.assertNotIn("Traceback", out)
        for how, took in (("开了别的分支,提交了改坏的代码,又换回来", "git checkout -q -b 别处 && " + commit + "git checkout -q work"),
                          ("收走了", "git stash -q"), ("只开了新分支,没提交", "git switch -qc 新名"),
                          ("不记移动的仓库里,提交了改坏的代码", commit[:-2])):
            with self.subTest(how):
                self.git("checkout", "-q", "-f", "work")
                if "不记移动" in how:                        # 从来没记过,只有早先收起来的一份:有它在,git log --reflog 就不看当前提交了
                    self.git("config", "core.logAllRefUpdates", "false")
                    os.rename(str(self.root / ".git/logs"), str(self.out / "记过的"))      # 只清空不行:文件还在,git 就接着往里记
                    self.write({"app.py": NEW + "# 早先收起来的\n"})
                    self.git("stash", "-q")
                code, out = self.gate([WRONG], test="grep -q 'n + 2' app.py && %s; %s" % (took, RUN))
                self.assertEqual(code, 1)
                self.assertTrue("+    return n + 2" in self.shown(out) or "没提交" in how, "照它给的命令看,看不到改坏的代码")
                self.assertEqual((self.root / "app.py").read_text(encoding="utf-8"), NEW)
        self.git("config", "core.logAllRefUpdates", "true")
        self.commit()                                       # 上一种情形把改坏的代码提交进来了
        for when in ("! grep -q 'def up' app.py", "grep -q 'n + 2' app.py"):
            with self.subTest("只暂存,没提交", when=when):      # 目录还原了,暂存区里还是临时换上的代码:这时一提交,进去的就是它
                code, out = self.gate([WRONG], test="%s && git add -A; %s" % (when, RUN))
                self.assertEqual(code, 1)
                again = self.gate([WRONG])[1]
                for said in (out, again):                   # 跑完说一遍,下一次拒跑再说一遍
                    self.assertIn("-    return n + 1", self.shown(said, "看 "))
                    self.assertRegex(said, "只有暂存区.*重新 git add 一遍")
                self.assertEqual(again.count("\n  新的.py"), "def up" in when, "旧代码里没有的文件:暂存区里删了,目录里又有,别说两遍")
                self.git("add", "-A")
                self.assertEqual(self.git("status", "--porcelain"), b"")
        other = self.root.with_name("另一个")                # 开在另一个 worktree 里:它的锁不在 .git/ 下面
        self.git("worktree", "add", "-q", "-b", "也在", str(other))
        (self.out / "放后台.py").write_text(                  # 等它占上锁再往下走
            "import os, subprocess, sys, time\nlock = subprocess.check_output(['git', 'rev-parse', '--git-path', 'index.lock']).decode().rstrip('\\n')\n"
            "p = subprocess.Popen(sys.argv[1], shell=True, start_new_session=True)\n"
            "while p.poll() is None and not os.path.exists(lock):\n    time.sleep(0.01)\n", encoding="utf-8")
        aside = lambda cmd: '"%s" "%s" \'%s\'' % (PY, self.out / "放后台.py", cmd)      # 不跟着测试一起被停掉
        hook = self.root / ".git/hooks/pre-commit"
        hook.parent.mkdir(exist_ok=True)
        hook.write_text('#!/bin/sh\nwhile [ $(wc -l < "$MARK") -lt 4 ] || kill -0 $(tail -n 1 "$MARK") 2> /dev/null; do sleep 0.02; done; sleep 0.5\n')      # 等最后一遍跑完,再拖半秒:机器再忙也准
        os.chmod(str(hook), 0o755)
        locked = ': > .git/index.lock; '
        for how, turn, cmd, root in (("提交前的钩子比检查还慢", 3, "git commit -qam 顺手", other), ("锁一直占着", 3, locked, self.root),
                                     ("别人看了一眼状态,锁只占一下", 4, locked + ".git/hooks/pre-commit; rm .git/index.lock", self.root)):
            with self.subTest(how):
                (self.out / "记号").write_text("")
                self.clock = "real = time.sleep\ntime.sleep = lambda s: real(s / 100)" if "一直" in how else ""       # 不真等
                code, out = self.gate([WRONG], cwd=root, test='echo $$ >> "$MARK"; [ $(wc -l < "$MARK") != %d ] || %s; %s' % (turn, aside(cmd), RUN))
                self.assertEqual("可以合" in out, "一下" in how, out)
                self.assertEqual(code, "一下" not in how)
                if turn == 3:
                    self.assertEqual("+    return n + 2" in self.shown(out, cwd=root), "钩子" in how)
                    self.assertIn("还没提交完", out)
            self.clock = ""
            with suppress(OSError): (self.root / ".git/index.lock").unlink()
        hook.unlink()
        with self.subTest("提交了改坏的代码,接着检查被叫停"):       # 不说的话,照下次拒跑时教的 git stash -u 做,留下的正是改坏的那份
            test = "if grep -q 'n + 2' app.py; then " + commit + 'echo "# 别人写的" >> app.py; touch "$MARK"停; sleep 600; fi; ' + RUN
            p = subprocess.Popen(self.args([WRONG], (), test, "main"), cwd=str(self.root), env=self.env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
            wait((self.out / "记号停").exists)
            p.terminate()
            out = p.communicate(timeout=30)[0].decode()
            self.assertIn("有人提交过", out)
            self.assertIn("有人动过这个文件:app.py" + self.LATE + "1", out)
            out = self.gate([WRONG])[1]
            self.assertIn("-    return n + 2", self.shown(out, "先看 "))      # 没人看见上面那句,照它说的先看一眼,也看得出提交里是坏的
            self.assertRegex(out, "目录里就是旧代码或改坏的代码.*\n  git stash -u")               # 不会照着收走:目录里是好的

    def test_测试自己改了仓库里的文件_说出来(self):
        self.add_up()
        code, out = self.gate([WRONG], test="grep -q 'n + 2' app.py && rm app.py; " + RUN)
        self.assertEqual(code, 1, "红是因为文件没了,不是抓到了")
        self.git("checkout", "-q", "main")
        self.commit({"真的/a.txt": "一\n"})
        os.symlink("真的", str(self.root / "库"))
        self.commit()
        self.git("checkout", "-q", "-B", "work")
        self.git("rm", "-q", "库")
        self.add_up()
        self.commit({"库/a.txt": "变成了真目录\n", "后面的.py": "two = 2\n", "tests/t.py": HEAD + "import 后面的\nassert app.up(1) == 后面的.two\n"})
        code, out = self.gate([dict(WRONG, file="后面的.py", old="= 2", new="= 3")],
                              test='[ -L 库 ] && echo 别人写的 >> 真的/a.txt; %s; r=$?; [ -e "$MARK" ] || rm 后面的.py; touch "$MARK"; exit $r' % RUN)
        self.assertEqual(re.findall("跑完后这个文件变了:(.*?)    ←", out), ["后面的.py", "真的/a.txt"])
        self.assertIn("改坏就红:多加了一(后面的.py)", out)      # 轮到它之前就被人删了,也照样弄坏原来那份
        self.assertEqual((self.root / "真的/a.txt").read_text(encoding="utf-8"), "一\n别人写的\n", "没换过的文件,隔着软链接被挪走了")
        self.assertEqual((self.root / "库/a.txt").read_text(encoding="utf-8"), "变成了真目录\n")
        self.assertEqual([x for x in self.tree() if self.LATE in x], [])
        self.commit({"记录.txt": ""})
        code, out = self.gate([WRONG], test="echo x >> 记录.txt; " + RUN)
        self.assertEqual(code, 1)
        self.assertIn("跑完后这个文件变了", out)
        self.assertNotIn("git checkout", out)
        self.assertIn("记录.txt", out)
        self.commit()
        self.assertIn("先别合:2 条不通过,清单还没跑", self.gate([WRONG], test="echo x >> 记录.txt; false")[1])


class 看得懂(Repo):
    def test_清单自己写坏了_不算红_列给人看(self):
        self.add_up()
        slip = {"why": "写坏了", "file": "app.py", "old": "return n + 1", "new": "return n + + = 1"}
        code, out = self.gate([slip])
        self.assertEqual(code, 1, out)
        self.assertIn("还没人拆过", out.splitlines()[-1])
        code, out = self.gate([WRONG, dict(slip, accept="写了理由也一样")])
        self.assertEqual(code, 0, out)                      # 有的语言里,解析数据出错也叫 SyntaxError,所以不拦
        self.assertRegex(out, r"请人看 .*不算.*:写坏了\(app\.py\)    ← SyntaxError")
        self.assertIn("可以合。2 处改坏,1 处红,0 处决定不补", out)

    def test_哪些算清单写坏了(self):
        """各种语言的都要认得;长得像的不能认错;绿的时候也会打印的那一行,和改坏无关。"""
        slips = ["SyntaxError: Unexpected token '='", "IndentationError: unexpected indent", "TabError: inconsistent use of tabs",
                 "a.sh: line 2: syntax error near unexpected token `fi'", "a.sh: 2: Syntax error: \"fi\" unexpected", "a.rb:2: syntax error, unexpected '='", "./a.go:3:5: syntax error: unexpected newline",
                 "PHP Parse error:  syntax error, unexpected '}' in a.php on line 3", "PHP Parse error:  Unclosed '{' in a.php on line 3",
                 "t.rb:2:in 'Kernel#require_relative': /a/app.rb:2: syntax errors found (SyntaxError)",
                 "E       SyntaxError: invalid syntax\n=== short test summary info ===\nFAILED t.py::test_b -   File \"/a/app.py\", line 2",
                 # 下面几条是测试把实现引进来时真跑出来的样子
                 "t.rb:2:in `require_relative': /a/app.rb:2: syntax error, unexpected '=' (SyntaxError)\n  return n + + = 1\n\tfrom t.rb:2:in `<main>'",
                 "syntax error at /a/App.pm line 2, near \"+ =\"\nCompilation failed in require at t.t line 1.\nResult: FAIL",
                 "t.sh: 1: ./app.sh: Syntax error: \"fi\" unexpected (expecting \"then\")", "./app.sh:1: parse error near `fi'\nup 错了", "/a/我的 项目/app.sh: line 1: syntax error near unexpected token `fi'\nup 错了",
                 "/很深的目录" * 40 + "/app.sh: line 1: syntax error near unexpected token `fi'\nup 错了",
                 "t.sh: 1: " + "/很深的目录" * 40 + "/app.sh: Syntax error: \"fi\" unexpected",       # dash 引进路径很长的脚本
                 "\x1b[1;35mSyntaxError\x1b[0m: \x1b[35minvalid syntax\x1b[0m"]                       # 带颜色:Python 3.14 加 FORCE_COLOR=1
        real = ["AssertionError: 'SyntaxError: x' not found in ''", "--- FAIL: TestSyntaxError (0.00s)", "FAILED t.py::test_syntax_error - assert 1 == 2",
                "sqlite3.OperationalError: near \"x\": syntax error", "jinja2.exceptions.TemplateSyntaxError: unexpected '}'",
                "x_test.go:42: parse error: unexpected EOF", "x_test.go:42: pq: syntax error at or near \"FROM\"",     # 测试自己报的,是真抓到了
                "a.c:3:14: error: expected ';' after return", "崩了", " "]     # 最后一种:只有退出码变了,打印的和绿的时候一样
        # macOS 上部分 Python 3.9 直接运行含长中文行的脚本时会误报编码错误。
        self.commit({"app.py": "kind = 0\n", "tests/t.py": "# coding: utf-8\n" + HEAD + (
            "print('  SyntaxError: Unexpected token o in JSON')\ntext = %r[app.kind]\nprint(text)\n"
            "if text == '崩了':\n    os.kill(os.getpid(), 9)\nsys.exit(bool(text))\n" % ([""] + slips + real))})
        code, out = self.gate([{"why": "第 %d 种" % i, "file": "app.py", "old": "kind = 0", "new": "kind = %d" % i}
                               for i in range(1, len(slips + real) + 1)])
        # 不把 out 印出来:里面的语法错会让检查自己这个仓库时,把真抓到的当成清单写坏了
        self.assertEqual([x.split()[0] for x in out.splitlines() if " 种(app.py)" in x], ["请人看"] * len(slips) + ["通过"] * len(real))
        self.assertFalse("in JSON" in out, "绿的时候也打印的那一行,被当成了原因")

    def test_为什么红_挑得出最有用的一行(self):
        spec = importlib.util.spec_from_file_location("gate", str(GATE))
        gate = importlib.util.module_from_spec(spec)
        sys.dont_write_bytecode, was = True, sys.dont_write_bytecode
        spec.loader.exec_module(gate)
        sys.dont_write_bytecode = was
        for text, want in (
                ("F\n=====\nFAIL: test_a (t.T)\n-----\nTraceback:\n  x\nAssertionError: 1 != 2\nFAILED (failures=1)", "AssertionError: 1 != 2"),
                ("____ test_a ____\nE     File \"x.py\", line 1\nE   SyntaxError: invalid syntax\nFAILED x.py", "E   SyntaxError: invalid syntax"),
                ("== FAILURES ==\n> assert not ok(4)\nE assert not True\nt.py:6: AssertionError\n== short test summary info ==\n"
                 "FAILED t.py::test_over - assert not True\n1 failed", "FAILED t.py::test_over - assert not True"),
                ("== FAILURES ==\n1 failed", "1 failed"),
                ("=== RUN TestUp\n--- FAIL: TestUp (0.00s)\n    up_test.go:9: got 1\nFAIL", "--- FAIL: TestUp (0.00s)"),
                ("ok 1 - a\nnot ok 2 - b\n", "not ok 2 - b"),
                ("running 1 test\nthread 't' panicked at src/lib.rs:9\nfailures:", "thread 't' panicked at src/lib.rs:9"),
                ("handled ErrorHandler\nsomething odd\n\n", "something odd"),
                ("\n \n", "没有新的输出"),
                ("AssertionError: " + "很长的说明" * 40, "AssertionError: " + ("很长的说明" * 40)[:134]),     # 从头截,不从行尾倒着切
                ("cc -c up.c\nup.c:3:14: error: expected ';' after return\n1 error generated.\nmake: *** [up.o] Error 1", "up.c:3:14: error: expected ';' after return"),
                ("Up.java:3: error: ';' expected\n  return n + 1\n1 error", "Up.java:3: error: ';' expected"),
                ("src/up.ts:3:5 - error TS2322: Type 'string' is not assignable\n3   return s\nFound 1 error.", "src/up.ts:3:5 - error TS2322: Type 'string' is not assignable"),
                ("/a/Up.swift:3:5: error: expected expression\nerror: emit-module command failed", "/a/Up.swift:3:5: error: expected expression")):
            self.assertEqual(gate.reason(text)[0], want)
        self.assertIn("error: expected ';'", gate.reason("/很深的目录" * 40 + "/up.c:3:14: error: expected ';' after return")[0])
        start = time.time()
        gate.reason("0:" * 20000)
        self.assertLess(time.time() - start, 3, "超长的一行拖住了它")

    def test_照_README_装两遍_不多出东西(self):
        text = (HERE.parent / "README.md").read_text(encoding="utf-8").split("### 2.")[0]
        steps = [x for block in re.findall(r"```bash\n(.*?)```", text, re.S) for x in block.splitlines() if x.startswith(("mkdir", "cp", "ln"))]
        self.assertEqual(len(steps), 4, steps)
        (self.root / ".tongxia-tmp").symlink_to(HERE.parent)
        seen = []
        for _ in range(2):
            subprocess.run(["sh", "-ec", "\n".join(steps)], cwd=str(self.root), env=self.env, check=True)
            seen.append(self.tree(skip=(".git", ".tongxia-tmp")))
        self.assertEqual(seen[1], seen[0])
        self.assertTrue((self.root / ".claude/skills/tongxia/scripts/gate.py").is_file())

    def test_旧名只留在该留的地方_说明里的路径都在_查找旧版入口文件的命令找得到(self):
        top, name = HERE.parent, GATE.parents[1].name
        readme, agents, skill = ((top / x).read_text(encoding="utf-8") for x in ("README.md", "AGENTS.md", ".agents/skills/%s/SKILL.md" % name))
        self.assertIn("\nname: %s\n" % name, skill)                              # 技能名要和目录名一样,工具才认
        self.assertTrue((top / ".claude/skills" / name / "SKILL.md").is_file())  # 仓库自己的链接
        moving = re.search(r"(?s)\n## 从旧版换过来\n.*?(?=\n## )", readme).group()
        for old in (".pair/", ".agents/skills/pair-protocol/", ".claude/skills/pair-protocol"):
            self.assertIn("`%s`" % old, moving)                                  # 教人删的得是旧的,写成新名就删错了
        live = readme.replace(moving, "").split("\n## 许可与署名\n")[0] + agents + skill
        self.assertEqual([x for x in live.splitlines() if "pair-protocol" in x], [])     # 别处不该再有旧名;许可那一节归人类
        for path in re.findall(r"\.agents/[\w./-]+", live):
            self.assertTrue((top / path).exists(), path)
        self.commit({"GEMINI.md": "<!-- pair-protocol:begin -->\n旧版写的\n<!-- pair-protocol:end -->\n"})
        find = re.search(r"git grep .*", readme).group()
        self.assertEqual(subprocess.run(find, shell=True, cwd=str(self.root), env=self.env, stdout=subprocess.PIPE).stdout, b"GEMINI.md\n")

    def test_检查自己出错_退出码不是零_文件照样还原(self):
        """旧代码里 thing 是文件,现在是目录,目录里又有被忽略的东西拿不走:旧代码换不上去。"""
        self.git("checkout", "-q", "main")
        self.commit({"thing": "本来是文件\n", ".gitignore": "*.tmp\n"})
        self.git("checkout", "-q", "-B", "work")
        self.git("rm", "-q", "thing")
        self.commit({"thing/y.txt": "变成目录\n", "app.py": NEW, "tests/t.py": HEAD + "assert app.up(1) == 2\n"})
        self.write({"thing/缓存.tmp": ""})
        before = self.tree()
        code, out = self.gate([WRONG])
        self.assertEqual(code, 1, out)
        self.assertIn("检查没跑完。再跑一遍", out)
        self.assertIn("'thing'", out)                       # 说得出是哪个文件换不上去
        self.assertEqual(self.tree(), before)
        for how in ("echo 别人写的 >> folder/x.txt", "echo 别人写的 > folder/另一个.txt", "mkdir 新的.txt && echo 别人写的 > 新的.txt/x", "chmod 000 app.py",
                    "rm 乙/丙.txt && chmod 555 乙", "echo 占了目录的位置 > 丁"):
            with self.subTest(how):                         # 还原的时候有一个文件不顺:能还原的照样还原,实在不行也不连累别的
                self.doCleanups()
                self.setUp()
                self.git("checkout", "-q", "main")
                self.commit({"folder/x.txt": "本来是目录\n", "甲.txt": "旧\n", "乙/丙.txt": "旧\n"})
                self.git("checkout", "-q", "-B", "work")
                self.git("rm", "-rq", "folder")
                self.commit({"app.py": NEW, "folder": "变成文件\n", "新的.txt": "新增\n", "甲.txt": "新\n", "乙/丙.txt": "新\n", "丁/戊.txt": "新增\n", "己/庚.txt": "新增\n", "tests/t.py": HEAD + "assert app.up(1) == 2\n"})
                os.chmod(str(self.root / "己"), 0o700)
                before = self.tree()
                code, out = self.gate([WRONG], test="[ -d folder ] && %s; %s" % (how, RUN))
                self.assertTrue(os.access(str(self.root / "app.py"), os.R_OK), "权限没还原\n" + out)
                stuck = ["乙/丙.txt"] if "乙" in how else ["丁/戊.txt", "丁"] if "丁" in how else []
                for name in stuck[:1]:                      # 这一个是真还原不了,得说出来
                    self.assertIn("跑完后这个文件变了:%s    ←" % name, out)
                left = lambda tree: {k: v for k, v in tree.items() if self.LATE not in k and k not in stuck}
                self.assertEqual(left(self.tree()), left(before), out)
                if "别人写的" in how:
                    self.assertEqual(code, 1)
                    told = re.findall("有人动过这个文件:(.*?)    ←", out)
                    self.assertEqual([x for x in told if self.LATE in x and (self.root / x).exists()], told)       # 说的地方真有
                    subprocess.run(["grep", "-rq", "别人写的"] + told, cwd=str(self.root), check=True)              # 新写的就在那里

    def test_前一次的内容不会混进后一次(self):
        """两处改坏一样长、在同一秒里换上。.pyc 只认"整秒的时间 + 长度",-E 让 PYTHONDONTWRITEBYTECODE 不起作用。"""
        self.add_up()
        code, out = self.gate([WRONG, SAME_THING, dict(WRONG, why="再来一次")], test=RUN.replace(" tests", " -E tests"))
        self.assertIn("改坏就红:多加了一", out)
        self.assertIn("改坏还绿,测试漏掉了这种错:换个写法", out)
        self.assertIn("改坏就红:再来一次", out)

    def test_按整秒比时间戳的编译_也不会混(self):
        self.commit({".gitignore": "build/\n", "app.py": NEW, "tests/t.py": (
            "import os, sys\nsrc, out = 'app.py', 'build/app.py'\nos.makedirs('build', exist_ok=True)\n"
            "if not os.path.exists(out) or int(os.stat(src).st_mtime) > int(os.stat(out).st_mtime):\n"
            "    open(out, 'w').write(open(src).read())\n"
            "ns = {}\nexec(open(out).read(), ns)\nassert ns['up'](1) == 2\n")})
        os.utime(str(self.root / "app.py"), (1, 1))
        code, out = self.gate([WRONG, SAME_THING, dict(WRONG, why="再来一次")])
        self.assertIn("改坏还绿,测试漏掉了这种错:换个写法", out)
        self.assertIn("改坏就红:再来一次", out)


if __name__ == "__main__":
    done = unittest.TestResult()
    done.failfast = True                                # 有一条不过,就不再开新的
    cases = [case for group in unittest.defaultTestLoader.loadTestsFromModule(sys.modules[__name__]) for case in group]
    cases.reverse()                                     # 慢的几条排在后面,先跑它们,省得最后干等
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(lambda case: done.shouldStop or case.run(done), cases))
    for case, text in done.failures + done.errors:
        print("FAIL: %s\n%s" % (case, text))
    print("跑了 %d 条,共 %d 条:%s" % (done.testsRun, len(cases), "全过" if done.wasSuccessful() else "有不过的"))
    sys.exit(not done.wasSuccessful())
