# 升级约束

> 升级过程中不可违背的规矩。违背任何一条都要停下报告用户，不要自作主张绕过。

## P0 · Paper 向后兼容（最高优先级，一票否决）

**规则**：Fabric 迁移的任何改动，必须保证 Paper（旧架构）下行为等价或更好。
不允许引入只在 Fabric 工作、Paper 下退化或失败的代码。

**为什么**：大量业务项目仍有 Paper 包在生产运行（灰度、回滚通道）。
任何"只为 Fabric 写"的修复都是定时炸弹——一旦 Fabric 出问题要回滚 Paper，这段改动就变成 Paper 端的新 bug。
Fabric 迁移的本质是「暴露反模式 + 修反模式」，而非「为新架构写专属代码」。

### Paper 兼容 4 问（每个要动代码的修复，改前必须回答）
1. Paper 下原行为是什么？
2. 修改后 Paper 下变成什么？
3. 视觉 / 性能 / 副作用 / 错误处理，这 4 个维度各有什么差异？
4. 是否引入了只在 `isFabric=true` 下生效的分支？若是，Paper 下走哪条路径？

**未通过这 4 问不得改。** 任何含 `if (isFabric)` 之类分支的改动，视为高风险，需向用户明确说明并双倍评审。

### 合规 vs 违规示例
- ✅ 合规：`ref.measure` 在 Paper 与 Fabric 上都正确返回布局，Paper 下行为不变。
- ✅ 合规：某 patch 仅在 Fabric 下移除 `create.opacity`，Paper 下 patch 不生效、行为零变化。
- ❌ 违规：在 Fabric 下用 RAF 推迟 setState 解决问题，但 Paper 下不需要 → 引入分支、Paper 性能可能受损。
- ❌ 违规：删掉某 key 但没确认子组件有 props 响应式 state 派生 → Paper 下也会 stale state（比原 bug 更隐蔽）。

## ROI 分级（决定"在哪一层修"，先高 ROI 后低）

**优先级 = 投入产出比 × 受影响项目数。T1 > T2 > T3。**
3 个公共组件影响数十个调用方，永远优先于修 34 个独立文件。

| 层级 | 含义 | 谁改 | ROI | 典型 |
|------|------|------|-----|------|
| **T1** 框架兼容 | 通用问题，qrn-js 一次修复，所有业务免改 | qrn-js（升 `qunar-react-native` 版本） | 1:80 | ViewPropTypes / UIManager / findNodeHandle 兜底、NativeModules turbo-first Proxy、OnLayoutSafePatch、FontFamilyFabricPatch、LayoutAnimationFabricPatch |
| **T2** codemod | 通用、需改业务代码但可自动化 | qrn-cli codemod | 1:N | fix-viewproptypes-import、fix-unstable-keys、remove-unused-uimanager、wrap-image-absolute |
| **T3** 手改 | 项目特有、无法通用化 | 业务项目（手改，需确认） | 1:1 | 半成品组件迁移、项目特定逻辑 |

**决策顺序**：拿到一个问题，先问"升一个 qunar-react-native 版本能不能托底？"（T1）→ 不能再问"有没有现成 codemod？"（T2）→ 都没有才手改（T3）。

**T1 托底的前提是 import 源指向 qrn-js**：升 `qunar-react-native` 只能修由它（或被 metro/babel 别名到它的 `react-native`）导出的 API。
若失效 API 直接从 `'react-native'` 导入——典型是 RN 0.77 已删除的 `ViewPropTypes`（`import { ViewPropTypes } from 'react-native'` 在 0.77 返回 `undefined`，`...ViewPropTypes` 变成空 spread、propType 校验静默失效）——升 qrn-js 版本救不了它，必须落到 T2 codemod（`viewproptypes` fix 迁到 `deprecated-react-native-prop-types`）或 T3。**定级前务必看那一行 import 到底来自哪个包**，别只看 API 名字就归 T1。

## T1 版本基线

**不要在文档里写版本号。** 基线的唯一来源是 qrn-cli 的
`src/lib/upgrade-to-fabric/dependency-upgrader.js` 里的 `FABRIC_FORCE_MAPPING`，
`qrn fabric-doctor` 的 FD003 从那里读并给出判定。

跑一次就知道当前基线是什么：

```bash
qrn fabric-doctor --cwd <项目>   # 看 FD003 的 evidence
```

判据是**达标**而非字面相等：项目版本高于基线会 pass（不要往回降级），
仓库 URL 的 `host:org/repo` 与 `host/org/repo` 两种写法视为同一仓库。

个别项目确实不能升到基线时，用 `.fabric/baseline.json` 声明豁免，必须写 `reason`
（格式见 doctor-reference.md）。

## 操作边界

- **agent 是升级 owner**：qrn-cli 是工具，不是能力边界。工具能改的用工具；工具不能改的，agent 读代码后补上。
- **只负责当前项目**：本 skill 不做多项目队列、批量调度、owner 分发、整体进度统计；用户给哪个项目，就闭环哪个项目。
- **常规项目内改动可自主执行**：当用户明确要求升级/修复目标项目时，package 版本、配置、codemod 命中项、
  小范围业务代码修复可由 agent 自主完成。
- **lock 文件禁止手改**：`qrn.lock` / `qrn-72.lock` / `qrn-77.lock` 是安装工具生成物。
  agent 只能修改 `package.json` / 配置后执行 `qrn install` 让工具刷新 lock；不得用 patch/Edit/sed 直接编辑 lock 内容。
- **vendored 安装产物不改**：`qrn install` 会把 `extension/`、`qextension/` 等框架扩展组件从
  qunar-react-native 复制进项目根（通常已 gitignore）。这些是安装产物，不是业务源码。
  codemod 现在已在 `IGNORE_DIRS` 里排除它们，且项目有 `src/` 时扫描根就是 `src/` ——
  正常项目不会再命中它们。若仍看到命中这些目录，说明项目**没有 `src/` 目录**导致扫描根
  fallback 到项目根，那是要报给 qrn-cli 维护者的工具问题，不要在业务项目里绕过。
- **codemod 先 `--dry-run`**：先确认命中范围合理，再落盘。
- **高风险改动停下说明**：`node_modules` / jspatch 补丁、大范围重构、Paper 兼容影响不明的改动。
- **interop 名单是 native 侧的事**：requireNativeComponent / 自定义原生组件在 Fabric 下能否工作，取决于 native 团队维护的 interop 名单，JS 侧修不了。这里只做风险提示和调用点列举，不在 JS 层绕行，也不扩展额外处理流程。
