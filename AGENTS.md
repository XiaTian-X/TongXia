# 同夏仓库怎么开发

产物只有两样,都在 `.agents/skills/tongxia/`:一页说明 `SKILL.md`,一条命令 `scripts/gate.py`。

**方向是协同,不只是结对编程**(人类 2026-12-25 定)。几方都可以找毛病:拆的会话、工具自带的评审、别家的工具、人。拆的核实,做的改,一条命令判,剩下的人定。
每个发现都落到三处之一:一条测试、一处改坏、列给人看。加帮手不加机制,派活和看进度交给各家工具,上限不变。

**改动照它自己的流程走**:一个会话做,另一个全新的会话拆,修一轮。先读 `SKILL.md`。

```bash
python3 tests/test_gate.py     # 全套测试,只用标准库,约十秒
python3 .agents/skills/tongxia/scripts/gate.py --base main --test "python3 tests/test_gate.py" --breaks breaks.json
```

**上限,超了先删再加:** 一个命令;脚本 230 行;说明一页 6 KB;测试 60 条、一分钟;状态文件和配置文件 0 个。
想加东西,先看 `docs/lessons.md`:旧版就是一样一样加重的。

- 许可与权利文件(`LICENSE.md`、`PROJECT-RIGHTS.md`、`THIRD-PARTY.md`、`AI-USAGE.md`)归人类,agent 不改。
- 推送由人类开口,agent 不自行推送。远端先有了提交时只做 `git pull --ff-only`,拉不下来就停下告诉人类,不要变基。
- 密钥和凭据不进仓库。
- 试“被杀”只用 TERM、HUP、INT、KILL。QUIT、SEGV、ABRT 会让 macOS 弹出“Python 意外退出”,打扰人。

## 规夏 GuīXià 规范

以下约定仅适用于同夏主仓库，按任务取用，跟随规夏 `1.x` 正式版。

- 编写、修改或审查根目录 `README.md`，以及改动会影响首页内容的配置、模板或生成逻辑时，读取 `docs/project-readme.md`。先核实各区域的生成来源和最终写入方。
- 编写、修改或审查项目展示名、品牌图替代文本、GitHub About 或跨仓项目名称时，读取 `docs/project-naming.md`。核对名称或跨仓关系时，另取同一提交的 `registry/projects.toml`（独立于 `files`），以 `projects.tongxia` 和 `https://github.com/XiaTian-X/TongXia` 核实身份。登记缺失、待定或身份不符时，相关项记「待确认」。
- 编写、修改或审查个人公开署名时，读取 `docs/personal-attribution.md`。逐字引文、历史记录和固定许可原文按来源保留。
- 按实际影响合并触发。完整审查首页时覆盖其中的名称和署名。仅查启动命令、处理无关任务或用已确认输入离线重建时跳过。

触发时每项任务只读一次 `https://raw.githubusercontent.com/XiaTian-X/GuiXia/main/latest/manifest.json`。清单必须是仅含 `version`、`released_at`、`source_commit`、`files` 的 JSON 对象，各层键名唯一。版本为主版本 1 的三段十进制正式号，各段无前导零。发布日期是有效的 `YYYY-MM-DD`，不晚于北京时间当天。源提交是 40 位小写十六进制。

从 `https://raw.githubusercontent.com/XiaTian-X/GuiXia/{source_commit}/{path}` 按原路径只取所需规范，先用 `files` 对应路径的 64 位小写十六进制 SHA-256 校验原始字节，再读取正文。任务中补读时复用同一清单和提交，报告实际版本、完整源提交及校验结果。清单无效、版本越界、缺项、摘要不符或来源无法核实时，相关项记「待确认」，暂停相关写入，不改读开发稿或旧缓存。跨主版本时提示评估迁移。
