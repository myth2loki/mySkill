# Android 代码约定（MVP 结构 + 编码规范）

前端为 Android 时，生成 layout / Activity / Fragment / Presenter 前先读本文件。**工程里已有的同构页面优先级高于本文件**：先看目标模块现有页面怎么写，跟着写；本文件用于工程里没有先例、或先例本身不合规时兜底。

本文件是自包含的，不引用任何外部规则插件。


## 一、MVP 结构

### 1.1 目录

```
<模块>/src/main/java/<包名>/module/<页面名>/
├── view/
│   ├── I<页面>View.java      # 继承 IBaseView
│   └── <页面>Activity.java   # 继承 BaseActivity，实现 I<页面>View
└── presenter/
    └── <页面>Presenter.java  # 继承 BasePresenter<I<页面>View>
```

### 1.2 三件套职责

| 角色 | 职责 | 禁止 |
|------|------|------|
| Activity / Fragment | 承载布局、控件初始化、把用户操作转给 Presenter | 写业务判断、直接调接口、自己 `setContentView` |
| View 接口 | 只声明「界面要变成什么样」的方法，如 `showLoading()`、`renderData(...)` | 出现业务实体之外的参数、返回值 |
| Presenter | 取数、状态机、决定何时回调 View | 持有 `Context` / `View` / `Activity` 引用 |

### 1.3 基类依赖

工程能找到 `com.yw.common.activity.BaseActivity` 时按本节写；找不到就按 1.6 的通用写法。

- Activity 继承 `BaseActivity<I<页面>View, <页面>Presenter>` 并实现该 View 接口
- 必须实现 `getContentViewLayoutId()`（返回 layout id）与 `bindPresenter()`（返回 Presenter 实例）
- 控件初始化放 `initView()`，数据和默认状态放 `initData()`
- 不要在 `onCreate` 里自己调 `setContentView`

### 1.4 回调 View 的唯一写法

```java
// 正确
ifViewAttached(view -> view.renderData(list));

// 错误：isViewAttached() / getView() 已过时，禁止使用
if (isViewAttached()) {
    getView().renderData(list);
}
```

不依赖 View 的语句（登录态判断、持久化、埋点）放在 `ifViewAttached` 外面，否则 View 销毁时会一起被跳过。

### 1.5 注册

`AndroidManifest.xml` 里写完整相对类名：

```xml
<activity android:name=".module.loginui.view.LoginUiActivity" />
```

### 1.6 通用 MVP 写法（工程没有 MVP 基类时）

- 页面类自己持有 `Presenter` 实例，`onCreate` 里创建、`onDestroy` 里置空
- View 接口用一个内部回调或接口文件，页面类实现它
- Presenter 通过构造传入 View 接口，方法内部先判空再回调
- 不引入新框架、不生成 DI 注解，除非用户明确要求


## 二、编码规范

### 2.1 命名

| 对象 | 规则 | 示例 |
|------|------|------|
| 类 | UpperCamelCase，业务语义完整 | `LoginV2Activity` |
| 接口 | `I` + 类名 | `ILoginV2View` |
| 方法 | lowerCamelCase，动词开头 | `loadUserInfo()` |
| 常量 | UPPER_SNAKE_CASE | `MAX_RETRY_COUNT` |
| 布局 | `activity_<页面>` / `fragment_<页面>` / `layout_<页面>_<区块>` | `activity_desktop_v2` |
| 控件 id | 类型前缀 + 语义：`tv_` `iv_` `btn_` `et_` `rv_` `fl_` `ll_` | `btn_end_meter` |
| 资源 | `[a-z][a-z0-9_]*`，与切图文件名一致 | `btn_card_normal` |
| 文案 key | 英文蛇形，带页面前缀 | `app_design_title` |

已有页面再出一版时，类与布局沿用旧名加 `V2`，子布局 `layout_<页面>_v2_*`，Presenter 与 View 接口同样加 `V2`；切图文件名不加 `V2`。

### 2.2 注释

- 类头写职责一句话，不写「作者 / 日期 / 版本」这类流水信息
- 公开方法写「做什么 + 参数含义 + 副作用」，私有方法能从名字看懂的省略
- 复杂判断、坐标换算、临时规避写行内注释说明**为什么**
- **不写修复注释**（`// fix bug`、`// 修改于 xx`），新页面不是修 bug
- 注释用中文，与工程现有风格一致

### 2.3 日志

- 统一用工程已有的日志封装（能引用到 `CLog` 就用 `CLog`），不直接用 `System.out` / `printStackTrace`
- 只在关键节点打：页面创建、参数确认、门禁通过、生成完成、失败分支
- 不打循环体内的日志，不打整段 JSON
- 失败分支必须打日志并带上失败原因，不吞异常

### 2.4 多语言

- 页面源文件里**不出现给用户看的汉字**，一律 `@string/<key>`
- key 追加到工程已有的每一份 `strings.xml`，不删已有条目
- 新增 key 时同步补齐所有已有语言，缺失的语言由 Agent 翻译后写入

### 2.5 文件格式

- UTF-8 无 BOM
- 换行 CRLF（与 Android 工程默认一致）
- 缩进 4 空格，不用 Tab
- 一行一条语句，单个方法不超过一屏
