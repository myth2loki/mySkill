# 项目模式参考

各前端技术栈的常见设计模式，用于在信息缺失时推断合理的实现方案。

## H5 活动页（@qnpm/react-qunar）

### 常见模式
- **强登门禁**：`user.checkLoginSync()` / `user.login()`
- **挽留弹窗**：横滑检测（touchstart/touchend 计算 deltaX）
- **半浮层**：固定定位 overlay，点击遮罩关闭
- **实名认证**：`authenticateUrl` props 配置，区分 APP/小程序跳转
- **CMS 配置**：通过 `props.xxx` 注入运营配置项
- **图片热区**：`cms-image-hot` skill，百分比坐标定位

### 典型目录结构
```
src/
├── index.js          # 主组件
├── index.scss
├── constants.js      # 常量
├── utils.js          # 工具函数
└── components/       # 子组件
    ├── PageA/
    ├── PageB/
    └── OverlayX/
```

### 典型 State
```javascript
{
  loading: false,
  pageStatus: '',      // 页面主状态
  showOverlay: false,  // 浮层开关
  data: {},            // 接口数据
}
```

## React Native

### 常见模式
- **TurboModule**：Native 模块桥接
- **Package 注册**：`createNativeModules` + `createViewManagers`
- **Props 传递**：通过 `ViewManager` 的 `@ReactProp`
- **事件发射**：`reactContext.getJSModule(RCTEventEmitter.class).receiveEvent()`

### 典型目录结构
```
android/src/main/java/com/xxx/
├── XXXPackage.kt
├── XXXModule.kt
└── XXXViewManager.kt
```

## 微信小程序

### 常见模式
- **Page 生命周期**：`onLoad`、`onShow`、`onReady`、`onHide`、`onUnload`
- **Component 数据流**：`properties` → `data` → `setData`
- **路由跳转**：`wx.navigateTo`、`wx.redirectTo`、`wx.reLaunch`
- **登录态**：`wx.login` + `wx.getUserInfo`

### 典型目录结构
```
pages/
├── pageA/
│   ├── index.js
│   ├── index.wxml
│   ├── index.wxss
│   └── index.json
components/
└── compX/
```

## 鸿蒙 ArkTS

### 常见模式
- **Package**：`RNPackage` 子类，注册 Module 和 View
- **TurboModule**：`UITurboModule` 子类，实现 Spec 接口
- **View 组件**：`@Component` struct，使用 `DescriptorWrapper` 管理 props
- **状态管理**：`@State`、`@Watch`、`@Prop`、`@Link`
- **Codegen**：运行 `codegen-harmony` 生成类型定义

### 类型映射
| Java/Kotlin | ArkTS |
|---|---|
| String | string |
| Int/Double/Float | number |
| Boolean | boolean |
| Array&lt;T&gt; | Array&lt;T&gt; |
| Map&lt;String, Any&gt; | Record&lt;string, ESObject&gt; |
| ReadableArray | Array&lt;ESObject&gt; |
| ReadableMap | ESObject / Record&lt;string, ESObject&gt; |
| Promise | callback / Promise |

### 典型目录结构
```
src/main/ets/qrn/
├── XXXPackage.ets
├── turbomodule/
│   └── XXXModule.ets
└── customView/
    └── XXXView.ets
```

## BFF / Node

### 常见模式
- **Controller-Service-DAO 分层**
- **中间件**：鉴权、日志、错误处理
- **路由**：RESTful API 设计
- **数据校验**：Joi / Yup / class-validator

### 典型目录结构
```
src/
├── controller/
├── service/
├── dao/
├── middleware/
├── router/
└── model/
```
