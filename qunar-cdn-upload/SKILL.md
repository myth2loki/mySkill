---
name: qunar-cdn-upload
description: 上传本地图片到去哪儿内部 CDN 并返回 https 地址。用户要求上传图片时使用；在 Qunar / QRN 项目落地 Figma 导出的图标或图片时也必须使用，避免资源进入包体。不用于外部图床。
---

# Qunar CDN 图片上传

把本地图片上传到 `https://flightfe.corp.qunar.com/imgupload/upload?id=110`，返回 `https://s.qunarzz.com/...` 图片地址。

页面本身是「选择图片 → 确认上传」的普通表单，脚本直接提交同一个 multipart 接口（`/imgupload/doUpload`），不驱动浏览器，结果与页面上传完全一致。

## 默认使用场景

- Qunar / QRN 项目从 Figma 或其他设计稿导出的图标、图片，只要会在 App 中展示，就先上传 CDN，代码只引用返回的 HTTPS URL。
- Figma 导出的本地文件只作为上传源，默认不提交进业务仓库，也不使用 `require` / `import` 打进 bundle。
- 上传成功后记录「文件名 → 地址」；多个资源必须逐项对应，不能只给一串 URL。

## 用法

```bash
python3 ~/.codex/skills/qunar-cdn-upload/scripts/upload.py <图片路径> [更多图片路径...]
```

下文相对路径均以 skill 目录 `~/.codex/skills/qunar-cdn-upload/` 为基准。

- 默认输出带序号的「文件名 + 地址」列表，便于分辨哪个文件对应哪个地址。
- 只想要纯地址时加 `--urls`（每行一个 URL，适合管道处理）。
- 批量上传多个文件时按参数顺序逐个上传；失败项不会中断其余文件，退出码为 1。
- 需要结构化结果时加 `--json`。
- 限制：单文件 ≤ 2MB，格式限 `jpg/jpeg/png/gif/bmp/tif/tiff/webp`。超限时脚本直接报错，不发起上传。

## 登录态

上传接口 `/imgupload/doUpload` 实测（2026-11-12）不校验 QSSO，默认直接匿名上传，不需要登录态。

如果接口未来改成要求登录，或用匿名上传报鉴权错误：

1. 让用户在 Chrome 打开 `https://flightfe.corp.qunar.com/imgupload/upload?id=110`，完成 QSSO 登录。
2. 把浏览器里的 Cookie 头传给脚本后重试：

```bash
python3 scripts/upload.py <图片> --cookie "QSSOFP=...; QN601=...; quinn=..."
python3 scripts/upload.py <图片> --cookie-file /path/to/cookie.txt
```

脚本只使用当前调用传入的 cookie，不会读取浏览器数据。

## 落地要求

- 上传成功后，只把返回的 URL 报给用户，不要附带本地文件路径之外的敏感信息。
- 向用户汇报时必须逐项对应，格式为「文件名 → 地址」；多张图片用列表呈现，不要把地址堆成一串。
- 用户只要求上传时不要顺手修改本地图片；脚本按原始字节上传，不做压缩或裁剪。
- 若用户给的图片超过 2MB，先说明 CDN 限制并询问是否压缩，不要擅自改变图片内容。
