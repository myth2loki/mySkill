# iOS Learning Log

This file is append-only evidence for verified, reusable, non-obvious iOS lessons. Canonical procedures live in the other references; this log preserves when and why a lesson entered the skill.

Current policy: this skill verifies physical iPhones only, and WDA is mandatory before behavioral verification. Older entries that mention simulators, `idb`, simulator XCUITest, or physical XCUITest record past evidence or superseded options; they are not runnable paths or fallbacks.

## 2026-12-05 | WDA | Pin the known-good runner instead of selecting by directory

- Symptom: The same physical iPhone passed with one WDA build, then a later run switched to other local `derived-*` builds, ending in `Exiting due to IDE disconnection` or `MIInstallerErrorDomain code 13`.
- Cause: `test-without-building` still installs the runner referenced by the selected xctestrun. Choosing by directory scan or modification time changes the installed WDA product even without manually uninstalling the app.
- Fix: Pin the xctestrun path, xctestrun SHA256, runner executable SHA256, Apple Team ID, derived-data path, and architecture. Run `wda_preflight.sh check` before installation and `wda_preflight.sh start` to reject hash, signing, install, DTX, transport, and readiness failures.
- Evidence: Known-good appium runner xctestrun `f38379044896da37d643d61ff1579867127cc20a4cca6d13888e2fdc9967b668`; runner executable `260f6bc8f534a43f2d2a22e19ce0303fd7490c14acc7c2855be48dfff8d50764`; other builds had different executable hashes and failed at install/runner stages.
- Scope: general
- Tags: wda,pinned-runner,artifact-selection,miinstaller,dtx,preflight

## 2026-12-05 | Device | Stop before WDA when the USB data link is absent

- Symptom: CoreDevice still lists the physical iPhone over `localNetwork`, but `ioreg` has no `SupportsIPhoneOS`, usbmux USB returns an empty list, and `tidevice` reports `conn_type=network`.
- Cause: Network visibility does not prove a working USB data cable. Continuing into DDI or WDA installation turns a physical-link problem into misleading runner/install errors.
- Fix: Require three consecutive USB probes across `ioreg`, `pymobiledevice3 usbmux --usb`, and `tidevice`. If any probe is absent or unstable, stop at `stage: usb`, tell the user the data cable is the first suspect, and require a known-good charging-and-data cable.
- Evidence: Current iPhone XS Max preflight consistently returned `ioreg_supports_iphoneos_hits=0`, `usbmux_usb_udids=none`, and `tidevice_conn_type=network`, while `devicectl` still showed the physical device over `localNetwork`.
- Scope: general
- Tags: usb,data-cable,preflight,tidevice,pymobiledevice3,physical-device

## 2026-12-05 | Device | Charging does not prove the USB data path

- Symptom: The iPhone displayed “正在充电” while connected to the Mac, but `ioreg` had no `SupportsIPhoneOS`, the usbmux USB list was empty, and `tidevice` continued to report `conn_type=network`.
- Cause: Charging proves only the power path. It does not prove `D+/D-` data lines, a charge-only cable, or a usable developer transport.
- Fix: Stop at `stage: usb`; say that the data cable is the first suspect; keep the Mac port unchanged and replace only the cable with a known-good charging-and-data cable before rerunning preflight. If the replacement passes, the original cable is confirmed; if not, inspect the Mac/phone port.
- Evidence: User observed the iPhone charging while three independent software probes showed no USB data link, while CoreDevice still listed the phone over `localNetwork`.
- Scope: general
- Tags: usb,charging,power-only,data-cable,preflight,physical-device

## Entry Format

```markdown
## YYYY-MM-DD HH:MM:SS TZ | Area | Title

- Symptom:
- Cause:
- Fix:
- Evidence:
- Scope: general | project
- Tags:
```

## 2026-11-11 | Device automation | Physical-device UI injection is not idb

- Symptom: `idb ui tap` rejected the connected iPhone with `Target is not a simulator`.
- Cause: idb implements UI injection for simulator targets, not physical devices.
- Fix: Use `devicectl` for physical screenshots, deeplinks, launch, and install; use WDA for physical taps. Simulator taps use `idb` or simulator XCUITest.
- Evidence: Reproduced against a connected iPhone; simulator-only error returned.
- Scope: general
- Tags: idb, devicectl, physical-device

## 2026-11-11 | XCUITest | Runner exits 74 after 30 seconds

- Symptom: The runner installed and printed `Running tests...`, then exited after about 30 seconds with code 74 before establishing the IDE connection.
- Cause: The DTX/XCTest runner control channel was refused or disconnected.
- Fix: Preserve `.xcresult`, stop retrying the physical runner, and use WDA or deterministic deeplinks. Simulator XCUITest remains simulator-only.
- Evidence: `DTXConnection` channel refusal and exact 30-second runner exit.
- Scope: general
- Tags: xcuitest, dtx, code-74

## 2026-11-11 | Deep links | `--payload-url` can look like a broken scheme

- Symptom: The app started but remained on its home page.
- Cause: The URL was placed only into cold-start launch options and was not consumed by the host router.
- Fix: Launch the app, then call `devicectl device process openURL`.
- Evidence: Home-page result was reproducible with payload launch and disappeared with `openURL`.
- Scope: general
- Tags: deeplink, devicectl, launch

## 2026-11-12 | Native bridge | Programmatic callback does not prove delegate correctness

- Symptom: A bridge path appeared to work while a real native interaction did not.
- Cause: The test invoked the RN handler directly and bypassed the SDK selector/delegate.
- Fix: Verify the SDK header and test delegate, native event, and RN state as separate layers.
- Evidence: Guessed selector compiled but could not fire from real SDK interaction.
- Scope: general
- Tags: native, callback, event, sdk

## 2026-11-14 | OCR | Poll accurate OCR instead of sleeping

- Symptom: Fixed page waits were both slow and flaky.
- Cause: Page load time varied, and `swift -e` recompiled the OCR helper on every attempt.
- Fix: Precompile accurate Vision OCR, cap width near 750 px, serialize sessions, and poll until expected text appears.
- Evidence: End-to-end wait improved from 27.47 seconds to 8.96 seconds in the same flow; concurrent OCR degraded to 35 to 52 seconds.
- Scope: general
- Tags: ocr, vision, waiting, performance

## 2026-11-14 | React Native | Pooled event fields become null

- Symptom: A camera or map event payload was valid at the callback boundary but became null in the deferred state update.
- Cause: The React Native synthetic event was read after the event lifecycle had been recycled.
- Fix: Copy `event.nativeEvent` synchronously before calling state dispatch.
- Evidence: Null payload disappeared after synchronous extraction.
- Scope: general
- Tags: react-native, syntheticevent, payload

## 2026-11-14 | Device transport | CoreDevice visibility is not an Xcode destination

- Symptom: `devicectl list devices` showed the phone, but `xcodebuild` reported no matching destination.
- Cause: The device was visible over localNetwork while the Xcode DVT/DDI tunnel was disconnected.
- Fix: Check verbose tunnel/DDI state, connect USB, toggle local-network state, and use compile-only validation if needed.
- Evidence: `transportType=localNetwork`, disconnected tunnel, and no `id:<UDID>` destination.
- Scope: general
- Tags: devicectl, xcodebuild, ddi, local-network

## 2026-11-14 | UI assertions | `exists` is not `isHittable`

- Symptom: An automated tap passed existence checks but did not interact with the intended UI.
- Cause: The matching node was present inside a covered or `pointerEvents='none'` container.
- Fix: Poll `isHittable` for controls that must receive input and assert the state driven by the action.
- Evidence: The node existed while hit testing failed until the overlay state changed.
- Scope: general
- Tags: xcuitest, hittable, pointer-events

## 2026-11-14 | Evidence | Compile and real-device UI are different results

- Symptom: A change was described as verified even though no device UI path had run.
- Cause: Build success and native bridge injection were treated as end-to-end proof.
- Fix: Label compile, simulator, physical install, physical UI, real gesture, and cross-platform results separately.
- Evidence: Several native and event failures only appeared after final install and real callback injection.
- Scope: general
- Tags: verification, evidence, reporting

## 2026-11-14 15:24:43 CST | device | Patching a device-only app to iossim can cold launch but crashes inside JavaScriptCore

- Symptom: After rewriting device app/framework platform load commands to iossim and ad-hoc signing, the app reaches home and privacy UI, but any JSC React Native page crashes with EXC_BAD_ACCESS in JSString GC, JSRopeString, or DFG JIT.
- Cause: The app is not a genuine simulator build; device-only static libraries and compiled code are being run in an unsupported mixed simulator environment. JSC memory/ABI corruption is a secondary symptom.
- Fix: Do not use platform-patched device apps as simulator evidence. Use a real simulator-slice build or a physical device; verify archive members with vtool -show-build and treat platform IOS as device-only.
- Evidence: 84 Pods .a and 1310 QRNLib arm64 objects reported platform IOS; real simulator build failed at AppInfoLib/QNRReportUidInfo.o. Patched app reproduced EXC_BAD_ACCESS in JSString::visitChildren, JSRopeString::resolveRope, and DFG StrengthReduction across 5 crash reports, including with JSC_useJIT=false.
- Scope: general
- Tags: simulator,device-only-binaries,javascriptcore,react-native,code-signing,mach-o

## 2026-11-14 16:00:26 CST | native | Baidu Map Metal pipeline aborts on iOS 27 due depth and stencil format mismatch

- Symptom: Opening a QRN map page on iOS 27 simulator aborts in MTLReportFailure while BMKMapView initializes; depthAttachmentPixelFormat Depth32Float and stencilAttachmentPixelFormat Stencil8 are rejected.
- Cause: Baidu Map SDK Metal render pipeline configures incompatible depth/stencil attachment formats; iOS 27 Metal validation now treats this as fatal during BMKMapView creation.
- Fix: Call +[BMKMapView setBaiduMapSDKMetalEnable:NO] before creating BMKMapView to use the OpenGL path until the Baidu SDK fixes its Metal pipeline.
- Evidence: iPhone 18 Pro iOS 27.0: QDestination ran through Metro, API 200 and createView, then aborted in BMapMetalView/CTextRenderer. Metal log reported depthAttachmentPixelFormat MTLPixelFormatDepth32Float and stencilAttachmentPixelFormat MTLPixelFormatStencil8 must match. LLDB setBaiduMapSDKMetalEnable:NO made the same case pass; map, bubbles and list rendered, no new crash report.
- Scope: general
- Tags: ios27,baidu-map,metal,opengl,bmkmapview,simulator,qrn

## 2026-11-14 16:44:25 CST | native | Warm map page is not proof that simulator cold launch is stable

- Symptom: An existing map page keeps running, but after terminating and relaunching the host it crashes repeatedly; iOS 27 aborts in Baidu Map Metal validation, while a device-only host moved to iOS 26 simulator can later crash in JavaScriptCore.
- Cause: The warm process already initialized BMKMapView and bypassed cold-start Metal pipeline creation. A separately booted iOS 26 simulator did not make the same device-only binary valid; it merely moved the failure to JavaScriptCore.
- Fix: Treat terminate/relaunch as a new test case. On iOS 27, disable Baidu Metal before BMKMapView creation or use a physical device. Do not copy a device-only app bundle to another simulator and call it simulator evidence; use a genuine simulator-slice build or physical device.
- Evidence: 2026-11-14: page was usable at 16:21; after terminate at 16:24:51, iOS 27 produced identical BMKMapView/MTLReportFailure crashes at 16:26:52, 16:27:35, and 16:28:33 with Depth32Float/Stencil8 mismatch. The same app on iOS 26.3 crashed at 16:42:35 in JSC JSRopeString. A pre-existing 15:53:27 report had the same Metal stack.
- Scope: general
- Tags: simulator,cold-launch,baidu-map,metal,javascriptcore,device-only-binary,rn

## 2026-11-16 15:26:34 CST | logging | Qunar HotDog T 值未下发时请求在路由层失败

- Symptom: 真机业务请求进入 failCallback，页面提示网络请求失败
- Cause: 设备日志出现 hotdog_added_failed:下发配置返回空，随后 FCA 路由 HTTP 690，说明当前宿主没有该 T 值配置，请求未到达业务接口
- Fix: 同时核对 RN 请求日志、hotdog_added_failed、fca?qrt=<T值> 状态码和后端路由配置；不要先怀疑业务入参或响应字段
- Evidence: iOS 真机日志记录 content_flight_common_suburbPois 请求参数、hotdog 配置缺失、FCA 690 和 RN RequestError；移除临时测试钩子后请求文件无 diff
- Scope: general
- Tags: qunar,hotdog,network,logging,ios-device

## 2026-11-16 16:03:52 CST | rn | QRN debug bundle 不代表 __DEV__ 为 true

- Symptom: 通过 qrn-debug 深链进入调试页，页面仍命中生产分支或显示仅开发环境可用
- Cause: QRN 的 qrcodeType=qrn-debug 与实际 JS bundle 中的 __DEV__ 不是同一判定；当前宿主加载 dev=false bundle 时 __DEV__ 为 false
- Fix: 调试页不要只用 __DEV__ 做入口门禁，改用显式 URL 参数、独立隐藏路由或宿主环境能力位；请求逻辑仍可正常执行
- Evidence: iOS 真机同一页面自动执行 3 次 QHotDogNetWork.postRequest，但截图因 __DEV__=false 显示仅开发环境；移除门禁后探针 UI 正常
- Scope: general
- Tags: qrn,rn,debug,bundle,ios-device

## 2026-11-16 17:36:44 CST | xcuitest | test-without-building must reuse build-for-testing DerivedData

- Symptom: test-without-building succeeds but executes 0 selected tests
- Cause: The command used default DerivedData and selected a stale xctestrun/test bundle
- Fix: Pass the same -derivedDataPath used by build-for-testing to test-without-building
- Evidence: Without the shared path: Executed 0 tests; with ios-uitest/build: testAroundCityDetailCases executed and passed
- Scope: general
- Tags: xcuitest,deriveddata,test-without-building

## 2026-11-16 18:42:17 CST | xcuitest | RCT debug alerts require any-element label lookup

- Symptom: XCUITest repeatedly checked app.buttons["好"] while a native RCT Alert stayed on screen and intercepted the next map tap.
- Cause: The debug alert action was exposed as a plain labeled element rather than XCUIElementTypeButton.
- Fix: Dismiss known alert labels with an any-descendant elementWithLabel helper and keep a coordinate fallback keyed by the visible Alert title.
- Evidence: SiduMapUITests testAroundCityDetailCases: first run failed after coordinate tap; any-element dismissal then passed 1 test, 0 failures in 62.282s.
- Scope: general
- Tags: xcuitest,rct-alert,debug-alert,element-type

## 2026-11-18 14:46:32 CST | ocr | OCR wait text must be unique to the target page

- Symptom: open-wait reported a target match immediately while the app was still on the home page
- Cause: The expected word also appeared in a home-page promotion, so OCR substring matching produced a false pass
- Fix: Choose a phrase unique to the destination screen, such as the page title, or assert absence of home-only text as well
- Evidence: Expected 周边游 matched the home-page banner before QDestination finished opening; waiting for 北京周边怎么玩 avoided the false positive
- Scope: general
- Tags: ocr,automation,false-positive

## 2026-11-18 20:33:05 CST | native | iOS 27 requires complete UIScene lifecycle adoption

- Symptom: App exits immediately on launch with EXC_BREAKPOINT/SIGTRAP at UIApplicationEvaluateRuntimeIssueForNoSceneLifecycleAdoption.
- Cause: Declaring UIApplicationSceneManifest alone is insufficient; the app must provide a UISceneDelegate that binds a window to the UIWindowScene.
- Fix: Add a UISceneDelegate configuration and SceneDelegate, reuse or create the window with the UIWindowScene, call makeKeyAndVisible, and forward lifecycle and URL callbacks.
- Evidence: Crash stack reproduced before fix; after implementing BusinessApp.SceneDelegate, two device cold launches stayed alive for 4s and 15s and rendered the business page with no new crash report.
- Scope: general
- Tags: ios27,scene-lifecycle,startup,crash

## 2026-11-18 21:08:37 CST | device | Duo 双屏设备截图必须指定激活显示

- Symptom: devicectl capture screenshot 返回 1398x2034 的纯黑图，即使设备已解锁、应用进程存活
- Cause: 设备存在外屏 LCD 与内屏 LCD-1，默认抓取 primary 外屏；外屏 backlightState 为 off，当前激活内屏有独立 uniqueId
- Fix: 先运行 devicectl device info displays，确认 active=true 且背光开启的显示，再用 --display-unique-id 抓取
- Evidence: displays 显示 LCD active=false/backlight off、LCD-1 active=true/backlight on；改用 --display-unique-id 123-456-789 后连续截图均为正常业务首页，应用 PID 8420 保持存活
- Scope: general
- Tags: devicectl,duo,foldable,screenshot,display,black-screen

## 2026-11-19 00:14:37 CST | device | Duo multi-display simulator screenshots require explicit display selection

- Symptom: A booted Duo2 app process is healthy and visible in Simulator, but simctl screenshot without --display writes an all-black image.
- Cause: Duo2 exposes multiple integrated displays. The default capture selected LCD-1 (display 3), while the app window was rendered on LCD (display 1).
- Fix: Run simctl io <device> enumerate, identify the display containing the app, then capture with simctl io <device> screenshot --display=1 <file>.
- Evidence: Process stayed alive; enumerate listed integrated LCD (1398x2034) and LCD-1 (2007x2853); default display 3 captured black, --display=1 captured the live privacy-policy UI and Duo test overlays.
- Scope: general
- Tags: simulator,duo,multi-display,screenshot,black-screen

## 2026-11-19 11:14:31 CST | ui | Foldable host may shrink content view while UIScreen width stays full

- Symptom: A three-column native photo picker rendered its third column under an iPhone Duo system occlusion strip.
- Cause: The host resized the page view to 382pt but the picker used kScreenWidth/[UIScreen mainScreen].bounds.width=466pt; the collection, cells, footer, and album overlay all inherited the full-window width.
- Fix: Drive picker and subview geometry from the active view/collection bounds, update item and footer sizes in layoutSubviews, and keep ordinary full-width phones on the existing three-column formula.
- Evidence: Duo2 466x678 window with 382pt content: third check right=375<382; iPhone 18 Pro 402pt full width: three item buttons right=395<402; BUILD SUCCEEDED; no UICollectionView inconsistency logs.
- Scope: general
- Tags: duo,foldable,uilayout,uicollectionview,simulator

## 2026-11-19 12:33:37 CST | ui | Avoid collection footer sizing solely for safe-area spacing

- Symptom: Rotating a picker logs UICollectionView internal inconsistency: attempted to apply layout attributes to a nil view for a section footer.
- Cause: The flow layout had a non-zero footerReferenceSize, but the collection view supplied no footer supplementary view; changing the footer size during rotation exposed the invalid layout attributes.
- Fix: Use contentInset.bottom for extra scroll spacing instead of footerReferenceSize when there is no footer view, and compare insets before assigning to avoid repeated layout updates.
- Evidence: Duo2 simulator, open group picker + grid, portrait 669x951 and landscape 951x669 round trips; footerReferenceSize=0, contentInset.bottom=34; app logs after 2026-11-19 12:26:17 had no UICollectionView inconsistency.
- Scope: general
- Tags: uicollectionview,rotation,frontpadsafearea,layout,safe-area

## 2026-11-19 15:37:54 CST | device | CoreDevice LLDB attach can stay connected without a stoppable process

- Symptom: device process attach succeeds but process status remains running; expr fails with process must be stopped, and process interrupt reports process must be launched.
- Cause: On Xcode 27.1 with an iOS 27.2 physical device, LLDB CoreDevice attach can create a connected target without a launchable process state; signals and interrupt do not transition it into expression-safe stopped state.
- Fix: Do not keep retrying LLDB attach. Install a minimal signed native probe app that invokes the same framework API and prints results to screen and stdout; use a target-specific provisioning profile and remove the probe afterward.
- Evidence: Duo AVFoundation validation: LLDB attach to a get-task-allow app stayed connected/running and expr failed; a minimal probe app printed AVCaptureDevice results and canAddInput=true over devicectl --console.
- Scope: general
- Tags: lldb,coredevice,xcode27,avfoundation,device-probe

## 2026-11-19 16:31:58 CST | native | Scene manifest class must exist in the same rebuilt binary

- Symptom: The app process stays alive but renders a black host screen, and unified logs report could not load scene delegate class.
- Cause: A temporary UIApplicationSceneManifest copied from an older product referenced a SceneDelegate class that the rebuilt debug dylib no longer contained.
- Fix: Verify the class symbol in the exact app binary with nm before installing; rebuild a valid SceneDelegate into the same product instead of copying only the plist.
- Evidence: nm showed QunarSceneDelegate only in the older debug dylib; iOS log reported could not load class with name QunarSceneDelegate while the rebuilt process remained at a black screen.
- Scope: general
- Tags: ios27,scene-lifecycle,simulator,black-screen,nm

## 2026-11-19 17:59:25 CST | native | BMKMapView logs do not prove the visible native page uses Baidu Maps

- Symptom: A native map page shows a China Apple Maps provider label such as 高德地图, while process logs contain BMKMapView and baiduMap initialization messages.
- Cause: BMKMapView may be initialized globally or by another RN/native module; the tested controller can instead subclass MKMapView. Mainland China Apple Maps tiles are supplied by AutoNavi, so the legal label can read 高德地图.
- Fix: Identify the controller map property, delegate signatures and allocation site first, then correlate them with screenshots. Treat BMKMapView/Metal as the crash candidate only when the exception stack or the target controller actually allocates BMKMapView.
- Evidence: longtriplib LTBaseMapView subclasses MKMapView and both LTMapViewController and LTMapViewNewController allocate LTBaseMapView; the iOS 27 Duo cold-start screenshot showed 高德地图 while logs contained BMKMapView from other initialization.
- Scope: general
- Tags: mapkit,baidu,mkmapview,amap,crash-triage

## 2026-11-19 17:59:25 CST | native | Legacy Qunar host needs AppInfoPrt after simulator Scene adoption

- Symptom: After adding a valid UIWindowScene and SceneDelegate, simulator cold start advances but aborts in QRCTSetAppURL appInfos while building an NSDictionary with a nil value.
- Cause: The legacy Qunar startup path obtains app URL/app-info constants through AppInfoPrt; a minimal AppDelegate subclass that does not conform to that protocol leaves required RN constants nil.
- Fix: Use a simulator-only AppDelegate subclass conforming to AppInfoPrt, delay Scene URL contexts until the home controller/window is ready, then forward them. Keep the device Info.plist and AppDelegate path unchanged.
- Evidence: longtrip-2026-11-19-172707.ips lastExceptionBacktrace contains QRCTSetAppURL appInfos and NSDictionary dictionaryWithObjects:forKeys:count:; after QunarHostAppDelegate adopted AppInfoPrt, a cold launch reached LTMapViewNewController and stayed alive with no new ips.
- Scope: project
- Tags: qunar,longtrip,uiscene,appinfoprt,cold-start

## 2026-11-19 21:49:55 CST | ui | Keep feedback popover arrow and panel together

- Symptom: A long-press feedback arrow moved to a right-side card while the white panel stayed on the left.
- Cause: The panel used a fixed left origin derived from the original screen width, independent of the destination rectangle.
- Fix: Keep the existing left placement by default, but shift the panel only enough to keep the arrow inside its horizontal inset, clamped to the active window.
- Evidence: Physical Duo screenshot after rebuild/install: arrow aligned to fourth-column card and panel fully visible; 2853x2007 active-display capture.
- Scope: general
- Tags: feedback,popover,anchor,duo

## 2026-11-22 17:25:07 CST | rn | QRN iOS 输入浮层按页面底边到键盘顶边避让

- Symptom: 输入框被额外抬高一截，键盘收起后输入框与底部 Tab 之间仍有缝隙
- Cause: iOS QRN 页面根容器底边位于底部 Tab 上方，直接用 keyboardHeight 作为 padding 会重复避让；iPhone X 固定 34pt 兜底还会留下底部空隙
- Fix: 键盘显示后 measureInWindow 页面根容器底边，使用 pageBottom - keyboardTop 作为 iOS 输入浮层 padding；键盘收起时归零；iOS 不执行多次 blur/focus 重试
- Evidence: 源码 /Users/qitmac001356/Documents/dev/rnProjects/gonglue/gl_home_rn/src/Page/Destination/aroundCity/components/AskInputOverlay.tsx; 真机截图 /tmp/qunar-ios-focus-fixed.png 与 /tmp/qunar-ios-keyboard-dismissed-fixed.png
- Scope: general
- Tags: ios,qrn,keyboard,layout

## 2026-11-24 11:24:02 CST | xcuitest | RN multiline input wrapper can be non-hittable in XCUITest

- Symptom: A visually available React Native multiline input was exposed under its accessibility label as an Other element with isHittable=false, so tapping that labeled element failed.
- Cause: The labeled RN accessibility node was a wrapper, while the editable native control was exposed as XCUIElementTypeTextView and required focus through the visible input area.
- Fix: Tap a stable application coordinate inside the input region, type with XCUIApplication typeText, then read layout from app.textViews.firstMatch and assert the expected height and absence of the error screen.
- Evidence: Physical iPhone XS Max with Qunar app 5.3.31: real tap plus 182-character typeText measured 89.67pt for a four-line cap; testAroundCityQAInputFourLines passed with 0 failures in 8.578s and no TypeError.
- Scope: general
- Tags: xcuitest,react-native,textinput,accessibility,hittable

## 2026-11-24 15:13:35 CST | ui | Tap recognizer inside scroll view loses first tap

- Symptom: A UILabel with a tap recognizer received touchesEnded but its gesture stayed Possible while an ancestor UIScrollView pan gesture won; after returning from another page the same tap worked.
- Cause: The tap gesture competed with the ancestor scroll view pan gesture and was not allowed to recognize simultaneously.
- Fix: Set the label tap recognizer delegate and return YES from gestureRecognizer:shouldRecognizeSimultaneouslyWithGestureRecognizer: only when the other recognizer is a UIPanGestureRecognizer on a UIScrollView; taps still fail after movement so scrolling remains intact.
- Evidence: Physical iPhone cold-start verification: QLItemSearchCell_labelClick fired for the first dynamically supplied term, jumped directly to pf_grand_search_rn/SearchResultPage, and scroll navigation to the card remained usable.
- Scope: general
- Tags: gesture,uiscrollview,uitapgesturerecognizer,physical-device

## 2026-11-24 20:21:18 CST | rn | RN列表触底不要依赖本地拖拽标志

- Symptom: 真机手动滚到底后下一页未加载，但页面滚动事件正常
- Cause: 触底加载被 onScrollBeginDrag 设置的本地 userScrollActive 标志门控，事件顺序不完整时条件永不成立
- Fix: 在 onScroll 中按有效视口和有效内容高度判断触底，直接调用 store；由 store 的 loading/end/failed 状态统一防重复和防并发
- Evidence: iOS真机手动滚动后第2页笔记正常出现
- Scope: general
- Tags: react-native,scrollview,load-more,ios

## 2026-11-25 13:15:51 CST | rn | 全屏详情弹层的状态栏补偿需按平台区分

- Symptom: iOS 详情全屏背景覆盖状态栏后，标题与系统时间重叠
- Cause: 页面实测底边对状态栏的扣除口径不同，复用 Android 的双倍状态栏补偿会让 iOS 弹层顶部超出屏幕
- Fix: 把详情全屏高度集中到 helper，iOS 只补一次状态栏，Android 保留两次，并分别验证标题位置
- Evidence: iPhone XS Max iOS 17.5.1 截图标题回到状态栏下方；Android 全屏 bounds 与标题 bounds 保持不变
- Scope: general
- Tags: rn,layout,statusbar,bottomsheet

## 2026-11-25 14:42:41 CST | rn | QDestination 的 initProps 需通过 param.bizParamStr 双层编码

- Symptom: deep link 把 autoOpen 等业务参数直接放在 initProps.param 时，QDestination 可以打开但页面收不到参数
- Cause: QDestination 构造函数只读取 props.param.bizParamStr，并再次 decodeURIComponent/JSON.parse 其中的 param，不会直接消费 initProps.param 的业务字段
- Fix: 外层 initProps 使用 {"param":{"bizParamStr":encodeURIComponent(JSON.stringify({"param":{...业务参数}}))}}，再由外层对整个 initProps 做 URL 编码
- Evidence: iPhone XS Max 实机；参数标记截图 ios-verify/aroundcity-half-topbar-20261125/param-marker-evidence.png 显示 AUTO=true BIZ=true 并进入半屏详情
- Scope: project
- Tags: qdestination,initprops,qrn,deeplink,ios-device

## 2026-11-25 15:24:18 CST | wda | Persist macOS Automation Mode authorization before WDA debugging

- Symptom: WDA runner installed and reached DTX, but every start failed with DTX capability handshake timed out
- Cause: The macOS host still required administrator authentication to enable XCTest UI automation mode
- Fix: Run sudo /usr/bin/automationmodetool enable-automationmode-without-authentication, verify DOES NOT REQUIRE user authentication, then restart the WDA runner
- Evidence: iOS 17.5.1 physical iPhone: repeated handshake timeout before authorization; status returned ready:true and WDA 16.15.3 after authorization
- Scope: general
- Tags: wda,automationmode,dtx,physical-device

## 2026-11-25 15:24:18 CST | wda | Current WDA coordinate tap endpoint is /wda/tap

- Symptom: WDA 16.15.3 returned unknown command for POST /session/<id>/wda/tap/0
- Cause: Recent WDA implementations expose the coordinate tap route as /wda/tap
- Fix: Send coordinate tap requests to POST /session/<id>/wda/tap
- Evidence: Physical iPhone: /wda/tap/0 returned HTTP 404 Unhandled endpoint; /wda/tap returned 200 and the Settings page changed to Bluetooth
- Scope: general
- Tags: wda,tap,endpoint

## 2026-11-25 15:24:19 CST | wda | Use tidevice relay when iOS 17 Cryptex DDI blocks wdaproxy startup

- Symptom: tidevice wdaproxy failed with DeveloperImage not found or an SSL tuple error on iOS 17.5
- Cause: The installed tidevice release cannot start XCTest against the iOS 17 Cryptex DDI path
- Fix: Start WDA with xcodebuild test-without-building, then use tidevice relay 8100 8100 only for USB port forwarding
- Evidence: Physical iPhone iOS 17.5.1: wdaproxy failed; xcodebuild test-without-building reported ServerURLHere and tidevice relay served WDA status over localhost:8100
- Scope: general
- Tags: wda,tidevice,relay,ios17

## 2026-11-25 16:48:16 CST | wda | Create the WDA session before opening the target deeplink

- Symptom: A deeplink renders the target QRN page, but a coordinate tap lands on the home page UI instead.
- Cause: Creating the WDA session after the deeplink can foreground/restore the app to its root state before the tap.
- Fix: Close and create the WDA session first, then open the deeplink, wait for the target page, and tap without recreating the session between navigation steps.
- Evidence: Physical iPhone + QRN: session-after-deeplink tap opened a hotel detail from home; session-before-deeplink tap opened the target POI skeleton and detailAskEntry|skeleton navigation passed.
- Scope: general
- Tags: wda,session,qrn,deeplink,navigation,physical-device

## 2026-11-25 21:35:05 CST | rn | MobX render-prop 内容读取必须在 observer 组件内执行

- Symptom: 详情接口已返回，页面仍停留在骨架屏；拖动底部弹层改变 sheetHeight 后详情才出现
- Cause: 详情状态在 AroundCityBottomSheet 的 render-prop 中读取，但该函数组件没有 observer；父组件也不再读取 poiDetailLoading，导致 MobX 更新不触发重渲染
- Fix: 给执行 render-prop 的组件包 mobx-react observer，或让父 observer 在自身 render 中读取详情状态
- Evidence: Android Honor TFY-AN00 冷启动后点击团泊湖温泉 1 秒进入景区详情且 skeleton=0；iPhone XS Max 通过临时 URL 钩子走同一 openPoiDetail 路径，OCR 命中景点详情/景区详情/0,0 测试点，钩子已移除
- Scope: general
- Tags: mobx,react-native,render-prop,observer,aroundcity

## 2026-11-25 23:09:37 CST | ui | 保留来源 ScrollView 挂载避免详情返回首帧闪回顶部

- Symptom: 列表滚到中后段进入详情，再返回列表时首帧可能先显示顶部，随后才跳回原 offset
- Cause: 列表与详情通过条件渲染切换，返回时 ScrollView 重建；requestAnimationFrame 中恢复 offset 会晚于首个原生布局帧
- Fix: 切换详情时保活来源列表层，用 opacity 隐藏并设置 pointerEvents=none，返回时复用原 ScrollView 实例和原生滚动位置
- Evidence: ios-verify/aroundcity-keepalive-20261125/return-ocr-metrics.txt: 红螺寺在返回前后均为 y=0.312；24 帧未出现顶部列表
- Scope: general
- Tags: react-native,scrollview,navigation,flash

## 2026-11-26 19:25:32 CST | wda | automationmodetool 打印 disabled 不代表 WDA 被阻塞

- Symptom: automationmodetool 输出 "Automation Mode is disabled."，据此判断物理机 WDA 不可用并放弃点击验证
- Cause: 该输出反映的是工具自己的状态视图，不是 runner 的实际能力；用户授权后它仍可能继续打印 disabled
- Fix: 不要用 automationmodetool 的输出做判据，直接起 WDA runner：出现 ServerURLHere 且 GET /status ready=true 即视为可用，再建 session 做点击
- Evidence: iOS 17.5.1 物理机：automationmodetool 仍打印 disabled，但 xcodebuild test-without-building 打出 ServerURLHere->http://<lan-ip>:8100，status 返回 ready=true，session 创建成功
- Scope: general
- Tags: wda,automationmode,status,physical-device

## 2026-11-27 18:45:10 CST | wda | WDA 进程存在不等于服务就绪，USB 也不能只看 system_profiler

- Symptom: iPhone 桌面手动打开 WebDriverAgentRunner 后设备端进程存在，但 127.0.0.1:8100 无监听，tidevice relay 报 ConnectionRefused；system_profiler SPUSBDataType 为空但设备实际已 USB 连接
- Cause: 点桌面图标只启动 runner App 外壳，没有执行 UITestingUITests.testRunner；system_profiler 可能漏报而 IOUSBHostDevice 与 usbmux 已存在；relay 的 ConnectionRefused 发生在 ServerURLHere 前，表示设备端 8100 尚未监听
- Fix: 用 ioreg 检查 iPhone/SupportsIPhoneOS 并用 tidevice list 确认 conn_type=usb；只用 xcodebuild test-without-building 启动 WDA；必须同时看到 Test Case testRunner started、ServerURLHere 和 /status ready=true，不能以进程存在或能建 relay 判通过
- Evidence: 2026-11-27 iPhone XS Max iOS 17.5.1：手动启动后 PID 存在但 8100 不通；ioreg 显示 iPhone，tidevice 返回 usb；正确 xcodebuild+relay 后日志出现 ServerURLHere，/status ready=true，session 232CE192-E062-4C92-830D-35E17141A4C6 创建成功
- Scope: general
- Tags: wda,usb,usbmux,tidevice,serverurl,physical-device

## 2026-11-27 18:45:22 CST | wda | 反复 DTX 或 unidentified XCTest 会话后重启真机，不要开 Mac AutomationModeUI

- Symptom: USB 和 relay 均正常，WDA runner 多次启动后仍在 ServerURLHere 前退出，设备日志显示 XCTest session unidentified 或 IDE disconnection
- Cause: 设备端 testmanagerd/XCTest 会话进入残留或未识别状态；主机 AutomationModeUI 不是 iPhone WDA 服务，隐藏命令 automationmodetool -s YES 反而会开启可见的 Mac 全局自动化状态，和昨天成功链路无关
- Fix: 确认 USB 后重启物理 iPhone，解锁并等 DDI 恢复；重跑 xcodebuild test-without-building 与 tidevice relay。不要用 -s YES 修复 WDA；若曾开启，用 automationmodetool -s NO 并结束 AutomationModeUI
- Evidence: 2026-11-27 重启 iPhone XS Max 后 DDI 恢复，原成功产物立即输出 ServerURLHere，/status 首次轮询 ready=true；Mac AutomationModeUI 未启动且 Automation Mode 状态仍显示 disabled
- Scope: general
- Tags: wda,testmanagerd,xctest,dtx,reboot,automationmodeui,physical-device

## 2026-11-27 19:07:40 CST | wda | WDA session creation must precede deep link navigation

- Symptom: A deep-linked detail page was replaced by the app home screen immediately after creating a WDA session.
- Cause: Creating a WDA /session with bundleId launches or activates the target app, which resets the current deep-linked route.
- Fix: Create or reuse the WDA session first, then send the deep link, wait for page text, and perform gestures in that same session.
- Evidence: iPhone XS Max iOS 17.5.1: session C3241C11-F098-4F76-907A-F3943D335261 moved the app to home; reopening the same 2006 deep link without recreating the session preserved the detail page and allowed a real horizontal swipe.
- Scope: general
- Tags: wda,deeplink,rn,session

## 2026-11-30 16:52:47 CST | rn | RN ScrollView programmatic centering must not rely on cancelable RAF after layout effects

- Symptom: A selected horizontal tag computed the expected target offset and scrollTo appeared to run, but the native ScrollView hierarchy did not move
- Cause: The scroll was deferred through requestAnimationFrame; a later layout update cleaned up or canceled that frame while the offset ref had already recorded the requested target, so no retry occurred
- Fix: Compute the target after layout, call ScrollView.scrollTo synchronously inside the effect, and only commit the requested target when the scroll request is actually issued
- Evidence: iPhone XS Max iOS 17.5.1 QRN: target/current offset 55.166 but hierarchy stayed unchanged with RAF; synchronous scrollTo centered the selected tag at 187.5-188.5pt and later WDA taps still worked
- Scope: general
- Tags: react-native,scrollview,horizontal-scroll,scrollto,requestanimationframe,layout,tagbar

## 2026-12-03 13:24:36 CST | wda | WDA over native RSD tunnel when usbmux relay reports BadDevice

- Symptom: CoreDevice shows the iPhone connected, but tidevice relay 8100 8100 fails with UsbmuxReplyCode.BadDevice and localhost:8100 never becomes reachable.
- Cause: The device was visible through CoreDevice/native RSD but had no usable usbmux USB relay. WDA itself listened on the RSD tunnel. pymobiledevice3 WdaServiceClient also forced usbmux in its RSD branch, so status and tap failed even though the RSD service was reachable.
- Fix: Start a pymobiledevice3 native RSD tunnel, connect WdaServiceClient through the RSD service provider (create_service_connection on port 8100), and use the name locator for accessibility elements. Confirm ServerURLHere in the WDA log and /status before interacting.
- Evidence: Verified /status and a physical tap succeeded through the RSD tunnel; the same run produced fallback regression event logs and a final Release homepage smoke screenshot.
- Scope: general
- Tags: wda,rsd,usbmux,tidevice,pymobiledevice3,physical-device

## 2026-12-03 15:56:01 CST | rn | RN FlatList 自动追底不能由 onScroll 距离改写

- Symptom: 进入有大量历史记录的问答页，首次只停在中间；手动连续上滑才能看到最后几轮。
- Cause: scrollToEnd(animated:true) 自身触发 onScroll；若在 onScroll 中按当前 offset 与 contentSize 距离重置自动跟随标志，VirtualizedList 后续分批撑高内容时会提前关闭追底。
- Fix: 自动跟随状态只由真实 onScrollBeginDrag 关闭；onScroll 仅用于历史分页触发，不使用程序化滚动事件重算追底开关。
- Evidence: iOS XS Max 17.5.1 与 Android 15 真机：修复前首屏停在中段，修复后首次进入直接显示最新轮次与底部推荐区；证据 ios-verify/aroundcityqa-history-bottom-20261203
- Scope: general
- Tags: react-native,flatlist,scrollToEnd,virtualization,qrn

## 2026-12-05 00:10:03 CST | wda | Use CoreDevice tunnel IPv6 directly when WDA localhost relay times out

- Symptom: WDA logs ServerURLHere but neither localhost:8100 nor the device LAN IP is reachable; tidevice relay and pymobiledevice3 usbmux forward accept connections but time out.
- Cause: The wired device is exposed through a CoreDevice tunnel with its own tunnelIPv6; usbmux may list the device as network-only and its port relay path may not reach the WDA listener even though CoreDevice reports transportType=wired.
- Fix: Read tunnelIPAddress from xcrun devicectl list devices -v, then set WDA_URL=http://[<tunnelIPv6>]:8100 and verify /status returns ready=true before creating the WDA session.
- Evidence: iPhone iOS 17.5.1: CoreDevice reported wired/connected; tidevice relay and pymobiledevice3 forward timed out over localhost, while curl to [<tunnelIPv6>]:8100/status returned WebDriverAgent ready=true and WDA session interactions succeeded.
- Scope: general
- Tags: wda,coredevice,ipv6,tunnel,relay

## 2026-12-07 11:52:06 CST | device | Restart stale CoreDeviceService before blaming USB or WDA

- Symptom: devicectl reported wired transport but ddiServicesAvailable=false and tunnelState=disconnected; wda_preflight check failed at detect twice even after replugging a known-good USB data cable.
- Cause: The user-level CoreDeviceService/XPC tunnel state was stale. It was not a USB cable failure: ioreg SupportsIPhoneOS, pymobiledevice3 USB enumeration, tidevice conn_type=usb, DDI isUsable=true, and xcodebuild destination detection all passed.
- Fix: After confirming all three USB probes pass, terminate only the current user CoreDeviceService process and let launchd restart it. Wait a few seconds, verify ddiServicesAvailable=true and tunnelState=connected, then rerun wda_preflight check and start. Do not replace the cable or fall back to devicectl-only verification when the USB data probes are already green.
- Evidence: Before restart: ddiServicesAvailable=false, tunnelState=disconnected, WDA preflight failed at detect. After restart: ddiServicesAvailable=true, tunnelState=connected, tunnelIPAddress present, wda_preflight check passed, and pinned WDA start produced ServerURLHere and /status ready=true.
- Scope: general
- Tags: coredevice,usb,wda,tunnel,preflight

## 2026-12-07 12:43:40 CST | wda | WDA restarts after the 1800 second test allowance during long fixture batches

- Symptom: After about 31 minutes of a physical-device fixture batch, WDA requests failed with curl error 7 on port 8100; preflight then reported stale xcodebuild and devicectl diagnose processes while the target app remained alive.
- Cause: The pinned runner uses default-test-execution-time-allowance 1800. XCTest restarted the runner after the allowance, but the original xcodebuild and diagnostics process remained, so the old WDA endpoint and process ownership became stale.
- Fix: Preserve completed evidence, quit the matching WDA screen and terminate its xcodebuild/devicectl diagnose children, rerun wda_preflight.sh check and start, create a fresh WDA session, confirm the target bundle, and resume only remaining fixtures. Split long batches below 25 minutes.
- Evidence: 2026-12-07 AroundCity 68-fixture run completed 60 fixtures, failed at fixture 61 with curl (7), runner log showed Restarting after unexpected exit or test timeout, and after cleanup check/start plus a fresh session the final 8 fixtures passed with 0 fatal captures.
- Scope: general
- Tags: wda,timeout,long-batch,xcodebuild,diagnostics,recovery

## 2026-12-09 16:58:37 CST | wda | WDA provisioning profile expiry requires rebuilding the pinned runner

- Symptom: Pinned WDA install fails during the install stage with 0xe8008011: This provisioning profile has expired.
- Cause: The embedded development profile in the previously pinned WebDriverAgentRunner-Runner.app reached its seven-day expiry.
- Fix: Rebuild WebDriverAgentRunner with the current Apple Development identity, Team ID, automatic signing, and the account-specific bundle id, then update the pinned xctestrun and executable hashes before rerunning preflight.
- Evidence: 2026-12-09 iOS 17.5.1 iPhone: old profile expired at 15:51:59; build-wda-20261209 with V6Z7L5933V and com.wgyw.wqqgy.gywg.WebDriverAgentRunner produced a profile valid through 2026-12-16; codesign verification passed and WDA became ready=true.
- Scope: general
- Tags: wda,provisioning,signing,xctestrun,expiry

## 2026-12-09 19:47:03 CST | device | Wake lazy CoreDevice tunnel before WDA preflight

- Symptom: USB probes pass and device info details reports connected with DDI and tunnel IP, but devicectl list keeps reporting disconnected/false/disconnected and WDA preflight fails at detect.
- Cause: Xcode 27.1 devicectl list reads cached CoreDevice state and does not initiate the RSD tunnel; xcodebuild showdestinations can still see the device. pymobiledevice3 native RSD browsing can additionally compete with Apple remoted.
- Fix: Run xcrun devicectl device info details for the UDID to wake the tunnel, then run wda_preflight check/start in the same shell invocation; preflight now performs this wake automatically when list is not ready.
- Evidence: iPhone XS Max 00008020-001575282278002E iOS 17.5.1 on Xcode 27.1: list showed disconnected/false while info details showed connected/ddi=true/tunnel fd94:2947:f9cd::1; detail-then-preflight returned WDA_PREFLIGHT_OK.
- Scope: general
- Tags: coredevice,ddi,tunnel,devicectl,preflight,wda,usb,xcode27

## 2026-12-09 22:40:03 CST | device | Default iOS verification target is installed Qunar Travel only

- Symptom: An iOS verification run installed an unrequested longtrip test host after its bundle ID was not found.
- Cause: The skill allowed the verifier to infer a local test host and install it without an explicit user app selection.
- Fix: Before WDA, use only the installed 去哪儿旅行 app unless the user explicitly names another app. If it is missing or ambiguous, stop with TARGET_APP_NOT_FOUND and do not install or substitute a host.
- Evidence: User correction on 2026-12-09; the unrequested com.wgyw.wqqgy.gywg.TestAnrgy install was removed.
- Scope: general
- Tags: target-app,default-selection,qunar-travel,no-auto-install

## 2026-12-15 17:48:41 CST | wda | WDA 0xe8008012 means embedded profile excludes current device

- Symptom: Pinned WebDriverAgentRunner install failed with 0xe8008012: This provisioning profile cannot be installed on this device.
- Cause: The embedded development profile was valid by date but ProvisionedDevices contained only an older iPhone; the target iPhone Duo was absent.
- Fix: Build WebDriverAgentRunner with the current Apple Development Team and automatic signing while the target device is connected, verify the embedded profile contains the target device, run WDA to ready=true, then update the pinned xctestrun, runner executable hash, and derived data.
- Evidence: 2026-12-15 iOS 27.2.1 iPhone Duo: old profile listed one different device; regenerated build profile expires 2026-12-22 and includes the Duo; wda_preflight check/start passed, /status returned ready=true, WDA session creation succeeded.
- Scope: general
- Tags: wda,provisioning,0xe8008012,automatic-signing,pinned-runner

## 2026-12-17 15:20:54 CST | wda | Export WDA_URL after sourcing pinned state

- Symptom: wda_preflight start succeeds and tunnel /status is ready, but ios_wda.sh wait-ready waits 120s against http://127.0.0.1:8100
- Cause: Sourcing the pinned env file assigns WDA_URL as a shell variable but does not export it; child ios_wda.sh processes fall back to localhost
- Fix: After sourcing the pinned env file, run export WDA_URL (and export IOS_BUNDLE_ID when needed) before invoking ios_wda.sh
- Evidence: Direct tunnel /status returned ready=true; after export WDA_URL, wait-ready reported ready elapsed=0s, session creation succeeded, app returned com.qunar.iphoneclientdev, and window returned 375x812
- Scope: general
- Tags: wda,transport,env,localhost,tunnel

## 2026-12-17 20:41:32 CST | rn | QRN default bundleURL log is not authoritative for local Metro use

- Symptom: In the official Qunar iOS app, devicectl console printed bundleURL###/moduleURL pointing to https://rn.qunar.com/packages/gl_home_rn_ios/index.bundle while the host was already requesting the local Metro bundle; this led to a false conclusion that local code was not loaded.
- Cause: QRN hosts may log the default or remote bundle URL even when a qrn-debug or local dev-server path is active. The default URL line is not a reliable runtime source-of-truth for which bundle the JS bridge actually executes.
- Fix: Do not use bundleURL###, moduleURL, or rn.qunar.com alone to reject local-bundle evidence. Verify local execution with the Metro request log or a fresh unique code marker from the current bundle; if JS console output is not visible in devicectl console, check the Metro terminal/log file or use an observable runtime state. Treat user-confirmed local requests as evidence to reconcile, not dismiss.
- Evidence: User correction on 2026-12-17 during iPhone Duo official 去哪儿旅行 verification: the user confirmed the app requested local code while the console still showed the default rn.qunar.com bundle URL.
- Scope: general
- Tags: qrn,metro,bundle-url,local-server,devicectl,console,official-app

## 2026-12-17 21:59:56 CST | wda | screen quit can orphan tidevice relay processes

- Symptom: Session reported CLEANED while tidevice relay child processes for the same UDID and local ports remained alive.
- Cause: screen -S <name> -X quit ended the screen session but did not reliably terminate the relay child process tree.
- Fix: After quitting the screen, match and terminate tidevice relay processes by exact device UDID and local port, then verify no matching relay or xcodebuild process remains before reporting cleanup success.
- Evidence: Physical iPhone XS Max 00008020-001575282278002E: two relay ports 53825 and 54119 remained after cleanup; after exact-process cleanup and a second prepare/cleanup cycle, pgrep and screen -ls returned no matching processes.
- Scope: general
- Tags: wda,relay,cleanup,screen,session

## 2026-12-17 22:01:40 CST | wda | WDA activeAppInfo name can be empty while bundleId is valid

- Symptom: The physical-device app query returned bundleId com.qunar.iphoneclientdev but name was an empty string.
- Cause: WDA activeAppInfo does not guarantee a populated display name; bundle identity is carried by bundleId.
- Fix: Use bundleId for foreground app identity assertions and use WDA UI source or OCR for visible-name checks.
- Evidence: iPhone XS Max 00008020-001575282278002E, iOS 17.5.1: wda-app-window-smoke returned bundleId com.qunar.iphoneclientdev with name empty; window was 375x812.
- Scope: general
- Tags: wda,activeAppInfo,bundleId,assertion

## 2026-12-17 22:01:44 CST | wda | Sourcing WDA state without export connects to default port

- Symptom: Manual WDA commands attempted http://127.0.0.1:8100 and failed even though the active Session WDA was ready on a dynamic port.
- Cause: Sourcing a shell state file assigns WDA_URL and WDA_LOCAL_PORT in the current shell but does not export them to child ios_wda.sh processes.
- Fix: For manual diagnosis use set -a before source and set +a afterward, or let ios_session.py inject the Session environment explicitly.
- Evidence: Physical iPhone XS Max Session on port 53825: plain source followed by ios_wda.sh produced curl connection refused to port 8100; set -a; source wda.env; set +a reached the ready WDA.
- Scope: general
- Tags: wda,state-file,environment,dynamic-port,manual-debug

## 2026-12-19 20:15:26 CST | rn | QRN 参数化页面必须先按包内调用方组装 initProps 再判定红屏

- Symptom: ScanVideo 用无 initProps 的直达 URL 出现 NSURL initFileURLWithPath nil string 红屏
- Cause: 旧 QP 179 的 ScanVideo 只从 param.data.node.image.uri 或 param.uri 取值，无参数直达传入了 undefined；该 URL 未遵守页面调用契约
- Fix: 测试前从缓存 QP 包内调用方恢复真实参数结构；ScanVideo 使用 initProps 解码后的 {"param":{"data":{"node":{"image":{"uri":"https://...mp4"}}}}}，并确认 URL 返回 200 video/mp4
- Evidence: 去浪-大客户端 iOS 17.5.1 真机：补参后 WDA 显示视频预览 00:10/00:34，随后推进到 00:24/00:34，无红屏；报告 reports/ios-longtrip-oldqp-20261219/测试报告.md
- Scope: general
- Tags: qrn,initprops,deeplink,redbox,parametrization,scanvideo

## 2026-12-22 12:26:22 CST | rn | 禁止按 screen 会话名终止本地 RN server

- Symptom: 预检或重启 Metro 时误杀用户手动启动的本地 server，导致联调中断
- Cause: 把同名 screen 会话误认为本次启动失败的残留进程，未先核对 PID、父进程、启动时间和端口监听归属
- Fix: 发现端口已监听先复用并验证 /status 与工作区；确需停止时只终止本会话明确记录的 PID，禁止使用 screen -S <name> -X quit 按名称清理，也不要把端口暂时无监听当作可清理 screen 的依据
- Evidence: 2026-12-22 aroundCity iOS 验证：误执行 screen -S aroundcity-ios-metro-20261222 -X quit 后用户手动启动的 Metro 被中断；随后按 lsof/ps 确认并仅停止本次启动的 PID 76023
- Scope: general
- Tags: metro,rn,local-server,process-safety,preflight

## 2026-12-23 16:23:37 CST | device | 区分同名去哪儿旅行正式版与 Beta 版

- Symptom: 设备上同时安装两个显示名均为「去哪儿旅行」的 App，桌面图标文字完全相同，无法判断哪个是 beta 版
- Cause: 两个包的 CFBundleDisplayName 相同，差异只在 bundle id、签名与 build 号；devicectl 按名称匹配会得到两个候选
- Fix: 用 devicectl device info apps --include-all-apps --json-output 读取元数据，按 builtByDeveloper=true 判定为开发者签名的 beta 包，bundle id 后缀 dev 为内测渠道，build 号通常比正式包新一位；判据优先级 builtByDeveloper > bundle id 后缀 > build 号，不写死 build 号。操作 beta 必须用 devicectl device process launch --terminate-existing <beta bundle id>，因为 openURL 会优先拉起正式包
- Evidence: 2026-12-23 iPhone Duo 实测：com.qunar.iphoneclient8 5.3.33/5.3.33.20851 builtByDeveloper=false；com.qunar.iphoneclientdev 5.3.33/5.3.33.20852 builtByDeveloper=true；两包容器均不可访问，未取 Info.plist/证书级证据
- Scope: general
- Tags: target-app,beta,bundle-id,devicectl

## 2026-12-23 16:46:23 CST | wda | Duo 内屏旋转态 WDA 坐标 tap/swipe 零命中，改用元素 click

- Symptom: iPhone Duo 内屏（rot90 / portraitUpsideDown）上 ios_wda.sh tap 与 swipe 执行成功但 UI 完全无响应，标签选中项与弹层档位都不变
- Cause: 该旋转态下 WDA 的坐标注入不命中，元素级 click 通道仍可用
- Fix: 改用 POST /session/:id/elements 定位元素后 POST /session/:id/element/:eid/click；几何断言仍用元素树 rect，坐标 tap 只用于外屏等非旋转形态
- Evidence: 2026-12-23 PP iPhone Duo 00008160-0018391A22800036：tap 160 113 后一级选中项未变、swipe 433 400→230 后弹层未动；改元素 click 后一级/二级标签与详情态切 tab 全部生效
- Scope: general
- Tags: duo,wda,tap,rotation

## 2026-12-23 16:46:23 CST | rn | 未配置 QRN 调试 host 时 iOS 忽略 deeplink 的 host/port 并跑本地 qp 缓存

- Symptom: deeplink 带 host/port/qrcodeType=qrn-debug 打开页面成功，但 Metro 端口没有任何来自设备的连接，syslog 显示加载 /Documents/qp 缓存包，实测是旧代码几何
- Cause: App 未在设备侧配置 QRN 调试 host 时不消费 deeplink 的 host/port，直接命中本地 qp 缓存
- Fix: 先确认 Metro 是否出现设备 IP 的连接与 syslog 的 index.bundle 下载；没有就让用户在 App 内配置调试 host（或换可达网卡/新端口），再重开同一 deeplink，并以 qpUrl + 同 URL bundle SHA + 代码 marker 三者闭环判定
- Evidence: 2026-12-23 Duo：未配置时 lsof 无 192.168.2.28 连接、syslog hybrid_id=gl_home_rn_ios 走 /Documents/qp；用户配置后出现 100.80.140.209:8111->192.168.2.28 且下载 index.bundle，SHA af62c901…
- Scope: general
- Tags: qrn,metro,deeplink,cache

## 2026-12-23 16:46:30 CST | wda | 状态文件丢失时 preflight check 报 untracked WDA is already ready

- Symptom: wda_preflight.sh check 返回 WDA_BOOTSTRAP_FAILED stage: runner，命令为 untracked WDA is already ready on the CoreDevice tunnel，且 wda_preflight.sh stop 报 no pinned WDA runner state
- Cause: 上一个 session 的 runner/relay screen 仍在跑，但 pinned 状态文件已被删除或换了路径，preflight 认不出它
- Fix: screen -X quit 掉 ios-wda-pinned-* 与 ios-wda-relay-*，pkill 掉 xctestrun 的 xcodebuild 与 tidevice relay，再重新 wda_preflight.sh start；不要试图复用未登记的 runner
- Evidence: 2026-12-23 Duo：check 报 untracked WDA already ready，stop 报 no state；quit 两个 screen + pkill 后 start 得到 WDA_PREFLIGHT_OK，xctestrun SHA 8b90c957…
- Scope: general
- Tags: wda,preflight,stale-process

## 2026-12-24 15:35:52 CST | wda | Xcode 27 WDA renewal needs warnings-as-errors disabled

- Symptom: Automatic WDA profile renewal failed while compiling WebDriverAgentRunner/UITestingUITests.m with -Werror,-Wpoison-system-directories for /usr/local/include.
- Cause: The inherited WebDriverAgentRunner target sets GCC_TREAT_WARNINGS_AS_ERRORS=YES, promoting the Xcode 27 cross-compilation include warning to a build error.
- Fix: Pass GCC_TREAT_WARNINGS_AS_ERRORS=NO to the isolated WDA renewal xcodebuild command; keep the override limited to the verification runner and do not edit the target App.
- Evidence: Xcode 27.1 iPhone XS Max: first renewal failed in UITestingUITests.m; overriding the setting produced TEST BUILD SUCCEEDED, physical-device install, ServerURLHere, WDA /status ready=true, and a valid seven-day profile.
- Scope: general
- Tags: wda,xcode27,renewal,build,poison-system-directories,automatic-signing

## 2026-12-25 15:33:59 CST | rn | QRN DebugPage deeplink requires qunarphone and qrn debug flags

- Symptom: qunariphone react/open with pageName=DebugPage opened the home page; qunarphone react/open without qrcodeType=qrn-debug and debugMode=true loaded a stale development host and showed a redbox
- Cause: DebugPage is a direct developer route rather than a registered qunariphone business route, and the host/port override was not applied without the qrn debug flags
- Fix: For the iOS beta host, launch the explicit bundle id, then open qunarphone react/open with host, port, qrcodeType=qrn-debug, debugMode=true, and URL-encoded initProps; verify the rendered marker before driving WDA
- Evidence: Physical iPhone XS Max beta app: qunariphone returned home; qunarphone without flags requested stale 100.80.140.209:8111; qunarphone with flags loaded DebugPage and the unique CARD_LAYOUT_VERIFY_449392 state from 192.168.1.212:8111
- Scope: project
- Tags: qrn,deeplink,wda,debug-host,beta

## 2026-12-29 19:05:04 CST | wda | Creating a WDA session after openURL can reset the host route

- Symptom: A target page opened through devicectl openURL was followed by creation of a new WDA session, after which the host returned to its home page and the collected home source no longer represented the tested product page.
- Cause: WDA session creation can relaunch or restore the target App. The final route was produced before that lifecycle reset, so screenshot or source collection happened in a different foreground page state.
- Fix: Use launch target App -> create WDA session -> devicectl process openURL. Confirm the foreground bundle and a unique target-page anchor, then collect screenshot and WDA source from the same session and page. If a session must be recreated, repeat openURL and discard route evidence collected before the reset.
- Evidence: User reproduced the issue during production-state iOS verification on 2026-12-29: opening the page first produced the target page, but a newly created WDA session brought the host back to home, invalidating the earlier home source as product evidence. The corrected sequence is launch App -> create WDA session -> open page.
- Scope: general
- Tags: wda,session,openurl,foreground,evidence,navigation

## 2026-12-29 19:14:22 CST | rn | Reuse one source mock lease across iOS and Android passes

- Symptom: Each physical-device pass rewrote and restored the same temporary mock source, so Android repeated the iOS cleanup loop.
- Cause: Temporary hooks were owned by the single-device worker instead of the multi-platform validation batch.
- Fix: Create one main-agent mock lease before the first device, let workers run integrity checks only, and release once after every in-scope platform. Prefer URL/initProps injection when available.
- Evidence: User workflow correction from iOS aroundcity-intro-toggle-20261229 and mock-session regression tests covering reuse, exact restore, idempotent release, and drift refusal.
- Scope: general
- Tags: mock,lease,ios,android,workflow
