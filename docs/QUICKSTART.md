# 快速开始

[English](en/QUICKSTART.md)

## 1. 仓库内安装

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
.\.venv\Scripts\pam.exe init
.\.venv\Scripts\pam.exe doctor
```

数据库位于 `.pam/pam.db`。MCP 需要 `pip install -e ".[mcp]"`，签名需要 `.[crypto]`。

## 2. Memory

```powershell
pam remember "项目使用 Python 3.12" --project-id pam --conflict-key runtime
pam recall "运行时" --project-id pam --explain
pam revise <asset_id> "项目使用 Python 3.13" --reason "升级"
pam history <new_asset_id>
```

相同正文幂等合并；同 `conflict_key` 不同正文生成 Candidate，使用 `resolve-conflict` 人工裁决。

## 3. Skill

```powershell
pam skill test-workflow "运行测试并解释失败" --project-id pam
pam review <candidate_id> --html .\.pam\review.html
pam replay-template .\replay.json
# 按项目实际命令编辑 replay.json 后执行
pam skill-replay <candidate_id> --file .\replay.json
pam promote <candidate_id>
```

若配置要求验证，先运行 `pam skill-validate <id> --validator pytest`。风险高或门禁失败不能晋升；覆盖必须使用 `--validation-override --reason "..."`。

## 4. 本地混合检索

```powershell
pam config set retrieval_mode hybrid
pam embedding-rebuild --project-id pam
pam recall "测试流程" --project-id pam --explain
```

Embedding 缓存在 `.pam/pam.db`，无需向量数据库或模型下载。资产内容改变后缓存自动失效。

## 5. MCP

```powershell
pam connect codex
pam connect claude-code
pam connect cursor
```

复制输出到对应客户端。Agent 只能 Read/Append，不能 Govern。

## 6. 迁移与备份

```powershell
pam export .\.pam\packs\project.agentpack
pam import .\.pam\packs\project.agentpack --dry-run
pam import .\.pam\packs\project.agentpack
pam backup create --label before-change
pam backup list
```

签名发布和旧 Pack 迁移见[运维手册](OPERATIONS.md)。
