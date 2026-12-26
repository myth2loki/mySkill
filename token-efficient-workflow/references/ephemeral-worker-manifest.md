# Ephemeral Worker 清单

清单用于启动一个不进入会话列表的临时 worker thread。只写完成子任务所需的上下文，不复制主会话历史、完整日志或无关源码。

平台 skill 明确要求 `spawn_agent` worker 时，不要用本清单或 `worker_thread.py` 替代；改用 `~/.codex/subagent-tasks/<basename>.json` 的文件式 `spawn_agent` 交接。

## 示例

```json
{
  "version": 1,
  "goal": "分析 iOS 真机验证失败日志并定位首个可执行修复项",
  "cwd": "/Users/qitmac001356/Documents/dev/aiProjects/siduMap",
  "mode": "read-only",
  "context": [
    "目标页面为周边游气泡选中态",
    "当前失败场景是点击后副标题底部被裁切"
  ],
  "files": [
    "/tmp/ios-verify.log",
    "qa-verify/aroundcity-selected/ios-selected.png"
  ],
  "acceptance": [
    "指出首个根因和对应源码位置",
    "区分已确认事实与未验证推测"
  ],
  "stop_conditions": [
    "缺少日志或源码证据时返回 blocked，不得猜测"
  ]
}
```

## 字段约束

- `version`：固定为 `1`。
- `goal`：一个有边界、可验收的子任务目标。
- `cwd`：已存在的工作目录绝对路径。
- `mode`：`read-only` 或 `workspace-write`。
- `context`：字符串数组，只写完成子任务所需的背景事实。
- `files`：字符串数组，写相关文件、日志或证据路径。
- `acceptance`：非空字符串数组，明确完成标准。
- `stop_conditions`：非空字符串数组，明确何时停止或返回 blocked。

## 使用原则

- 不要求子任务等到大阶段结束；只要范围明确就可以 offload。
- 只读 worker 可以并行，写入 worker 对同一工作区串行。
- 不把用户后续还要继续讨论的交互任务交给 ephemeral thread。
- 不把完整聊天历史写进 `context`。
- 长日志只写路径和定位范围，由 worker 自己读取和提取。
- worker 不得继续创建 thread、调用 subagent 或再次委派。
- ephemeral thread 不会进入会话列表，也不能事后恢复；关键结果必须由脚本落盘。

## 设备验收清单

- 设备验收通常需要写截图、日志或报告，使用 `mode: "workspace-write"`。
- `context` 写入平台硬门禁、允许的设备/入口、禁止端口或禁止替换 App 等边界；worker 不继承主会话历史，不能只写 skill 名称让它猜规则。
- `acceptance` 要求 worker 写正式验证报告，并在结果 JSON 的 `artifacts` 中返回报告和截图路径。
- `stop_conditions` 写明环境阻塞、设备不匹配、端口不合法、WDA/包名门禁失败时立即停止并返回 `blocked`。
- manifest 是临时传输文件，worker 完成或终止后删除；正式证据和报告保留在仓库或验证目录。
