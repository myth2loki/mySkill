# CDP Proxy API 参考

本文档提供浏览器 CDP Proxy 的完整 API 参考，用于自动化浏览器操作。

## 基础信息

- **Proxy 地址**: `http://localhost:3456`
- **协议**: HTTP REST API
- **用途**: 通过 CDP (Chrome DevTools Protocol) 控制浏览器

## API 端点

### 1. 列出所有 Target (Tab)

```bash
curl -s http://localhost:3456/targets
```

返回示例:
```json
[
  {
    "id": "E11E4FE0CD0B6B82DA1AFA154EECB779",
    "type": "page",
    "title": "看板",
    "url": "http://newoa.corp.qunar.com/oa/uui/com/sms/dash/DashBoard.html"
  }
]
```

### 2. 创建新后台 Tab

```bash
curl -s "http://localhost:3456/new?url=https://example.com"
```

参数:
- `url` (必需): 要打开的完整 URL

返回:
```json
{
  "targetId": "E11E4FE0CD0B6B82DA1AFA154EECB779"
}
```

### 3. 获取 Target 信息

```bash
curl -s "http://localhost:3456/info?target=<TARGET_ID>"
```

返回:
```json
{
  "targetId": "E11E4FE0CD0B6B82DA1AFA154EECB779",
  "title": "页面标题",
  "url": "https://example.com",
  "ready": "complete"  // 或 "loading"
}
```

### 4. 执行 JavaScript

```bash
curl -s -X POST "http://localhost:3456/eval?target=<TARGET_ID>" -d 'document.title'
```

POST body: 要执行的 JavaScript 代码

返回:
```json
{
  "value": "页面标题"
}
```

#### 常用 eval 脚本

**获取页面文本内容:**
```javascript
document.body.innerText
```

**获取所有链接文本:**
```javascript
Array.from(document.querySelectorAll('a')).map(a => a.textContent.trim())
```

**查找包含特定文本的元素:**
```javascript
Array.from(document.querySelectorAll('*')).filter(el => el.textContent.includes('目标文本'))
```

**点击元素:**
```javascript
document.querySelector('selector').click()
```

**获取元素属性:**
```javascript
document.querySelector('selector').getAttribute('href')
```

### 5. 截图

```bash
curl -s "http://localhost:3456/screenshot?target=<TARGET_ID>&file=/tmp/screenshot.png"
```

参数:
- `target` (必需): Target ID
- `file` (必需): 保存截图的完整路径

### 6. 导航

```bash
curl -s "http://localhost:3456/navigate?target=<TARGET_ID>&url=https://example.com"
```

参数:
- `target` (必需): Target ID
- `url` (必需): 目标 URL

### 7. 后退

```bash
curl -s "http://localhost:3456/back?target=<TARGET_ID>"
```

### 8. 点击元素 (JS el.click())

```bash
curl -s -X POST "http://localhost:3456/click?target=<TARGET_ID>" -d 'button.submit'
```

POST body: CSS 选择器

注意: 不支持 `:contains()` 等非标准选择器

### 9. 真实鼠标点击 (触发对话框等)

```bash
curl -s -X POST "http://localhost:3456/clickAt?target=<TARGET_ID>" -d 'button.upload'
```

使用 CDP Input.dispatchMouseEvent 模拟用户手势

### 10. 文件上传

```bash
curl -s -X POST "http://localhost:3456/setFiles?target=<TARGET_ID>" -d '{"selector":"input[type=file]","files":["/path/to/file.png"]}'
```

### 11. 滚动

```bash
# 滚动到指定位置
curl -s "http://localhost:3456/scroll?target=<TARGET_ID>&y=3000"

# 滚动到底部
curl -s "http://localhost:3456/scroll?target=<TARGET_ID>&direction=bottom"
```

### 12. 关闭 Tab

```bash
curl -s "http://localhost:3456/close?target=<TARGET_ID>"
```

## 错误处理

API 返回错误时，响应中会包含:

```json
{
  "result": {
    "type": "object",
    "subtype": "error",
    "className": "DOMException",
    "description": "Error description"
  }
}
```

常见错误:
- **Selector 无效**: `SyntaxError: Failed to execute 'querySelector'...`
- **元素未找到**: 脚本返回 null 或 undefined
- **超时**: 页面加载超时

## 实用脚本模板

### 查找并点击表格行

```javascript
const rows = document.querySelectorAll('tbody tr');
for (const row of rows) {
  if (row.textContent.includes('目标文本')) {
    const link = row.querySelector('a');
    if (link) {
      link.click();
      break;
    }
  }
}
```

### 等待元素出现

```javascript
const waitForElement = (selector, timeout = 10000) => {
  const start = Date.now();
  while (Date.now() - start < timeout) {
    const el = document.querySelector(selector);
    if (el) return el;
    await new Promise(r => setTimeout(r, 100));
  }
  return null;
};
```

### 获取表格数据

```javascript
const getTableData = (tableSelector) => {
  const table = document.querySelector(tableSelector);
  const rows = table.querySelectorAll('tr');
  return Array.from(rows).map(row => {
    const cells = row.querySelectorAll('td, th');
    return Array.from(cells).map(cell => cell.textContent.trim());
  });
};
```

## 最佳实践

1. **等待页面加载**: 每次导航或点击后，等待 `ready: "complete"`
2. **使用精确选择器**: 避免使用模糊选择器，优先使用 ID 或特定类名
3. **错误处理**: 始终检查返回值，处理可能的错误情况
4. **截图调试**: 当脚本失败时，先截图查看页面状态
5. **不要关闭用户 Tab**: 只关闭自己创建的 background tab
