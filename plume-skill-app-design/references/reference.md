# 细则

术语统一：效果图 / 切图 / 门禁 / 遮罩 / 状态层。前端（target）只有 `android`、`harmony`、`ios` 三种。没有记录时的内置默认：前端 `android`、目标像素 **1024x600**、dpi **160**、iOS 倍率 **@2x**。每条规则只写在一处，其他地方引用小节名。

## 坐标缩放

`meta.json` 提供 `orig_w`、`orig_h`、`target_w`、`target_h`、`dpi`、`scale_x`、`scale_y`、`stretched`。

- `scale_x = target_w / orig_w`（默认 `target_w = 1024`）
- `scale_y = target_h / orig_h`（默认 `target_h = 600`）
- 目标坐标：`round(原坐标 * scale)`
- 切图层图后按 `scale_x` / `scale_y` 拉伸，与 `working.png` 一致

布局单位按前端换算：

| 前端 | 单位 | 换算 | 传给 `check_resize.py` 的 `--dpi` |
|------|------|------|------|
| Android | dp / sp | `round(目标像素 * 160 / dpi)` | 确认的 dpi |
| 鸿蒙 | vp / fp | 同上 | 确认的 dpi |
| iOS | pt | `round(目标像素 / 倍率)`，例如 750x1334 选 `@2x` 是 375×667 pt | `160 × 倍率`（@1x 160，@2x 320，@3x 480） |

按这张表传 `--dpi` 后，manifest 里的 `bbox_dp` 对 Android、鸿蒙是 dp/vp，对 iOS 正好是 pt，不用改脚本。字号见各前端生成约定。

## 参数弹窗

在 `inspect_psd.py` 之后、`check_resize.py` 之前执行。选择题必须用 AskUserQuestion，不要在对话里列 A/B/C 让用户打字；只有第一次（或上次路径已不存在）的工程路径在对话里请用户直接输入。

AskUserQuestion 的选项只能点选，没有输入框，能填文字的只有弹窗自带的「其他」。所以不另加「手动输入」之类的选项，需要手填的题在题干里写明「列表里没有就选『其他』直接填」。

### 弹窗顺序

1. 有可用记录时，先问「是否沿用上次」
2. 选「修改参数」或没有可用记录：问工程路径
3. 按「工程识别」逐级往上找工程根，得到 `project_path` 和识别出的前端；再检查工作目录是否落在工程资源目录里（见「切图缓存区」）
4. 问前端和分辨率
5. 按前端问第三项（dpi 或倍率）；前端是 Android 时按「Android 生成约定」校验模块
6. 宽高比检查
7. 写记录和 `<工作目录>/target.json`，再拉伸

### 第三项

| 前端 | 第三项 | 候选 |
|------|--------|------|
| Android、鸿蒙 | dpi | `160`、`240`、`320`、`480`；题干写「列表里没有就选『其他』，直接填正整数」 |
| iOS | 倍率 | `@1x`、`@2x`、`@3x`，不能手填 |

### 是否沿用上次

读「记住上次的选择」里的记录。同时满足下面几条才算可用记录：

- `project_path` 存在于磁盘
- `target` 是 `android`、`harmony`、`ios` 之一，且 `size` 合法。不是这三个时不算可用记录，按第一次处理
- 上次前端的第三项合法（Android、鸿蒙要 `dpi`；iOS 要 `ios_scale`）
- 上次前端是 Android 时，`project_path` 满足「Android 生成约定」的解析成功条件

有可用记录时先单独问一题，只有两个选项：

- 第一项写明上次参数并标「（推荐）」，例如 `使用上次：InnerLauncher/chongqingLauncher，Android，1024x600，dpi 160（推荐）`、`使用上次：D:/work/MyHarmony，鸿蒙，1280x720，dpi 240（推荐）`、`使用上次：D:/work/MyiOS，iOS，750x1334，@2x（推荐）`
- 第二项是 `修改参数`

用户在「其他」里填了内容，当作选「修改参数」。没有可用记录时跳过这一题。

选第一项：仍要按「工程识别」重新识别一次，并做资源目录检查（见「切图缓存区」）。识别结果和记录的前端一致，或识别不出时，直接用这些参数，不再弹参数题，也不改全局记录。识别出的前端和记录不同，用 AskUserQuestion 问一次：「按记录：<记录前端>」/「按工程识别：<识别前端>」。选按工程识别时进入「参数选择」的前端、分辨率和第三项，工程路径沿用记录。命令里预写的不同值此时忽略，在步骤 2 报告里说明。

### 工程路径

工程路径就是代码输出位置，前端推荐依赖它，所以最先问。

- **没有上次路径（第一次用），或上次路径已不存在**：不弹选项，在对话里请用户直接输入工程路径，然后停下等待回复。命令里预写了路径时，在提示里列出来，用户回复该路径即可。不把 工作区根当候选项
- **有上次路径且仍存在**：用 AskUserQuestion 单选。第一项是上次路径，标「（推荐）」；命令里预写的路径与上次不同时放第二项。题干写「换路径请选『其他』，直接填工程路径」
- Android 裸模块名（如 `chongqingLauncher`）先按「Android 生成约定」的模块解析规则解析成完整路径，再作选项或校验
- 路径不存在时请用户再输入一次，不拉伸。允许是已存在的空目录

### 参数选择

前端决定第三项，一次弹窗做不到按答案显示，所以分两次 AskUserQuestion：第一次问前端和分辨率（都是单选），第二次按「第三项」表问。不问的项即使命令里写了也忽略，记录里的值保持不动。倍率不从命令里读。

**排序**：每题上次选中的值放第一项，标签末尾写「（推荐）」，即使它本来就在固定列表里也挪到最前，不留在原位置。该项没有记录时，用内置默认作推荐。命令里预写了不同的值时放第二，不抢推荐位。不在固定列表里的上次值和命令值插入列表，仍然上次值最前。

**前端**固定三项，其余保持这个相对顺序：Android、鸿蒙、iOS。「工程识别」识别出前端时，它放第一项，标「（按工程识别，推荐）」，上次记录的前端排第二；识别不出时按上面的排序规则用上次记录作推荐。用户选了和识别结果不同的前端，照用户的选择，在步骤 2 报告里说明。

**分辨率**：

- 固定候选：`1024x600`、`1280x720`、`1920x1080`、`750x1334`、`375x812`
- 再加「按设计图分辨率（宽x高）」，宽高取 `layers.json` 的原始画布。它紧挨在推荐项后面；若它就是上次选中值，则自己占最前并标「（推荐）」。和某个固定项或命令值数值相同时只留这一条，文案仍用「按设计图分辨率（宽x高）」。命令值因此被挤出第二位时顺延到下一项
- 题干写「列表里没有就选『其他』，直接填 宽x高」，不加「手动输入分辨率」选项

**手填校验**：宽、高、dpi 必须是正整数，分辨率的 x 大小写均可。不合法就重新弹这一题，不拉伸，不写记录。

### 宽高比检查

`check_resize.py` 按宽、高分别缩放，宽高比不同时整页会被压扁或拉长，字号只跟着高度缩放。参数确认后、拉伸前比较 `原宽/原高` 与 `目标宽/目标高`，相差超过 1%（`|原比例 / 目标比例 - 1| > 0.01`）时用 AskUserQuestion 问一次：

- 「继续拉伸（会变形）」
- 「重新选分辨率」：回到「参数选择」的分辨率那题，前端和第三项保留

宽高比一致时不问。选了「使用上次」也要检查。

参数和宽高比都确认后，立刻按「记住上次的选择」写回全局记录（直接选了「使用上次」时不写）和 `<工作目录>/target.json`（一律写），再拉伸。

## 记住上次的选择

记录文件放在用户目录，不放在技能目录，改技能时不会被覆盖：

`%USERPROFILE%\.app_design\last_target.json`

```json
{"project_path": "D:/work/MyiOS", "target": "ios", "size": "750x1334", "dpi": 160, "ios_scale": 2, "updated_at": "2026-10-31"}
```

- `project_path`：「工程识别」找到的工程根（识别不出时是用户给的路径），正斜杠绝对路径；`target`：三个前端之一；`size`：`宽x高`；`dpi`：正整数；`ios_scale`：1、2、3；`updated_at`：`YYYY-MM-DD`
- 只在「参数选择」确认后写入工程路径、本次问过的项和当天日期。没问的项保留旧值：选 iOS 不动 `dpi`，选 Android、鸿蒙不动 `ios_scale`
- 选了「使用上次」不改文件。用户中途改口并再次确认后改写
- 选的是「按设计图分辨率」或在「其他」里手填，也只写具体的 `宽x高`，不写选项文案
- 文件不存在、读失败，或某项非法：该项用内置默认，此时不新建文件，等参数选择确认后再写。`project_path` 没有内置默认，缺失时按第一次处理
- 只记最后一次确认的值，不按次数统计
- 更新技能时不得删除或重置这个文件

### 工作目录里的 target.json

全局记录只保存最后一次选择，在别的 PSD 上用过后就会变，`meta.json` 的 `dpi` 也看不出是 Android dpi 还是 iOS 倍率换算出来的。所以参数确认后（包括选了「使用上次」）一律写 `<工作目录>/target.json`，记下这个工作目录本次用的参数：

```json
{"project_path": "D:/work/MyHarmony", "project_subdir": "entry/src/main/ets/pages", "target": "harmony", "size": "1024x600", "dpi": 160, "ios_scale": null}
```

`project_path` 是「工程识别」找到的工程根；`project_subdir` 是用户给的路径相对工程根的部分，没有则为 `null`。本次没问的项写 `null`。全局记录只记 `project_path`，不记 `project_subdir`。分工：

- 全局记录只用来排推荐项
- 步骤 5（是否允许 `nine_patch`）、步骤 7（输出到哪、读哪一节生成约定）、步骤 9–10（写哪种设备侧测试、用哪种连接工具）都以 `target.json` 为准，换个对话接着做也一样
- 重新走参数弹窗时覆盖 `target.json`

## 工程识别

选好工程路径后只读识别，不改任何文件。只判断下表三种，其他工程类型不逐个判断。从用户给的路径开始逐级往上找工程根，**最近一层命中就停**，以这一层判定前端。每一层都按下表的先后顺序判断：

| 顺序 | 前端 | 这一层的标志 |
|------|------|------|
| 1 | 鸿蒙 | `oh-package.json5` 或 `build-profile.json5`，且本层或其模块里有 `src/main/ets` |
| 2 | Android | `build.gradle` 或 `build.gradle.kts`，并有 `src/main/AndroidManifest.xml`（模块）；或有 `settings.gradle` / `settings.gradle.kts`（gradle 工程根） |
| 3 | iOS | `*.xcodeproj`、`*.xcworkspace` 或 `Package.swift` |

- **跳过生成目录**：所在层或其上级是 `build`、`.gradle`、`Pods`、`node_modules` 这类生成或依赖目录时，该层的标志不算，继续往上找
- 往上最多找到所在 git 仓库根；不在 git 仓库里时找到盘符根为止。都没找到算识别不出：不给按工程识别的推荐，前端按上次记录推荐，由用户在前端那题选。空目录且上面也没有工程根时属于这种情况
- 找到的工程根写进 `project_path`，代替用户给的路径。用户给的路径在工程根之下时，相对工程根的部分记为 `project_subdir`（如 `entry/src/main/ets/pages`），否则为 `null`
- Android：往上找时先碰到模块（`build.gradle` + `src/main/AndroidManifest.xml`）就以模块为工程根，不再往上到 gradle 根。碰到的是 gradle 工程根（有 `settings.gradle`、自身没有 `src/main`）时，列出它下面带 `src/main/res` 的模块，用 AskUserQuestion 选哪个模块，选中的模块作为 `project_path`
- 识别结果写进步骤 2 报告：用户给的路径、找到的工程根、依据，例如「输入 D:/work/MyHarmony/entry/src/main/ets/pages，工程根 D:/work/MyHarmony，识别为鸿蒙：根目录有 build-profile.json5」「识别不出：到仓库根都没有工程标志」

识别只决定推荐项，最终前端以用户选择为准。

## 按钮识别

`export_mockups.py --psd` 按两条规则生成 `button_candidates.json`，Agent 必须先展示给用户。用户增删改后，用 `--buttons` 重出效果图。

按钮的按压态、选中态**优先用 PSD 里设计好的状态层**（如「默认/按压」「未选中/选中」）。没有对应状态层时，按压态才用 **40% 遮罩**：不透明度 40% 的黑 `#00000066`（RGBA `0,0,0,102`），只盖在切图不透明像素上（圆形只盖圆形，圆角胶囊跟外形走）。下文提到「40% 遮罩」都指这一条。

**可见性**：图层自身或任一祖先组 `visible=false` 时不作候选。同一 PSD 里常放多套备选布局（如「2种方式」「3种方式」），只有当前显示的那套算数。

**状态组**（优先）：同一父组下的兄弟按名字分态，父组即一个按钮。先判正常，避免「未选中」被当成选中：

| 状态 | 名字匹配（大小写不敏感） |
|------|------|
| normal | `默认\|未选中\|常态\|normal\|default` |
| pressed | `按压\|按下\|pressed\|press` |
| selected | `选中\|高亮\|selected\|active` |

- 至少有 normal 和 pressed / selected 之一才算状态组
- 只有 selected、没有 pressed：按压沿用选中层（`pressed` 与 `selected` 相同）
- 只有 pressed、没有 selected：`selected` 为 null
- 状态层可以是隐藏的（如未选中、按压），这是正常的；父组本身必须可见
- bbox 取当前显示那一态的外形；去阴影后的实际外形可由 Agent 在审核时手工修正

**按名匹配**（兜底）：名字匹配 `btn|button|press|click|点击|按钮` 的可见图层也作候选，`states` 为 null。已在状态组内的图层不再重复。

`pressed.png`：所有候选按钮同时显示按压态，不是每个按钮单独一张整页图。

- 有 `states.pressed`：把这些状态层合成后按 `scale_x/y` 缩放，贴回 PSD 原位
- 没有：有切图时按 `slices/<name>_normal.png`（或 `reuse_of` 示例）的 alpha 盖遮罩，贴到 `slice_manifest` 里该实例的 left/top（不要用「图标+文字」热区左上角，否则底栏会对不齐）；无切图时退回矩形 bbox
- 无按钮时不写 `pressed.png`

`selected.png`：有任一 `states.selected` 时写出，所有带选中层的按钮同时显示选中态；没有则不写。

## 切图规则

Agent 写 `slice_plan.json`，`slice_psd.py` 只执行计划。

切图像素变了，布局尺寸也不跟着改，见「各前端共同点」。切完的展示和确认见 SKILL.md 步骤 6。

下文「文本控件」在 Android 是 TextView，iOS 是 `Text`，鸿蒙是 `Text` 组件；「文案文件」指工程里该前端已有的各语言文案文件（见「多语言」）。规则 1–4 和规则 5 末尾两条各前端通用；规则 5 的 `.9` 只用于 Android，鸿蒙和 iOS 按「非 Android 切图」。

1. **文字不切图**
   - `is_text=true` 的图层不进 `slices[]`，只进 `texts[]`，页面用文本控件
   - 可见且文案只含空格/连字符的层**不得跳过**，按虚线处理，见「各前端共同点」
   - PSD 里已栅格化的文字（`is_text=false` 但看得出是字）同样不切：颜色基本一档、没有渐变/描边/发光的用文本控件，字号取字形高度，颜色取主色，文案读图核对后写进文案文件。有渐变或发光的大字保留切图
   - 按钮或入口里的图标切图时，去掉其中的文字层，字用文本控件
2. **合并与复用**
   - 同一视觉块（背景装饰、图标+底、按钮内部多层）写入同一个 slice 的 `layer_ids`
   - 同一状态下互相重叠的光环、中心图标、渐变状态字合成一张，每个状态一张，切换状态只换这一张图。下面没有特效的提示字仍用文本控件
   - 重复的按钮/卡片只切一张示例，其余填 `reuse_of` 指向示例 `name`。脚本不重复导出文件，只记录该实例 bbox
   - 多页面：页面之间、页面与默认页相同的块也用 `reuse_of`；同页内只是平移的内容（如单方式通栏）不重复切
3. **按钮多态与隐藏层**
   - `type=button` 导出 `<name>_normal.png`、`<name>_pressed.png`，有选中态再导出 `<name>_selected.png`
   - `layer_ids` 是正常态；`pressed_layer_ids` 是按压态，省略时用 40% 遮罩
   - `selected_layer_ids` 是选中态；写 `"pressed"` 表示与按压同图（不多出文件）；省略则无选中态
   - 共享的文字等兄弟层，在每个状态的图层列表里都要列
   - 各态图层按**并集框**放进同一画布导出，保证同尺寸、同对齐。状态层大小常不同（如带阴影的常态底比选中底大）
   - 默认跳过 `visible=false`；计划里显式列出的图层（上面三个字段）即使隐藏也强制合成，状态层和隐藏页大多是隐藏的
4. **同类统一**
   - 成对图标（默认/按压、默认/选中，或普通与 `_on`）画布宽高必须相同。同一类型的图标（如同一侧栏的返回、司机、文本、事件、提问，含各自的成对状态）画布宽高也必须相同。两种都在 slice 上写同一个 `size_group`。一对图标又属于同一类型时，只写类型这一个组，不要拆开。按钮多态仍按第 3 条并集框导出；分开切成多张的图标靠 `size_group`，不靠并集框
   - 脚本按组取最大宽和最大高，较小的图不缩放、不重采样，居中贴到全透明画布上，不够的地方补透明像素。宽或高差为奇数时，多出的 1 像素在右、下。布局仍用各自 bbox，不跟着补齐后的画布改
   - `reuse_of` 不写 `size_group`。`nine_patch` 不写 `size_group`。高度本就不同的标识（如 TAXI）不并入
   - 星级这类一排重复的图标，亮、暗各切一颗。两张画布等宽（间距算进画布）、等高，字形中线对齐。Android 布局用 LevelLayout，其他前端由页面重复摆放单颗图，不要放整排合成图
5. **底图与 .9 铁律（`.9` 仅 Android）**
   - 前端是 Android 时，圆角按钮底、会随控件宽高变化的圆角底做成 `.9`：在该条 slice 上写 `"nine_patch": true`。默认态、按压态、选中态各自一张。圆形图标不做 .9
   - **.9 铁律，不可放宽，禁止手画黑线**，只由 `slice_psd.py` 调用 `common.apply_nine_patch` 生成：
     1. 拉伸区（上边、左边）只标外形平直段。先取 alpha≥1 外轮廓里左右都到达最外侧、上下都到达最上和最下的连续区间，再收到按钮本体的平直段内。本体与内容区用同一个透明度门槛（画面中心透明度的 80%）。外圈阴影在圆角处仍铺满整宽时，不得把拉伸伸进本体圆角。圆角、外圈阴影、光晕留在固定区。拉伸不得进入弧度
     2. 平直段整段标拉伸，禁止只标 1 行或 1 列。平直段里有渐变、像素不完全相同，仍然拉伸整段平直段，禁止为了像素相同把拉伸收进圆角
     3. 内容区（下边、右边）标到按钮本体边界，阴影留在内容区外。本体是透明度达到画面中心平涂透明度 80% 的像素的外接矩形。没有阴影、整张都达到门槛时，内容区仍铺满，padding 为 0。边框四角保持全透明。标记只有 `#FF000000`
   - 脚本会在拉伸伸进圆角时直接失败。生成后核对打印的 `stretch_x` / `stretch_y` 落在平直段内，`content` 落在本体边界。`.9` 作带子控件容器的背景时，内容区就是容器 padding。子控件边距从内容区左上角算起，不从画布左上角算。阴影留白会把子控件往内推，水平 margin 要减去内容区左边留白；垂直居中用 `layout_gravity`，它落在本体内部。固定区之和要小于该图最窄的使用宽高，否则窄控件会把圆角一起缩小
   - 卡片里再套一层框（如驾驶员照片框）时，外框和内框分开切。内框做内容图片控件的背景（Android 是 `ImageView` 的 `background`），占位图仍是前景图。不要和卡片底合成一张
   - 低透明度玻璃底用 PSD 图层像素。不要把页面背景色或点阵烤进切图，不要放大 alpha，不要把框内改成不透明纯色。按压态本来就是不透明色块时，仍用该状态层
6. **资源名**：`name` 只能是 `[a-z][a-z0-9_]*`，否则脚本会规范化或失败。

### 非 Android 切图

前端是鸿蒙或 iOS 时：

- `slice_plan.json` 不写 `nine_patch`。带黑线的 `.9.png` 只有 Android 认，交给其他前端会把黑线画出来。已经写了就删掉该字段，按本节重写后再切
- 纯色圆角底不切图，用该前端自己的圆角（SwiftUI `RoundedRectangle`、ArkUI `borderRadius`）加背景色
- 有纹理、渐变或阴影的圆角底切普通 PNG，按设计稿 bbox 固定宽高显示，不拉伸
- 不做九宫格拉伸，也不用 `capInsets` 这类等效写法

## meta.json

```json
{
  "psd": "D:/design/home.psd",
  "orig_w": 1920,
  "orig_h": 1080,
  "target_w": 1024,
  "target_h": 600,
  "dpi": 160,
  "scale_x": 0.5333333333,
  "scale_y": 0.5555555556,
  "stretched": true,
  "working_png": "working.png"
}
```

## layers.json

`inspect_psd.py` 输出。`layers` 为树；`flat` 为展开列表（无 `children`），方便按 `id` 查找。

```json
{
  "psd": "D:/design/home.psd",
  "width": 1920,
  "height": 1080,
  "layers": [
    {
      "id": "0",
      "name": "bg",
      "kind": "pixel",
      "visible": true,
      "bbox": {"left": 0, "top": 0, "right": 1920, "bottom": 1080},
      "is_group": false,
      "is_text": false,
      "text": null,
      "font_size": null,
      "color": null,
      "is_bold": null,
      "font_name": null,
      "font_weight": null,
      "children": []
    }
  ],
  "flat": []
}
```

`id` 为树路径：顶层 `"0"`，其子 `"0/1"`。`bbox` 是 PSD 原始像素。`color` 尽力提取，取不到则为 null。

`font_size` 是**原画布上的视觉字号（px）**，不是字体面板里未变换的 FontSize：

- `visual = FontSize × |layer.transform.yy|`（无 transform 时只用 FontSize）
- 取不到则为 null
- 写入 `slice_manifest.json` 时再乘 `scale_y`，得到目标画布上的 px，字段名仍是 `font_size`。`font_size_sp = max(10, round(font_size * 160 / dpi))`
- 各前端取哪个字段见各自生成约定。iOS 不用 `font_size_sp`：它最小值卡在 10，@3x 下 24px 的字（8pt）会被放大成 10pt
- `is_bold` / `font_name` / `font_weight`：看 `layer.font_names`（如 PingFangSC-Semibold），**不要用 FauxBold**（Light/Thin 也常被勾上）
  - `font_weight`：`bold`（Semibold/Bold/Heavy）/ `medium` / `regular`（Light/Thin）
  - inspect 时只有 `bold` 直接 `is_bold=true`
  - slice 时 Medium 仅在两种情况提升为粗体：原画布视觉字号 ≥ 80（如金额），或文字框压在目标画布高度 ≥ 50px 的按钮上（如结束计价）。该 50 是目标像素，不随 dpi 换成 dp。芯片等小按钮上的 Medium 不加粗

## button_candidates.json

坐标已缩放到目标像素画布（默认 1024x600），不是 dp。

```json
{
  "buttons": [
    {
      "id": "2/2/1",
      "name": "刷卡",
      "bbox": {"left": 20, "top": 196, "right": 256, "bottom": 316},
      "states": {"normal": ["2/2/1/0"], "pressed": ["2/2/1/1"], "selected": ["2/2/1/1"]},
      "source": "auto"
    },
    {
      "id": "2/1",
      "name": "btn_login",
      "bbox": {"left": 100, "top": 400, "right": 300, "bottom": 460},
      "states": null,
      "source": "auto"
    }
  ]
}
```

- `source`：`auto` 或 `manual`。用户改过的项标 `manual`
- `states`：null 表示没有状态层，按压态用遮罩；否则 `normal` / `pressed` / `selected` 各为图层 id 列表，`selected` 可为 null

## 多页面

### hidden_candidates.json

`list_hidden.py` 写出。只收「自身隐藏、所有祖先可见、强制渲染非空」的图层；隐藏组里的子层不重复列。坐标已缩放到目标像素。

```json
{
  "hidden": [
    {"id": "6", "name": "内容-刷卡", "is_group": true, "category": "page", "reference": false,
     "bbox": {"left": 517, "top": 138, "right": 762, "bottom": 506}},
    {"id": "7/2/1", "name": "底-聚焦", "is_group": false, "category": "state_like", "reference": false,
     "bbox": {"left": 401, "top": 275, "right": 879, "bottom": 385}}
  ]
}
```

- `category`：
  - `state`：名称匹配按压/选中/默认，且兄弟里能组成状态组
  - `state_like`：名称匹配聚焦/悬停/禁用/在线/离线等，或匹配状态词但凑不成状态组
  - `page`：其余
- `reference`：名称含「参考/标注/reference/ref」，询问时默认不勾

### pages.json

询问后由 Agent 写入，`export_mockups.py --pages` 读取。

```json
{
  "organize": "switch_in_page",
  "state_like": ["7/2/1"],
  "pages": [
    {"name": "card", "show": ["6"], "hide": ["7"], "select": "2/2/1"},
    {"name": "single_card", "show": ["8"], "hide": ["2", "3", "7"]}
  ]
}
```

- `organize`：`switch_in_page`（一个 Activity 里切换，同一布局显隐）、`activity_fragments`（一个 Activity + 多个 Fragment）或 `layouts_only`（各自 layout，不接切换）
- `state_like`：用户选中要处理的状态层，切图时作 selector 附加态或单独切图
- `pages[]`：
  - `name`：`[a-z][a-z0-9_]*`，输出 `mockups/pages/<name>.png`
  - `show`：强制显示的图层 id（含其子层的原可见性）
  - `hide`：强制隐藏的图层 id
  - `select`：可选，状态组按钮 id。该按钮显示选中态（没有选中层则用按压层），同父组下其他状态组按钮回到默认态
- 渲染从 PSD 原可见性出发，只改动 `show` / `hide` / `select` 涉及的图层

## slice_plan.json

```json
{
  "slices": [
    {
      "name": "bg",
      "type": "image",
      "layer_ids": ["0"],
      "reuse_of": null
    },
    {
      "name": "btn_ok",
      "type": "button",
      "layer_ids": ["3", "3/0"],
      "reuse_of": null
    },
    {
      "name": "btn_cancel",
      "type": "button",
      "layer_ids": ["4"],
      "reuse_of": "btn_ok"
    },
    {
      "name": "btn_card",
      "type": "button",
      "layer_ids": ["2/2/1/0"],
      "pressed_layer_ids": ["2/2/1/1"],
      "selected_layer_ids": "pressed",
      "reuse_of": null
    },
    {
      "name": "ic_nav_driver",
      "type": "image",
      "layer_ids": ["5/0"],
      "size_group": "nav_icon",
      "reuse_of": null
    },
    {
      "name": "ic_nav_driver_on",
      "type": "image",
      "layer_ids": ["5/1"],
      "size_group": "nav_icon",
      "reuse_of": null
    }
  ],
  "texts": [
    {
      "name": "tv_title",
      "layer_id": "1/0",
      "text": "登录",
      "string_key": "app_design_title"
    }
  ]
}
```

- `type`：`image` | `button`
- `reuse_of`：null 或已声明的示例 `name`
- `pressed_layer_ids`：仅 button，可省略；省略时按压态用 40% 遮罩
- `selected_layer_ids`：仅 button，可省略；图层 id 列表，或 `"pressed"` 表示与按压同图
- `color_from`：省略则用图层自身颜色；`working` 时保留切图 alpha，RGB 取自 `working.png`（整页合成含色相/曲线）
- `nine_patch`：仅前端是 Android 时可写。`true` 时按「.9 铁律」写成 `name.9.png`（按钮为 `name_normal.9.png` / `name_pressed.9.png`）。省略则是普通 PNG
- `size_group`：可选。成对图标、同一类型图标的写法见「切图规则」第 4 条。切完后按组补透明，不缩放。`reuse_of` 和 `nine_patch` 不写
- `texts[].string_key`：写入目标前端文案文件的 key（Android 是 `strings.xml`）；省略则由 Agent 按 `name` 生成

## slice_manifest.json

`slice_psd.py` 输出。`bbox` 是目标像素下的 `left/top/width/height`。`bbox_dp` 是 `round(px * 160 / meta.dpi)`，dpi 160 时两者相同，各前端对应的单位见「坐标缩放」。

```json
{
  "target": {"width": 1024, "height": 600, "dpi": 160, "width_dp": 1024, "height_dp": 600},
  "slices": [
    {
      "name": "bg",
      "type": "image",
      "file": "bg.png",
      "pressed_file": null,
      "selected_file": null,
      "bbox": {"left": 0, "top": 0, "width": 1024, "height": 600},
      "bbox_dp": {"left": 0, "top": 0, "width": 1024, "height": 600},
      "reuse_of": null
    },
    {
      "name": "btn_ok",
      "type": "button",
      "file": "btn_ok_normal.png",
      "pressed_file": "btn_ok_pressed.png",
      "selected_file": null,
      "bbox": {"left": 100, "top": 400, "width": 200, "height": 60},
      "bbox_dp": {"left": 100, "top": 400, "width": 200, "height": 60},
      "reuse_of": null
    },
    {
      "name": "btn_cancel",
      "type": "button",
      "file": "btn_ok_normal.png",
      "pressed_file": "btn_ok_pressed.png",
      "selected_file": null,
      "bbox": {"left": 400, "top": 400, "width": 200, "height": 60},
      "bbox_dp": {"left": 400, "top": 400, "width": 200, "height": 60},
      "reuse_of": "btn_ok"
    },
    {
      "name": "btn_card",
      "type": "button",
      "file": "btn_card_normal.png",
      "pressed_file": "btn_card_pressed.png",
      "selected_file": "btn_card_pressed.png",
      "bbox": {"left": 0, "top": 168, "width": 304, "height": 216},
      "bbox_dp": {"left": 0, "top": 168, "width": 304, "height": 216},
      "reuse_of": null
    }
  ],
  "texts": [
    {
      "name": "tv_title",
      "layer_id": "1/0",
      "text": "登录",
      "string_key": "app_design_title",
      "bbox": {"left": 40, "top": 20, "width": 200, "height": 40},
      "bbox_dp": {"left": 40, "top": 20, "width": 200, "height": 40},
      "font_size": 24,
      "font_size_sp": 24,
      "color": "#FFFFFF",
      "is_bold": true,
      "font_name": "PingFangSC-Semibold",
      "font_weight": "bold"
    }
  ]
}
```

## 切图缓存区

缓存区就是工作目录 `<psd主名>_app_design/` 里的 `slices/` 和 `slice_manifest.json`，预览目录只是它的副本。

- 切图、重切都只写缓存区。收到「确认切图」之前，不往 `project_path` 写任何文件
- 步骤 7 才把确认过的切图从缓存区复制进工程资源目录。复制前先比对工程里有没有同名图片，有就列出冲突文件，用 AskUserQuestion 问一次「覆盖 / 改名 / 跳过」，不默认覆盖。选改名时给复制进工程的文件加页面名前缀，生成的页面引用改后的名字；缓存区的 `slices/` 和 `slice_manifest.json` 不改，保证重切比对和步骤 8 对照仍按原名。步骤 7 报告里列出「缓存名 → 工程名」对照
- 页面生成后又要求重切：回到步骤 5 写缓存区，重新走「确认切图」，再只复制本次有改动的文件（改过名的沿用上次的工程名）
- 工作目录落在工程资源目录里面（如 PSD 放在 Android `res/`、iOS `Assets.xcassets`、鸿蒙 `resources/` 下）时，缓存图会被打包。步骤 2 找到工程根（`project_path`）后、拉伸前检查，是就停下，请用户把 PSD 移到别处

## 多语言

不固定写几种语言，跟着工程走。步骤 7 先找工程已有的语言文件，有几种语言就写几种，key 追加到每一份里，不删已有条目：

| 前端 | 去哪里找已有语言 |
|------|------|
| Android | 模块 `res/` 下的 `values*/strings.xml` |
| 鸿蒙 | 模块 `resources/` 下有 `element/string.json` 的限定词目录（`base`、`zh_CN`、`zh_HK` 等） |
| iOS | 已有的 `*.lproj/Localizable.strings`，或 `Localizable.xcstrings` 里已有的语言 |

- 工程里找不到任何语言文件（空目录、新工程）：用 AskUserQuestion 问要哪几种语言，多选，选项为简体中文、英文、繁体中文，默认推荐简体中文。按各前端小节的兜底路径新建，只建确定的那几种。只选一种时：Android 写 `res/values/strings.xml`，鸿蒙写 `base/element/string.json`，iOS 只建这一种语言的 `.lproj`。需要运行时切换语言的兜底写法，默认取第一种（有简体则简体），只有一种语言时不做切换
- 文案：设计稿上的中文写进简体；其他语言由 Agent 翻译。工程没有简体但有其他语言时，照样翻译后写进去
- key 用 `texts[].string_key`，英文蛇形，例如 `app_design_title`。页面源文件里不写死给用户看的汉字
- 无法判断某个文件是哪种语言时（如 Android `values/` 默认语言），看已有条目的文字判断，判断不了就问

## Android 生成约定

工程路径（`project_path`）是任意 Android 工程里的模块目录（或模块名），不限于 launcher；application 模块、library 模块都可以。不要向用户要 `src/main`。分两个时机：

- 问工程路径时只做两件事：路径是否存在；裸模块名能否按下面的规则解析成目录。此时前端还没选，不校验 res / Manifest
- 前端选定为 Android 后，再按下面的「解析成功条件」校验 `project_path`，不通过就回到工程路径那题

模块名解析（下面的模块名都只是例子）：

- 给的是目录（绝对路径，或相对所在 git 仓库根的路径，如 `InnerLauncher/chongqingLauncher`、`apps_t4p2/ywMusic`）：直接用
- 给的是裸模块名（如 `chongqingLauncher`、`ywMusic`）：在所在 git 仓库内找同名目录，且该目录有 `build.gradle(.kts)` 和 `src/main`。跳过 `build`、`.gradle`、`node_modules` 这类生成目录。正好一个就用它；多个就用 AskUserQuestion 列出完整路径让用户选；一个都没有就请用户输入完整目录
- 兼容：若已是 `.../src/main`，用其父目录作为模块根

解析成功条件：

1. `<模块>/src/main/res` 存在
2. `<模块>/src/main/AndroidManifest.xml` 存在（注册 Activity 用）
3. Java 源码目录：`<模块>/src/main/java`

任一缺失则回到工程路径那题，请用户重新输入。多个同名模块时让用户选，不自行猜测。换对话接着做步骤 7 时再校验一次。

落地路径（均相对模块根）：

- 普通 PNG → `src/main/res/mipmap-mdpi/`
- 点九 `.9.png` → `src/main/res/drawable-nodpi/`
- selector → `src/main/res/drawable/`
- strings → `src/main/res/values*`
- layout → `src/main/res/layout/`
- Activity → `src/main/java/...`

### 页面命名

已有页面再出一版时，类和布局沿用旧名加 `V2`，不新造页面名。

- `LoginFragment` / `fragment_login` → `LoginV2Fragment` / `fragment_login_v2`，子布局 `layout_login_v2_*`
- `CertificateFragment` / `fragment_certificate` → `CertificateV2Fragment` / `fragment_certificate_v2`，子布局 `layout_certificate_v2_*`
- `DesktopActivity` / `activity_desktop`、`DesktopFragment` / `fragment_desktop` → `DesktopV2Activity` / `activity_desktop_v2`、`DesktopV2Fragment` / `fragment_desktop_v2`
- Presenter 和 View 接口同样加 `V2`
- 切图文件名不加 `V2`
- 没有旧页面的新类不套 `V2`
- `activity_launcher` → `activity_launcher_v2`

### 切图资源

资源名与切图文件名一致（去扩展名）。普通 PNG 用 `@mipmap/`、`R.mipmap`，点九用 `@drawable/`、`R.drawable`。

- 按钮 selector 写到 `res/drawable/selector_<name>.xml`，selector 本身用 `@drawable/` 引用。顺序为按压、选中、默认（Android 取第一条匹配项，默认项必须放最后且不带状态）：

```xml
<?xml version="1.0" encoding="utf-8"?>
<selector xmlns:android="http://schemas.android.com/apk/res/android">
    <item android:drawable="@mipmap/btn_card_pressed" android:state_pressed="true" />
    <item android:drawable="@mipmap/btn_card_pressed" android:state_selected="true" />
    <item android:drawable="@mipmap/btn_card_normal" />
</selector>
```

点九背景示例：

```xml
<item android:drawable="@drawable/btn_method_bg_pressed" android:state_pressed="true" />
<item android:drawable="@drawable/btn_method_bg_normal" />
```

- 没有 `selected_file` 时省略中间那条
- XML 不能声明初始选中。PSD 里当前显示为选中态的按钮，由 Presenter 在 View 初始化后下发默认选中，View 里调用一次 `setSelected(true)`；同组单选的切换逻辑不在本技能内生成，除非用户要求接线

### 布局

- 根布局宽 `target.width_dp`、高 `target.height_dp`，优先 `ConstraintLayout`。dpi 160 且分辨率为 1024x600 时即 1024dp×600dp
- `bbox_dp` 和 `font_size_sp` 先写入该模块 `res/values/dimens.xml`，布局只引用 `@dimen/...`。字号用 `sp`，距离用 `dp`。相同数值复用同一条。`match_parent`、`wrap_content`、`0dp` 不进 dimen
- ImageView / Button 的位置与尺寸按 manifest `bbox_dp`。`.9` 底用 `android:background`，不用 `android:src`；作带子控件容器的背景时，子控件边距从内容区（见「切图规则」`.9`）算起，不额外写 `android:padding`
- 评分用 `com.yw.view.LevelLayout`，根布局加 `xmlns:app="http://schemas.android.com/apk/res-auto"`。`app:levelImage` / `app:levelImageHint` 指向单颗亮、暗图，`app:currLevel`、`app:maxLevel` 写当前和最大级数。不写 `app:spaceExtra`（它要 dimen 资源），间距靠画布。位置钉第一颗的内容起点
- 图文按钮（见「各前端共同点」）的 Android 写法：
  - 外壳 `FrameLayout`：id 仍用按钮名（如 `btn_end_meter`），尺寸=图 `bbox_dp` 与字视觉框并集，`clickable/focusable=true`，透明背景，`clipChildren=false`
  - 里面：`ImageView`（原 selector、`clickable=false`、`duplicateParentState=true`）+ `TextView`（相对外壳偏移、`clickable=false`）
  - 点字时外壳 pressed，图标跟着走 selector；业务侧只绑外壳一个 `OnClickListener`
  - 不要只放大 `ImageButton`（字仍是兄弟节点，点字点不到图）
  - 不要改成 `Button` + compound drawable（上图下文与 PSD 坐标不好对齐）
  - 无配对文字的纯图标按钮仍可用 `ImageButton` + selector
  - 不写空的 OnClickListener
- 多页面且 `organize` 为 `switch_in_page`（一个 Activity 里切换）：每个内容区写一个 `layout_<页>_content_<名>.xml`，主布局 `include`，由 Presenter 下发当前方式、View 切 `visibility`
- 多页面且 `organize` 为 `layouts_only`（各自 layout）：每页一个独立 layout，不接切换
- 多页面且 `organize` 为 `activity_fragments`（一个 Activity + 多个 Fragment）：容器布局只留侧栏和公共装饰，内容区是空的 `FrameLayout`。每个导航目的地一个子 Fragment 布局，不要把这些内容区 `include` 进容器再靠容器切 `visibility`。同一目的地下的空态、搜索、联想、提示写在该子页布局里，用显隐切换。相对整屏定位的提示条留在容器上，放进内容区会移位
- 如果是多层布局，最外层背景应该作为一个Group包裹内部。同一视觉块里，最外层背景是能装子控件的布局（绝对定位用 `FrameLayout`），`background` 写在这个容器上，内容放进去。不要再用同级单独 `View` 或底层 `ImageView` 只垫背景。这里的 Group 是容器，不是 `ConstraintLayout` 的 `Group`
- 子控件边距相对该容器。从页面绝对坐标收进来时，`marginLeft` 减容器的 `marginLeft`，`marginTop` 减容器的 `marginTop`。已经相对内层父布局的边距不再减。控件 id 不变
- 点九作这个容器的背景时，系统会把内容区内边距加到容器上。按设计稿生成、坐标已从内容区左上角算起的，不额外写 `android:padding`，也不要把留白再减一次。改已有布局、坐标仍按外框左上角标的，四边 `padding` 写 `0dp`，避免子控件再偏
- 缺的 `@dimen/distance_Ndp` 按数字顺序补进模块 `dimens.xml`。`0dp` 不进 dimen
- 文本用 TextView，`android:text="@string/<string_key>"`
- 虚线用 `View` + `app_design_dash_h/v[_white]`，不要用 TextView
- `android:textSize` 引用 dimen，数值取 manifest `texts[].font_size_sp`（已四舍五入且最小 10sp）。取不到再退回 `bbox_dp` 高度，同样先写入 dimen
- 粗体写 `android:textStyle="bold"`
- TextView 的宽高都用 `wrap_content`，`includeFontPadding=false`，`ellipsize=none`；右对齐用 `layout_gravity=top|right`，居中按估算宽度绕原框中点左移

### 多语言

语言取模块 `res/` 下已有的 `values*/strings.xml`，例如只有 `values` 和 `values-zh-rCN` 就只写这两份，每份追加 key，不删已有条目。兜底新建位置：英文 `res/values/strings.xml`，简体 `res/values-zh-rCN/strings.xml`，繁体 `res/values-zh-rHK/strings.xml`。

### Activity / Fragment

- 先按页面名在目标模块搜索已有 Activity/Fragment
- 没有则新建。新建前**必须先读** `references/android-code-conventions.md`（自包含，不依赖外部规则插件）
- 目标模块依赖链里有 libCommFrame（能找到 `com.yw.common.activity.BaseActivity`）时：
  - 目录：`<模块包名>/module/<页面名>/view/` 放 `I<页面>View`（继承 `IBaseView`）和 Activity；`.../presenter/` 放 `<页面>Presenter`（继承 `BasePresenter<I<页面>View>`）
  - Activity 继承 `BaseActivity<I<页面>View, <页面>Presenter>` 并实现该 View 接口；必须实现 `getContentViewLayoutId()`、`bindPresenter()`
  - 控件初始化放 `initView()`，数据和默认状态放 `initData()`，由 Presenter 用 `ifViewAttached(view -> view.xxx())` 回调 View，不写 `if (isViewAttached()) { getView().xxx(); }`（`isViewAttached()` 已过时）。登录状态、持久化等不依赖 View 的语句不放进 `ifViewAttached`。不要在 `onCreate` 里自己 `setContentView`
  - 类注释、方法注释，关键节点用 CLog
  - `AndroidManifest.xml` 注册写完整相对类名，例如 `.module.loginui.view.LoginUiActivity`
  - 参考：commonLauncher 的 `module/loginui/view/LoginUiActivity.java`、`ILoginUiView.java`、`module/loginui/presenter/LoginUiPresenter.java`
- 没有 libCommFrame：按 `references/android-code-conventions.md` 的通用 MVP 写法，并参考目标模块现有页面的结构
- `target.json` 的 `project_subdir` 落在 `src/main/java/` 下时（如 `src/main/java/com/yw/xxx/module`），作为新建 Activity/Fragment 的包目录参考：仍按上面 `module/<页面名>/view|presenter` 的结构，放在这个包下。落在 `res/` 或其他位置时忽略，布局和资源仍按「落地路径」
- 用户明确说覆盖已有同名 layout/Activity 之后，只改 layout 和资源，不改业务逻辑

- `pages.json` 的 `organize` 为 `activity_fragments` 时，按一个 Activity 加多个 Fragment 生成，不把各页塞进同一个 Fragment 里显隐：
  - 一个 Activity 只 `loadRootFragment` 一个容器 Fragment。已有入口 Activity 时沿用，不为每个内容页新建 Activity
  - 容器在 `initData` 里 `loadMultipleRootFragment` 把子 Fragment 装入内容区，默认显示第一个导航目的地。侧栏点击走容器 Presenter，再 `showHideFragment` 到对应子页
  - 容器 Presenter 用 `ifViewAttached` 下发当前页。容器先切子 Fragment，再调用该子页的状态方法。同一目的地下的空态、搜索、联想、提示由子页自己显隐，不另开 Fragment
  - 子页没有业务时 `bindPresenter()` 返回 null。有 libCommFrame 时容器和子页都继承 `BaseFragment`
  - 参考 `PhoneContainerFragment`、`OperationContainerV2Fragment`：容器负责侧栏，`loadMultipleRootFragment` 装入内容区，`showHideFragment` 切换
  - 设备测试仍启动这一个 Activity，在 `onActivity` 里对容器已有的显示方法切页。不要为每个子 Fragment 再注册测试宿主 Activity

### 编码规范

命名、注释、日志、多语言按 `references/android-code-conventions.md`「编码规范」。新页面不是修 bug，不写修复注释。

## 各前端共同点

三个前端都先读本节，再读各自小节。

输出位置是 `target.json` 的 `project_path`，不再向用户要。同名页面文件（Android layout/Activity、`*View.swift`、ets 等）已存在则停下来问，不覆盖。只有 Android 读 `references/android-code-conventions.md`、写 layout / Activity。

**先读工程现有结构**：动手前先看工程里已有的页面目录、图片目录、文案机制、路由和资源登记方式，新文件都跟着工程现有写法放。`target.json` 有 `project_subdir` 时，鸿蒙和 iOS 的页面文件优先放进 `<project_path>/<project_subdir>/`，图片和文案仍放工程的资源目录和文案文件；Android 的用法见「Activity / Fragment」。各前端小节里的固定路径只在工程里找不到对应位置（如空目录）时兜底使用。各前端要看的点写在各自小节开头。

- 位置、尺寸按「坐标缩放」的单位，取 manifest 的 `bbox_dp`；字号见各前端生成约定
- 切图像素变了（同类压成同一尺寸，或收成 `.9`），控件尺寸和文字位置仍按 bbox，不跟着切图改。图片控件都写明宽高
- **图文按钮必须包在同一可点容器里，一个 id、一次点击**，内部图和字不再单独响应。按名配对：`btn_*`↔`tv_*`（去前缀）、`chip_*`↔`tv_chip_*`、`btn_nav_*`↔`tv_nav_*`
- 按压用按压图，选中用选中图。设计稿当前就是选中态的，初始带上选中。没有 `selected_file` 时不写选中态
- 不写业务点击。步骤 2.5 选了同一页面内切换，或 Android 选了「一个 Activity + 多个 Fragment」时，只接导航切换，不接拨号等业务点击
- 文案匹配 `^[\s\-]+$` 的项是虚线，用该前端的绘制方式按 bbox 摆放，宽的 2 倍小于高视为竖线，粗细至少 1 个单位。不进文案文件
- 文案按「多语言」
- 文字宽高随内容，不锁死 PSD 紧致框，否则视觉字号会被裁切。左对齐钉 bbox 左边；右对齐钉原框右缘；居中绕原框中点
- `texts[].is_bold` 为 true 时写该前端的粗体
- 文件 UTF-8 无 BOM，换行 CRLF，注释用中文
- 切图文件名与 manifest 的 `file` / `pressed_file` / `selected_file` 一致；`selected_file` 与 `pressed_file` 相同时只复制一份。从缓存区复制，同名冲突按「切图缓存区」处理

## iOS 生成约定

SwiftUI 页面文件。不生成 `.xcodeproj`。

先看工程：找含 `Assets.xcassets` 的 App 目录，View 放进它已有的视图目录（如 `Views/`），图片集放进这个 `Assets.xcassets`。已有 `Localizable.xcstrings` 时往里加条目，不另建 `.strings`。不改 `project.pbxproj`，在报告里提醒用户把新文件加进 Xcode 工程。工程路径是空目录时，按下面的相对路径直接写在工程路径下。

- `<页面名>View.swift`：外层 `ZStack(alignment: .topLeading)`，`frame` 为页面 pt 宽高。子视图位置、尺寸用 `bbox_dp`（此时即 pt），用 `.position` 按中心点对齐 bbox
- 字号用 `round(font_size / 倍率)`，粗体 `.fontWeight(.bold)`
- `Assets.xcassets`：每个切图**文件**建一个图片集，名字用文件名去掉扩展名。按钮的 `_normal`、`_pressed`、`_selected` 各是一个图片集，例如 `btn_ok_normal.imageset/btn_ok_normal@2x.png`，界面里用同样的名字引用。切图是目标像素，原样放进所选倍率的槽位（选 `@2x` 就是 `@2x.png`），`Contents.json` 只登记这一档。不另外缩放生成其他倍率
- 文案（工程没有文案文件时的兜底）：每种语言一个 `<语言>.lproj/Localizable.strings`（英文 `en.lproj`、简体 `zh-Hans.lproj`、繁体 `zh-HK.lproj`），界面用 `Text(LocalizedStringKey("<key>"))`
- 按钮：自定义 `ButtonStyle`，按 `configuration.isPressed` 换按压图；选中用 `@State` 变量换选中图
- 纯色圆角：`RoundedRectangle(cornerRadius:)`；虚线：`Path` + `StrokeStyle(dash:)`
- 同页切换：一个 View，内容用条件显隐。各自页面：每个页一个 View，图片和文案共用

## 鸿蒙生成约定

ArkUI ArkTS 页面，不生成完整 HAP 工程。

先看工程：工程路径是工程根时，找入口模块（`module.json5` 里 `type` 为 `entry`，通常是 `entry/`）作模块根；已是带 `src/main/ets` 和 `src/main/resources` 的模块则直接用。页面写进现有结构，并在 `src/main/resources/base/profile/main_pages.json` 的 `src` 里登记 `pages/<页面名>`（已有则不重复），否则页面无法路由。文案和图片放进该模块已有的资源目录。工程路径是空目录时，在它下面按同样相对路径建页面和资源，不写 `build-profile.json5`、`oh-package.json5`、`module.json5`，并提醒用户自己登记页面。

- `src/main/ets/pages/<页面名>.ets`：`@Entry @Component`，根为 `Stack`，宽高为页面 vp。子组件 `.position({ x, y })` 和 `.width` / `.height` 用 `bbox_dp`（此时即 vp）
- 字号用 `font_size_sp` 作 fp，粗体 `.fontWeight(FontWeight.Bold)`
- 图片放 `src/main/resources/base/media/`，引用 `$r('app.media.<name>')`
- 文案写进模块已有的各限定词目录的 `element/string.json`，引用 `$r('app.string.<key>')`。已有文件只追加，不删已有条目。都没有时的兜底：英文 `base/element/string.json`、简体 `zh_CN/element/string.json`、繁体 `zh_HK/element/string.json`
- 按钮：`stateStyles` 的 `pressed` 换按压图；选中用 `@State` 变量换选中图
- 纯色圆角：`.borderRadius()` + `.backgroundColor()`；虚线：`Divider` 或 `Line` 加 `strokeDashArray`
- 同页切换：一个页面里用条件渲染显隐。各自页面：每个页一个 ets，图片和文案共用

## 设备对照

步骤 8.5 起（设备测试与比对循环）的细则。步骤 8 静态对照、并经步骤 8.5 门禁确认「触发」之后才做；选「跳过比对」时不进入本节流程。用各前端自带的设备侧测试把目标页直接显示出来，填上设计稿里的示例数据，在测试里截图，再和效果图比对。不从首页一层层点进去，页面藏得多深都一样。

| 前端 | 设备侧测试 | 连接工具 | 能在哪台电脑上跑 |
|------|------|------|------|
| Android | `androidTest` 插桩测试 | adb | Windows / macOS / Linux |
| 鸿蒙 | `ohosTest` | hdc（不用 adb） | 装有 DevEco Studio 或 OpenHarmony SDK 的电脑 |
| iOS | 挂在 App 上的单元测试（宿主 XCTest） | Xcode 的 `devicectl`（真机）/ `simctl`（模拟器） | 只能 macOS |

### 测试代码共同约定

- 预览数据和宿主只写在测试源码目录里。正式代码不加预览分支、不加调试入口、不把页面改成可从外部启动
- 不接真实接口，不改点击业务。布局里已经是设计稿静态文案的，不另造第二套数据
- 数据从页面已有的显示接口填进去。接口缺方法、数据无法从外部填入时，停下列出缺的方法，等人工确认再加到正式代码
- 预览文案走正式模块的多语言资源，测试代码里不写汉字。缺的 key 按「多语言」追加到每份语言文件
- 每个页面一个测试类，类名带页面名（如 `LoginV2DesignPreviewTest`）。截图文件名固定 `app_design_<页面名>.png`，测试日志打印设备上的实际保存路径，供步骤 10 拉取
- 测试只建一次，以后每轮沿用。写之前列出要新增的文件，写完在报告里说明它们只在测试包里
- 测试源码按工程已有规范写。Android 测试类同样遵守 `references/android-code-conventions.md` 的命名、注释和日志规则
- 页面在测试里因为缺登录态、系统服务、别的进程而崩溃或白屏：停下报告崩溃栈，不改正式代码绕过去

### Android：androidTest

- 写在当前模块的 `src/androidTest/java/` 下。模块要有 `testInstrumentationRunner` 和 `androidTestImplementation` 的 `androidx.test.ext:junit`（自带 `ActivityScenario`）。缺依赖时停下列出要加的依赖，等人工确认再改 `build.gradle`
- 目标是 Activity：用 `ActivityScenario.launch(Intent)` 直接启动。测试和页面在同一进程，不要求页面 `exported`
- 目标是 Fragment：在 `src/androidTest/AndroidManifest.xml` 注册一个只给测试用的全屏宿主 Activity，测试启动它后把 Fragment 放进容器。不新增 `fragment-testing` 依赖，也不经过首页、登录、ViewPager
- `organize` 为 `activity_fragments` 时，目标是那个唯一的 Activity，按 Activity 的方式启动。在 `onActivity` 里对容器已有的显示方法切页，不为每个子 Fragment 再注册测试宿主
- 填数据：在 `scenario.onActivity` 里调用页面 `I<页面>View` 接口已有的显示方法
- 截图：`InstrumentationRegistry.getInstrumentation().waitForIdleSync()` 后调用 `getUiAutomation().takeScreenshot()`，PNG 存到被测上下文的 `getExternalFilesDir(null)`
- 库模块（如 `libCommLauncher`）的测试 APK 会把库本身打进去，自己测自己，不用另选依赖它的 application 当安装目标，也不会和设备上已装的正式应用（如平台签名的系统应用）签名冲突
- 已知限制：测试包有自己的包名，没有正式应用的系统权限和 `sharedUserId`

### 鸿蒙：ohosTest

- 写在 entry 模块的 `src/ohosTest/ets/test/` 下，用工程已有的 hypium 测试框架。工程没有 `ohosTest` 目录时，按 DevEco 默认结构新建，并在报告里提醒用户在 DevEco 里确认测试模块配置
- 目标页：`ohosTest` 里放一个测试专用页面，直接引用正式模块里的目标组件并传入预览数据，由测试 Ability 加载。不改正式路由，不用 `BuildProfile.DEBUG`，正式包里不留预览文件
- 截图：`@ohos.UiTest` 的 `Driver.create()` 后调用 `screenCap(<沙箱路径>)`，存进测试应用沙箱，日志打印实际路径

### iOS：宿主 XCTest

- 用挂在 App 上的单元测试目标（Host Application 指向 App），测试代码运行在 App 进程里。工程没有这种测试目标时停下，请用户在 Xcode 里新建；不改 `project.pbxproj`
- 目标页：测试里把窗口根视图换成 `UIHostingController(rootView: <目标View>(预览数据))`，等一轮 RunLoop 后用 `drawHierarchy` 把窗口画成图片
- 截图作为 `XCTAttachment` 保留，`lifetime` 设为 `.keepAlways`，步骤 10 从结果包导出
- 预览数据只在测试目标里，App 不加 `#if DEBUG` 分支

### 连接、编译和运行

共同约定：

- 先确认设备，再编译。没连上、未授权或离线：停下说明，不编译，不拿旧截图比对
- 多台设备用 AskUserQuestion 选一台，写入工作目录 `device.json`，以后轮次沿用。flavor、scheme、安装目标等问过的选择也记在这里
- 编译或测试失败就停，展示错误尾部，不用上一轮的图
- 截图拉回 `<工作目录>/device/round_<N>.png`（N 从 1 递增，多页面为 `round_<N>_<页面名>.png`），按 SKILL.md「预览目录」复制到 `.app_design_preview/<psd主名>/device/` 并给链接。截图里不是目标页就停下

```json
{"target": "android", "serial": "R58N123ABC", "flavor": "aosp13", "module": ":libCommLauncher", "round": 2}
```

`device.json` 只记本工作目录的选择；鸿蒙把 `serial` 换成 hdc 的 connect key，iOS 记 `udid`、`kind`（`device` / `simulator`）、`scheme`。

#### Android：adb

- `adb devices -l`，状态必须是 `device`。多台时 adb 命令加 `-s <序列号>`，Gradle 前设环境变量 `ANDROID_SERIAL`
- 从模块往上找 `gradlew`。用 `gradlew :<模块>:tasks --all` 找 `install...AndroidTest` 任务名。模块或依赖有多个 flavor 时问一次，有 `aosp13` 时放推荐位
- 不用 `connectedDebugAndroidTest`：它跑完会卸载测试 APK，存在测试包目录里的截图会跟着删掉。改为：

```
gradlew.bat :<模块>:install<变体>AndroidTest
adb -s <序列号> shell pm list instrumentation
adb -s <序列号> shell am instrument -w -e class <测试类全名> <runner组件>
adb -s <序列号> pull <日志里的截图路径> "<工作目录>/device/round_<N>.png"
```

- `am instrument` 输出里没有 `OK (1 test)` 就停，展示失败栈

#### 鸿蒙：hdc

hdc 来自 DevEco Studio 或 OpenHarmony SDK，先确认命令能执行；找不到就停下，提示安装或把 hdc 放进 PATH，不改用 adb。

- `hdc list targets`。输出是设备 connect key 才算连上；`[Empty]` 或没有设备则停下。选定后命令加 `-t <key>`
- 在工程根用 `hvigorw`（Windows 是 `hvigorw.bat`）构建 entry 的 HAP 和 `ohosTest` 测试 HAP。签名未配置导致装不上时停下说明，不代签

```
hdc -t <key> install -r <entry.hap>
hdc -t <key> install -r <ohosTest.hap>
hdc -t <key> shell aa test -b <bundleName> -m <测试模块名> -s unittest OpenHarmonyTestRunner -s class <测试套件名>
hdc -t <key> file recv <日志里的截图路径> "<工作目录>/device/round_<N>.png"
```

- 包名、模块名从 `module.json5` 读取。命令参数以工程所用的 DevEco 或 SDK 版本为准；报参数错误时停下展示输出，不猜测替代命令

#### iOS：xcodebuild test

只在 macOS 上做。当前系统不是 macOS：步骤 9 的测试代码可以先写好，到步骤 10 停下，说明 iOS 的编译和运行要在装有 Xcode 的 Mac 上做。不调用 adb，也不调用 hdc。

- 先用 AskUserQuestion 选真机或模拟器。找不到 `xcodebuild` 就停下，提示安装 Xcode。多个 scheme 时问一次。签名或描述文件失败时停下说明，不代签
- 真机：`xcrun devicectl list devices` 取 udid。模拟器：`xcrun simctl list devices` 取 udid，未启动则 `xcrun simctl boot <udid>`

```
xcodebuild test -scheme <scheme> -destination "id=<udid>" -only-testing:<测试目标>/<测试类> -resultBundlePath "<工作目录>/device/round_<N>.xcresult"
xcrun xcresulttool export attachments --path "<工作目录>/device/round_<N>.xcresult" --output-path "<工作目录>/device/round_<N>_attachments"
```

- `xcodebuild` 自己完成编译、安装和运行。当前 Xcode 的 `xcresulttool` 不支持导出附件时停下说明，不用旧图比对

### 比对与修改项

- 步骤 8 的静态对照和步骤 11 的设备比对共用本节格式。编号前缀区分来源：`S` 是步骤 8 静态对照，`D` 是步骤 11 设备比对，各自从 1 递增。步骤 8 的 S 项只记录，到步骤 11 和 D 项合在一次弹框里
- 每页先用 `compare_device.py` 出对比图：左边设计图、中间设备截图、右边差异图（差异越大越亮），脚本打印差异像素占比，只供参考，不据此自动判定。两张图尺寸不同时脚本报错，停在步骤 10 检查截图
- 展示顺序固定：设计图、设备截图、对比图三条链接，然后修改项表格，最后 AskUserQuestion。没有对比图链接不出弹框
- 并排看本轮设备图和 `mockups/default.png`（多页面再对 `mockups/pages/<页面名>.png`）。系统状态栏、导航栏不参与对照。动画只截到一帧时，动画位置不同不算必改项
- 不声称像素级一致。抗锯齿、1px 级差异标成可忽略，不放进必改项
- 每条必改项固定四段：

| 编号 | 设备上看到的现象 | 要改的文件和具体属性 | 不改的内容 |
|------|------|------|------|
| D1 | 标题比设计稿低约 6px | `res/values/dimens.xml` 的 `distance_48dp` 改为 `distance_42dp`，`fragment_login_v2.xml` 的 `tv_title` 引用新 dimen | 不改业务逻辑 |

- 修改项用 AskUserQuestion 多选，选项文字是「编号 + 现象」。末尾固定加「结束比对」选项。勾选提交即确认修改，不用再输入口令
- 改完回到步骤 10 重跑同一个测试，截图名的轮次 N 加 1，再出对比图和新一轮弹框
- 修改仍按本次前端的生成约定写；测试数据只改测试代码
- 改动是修正上一轮生成的页面，注释按 `references/android-code-conventions.md`「注释」写，不写流水式修复注释

## 失败处理

| 情况 | 处理 |
|------|------|
| PSD 无法打开，或脚本非 0 退出（常见原因：`reuse_of` 指向不存在的示例；`states` / `pressed_layer_ids` / `pages.json` 里的图层 id 不存在；有 `states` 或用 `--pages` 却没给 `--psd`） | 报告 stderr，修正计划或参数，停在当前阶段 |
| 缺 psd-tools / Pillow | 提示执行 `pip install -r "<本包>/scripts/requirements.txt"`，停止 |
| 写完 `.9` 后又变回旧内容 | Android Studio 的 `.9` 编辑器开着同一文件时会把旧内容存回去。写图前请用户关闭该编辑页，写完复查四边黑线 |
| Studio `.9` 编辑器里出现红色斜纹 | 这是「Show lock」遮罩，不是错误，拉伸线仍按「.9 铁律」第 2 条 |

## 脚本用法

基本命令见 SKILL.md 各步骤。脚本未传 `--size` / `--dpi` 时默认 `1024x600`、dpi `160`，实际传什么由「参数弹窗」和「坐标缩放」决定。

效果图的两种附加用法：

```
python "<本包>/scripts/export_mockups.py" --workdir "<workdir>" --psd "<psd>" --pages "<workdir>/pages.json"
python "<本包>/scripts/export_mockups.py" --workdir "<workdir>" --psd "<psd>" --buttons "<workdir>/button_candidates.json"
```
