# fabric-doctor 参考

## 命令

```bash
qrn fabric-doctor --cwd <项目>                    # 人读：检查项 + 下一步
qrn fabric-doctor --json --cwd <项目>             # 机器读：打到 stdout，可直接管道 parse
qrn fabric-doctor --json .fabric/doctor.json --cwd <项目>   # 写文件（弱模型建议用这个，避免管道解析出错）
qrn fabric-doctor --pending --cwd <项目>          # 待裁决命中清单（含稳定 id）
qrn fabric-doctor --init-verdicts --cwd <项目>    # 生成/增量更新裁决表骨架
qrn fabric-doctor --emit-handoff --cwd <项目>     # 生成 native 交接清单骨架
qrn fabric-doctor --report --cwd <项目>           # 生成交付报告 markdown
qrn fabric-doctor --hazards --cwd <项目>          # 高危模式命中摘要
qrn fabric-doctor --emit-focus --cwd <项目>       # 生成自测回归关注清单
qrn fabric-doctor --precheck --cwd <项目>         # 真打一次包（对齐 CI），结果供 FD019
qrn fabric-doctor --level L2 --cwd <项目>         # 只要求到 L2（决定退出码）
qrn fabric-doctor --skip-dry-run --cwd <项目>     # 跳过 codemod dry-run（更快，FD011 记为 skip）
```

**退出码**：达到目标 level（默认 L3）为 0，否则为 1。CI 和脚本可以直接用。

## 检查项全表

| ID | 门禁 | 判据 | 典型修法 |
|----|------|------|---------|
| FD001 | L1 | package.json 可读、有 `qunar-react-native` | 确认 `--cwd` 指对了项目根 |
| FD002 | L1 | QRN major ≥ 8（即 RN 0.77+） | `qrn upgrade-to-rn77` |
| FD003 | L1 | 依赖**达到**基线（不是字面相等） | 改 package.json → `qrn install` |
| FD005 | L1 | lock 的 specifier 跟上了 package.json | `qrn install`，禁止手改 lock |
| FD006 | L1 | `newArchEnabled: true` | `qrn upgrade-to-fabric` |
| FD007 | L1 | `index.yaml` 的 `bundle_type: hbc` | 同上 |
| FD008 | L2 | `.gitignore` 忽略 `codegen/` | 追加一行（warn，不卡门禁） |
| FD009 | L2 | `extension/` `qextension/` `codegen/` 未被 git 跟踪 | 加 gitignore + `git rm -r --cached` |
| FD010 | L2 | `.babelrc` 等无关配置没被误改 | 是工具误改就还原，并记为工具问题 |
| FD011 | L2 | 4 个 codemod 的 dry-run 均无命中 | `qrn fabric-fix --fix <names>` |
| FD012 | L2 | 扫描报告存在且不比源码旧 | `qrn upgrade-to-fabric --scan-only` |
| FD013 | L3 | 必裁命中 100% 已裁决 | 见 SKILL.md 裁决流程 |
| FD014 | L3 | 裁决证据完备 | FP 补 evidence，风险接受补 approvedBy |
| FD015 | L3 | native 交接清单存在 | `--emit-handoff` |
| FD016 | L3 | 过程产物未被 git 跟踪 | 从暂存区移除（warn） |
| FD017 | L3 | 高危模式关注清单已生成 | `--emit-focus`（warn，**不是门禁**） |
| FD018 | L2 | codemod 引入的包已在 package.json 声明 | 加进 dependencies 再 `qrn install`（warn） |
| FD019 | L3 | 编译预检已跑、未过期且通过 | `--precheck`；缺失或过期卡门禁，疑似预存失败降为 warn |

FD004 不存在：依赖基线原本按包拆成多条，后来合并进 FD003，id 不复用以免和历史报告对不上。

## 几个容易搞错的点

**FD003 判的是「达标」不是「相等」。** 项目用 `v8.1.21-beta` 而基线是 `v8.1.18` 会 pass
（高于基线，保留不动）；`git@host:org/repo.git` 与 `git@host/org/repo.git` 是同一个仓库，
不会因为写法不同报错。所以看到 doctor 说 FD003 fail，是真的低于基线，别怀疑它在挑刺。

**FD005 比的是 lock 与 package.json 的一致性，不是与基线的一致性。** 项目合法地用高于基线的版本时，
lock 里当然不会有基线的 ref。判据是 lock 的 specifier，**不看 `node_modules` 里的 `version` 字段**
（内部版本号与 tag 不对应）。

**扫描报告不存在时 FD013/FD014 是 skip 不是 pass。** 没扫过 ≠ 没命中。先把 FD012 修了。

**必裁 vs advisory。** `deprecated-api` / `native-component` / `native-module` / `font-weight`
必须逐条裁决；`pan-responder` / `useNativeDriver` 是 advisory —— Fabric 下大多正常工作，
强制逐条读代码只会淹没真正要看的项，doctor 把它们收进交付报告给自测回归当重点范围。

## 高危模式知识库

`hazards.json` 随 qrn-cli 分发，来源是迁移看板的 `known_fabric_hazards`。
抽取时剔除了项目特定的受影响文件清单（那是看板的调度状态，不该发给别的业务线）。

**为什么 hazard 不进 L3 门禁**：这些规则的原始形态是看板里的 `grep_command`，
用途是"帮人快速找可疑文件"，不是精确检测。实测在 1932 个文件的项目上一次命中 1002 处，
其中大量是注释行和无因果关系的同文件共存。把它当门禁会给接入阶段凭空加几百条作业，
与"缩短接入时间"的目标相反。所以它的产出是给自测回归用的关注清单。

扫描器不执行原始 grep 命令（跨平台不可靠、拼接执行不安全），
规则已归一成三种纯正则模式：`any-line`（行级单模式）、`line-all-of`（同一行全匹配）、
`file-all-of`（同一文件分别匹配，对应 `| xargs grep -l` 链）。整行注释会被跳过。

要新增或修改 hazard：改 qrn-cli 的 `src/lib/fabric-doctor/hazards.json`，
或改看板后重跑抽取脚本。

## 编译预检

原理、归因规则、副作用、手工兜底命令见 [precheck.md](precheck.md)。

## 裁决表格式

`.fabric/verdicts.json`：

```json
{
  "schemaVersion": 1,
  "project": "h_home_rn",
  "verdicts": [
    {
      "id": "deprecated-api:setNativeProps:src/foo/Bar.js:42",
      "kind": "deprecated-api",
      "symbol": "setNativeProps",
      "file": "src/foo/Bar.js",
      "line": 42,
      "verdict": "false-positive",
      "reason": "同名方法重写，实为 setState",
      "evidence": "src/foo/Bar.js:42-45 定义 setNativeProps(){ this.setState(...) }，不是 RN 的宿主方法",
      "decidedBy": "agent",
      "decidedAt": "2026-09-07T10:00:00Z"
    }
  ]
}
```

`id` 由 doctor 生成，**不要自己拼**：跑 `--init-verdicts` 拿骨架，只填 verdict/reason/evidence。

代码改动后命中消失的条目会被标 `stale: true` 保留，用于追溯，不计入覆盖率。

## 项目级基线豁免

个别项目确实不能升到基线时，在项目里放 `.fabric/baseline.json`：

```json
{
  "overrides": {
    "qunar-react-native": {
      "spec": "git+ssh://.../qrn-js.git#v8.1.17",
      "reason": "依赖 X 与 v8.1.18 的 Y 变更冲突，等 X 发版后跟进（2026-09-07 记）"
    }
  }
}
```

**没有 `reason` 的覆盖不生效** —— 否则它就是个静默降级开关。

## 排障

**JSON 输出解析失败**：`fabric-doctor` 已加入 `ignoreCheckCmds`，stdout 是纯 JSON。
如果还有杂质，改用 `--json <文件路径>` 写文件再读。

**dry-run 很慢**：大项目上 4 个 codemod 全跑要一会儿。只想看配置类问题时加 `--skip-dry-run`。

**不是 git 仓库**：FD009/FD010/FD016 会记为 skip，其余照常。
