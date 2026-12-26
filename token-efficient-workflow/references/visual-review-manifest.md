# 图片审查清单

清单描述一个“视觉审查单元”的图片、状态和检查目标，不包含旧聊天、源码或完整日志。

## 审查单元拆分

- 独立单图可以形成一个审查单元。
- 需要比较的期望图、实际图和关联状态必须放在同一个审查单元。
- 同一流程的初始态、目标态和异常态需要判断一致性时放在同一个审查单元。
- 不机械地按每张图片启动 worker。一个审查单元对应一次清单和一次 ephemeral thread。
- 多个互不相关的审查单元可以并行提交，但受视觉 worker 并发槽限制，默认上限为 `2`。

## 视觉验收示例

```json
{
  "version": 1,
  "task_type": "visual_acceptance",
  "goal": "检查周边游气泡选中态是否符合设计",
  "device": {
    "name": "iPhone XS Max",
    "viewport": {
      "width": 375,
      "height": 812,
      "scale": 3
    }
  },
  "known_strings": [
    "喇叭沟门原始森林公园",
    "距您 82km"
  ],
  "images": [
    {
      "id": "design-selected",
      "role": "expected",
      "path": "/absolute/path/figma-selected.png",
      "state": "selected",
      "description": "Figma 选中态设计图"
    },
    {
      "id": "ios-selected",
      "role": "actual",
      "path": "/absolute/path/ios-selected.png",
      "state": "selected",
      "description": "iOS 真机选中态截图"
    }
  ],
  "checks": [
    {
      "id": "selected-bubble-shadow",
      "expectation": "气泡阴影、圆角、主副标题和底部留白与期望图一致",
      "severity": "major",
      "image_ids": [
        "design-selected",
        "ios-selected"
      ]
    },
    {
      "id": "selected-bubble-no-clipping",
      "expectation": "气泡内容完整显示，没有裁字、遮挡或出屏",
      "severity": "blocker",
      "image_ids": [
        "ios-selected"
      ]
    }
  ]
}
```

`visual_acceptance` 返回：

- `status`：`pass`、`fail` 或 `unverified`
- `summary`
- `findings`：失败或无法确认的检查项，包含严重级别、观察结果、期望结果和图片 id

## 图片 OCR 示例

```json
{
  "version": 1,
  "task_type": "ocr_extract",
  "goal": "读取结果页状态栏、标题和按钮文案",
  "device": {
    "name": "Android Honor TFY-AN00",
    "viewport": {
      "width": 360,
      "height": 800,
      "scale": 3
    }
  },
  "known_strings": [
    "发布成功",
    "继续发布"
  ],
  "images": [
    {
      "id": "android-success",
      "role": "actual",
      "path": "/absolute/path/android-success.png",
      "state": "success",
      "description": "Android 真机发布成功页"
    }
  ]
}
```

`ocr_extract` 返回：

- `status`：`complete` 或 `unverified`
- `summary`
- `text_blocks`：按图片和阅读顺序排列，包含 `image_id`、`location`、`text`
- `uncertainties`：无法确认、被遮挡、被裁切或存在歧义的片段

`known_strings` 只作为精确文案提示，不能诱导 reviewer 补写图片中不存在的文字。

## 字段约束

- `version`：固定为 `1`。
- `task_type`：`visual_acceptance` 或 `ocr_extract`；省略时按 `visual_acceptance` 处理。
- `goal`：本次审查目标。
- `device.name`：设备或模拟器名称。
- `device.viewport`：逻辑尺寸和缩放比例，必须与实际截图口径一致。
- `images`：至少包含一张 `actual` 图片。
- `images[].role`：`expected`、`actual` 或 `reference`。
- `images[].path`：已存在的本地绝对路径，支持 PNG、JPG、JPEG 和 WebP。
- `images[].state`：截图对应的页面状态。
- `known_strings`：可选，最多 100 项，用于提示需要精确核对的可见文案。
- `checks`：`visual_acceptance` 必填且至少一项；`ocr_extract` 可省略。
- `checks[].severity`：`blocker`、`major` 或 `minor`。
- `checks[].image_ids`：本次检查需要同时查看的图片。

## 输入与执行原则

- 使用原始截图和原始设计图，以 `localImage`、`detail="original"` 提交，不预先缩放、压缩或把本地 OCR 结果当成图片事实。
- 只复制当前审查单元所需的图片和状态说明，不复制主会话历史。
- 主会话不得直接加载图片。图片先落盘，主会话只保留路径，并把路径交给 ephemeral visual worker。
- 原图已经足够清晰时直接判断原图，不先裁切；只有原图无法看清时才补充局部证据。
- reviewer 返回 `unverified` 时，应补充正确状态、分辨率更高的截图、清晰局部或明确期望图后重新审查。
- worker 只读，禁止创建下一层 thread、调用 subagent、修改文件或继续委派。

## 缓存与并发

- 缓存键包含每张图片的 SHA-256、规范化清单、`task_type`、Prompt 版本和输出 Schema 版本。
- 图片内容、状态、检查项、已知文案或任务类型变化都会产生新缓存键。
- 缓存命中时直接返回已保存的结构化结果，不启动模型。
- 模型没有返回有效 JSON 时不写入缓存，避免一次偶发失败污染后续请求。
- 默认并发槽上限为 `2`，可通过 `TOKEN_WORKFLOW_VISUAL_CONCURRENCY` 设置，最大 `16`。
- 并发槽已满时脚本返回 `blocked`，不得绕过脚本继续创建视觉 worker。
- 同一缓存键使用文件锁去重，避免相同图片和清单同时发起两次模型请求。
- 完整原始响应保存在 `visual-reviews/`；缓存只保存已解析的有效结果。
