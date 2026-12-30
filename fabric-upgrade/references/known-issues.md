# Fabric 已知问题与框架能力

> **生成文件，请勿手改。** 由 `scripts/fabric-skill-export/export.js` 从迁移看板与 qrn-cli 高危模式库生成；
> 要更新内容，改源头后重新导出。
>
> 用途：排查 Fabric 问题、判断一个问题该在哪一层修时查阅。**接入流程本身以 `qrn fabric-doctor` 为准**，不需要逐条对照本文件。

## 一、框架已托底的问题（T1）

这些问题由 qunar-react-native（qrn-js）统一处理。**业务侧升到 doctor 要求的基线版本即可，不要在业务代码里重复修。**
注意 T1 托底的前提是 API 从 qunar-react-native（或被别名到它的 react-native）导入，见 constraints.md。

| 问题 | 现象 | 框架侧处理 |
|---|---|---|
| `hermes_date_compat` | Hermes 的 Date 解析比 JSC/V8 严格，不接受非标准格式： 'YYYY-MM-DD HH:mm:ss'（空格）/ 'YYYY/MM/DD'（斜杠）→ Invalid Date | qrn-js patch/patch-rn77/HermesDatePatch.js（已完成） 继承扩展 Date 类，构造时自动规范化为 ISO 8601 仅在 global.HermesInternal 存在时激活，非 Hermes 引擎零影响 |
| `viewPropTypes_removed` | ViewPropTypes 已从 RN 0.71 移除，业务代码直接从 react-native 导入会报错 | qrn-js patch/patch-rn77/ViewPropTypesPatch.js（已完成） index.jspatch 第 414 行已有 getter，patch 补 global 挂载作为运行时兜底 |
| `uimanager_compat` | UIManager.getViewManagerConfig 在 Fabric 下行为变化 | qrn-js patch/patch-rn77/UIManagerCompatPatch.js（已完成） Bridgeless 模式下返回 null 时用 getNativeComponentAttributes 兜底 |
| `findNodeHandle_compat` | findNodeHandle 在 Fabric 下对 class 组件 ref 行为变化 | qrn-js patch/patch-rn77/FindNodeHandlePatch.js（已完成） global.__QRN_findNodeHandle 增强版，_nativeTag / current._nativeTag 双重兜底 |
| `nativeModules_wrapper` | NativeModules.xxx 直接调用在 Fabric interop 模式下仍可工作， 但 TurboModule 化后需走 TurboModuleRegistry。 qrn-js 提供 QNativeModules 统一封装，内部自动 fallback。 | qrn-js extension/QNativeModules/QNativeModules.js（已完成，2026-03-31） Proxy wrapper：优先 TurboModuleRegistry.get，fallback NativeModules； |
| `requireNativeComponent_interop` | requireNativeComponent 在 Fabric + interop 层启用时可继续工作， 无需 JS 侧改。 | 由 native 团队维护的 interop 名单决定，业务侧把组件名与调用点交给 native 确认（见第三节） |

## 二、框架补丁与工具（业务侧可能需要知道的用法）

### OnLayoutSafePatch

- 类型：T1_framework_compat　状态：已可用
- 覆盖的高危模式：`onLayout_setState_loop`、`onLayout_first_measurement_invalid`

v1（2026-04-02）：全局 patch React.createElement，对含 onLayout 的 View/Text/Image 默认延迟执行（RAF），业务通过 onLayoutSync/onLayoutDelay 显式标记覆盖。 解决 onLayout + setState 高频循环问题。 v2（2026-05-09）：在 v1 基础上追加 Fabric 首帧脏值补正： createElement 层注入内部 captureRef 捕获原生节点实例； 当 height=0 或 width=0 时，RAF + ref.measure() 重试获取真实尺寸， 替代 v1 中已废弃的 UIManager.measure（Fabric Bridgeless 下返回全零）。 第三方包（rn_luggage_inner 等）使用的 RNView 自动受益，无需 node_modules 手动补丁。

用法：

```
// 高性能场景（Tooltip）
<View onLayout={this.handleLayout} onLayoutSync>

// 危险场景（可选标记，文档化意图）
<Text onLayout={this.handleLayout} onLayoutDelay>

// 一般场景（使用默认延迟）
<View onLayout={this.handleLayout}>
```

### FontFamilyFabricPatch

- 类型：T1_framework_compat　状态：框架侧已实现，是否已包含在你项目的 qunar-react-native 版本中，以 qrn-js 发版说明为准
- 覆盖的高危模式：`fontfamily_ios_strict_parsing_fabric`

JS 层 Text props 拦截，绕开 Fabric iOS RCTFontUtils.mm L171 Elvis `?:` bug (UIFontWeightRegular=0.0 被误判为 falsy)。 检测到 fontFamily 为 'PingFangSC-<weight>' PS name 且业务显式设置了 fontWeight 且二者字重不一致的组合时，自动把 fontFamily 改写为合法 family 'PingFang SC'。 这样 Paper / Fabric 两端都走 family + closest weight 匹配路径，绕开 Elvis bug。 Paper 行为零变化（family + weight 与 PS name + weight 在 Paper 上 closest match 结果等价）；Android 不进入分支（fontFamily/fontWeight 解析机制完全不同）。

局限：
- 仅处理 PingFangSC- 系列；其他字体（如未来支持 PingFangHK / PingFangTC）需要扩展正则
- 仅处理 Text 组件；如果业务方直接对 native 组件 setNativeProps 设字体（极少见），patch 不覆盖
- 业务方如果写了非法名（'PingFangSC' 无空格），patch 不处理 — 那是另一类问题（建议 T2 codemod 清理）

### SafeMeasureText

- 类型：T1_framework_compat　状态：可选增强
- 覆盖的高危模式：`onLayout_setState_loop_tier1`

可选的性能增强组件，使用 onTextLayout 替代 onLayout 两步测量链。 渲染次数：2 次（OnLayoutSafePatch RAF 延迟）→ 1 次（onTextLayout 单次测量）。 ⚠️ 注意：OnLayoutSafePatch 已解决循环问题，SafeMeasureText 现为可选增强。

**迁移建议**：⚠️ 热发兼容性问题：引入新 API 需等待 3-6 个月客户端覆盖期。 ✅ 推荐策略：优先使用 OnLayoutSafePatch（自动修复）， SafeMeasureText 作为长期优化方向（新组件优先采用）。

### ScanFontWeightConflict

- 类型：T2_codemod_scan　状态：已可用
- 覆盖的高危模式：`fontfamily_ios_strict_parsing_fabric`

AST 级别扫描工具，检测同一 style 对象内 fontFamily PS name + 不一致 fontWeight 组合。 v1.0（2026-05-28）：初版，扫描项目源码 + @qnpm 私有依赖，输出终端报告 + JSON。 v1.1（2026-05-28）：修正误报——仅报 fontWeight < intrinsic 的真实 Fabric regression， 排除 fontWeight > intrinsic（iOS 字体合成使 Fabric 行为与 Paper 一致，非 regression）。

用法：

```
qrn upgrade-to-fabric --scans=fonts          # 只跑字体扫描（推荐）
qrn upgrade-to-fabric --scan-only            # 所有扫描器
node node_modules/@qnpm/qrn-cli/codemods/scan-font-weight-conflict.js .  # 独立运行
```

**要点**：非对称行为：fontWeight > intrinsic 不是 regression； 只有 fontWeight < intrinsic 才是，此时 Fabric 锁定更重的内置字重，文字显著变粗。

## 三、Interop 层（requireNativeComponent 为什么要 native 确认）

- 机制：名单控制（whitelist）
- 原理：RN 的 NativeComponentRegistry.setRuntimeConfigProvider 接受一个函数， 该函数对每个组件名返回 {native: true}（走 interop/老桥接） 或 {native: false}（走纯 Fabric codegen）。 native 团队维护一份组件名单，名单内的组件通过 interop 继续工作， 名单外的组件在 Fabric 模式下会 crash。
- 对业务的影响：requireNativeComponent 调用的组件名必须在 native 侧 interop 名单中， 否则在 Fabric 下 crash。 ★ 动态 requireNativeComponent 的组件名在运行时才确定，无法提前加入静态名单 → 这是当前最高风险点。

所以 doctor 裁决里 `native-component` 类命中通常标 `needs-native`：JS 侧不绕行，把组件名和调用点交给 native 确认是否在名单内。

## 四、历史高危模式目录（20 条）

来自各项目升级 Fabric 时真实踩过的坑。`qrn fabric-doctor --emit-focus` 会把本项目命中的条目整理给 QA；这里是完整目录。

- **severity**：问题有多严重。**confidence**：自动检测规则有多准（high 逐条看 / medium 按文件看 / low 只看分布）。

### onLayout + setState 二次渲染循环

`onLayout_setState_loop`　severity: **CRITICAL**　自动检测（confidence: medium）

- **影响范围**：所有历史 RN 项目（预计 80 个均受影响）
- **识别特征**：同一组件同时含有 onLayout 回调 和 setState / useState setter
- **问题**：Paper 架构下，onLayout 事件经 JS Bridge 异步回调，setState 在下一个 JS 执行周期触发，layout 与 render 天然错开，循环不明显。 Fabric 架构下，onLayout 在 UI 线程 layout pass 中同步触发，setState 立即 引发 React re-render，re-render 改变尺寸又触发新的 layout pass，形成 「layout → setState → re-render → layout」高频循环 → 可见抖动 / 卡顿 / 极端情况下无限循环。
- **修复原则**：不要在 onLayout 回调里 setState 触发结构性变化。优先用 onTextLayout 替代文本测量，或将尺寸存到 ref（不触发渲染），仅在真正需要时才 setState。
- **可选修法**：
  - `use_onTextLayout`　适用：文本展开/收起测量（MeasureText 类）　成本：低（改 MeasureText/NewMeasureText 两个公共组件即可）　用 <Text onTextLayout={...}> 替代双步 onLayout 测量。 onTextLayout 直接返回每行高度，无需二次渲染即可判断是否溢出。
  - `store_in_ref`　适用：仅用于条件渲染判断的尺寸（如 screenHeight）　成本：低　改用 ref 存储（this.screenHeight = height 而非 setState）， 仅在 ref 值真正影响渲染时手动触发一次 forceUpdate 或条件 setState。
  - `requestAnimationFrame_defer`　适用：无法避免 setState 的场景（保守方案）　成本：极低（可 codemod 批量处理）　onLayout 回调里用 requestAnimationFrame(() => setState(...)) 将 更新推迟到当前 layout pass 结束后，打断循环链。 注意：只解决无限循环，不解决多次渲染问题。

### iOS Fabric 下 overflow:'hidden' 严格裁剪导致子元素被全部隐藏

`overflow_hidden_ios_fabric_clipping`　severity: **CRITICAL**　自动检测（confidence: low）

- **影响范围**：所有 iOS Fabric 项目（Paper 下视觉差异巨大，Android 双架构表现一致）
- **问题**：Paper iOS 下，`overflow: 'hidden'` 在多数情况下并未严格生效（旧 UIKit clipsToBounds 行为对超界子视图相对宽容），子元素超出父容器边界仍可见。 Fabric iOS 下 yoga3 + 新 mounting 层会严格按 overflow:'hidden' 调用 clipsToBounds，所有溢出父矩形的子元素（含 absolute、负 margin、超大尺寸装饰图） 被完全裁掉，肉眼表现为"组件整体消失"或"装饰物消失"。 Android 两架构无此差异（旧架构已严格裁剪）。
- **修复原则**：双轨修复（推荐 q-dialog 已落地方案）： 1. 父容器：用 prop 控制是否启用 overflow:'hidden'，默认保持原行为 ...(disableChildrenOverflowHidden ? {} : { overflow: 'hidden' }) 2. 子装饰元素：开 disableOverflowVisible / 类似 prop，让超界子元素调整成 父容器内位置（如把 top:-7 改为容器内向下偏移 + 反向 padding 占位） 3. 严禁直接全局删除 overflow:'hidden'：原本就是用来防裁圆角溢出的， 直接删会让圆角失效或子元素溢出到不该出现的区域

### Fabric iOS 下 ScrollView 的直接子节点写 flex:N 会被 Yoga3 算成 height=0

`scrollview_child_flex1_fabric_zero_height`　severity: **CRITICAL**　自动检测（confidence: low）

- **影响范围**：所有 iOS Fabric 项目（Paper iOS / Android 双架构均不复现）
- **问题**：Paper iOS（Yoga2）解析 ScrollView 直接子节点的 flex:N 简写时按子节点 intrinsic 撑开； Fabric iOS（Yoga3）严格按 CSS 规范，flex:N 的子节点在 ScrollView 容器内被算成 height=0。 叠加 ScrollView 默认或显式的 overflow:'hidden'，子节点的所有内容（含文本、图片）肉眼 表现为"完全消失"。Android 两架构无差异。
- **修复原则**：业务侧：把 flex:N 改成 flexGrow:N（同样占满剩余空间，Yoga3 走 longhand 路径正常）。 框架侧（已落地）：qrn-js filePatch-rn77/react-native/Libraries/Components/ScrollView/ScrollView.jspatch 新增 FabricFlexShorthandPatch — 仅 Fabric iOS 激活，自动把 ScrollView 直接子节点的 flex:N 改写成 flexGrow:N。Paper / Android 不激活、0 影响。框架补丁是兜底，业务侧仍建议显式修正。

### Fabric iOS 下 <Image> 自带 position:'absolute' 时 bitmap 加载成功但不上屏

`image_absolute_position_fabric_no_composite`　severity: **CRITICAL**　不自动检测：已由 fabric-fix 的 imgabs codemod 覆盖，见 FD011

- **影响范围**：所有 iOS Fabric 项目（Paper iOS / Android 不复现）
- **问题**：<Image source={{uri}} style={{position:'absolute', ...}}> 在 Fabric iOS 下： - onLoadStart / onLoad / onLoadEnd 都正常触发 - onLoad 事件中 source.width/height 是 decoded 后的正确尺寸 - Image View 本体渲染了（加 backgroundColor:'red' 能看到红方块、frame 正确） - 但 decoded bitmap 没合成到 layer.contents，屏幕上完全看不到图片 推断机制：Fabric 的 RCTImageComponentView 在自己作为 absolute 节点时， 内部 image-content sublayer 的 frame 从 outer layoutMetrics 的同步链路有 bug； 加载/解码无问题，断在"从 bitmap 到屏幕"最后一公里。 Paper 的 RCTImageView 继承 UIImageView，bitmap 直接是 view 本身，不存在这条同步链路。
- **修复原则**：用 View 包一层把 absolute 转移到外层 View，Image 走 normal flow + width/height: '100%'。 before: <Image source={{uri}} style={{position:'absolute', top:-68, width:136, height:136}} /> after: <View style={{position:'absolute', top:-68, width:136, height:136}}> <Image source={{uri}} style={{width:'100%', height:'100%'}} /> </View> 原理：RCTViewComponentView（成熟代码）承担 absolute； RCTImageComponentView 回到 normal flow 上下文，inner sublayer 同步走熟路径。

### 滚动联动的显隐动画在 Android Fabric 下所有"单点动画"方案都有局限，最终解是外层 translateY 刚体平移

`layoutAnimation_scroll_anim`　severity: **HIGH**　自动检测（confidence: high）

- **影响范围**：所有在滚动列表中用 LayoutAnimation / marginTop / bottom 驱动 header 或 footer 显隐联动动画的项目
- **识别特征**：LayoutAnimation.configureNext({...update/create}) + MobX @observable {marginTop|bottom|height} 切换 + 滚动事件触发 @action
- **问题**：场景：列表上下滚动时顶部日历 header 或底部 filter footer 自动收起/展开。 Paper 架构下经 LayoutAnimation + MobX observable 的 marginTop/bottom 切换就能工作； 升级到 RN 0.77 + Fabric + Hermes 后，同步 commit 管线让所有"局部动画 + 容器补位"策略都有硬伤： 1. LayoutAnimation + marginTop：Fabric 同步 commit 与 MobX @action 同 tick 内 layout pass 错位，动画消失或跳变 2. Reanimated 3 worklet：Fabric Android 下 worklet runtime 与 UI thread ScrollView 共享 runloop， 惯性滑动期间 worklet 被 starve，动画静止 200ms 后压缩播放 3. RN Animated + useNativeDriver:true translateY + JS state 占位 height：outer 不参与动画， hide 过程下方持续露出 H 灰空白条，动画结束瞬跳 4. RN Animated 双 driver（translateY native + height JS）：两 runtime 帧时序错位，视觉割裂 5. RN Animated 纯 JS driver + interpolate（单 value 派生 translateY + height）： 绝对同步但每帧走 JS thread，Fabric Android 下仍有卡顿 根本原因：只要试图"Calendar/Footer 自己做位移 + 下方/上方内容用 layout 属性填空"， layout 属性必走 JS driver（RN native driver 只支持 transform 和 opacity）， 就必然在"卡顿"与"割裂"之间二选一。
- **修复原则**：放弃"局部动画 + layout 属性补位"思路，改为"把所有跟随位移的内容打包为一个刚体， 用单一 transform.translateY + useNativeDriver:true 整体平移"。 全程 native animation thread，零 layout 属性动画，零双 driver，零割裂。
- **可选修法**：
  - `outer_translateY_rigid_block`　把 Calendar/Footer + 其跟随位移的邻接子树（header：下方的营销条 + MainList； footer：仅自身即可，因其已是 absolute）包进一个 AnimatedCollapseContainer， 由外层做 transform.translateY 整体位移。 关键认知：被包的内容物理上是同一个 View 在平移，"同步"问题从根上消除。 通用组件签名（AnimatedCollapseContainer）： props: { translateY: number; duration?: number; style?: ViewStyle; children } 内部: <Animated.View style={[style, { transform: [{ translateY: Animated.Value }] }]}> 动画: Animated.timing(value, { toValue: translateY, useNativeDriver: true }) useEffect 监听 translateY prop 变化触发 Header 场景架构（Calendar）： <View styles.root flex:1 overflow:hidden> <NavBar /> # 外部静止 <AnimatedCollapseContainer translateY={calendarMarginTop} # 0 或 -H style={{ flex: 1 }} > <Calendar /> <中间营销条组件> <MainList /> </AnimatedCollapseContainer> <Slugger target={BottomBar} /> # absolute 浮层，外部 </View> Footer 场景架构（BottomBar）： Footer 本身已是 absolute 脱离 flex 流，不影响 list 布局。 只需把 bottom 从动态改为静态 0，translateY 负责上下位移： <AnimatedCollapseContainer style={{ position: 'absolute', left: 0, right: 0, bottom: 0 }} translateY={-tabBarBottom} # -tabBarBottom = 0 或 +H > <TabBar>...</TabBar> </AnimatedCollapseContainer> 不需要外层容器包装，不需要改 singleSearchPage 结构。

### QTabBar 内层 position:absolute bottom:0 在 Fabric 下脱离父容器定位系

`qtabbar_nested_absolute`　severity: **HIGH**　自动检测（confidence: medium）

- **影响范围**：所有使用 qunar-react-native QTabBar 的项目（预计 80 项目普遍存在）
- **问题**：Paper 架构：内层 tabBar（position:absolute, bottom:0）锚定到父容器 container 底边， 父容器 bottom 变化时 tabBar 随父一起平移。 Fabric 架构（Yoga 严格模式）：父容器 height=0（因 flexGrow:1 在 absolute 祖先下不撑高）， 内层 absolute bottom:0 解析为相对屏幕视口底边，而非父容器底边。 结果：父容器位移时 tabBar 不跟随，底栏面板消失、文字图标悬浮屏幕底。

### LayoutAnimation.create.opacity + DataSource 并发更新导致列表闪烁

`layoutAnimation_dataSource_concurrent`　severity: **HIGH**　自动检测（confidence: low）

- **影响范围**：所有使用 LayoutAnimation + ListView/FlatList DataSource 更新的项目
- **问题**：Paper：LayoutAnimation.configureNext 通过 Bridge 异步传递，DataSource 更新与 LayoutAnimation 到达 native 时序分离，LayoutAnimation 被底部栏消费后即过期， DataSource commit 时 LayoutAnimation 已失效，列表行直接更新，无闪烁。 Fabric：同步提交模型。底部栏显/隐调用 LayoutAnimation.configureNext({create:{property:opacity}})， 若随后 setTimeout(0) 内触发 ListView DataSource 更新，新 DataSource 引用被 Fabric 视为 "新创建"节点，从 opacity=0 渐入 → 列表短暂空白闪烁。

### Animated.timing(height) JS driver + MobX @action 多字段同 tick 切换在 Fabric Android 下出现空白闪烁

`animated_height_interpolate_tab_switch`　severity: **HIGH**　自动检测（confidence: medium）

- **影响范围**：所有用 Animated.Value + interpolate(height/width/marginXxx) 驱动 layout 属性，且与 MobX @action 多字段联动的 Tab 切换 / 折叠面板场景
- **识别特征**：Animated.Value + interpolate({outputRange: [0, H]}) 驱动 height/width/marginTop + 同 view 内 @observable 多字段在 @action 里同步变更
- **问题**：场景：OTA 详情页"经济舱 / 公务·头等舱" tab 切换。点击 tab 时 store 的 @action.bound setSelectedCabinTabIndex 同 tick 内连改 7+ 个 observable （selectedCabinTabIndex / gradientHeight / gradientColors / gradientLocations / showRecommend / carbinType ...）并触发 Animated.timing(cabinInfoPanelHeightAnim). cabinInfoPanelHeightAnim 在视图层经 .interpolate({outputRange:[0, 93]}) 派生 height. Paper 架构：observable 变更经异步 batch + Animated 走自己的 RAF 循环，layout 与 动画错峰执行，切换平滑。 Fabric 架构： 1. height 是 layout 属性，Animated 必走 JS driver（native 只支持 transform/opacity） 2. MobX @action 同 tick 内多字段变更 → React 一次 re-render → Fabric 同步 commit 整棵子树 3. 同步 commit 期间下方 vendorList dataSource 也被替换（不同舱位的产品卡） 4. JS driver 的 height 插值帧追不上 native 同步 commit → 出现"中间帧"： - tab 高亮已切换 - 面板内容（图标/座椅图）尚未挂载 - 下方列表内容已替换但 ScrollView 滚动位置错乱 - 视觉上是 1-2 帧的空白闪烁 + 内容跳变
- **修复原则**：与 layoutAnimation_scroll_anim 同源：放弃"layout 属性动画 + 同步 commit 一起跑"。 Tab 切换场景的最稳解 = 「容器固定高度 + 内层 transform/opacity native driver 切换」， 让 layout 不动，只有内容做 native 动画。
- **可选修法**：
  - `fixed_height_inner_crossfade`　成本：中（涉及第三方包 flight-module-search，需源码侧 PR）　1. 把 cabinInfoPanel 容器高度静态化为 max(各 tab 的 h)，去掉 height 动画 （首次出现的 0→h 展开改成 opacity 0→1 + translateY 派生入场，native driver） 2. 不同 tab 内容用 key={tabIndex} 包一层 Animated.View，做 opacity + translateY transform 的交叉淡入淡出（useNativeDriver: true） 3. setSelectedCabinTabIndex 拆成两步： (a) runInAction 立即更新 selectedCabinTabIndex（让 tab 高亮先动） (b) requestAnimationFrame 内更新其余 7+ 个 observable（让 vendorList 与 gradient 在下一帧才换）， 切断"tab 高亮 / 面板内容 / 下方列表"三者同 tick 撞车
  - `defer_observable_updates_only`　成本：低（仅改 recommendModel.ts setSelectedCabinTabIndex 一个方法）　最小改动版：保留 height 动画，只把 setSelectedCabinTabIndex 里 7+ 个 observable 的更新拆为 2 帧（tab 索引 + animation 立即；其余样式与列表 dataSource RAF 推迟）。 可以缓解空白闪烁，但 height 动画的 JS driver 卡顿仍会存在。

### 「absolute 子节点预测量自然高 + 父级 height 动画」在 Fabric 下时序不稳，浮层无法撑开

`measure_then_animate_absolute_child`　severity: **HIGH**　自动检测（confidence: high）

- **影响范围**：所有用「position:absolute 子节点 onLayout 预测量 + Animated.timing(height) 驱动父级展开」的折叠面板/下拉浮层
- **识别特征**：内层 position:absolute + onLayout setState({height/layerHeight}) + 父级 Animated.timing(height)
- **问题**：老模式：内层 position:absolute + onLayout 测自然高度存到 state.layerHeight， 点击时父级 Animated.timing(height) 从 0 动画到 layerHeight 把 sibling 推开。 整条链路依赖"用户点击前 onLayout 已经测出 layerHeight"。 Paper 下该假设几乎总成立。Fabric layout commit 时机更严格，零高度父级的 absolute 子节点 onLayout 可能不发或晚发；OnLayoutSafePatch 的 RAF defer 与 AsyncSlugger 包装会进一步加剧延迟。点击时 layerHeight 仍是 0，动画 0→0 跑空，父级不撑开，内容溢出被 sibling 遮住。
- **修复原则**：废掉 measure-then-animate。让内容走 normal flow 由 Yoga 算高度， 过渡交给 LayoutAnimation.configureNext 在 native 端完成。 从根上消除"测量必须早于点击"的脆弱假设。

### qRenderMarker 所在 View 被 Fabric Android 节点铺平，native 侧无法获取 prop，TTI 计算失败

`qRenderMarker_view_flatten`　severity: **HIGH**　自动检测（confidence: high）

- **影响范围**：所有使用 qRenderMarker 做 TTI 打点的项目（Android Fabric）
- **识别特征**：<View style={{ marginTop/flex/... }} qRenderMarker={{ enable: ... }}> View 本身没有 backgroundColor / elevation / borderRadius 等视觉属性时最危险
- **问题**：Paper 架构：每个 React View 对应一个 native View，qRenderMarker prop 始终可被 native 读到。 Fabric 架构：Android 引入 isLayoutOnly 优化——View 的所有 prop 若都是纯布局类 （margin/padding/flex/position），Fabric 不创建实际 native ViewGroup，直接把布局结果 "透传"给子节点（节点铺平）。 qRenderMarker 在 JS 侧 PlatformBaseViewConfig.validAttributes 已注册，Fabric JS 端会 把该 prop 送往 native；但 Android native ViewManager 没有对应 @ReactProp 声明， native 侧的 isLayoutOnly 判断不计入此 prop → 含 qRenderMarker 的 View（尤其是只有 marginTop 等 layout style 的容器，如列表页 vendorCard）被铺平 → native TTI 监听器 找不到带 qRenderMarker 的节点 → TTI 计算失败。

### Fabric Android 首帧 onLayout 返回 height=0 脏值，组件仅处理首次事件导致永久持有错误尺寸

`onLayout_first_measurement_invalid`　severity: **HIGH**　自动检测（confidence: medium）

- **影响范围**：所有在 Android Fabric 下依赖 onLayout 首次回调获取尺寸的组件（含第三方包）
- **识别特征**：组件内含 measureFlag / firstLayout / isFirstLayout 等一次性标记， 或条件渲染门控依赖 layout 尺寸非零， 或 Animated.timing 目标值来自 onLayout 回调
- **问题**：Fabric 布局提交分两步： 第1帧：View 挂载 → onLayout 触发 → {width: W, height: 0}（脏值） 第2帧：真实布局完成 → onLayout 再次触发 → {width: W, height: H}（正确值） 多数组件使用"一次性测量"模式（measureFlag / isFirstLayout），拿到脏值后即锁定， 第二次正确事件被丢弃。常见受害模式： 1. measureFlag 模式：if (this.measureFlag) { this.maxHeight = height; measureFlag=false; } → 第1帧 height=0，条件判断失败，measureFlag 已关闭，第2帧正确值被忽略 2. 条件渲染门控：{isExpanded && width ? <Image .../> : null} → width=0（onLayout 未触发或返回0），用户点击展开后图片永不显示 3. 尺寸动画：Animated.timing(height, {toValue: measuredHeight}) → measuredHeight=0，动画 0→0，面板不撑开 OnLayoutSafePatch v1 使用 UIManager.measure(nodeTag) 重试， 但该 API 在 Fabric Bridgeless 模式下已废弃（nodeTag 无法映射到 shadow node，返回全零） → 重试失败，脏值仍被投递给业务。

### state 派生的 key 在 Fabric 同步 commit 下让整树 unmount/mount 显式可见，表现为「切 tab 瞬间内容塌陷一帧再撑回来」

`state_derived_key_remount`　severity: **HIGH**　自动检测（confidence: medium）

- **影响范围**：所有用业务 state / observable 派生 React `key` 的组件（凡是切 tab/选项触发的"局部状态切换"场景都可能命中）
- **识别特征**：React `key` prop 的取值来自 component state / mobx observable / setState 后会变化的字段
- **问题**：场景：OTA 详情页 vendorItem 卡片内的"人群特惠"横向 tab（实名/首乘/学生/青年专享）。点击 tab 时 整个卡片中部（特色文案、权益条、提示行、航司图标）先消失一帧，下方"商旅推荐"卡顺 flex 流上移， 下一帧内容到位再撑回来 —— 视觉上是"明显的重刷"。 根因在 vendorItem/index.tsx： line 192: this.uniqueKey = origTag + selfId; // 从 this.showVendor 派生 line 225/251/273: <VendorCardNew key={this.uniqueKey} ... /> <TransferAndFromVendorCard key={this.uniqueKey} ... /> <VendorCardRevison key={this.uniqueKey} ... /> 切 tab → setState({ showVendor: newVendor, ... }) → showVendor 变 → origTag/selfId 变 → uniqueKey 变 → React 看到 key 变化 → **整棵 VendorCard 子树 unmount → mount** Paper 架构：渲染异步、unmount/mount 帧间隔较大、肉眼几乎不可见，长期被当成"工作正常"。 Fabric 架构：同步 commit 让 unmount 的那一帧显式呈现，整片视图先消失再出现，业务表现为重刷。 旁证（作者已有注释）： innerVendorMidTab.tsx line 35: // 因为选tab时，整个ota会render，导致tab切换时，每次都重新初始化走constructor，这么玩 才能有动效 vendorItem/index.tsx line 152: // 切换到经济舱：会走 constructor --> render 作者意识到 unmount/remount，把它当成动画起点 reset 的"特性"在用，没意识到副作用是 Fabric 下整片视图先消失。
- **修复原则**：删除 state 派生的 key；如果某处依赖 unmount/mount 重置内部状态（如 Animated 起点）， 改用 componentDidUpdate（或 useEffect 的 deps 依赖）显式响应 prop 变化。
- **可选修法**：
  - `delete_state_derived_key`　成本：极低（删 1-3 行）　直接删除 `key={state-derived}` prop。父级容器一般已经有更上层 keyExtractor（如 FlatList 列表项 key）， 子树内部的 key 多数是历史遗留、删除无副作用。
  - `replace_unmount_dependent_lifecycle`　成本：低（加 1 个生命周期方法）　如子组件 constructor/componentDidMount 内依赖"切换时被重建"做动画起点 reset， 改为 componentDidUpdate(prevProps) { if (prevProps.X !== this.props.X) restart(); } Animated.Value 自身保留当前值，Animated.timing(value, { toValue: newX }) 自动从当前值平滑到目标。

### Slugger 的 "props update 延迟" 机制在 Fabric 同步 commit 下从透明优化变成可见的"半切换"

`slugger_op_next_drawframe_props_defer`　severity: **HIGH**　自动检测（confidence: high）

- **影响范围**：所有使用 @qnpm/q-pkgs-slugger 的项目（80+ 项目通用性能优化基建）
- **识别特征**：组件 props 被 `<Slugger schedule={OP_NEXT_DRAWFRAME}>` 或 `<AsyncSlugger>` 包裹， 且父级因 tab / cabin / 分段切换让 props 频繁变化
- **问题**：Slugger（@qnpm/q-pkgs-slugger）是 Qunar 全线 RN 项目通用性能优化基建，有两层延迟机制： 1. 首次 mount 延迟：组件初次挂载时先 render placeholder/null，等下一帧 componentDidMount 后再 render Target （防止首屏一次性 commit 巨大 fiber 树压垮帧预算） 2. props update 延迟：通过 UNSAFE_componentWillReceiveProps + shouldComponentUpdate 把每次 props 变化 延迟一帧 setState 才让 React re-render（让父级高频 setState 聚合到下一帧） 场景：OTA 详情页切 cabin tab（经济舱 / 公务·头等舱）。 Paper 架构下两层延迟都是"透明优化"，肉眼不可见。 Fabric 同步 commit 让 "当前帧 sCU 阻止 re-render → 下一帧才 setState 再 render" 这 1 帧间隔 显式可见。表现： - 价格区（直接 JSX，未被 Slugger 包裹）→ 切 cabin 瞬间立刻显示新价格（¥1485→¥555） - 卡片中部 / 左下航司 logo / 底部退票保障（被 11+ 处 Slugger 包裹）→ 用旧 props 渲染当前帧 - 下一帧 Slugger 才把新 props commit 进 setState → 显示新内容 - 视觉：「切换瞬间整张卡部分内容已变、部分仍是旧值」持续 ~200ms，称为"半切换" - 用户报告："卡顿" + "图标异变 / 二次渲染"

### 网络 iconfont 异步下载完成后，已渲染的 Text 不会自动刷新字形和尺寸

`network_iconfont_async_load_refresh`　severity: **HIGH**　自动检测（confidence: high）

- **影响范围**：所有用网络字体（QFontSet / FontLoader.loadFontSet 加载 http/https URL）的项目；qrn-js framework 层
- **识别特征**：项目调用 FontLoader.loadFontSet 且 fontSet 含 http/https URL
- **问题**：FontLoader.loadFontSet 调用 NativeModules.IconFontManager.performLoadFonts 后，native 异步下载字体， JS 侧无任何回调。首次渲染的 iconfont Text 因字体未就绪显示为方块/空白；字体下载完成后， RN 的文字渲染层不会自动 invalidate 已渲染的 Text 节点，业务需要刷新页面才能正确显示。 根因：① native 下载完成事件未通知 JS；② 即使 JS 知道，Text 重渲染时 props 没变（同样的 fontFamily 字符串）， React diff 不会向 native 派发任何更新，native view 不会重新 measure / redraw。
- **修复原则**：Fabric 迁移时本 hazard 不能直接套用 Paper 方案，必须在 Fabric 环境下重测一遍 ZWSP trick 是否仍能触发 measure + draw 重跑。若失效，需要换 invalidation 机制。
- **可选修法**：
  - `verify_zwsp_under_fabric`　成本：极低　最低成本：qrn-demo 切到 Fabric，打开 FontLoadingDemo 页面， 观察 ZWSP 方案是否仍能让图标在字体 ready 后自动刷出（字形 + 尺寸）。
  - `setNativeProps_fallback`　适用：ZWSP 在 Fabric 下失效时　成本：中（需要 ref 管理 + Fabric setNativeProps 行为验证）　useFontTracking 改为维护 ref 列表；字体 ready 时对每个订阅了的 Text 实例 调用 setNativeProps 强制 native 刷新（Fabric 下 setNativeProps 仍受限支持）。
  - `key_remount_fallback`　适用：setNativeProps 也失效时　成本：中　Text.jspatch 给 inner native 元素加 key=`qrn-font-${tick}` 强制 remount。 副作用：ref reset / onLayout 重触发 / Animated.Value 可能断；曾在 Paper 阶段试过被弃用， Fabric 下若 ZWSP 失效则需要重新评估这条路。
  - `cache_first_native`　适用：长期最优，根治　成本：高（需要 native 侧改 IconFontManager 启动流程 + 版本管理）　Native 启动时优先用本地缓存字体直接注册并秒发 QRN_IconFontLoaded 事件， 消灭"先渲染后字体 ready"的时间窗。Cache miss 时仍走 ZWSP 方案兜底。 天然 Paper/Fabric 兼容。

### Animated transform reset 与 onSwap 触发的 props commit 不在同一 React commit 内，Fabric 同步 commit 把中间帧暴露为可见的反转闪烁或位置错位

`transform_reset_and_props_swap_atomic`　severity: **HIGH**　自动检测（confidence: medium）

- **影响范围**：所有「动画完成 → reset transform → 触发 parent props 互换」的两栏/两列交换动画（典型：城市互换、tab 左右滑动、卡片翻面、两列内容互换）
- **识别特征**：组件含 Animated.timing(translateX) 让两个子 view 互换位置 + 动画完成回调里 既要 reset transform 又要触发上层 props 互换的回调
- **问题**：场景：dep/arr 两栏左右互换。动画期间用 Animated.timing(translateX) 让两栏对穿， 动画完成后既要"transform 复位 0"又要"调 onSwap 触发父级 props 互换"。 两件事走两条独立时间线： - transform 复位：通过 Animated.Value.setValue(0) / Animated.View 解绑（无论 native driver 还是 JS driver） 最终落到 native view 的 transform；setNativeProps 是 React commit 外的快路径 - props 互换：通过 onSwap → 父级 setState → React commit → 新 props 抵达本组件 Paper 架构：异步 Bridge 把两条线天然错峰几十毫秒，肉眼不可见。 Fabric 架构（同步 commit）：两件事之间的任何 1 帧错位都显式可见，必然出现： - 反转闪烁：transform 先回 0、新 props 后到 → 1 帧 "transform=0 + 旧 props"， 即"动画明明已经完成、视觉却跳回 swap 前" - 位置错位：新 props 先到、transform 后复位 → 1 帧 "transform=终点 + 新 props"， 即"两栏内容已交换、但还粘在动画终点位置 / 一栏被位移到 overflow:hidden 外消失" 已实测失败的 5 条路径（按尝试顺序）： 1. callback 内直接 setValue(0) + onSwap：useNativeDriver:true 下 setValue 是异步 native message， Fabric 下 setValue 不一定先于 React commit 生效；JS 端 __getValue() 也不反映 native 真值 2. 改用 JS driver（useNativeDriver:false）+ setValue(0) + onSwap：JS driver 下 setValue 立即写 JS _value， 但 AnimatedStyle._updateView 通过 setNativeProps 推到 native，仍然是 React commit 外的快路径， setNativeProps 先于 commit 生效 → 反转闪烁帧 3. callback 内嵌套 duration:0 timing reset 后再 onSwap：duration:0 timing 在 useNativeDriver:true 下 走完整 native end-event，但 end-event → JS callback → onSwap → commit 仍然跨多帧 4. 用 state.swapAnimating 切换 style.transform（Animated.Value vs 静态 0）：Animated.View 在 Fabric 下 detach Animated.Value 时不会主动用新 style 覆盖 native transform，view 物理停留在动画终点， 下一次 measure 拿到错位坐标，第 2 次以后 swap 直接崩 5. setValue(0) + onSwap 用 setTimeout / RAF 推迟：不论谁先谁后，都把错位帧从一种切到另一种，无法消除
- **修复原则**：让 transform 也走 React commit 管线，与 props 变化合并到同一次 commit。 实现方式：用 state.swapAnimating 控制 Wrapper 是 Animated.View 还是普通 View， 切换时 React 真正 unmount/remount，强制释放 Animated native 节点，新 wrapper 用静态 transform。 用 unstable_batchedUpdates 把"切回 View"和"父级 props 互换"两个 setState 合并到一次 commit。
- **可选修法**：
  - `wrapper_unmount_remount_batched`　成本：中（约改 70-100 行，集中在 1 个文件）　1. state 加一个 swapAnimating: false 字段 2. render 里 dep/arr/circle 三个 wrapper 用动态组件类型： const DepWrapper = state.swapAnimating ? Animated.View : View; const depWrapperStyle = state.swapAnimating ? { flex: 1, transform: [{ translateX: this.animDep }] } : { flex: 1 }; <DepWrapper style={depWrapperStyle}><TouchableOpacity ref={this._depRef}>...</TouchableOpacity></DepWrapper> 3. tap swap：setState({ swapAnimating: true }, () => measure + Animated.parallel.start) 4. swap 用 useNativeDriver: false（确保动画过程中 setValue 也是 JS 同步操作） 5. 动画完成 callback 内直接两个 setState（React 18 automatic batching 合并到一次 commit）： this.setState({ swapAnimating: false }); // Wrapper 卸载 Animated.View，挂载 View onSwap?.(); // 父级 setState 互换 props requestAnimationFrame(() => { this.animDep.setValue(0); this.animArr.setValue(0); this.animCitySwap.setValue(0); }); 6. 不需要显式 unstable_batchedUpdates wrapper：React 18 自动 batching 已覆盖 Animated callback 路径；RN 0.77 主入口也未导出，且 unstable_batchedUpdates 在 React 18 + Fabric 下基本是 no-op。曾经引入此 wrapper 是过度设计，去掉后单测多轮 swap 仍稳定（2026-05-21 验证）。

### RN Fabric iOS 上游 bug — RCTFontUtils.mm 的 Elvis operator 把 UIFontWeightRegular=0.0 误判为"未设置"，导致 "PingFangSC-Medium + fontWeight:'400'" 被错误覆盖为 Medium 字重

`fontfamily_ios_strict_parsing_fabric`　severity: **HIGH**　不自动检测：status=done，且已有独立的 font-weight 扫描器覆盖

- **影响范围**：所有 iOS Fabric 项目（Android 不受影响，字体解析机制完全不同）
- **识别特征**：fontFamily 字符串使用以下任意非规范写法： ① 'PingFangSC'（无空格，非 family 非 PS name） ② 'PingFangSC-Medium' / -Light / -Semibold / -Bold 等 PS name（带字重后缀） ③ 同一文件混用 'PingFangSC' 和 'PingFang SC' ④ 'PingFangSC-Medium' 同时给 fontWeight 数字值
- **问题**：iOS UIFont 字重常量值： UIFontWeightUltraLight = -0.8 UIFontWeightLight = -0.4 UIFontWeightRegular = 0.0 ← Regular 就是 0.0 UIFontWeightMedium = 0.23 UIFontWeightSemibold = 0.3 UIFontWeightBold = 0.4 Fabric RCTFontUtils.mm L171 的 `fontWeight ?: RCTGetFontWeight(font)` 中： - 业务侧设 `fontWeight: '400'` → fontProperties.weight = 0.0 (Regular) - `0.0 ?: X` 在 ObjC 里走 X 分支（0.0 是 falsy） - fontWeight 被错误地从 PS name 提取（'PingFangSC-Medium' → Medium 0.23） - closest match 选 PingFangSC-Medium（业务本意要的是 Regular） - 渲染比业务预期粗一档 Paper RCTFont.mm L455 用 NSString 指针判断 weight 是否设置，0.0 vs nil 完全不冲突， 行为符合业务预期：业务设了 fontWeight 就尊重它，没设才从 PS name 提取。
- **修复原则**：真正根因是 RN Fabric 上游 RCTFontUtils.mm L171 Elvis ?: 把 0.0 误判为未设置。 最优解是 T1 框架级拦截让业务零感知；T2 codemod 兜底处理无法被 T1 覆盖的边缘；T3 仅用于 特定高优先级现场的应急。 ★ 始终遵守 paper_backward_compat_required：所有修复必须保证 Paper 行为零变化或更好。
- **可选修法**：
  - `js_layer_props_normalization`　成本：中（需要选定 patch 位置 + 双端验证 + 灰度）　在 qrn-js Text.jspatch 内（已有 useFontTracking 注入点的同一文件）： 1. 顶部 QRN ADD 块定义 _qrnNormalizeFontFamilyForFabric(fontFamily, fontWeight) 2. 在 Text forwardRef 内复用 RN 原有 flattenStyle + overrides 机制（紧跟 number→string fontWeight 转换之后） 3. 仅 Platform.OS === 'ios' 激活；Android 完全不进入分支 4. 检测到"PS name + fontWeight 不一致"组合时把 fontFamily 改写为 'PingFang SC' 5. 不动 fontWeight，让 Paper/Fabric 两端都走 closest weight 匹配路径绕开 Elvis bug
  - `t2_scan_font_weight_conflict`　扫描工具（非自动修改）：AST 级别扫描 fontFamily PS name + 不一致 fontWeight 的同对象冲突， 输出终端报告 + font-weight-conflict-report.json，供业务人工确认后修复。 覆盖：项目源码 + node_modules/@qnpm 私有依赖。 业务决策：Option A（fontFamily→family name，让 fontWeight 生效）或 Option B（删 fontWeight，接受字体自身字重）。
  - `t2_codemod_business_normalize`　（可选）自动把 fontFamily 改写为 'PingFang SC' 配合现有 fontWeight，与 T1 等价语义。 目前推荐路径：先用 t2_scan_font_weight_conflict 扫描确认现场，再人工修复。 自动化改写脚本待后续按需实现。
  - `t3_business_manual_fix`　成本：极低（单文件单字段）　T1/T2 落地前对极少数高优先级现场（如 DiscountDetailNew bottomContentTextStyle）做应急修复。 原则：保持业务实际期望的字重，把 fontFamily 改成 'PingFang SC'。 示例： - 改前：{ fontWeight: '400', fontFamily: 'PingFangSC-Medium' } - 改后：{ fontWeight: '400', fontFamily: 'PingFang SC' }

### OnLayoutSafePatch 未按 isFabric 门控，侵入 Paper 渲染路径导致白屏

`OnLayoutSafePatch_blank_page`　severity: **HIGH**　不自动检测：检测目标在 node_modules，不是业务代码

- **影响范围**：使用 OnLayoutSafePatch jspatch 但仍走 Paper 渲染路径的页面（非 Fabric 页）
- **识别特征**：OnLayoutSafePatch 相关逻辑未用 isFabric() 门控
- **问题**：OnLayoutSafePatch（为 Fabric 同步 layout 行为 RAF-defer onLayout 打的 jspatch）若无条件生效， 会侵入 Paper 的渲染路径，导致非 Fabric 页面白屏。 根因：该 patch 只在 Fabric 下才需要 defer onLayout，Paper 路径应原样 passthrough，不改 onLayout 时序。
- **修复原则**：OnLayoutSafePatch 必须用 isFabric() 检查门控；Paper 路径必须 passthrough。

### reanimated 在 Fabric 下每帧动画 = 整棵 ShadowTree clone+commit+Yoga+diff+同步 mount（UI 线程），Paper 及 RN Animated 则是 O(1) 直改视图

`reanimated_fabric_per_frame_shadowtree_commit`　severity: **HIGH**　自动检测（confidence: low）

- **影响范围**：Fabric + react-native-reanimated 3.x 的每帧动画（useAnimatedStyle/worklet 驱动），叠在大视图树上的浮层/半层/全屏动画页面尤甚
- **识别特征**：Fabric 页面动画期 UI FPS 掉而 JS FPS 稳、React DevTools Profiler 轻（<16ms/commit）；页面同时存在 reanimated worklet 每帧动画 + 动画层下方大视图树
- **问题**：源码已证：reanimated 3.x 在 Fabric 没有 transform/opacity 快路径——worklet 每帧 _updatePropsFabric → ReanimatedModuleProxy::performOperations（ReanimatedModuleProxy.cpp:721）→ 对每个动画节点从根 clone 整条祖先路径（ShadowTreeCloner.cpp:67，含 cloneProps/RawProps 解析）→ ShadowTree::commit(mountSynchronously=true)（commit 失败重试，与 React commit 抢锁）→ layoutIfNeeded 每帧在 UI 线程跑 Yoga（height/top 等 layout props 动画会弄脏祖先链引发级联重排）→ Differentiator diff → RCTMountingManager::performTransaction 主线程应用 mutations。 连非布局属性也必须走此管线（性能注释见 performOperations L760：防 React 下次 render 覆盖，需记入 PropsRegistry）。 对照组（同为每帧动画但不卡）：Paper 下 reanimated 走 REANodesManager.mm:483 synchronouslyUpdateViewOnUIThread 直改 UIView（layout props 则丢 shadow queue 后台算）； RN Animated useNativeDriver 在 Fabric 下也走 RCTPropsAnimatedNode.mm:64 surfacePresenter.synchronouslyUpdateViewOnUIThread 直改快路径、不 commit。 实测（h_home_rn MD 半层，Fabric，React 侧已全部门控清零后）：UI FPS 46-48 / JS FPS 60； 卸载被浮层遮挡的 L 页大树 → 52-54（+6fps）；把浮层改完全不透明遮挡 → 无改善 （Fabric commit/mount 管线不做遮挡剔除，视图在 shadow tree 里就有每帧成本——机制归因待 Instruments 定论）。
- **修复原则**：方向=缩树 + 减每帧 commit 负载： (1) 动画值严禁进 React state（防每帧 setState 级联重渲染，独立根因）； (2) 动画期卸载被遮挡的大子树——遮住/改不透明无效，必须从 shadow tree 摘掉； (3) 避免 height/top/width 等 layout props 每帧动画（每帧 UI 线程 Yoga），改 transform/opacity； (4) 可用 RN Animated useNativeDriver 的场景优先用之（Fabric 下仍是直改快路径不 commit）。

### Fabric 下 JS driver 的 setNativeProps 快通道与 React commit 竞争，布局属性动画出现整块回退闪跳

`fabric_jsdriver_layout_prop_fastpath`　severity: **HIGH**　不自动检测：status=resolved_device_verified

- **影响范围**：所有 Fabric 项目中用 JS driver（useNativeDriver:false）Animated 驱动 Yoga 布局属性的动画，尤其是位于列表 cell 内、动画期会推动下方内容的场景；第三方组件内部实现无法修改时同样适用
- **识别特征**：Fabric 项目中 Animated.timing/spring 以 useNativeDriver:false 驱动 height/width/maxHeight/margin*/padding*/flex*/top/bottom/left/right，且该动画节点下方还有需要跟随位移的兄弟内容（列表行、长文档）
- **问题**：Fabric 引入 C++ shadow tree 后，同一属性有了两个写入者：React commit 驱动的 shadow tree， 以及 setNativeProps 直接改已挂载视图的旁路。RN 的折中（useAnimatedProps.js 每帧 setNativeProps + 48ms debounce 的 scheduleUpdate）对 opacity/transform 成立——它们不参与 Yoga 布局， shadow tree 里的旧值不影响任何其他节点几何。但对 height/width/margin 等布局属性不成立： 快通道改了挂载视图，shadow tree 里仍是旧值，据此算出的下方所有兄弟节点 y 坐标全部基于旧高度； 那次 debounce commit 落地时会带着这份更旧的完整布局覆盖上去，下一次 commit 再恢复， 表现为整片区域回退一帧再弹回。 h_home_rn 实测：Animated.Value 已稳定在 294，原生布局却在 32ms 内从 300 回退到 210（展开前高度）， contentSize 2164→2074，后续每个 cell 的 y 同步减 90，36ms 后弹回。 60fps 时间切片上表现为粗台阶位移 + 宽 1-2 帧的垂直空白带。
- **修复原则**：把 setNativeProps 快通道的启用条件从全局 flag 改成按属性判定：本次动画只要驱动了 Yoga 布局属性， 就完全跳过快通道、每帧只走 scheduleUpdate，让 React commit 成为唯一写入者，竞争在结构上消失； opacity/transform 等非布局动画保留快通道。 关键认知：快通道对布局属性是伪优化——布局属性本来就必须每帧让 shadow tree 知道， 否则下方节点几何一直是错的，省下的开销换来的是一个必然出现的竞争窗口。

### 业务 NativeModules.Xxx 旧写法调用已迁移为 TurboModule 的模块

`legacy_nativemodules_call_vs_turbomodule`　severity: **warning**　不自动检测：status=resolved_by_framework，框架 Proxy 已兜底

- **影响范围**：所有历史 RN 项目（业务普遍用 NativeModules.Xxx 旧写法）
- **识别特征**：业务以 NativeModules.Xxx（命名导入 / 解构 / require member）取原生模块
- **问题**：Fabric 渐进迁移期，部分原 NativeModule 已切成同名 TurboModule，但大量业务仍沿用 `import { NativeModules } from 'react-native'` + `NativeModules.Xxx` 的旧写法。 若不做兼容，一旦某模块只保留 TurboModule 实现、legacy bridge 注册被移除， 这些旧写法取值会拿到 null/undefined，业务调用直接报错。
- **修复原则**：框架层做 turbo-first 兼容层，业务写法零改动：访问 NativeModules.Xxx 时优先 命中同名 TurboModule，未注册 Turbo 时回退原 legacy bridge NativeModule。

> 任何修法落地前都要过 constraints.md 的「Paper 兼容 4 问」。
