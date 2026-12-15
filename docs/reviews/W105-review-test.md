# W105 review-test —— run.py 的 JUnit 报告写出跳过

**裁决:通过(approve)。** 17 条用例覆盖契约表每一行,含端到端"一条用例变成跳过、完成被 W61 拦下且只点名它"与对照组;契约变异点与我另设的 4 个变体在隔离副本里亲手施加,3 个有红、2 个存活(见"没覆盖到的",都不影响契约判定)。

## 查过的地方

- **契约逐行**:跳过的用例带 `<skipped/>`、失败照旧 `<failure/>`、其余空;`pair.py` 不改,`junit_executed` 读出的跑过集合不含跳过的,`read_report` 与退出码一致不降级;端到端 W61 拒绝。
- **分片改由 `run.py --shard` 跑**:同一个 `TextTestRunner(verbosity=0)`,输出与 `-q` 逐字一样(用例在"有红有跳过"时逐字比对),退出码同口径;`sys.path` 与 `-m unittest` 一致(cwd 与脚本目录都是 `tests/conformance`);`failed_ids` 照旧从输出解析。W103 的第一段仍直接用 `unittest -q -f`,不受影响。
- **类与模块级跳过**:`setUpClass`/`setUpModule` 的占位展开成它管着的用例,前缀带点不误伤同前缀的类。五种跳过来源、`-j1` 与 `-j4` 各一遍。
- **与 W103 的 failfast 共存**:被停掉的分片没写清单,读时跳过,不崩(tester 加慢模块后才造得出这条)。
- **变异点**(`.pair/scratch/` 隔离副本,逐个施加,只跑 `test_v1_run_skipped.py`;基线 17 绿):
  跳过按通过写(契约)→ 11 红;占位不展开 → 11 红;只收第一个分片的清单 → 6 红;
  跳过优先于红 → **0 红**;`testsuite` 的 `skipped` 计数把红也算进去 → **0 红**。副本用完已删。

## 没覆盖到的

- **"红优先"没有用例**:一条用例在一个 subTest 里跳过、另一个 subTest 里失败时,实现写 `<failure/>`(正确),但改成跳过优先没有用例红。
  后果若真发生:报告无红而退出码非零,`read_report` 判对不上、降级只看退出码并警告,W59 的"新增的红"这一次拦不住(`new_full_failures` 对未知不拦)。实现本身是对的,缺的是守护;建议 tester 在后续项顺手补一条。
- `testsuite` 的 `skipped` 计数无人读(`pair.py` 只读 `testcase`),错了不影响判定,没有用例。
- `expectedFailure`/`unexpectedSuccess` 不当跳过,本仓库不用,没有用例(tester 已记)。
