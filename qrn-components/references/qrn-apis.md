# QRN API 目录

来源：`https://ued.qunar.com/qrn/api/index.html`，抓取日期 2026-11-23。除注明独立 SDK 或 `RCTDeviceEventEmitter` 外，均从 `qunar-react-native` 导入。页面标注的版本是能力门槛，不是建议版本；接入前仍要核对当前宿主。

本页用于按能力定位 API。点击 API 名进入本地详情页，查看完整方法签名、参数/返回结构、平台门槛和原始代码示例。

## 基础设备、数据与上传

| API | 能力 | 关键调用 | 平台/版本与约束 |
| --- | --- | --- | --- |
| [AppInfo](details/apis/appinfo.md) | App 信息 | `AppInfo.getInfo(callback)` | 获取 `vid/pid/cid/uid/sid/gid/scheme/qrn_version/uuid/userId/idfa/fp` 等；QRN 4.0.2 |
| [CameraRoll](details/apis/cameraroll.md) | 相册、拍照、保存 | `getPhotoGroups`、`getPhotosFromGroup`、`takePhotoAndSave`、`takePhoto({saveToPhotoAlbum})` | 新 `takePhoto` 需较新宿主；权限失败走错误回调 |
| [CookieManager](details/apis/cookiemanager.md) | Cookie 读写删 | `getCookieForKey`、`setCookie`、`removeCookieForKey`、`removeCookie`、`syncCookie` | Cookie 至少含 `key/domain/value`；`syncCookie` 用于强实时场景 |
| [DeviceInfo](details/apis/deviceinfo.md) | 设备与 App 信息 | 属性读取；推荐 `DeviceInfo.getInfo` | `uid/sid/gid/uuid/userId/idfa` 会随状态变化；`splitSupported/isActivityEmbedded` 渲染时读取，不要长期缓存 |
| [EventEmitter](details/apis/eventemitter.md) | Native 事件监听 | `RCTDeviceEventEmitter.addListener`、`once`、`remove` | 从 `RCTDeviceEventEmitter` 导入；订阅必须在卸载时清理 |
| [FileUploader](details/apis/fileuploader.md) | 文件/视频上传 | `uploadFile(fileUri, options, success, fail)` | `serverAddress`、`fileType` 必填；图片支持 `maxWidth/maxHeight/quality` |
| [ImageUploader](details/apis/imageuploader.md) | 图片上传 | `uploadImage(imageUri, options, success, fail)` | `imageUri` 可来自 CameraRoll；上传参数含 `serverAddress/serverParams/fileKey/timeout` |
| [MapUtils](details/apis/maputils.md) | 坐标转换、地理信息、导航、路径规划 | `translate`、`getLocation`、`goNavigation`、`calculateRoute` | 文档标注 Android 暂不支持；在 iOS 使用前仍核对当前宿主 |
| [MeasureText](details/apis/measuretext.md) | 文本高度测量 | `MeasureText.heights({texts,widths,fontSizes,fontFamilies,textPaddings})` | 返回 Promise；宽度是实际行宽，不能拿屏宽直接替代 |
| [VideoCompresser](details/apis/videocompresser.md) | 视频压缩 | `compressVideo(originFileUri, success, fail)` | 只提供中等画质压缩，输出 `.mp4`；Android 不支持 H.265 输入 |
| [StatusBar](details/apis/statusbar.md) | 状态栏控制 | `setHidden`、Android `setColor/setTranslucent`、iOS `setStyle('light/default')` | 仅支持 QRN 统一封装的 `QRCTViewController` 或 Activity |

## 页面、通知与交互

| API | 能力 | 关键调用 | 平台/版本与约束 |
| --- | --- | --- | --- |
| [QAppState](details/apis/qappstate.md) | 前后台监听 | `QAppState.addEventListener('change', handler)`、`removeEventListener` | Android only；iOS 用 RN `AppState`；页面跳转不保证 unmount，必须手动移除 |
| [QChooseContact](details/apis/qchoosecontact.md) | 选择联系人 | `QChooseContact.chooseContact(callback)` | 联系人权限和返回结构走客户端配置 |
| [QPInfoManager](details/apis/qpinfomanager.md) | QP 包信息 | 查询 QP 版本、自定义版本号等 | 业务版本号能力有单独 QRN 门槛；不要假设所有字段在所有宿主存在 |
| [QSendNotification](details/apis/qsendnotification.md) | Native/H5/RN 广播 | `sendNotification`、`addNotification`、`removeNotification` | `name` 使用“部门-业务-功能”，如 `flight-booking-detail`，且不能以 `qrn-` 开头；必须移除订阅 |
| [StatusBar](details/apis/statusbar.md) | 状态栏显隐/颜色 | `setHidden`、`setColor`、`setTranslucent`、`setStyle` | Android/iOS 方法不同；见上表 |
| [Toast](details/apis/toast.md) | 轻提示 | `Toast.show(message, duration, offset)` | 旧 QRN Toast；需要设计系统样式时用 QD `QToast` |
| [NativeNavigator](details/apis/qrctnativenavigator.md) | 页面堆栈 | `NativeNavigator.getPageStacks(callback)` | 非 RN 页返回 Activity/VC，RN 页附带 `hybridId/moduleName` |
| [QScreenshotShare](details/apis/qscreenshotshare.md) | 截屏分享与反馈 | `register`、`unregister`、`screenshotAndShare`、`registerScreenshotListenerDirect` | 页面卸载时 `unregister`；预览/仅保存等能力按页面实际版本判断 |
| [Share](details/apis/share.md) | 独立客户端底层分享 | 分享类型常量与分享方法 | 从 `@qnpm/qunar-react-native-sdk` 导入；大客户端不要用它替代 `QShare` |

## 登录、权限、定位与风控

| API | 能力 | 关键调用 | 平台/版本与约束 |
| --- | --- | --- | --- |
| [QLocation](details/apis/qlocation.md) | 定位、当前城市、坐标城市 | `getCacheLocation`、`requestCurrentLocation`、`newRequestCurrentLocation`、`requestCurrentCity`、`requestCityInfoWithLocation` | 默认优先缓存；强制定位只放用户明确点击或地图定位；请求按 purpose 停止 |
| [QLoginManager](details/apis/qloginmanager.md) | 登录状态与登录 | `getLoginInfo`、`login`、`loginWithParam` | 业务来源和 origin 放 `extData`；未登录先判状态再跳登录 |
| [QPermission](details/apis/qpermission.md) | 权限检测/打开 | `checkPermission`、`openPermission`，当前支持通知权限 | 文档当前只列出通知权限；不要据此假设定位/相机权限都有统一桥 |
| [QRiskControlInfo](details/apis/qriskcontrolinfo.md) | 风控信息 | `getRiskControlInfo(success)` | 风控数据字段以客户端当前返回为准，不要伪造默认值 |
| [QUti](details/apis/quti.md) | 风控加签 | `QUti` 加签接口 | `msg` 为 JSON Object；服务端验签规则需同步 |
| [QCVParam](details/apis/qcvparam.md) | CV 参数 | `getCVParam({t}, success, fail)` | 入参至少含 `t`；返回 `vParam/cParam` |

## 网络、错误、ABTest 与性能

| API | 能力 | 关键调用 | 平台/版本与约束 |
| --- | --- | --- | --- |
| [QHotDogNetWork](details/apis/qhotdognetwork.md) | 大客户端 HotDog 网络请求 | `postRequest(param)`、`cancelNetWorkTask(requestID)` | `serviceType` 与 `url` 不能同时为空；`useCache=true` 时 `cacheKey` 必填；支持 timeout/version/signature |
| [QExceptionsManager](details/apis/qexceptionsmanager.md) | APM 主动上报 | `handleException(error, fatal)` | 仅接受 `Error/String`；`fatal` 区分崩溃与普通错误 |
| [QABTest](details/apis/qabtest.md) | ABTest 策略 | `abTest(abId, simpleName, success, fail)` | 返回 `ab_type/ab_achieve`；实验 ID 与来源名必须可追踪 |
| [QAPMHelper](details/apis/qapmhelper.md) | View 渲染数据收集 | `updatePageName` 等 | `updatePageName` 要在页面根组件 constructor 中调用 |
| [QLoadManager](details/apis/qloadmanager.md) | 预加载 QRN 实例 | 文档正文出现 `QPInfoManager.preloadBridge(hybridId, success, fail)` | 文档标题与调用名有历史不一致，接入前核对当前包源码 |
| [QLoadingManager](details/apis/qloadingmanager.md) | 客户端统一样式 Loading | `startLoadingView` 等 | `loadview=auto` 自动关闭；`hold` 时业务需在 500ms 内接管，否则客户端自动关闭 |

## 分享、支付、问卷与内容

| API | 能力 | 关键调用 | 平台/版本与约束 |
| --- | --- | --- | --- |
| [QShare](details/apis/qshare.md) | 大客户端分享 | `doShare`、`wechatShare` | 大客户端使用；支持通用参数和渠道覆盖，微信小程序分享字段需按平台要求 |
| [Share](details/apis/share.md) | 独立 SDK 分享类型 | 微信朋友圈/好友、微博等底层分享 | 从 `@qnpm/qunar-react-native-sdk` 导入；现成 UI 用 ShareView |
| [Pay](details/apis/pay.md) | 拉起支付中台 | `Pay.middlePay(url, payResultCallback, failCallback)` | `url` 必传；QRN 5.6.1 |
| [QUrs](details/apis/qurs.md) | 嵌入式问卷 | `getUrs`、展示与提交问卷 | 请求参数需 `bizName/from/pageId/traceId/extMap`；频控依赖 `uniqueId` 时业务必须提供 |
| [QUELog](details/apis/quelog.md) | 客户端字符串埋点 | `log(messages[])`、`logOrigin(message)` | 多条日志用 `*` 连接；结构化埋点优先 `QAV` |
| [QAV](details/apis/qav.md) | 客户端埋点 | `componentLog(data)`、`logMsg(message)` | `log` 已不建议；结构化事件优先 `componentLog`，按需传采样配置 |
| [QBC](details/apis/qbc.md) | 行为中心订阅与推理 | `init`、`infer`、`register`、`notify*`、`destroy` | 普通端才 `init`；`register` 返回取消函数，组件卸载必须调用 |
| [QScreenshotShare](details/apis/qscreenshotshare.md) | 截屏内容/反馈 | 注册监听与主动分享 | 与截屏隐私、相册权限、反馈 scheme 强相关 |
| [QSiteLetterManager](details/apis/qsiteletter.md) | 站内信 | `startSiteLetterAuto(param, pageName, ...)` | `pageName` 必须与当前 Activity/页面一致 |

## 大客户端扩展

| API | 能力 | 关键调用 | 平台/版本与约束 |
| --- | --- | --- | --- |
| [QApp](details/apis/qapp.md) | App 重启 | `QApp.restart()` | QRN 8.0.10；Android 部分机型无法重新拉起，iOS 只能关闭不能启动 |
| [QApolloCouponManager](details/apis/qapollocouponmanager.md) | 阿波罗弹窗 | `showLuckMoneyPage(data)` | 文档说明已迁移到 `qrn-js`；接入前确认当前工程消费方式 |
| [QAppStoreReview](details/apis/qappstorereview.md) | iOS 好评 | `appStoreReview(success, fail)` | iOS only；系统组件超过 3 次后走自定义组件 |
| [QBarcode](details/apis/qbarcode.md) | 条形码展示 | `showBarCode(param, success, fail)` | QRN 8.0.10；支持 harmony 50000120；参数当前为 `{content}` |
| [QChooseImage](details/apis/qchooseimage.md) | 可视化多选图片 | `chooseImage(param, success, error)` | `count` 限制数量；可配置缩略图；返回 `localImgs[].id` |
| [QCommonConfig](details/apis/qcommonconfig.md) | 个性化推荐开关 | `getPersonalConfig` / 设置接口 | 设置前先读取，避免覆盖用户选择 |
| [QExpose](details/apis/qexpose.md) | 业务接管曝光 | `takeOverExpose`、`startExposeIfRenderEnd` | Android only，iOS 不支持 |
| [QMiniProgram](details/apis/qminiprogram.md) | 打开小程序 | `launchMiniProgram(param, callback)` | 文档标题有误写“定位信息”，实际能力是打开小程序 |
| [QPushAlertManager](details/apis/qpushalertmanager.md) | 引导 Push 弹窗 | `pushGuideView({imgUrl,type,businessType,origin,success,fail})` | `type: 0` 中间弹窗，`1` 底部弹窗 |
| [QSchemeForResult](details/apis/qschemeforresult.md) | Scheme 获取回执 | `schemeForResult(url, readableMap, adrToken, callback)` | `url` 必传；Android token 与阅读态参数要按业务协议传 |
| [QVibration](details/apis/qvibration.md) | 设备振动 | `vibrate({duration})` | QRN 7.1.16；先判断能力，不是所有设备都可感知 |

## 使用原则

- 原生桥 API 先做能力存在性和最低版本判断；`typeof api?.method === 'function'` 只能证明导出，不能证明宿主行为满足业务。
- 所有监听、请求、截屏监听和广播必须有卸载路径。
- 上传、定位、相册、联系人属于敏感能力；只在用户动作或明确业务场景触发，并准备拒绝权限时的降级 UI。
- 精确参数表以对应官方子页和当前安装包类型为准；本目录用于先锁定 API，不替代源码核对。
