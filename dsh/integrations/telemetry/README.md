# serial-job-session 可选运行观测接口

适用于 6.1.0 的工具包装器与宿主。扩展只依赖 Python 3.11 标准库，独立安装，不改变方法指纹、控制协议、实例修订、预算和授权。没有定时任务、后台线程、网络访问、模型调用或聊天记录读取。未接入的工具照常执行。由宿主安装本目录下的 `sjs_telemetry.py`，在通过原工作流授权校验后调用。

## 工具边界

```python
from sjs_telemetry import activity

with activity(workspace, state, task_id, "compile", event_id=batch_id) as sample:
    code = run_existing_command()
    sample.update(exit_code=code, result="success" if code == 0 else "failure")
```

`workspace` 是含实例目录和 `.serial-job-session` 的已核实工作区。传入已加载的逻辑状态，采集器不会再次读取实例。缺少授权或暂停时仍由业务入口拒绝开工。退出码描述进程结果，产品验收单独判断。出现工具异常时尽力记录异常类型并原样抛出。观测写入失败只丢失样本。停用时设置 `SJS_TELEMETRY=0`。

## 宿主回执

派工时使用 `binding(state, task_id)` 冻结实例、任务、修订、合同、重试次数和资源代次。该函数可能拒绝无效派工，宿主需在可选采集边界内处理异常。迟到结果不得重新获取新身份。已有带时区的可信运行区间时调用以下接口。

```python
from sjs_telemetry import record

record(workspace, assignment, event_id=turn_key, kind="agent", name="worker",
       started_at=start_iso, finished_at=end_iso, result="success",
       model=model_label, tokens=token_count)
```

- `kind` 取 `tool`、`agent` 或 `resource_wait`。最后一种只记录已派工批次中有明确起止的资源等待。预检时发现冲突不能倒推出过去阻塞了多久。
- 批次 ID、工具名、型号、错误码只用短标签，字符集为英文字母、数字、点、下划线、加减号，最多 96 字符。使用不可逆标识代替会话 ID、路径或命令。不要写日志、参数、密钥、提示词。未提供字段不补造。结果取 `success`、`failure` 或 `unknown`。
- 同一批次重复上报时复用 ID 和起始时间。允许先写开始再写完整回执。接收方按实例、任务、代次、事件 ID 去重，缺结束时间不计入净时长。已经结束的记录不可通过重复发送修改。
- 数据以 `sjs-activity/v1` JSONL 追加到工作区 `.serial-job-session/telemetry/<instance_id>/activity-<UTC 日期>-<PID>.jsonl`。按日和进程分片，建议在项目忽略规则中排除此目录。写入为本地尽力追加，无锁等待、无重试。临时目录或共享网络盘不适合长期存储。
- 需要清理时先调用 `prune(workspace, instance_id, keep_days=90)` 预览。显式传 `dry_run=False` 才删除过期分片。清理可能使旧时间区间变为未知，不影响主账本，默认不会自动清理。

从源码仓库根目录执行 `python -B -m unittest discover -s dsh/integrations/telemetry` 验证异常隔离、字段边界、停用和清理。
