# Qunar Android QRN host/port 配置

## 两层配置

### 工作区 QRN CLI

`~/.qrndebugrc-<hybridId>` 不是手机端运行配置。2026-11-24 实测文件包含：

```json
{
  "username": "",
  "hybridId": "gl_home_rn",
  "pageName": "",
  "debugInChrome": false,
  "debugMode": false,
  "minify": false,
  "splitMode": false,
  "initProps": {}
}
```

本机 `@qnpm/qrn-cli` 的行为是：

- `qrn run` 通过 `--port` 设置 Metro 端口；未指定时从 `8111` 开始扫描可用端口。
- host 从 `os.networkInterfaces()` 的非环回 IPv4 地址中选择，不使用 `.qrndebugrc-*` 里的 host 字段。
- 因此想在工程侧“写死” Android 宿主的调试地址，改 `.qrndebugrc-*` 不会生效。

### Android App 私有 SharedPreferences

设备侧实际路径通常是：

```text
/data/data/<package>/shared_prefs/<package>_preferences.xml
/data/user/0/<package>/shared_prefs/<package>_preferences.xml
```

`/data/data` 在当前设备上是 `/data/user/0` 的入口，二者指向同一 App 数据目录。

关键字段：

- `debug_http_host`：全局调试地址，格式为 `host:port`。
- `key_js_bundle_load_way_data`：XML 转义后的 JSON 数组，每条记录按 `hybridId` 区分，常见字段包括 `host`、`port`、`envType`、`debugMode`、`splitMode`、`pageName`、`initProps`。

`com.quanr.react.native.xml` 不是 host/port 主配置。实测主要内容是 `hybridid` 和 HybridId 列表，不要把它误当成调试地址文件。`QRNQPInfoConfig.xml` 保存 QP/bundle 元数据，也不负责设置 Metro host/port。

## 2026-11-24 实机证据

设备：Honor `TFY-AN00`。以下地址仅用于说明宿主之间可能不同，后续会随局域网变化。

`com.Qunar`：

```text
/data/data/com.Qunar/shared_prefs/com.Qunar_preferences.xml
debug_http_host=100.80.141.28:8111
gl_home_rn=100.80.141.28:8111
f_q_design_demo_rn=100.80.141.28:8114
gl_poi_rn=100.80.141.28:8114
```

`com.qunar.moudle`：

```text
/data/data/com.qunar.moudle/shared_prefs/com.qunar.moudle_preferences.xml
debug_http_host=192.168.2.1:8081
gl_home_rn=100.80.141.28:8111
f_q_design_demo_rn=127.0.0.1:8112, debugMode=true
gl_poi_rn=192.168.2.1:8081, envType=RELEASE
```

本项目详细方案也记录了测试宿主配置与 `splitMode` 失败案例：
`/Users/qitmac001356/Documents/dev/aiProjects/siduMap/北京周边游频道-前端技术方案-详细-v1.0.md` 第 148-155 行。

## 只读排查

先确认设备与包名：

```bash
adb devices -l
adb shell pm list packages | rg 'com\.Qunar|com\.qunar\.moudle'
```

查找顺序固定为 **`com.Qunar` 优先**：设备上有 `com.Qunar` 时先以它作为宿主，再考虑 `com.qunar.moudle` 等测试宿主。`com.Qunar` 多数情况不可调试（`run-as` 报 `package not debuggable`），这时也不能直接跳过：用 scheme 启动它，再从 `adb logcat` 的 `pageload_monitor/qploaduse` 看 `ext.qpUrl` 确认实际 bundle 来源；需要改 host/port 时优先用宿主内的 QRN 调试界面。

确认 App 可调试并列出配置文件：

```bash
adb shell run-as com.Qunar ls -l shared_prefs
adb shell run-as com.qunar.moudle ls -l shared_prefs
```

读取默认偏好文件：

```bash
adb exec-out run-as com.Qunar cat shared_prefs/com.Qunar_preferences.xml > /tmp/com.Qunar_preferences.xml
adb exec-out run-as com.qunar.moudle cat shared_prefs/com.qunar.moudle_preferences.xml > /tmp/com.qunar.moudle_preferences.xml
```

如果文件存在但无法读取，先检查 `run-as` 是否报 `package not debuggable`。不要用普通 `adb shell cat` 绕过，也不要假装能从 release App 直接读到私有目录。

## 修改边界

只有在用户明确要求修改 QRN 调试地址时才执行。

1. 备份当前 XML，并记录目标 `package`、`hybridId`、原 host/port。
2. `adb shell am force-stop <package>`，确保进程退出后再改文件。
3. 将 XML 拉回本机，按 XML 解析器读取 `key_js_bundle_load_way_data`，再按 JSON 解析器更新目标 `hybridId` 条目。
4. 写回前同时校验 JSON 和 XML，确认没有改坏其他 hybrid 条目。
5. 写回设备后检查文件仍位于 `shared_prefs`、仍可被 `run-as` 读取。
6. 只启动一次 App，随后用日志验证 `qpUrl`，不要反复启动同一 root view 容器。

宿主固定 `debug_http_host` 时，scheme 里的 `host`、`port` 可能被忽略。需要改哪个位置，应以现有配置结构和启动后的 `qpUrl` 为准，而不是只看 deeplink。

## 修改后验证

可靠判定链：

```text
logcat pageload_monitor/qploaduse
  -> ext.qpUrl 的 host/port 符合预期
  -> 下载同一 bundle URL
  -> 计算 SHA256
  -> 搜索当前代码独有 marker
```

可用本机脚本：

```bash
node tools/verify_android_qrn_source.mjs \
  --serial <serial> \
  --expected-origin http://<lan-ip>:<port> \
  --marker <当前代码独有字符串>
```

`bundleFrom=online` 是统计分类，本地 Metro bundle 也可能出现该值，不能作为代码来源证据。

## 已知失败方式

- `qunarAutoTest/openSchema` 搭配 `qrn-debug` 注入地址曾直接造成宿主白屏；不要再用这种方式验证 host/port。
- `DevSchemaProcessorActivity` 会改写 `com.quanr.react.native` 中的 `hybridid` 与 HybridIdConfigure 列表，副作用包括白屏和错误路由。
- `qunaraphone://ymfedebug` 可能是空白页；`qunaraphone://flighttools/setting` 是通用服务配置页，都不是可靠的 QRN host/port 编辑器。
- App 运行中修改 `SharedPreferences` 可能被进程内存中的旧值回写覆盖。
- 只改 XML 就宣布成功不够；必须重新启动并验证实际 `qpUrl`。
