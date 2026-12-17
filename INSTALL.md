# 安装与版本固定

将仓库放进宿主支持的 skill 目录，或由项目规则显式引用本仓的 SKILL.md。Python 3.11+，不需要 pip 依赖。不要把实例建在 skill 目录内部，也不要复制整个框架到每个实例。

本 skill 保留 `disable-model-invocation: true`，需要宿主显式调用 `$serial-job-session` 或将 `route_key：意图` 转发到它。不为所有普通任务自动加载工作流。不同宿主应使用其支持的技能入口，不新增未经请求的全局规则。

## v6 安装和恢复

将 v6 与需继续运行的 v5 安装分开保存。保持 Python 3.11+。运行 `python scripts/check_skill_integrity.py`。新建实例时使用[示例](examples/autonomous.json)，先执行 `init --dry-run`，使用真实授权。不要把技能或实例路径当作写入授权。

同一主版本内，仅版本号变化无需重绑。有效方法变化会阻止常规写入。审阅并获得用户授权后，单独提交 `rebind_template`，带当前 `template`、`reason` 和真实批准来源。旧版 v5 只能读取或显式迁移，不能通过重绑升级。

## 从 v5 离线迁移

先停止旧实例的写入与飞书同步。在 v6 根目录执行，以下路径为示例。源目录和目标目录必须不同，目标必须不存在且位于技能目录外。

```bash
python scripts/sjs.py migrate --instance ../project/old --target ../project/new --dry-run
python scripts/sjs.py migrate --instance ../project/old --target ../project/new --input approval.json
python scripts/sjs.py check --instance ../project/new
python scripts/sjs.py context --instance ../project/new
```

1. 预览不写文件。核对目标路径、原策略和任务例外、权限、必确认清单、扩展与汇报。旧版人工或条件策略默认提出 start、nest、apply_direction、accept 需批准。不能自动解释的旧规则由用户在这一次确认时决定。已启用模块保留配置，默认切换为关键节点汇报。
2. 可用 `--input options.json` 覆盖 route_key、reporting、confirm、must_confirm。权限路径和工具沿用原值。确认前先用相同选项预览。批准文件保留这些选项，另加 `preview_id` 和 `approval`。下方字段须替换为真实值。预览过期必须重新核对。
3. 提交时重放原日志，在单独副本追加迁移记录，保留原实例 ID 和任务 ID，注册新口令（默认原口令加 -v6）。历史决策不重算。原安装、原实例和原口令保留。外部证据引用仍依赖原工作区。核实原件可读后再推进。
4. 迁移不探活、不补发。恢复飞书同步前先核对待处理回执和未知结果，禁止两个版本同时写同一目标。回退时停用新实例，保留日志对账，切回原安装和旧口令。新版本后续操作不会自动合并到旧实例。

```json
{"preview_id":"预览返回值","approval":{"by":"实际批准人","source":"可核对的用户指令"}}
```

DSH 使用同一 `sjs` 工具，传入 `command=migrate`、`instance`、`target` 和 `dryRun=true` 预览。确认后用 input 提交。v3/v4 不支持迁移。
