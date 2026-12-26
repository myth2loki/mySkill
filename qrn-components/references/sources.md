# 文档来源与覆盖

抓取时间：2026-11-23  
抓取方式：通过本机 Chrome CDP 打开 `ued.qunar.com`，逐页读取 `#js-content` 的 DOM 文本、标题、段落和代码块。不是搜索结果摘要。

## 入口与覆盖

| 分类 | 入口 | 已读取子页 |
| --- | --- | ---: |
| QRN 内置组件 | https://ued.qunar.com/qrn/component/index.html | 30 |
| Q-DESIGN 组件 | https://ued.qunar.com/qrn/q-design-components/index.html | 34 |
| QRN API | https://ued.qunar.com/qrn/api/index.html | 49 |
| 外部组件 | https://ued.qunar.com/qrn/ui/INTRO.html | 14 |

QRN 内置组件的 30 页包含 `QMapView` 概览以及 `QMapView/QMapMarker/QMapCallout` 三个 API 子页，因此目录按逻辑组件合并展示。Q-DESIGN 的 34 个页面是右侧组件导航中的实际可读组件页，不包含组件总览、更新日志和 Web 组件说明。

## 详情文档

127 个来源页都已生成独立本地详情页：

```text
references/details/
|-- qd/         Q-DESIGN 组件 34 页
|-- qrn/        QRN 核心组件 30 页
|-- apis/       QRN API 49 页
|-- external/   外部组件 14 页
`-- manifest.json
```

每个详情页包含原始 URL、抓取时间，以及按页面顺序保留的标题、段落、列表、表格、图片和代码块。代码块使用 fenced Markdown；属性表保留为 Markdown 表格。选型目录中的组件/API 名称直接链接到对应详情页。

## 维护

需要复查最新文档时，在已开启 Chrome remote debugging 和 `web-access` CDP proxy 的环境中运行：

```bash
node scripts/refresh-docs.mjs --out /tmp/qrn-docs
node scripts/build-detail-docs.mjs --in /tmp/qrn-docs --out references
node scripts/link-detail-docs.mjs
```

`refresh-docs.mjs` 把四类页面的结构化内容写入 `/tmp/qrn-docs/*.json`；`build-detail-docs.mjs` 重建 127 个详情页和 manifest；`link-detail-docs.mjs` 把选型目录链接刷新到本地详情页。只人工维护选型、兼容性和来源说明，不手改生成详情页。
