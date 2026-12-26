# QRN 外部 UI 组件

来源：`https://ued.qunar.com/qrn/ui/INTRO.html`，抓取日期 2026-11-23。它们不在 QRN 内置包中，默认按需安装。接入顺序：先找 Q-DESIGN/QRN 等价能力；再检查工程是否已使用该外部包；最后才考虑新增依赖。

本页用于快速比较。点击组件名进入本地详情页，查看完整 Props 和原始代码示例。

| 组件 | 安装与导入 | 能力 | 关键属性/限制 | 替代判断 |
| --- | --- | --- | --- | --- |
| [Accordion](details/external/accordion.md) | `@qnpm/react-native-ui-accordion` 默认导入 | 手风琴列表 | `data[{title,content}]`、`open`、`onChange` | Q-DESIGN 无直接组件；简单展开可用现有业务组件 |
| [Calendar](details/external/calendar.md) | `@qnpm/react-native-ui-calendar` | 日期范围选择、节假日/提示 | `startTime/endTime`、`holiday/active/note`、`allowSelectionBeforeToday` | 新页面优先 `@qnpm/qd-calendar` |
| [Carousel](details/external/carousel.md) | `@qnpm/react-native-ui-carousel` | 轮播 | `loop`、`autoplay`、`autoplayInterval`、`autoHeight` | 先看项目现有轮播；需要复杂手势时不要直接引入旧包 |
| [Dialog](details/external/dialog.md) | `@qnpm/react-native-ui-dialog` | 旧 alert/confirm 弹窗 | `type`、`title/content`、`onConfirm/onCancel/onClose` | 优先 `@qnpm/q-dialog` |
| [Dropdown](details/external/dropdown.md) | `@qnpm/react-native-ui-dropdown` 默认导入 + `DropDownTrigger` | 下拉选择 | `data`、`config`、`onSelect` | Q-DESIGN 可用 Select/Popover 组合时优先 QD |
| [Numbers](details/external/numbers.md) | `@qnpm/react-native-ui-numbers` | 数值增减 | `max/min/step/value/readonly/onChange` | 优先 `@qnpm/q-numberInputer` |
| [Popover](details/external/popover.md) | `@qnpm/react-native-ui-popover` | 弹出选项浮层 | `visible`、`modal`、`distance`、`direction` | 交互简单优先 `@qnpm/q-popover` |
| [RangeSlider](details/external/rangeslider.md) | `@qnpm/react-native-ui-range-slider` | 双滑块区间 | `minimumValue/maximumValue/step`、轨道色 | 先确认项目是否有现成滑块；QRN 旧 Slider 仅单值/范围能力需核对 |
| [Rating](details/external/rating.md) | `@qnpm/react-native-ui-rating` | 星级评分 | `cur/total/readonly`、选中/未选中样式 | 优先 `@qnpm/q-review`，支持更多评分类型 |
| [ScrollableTabView](details/external/scrollabletabview.md) | `@qnpm/react-native-ui-scrollable-tab-view` | 可滑动页签 | `tabBarPosition`、`page`、`onChangeTab`、`onScroll` | 普通页签优先 `q-tab`；需要内容横滑联动时再评估 |
| [SliderMenu](details/external/slidermenu.md) | `@qnpm/react-native-ui-slider-menu` | 行内滑动操作菜单 | `data[{menu,action,removed,direction}]` | 检查工程现有 Swipe 方案，避免列表手势冲突 |
| [Suggest](details/external/suggest.md) | `@qnpm/react-native-ui-suggest` | 搜索联想 | `recommend`、`data`、`isShowSearchIcon`；文档要求 `^4.x` | 首页搜索等核心场景先复用现有搜索组件 |
| [Tooltip](details/external/tooltip.md) | `@qnpm/react-native-ui-tooltip` | 轻提示框 | `isVisible`、`isEffect`、`isAutoHide`、`onClose` | 普通气泡提示优先 `q-popover`，轻提示优先 `QToast` |
| [SwipeListView](details/external/swipelistview.md) | `@qnpm/react-native-ui-swipe-listview` | 带隐藏操作行的列表 | `renderRow`、`renderHiddenRow`、`leftOpenValue/rightOpenValue`、`closeOnScroll` | 老列表生态；新长列表先评估 QRN `InfiniteListView` 或工程现有列表 |

## 外部包判断

- 这些包通常是独立版本、独立维护状态。必须看项目锁文件，不要把文档示例中的版本当成当前可用版本。
- 外部包与 Q-DESIGN 重名时，默认 Q-DESIGN 优先，尤其是 Calendar、Dialog、Popover、Numbers、Rating。
- 列表、轮播、下拉菜单、滑动手势容易与现有页面手势和地图手势冲突，必须做真机回归。
