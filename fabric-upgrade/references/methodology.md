# 方法论：定位与修复 Fabric 兼容问题

> 怎么面对一个 Fabric 升级里的问题。核心是**从证据出发**，不是从记忆里的"模式"出发。

## 第一原则：先证据，后假设

Fabric 渲染类问题（白屏 / 掉 prop / 闪烁 / 布局错位 / 卡顿）**必须先加日志或复现收证据，再形成假设**。

**最常见的失败方式**：看到症状"像"某个已知问题，直接套那个问题的修复模板——结果场景其实不同，改了没用还引入新 bug。
真实教训：曾把「onLayout 首帧脏值」的旧经验套到一个浮层不展示的 bug 上，没先确认命中哪个组件变体、
没确认布局值到底变没变，改了 4 个文件全部无效、被迫 revert。

**不要**：基于"看起来像 X"做修复。
**要**：先确认现场——实际命中哪个代码分支、哪个值在变、变的时机——再形成针对这次的假设。
可配合 `superpowers:systematic-debugging` 走结构化排查。

## 一个问题的处理链路

1. **定位现场**：从工具报告或复现出发，确认问题实际发生在哪个文件 / 组件 / 分支。
   多变体组件（按 AB / 平台路由到不同实现）先确认命中哪个。
2. **收证据**：加日志记录关键值和时机（布局尺寸何时变、state 何时更新、动画何时开始/结束、
   getDerivedStateFromProps 是否被调、setState callback 是否执行）。按时间轴对比，别猜。
3. **形成假设**：基于证据，说清"因为 A 在 Fabric 下 B，所以 C"。
4. **定级**（见 constraints.md 的 ROI）：这问题是 T1（框架能托底）/ T2（有 codemod）/ T3（手改）？
5. **过 Paper 兼容 4 问**（见 constraints.md）：改动在 Paper 下会怎样？不过关就停。
6. **改 + 双端验证**：Paper 与 Fabric 都跑，确认修好且没弄坏 Paper。

## 判"该在哪一层修"的直觉

- qrn-cli 是第一选择，但不是升级边界。工具只负责能模式化的部分；工具扫到风险但不能修，或完全没覆盖的场景，
  agent 要继续读代码、形成补丁。
- 这个问题**别的项目也会有**吗？会 → 优先想 T1（qrn-js 升版本托底）或 T2（codemod），别在单项目手改。
- qrn-js 的某个版本**是不是已经带了对应 patch**？先查 `qunar-react-native` 的 changelog / 版本说明，
  很多 Fabric 兼容问题升个版本就没了（OnLayoutSafePatch、FontFamilyFabricPatch、LayoutAnimationFabricPatch 等都是这么托底的）。
- 只有确认"这是本项目独有、无法通用化"，才走 T3 手改。

## 几类高频问题的处理方向（仅方向，不是可套的结论）

> 具体某项目有没有、命中在哪，一律以 `qrn upgrade-to-fabric --scan-only` 的实时扫描为准。
> 下面只给"遇到这类时往哪想"，不给现成补丁——每次都要按上面的链路重新收证据。

- **requireNativeComponent / 自定义原生组件**：Fabric 下能否工作取决于 native 团队的 **interop 名单**。
  JS 侧修不了；当前 skill 只列出组件名和 JS 调用点作为风险提示，别在 JS 层绕。
- **ViewPropTypes / UIManager / findNodeHandle / NativeModules 旧写法**：大概率 T1（qrn-js 框架层已有兜底），
  优先升版本；剩余零散的用 T2 codemod（`qrn fabric-fix`）。**但先看 import 源**：若 API 直接从 `'react-native'`
  导入（如 `ViewPropTypes`，RN 0.77 已删除），升 qrn-js 版本救不了，只能 codemod / 手改（见 constraints.md 的 import 源判定）。
- **布局属性动画（height/width/top/left）卡顿**：这类属性上不了 native driver，JS driver 每帧重布局。
  方向是评估能否改 `transform` / `opacity`（可上 native driver）。属于需具体分析的 T3 倾向。
- **字体 fontFamily/fontWeight 在 iOS Fabric 异常**：跑 `--scans=fonts` 看真实冲突；
  多为 T1（FontFamilyFabricPatch 版本托底），业务侧非法字体名另行清理。
  ⚠️ 最终渲染由 native 决定，**JS-only 工作区无法验证 FontFamilyFabricPatch 是否真的托底**——
  标注为[需双端目视对比]，不把"多为 T1"当已验证结论；更不要为消掉扫描告警去改 `fontWeight`
  （Paper 现在忠实渲染原值，改了就有 Paper 回归风险，违反 P0）。是否需要处理由双端实测 + 业务决定。
- **Image position:absolute 在 iOS Fabric 不上屏**：T2，`wrap-image-absolute` codemod（View 包裹转移 absolute）。
- **overflow:'hidden' 在 iOS Fabric 严格裁剪**：需人工审计是否有 absolute/负 margin 装饰子元素被裁，
  走双轨 prop 控制，**严禁直接删 overflow**（会改 Paper 行为）。

## 收尾

- 每个修复讲清：改了什么、Paper 下影响、Fabric 下验证结果。
- 分类交代：哪些靠版本托底（T1）、哪些已 codemod（T2）、哪些手改（T3），以及 native interop 等当前项目风险提示。
- 组件级的渲染回归深挖（反复闪烁、掉帧根因）超出升级范围 → 用结构化调试流程（如 systematic-debugging）另行排查，不在本 skill 内。
