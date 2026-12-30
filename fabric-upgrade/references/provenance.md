# 改动归因协议

> 目标：让用户随时能知道，当前项目里哪些改动来自 qrn-cli，哪些来自 qrn install，哪些是 agent 手改。

## 基本规则

- 每个阶段前后都看一次当前项目 git 状态。
- 每次运行 qrn-cli 后，立即记录新增 / 修改 / 删除的文件。
- agent 手改前先说明要改什么；手改后把文件归到 agent 分类。
- lock 文件归因只能是 `qrn install`，不能归到 agent 手改。

## 推荐阶段

1. **baseline**
   - 升级前记录当前 git 状态。
   - 若项目已有脏改，先在总结中标明"升级前已存在"，不要归因给本次升级。

2. **install**
   - 修改 `package.json` 后运行 `qrn install`。
   - `package.json` 可归为 agent 或 qrn-cli，取决于是谁改的；lock 归为 `qrn install`。
   - `qrn install` 还会把 `extension/`、`qextension/` 从 qunar-react-native 复制进项目根（gitignore）——归为 install 产物，不计入升级 diff，也不要被 codemod 改动。

3. **upgrade-to-fabric**
   - 运行 `qrn upgrade-to-fabric` 后记录 diff。
   - 典型工具改动：Fabric 配置、`.gitignore`、升级 checklist、扫描报告。

4. **fabric-fix**
   - 先 dry-run，再 apply。
   - apply 后命中的代码文件归为 qrn-cli codemod。

5. **agent-fix**
   - 工具覆盖不到、但 Paper 兼容可说明的小范围改动，归为 agent 手改。
   - 每个文件要写原因，例如"清理 Fabric 字重冲突"、"替换项目特有废弃 API"。

6. **cleanup**
   - 默认不提交过程产物。
   - 清理报告文件本身可归为 agent cleanup，但最终总结里只需说明"过程产物未提交/已清理"。

## 最终归因模板

```text
qrn-cli upgrade-to-fabric：
- fileA：原因
- fileB：原因

qrn-cli fabric-fix：
- fileC：fix name / 原因

qrn install：
- qrn-77.lock：由 install 刷新

agent 手改：
- fileD：原因，Paper 兼容说明

过程产物：
- 未提交 / 已清理 / 用户要求保留

升级前已有改动：
- fileE：未触碰
```
