---
domain: qa.corp.qunar.com
aliases: [去哪儿 QA, Qunar Checklist]
updated: 2026-11-09
---
## 平台特征
- 公司内网系统，依赖日常 Chrome 登录态。
- `/flight/checklist/suite/editMindmap` 页面使用 AngularJS + KityMinder 渲染脑图。
- 页面正文可以通过 DOM 读取，但脑图层级应从 KityMinder 数据对象提取。

## 有效模式
- 在已登录的 Chrome CDP 后台 tab 中直接打开完整 URL。
- `window.minder.getRoot()` 可访问根节点；递归读取节点的 `getText()`、`getData()` 和 `children` 可获得完整树及优先级。
- 仅需文本时，也可使用 `document.body.innerText` 快速确认标题和 checklist 内容。
- 脑图中带 `data.priority` 的叶子节点是 case 节点；没有该字段的叶子节点是普通 checklist 步骤。
- 正式 case 生成状态可访问 `https://todolist.qunar.com/case/check_case_created.do?id={mindmapId}` 核对。

## 已知陷阱
- 页面初始截图可能因脑图缩放位置显示异常，截图不适合作为唯一内容来源。
- 页面包含工具栏、弹窗和隐藏面板文本，直接使用整页 `innerText` 会把非 checklist 文本混入结果。
- “case 节点数”和“平台已生成正式 case 数”不是同一个口径；前者统计带优先级的叶子节点，后者以 `check_case_created.do` 的返回为准。
