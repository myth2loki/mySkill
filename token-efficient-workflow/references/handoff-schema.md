# 交接文件规范

默认路径：

```text
~/.codex/token-efficient-workflow/handoffs/<old-thread-id>.json
```

文件用于把任务状态从旧 thread 明确交接给新 thread，不是完整聊天摘要。建议小于 16 KiB，通常控制在 `1～2k token`。

## 必填字段

```json
{
  "version": 1,
  "continue": true,
  "phase": "verification",
  "goal": "完成周边游页面真机验收并修复失败项",
  "cwd": "/absolute/path/to/repo",
  "next_action": "读取验证清单并执行尚未通过的场景",
  "confirmed_facts": [],
  "changed_files": [],
  "evidence": [],
  "passed": [],
  "failed": [],
  "unverified": [],
  "stop_conditions": []
}
```

字段约束：

- `version`：固定为 `1`。
- `continue`：必须是布尔值 `true` 才允许自动轮换。
- `phase`：简短的阶段名称，使用小写英文和连字符，例如 `implementation`、`verification`。
- `goal`：本次继续完成的目标。
- `cwd`：绝对路径，且目录必须存在。
- `next_action`：新会话首先执行的动作。
- `confirmed_facts`、`changed_files`、`evidence`、`passed`、`failed`、`unverified`、`stop_conditions`：字符串数组。

## 写入原则

- 事实写入 `confirmed_facts`，推测不要伪装成事实。
- 源码写仓库相对路径，证据写本地绝对路径或仓库相对路径。
- 只写当前任务相关的文件，不复制整个变更列表。
- 未验证内容必须放在 `unverified`，不能省略。
- 长日志只写路径、时间范围和关键行号，不整段内嵌。
- 自动轮换完成后，把交接文件继续保留作为审计记录。
