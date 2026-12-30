# 编译预检（FD019）

静态判据全过 ≠ 编译得过。进自测回归前真打一次包：

```bash
qrn fabric-doctor --precheck --cwd <项目>                     # 默认 ios
qrn fabric-doctor --precheck --platform android --cwd <项目>
```

结果写进 `.fabric/precheck.json`，下一次 `qrn fabric-doctor` 的 FD019 读它。

## 它按打包平台的方式编译，不是按本机的方式

- **带 `FORCE_CICD=1`**。项目根的 `metro.config.js` 通常是本地联调配置
  （`watchFolders` 指向同级的组件库目录），QRNPackager 在 CI 下整个跳过它
  （`metro-config-base.js` 的 `if (isCMServer) return {}`）。不带这个变量，
  缺联调目录的机器上必挂，而那个失败在打包平台上不存在。
- **用 `--config ./qrn.metro.config.js`**，和 CM 构建同一份配置。
- **`--dev false --minify true`**，对齐线上产物。
- 用项目自己的 `node_modules/.bin/react-native qrn-bundle`，**不是 `qrn pack`**：
  `qrn pack` 的参数白名单里没有 `config`，会走本地 `metro.config.js`。

## 失败归因

先看是不是**环境错误**：`EMFILE` / `ENFILE`（文件监听句柄）、`ENOSPC`、网络类错误（`ETIMEDOUT` / `ENOTFOUND` / `ECONNREFUSED`）、
超时、被 kill。这类失败标 `environment` 并**卡住门禁** —— 它说明"这台机器这次没打成包"，
不说明项目有问题，也不说明项目没问题。换环境重跑即可。

实测：agent 在 Seatbelt 沙箱里跑预检，Metro 的 `fs.watch` 报 `EMFILE: too many open files, watch`（`ulimit -n` 并不低）；
同一份代码在沙箱外 14 秒打包通过。如果把这类失败当成项目的既有问题放行，就会在根本没打成包的情况下误判为 L3。

排除环境错误之后，再看路径：

错误涉及的文件一个都不在本次升级 diff 里 → `likely-preexisting`，降为 warn 不卡门禁；
涉及升级改过的文件 → `likely-upgrade`，卡住。

归因只是"疑似"。要坐实：先把升级改动 commit 到分支，切回升级前的 commit 跑同一条命令对比。

## 副作用（预检会自动处理，手工跑时要自己处理）

- 打包会改写被 git 跟踪的 `index_replace_plt_undefined.js`、`qrn.metro.config.js`，**失败也会改**。
- `--sourcemap-output` 不给，12MB 的 `.map` 落在项目根。
- `--bumap-output` / `--pltmap-output` 是**相对 cwd** 解析的，传绝对路径会在项目里造出
  `var/folders/...` 目录树；默认值 `.` 会在项目根留下 `bu-<platform>.json`。

## 兜底：doctor 不可用时手工跑

只在 `qrn fabric-doctor --precheck` 用不了时使用。不要裸跑 `npm run bundle`（走本地配置 + 副作用全留在项目里）。

```bash
cd <项目>
mkdir -p /tmp/precheck
FORCE_CICD=1 npx react-native qrn-bundle \
  --entry-file index.js \
  --bundle-output /tmp/precheck/biz.ios.bundle \
  --platform ios --bundle-type biz \
  --dev false --minify true \
  --assets-dest /tmp/precheck \
  --sourcemap-output /tmp/precheck/biz.ios.map \
  --bumap-output .precheck-tmp --pltmap-output .precheck-tmp \
  --config ./qrn.metro.config.js
```

跑完清理：

```bash
git checkout -- index_replace_plt_undefined.js qrn.metro.config.js
rm -rf .precheck-tmp
git status --short   # 确认没有多出来的文件
```

`/tmp/precheck/biz.ios.bundle` 存在且非空即为编译通过。

实测耗时：order_rn（58 个源文件）2–3 秒；大项目会久得多，doctor 默认 10 分钟超时。
