---
domain: todolist.qunar.com
aliases: [Todolist, Qunar Case 平台, Case平台]
updated: 2026-11-09
---
## 平台特征
- 公司内网系统，依赖日常 Chrome 登录态。
- `/flight_case.do?checklistId={id}` 是 checklist 对应的 Case 列表页。
- 页面使用 React + Ant Design 表格；默认每页 50 条，当前页可直接读取完整 case 列表。

## 有效模式
- 等待页面 `ready` 后读取 `document.querySelectorAll("table tr")`。
- 数据行有 10 个 `td`，依次为：ID、优先级、指派给、case描述、附件、case执行人列表、状态、创建时间、相关bug、操作case。
- case 描述的层级以 `-->` 分隔，首段可作为功能、异常、埋点、兼容等分类。
- 总数可读取页面中的“总计 N 条”文本，并与数据行数交叉核对。

## 已知陷阱
- 页面顶部的 checklist 分类导航包含所有分类，不代表每个分类都存在正式 case。
- Ant Design 表格的进入动画会让行短暂处于透明或位移状态，等待 `ready` 后再提取即可。
