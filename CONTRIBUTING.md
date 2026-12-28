# Contributing

修改协议时同时修改实现、按需参考文档和对应行为测试。Python 3.11+，仅标准库。

```bash
python -m unittest discover -s scripts -p "test*.py"
python -m unittest discover -s Test/serial-job-session -p "test*.py"
python scripts/check_skill_integrity.py --update --maintenance-ack MODIFY_SKILL
python scripts/check_skill_integrity.py
```

方法文件修改后，先用 `python -m unittest discover -s scripts -p "test_sjs_v5.py"` 跑允许旧基线的定向测试；审阅 diff 后再重建基线，最后跑全量。`--update` 是维护动作，不是验收检查本身。

完整性更新仅限明确维护本 skill 的工作，不能作为运行时绕过检查的方法。验证已安装技能还可使用宿主的技能 frontmatter 验证器。

测试关注可观察行为：提交前验证、幂等和版本冲突、写入中断、分片重放、自主执行与必确认事项、v5 迁移、真实必验项、独立 reviewer、嵌套资源边界、可选模块隔离和上下文读取成本。远程服务使用模拟传输；不在 CI 创建真实飞书资源。

不要提交业务实例、私人路径、宿主历史或凭据。新方法先判断能否用实例参数表达；仅方法确有差异时使用局部 override。保持文档单一来源，避免为每个任务或角色复制说明。

保留真实失败证据，不用调整样本让门禁变绿。回放与完整性验证必须能发现故意加入的反例。许可证和作者归属保持不变。

## DSH 插件维护

本仓同时是 npm 包 `dsh-serial-job-session`。插件侧改动（Host/Client 半、locale、面板文案、冒烟脚本）落在 `dsh/`，不要因此修改完整性基线内的 skill 文件。发版前的必跑项：

```bash
node --check dsh/index.js && node --check dsh/client.js
node --test dsh/plugin.test.mjs
node dsh/check-pack.mjs
node dsh/smoke-stdin.mjs
python scripts/check_skill_integrity.py
```

## 发布 SOP

1. **准备版本。** 核对当前分支和 `origin`，同步根目录 `package.json` 的 `version` 与 `VERSION`，更新 `CHANGELOG.md` 的发布日期和升级说明。方法文件改动按上文重建完整性基线。纯 `dsh/` 发版保留方法指纹，并在升号后更新含 `VERSION` 的完整性清单。
2. **验证。** 运行上面的 Python 单元测试、回放测试和 DSH 发布检查，再跑 `git diff --check`。确认远端标签与 npm 同版本的状态。若是补发，先核对已有产物对应的版本与提交，从缺失步骤继续。
3. **推送 Git。** 在发布提交上创建带注释的 `v<版本>` 标签，用 `git push --atomic origin main refs/tags/v<版本>` 一起推送分支和标签，再核对远端引用。命令中的 `<版本>` 替换为实际版本号。
4. **发布 npm。** 从该标签对应的干净工作树执行 `npm whoami` 和 `npm publish --access public`。公开 registry 的 `npm view dsh-serial-job-session@<版本> version gitHead --prefer-online` 应返回新版及其提交，`npm dist-tag ls dsh-serial-job-session` 应显示预期的 `latest`。收到 `202 Accepted` 后按间隔复查，发布成功以 registry 可查询为准。
5. **发布 GitHub Release。** 使用已推送的标签和 `CHANGELOG.md` 的对应条目创建正式 Release。GitHub CLI 或 REST API 均可使用已有的 GitHub 凭据。发布后确认公开 Release 的标签、发布状态和链接。

从仓库根目录查阅本机忽略文件 `dsh/RELEASING.local.md`，其中记录凭据入口和当前机器的 API 操作。新机器可在同一位置记录自己的认证方式。凭据本体保存在仓库外，通过进程环境变量或 HTTP 请求头使用。
