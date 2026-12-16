# W109 review-test —— `run.py` 按给定路径选测试,依赖规则逐条核对

**裁决:通过(approve)。** 23 条用例覆盖契约表每一行:`--paths` 与 `--changed` 共用 `modules_for`、命中全量跑全量、选不出时写空报告退 0、规则核对由用例守住、不给 `--paths` 时不变。
契约 3 个变异点与我手写的 3 个在隔离副本里亲手施加,只跑 `test_v1_run_paths`,都有红。

## 查过的地方

- **契约逐行**:`run.py` 的改动只在 `--paths` 分支、`CHANGED_RULES` 与新增的 `IMPORTED_BY`/`EXAMPLE_READERS`;`--changed` 的取路径方式与模糊匹配没动(`test_模块名仍按模糊匹配` 钉住)。
- **与 `pair.py` 的接口**(W111 要依赖的):选不出模块时写的空报告(`tests="0"`)交给 `read_report`,退出码 0 时读成"无红"(`([], None)`),退出码 1 时报"对不上"、只看退出码 —— 收窄后空选择不会被误读成红,也不会冒充旧报告。
- **实测选择**:`--paths AGENTS.md` 无规则 → 全量 1537 条;`--paths examples/…` → 读样板的 5 个模块 108 条;`--paths tests/conformance/test_v1_memory.py` → 连同传递导入者共 7 个模块。
- **规则核对的口径**:静态扫描每个测试模块的路径拼接与 import,表漏一条、多一条都由用例变红;运行时拼的路径(`test_docs_consistency` 循环里读样板契约)扫不到,tester 按 grep 手工补进 `EXAMPLE_READERS` 并在笔记里写明。
  没有规则的路径(`AGENTS.md`、`.gitignore`、`.pair/config.json` 等)一律全量,方向安全。
- **变异点**(`.pair/scratch/` 隔离副本,逐个施加,基线 23 绿):
  - 契约:命中全量只跑选中的 4 红;选不出时不写报告 2 红;`examples/` 改回空集 3 红;
  - 手写:导入者只取直接一层(不取传递闭包)1 红;规则选中的模块不存在不退全量 1 红;`docs/contributing.md` 的专门规则排到通用文档规则之后(被遮住)1 红。
  副本用完已删。

## 没覆盖到的

- `--paths` 是贪婪的 `nargs="+"`,写在它后面的模块名会被当成路径(→ 全量),不报用法错误。协议只把路径交给它,不受影响(tester 已记)。
- `--paths` 按整名、`--changed` 按模糊匹配,两条入口对同一规则结果的解读不同;契约要求 `--changed` 不改,保持现状。
- 扫描看不见运行时拼出来的路径,新的此类读取要靠人手补表;漏判由完成时的全量兜底。
- 本仓库的 `affected_test_cmd` 要等 W111 完成后由人类亲手配,本项落地后门禁行为不变。`docs/contributing.md` 的 `--paths` 段落随 W111 的 impl 写。
