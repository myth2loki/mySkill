# 完成门禁：工具判什么，人判什么

> **能被机器判的都交给 `qrn fabric-doctor`**（检查项全表见 [doctor-reference.md](doctor-reference.md)）。
> 本文件只列工具判不了、必须由人或 agent 负责的部分。

## 一、交付前必须跑

```bash
qrn fabric-doctor --report --cwd <项目>
```

到 **L3** 才算接入完成。`.fabric/delivery-report.md` 就是交付物。

## 二、工具判不了的部分（必须显式交代）

### 1. 双端目视对比

agent 环境只能做静态验证。以下必须在 Paper + Fabric 双端由人看：

- 字体 `fontFamily` / `fontWeight` 的实际上屏字重
- `requireNativeComponent` 自定义原生组件是否真的渲染
- 动画 / 手势的帧率与跟手表现
- 页面级业务逻辑回归

**列出要看的具体页面**，不要写"应该没问题"。
更不要为了消掉扫描告警去改 `fontWeight` 等样式 —— 那有 Paper 回归风险，违反 P0。

### 2. native 交接清单

`qrn fabric-doctor --emit-handoff` 生成骨架，但**每项「需 native 确认什么」要你补**：

- **类型**：自定义原生组件 / 自定义 NativeModule / 字体字重 / 其他 native 渲染依赖
- **标识 + JS 调用点**：组件或模块名 + `文件:行号`（doctor 已填）
- **需 native 确认什么**：如"是否在 Fabric interop 名单内"、"Fabric 下字重是否需 native 侧归一化"
- **JS 侧现状**：未绕行 / 按现状保留 / 风险等级

没有这类项时清单里要明确写"无 native 交接项"，不要留空让接手人猜。
JS 侧不替 native 下结论，也不做绕行。

### 3. 裁决的质量

doctor 只能校验裁决**存在**且**格式完备**（有 reason、误报有 evidence、风险接受有 approvedBy）。
它无法判断 evidence 说得对不对。

- 把真问题标成 `false-positive` 能骗过门禁，但 evidence 是要被复核的。
- 建议：`false-positive` 数量占比异常高的项目，抽样复核几条。

### 4. 预存问题的归属

项目原本就有的检查失败（如 tsconfig 缺 type def）与本次改动无关时，**如实标明是预存问题**，
不要揽到升级头上，也不要顺手修掉扩大改动面。

### 5. 工具行为问题

doctor 的 FD009 / FD010 会提示可疑改动，但"这是不是工具的锅"要你判断：

- `qrn upgrade-to-fabric` 产生的 diff 必须与 Fabric 升级目标相关。
- 工具改了不该改的文件 → **先还原业务项目里的错误 diff**，再修 qrn-cli 或在总结中标明这是工具问题。
- 重复执行同一命令不应持续产生新 diff；不幂等就记为工具问题。
- 同一类工具问题第三次出现，别再逐个绕过 —— 定位到具体 codemod / 规则，改上游。

## 三、交付结论格式

`--report` 生成的 markdown 已经覆盖大部分。回复用户时至少要有：

```text
接入完成度：L0/L1/L2/L3（来自 fabric-doctor，不要自己判定）
agent 手改：文件列表与原因（含 Paper 兼容说明）
native 交接：清单路径 + 项数；或"无 native 交接项"
需人工双端看：具体页面列表
预存问题：与本次升级无关的既有失败（如有）
工具问题：qrn-cli 需要修的点（如有）
```

**不要自己另写一份「我认为已完成」的结论。** 完成度以 doctor 的输出为准。
