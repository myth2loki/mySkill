# Q-DESIGN 组件目录

来源：`https://ued.qunar.com/qrn/q-design-components/`，抓取日期 2026-11-23。Q-DESIGN 组件统一使用 Qunar 内部源安装；新增依赖前先核对工程锁文件。

本页用于快速选型。点击组件名进入本地详情页，查看完整属性表、默认值、限制和原始代码示例。

## 基础展示与操作

| 组件 | 包与导入 | 适用场景 | 关键约束 |
| --- | --- | --- | --- |
| [Button](details/qd/button.md) | `@qnpm/q-components` → `{ Button }` | 主/次/线框按钮、带图标或渐变按钮 | `type: normal/primary/ghost/dashed/warning`；`outline`；`shape: capsule/fillet/circle`；`customStyle` 控制有限样式 |
| [Bubble](details/qd/bubble.md) | `@qnpm/q-components` → `{ Bubble }` | 气泡标签、三角指向提示 | `type` 决定方向；`anglePosition` 仅对带三角的类型生效；边框样式只稳定支持 `left/right/notice` |
| [Label](details/qd/label.md) | `@qnpm/q-components` → `{ Label }` | 填充、描边、角标类标签 | 通过 `type`、`fillType` 选择预设；优先设计令牌，不要逐像素硬改 |
| [Tag](details/qd/tag.md) | `@qnpm/q-tag/src` → `Tag` | 单选/多选筛选标签 | `dataSource: {title, isSelected}[]`；`onClickItem(index, title)`；组件不自行改选中态 |
| [NoticeItem](details/qd/noticeitem.md) | `@qnpm/q-components` → `{ NoticeItem }` | 图标 + 文案 + 右上角角标 | `topNode`、`text` 必传；`size: normal/small`；`showNotice/noticeText` 控制角标 |
| [Card](details/qd/card.md) | `@qnpm/q-design-card` → `{ Card }` | 业务卡片容器 | `radius` 预设、`shadow` 复用 Shadow 级别；`size` 不支持百分比 |
| [Shadow](details/qd/shadow.md) | `@qnpm/q-shadow` → `{ Shadow }` | 通用预设阴影 | `shadow1..shadow4`；低版本 Android 无阴影，iOS 上下阴影可能退化 |
| [ResizeImage](details/qd/resizeimage.md) | `@qnpm/q-resize-image` → `ResizeImage` | 按原图比例自适应图片 | 只传 `width` 或 `height`；`uri` 必传；倍图用 `scale` |

## 表单与选择

| 组件 | 包与导入 | 适用场景 | 关键约束 |
| --- | --- | --- | --- |
| [CheckBox](details/qd/checkbox.md) | `@qnpm/q-components/src` → `{ CheckBox }` | 复选、标签式复选 | 受控：业务更新 `selected`；`onPress(status)` 返回点击前状态 |
| [RadioBox](details/qd/radiobox.md) | `@qnpm/q-components` → `{ RadioBox }` | 单选圆点 | 受控；`type: base/radio`；`onPress(status)` 返回点击前状态 |
| [Select](details/qd/select.md) | `@qnpm/q-components` → `{ Select }` | 列表式/标签式单选 | 受控：`selectedIndex`；`selectItem` 更新状态；`disableIndexs` 传索引 |
| [QTextInput](details/qd/textinput.md) | `@qnpm/q-textInput` → `QTextInput` | 普通输入、身份证键盘、数字大写字母键盘 | 受控 `value`；原生键盘要求 QRN 4.5.4 / iOS 80011230 / Android 60001357；旧宿主应降级 RN `TextInput` |
| [NumberInputer](details/qd/numberinputer.md) | `@qnpm/q-numberInputer/src` → `NumberInputer` | 数量增减 + 键盘输入 | `value` 是 string 且受控；回调区分 `status/value/typing`；`minValue/maxValue` 有边界处理 |
| [Review](details/qd/review.md) | `@qnpm/q-review` → `Review` | 星级、骆驼、NPS 和自定义评分 | 受控：`score` 必传；`onClickItem(score, prevScore)` 更新状态；自定义类型不支持 NPS |
| [DatePicker](details/qd/datepicker.md) | `@qnpm/q-datepicker` → `{ DatePicker }` | 单个日期弹层 | `initDate/minDate/maxDate` 用 `YYYY-MM-DD`；完成回调文档写作 `onComplate`，接入时核对当前版本源码 |
| [Calendar](details/qd/calendar.md) | `@qnpm/qd-calendar` → `{ FloatCalendar, FullScreenCalendar }` | 单选/范围/多选日历、节假日和价格数据 | 旧 `@qnpm/q-calendar` 已迁移；浮层日历依赖 `@qnpm/qportal` 的 `Provider`；模式 `single/range/multi` |
| [ScrollPicker](details/qd/scrollpicker.md) | `@qnpm/q-scrollpicker` → `{ ScrollPicker }` | 多列滚轮选择 | `list` 是二维数组；`value` 长度与列数一致；`proportion` 长度与数据源一致 |

## 导航、页签与底部栏

| 组件 | 包与导入 | 适用场景 | 关键约束 |
| --- | --- | --- | --- |
| [NavBar](details/qd/navbar.md) | `@qnpm/q-navbar` → `NavBar` | 页面导航栏 | `title` 支持对象或 ReactElement；单行标题居中，多行标题左右各保留 20；`adaptNotch` 控制刘海适配 |
| [Tab](details/qd/tab.md) | `@qnpm/q-tab` → `Tab` | 横向页签、滑块、底线 | `itemList` 必传；`selectedIndex` 受控；默认高度 44 不可直接改 |
| [AnimatedTab](details/qd/animatedtab.md) | `@qnpm/q-animatedTab` → `AnimatedTab` | 动画页签、横向溢出“更多” | `selectedIndex` 半受控；溢出且传 `onClickMoreItem` 时才显示更多 |
| [Bottombar](details/qd/bottombar.md) | `@qnpm/q-bottombar` → `BottomBar` | 页面底部操作栏 | `data` 为 `NoticeItem` 数据；`activeIndex` 受控；`onClick` 更新状态 |

## 弹层、定位与手势

| 组件 | 包与导入 | 适用场景 | 关键约束 |
| --- | --- | --- | --- |
| [Dialog](details/qd/dialog.md) | `@qnpm/q-dialog` → `{ BasicsAlert, CustomAlert }` | 标准确认/提示；图片、复选框、按钮组等复杂弹窗 | `BasicsAlert.alert(...)` 适合简单提示；`CustomAlert` 使用 `visible/btnGroup/content` |
| [PopupLayer](details/qd/popuplayer.md) | `@qnpm/q-popup-layer` → `{ PopupLayer, QPopupLayer }` | 半屏/全屏普通浮层 | `PopupLayer` 原生 modal；`QPopupLayer` 走 Portal，完整动画需 `@qnpm/qportal` Provider |
| [Portal](details/qd/portal.md) | `@qnpm/qportal` → `{ Provider, Portal }` | 把浮层挂到页面根节点 | 根组件包 `Provider`；局部内容包 `Portal`；旧 `@qnpm/q-portal` 已迁移 |
| [Popover](details/qd/popover.md) | `@qnpm/q-popover` → `{ Popover }` | 点击锚点弹出气泡选项 | 依赖 `@qnpm/qportal`，页面根节点必须有 `Provider` |
| [GestureFloat](details/qd/gesturefloat.md) | `@qnpm/q-gesture-float` → `{ GestureFloat, RNGestureFloat }` | 可拖拽、半屏/全屏、多页浮层 | `GestureFloat` 是原生浮层；`RNGestureFloat` 依赖 `@qnpm/qportal`；`pageNumber` 必传 |
| [Location](details/qd/location.md) | `@qnpm/q-location` → `Location` | 定位入口、单行/图文定位条 | `type: onlyText/imgText/singleRow/custom`；实际定位能力和参数以宿主 QLocation 支持为准 |
| [FloatingButton](details/qd/floatingbutton.md) | `@qnpm/q-floating-button` → `FloatingButton` | 悬浮广告、文字/图标/混合按钮、可关闭浮标 | `type: text/icon/mixed/ad/enableClose`；icon 类型只使用 Q-Design 图标 |

## 状态、提示与反馈

| 组件 | 包与导入 | 适用场景 | 关键约束 |
| --- | --- | --- | --- |
| [EmptyStatus](details/qd/emptystatus.md) | `@qnpm/q-components` → `{ EmptyStatus }` | 网络错误、无结果、无数据等缺省态 | `type` 选择预设；`mode: lottie/image`；3.0 后默认 Lottie |
| [Loading](details/qd/loading.md) | `@qnpm/q-loading` → `Loading` | 圆形、骆驼、全屏 Loading | `type: circle/camel/fullCamel/fullCircle`；全屏 Loading 必须有明确关闭路径 |
| [QToast](details/qd/qtoast.md) | `@qnpm/q-components` → `{ QToast }` | 轻量成功/错误/警告提示 | 5 字内 2 秒，5-20 字 3.5 秒；超过 20 字改用弹窗；`position` 区分是否带 Tabbar |
| [Tips](details/qd/tips.md) | `@qnpm/q-tips` → `{ Tip }` / `{ Tips }` | 单条提示、关闭提示、横向跑马灯、多条纵向轮播 | `Tip` 单条；`Tips` 多条；`type 0-6` 选择布局，`themeType` 选择主题 |

## 媒体与动画

| 组件 | 包与导入 | 适用场景 | 关键约束 |
| --- | --- | --- | --- |
| [ImageGallery](details/qd/imagegallery.md) | `@qnpm/q-image-gallery` → `openImageGallery` | 全屏图集、滑动切换、手势缩放 | 传入 `{images, selectedIndex}`；`images[]` 的 `url` 必传，`smallUrl/title` 可选 |
| [LottieView](details/qd/qlottie.md) | `@qnpm/q-lottie` → `QLottieView` | Lottie 动画、Loading/空态动效 | QRN 4.5.3 / iOS 80011228 / Android 60001355；`lottieIndex` 必须与资源 key 一致 |

## 旧包迁移

- `@qnpm/q-calendar` → `@qnpm/qd-calendar`
- `@qnpm/q-portal` → `@qnpm/qportal`
- 文档示例中出现 `/src` 的包（`q-components/src`、`q-numberInputer/src`、`q-tag/src`、`q-tips/src`）先沿用工程当前导入方式；不要为了“看起来更规范”擅自去掉 `/src`。
