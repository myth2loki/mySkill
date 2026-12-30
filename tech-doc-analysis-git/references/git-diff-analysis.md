# Git Diff 解析与代码事实提取

本文档定义如何从 `git log`、`git diff`、`git show` 中提取结构化代码事实，覆盖 JS/TS、ArkTS、Java/Kotlin 等常见技术栈。

## 一、通用提取规则

### 1.1 命令组合

```bash
# 变更文件清单（含状态 A/M/D/R）
git diff --name-status <base>..<head>

# 详细 diff（按 hunk）
git diff <base>..<head>

# commit message 列表
git log --format="%H|%s|%b" <base>..<head>

# 单次 commit 的完整变更
git show <commit-hash> --stat
```

### 1.2 diff hunk 结构识别

```
diff --git a/src/api/user.ts b/src/api/user.ts
index abc..def 100644
--- a/src/api/user.ts
+++ b/src/api/user.ts
@@ -10,7 +10,9 @@ export async function fetchUser() {
-  const url = '/user/info';
+  const url = '/user/detail';
   const res = await request(url);
-  return res.data;
+  return res.data.user;
 }
```

提取要点：
- 文件路径：`a/src/api/user.ts` → `src/api/user.ts`
- 变更类型：根据 `@@` 上下文判断是修改（M）
- `+` 行：新增内容 → 提取新增事实
- `-` 行：删除内容 → 提取删除事实

## 二、按技术栈的解析模式

### 2.1 JavaScript / TypeScript

#### 接口/API 变更

```diff
+ export const fetchNewApi = (id: string) => request(`/new/api/${id}`);
- export const deleteOldApi = () => request('/old/api');
```

提取事实：
- 新增：函数 `fetchNewApi`，URL `/new/api/:id`，入参 `id: string`
- 删除：函数 `deleteOldApi`，URL `/old/api`

#### State / Props 变更

```diff
  interface UserProps {
    name: string;
+   age: number;
-   oldField: boolean;
  }
```

提取事实：
- 新增字段：`age: number`
- 删除字段：`oldField: boolean`

#### 组件变更

```diff
+ export function NewComponent({ title }: { title: string }) {
+   return <View><Text>{title}</Text></View>;
+ }
```

提取事实：
- 新增组件：`NewComponent`
- Props：`title: string`

#### 事件/交互变更

```diff
- <Button onClick={handleOld} />
+ <Button onClick={handleNew} />
+ <Button onLongPress={handleLongPress} />
```

提取事实：
- 事件替换：`onClick` 从 `handleOld` 改为 `handleNew`
- 新增事件：`onLongPress` → `handleLongPress`

#### 配置/常量变更

```diff
  const cmsConfig = {
    showBanner: true,
+   bannerInterval: 5000,
-   deprecatedFlag: false,
  };
```

提取事实：
- 新增配置项：`bannerInterval: 5000`
- 删除配置项：`deprecatedFlag`

### 2.2 鸿蒙 ArkTS

#### TurboModule 变更

```diff
  export class XXXModule extends UITurboModule implements TM.XXXModule.Spec {
+   doSomethingNew(param: string, promise: (result: string) => void) {
+     promise(`result: ${param}`);
+   }
-   doSomethingOld(): void {
-     // ...
-   }
  }
```

提取事实：
- 新增方法：`doSomethingNew`，异步，入参 `param: string`，出参 `string`
- 删除方法：`doSomethingOld`

#### View 组件 Props 变更

```diff
  @Component
  export struct XXXView {
-   @State title: string = '';
+   @State @Watch('onTitleChanged') title: string = '';
+   @State @Watch('onSubtitleChanged') subtitle: string = '';
```

提取事实：
- Props 变更：`title` 新增 `@Watch` 装饰器
- 新增 Props：`subtitle: string`，带 `@Watch('onSubtitleChanged')`

#### 类型映射变更

```diff
  // 类型映射表
  | Java/Kotlin | ArkTS |
  |-------------|-------|
  | String      | string|
+ | Long        | number|
- | JSONObject  | object|
+ | JSONObject  | ESObject|
```

提取事实：
- 新增映射：`Long → number`
- 修改映射：`JSONObject` 从 `object` 改为 `ESObject`

### 2.3 Java / Kotlin

#### 方法签名变更

```diff
  @ReactMethod
- fun doSomething(param: String, promise: Promise) {
+ fun doSomething(param: String, options: ReadableMap, promise: Promise) {
```

提取事实：
- 方法 `doSomething` 入参变更：新增 `options: ReadableMap`

#### 类/文件删除

```diff
- package com.xxx;
- public class OldModule extends ReactContextBaseJavaModule { ... }
```

提取事实：
- 删除类：`OldModule`
- 对应 ArkTS 转换中应删除该 Module 的文档描述

## 三、变更影响度评估

| 变更类型 | 影响度 | 文档处理策略 |
|---|---|---|
| 新增公共 API/接口 | 高 | 必须在文档中补充 |
| 删除公共 API/接口 | 高 | 必须从文档中删除或标记废弃 |
| 修改公共 API 签名 | 高 | 必须更新文档中的参数/返回值描述 |
| 新增/删除 State/Props 字段 | 中 | 更新对应组件文档 |
| 新增/删除内部函数 | 低 | 若文档未提及则忽略 |
| 纯样式/格式调整 | 无 | 忽略 |
| 文件重命名 | 中 | 更新文档中的文件路径引用 |

## 四、常见误识别与规避

| 场景 | 误识别风险 | 规避策略 |
|---|---|---|
| 代码格式化（prettier/lint） | 大量 `+/-` 行被误判为变更 | 忽略仅涉及空格、引号、分号的 diff |
| 测试文件变更 | 测试用例增删被误判为业务变更 | 优先关注 `src/`、`lib/` 目录，测试目录降低权重 |
| 依赖升级 | `package.json` 版本号变更 | 仅当依赖变更引入新 API 时才纳入 |
| 注释修改 | 注释增删被误判 | 忽略纯注释行的 `+/-` |
| 合并冲突解决 | 冲突标记残留 | 检查 diff 中是否包含 `<<<<<`、`=====`、`>>>>>` |
