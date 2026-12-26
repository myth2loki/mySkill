# QRN 核心组件

来源：`https://ued.qunar.com/qrn/component/index.html`，抓取日期 2026-11-23。除特别注明外，组件从 `qunar-react-native` 导入；基础 `Image` 仍从 `react-native` 导入。

本页用于快速选型。点击组件名进入本地详情页，查看完整属性、事件、方法、默认值和原始代码示例。

## 按钮、勾选与基础展示

| 组件 | 用途 | 关键 API | 约束 |
| --- | --- | --- | --- |
| [Button](details/qrn/button.md) | 旧版通用按钮 | `text`、`activedText`、`disabledText`、`disabled`、`numberOfLines`、`onPress/onLongPress/onPressIn/onPressOut` | `style/textStyle/activedStyle/disabledStyle` 与默认样式 merge；有新 Q-DESIGN 依赖时优先 QD Button |
| [Checked](details/qrn/checked.md) | 勾选框 | `checked`、`onChange` | 受控组件，内部点击不直接改状态 |
| [Image](details/qrn/image.md) | 图片/GIF/WebP 动图 | 直接使用 RN `Image` 的 `source` 和 `animated` | 从 `react-native` 导入，不是从 `qunar-react-native` |
| [QLinearGradient](details/qrn/qlineargradient.md) | 渐变 View | `colors` 至少两种；方向/起止位置按页面文档 | 复杂背景先看现有主题或 QD 方案，不要重复造渐变层 |
| [QSlider](details/qrn/slider.md) | 单值或范围滑块 | `value`、`minimunValue`、`maximunValue` | 非受控；业务需要时自行同步值。属性拼写是 `minimunValue/maximunValue` |
| [ProgressView](details/qrn/progressview.md) | 进度条 | `progressTintColor`、`trackTintColor` | 仅适合线性进度，不替代 Loading |
| [Switch](details/qrn/switch.md) | 通用开关 | `value`、`onValueChange` | 受控组件；回调中更新 `value` |
| [Radio](details/qrn/radio.md) | 单选圆点 | `checked`、`onChange` | 受控组件 |
| [Picker](details/qrn/picker.md) | 通用滚动选择 | `Picker.Item`、`selectedValue`、`onValueChange` | 受控；跨端视觉统一 |
| [TimePicker](details/qrn/timepicker.md) | 日期/时间选择 | `date`、`onDateChange` | 受控组件；日期组件新需求优先评估 QD DatePicker/Calendar |

## Loading 与状态

| 组件 | 用途 | 关键 API | 约束 |
| --- | --- | --- | --- |
| [Loading](details/qrn/loading.md) | 旋转 Loading | `content` | 轻量加载；全屏或设计系统场景优先 QD Loading |
| [QLoading](details/qrn/qloading.md) | 大客户端骆驼 Loading | `text`、`hideText`，文本支持富文本 | 依赖大客户端能力；普通独立 SDK 先确认宿主支持 |
| [QLoadingError](details/qrn/qloadingerror.md) | 骆驼加载失败 | `onPress` 重试、`buttonText`、`buttonTextStyle`、`buttonStyle` | `onPress` 必须有可恢复动作 |
| [Modal](details/qrn/modal.md) | 模态弹层 | `visible`、位置和动画属性 | 旧通用弹层；确认/复杂弹窗优先 QD Dialog/PopupLayer |

## 列表与滚动

| 组件 | 用途 | 关键 API | 约束 |
| --- | --- | --- | --- |
| [ListView](details/qrn/listview.md) | QRN 高效列表 | `ListView.DataSource`、`dataSource`、`renderRow`、`initialListSize`、`pageSize`、`renderStaticHeader/Footer`、`scrollRenderAheadDistance` | 暂不支持 `scrollTo`；大数据量优先 `InfiniteListView` |
| [InfiniteListView](details/qrn/infinitelistview.md) | 大数据的无限缓存列表 | 与 `ListView` 类似；`configureRowHeight`、`limitedWindow`、`onEndReached` | 每行必须有可确定高度；不等高用 `configureRowHeight`；快速滚动开 `limitedWindow` |
| [ScrollView](details/qrn/scrollview.md) | QRN 滚动容器 | `horizontal`、`pagingEnabled`、`refreshControl`、`loadControl` | 必须有确定高度；父链漏 `flex: 1` 是常见故障；刷新/加载仅支持纵向 |
| [LoadControl](details/qrn/loadcontrol.md) | 上拉加载状态 | `onLoad`、`noMore`、`noticeContent`、`loadingContent`、`noMoreContent` | 作为 `ScrollView/ListView` 的 `loadControl`；进入 Loading 后调用实例 `stopLoading()` |
| [RefreshControl](details/qrn/refreshcontrol.md) | 下拉刷新状态 | `onRefresh`、`PULLSTART/PULLCONTINUE/REFRESHING/SUCCESS/FAIL` | 结束后调用 `stopRefreshing({result, animated})` |

选择建议：

- 已有工程使用 `FlatList` 且运行稳定时，不因本目录存在 `ListView` 就全量替换。
- 新增长列表且明确依赖 QRN 原生缓存、`loadControl`、不等高配置时，优先 `InfiniteListView`。
- `scrollTo`、复杂分页、SectionList 能力必须先核对当前 QRN 版本，文档的旧列表 API 不等同于现代 RN。

## Tab 与底部栏

| 组件 | 用途 | 关键 API | 约束 |
| --- | --- | --- | --- |
| [Tab](details/qrn/tab.md) | iOS 风格分段控件 | `values`、`onChange`、`onPress` | 非受控；业务需要跨端品牌页签时优先 QD `q-tab/q-animatedTab` |
| [TabBar](details/qrn/tabbar.md) | 底部标签栏容器 | 子项使用 `TabBar.Item` | 子项通常以数组渲染；样式和选中态要与现有路由一致 |
| [TabBarItem](details/qrn/tabbaritem.md) | 单个底部标签 | `TabBar.item`、图标/标题/选中态属性 | 每一项必须有稳定 `key`；不要用会变化的业务状态拼 key |

## 地图

先读三个 API 页：

- [QMapView API](details/qrn/qmapview-qmapview-api.md)
- [QMapMarker API](details/qrn/qmapview-qmapmarker-api.md)
- [QMapCallout API](details/qrn/qmapview-qmapcallout-api.md)

| 组件 | 用途 | 关键 API | 约束 |
| --- | --- | --- | --- |
| [QMapView](details/qrn/qmapview-qmapview.md) | 地图、Marker、InfoWindow 和路径 | `initialRegion`、`region`、`showsUserLocation`、`onMapReady`、`onRegionChange`、`fitToSuppliedMarkers`、`fitToCoordinates`、`drawRoute` | `initialRegion` 只首帧生效；`region` 受控；`zoom` 设置后忽略 Delta；坐标系国内两端默认不同，必须显式确认 |
| QMapMarker | 地图气泡/标注点 | `coordinate`、`title`、`description`、`image`、`flat`、子 `QMapCallout` | 自定义气泡优先检查真实内容盒尺寸和锚点；不要让 RN 子 View 被横向拉伸 |
| QMapCallout | 自定义气泡内容 | `tooltip`、`onPress` | `tooltip=false` 使用默认气泡；`true` 完全由子 View 渲染 |
| [QTextureMapView](details/qrn/qtexturemapview.md) | Android 纹理地图 | QRN 5.0.8 / Android 60001409；`initRegion`、`region`、`onRegionChange` | iOS 不支持；只在 Android 明确需要 TextureView 时使用 |

地图常用方法：

- `animateToRegion(region, duration)`、`animateToCoordinate(coordinate, duration)`
- `fitToSuppliedMarkers(markerIDs, {animated})`
- `fitToCoordinates(coordinates, {edgePadding, animated})`
- `drawRoute(start, end, options)`、`clearAllRoutes()`
- `pointForCoordinate(coordinate)` 返回 Promise

## 视频与分享

| 组件 | 用途 | 关键 API | 约束 |
| --- | --- | --- | --- |
| [QVideo](details/qrn/qvideo.md) | 通用视频播放器 | `source`、`controls`、`paused`、`muted`、`volume`、`repeat`、`rate`、`ignoreSilentSwitch`、`onProgress/onEnd/onError` | 自定义控制层需 `controls={false}`；全屏旋转需配 `QVideoControl`，依赖 QRN 6.4.9 / iOS 80011334 |
| [QVideoPlayer](details/qrn/qvideoplayer.md) | 大客户端视频播放器 | `source`、`paused`、`showCancel`、`onCancel`、`onSeek`、`onEnd` | iOS 缩略图策略 `thumbnailUseMode` 需 iOS 80011328 |
| [ShareView](details/qrn/shareview.md) | 现成分享弹窗 | `visible`、`shareParam`、`shareTypes`、`onShow/onHide` | 独立 SDK：`@qnpm/qunar-react-native-sdk`；`shareParam` 必传 |

大客户端直接分享 API 见 [QShare](https://ued.qunar.com/qrn/api/QShare.html)；独立客户端底层分享见 [Share](https://ued.qunar.com/qrn/api/Share.html)。
