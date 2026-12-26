---
name: qrn-components
description: 在 QRN/React Native 工程中优先选型并接入 Qunar 内置组件、Q-DESIGN 组件、QRN 原生 API 与外部 UI 包；用于新增页面、改造组件，或准备编写自定义实现前。
metadata:
  captured_at: "2026-11-23"
  source: "https://ued.qunar.com/qrn/"
---

# QRN Components

目标是先复用去哪儿已有能力，再写业务代码。实现页面前先读项目现有依赖和同类页面；不要因为本文档列了组件就新增未使用的依赖。

`references/*-components.md` 和 `references/qrn-apis.md` 是选型目录，不是完整 API 手册。目录里的组件/API 名称链接到本地详情页；开始编码前必须读对应详情页，确认导入、属性、方法、事件、默认值、平台限制和代码示例。

## 选型顺序

1. **项目已有封装**：同一业务域已经有组件、主题适配、埋点或平台降级时，优先复用它。
2. **Q-DESIGN 业务 UI**：按钮、导航栏、弹窗、表单、标签、空态、Toast、Loading、浮层等，优先 `@qnpm/*`。
3. **QRN 原生能力**：地图、定位、相册、上传、分享、登录、权限、状态栏、原生列表等，优先 `qunar-react-native`。
4. **外部 UI 包**：只有 Q-DESIGN/QRN 没有等价能力，且工程已使用或明确接受新增依赖时，才用 `@qnpm/react-native-ui-*`。
5. **React Native 基础组件**：用于布局和简单展示；复杂交互先用前四层验证。
6. **自定义实现**：最后选择。自定义时仍应沿用现有设计令牌、图片走 CDN、兼容三端和低版本宿主。

Q-DESIGN 和 QRN 有重叠时，看任务重心：**视觉业务 UI 选 Q-DESIGN，宿主或原生桥能力选 QRN**。已有页面使用 QRN 旧组件时，不要顺手全量迁移；只在本需求涉及且风险可控时替换。

## 常用场景

| 场景 | 首选 | 说明 |
| --- | --- | --- |
| 导航栏 | `@qnpm/q-navbar` 的 `NavBar` | 支持 `blank/brand/ghost/crystal`、按钮配置和标题布局 |
| 主按钮 | `@qnpm/q-components` 的 `Button` | 支持 `normal/primary/ghost/dashed/warning`、尺寸、图标和渐变 |
| 页签 | `@qnpm/q-tab` 或 `@qnpm/q-animatedTab` | 普通页签用 `q-tab`；需要动画或更多菜单用 `q-animatedTab` |
| 弹窗 | `@qnpm/q-dialog` | 系统式提示用 `BasicsAlert`；复杂内容用 `CustomAlert` |
| 自定义浮层 | `@qnpm/q-popup-layer` + `@qnpm/qportal` | 需要完整动画、Portal 或手势浮层时用 `QPopupLayer` |
| 表单输入 | `@qnpm/q-textInput` / `q-numberInputer` | 输入框是受控组件；身份证/大写字母键盘仅在宿主版本满足时生效 |
| 日期/多列选择 | `@qnpm/qd-calendar` / `q-datepicker` / `q-scrollpicker` | 复杂日历优先 `qd-calendar`，旧 `@qnpm/q-calendar` 已迁移 |
| 筛选标签 | `@qnpm/q-tag` | 选中态由 `dataSource[].isSelected` 决定 |
| 图片预览 | `@qnpm/q-image-gallery` | 全屏轮播、手势缩放、小图预览 |
| 空态/Loading/Toast | `@qnpm/q-components` / `@qnpm/q-loading` | `QToast` 超过 20 个字改用弹窗；全屏 Loading 注意关闭时机 |
| 长列表 | QRN `InfiniteListView` / `ListView` | 先沿用工程现有列表；QRN 原生列表适合大数据量和 `loadControl` 场景 |
| 通用滚动/刷新 | QRN `ScrollView` + `RefreshControl` + `LoadControl` | 容器必须有确定高度；刷新/加载结束时手动调用 stop |
| 地图 | QRN `QMapView` + `QMapMarker` + `QMapCallout` | 坐标系、`initialRegion`、fit 和平台差异按参考文档处理 |
| 视频 | QRN `QVideo` / `QVideoPlayer` | 需要自定义播放层或用大客户端视频播放器时区分 |
| 相册/上传 | `CameraRoll` / `QChooseImage` / `FileUploader` | 先判断普通客户端能力与独立 SDK 能力 |
| 分享 | `QShare` 或 `@qnpm/qunar-react-native-sdk` 的 `Share/ShareView` | 大客户端用 `QShare`；独立 SDK 用后者 |
| 定位/权限/登录 | `QLocation` / `QPermission` / `QLoginManager` | 定位优先缓存；强制定位只放在用户明确触发的动作里 |

## 导入约定

QRN 2.0 起，基础 React/React Native 项继续从原包导入，只有 QRN 特有项从 `qunar-react-native` 导入：

```js
import React from 'react';
import { View, Text } from 'react-native';
import { ListView, QLocation } from 'qunar-react-native';
import { Button } from '@qnpm/q-components';
```

- Q-DESIGN 包按组件页给出的包名导入。文档示例里若使用 `/src`，以当前工程锁文件和已有用法为准。
- QRN 地图文档同时出现过默认导入和命名导入；接入前检查当前 `qunar-react-native` 实际导出和工程已有写法。
- `Share`、`ShareView` 来自独立 SDK `@qnpm/qunar-react-native-sdk`，不要从 `qunar-react-native` 猜导入。
- Q-DESIGN 安装源是 `http://npmrepo.corp.qunar.com`；不要改成公共 npm registry。

## 实施检查

1. 先查 `package.json`、锁文件和同类页面的 import/use，避免重复包装或新增未使用依赖。
2. 用 [QD 组件目录](references/qd-components.md)、[QRN 核心组件](references/qrn-core-components.md)、[API 目录](references/qrn-apis.md)、[外部组件](references/external-components.md) 锁定组件和包名。
3. 打开目录里对应组件的本地详情页，读取完整正文与代码示例。详情页位于 `references/details/{qd,qrn,apis,external}/`，并保留原始 UED 来源 URL。
4. 详情不足、页面缺失或安装包版本不一致时，先读当前工程类型/源码；仍无法确认时，按 [来源与维护](references/sources.md) 刷新对应 UED 页面，禁止凭经验猜 props 或 API。
5. 对照 [兼容性与陷阱](references/compatibility.md) 检查平台、宿主版本、受控状态、Provider 和监听清理。
6. 组件文档与本地类型/源码冲突时，以当前安装版本的类型、源码和运行结果为事实源，并把不一致记录到实现说明。
7. 新引入原生桥能力必须提供版本不满足时的降级；图片、动画和 Lottie 资源遵循项目现有 CDN 规范。

详情页由 UED 的 `#js-content` 按页面顺序生成：标题、段落、列表、表格、图片和代码块都内嵌在 `## 使用文档` 中。代码块使用 fenced Markdown，属性表保留为真正的 Markdown 表格。需要核对抓取覆盖、重建详情或刷新文档时，读 [来源与维护](references/sources.md)。

## 明确禁止

- 不要用 `react-native` 导入 QRN 特有组件或 API，也不要从 `qunar-react-native` 导入 React/React Native 基础项。
- 不要把受控组件当作内部自动维护状态；例如 `CheckBox`、`RadioBox`、`Select`、`Tag`、`Review`、`QTextInput`、`NumberInputer` 都需要业务更新 props。
- 不要给 `ScrollView` 未定高的父链直接塞刷新/加载逻辑；先修 `flex: 1` 和容器高度。
- 不要在未检查平台支持时使用 `QTextureMapView`、`QExpose`、`QAppState`、`MapUtils`、`QAppStoreReview`。
- 不要只为“统一”就重写已有稳定页面；先证明新组件在版本、设计、交互和回归上更安全。
