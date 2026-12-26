---
name: plume-skill-app-design
version: 1.2.4
display_name: Plume-PSD转前端页面
display_name_en: "Plume-PSD to Frontend Pages"
description: 把 PSD 设计稿转成可运行的前端页面：校验并拉伸到目标分辨率，导出效果图与多态切图（默认/按压/选中，优先用 PSD 状态层），经人工门禁确认后生成 Android、iOS、鸿蒙三端页面；页面生成后由人工确认是否触发设备侧自动测试进入截图比对：直达目标页、上机截图与设计图比对，差异经确认后再修再比。拉伸前先确认工程路径并识别工程类型，再弹窗选前端、分辨率、dpi 或 iOS 倍率，并记住上次选择作为推荐；切图先进缓存区，确认后才按工程现有结构落地。当用户要按 PSD 出效果图、切图，生成 Android/iOS/鸿蒙页面，或上机截图对比设计稿时使用。触发词：PSD 转页面、PSD 切图、效果图、按设计稿还原、PSD 转 Android、PSD 转 iOS、PSD 转鸿蒙、设计稿落地、设备截图比对。
description_zh: 把 PSD 设计稿转成可运行的前端页面：校验并拉伸到目标分辨率，导出效果图与多态切图（默认/按压/选中，优先用 PSD 状态层），经人工门禁确认后生成 Android、iOS、鸿蒙三端页面；页面生成后由人工确认是否触发设备侧自动测试进入截图比对：直达目标页、上机截图与设计图比对，差异经确认后再修再比。拉伸前先确认工程路径并识别工程类型，再弹窗选前端、分辨率、dpi 或 iOS 倍率，并记住上次选择作为推荐；切图先进缓存区，确认后才按工程现有结构落地。当用户要按 PSD 出效果图、切图，生成 Android/iOS/鸿蒙页面，或上机截图对比设计稿时使用。触发词：PSD 转页面、PSD 切图、效果图、按设计稿还原、PSD 转 Android、PSD 转 iOS、PSD 转鸿蒙、设计稿落地、设备截图比对。
description_en: "Turn a PSD design into runnable Android, iOS or HarmonyOS pages: stretch the artboard, export mockups and multi-state slices (default / pressed / selected, preferring PSD state layers), then generate pages behind explicit human gates. Whether to launch device-side tests into the comparison flow is human-confirmed first; once triggered, tests open the target screen, capture screenshots to compare with the design, and differences are fixed only after human confirmation. Confirm the project path and detect the project type first, then choose the platform, resolution, dpi or iOS scale via a dialog and reuse the last choice as the default. Slices stay in a cache until confirmed, then follow the project's existing structure. Use when the user wants PSD mockups or slices, pages built from a design, or on-device screenshots compared with the design. Triggers: PSD to page, PSD slicing, design mockup, restore from design, PSD to Android, PSD to iOS, PSD to HarmonyOS, screenshot comparison."
---


# Plume-PSD转前端页面

脚本负责读 PSD / 拉伸 / 出图 / 切图；Agent 负责参数弹窗、图层语义、门禁对话、写目标前端的页面文件。

不依赖 Photoshop。`psd-tools` 不能可靠写回带图层的 PSD，工作副本以 `working.png` + JSON 为准，不生成 `working.psd`，不覆盖原 PSD。

本文只写阶段、门禁、命令和必须停下的点。参数弹窗细则、记录文件、切图规则、JSON 格式、各前端生成约定、失败处理都在 `references/reference.md`，以那里为准。

## 何时使用

- 用户给出 `.psd` 路径，要求出效果图、切图、还原页面
- 用户要求按设计稿实现 Android / iOS / 鸿蒙页面
- 用户已有切图，要求核对并生成布局代码
- 页面生成后要求上真机截图与设计稿比对、逐轮修正差异

不适用：手绘草图、Figma / Sketch 源文件、纯图片设计稿。这三类先请用户导出 PSD 或改走其他流程。

## 进度清单

复制并跟踪：

```
Task Progress:
- [ ] 步骤 1：解析 PSD 路径与预写参数，创建工作目录
- [ ] 步骤 2：inspect_psd → 工程路径 → 工程识别 → 前端/分辨率/dpi 或倍率 → 宽高比检查 → 写记录和 target.json → check_resize
- [ ] 步骤 2.5：list_hidden，有隐藏页面则询问是否一起处理，写 pages.json
- [ ] 步骤 3：export_mockups，列出按钮候选
- [ ] 步骤 4：门禁 — 等待「确认效果图」
- [ ] 步骤 5：清空缓存区切图，按前端写 slice_plan.json 并执行 slice_psd
- [ ] 步骤 6：门禁 — 等待「确认切图」
- [ ] 步骤 7：按 target.json 读工程结构和语言，复制切图进工程，生成页面
- [ ] 步骤 8：对照 default.png 核对，差异编号 S1…，只记录不改，接着进入步骤 8.5
- [ ] 步骤 8.5：门禁 — 弹框确认是否触发设备侧自动测试进入比对流程；选「跳过比对」则交付页面并结束
- [ ] 步骤 9：写设备侧测试和测试数据（只在测试源码里）
- [ ] 步骤 10：确认设备连接 → 编译安装 → 运行测试截图 → 拉回截图并给链接
- [ ] 步骤 11：compare_device 出对比图并给链接 → 列修改项表格 → AskUserQuestion 多选（含步骤 8 的 S 项）
- [ ] 步骤 12：门禁 — 弹框勾选提交即确认，只改勾选项并回到步骤 10；选「结束比对」或什么都不勾则结束

步骤 7 到 8 连续执行；步骤 8.5 门禁确认「触发」后，步骤 9 到 11 连续执行，中间都不结束回复，见步骤 8。
```

## 工作目录

建在 PSD 同级：`<psd文件名>_app_design/`

```
<name>_app_design/
  meta.json
  target.json
  layers.json
  working.png
  mockups/default.png
  mockups/pressed.png
  mockups/selected.png
  mockups/pages/<页面名>.png
  hidden_candidates.json
  pages.json
  button_candidates.json
  slice_plan.json
  slices/
  slice_manifest.json
  device.json
  device/round_<N>.png
  device/compare_round_<N>.png
```

工作目录就是切图缓存区，见 `references/reference.md`「切图缓存区」；`target.json` 见 reference「工作目录里的 target.json」。

### 预览目录

对话里贴图不一定能显示。门禁展示的图一律先复制到仓库内的预览目录，再逐张输出该处的可点击路径链接，用户点开在编辑器里查看：

```
<仓库根>/.app_design_preview/<psd主名>/
  mockups/
  slices/
  device/
```

- 仓库根：`target.json` 里 `project_path` 所在的 git 仓库根；`project_path` 不是 git 仓库时用它本身
- 仓库根不在任何 工作区根之下（点不开链接）时，改用包含 PSD 的工作区根，预览目录为 `<该工作区根>/.app_design_preview/<psd主名>/`。两者都不在工作区内时，停下来问用户把预览放在哪
- 第一次复制前检查仓库根 `.gitignore` 有没有 `/.app_design_preview`。没有就提醒用户可以加上，不擅自修改 `.gitignore`
- 每次展示前清空对应子目录再复制，只复制 PNG，不复制 JSON。预览目录只是副本，以工作目录为准
- 每张图一行 Markdown 链接，路径相对**包含预览目录的那个 工作区根**（多根工作区时只认这一个）、用正斜杠，例如工作区根是仓库的上级目录时写 `[default.png 默认态](AppPackages_t4p2/.app_design_preview/home/mockups/default.png)`。链接文字写文件名和用途，不要放进代码块
- 不用小写盘符的绝对路径链接（如 `f:/...`，点不开），不用 `![...](...)` 贴图，不给工作目录路径
- 只列文件名，或只用读图工具查看（只有 Agent 看得到），都不算展示

```
Remove-Item -Recurse -Force "<仓库根>/.app_design_preview/<psd主名>/mockups" -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Force "<仓库根>/.app_design_preview/<psd主名>/mockups" | Out-Null
Copy-Item "<工作目录>/mockups/*.png" "<仓库根>/.app_design_preview/<psd主名>/mockups/"
```

`slices`、`device` 同理，把三处 `mockups` 换成对应子目录。

## 脚本目录

下文所有命令里的 `<本包>` 指**本 SKILL.md 所在目录**，执行时替换为实际绝对路径。脚本一律用这个绝对路径调用，不依赖当前工作目录，也不要求目标工程里有脚本副本。缺依赖见 `references/reference.md`「失败处理」。

## 门禁口令（强制）

- 工程路径和参数弹窗没确认完不拉伸。命令里预写了路径、前端、分辨率或 dpi 也不能跳过。
- 效果图阶段结束必须停止。只有收到 **「确认效果图」** 才能写 `slice_plan.json` 并切图。
- 切图阶段结束必须停止。只有收到 **「确认切图」** 才能把切图复制进工程并生成页面。在此之前切图只在缓存区，不往 `project_path` 写任何文件。
- 设备侧自动测试比对由人工确认触发。页面生成与静态对照（步骤 7–8）完成后，必须用 AskUserQuestion 弹框确认「是否触发设备自动测试并进入比对流程」；确认前不写测试代码、不编译、不连设备，选「跳过比对」即交付页面并结束。
- 设备比对每轮以 AskUserQuestion 弹框结束。用户勾选修改项并提交即为确认修改，不用再输入口令，只改勾选的项；勾选「结束比对」或一项都不勾，停止循环。弹框没提交前不改代码、不编译。
- 效果图和切图门禁里，单独回复「确认」不算通过，必须是上面的完整口令。
- 问题点只用 AskUserQuestion 多选给出，不只写成文字；弹框前先给对比图链接。
- 改完代码必须回到步骤 10 重测、重比，不在改完后结束。
- 用户要求重出效果图 / 重切某块：回到对应阶段，不跳过门禁。
- 设备没连上、编译或测试失败、截图不是目标页：停在步骤 10，不拿旧截图比对。
- 脚本失败、PSD 损坏、工程路径无效：停在当前阶段，不进入下一阶段（见 reference「失败处理」）。

## 执行流程

### 步骤 1：解析输入

- 必填：PSD 路径（用户给出的第一个路径）。路径不存在或不是 `.psd` 则停止。
- 其余参数按形状识别，不按固定顺序，都只是预写值，最终以步骤 2 弹窗为准：
  - `android` / `harmony` / `ios`（大小写不敏感）：前端。只有这三个词算前端
  - `\d+x\d+`（大小写 x 均可）：目标像素分辨率
  - 纯整数：dpi
  - 其余：工程路径（Android 是任意 Android 工程里的模块目录或模块名，不限于 launcher；其他前端是工程目录）。`chongqingLauncher`、`ywMusic` 这类裸词也是工程路径，不能因为「不认识」就停下。先记下来，在步骤 2 问工程路径时作为预写值
- 工作目录：`<psd目录>/<psd主名>_app_design/`。已存在则复用，不删原 PSD。

### 步骤 2：参数弹窗与拉伸

先读图层和原始画布尺寸（「按设计图分辨率」选项要用），此时不拉伸：

```
python "<本包>/scripts/inspect_psd.py" "<psd路径>" --out "<工作目录>"
```

然后按 `references/reference.md`「参数弹窗」确认工程路径和参数，顺序：是否沿用上次 → 工程路径 → 工程识别和资源目录检查 → 前端和分辨率 → dpi 或倍率（Android 在此校验模块）→ 宽高比检查 → 写全局记录和 `<工作目录>/target.json`。选择题必须用 **AskUserQuestion**；**第一次用（没有上次路径，或上次路径已不存在）时，工程路径在对话里请用户直接输入并停下等待**。

```
python "<本包>/scripts/check_resize.py" "<psd路径>" --out "<工作目录>" --size <宽x高> --dpi <换算后的 dpi>
```

`--dpi` 按 reference「坐标缩放」的表传。画布已是目标像素则 `stretched=false`，否则整页拉伸。读 `meta.json`，向用户报告工程路径、工程识别结果和依据、原始尺寸、本次前端（与识别结果不同时说明）、目标像素、dpi 或倍率、是否拉伸，以及参数是沿用上次还是刚修改。

### 步骤 2.5：识别隐藏页面

设计稿常把其他页面、其他登录方式、单方式布局等藏在隐藏组里，`default.png` 看不到。拉伸后必须先查：

```
python "<本包>/scripts/list_hidden.py" --workdir "<工作目录>" --psd "<psd路径>"
```

`hidden_candidates.json` 里的 `state` 是按钮状态层，步骤 3 自动处理；`state_like`、`page` 的含义见 `references/reference.md`「多页面」。

有 `page` 或 `state_like` 时，**必须用 AskUserQuestion 询问后**再出效果图：

1. 处理哪些（多选，列出 id、名称、缩放后坐标；`reference` 默认不勾，`state_like` 单独列）
2. 怎么组织。Android 三项，鸿蒙和 iOS 仍是两项：
   - Android：一个 Activity 里切换；一个 Activity + 多个 Fragment；各自 layout。第一项是同一布局里显隐，第三项不接切换。选「一个 Activity + 多个 Fragment」时 `organize` 写 `activity_fragments`，生成见 `references/reference.md`「布局」和「Activity / Fragment」
   - 鸿蒙：一个页面里切换，或每个页一个 ets
   - iOS：一个 SwiftUI 视图里切换，或每个页一个 View

回答写入 `<工作目录>/pages.json`。用户都不选或没有隐藏页，只处理 `default.png`。

### 步骤 3：导出效果图

```
python "<本包>/scripts/export_mockups.py" --workdir "<工作目录>" --psd "<psd路径>"
```

写出 `mockups/default.png` 和 `button_candidates.json`；有按钮再写 `pressed.png`，有选中状态层再写 `selected.png`。候选规则和按压态怎么出见 `references/reference.md`「按钮识别」。

**必须把按钮候选列表展示给用户**（id、名称、缩放后坐标、各状态层），允许增删改。改了就写回 `button_candidates.json`，加 `--buttons` 重跑。有 `pages.json` 时加 `--pages` 再出 `mockups/pages/<页面名>.png`。

### 步骤 4：门禁 — 确认效果图

按「预览目录」复制 `mockups/`（含 `pages/`），逐张给链接：`default.png`，有则 `pressed.png`、`selected.png`、`pages/` 下每张，再附按钮候选列表。

然后 **停止等待**。收到「确认效果图」之前，禁止写 `slice_plan.json`、禁止切图、禁止生成页面。

### 步骤 5：切图

按 `references/reference.md`「切图规则」写 `<工作目录>/slice_plan.json`（格式见同文件「slice_plan.json」）。`slice_psd.py` 只新增或覆盖文件，所以每次切图（含重切）前先清空旧切图，避免改名、删块、换前端后旧图残留：

```
Remove-Item -Recurse -Force "<工作目录>/slices" -ErrorAction SilentlyContinue
Remove-Item -Force "<工作目录>/slice_manifest.json" -ErrorAction SilentlyContinue
python "<本包>/scripts/slice_psd.py" --psd "<psd路径>" --workdir "<工作目录>" --plan "<工作目录>/slice_plan.json"
```

脚本只执行计划，不自行猜分组。**只有 `target.json` 的前端是 Android 时**才能写 `nine_patch: true`，规则和产出后的核对见 reference「切图规则」第 5 条；鸿蒙和 iOS 见 reference「非 Android 切图」。

### 步骤 6：门禁 — 确认切图

按「预览目录」复制 `slices/`，在对话里逐张给成品图链接：

- 普通图：给该 PNG 的链接
- 按钮：同一按钮的 `_normal`、`_pressed` 链接放在一起，有 `_selected` 再给
- `reuse_of`：示例图只给一次，并列出哪些实例复用了它
- 附清单 + `slice_manifest.json` 摘要（名称、类型、坐标、复用、按钮各状态）

然后 **停止等待**。没有逐张展示完，不算完成本步骤。收到「确认切图」进入步骤 7；要求重切则改 `slice_plan.json` 回到步骤 5，重切后仍须逐张再展示。

### 步骤 7：按前端生成页面

输出位置和前端都以 `<工作目录>/target.json` 为准，不再向用户索取。按顺序做：

1. 读 `references/reference.md`「各前端共同点」和本次前端的「<前端>生成约定」（如「鸿蒙生成约定」），不读其他前端
2. 读工程现有结构，按 reference「多语言」找语言文件
3. 按 reference「切图缓存区」把确认过的切图复制进工程
4. 生成页面

生成完报告：写了哪些文件、复制了哪些切图（改过名的列「缓存名 → 工程名」）、写了哪几种语言、Android 是否用上 `project_subdir`，以及需要用户手动处理的事项（如 iOS 把新文件加进 Xcode 工程、Android 工程不足三语与 `references/android-code-conventions.md` 不一致）。报告之后在同一轮里接着做步骤 8，不停下等回复。

### 步骤 8：对照验收

对照 `mockups/default.png` 核对：控件是否齐全、切图是否挂上、按钮按压/选中态是否都挂上。多页面时逐页对照 `mockups/pages/<页面名>.png`。未经目视确认不声称像素级一致。

差异按 reference「比对与修改项」的格式编号（静态对照用 `S1`、`S2`…），只记录，不改代码，也不在这里单独弹框，带着 S 项进入步骤 8.5 的入口门禁。这些差异留到步骤 11，和设备比对出的问题合在同一个 AskUserQuestion 多选里给出。

步骤 7 到 8 连续执行，中间不结束回复。只有遇到门禁、脚本或编译失败、设备没连上或多台未选时才停。生成完页面、列完差异就结束，不算完成。

步骤 8.5 起（设备测试与比对）的细则都在 `references/reference.md`「设备对照」，按 `target.json` 只读本次前端的那几段。

### 步骤 8.5：门禁 — 是否触发设备比对

静态对照完成后，先给静态对照结果（差异 S 项表格，没有则说明无差异），然后用 **AskUserQuestion 单选** 弹框问一次：

- 「触发设备自动测试，进入截图比对（推荐）」
- 「跳过比对，直接交付页面」

等用户选择：

- 选「触发」：进入步骤 9。之后步骤 9 到 11 连续执行，中间不结束回复
- 选「跳过比对」：不写测试代码、不编译、不连设备，报告交付内容（写入的文件、切图对照、语言、S 项清单与处理建议）后结束流程
- 本门禁没收到选择前，禁止写任何测试代码、禁止编译、禁止连接设备

一次流程只问这一次；比对循环内是否继续由步骤 12 的弹框决定，不回到本门禁。

### 步骤 9：设备侧测试和测试数据

用本次前端的设备侧测试直接显示目标页，不从首页一层层点进去：Android 写 `androidTest`，鸿蒙写 `ohosTest`，iOS 写宿主 XCTest。设计稿上的示例文案、数字、列表条数由测试代码通过页面已有的显示接口填进去。

预览数据和宿主只放在测试源码里，正式代码不加预览分支或调试入口。接口缺方法时停下列出，等人工确认再加。写之前列出要新增的文件；已建过就沿用。

### 步骤 10：连接设备，编译安装并截图

先确认设备再编译：Android 用 `adb devices -l`，鸿蒙用 `hdc list targets`，iOS 只在 macOS 上用 `devicectl` / `simctl`。当前不是 macOS 而前端是 iOS 时，停在本步骤并说明。

没连上、未授权、离线，或多台未选定：停下（多台用 AskUserQuestion 选，写入 `device.json`）。编译安装测试包、运行本页测试、把截图拉回 `<工作目录>/device/round_<N>.png`，按「预览目录」复制 `device/` 并给链接。编译或测试失败、截图不是目标页：停下，不拿旧图比对。截图拿到后接着做步骤 11。

### 步骤 11：对比图、修改项和弹框

先出对比图，每页一张：

```
python "<本包>/scripts/compare_device.py" --design "<工作目录>/mockups/default.png" --device "<工作目录>/device/round_<N>.png" --out "<工作目录>/device/compare_round_<N>.png"
```

多页面时 `--design` 用 `mockups/pages/<页面名>.png`，截图和输出名带 `_<页面名>`。按「预览目录」复制 `device/`，然后按这个顺序展示：

1. 每页的设计图、设备截图、对比图三条链接
2. 修改项表格（格式见 reference「比对与修改项」），包含步骤 8 记下的 S 项和本轮的 D 项
3. AskUserQuestion 多选，选项文字是「编号 + 现象」

没给对比图链接不出弹框。问题点只用 AskUserQuestion 给出，不只写成文字。抗锯齿、1px 级差异标成可忽略，不放进选项。没有任何修改项时，给完对比图就报告结果并结束，不自动开下一轮。

### 步骤 12：门禁 — 确认修改

弹框里除修改项外，固定加一个「结束比对」选项。等用户提交弹框：

- 勾了修改项：即为确认修改，直接改勾选的项，没勾的不改
- 勾了「结束比对」或一项都没勾：停止循环，报告本轮截图和对比图链接、未改项
- 修改项和「结束比对」同时勾：先改勾选项，改完回到步骤 10 再比一轮后结束，不再弹框

改完必须在同一轮里回到步骤 10：编译、安装、运行同一个测试、截图，再按步骤 11 出对比图、表格和新一轮弹框。改完代码就结束回复，不算完成。iOS 在非 macOS 上仍停在步骤 10，不改用 adb 或 hdc。

## 使用示例

```
按这份 PSD 出效果图：D:/design/home.psd
home.psd 转 Android 页面，分辨率 1280x720，dpi 240，工程路径 InnerLauncher/chongqingLauncher
home.psd 转 Android 页面，工程 apps_t4p2/ywMusic
home.psd 转 iOS，倍率 @2x，工程 D:/work/MyiOS
home.psd 转鸿蒙页面，工程 D:/work/MyHarmony
页面生成后上真机截图，与设计稿比对并逐轮修正
```

## 版本

1.2.4（与上游 app-design 技能版本保持一致）

能力基线来自上游 1.2.4 版本，要点：

- 只支持 Android、iOS、鸿蒙三端；工程识别只判断这三种工程
- 字号按画布所见换算：`FontSize × 图层变换 yy × 画布拉伸`，布局走 `manifest.font_size`
- 粗体认字体族字重，不认 FauxBold；Medium 只在大字或大按钮上加粗
- `.9` 只在按钮本体圆角外的平直段拉伸，内容区铺满、阴影留在内容区外，铺满整宽时也不伸进圆角，由脚本生成，禁止手画黑线
- 图文按钮合为一个可点容器，一个 id、一次点击
- 布局字号与距离先写入 `dimens.xml`，布局引用 `@dimen`
- 普通 PNG 放 `mipmap-mdpi`，点九放 `drawable-nodpi`，已有页面新版本类和布局沿用旧名加 `V2`
- 按压态优先用 PSD 状态层，没有才用 40% 遮罩；遮罩按切图 alpha 盖，不铺矩形
- 成对图标和同一类型图标画布同尺寸，较小的居中补透明像素，不缩放
- 切图先进缓存区，确认后才复制进工程；`slice_psd.py` 只新增或覆盖，重切前必须清空旧切图
- 页面生成后用设备侧测试（androidTest / ohosTest / 宿主 XCTest）直达目标页，上机截图与设计图比对，差异经人工确认后再修再比
- Android 工程路径不限 launcher，任意 Android 模块；裸模块名在仓库内查找同名模块，多个让用户选
- 步骤 2.5 的 Android 组织方式新增「一个 Activity + 多个 Fragment」：容器装子 Fragment，`organize` 写 `activity_fragments`，设备测试仍启动唯一 Activity 切页
- 设备侧自动测试比对为人工触发：步骤 8 静态对照后弹框确认（步骤 8.5 门禁），未确认前不写测试、不编译、不连设备（本包定制，上游为页面生成后连续执行）
- 步骤 8 静态差异 `S` 项与步骤 11 设备差异 `D` 项合并在同一弹框多选；比对弹框勾选提交即确认修改，固定带「结束比对」选项，不再要求输入口令
- 步骤 11 用 `compare_device.py` 出「设计图 | 设备截图 | 差异图」三联对比图并给链接，没有对比图链接不出弹框

---

作者：skyunicorn
