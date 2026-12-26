# 兼容性与常见陷阱

## 导入边界

- QRN 2.0 起：
  - React 相关从 `react` 导入。
  - React Native 基础组件/API 从 `react-native` 导入。
  - QRN 特有组件/API 从 `qunar-react-native` 导入。
- 独立客户端分享从 `@qnpm/qunar-react-native-sdk` 导入。
- 地图文档同时出现默认导入和命名导入。仓库内已有用法才是首选证据；首次接入时同时核对 TypeScript 类型、`index.js` 导出和当前工程 Metro 结果。

## 版本与平台门槛

| 能力 | 最低版本/平台 | 不满足时 |
| --- | --- | --- |
| Q-DESIGN 基础组件 | 文档说明基础组件从 4.0.2 支持 RN 0.68 | 继续用工程已验证版本，不要盲目统一升级 |
| `qd-calendar` | 文档说明从 1.0.4 支持 RN 0.68 | 使用工程已接入的旧日历，或按版本兼容方案降级 |
| `QTextInput` 原生键盘 | QRN 4.5.4 / iOS 80011230 / Android 60001357 | 文档说明旧宿主直接渲染 RN `TextInput` |
| `QLottieView` | QRN 4.5.3 / iOS 80011228 / Android 60001355 | 使用静态图、本地动效或普通 Loading |
| `QTextureMapView` | QRN 5.0.8 / Android 60001409 | iOS 不支持；改用 `QMapView` |
| `QVideo` 全屏旋转 | QRN 6.4.9 / iOS 80011334 | 不启用 `orientation` 和 `QVideoControl` |
| `QVideoPlayer.thumbnailUseMode` | iOS 80011328 | 老版本忽略该参数 |
| `QExpose` | Android 60001486，iOS 不支持 | 保留原曝光链路 |
| `QAppState` | Android only | iOS 用 RN `AppState` |
| `MapUtils` | 文档标注 Android 暂不支持 | Android 走业务现有地图/定位方案 |
| `QAppStoreReview` | iOS only | Android 不调用 |
| `Shadow` | 低版本客户端降级 | Android 可能完全无阴影，iOS 上下阴影可能消失 |

QRN API 子页还给具体 `iOS 800xxxxx`、`Android 600xxxxx` 版本号。版本号比较必须按数值或客户端规范，不要用字符串大小比较。

## 受控组件

下列组件不会替业务维护完整交互状态，回调里要显式更新 props：

- QRN：`Checked`、`Radio`、`Picker`、`Switch`、`TimePicker`
- Q-DESIGN：`CheckBox`、`RadioBox`、`Select`、`Tag`、`Review`、`QTextInput`、`NumberInputer`
- 通用：`QSlider` 不带自动回弹；`Tab` 文档标注非受控，`q-tab` 的 `selectedIndex` 是受控索引

`CheckBox/RadioBox` 的点击回调返回“点击前状态”。写切换逻辑时明确是取反还是直接采用回调状态，避免 UI 与数据反向。

## Portal 与浮层

需要 `@qnpm/qportal` 的典型场景：

- `@qnpm/q-popover`
- `QPopupLayer`
- `RNGestureFloat`
- 浮层模式 `qd-calendar`

页面根节点必须包 `Provider`，局部浮层内容再用 `Portal`。只包 `Portal` 不包 `Provider` 会在运行时丢失挂载上下文。

## 列表与滚动

- `ScrollView` 必须有确定高度。父链任一环缺 `flex: 1` 都可能导致无法滚动或刷新控件异常。
- `LoadControl` 仅作为纵向 `ScrollView/ListView` 的 `loadControl`。
- `RefreshControl` 仅作为 `refreshControl`。
- 加载完成调用 `stopLoading()`；刷新完成调用 `stopRefreshing({result: true/false, animated: true/false})`。
- `InfiniteListView` 每行必须有高度；不等高使用 `configureRowHeight`。
- 快速滚动出现空白时，先评估 `limitedWindow`，再考虑换列表。
- 旧 `ListView` 不支持 `scrollTo`，不要把它套进依赖滚动定位的现有逻辑。

## 地图

- `initialRegion` 只在首帧生效；持续交互用 `region + onRegionChange`。
- `Region` 的 `zoom` 会覆盖 Delta；不要同时给互相矛盾的视野参数。
- 坐标系不要靠默认值猜：文档说明国内 Android 默认 BD09、iOS 默认 GCJ02，`coordinateType` 可显式指定 `BD09/GCJ02/WGS84`。
- `fitToSuppliedMarkers` 在 `componentDidMount` 直接调用可能触发性能问题，文档要求延迟；Android 的 `fitToCoordinates` 推荐在 `onLayout` 后调用。
- 自定义地图气泡：
  - RN 根 View 可能被横向拉伸到全屏。截图或计算锚点前先测量真实内容盒。
  - Bitmap 尺寸应裁到内容盒，锚点相对内容盒计算，不能拿被拉伸的 root 宽高算中心。
  - iOS 内容视图加入 annotation 后不要保留 `FlexibleWidth/FlexibleHeight`，否则可能布局回环放大。
  - 单点 fits 的 padding/inset 要保留最小可用视口，避免相机跌到全国级缩放。

## 视频与媒体

- `QVideo` 自定义播放按钮时设 `controls={false}`，同时自行处理暂停、结束、缓冲和错误状态。
- 全屏旋转需要 `QVideoControl` 包裹顶部/底部覆盖层。
- `QVideoPlayer` 是大客户端播放器，不要和一般视频容器混用。
- 视频压缩输出 `.mp4`，Android 不支持 H.265 输入；错误回调必须展示可恢复提示。

## 定位、权限与隐私

- 默认优先缓存定位；`forceLocation` 只在用户明确点击定位或地图定位时使用。
- 每次强制定位请求都要有业务 purpose，可停止时调用 `stopRequestByPurpose`。
- 权限拒绝、系统关闭、定位失败是三个不同状态，UI 文案和降级动作要分开。
- 相册、联系人、截屏、通知等能力先查 `QPermission`/客户端实际支持，再设计降级。

## 监听与清理

必须清理的常见订阅：

- `RCTDeviceEventEmitter.addListener`
- `QSendNotification.addNotification`
- `QAppState.addEventListener`
- `QBC.register`
- `QScreenshotShare.register*`

页面跳转不保证组件 `unmount`，需要按宿主生命周期和 `componentWillUnmount/useEffect cleanup` 双保险。广播名使用“部门-业务-功能”格式，且不要以 `qrn-` 开头。

## 埋点与网络

- `QAV.log` 已不建议；结构化事件优先 `QAV.componentLog`，普通消息用 `logMsg`。
- `QHotDogNetWork` 不使用显式 URL 时会走 App 配置地址；`serviceType` 和 `url` 不能都为空。
- `useCache=true` 必须提供 `cacheKey`，否则请求参数不完整。
- `QExceptionsManager.handleException` 只接受 `Error/String`；不要把任意对象直接传入。
- 分享、支付、二维码等 result API 都同时处理 success/fail/cancel，不能只处理成功。

## 图片与资源

- Qunar/QRN 的 Figma 图标和图片默认上传 CDN，业务代码引用 HTTPS 地址，避免把设计资源打进 bundle。
- Lottie 资源同样检查 CDN、缓存、失败回调和本地包体积；`lottieIndex` 必须与资源 key 一致。
- `ResizeImage` 只设置宽或高中的一个，另一端按原图比例计算。
