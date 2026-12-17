# W112 review-test —— 场景快照不再偶发复制失败

**裁决:通过(approve)。** 根因有实证:git 2.54 每个 commit 后起脱离的 `maintenance run --auto --detach`,按 `.git/objects/17` 的抽样估计决定打包,`repack -d` 删掉扇出目录,正与 harness 的 `copytree` 赛跑 ——
与两次现场(及 dev 第六十四轮第一次开工前校验:`objects/2b`、`13`、`22` 三个目录同时消失)的报错一致。6 条新用例修前全红、修后全绿,复现不靠并行。
我在隔离副本里另施加 4 个变异(只跑 `test_v1_snapshot_copy_fail` 与 `test_v1_scene_snapshot`,基线 28 绿):2 红、2 存活,存活的记为遗留。

## 查过的地方

- **契约逐行**:根因在 harness 里消除(`init_repo` 两条路与 `BareRepo` 设 `maintenance.auto=false`、`gc.auto=0`;模板复制带着 `.git/config`,继承同一设置);确定复现(复制途中对源仓库真跑 `repack -a -d`;造两个 `17` 开头的对象再提交);
  存快照先写 `.part`、失败删掉不存、用例照常往下跑;命中先复制到 `.in`、成了才换,失败时本用例仓库原样不动、退回重放,结果与不开快照相同;开关、键、命中规则不动。
- **验收活动**:开快照连跑 3 遍全量无复制失败、每遍与关快照逐条一致(tester 实测 1579 条 0 处不一致);本项完成交接开着快照跑,再验一次。
- **变异点**(`.pair/scratch/` 隔离副本,逐个施加):
  - 存不下时不返回、照样改名 → 2 红;命中复制前先动了本用例仓库 → 2 红;
  - **存活**:`_copy_dir` 只接 `shutil.Error`、不接其余 `OSError` —— 用例注入的失败都在逐文件复制里,`copytree` 把它们包成 `shutil.Error`;不经包装的只有顶层(源目录本身没了、目标建不出来),少见,漏了是假红、不是放行;
    `BareRepo` 不关维护 —— 远端仓库从不被复制,近似等价。
  tester 报的两个等价变异(不经 `.part`、命中失败不丢快照)理由成立。副本用完已删,系统临时目录里没有残留的 `pair-snap-*`/`pair-conf-*`。

## 没覆盖到的

- 上面两个存活变异,记为遗留。
- harness 之外自己建仓库的用例(如 `test_v1_baseline_reuse` 的假仓库)与 `mutation_check` 的隔离副本没关自动维护;它们不做快照复制,隔离副本复制的是本仓库,赛跑的窗口在 dev/tester 自己提交之后的几秒,未见实例。
- `harness.py` 不在 `mutation_check` 的变异范围里,本项的变异只能手施加,没有登记。
- `docs/contributing.md` 的快照段落要补一句"测试仓库关掉自动维护、复制失败退回原路",由 dev 在本项完成后补。
