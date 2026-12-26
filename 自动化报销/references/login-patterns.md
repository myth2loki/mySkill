# 登录页面模式参考

本文档记录已验证的登录页面模式和选择器，用于自动化登录流程。

## 携程内部认证系统

**域名**: `cas.intranet.infosec.ctripcorp.com`

### 页面特征

- 使用 SSO 单点登录
- 支持多种登录方式
- 可能有第三方登录选项

### 已知选择器

**按钮选择器:**
- `button:contains("第三方登录")`
- `button:contains("去哪儿用户登录")`
- `a:contains("第三方登录")`
- `a:contains("去哪儿用户登录")`

**文本检测:**
- "携程登录"
- "第三方登录"
- "去哪儿用户登录"
- "直接登录"

### 登录流程

1. 打开登录页面
2. 检测页面是否有"携程登录"或"第三方登录"选项
3. 如果有第三方登录:
   - 点击"第三方登录"
   - 等待页面变化
   - 点击"去哪儿用户登录"
4. 等待认证完成
5. 验证登录成功

### 常见问题

#### 问题: 点击按钮无响应

可能原因:
- 选择器不准确
- 按钮在 iframe 中
- 页面还在加载中

解决方案:
- 使用更精确的选择器
- 先等待页面完全加载
- 尝试使用 `/clickAt` 模拟真实鼠标点击

#### 问题: 页面显示其他登录选项

可能原因:
- 登录页面有多个入口
- 根据用户身份显示不同选项

解决方案:
- 检测页面实际存在的选项
- 动态选择可用的登录方式

## 去哪儿 OA 系统

**域名**: `newoa.corp.qunar.com`

### 页面特征

- OA 办公自动化系统
- 需要先登录携程 SSO
- 包含报销单、请假等审批流程

### 已知选择器

**报销单表格:**
- 表格容器: `table`
- 数据行: `tbody tr`
- 状态列: 包含"起草"、"已提交"、"已审批"等

**报销单链接:**
- 主题列通常包含 `<a>` 标签
- href 通常包含 `activityCode` 参数

### 常用操作

**查找报销单:**
```javascript
const rows = document.querySelectorAll('tbody tr');
for (const row of rows) {
  if (row.textContent.includes('起草')) {
    // 找到起草状态的报销单
    const link = row.querySelector('a');
    if (link) {
      console.log('找到链接:', link.href);
    }
  }
}
```

**获取报销单详情URL:**
```javascript
document.querySelector('table tbody tr a').href
```

## 页面状态检测

### 检测登录状态

```javascript
// 检测是否已登录
const isLoggedIn = () => {
  const userInfo = document.querySelector('.user-info, [class*="user"]');
  return userInfo !== null;
};

// 获取用户信息
const getUserInfo = () => {
  const text = document.body.textContent;
  const match = text.match(/用户[:：]\s*(\S+)/);
  return match ? match[1] : null;
};
```

### 检测页面加载状态

```javascript
const getReadyState = () => {
  const ready = document.readyState;
  return ready; // 'loading' | 'interactive' | 'complete'
};
```

## 等待策略

### 页面导航等待

```javascript
const waitForNavigation = (targetId, timeout = 10000) => {
  return new Promise((resolve, reject) => {
    const start = Date.now();

    const check = async () => {
      const info = await getPageInfo(targetId);
      if (info.ready === 'complete') {
        resolve();
      } else if (Date.now() - start > timeout) {
        reject(new Error('导航超时'));
      } else {
        setTimeout(check, 500);
      }
    };

    check();
  });
};
```

### 元素出现等待

```javascript
const waitForElement = (selector, timeout = 10000) => {
  const start = Date.now();

  return new Promise((resolve, reject) => {
    const check = () => {
      const el = document.querySelector(selector);
      if (el) {
        resolve(el);
      } else if (Date.now() - start > timeout) {
        reject(new Error(`元素 ${selector} 未在 ${timeout}ms 内出现`));
      } else {
        setTimeout(check, 100);
      }
    };

    check();
  });
};
```

## 错误恢复

### 登录失败恢复

1. 检查是否有 CAPTCHA 或安全提示
2. 验证账户状态和权限
3. 手动登录一次建立会话
4. 保存浏览器状态供后续自动化使用

### 页面元素缺失

1. 使用截图诊断问题
2. 检查是否需要滚动加载
3. 检查是否有懒加载内容
4. 尝试使用更通用的选择器

## 站点特定经验

### cas.intranet.infosec.ctripcorp.com

- **登录页面加载时间**: 通常 2-3 秒
- **第三方登录选项**: 通常需要点击展开
- **去哪儿用户登录**: 点击后可能需要等待 CAS 重定向
- **Session 过期**: 长时间不操作可能需要重新登录

### newoa.corp.qunar.com

- **报销单列表**: 默认显示 10 条/页
- **起草状态**: 白色或灰色背景标识
- **已提交状态**: 蓝色背景标识
- **表格行 hover**: 显示操作按钮

## 调试技巧

### 截图诊断

```bash
# 保存当前页面截图
curl -s "http://localhost:3456/screenshot?target=<TARGET_ID>&file=/tmp/debug.png"
```

### 查看 DOM 结构

```bash
# 获取 body 内部 HTML
curl -s -X POST "http://localhost:3456/eval?target=<TARGET_ID>" -d 'document.body.innerHTML' | head -c 500
```

### 查找所有按钮

```bash
# 列出页面上所有按钮文本
curl -s -X POST "http://localhost:3456/eval?target=<TARGET_ID>" -d 'Array.from(document.querySelectorAll("button")).map(b => b.textContent.trim()).join("\n")'
```

### 查找所有链接

```bash
# 列出页面上所有链接文本和 href
curl -s -X POST "http://localhost:3456/eval?target=<TARGET_ID>" -d 'Array.from(document.querySelectorAll("a")).map(a => `${a.textContent.trim()} -> ${a.href}`).join("\n")'
```
