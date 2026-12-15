# W107 review-impl(tester)

结论:**打回(changes,带 --test-gap)**。契约逐行都实现了,spec 的 28 条全绿;问题出在契约没写到的一种情形里,`verify-setup` 会把全量跑两遍。

## 问题:全量改写被跟踪的产物时,`verify-setup` 跑两遍全量

- `.agents/skills/pair-protocol/scripts/pair.py:5994` 先跑一次全量(只为了让门禁取它的结论),结果丢掉;
  `.agents/skills/pair-protocol/scripts/pair.py:6025` 的全量那一段再问一次 `run_tests_detail`。
- 两次之间内容不变时,第二次被 W57 复用,没有代价。但全量命令改写了被跟踪的文件,内容指纹就变了:
  本仓库的 `full_test_cmd` 末尾是 `mutation_check.py`,缓存的指纹对不上时会改写 `tests/conformance/mutation-cache.json`(W103、W105、W106 的完成提交里都有它)。
  这时第二次对不上记录,**整套全量再跑一遍** —— 键为真反倒比键为假多跑一整套(本仓库约 4–8 分钟)。
- 完成交接那边已经处理了:`:3553` 用 `early_full or run_tests_detail(...)`,注释也写明了这个理由。`verify-setup` 没有照做。

**复现**(`--test-gap`,`tests/conformance/test_v1_gate_from_full.py` 新增 `TestFullRewritesTrackedArtifact`):
全量命令外面包一层,每次运行把被跟踪的 `tests/artifact` 加一。键为真时 `verify-setup` 的全量计数是 2,应为 1;
同一场景的完成交接是 1(已通过);键为假的对照组两条都是 1。

**修法建议**:`verify-setup` 与完成交接同一写法 —— 先跑的那次留下 `(绿否, 红用例)`,下面全量那一段直接用它。
注意 `full_executed = report_executed(...)` 读的是报告文件,两次之间报告没被别人动过,照旧读即可。

## 顺带的观察(不阻断,记在这里)

同一个原因也让门禁在这种情形下取不到结论:先跑的全量改写了产物,门禁那一刻的内容指纹对不上全量记录,于是照旧单独跑门禁。
这是契约要求的(指纹要相等),退回是安全的方向。只是本仓库的 cover 项在完成时一般都会改写缓存,那时 W107 省不下门禁那一遍;
feature 项里 tester 在 review-impl 跑过 `--only`、之后代码不再变,缓存不改写,W107 才生效。
W104 排除的是基线记录指纹里的缓存,管不到 W57 的指纹。要不要在 `pair.py` 侧处理,留给第二批或人类决定,本项不要求。

## 检查了什么

- `gate_from_full` 的条件与契约表逐行对照:键、全量报告、只认门禁日志、`PAIR_TEST_CMD` 不看值、`PAIR_FRESH_TESTS=1`、门禁命令等于 `test_cmd`(affected 收窄不认)、
  记录指纹、报告哈希(W58)、`read_report` 的一致性(只有变异存活时退回)。顺序是先比报告哈希、再算指纹,省一次 `git add -A`,结论不变。
- `run_tests` 与 `run_tests_detail` 两处入口都判;红用例列表取自全量报告。
- 完成交接:先跑全量,门禁取结论;W59、W61 用同一次结果。`verify-setup`:先跑全量(见上面的问题)。
- `load_config` 默认 `False`;键为假时两处新代码都不进入,行为逐条不变(对照组用例)。
- 文档:protocol-spec 配置表、command-reference、references/documents.md 的"人类声明、协议不核对"、contributing.md 的 W103/W105/W106 段落,与我在 spec 回合写的笔记一致;improvements 81 标 ✅ 并注明 W104 在进行中。

## 顺带发现的既有问题:W57 指纹偶尔漏掉同一秒内的等长改写(不阻断本项)

写复现用例时,第一版让全量把 `tests/artifact` 从 `0` 改成 `1`(等长)。同一条用例连跑 6 次,4 次红(全量又跑一遍)、2 次绿。
把绿的那次的全量日志打出来:内容已经是 `1`,第二次检查却命中了**改写之前**取的那条记录 —— 内容变了,结果被复用。现在的用例改成每次追加一行(长度变),6/6 稳定红。

推测(未证实):`content_fingerprint` 用 `shutil.copyfile`(`pair.py:869`)复制真实索引当种子,临时索引的修改时间变成"现在",
git 的 racy 判定(条目修改时间不早于索引文件时间时重新读内容)随之失效;文件若在上一次写索引的同一秒内被改成等长内容、而指纹在下一秒才算,`add -A` 只比 stat,就当成没变。
试了把它换成保留时间戳的 `shutil.copy2`,但那一批 12 次现状也没复现,无从比较。时机相关、本项之前就有,不在 W107 里处理,另提给人类。
