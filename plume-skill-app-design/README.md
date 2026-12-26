# Plume-PSD转前端页面

把 PSD 设计稿转成可运行前端页面的独立技能包。三端覆盖：Android、iOS、鸿蒙。

## 适合什么场景

- 手上只有 PSD，要出效果图给产品/设计确认
- 要按设计稿切图，按钮要带默认/按压/选中三态
- 效果图和切图确认后，直接落地成目标工程的页面文件
- 页面生成后要上真机截图与设计稿比对，逐轮修正差异

## 不适合

- Figma / Sketch / 手绘草图：先导出 PSD
- 只要一张图片预览：不需要这个包

## 核心机制

四道强制门禁，不确认不往下走：

| 阶段 | 确认方式 | 门禁前允许 | 门禁前禁止 |
|------|---------|-----------|-----------|
| 效果图 | 口令 `确认效果图` | 拉伸、出效果图、列按钮候选 | 写切图计划、切图、生成页面 |
| 切图 | 口令 `确认切图` | 切图到缓存区、逐张展示 | 往目标工程写任何文件 |
| 触发设备比对 | 弹框单选（步骤 8.5） | 生成页面、静态对照列 S 项 | 写测试代码、编译、连设备 |
| 设备比对修改 | 弹框勾选提交即确认 | 设备侧测试、上机截图、出对比图、列修改项 | 改代码、重新编译 |

单独回「确认」不算通过（限效果图、切图两道口令门禁）。前两道避免切错图之后回滚整页；第三道让设备自动测试比对由人工触发，不确认不碰设备；第四道保证每一处视觉修正都经人工勾选才动代码，固定带「结束比对」选项。

设备侧测试（Android `androidTest`、鸿蒙 `ohosTest`、iOS 宿主 XCTest）经步骤 8.5 确认触发后直达目标页并填入测试数据，`compare_device.py` 出「设计图 | 设备截图 | 差异图」三联对比图，差异按 `S`/`D` 编号列出后由用户多选确认，再修再编再比，直到「结束比对」。

## 使用

直接描述需求即可：

```
按这份 PSD 出效果图：D:/design/home.psd
home.psd 转 Android 页面，1280x720，dpi 240，工程 InnerLauncher/chongqingLauncher
home.psd 转 Android 页面，工程 apps_t4p2/ywMusic
home.psd 转 iOS，倍率 @2x，工程 D:/work/MyiOS
home.psd 转鸿蒙页面，工程 D:/work/MyHarmony
页面生成后上真机截图，与设计稿比对并逐轮修正
```

第一次用会让你填工程路径；之后默认给你「使用上次」的选项。前端、分辨率、dpi 或倍率都走弹窗选择，不用记参数顺序。Android 工程路径不限 launcher，给裸模块名会在仓库内查找同名模块。

## 目录

```
plume-skill-app-design/
├── SKILL.md                              阶段、四道门禁、命令
├── assets/
│   └── icon.png                          羽毛图标（≤100KB 压缩版）
├── references/
│   ├── reference.md                      细则：弹窗、切图规则、JSON 格式、三端生成约定、设备对照
│   └── android-code-conventions.md       Android MVP 结构与编码规范（内联，自包含）
└── scripts/
    ├── inspect_psd.py                    读 PSD 图层树
    ├── check_resize.py                   拉伸到目标分辨率
    ├── list_hidden.py                    找隐藏页面与状态层
    ├── export_mockups.py                 出效果图与按钮候选
    ├── slice_psd.py                      按计划切图（含 .9 生成）
    ├── compare_device.py                 设备截图 vs 设计图三联对比图
    ├── common.py                         共用工具
    └── requirements.txt
```

## 依赖

- Python 3.9+
- `psd-tools[composite]>=1.10.0`、`Pillow>=10.0.0`：`pip install -r scripts/requirements.txt`
- 不需要 Photoshop，不写回 PSD
- 设备比对需要对应平台工具链：`adb` / `hdc`；iOS 需 macOS 上的 `devicectl` / `simctl`

## 版本

1.2.4（与上游 app-design 技能版本保持一致；步骤 8.5 设备比对触发门禁为本包定制）

---

作者：skyunicorn
