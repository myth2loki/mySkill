# qrn-cli 命令手册（Fabric 升级相关）

> 只有 `upgrade-to-fabric` / `fabric-fix` / `fabric-doctor` 支持 `--cwd <项目路径>`；其余命令（如 `qrn install`）要先 `cd` 进项目目录，传 `--cwd` 会直接报错。
> 本手册只覆盖 Fabric 升级链路，参数以 `qrn <cmd> --help` 为准。版本基线不写在文档里：跑 `qrn fabric-doctor` 看 FD003。

## qrn upgrade-to-fabric — 升级到 Fabric 新架构（主入口）

```bash
qrn upgrade-to-fabric                       # 完整升级流程
qrn upgrade-to-fabric --scan-only           # 仅扫描，不改动（先跑这个）
qrn upgrade-to-fabric --scan-only --scans=native,fonts  # 只跑指定扫描器
qrn upgrade-to-fabric --dry-run             # 预览依赖 / 配置升级，不写盘
```

| 选项 | 说明 |
|------|------|
| `--dry-run` / `-d` | 预览完整升级操作，不实际执行 |
| `--force` / `-f` | 强制升级，跳过兼容性检查；除非用户明确要求，否则不要用 |
| `--config <path>` | 指定配置文件路径 |
| `--scan-only` | 仅扫描不执行升级，默认跑全部扫描器。**体检第一步永远先跑它** |
| `--scans=<a,b>` | 限定扫描器，逗号分隔。可选：`native`、`fonts`（不传 = 全部） |

**内部扫描器**（`src/lib/upgrade-to-fabric/`）：compatibility-analyzer、native-module-scanner、
qrn-dependency-auditor、version-checker、config-updater、dependency-upgrader、upgrade-reporter。

**产物**：
- `.fabric-migration-report.json` — NativeModule / requireNativeComponent / deprecated API 等扫描报告。
- `font-weight-conflict-report.json` — 跑到 fonts 扫描器时生成，列出 fontWeight < intrinsic 的真实字重冲突。
- `fabric-migration-checklist.md` — 部分 qrn-cli 版本会生成的升级清单；若不存在，以 JSON 报告和命令输出为准。

这些是过程产物，默认不提交。若用户要保留报告，先确认保留位置和形式；否则在最终回复中摘要即可。

**版本注意**：`upgrade-to-fabric --dry-run` 的依赖预览可能滞后。目标版本必须是：

```json
"qunar-react-native": "git+ssh://git@gitlab.corp.qunar.com:qrn/qrn-js.git#<基线 tag，见 fabric-doctor FD003>"
```

改完 `package.json` 后执行 `qrn install` 刷新 `qrn-77.lock`。lock 文件是生成物，
禁止用 patch/Edit/sed 直接编辑。

**验证版本看 lock 的 specifier，不看 `version` 字段**：`node_modules/qunar-react-native/package.json` 的
`version` 字段是 qrn-js 包的内部版本（例如 tag `v8.1.x` 装出来内部 `version` 可能显示 `7.1.8`），
两者不对应。核对基线要看 `qrn-77.lock` 里该依赖的 `specifier` 及其 resolved ref（`qrn fabric-doctor` 的 FD005 就是这么判的），
或 `package.json` 里的 git url tag。别用 `version` 字段判断升没升成功。

## qrn fabric-fix — 自动修复常见代码问题（T2 codemod 入口）

```bash
qrn fabric-fix --all --dry-run              # 预览全部修复（先这个）
qrn fabric-fix --all                        # 确认后跑全部
qrn fabric-fix --fix keys,uimanager         # 只跑指定 fix
qrn fabric-fix --fix viewproptypes --dry-run
```

| 选项 | 说明 |
|------|------|
| `--all` / `-a` | 运行所有可用 fix |
| `--fix <a,b>` | 指定 fix，逗号分隔。当前源码支持：`keys` / `viewproptypes` / `uimanager` / `imgabs` |
| `--dry-run` / `-d` | 预览，不写盘。**每次先用它** |
| `--cwd <path>` | 目标项目路径（默认当前目录） |

**三个 fix 的含义**：
- `keys` — 替换 `key={Math.random()}` 为稳定 key。
- `viewproptypes` — 将 ViewPropTypes 从 react-native 迁到独立包（deprecated-react-native-prop-types）。
- `uimanager` — 移除未使用的 UIManager import。
- `imgabs` — 把带 `position:'absolute'` 的 `<Image>` 包一层 View，处理 iOS Fabric 下 Image absolute 不上屏。

**关于 vendored 安装产物的命中**（历史上被描述成"glob 不排除 extension/"，根因其实是另一个）：
codemod 的扫描根是 `fs.existsSync(src) ? src : 项目根`。项目有 `src/` 时压根不会碰到
`extension/` / `qextension/`；只有**没有 `src/` 目录**的项目才会 fallback 到项目根扫进去。
现在这三个目录（`extension` / `qextension` / `codegen`）已加进各 codemod 的 `IGNORE_DIRS`，两条路都堵上了。
- 仍看到命中它们 → 是 qrn-cli 的问题，报给维护者，不要在业务项目里绕。
- `viewproptypes` 需要项目能解析 `deprecated-react-native-prop-types`（多数 QRN 工程 node_modules 根部已带），落盘后核对新增 import 无误。
- 落盘后跑 `qrn fabric-doctor`，FD011 会告诉你还有没有残留 —— 不用自己数命中。

`viewproptypes` fix 的 T1/T2 归属：`ViewPropTypes` 从 `'react-native'` 导入时升 qrn-js 版本救不了（不同包），只能靠此 codemod，属 T2；详见 constraints.md 的 import 源判定。

## qrn upgrade-to-rn77 — 升级到 RN 0.77（Fabric 的前置）

```bash
qrn upgrade-to-rn77                 # 升级到 0.77
qrn upgrade-to-rn77 --upgradeCode   # 连带代码适配
```
项目若还没到 0.77，先走这个再谈 Fabric。

## qrn upgrade-code — 仅代码升级

```bash
qrn upgrade-code --path <项目路径>
```
透传参数给 `@qnpm/qrn-upgrade-ai`，只做代码升级。跑完通常提示继续 `qrn upgrade-to-rn77 --upgradeCode` 升依赖与配置。

## codemods/ 独立变换

qrn-cli 仓库的 `codemods/` 下另有几个 jscodeshift 变换，需确认是否已接进 `fabric-fix` 或需要单独跑：
- `wrap-image-absolute.js` — 已接入 `qrn fabric-fix --fix imgabs`。
- `fix-native-modules-bridge.js` — NativeModules bridge 相关变换。
- `replace-deprecated-packages.js` — 替换已废弃三方包 import（如 viewpager → pager-view）。
- `scan-font-weight-conflict.js` — 字重冲突扫描（也经 `upgrade-to-fabric --scans=fonts` 触发）。

⚠️ 这几个的确切调用方式（是否有对应 `qrn` 子命令、还是用 `qrn shift` / `jscodeshift -t` 直跑）
**需在使用前用 `qrn --help` 或读 `src/commands/` 确认**，不要凭本手册假设参数。

## agent 与工具的分工

- 工具先行：扫描、版本预览、可控 codemod 优先交给 qrn-cli。
- agent 补齐：工具未覆盖、输出过时、只给出风险但不给修复的情况，由 agent 读源码、做小范围修改。
- 不要因为没有现成 codemod 就停止；只要 Paper 兼容可说明、改动范围可控，就继续完成升级。

## 辅助命令
- `qrn doctor` — 环境体检。
- `qrn check` — 项目检查。
- `qrn install` — 根据 `package.json` 安装依赖并刷新对应 lock 文件（RN77 为 `qrn-77.lock`）。
  依赖版本变更后必须用它更新 lock，禁止手改 lock。
- `qrn --help` / `qrn <cmd>`（不带参数常打印 usage）— 查最新参数，**以它为准**。
