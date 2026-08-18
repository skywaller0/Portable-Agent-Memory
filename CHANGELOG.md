# Changelog

本项目遵循 Semantic Versioning。AgentPack 格式版本单独记录在[数据协议](docs/PROTOCOL.md)中。

## 1.1.1 - 2026-08-18

### Fixed

- 备份恢复先进行完整 PAM 语义校验，失败时自动回滚恢复前保护备份。
- 普通资产状态迁移、Skill 验证和回放写入增加版本 CAS，避免并发操作互相覆盖。
- Skill 编译检测 slug 冲突，并通过生成清单清理已管理的陈旧输出。
- AgentPack 导出、编译和 Embedding 重建改用分页，避免 10,000 条硬上限造成静默遗漏。
- FTS 完整性检查改为校验 Asset ID 集合、缺失项、多余项和重复项。
- 备份标签限制为安全文件名；补充项目 URL 元数据和 CI 覆盖率门禁。

## 1.1.0 - 2026-08-12

### Added

- 可执行 Replay Suite 1.0：使用 JSON 参数数组定义多用例本地回放，支持退出码、标准输出/错误断言、超时、结果明细和套件 SHA-256。
- SQLite Schema v3 持久化 Embedding 缓存，按 Provider、维度和资产内容哈希自动命中或失效，并支持全量或 Scope 重建。
- 完整本地数据库备份管理：创建、列出、校验和恢复；恢复前自动生成保护备份并执行 PAM 完整性检查。
- `pam config show|get|set`、`pam replay-template`、`pam embedding-rebuild` 及新的备份恢复 CLI。

### Changed

- Python 包版本提升到 1.1.0；Canonical Schema 仍为 1.0，AgentPack 仍为 1.1。
- Skill 回放可直接执行仓库内 Replay Suite；原有手工 `passed/total` 记录方式继续兼容。
- 混合检索复用本地 Embedding，内容修改、资产删除、Scope 删除和保留清理会正确更新缓存。

## 1.0.0 - 2026-08-12

### Added

- 稳定 Canonical Asset Schema 1.0、严格文档验证和 `pam.__all__` 公共 API。
- 可选 dependency-free Hashing Embedding Provider，以及 keyword/semantic/metadata 混合检索与解释。
- CrewAI 双向 Adapter、Codex/Claude Code/Cursor 配置 Fixture 和 MCP `pam_context` Prompt。
- Skill 回放成功阈值、内容哈希门禁、Prompt Injection 风险评分和只读 HTML 审核报告。
- AgentPack 1.1、1.0→1.1 迁移工具、可选 Ed25519 发布者签名和受信任公钥验证。
- 完整中英文 README、协议、安全、运维、兼容、开发、发布和路线图文档。
- GitHub 行为准则、支持政策、Issue Forms 和 Pull Request 模板。

### Changed

- Python 包版本提升到 1.0.0；支持 Python 3.11–3.13。
- AgentPack 默认写入 `memories/` 的 1.1 格式，同时继续读取历史 1.0 `memorys/` 格式。
- Skill 高风险/验证/回放覆盖统一要求明确理由并写入审计。
- 路线图将 PostgreSQL、多租户、网络 MCP、TLS 和字段加密明确保留在 0.6 服务化范围之外。

### Security

- 签名有效性与发布者信任分离；仅本地配置的受信任公钥可建立 publisher trust。
- Prompt Injection 评分被明确限定为审核信号，治理状态机和人工批准仍是主安全边界。

## 0.5.0 - 2026-08-12

### Added

- 结构化 Store Protocol、能力声明与 SQLite 契约测试。
- 严格配置校验、安全模板和 AgentPack 配额配置接线。
- allowlist Skill 验证器、结果 Evidence、内容哈希门禁和审计化人工覆盖。
- 精确 Scope 删除预览/确认、共享 Evidence 保护及年龄保留策略。
- Schema v1 与 AgentPack 1.0 固定兼容夹具、Python 3.11-3.13 CI 和发布构建工作流。
- 公开 API、弃用政策和 0.5 运维文档。

### Security

- 验证命令使用参数数组和 `shell=False`，并限制 CWD、执行时间与输出大小。
- 数据目录默认不得越出 `PAM_HOME`；破坏性维护操作默认 dry-run。
- 明确区分应用层删除与不可保证的 SQLite/SSD 物理擦除。

## 0.3.0 - 2026-08-12

### Added

- SQLite Schema v2、迁移前本地备份、完整性报告和 FTS 安全修复。
- Skill 修订 Candidate、统一 Diff、原子晋升、版本历史与回滚 Candidate。
- 失败轨迹反例进入 Skill Candidate 的避免事项。
- 通用 JSON/JSONL Trace Adapter、注册表和 `pam.trace_adapters` Entry Point 发现。
- Recall 命中字段、词项、Scope 与加权分数组成解释，以及 metadata 精确过滤。
- AgentPack 文件数、单文件、总解压大小和压缩比限制，以及只读 dry-run 预览。
- `conflicts`、`audit`、`stats`、`gc` 和 `batch-remember` 维护命令。

### Security

- 拒绝 Windows 反斜杠和盘符形式的 ZIP 路径穿越。
- `gc` 默认 dry-run；数据库修复只重建 FTS，不隐式删除 Canonical Asset。

## 0.2.0 - 2026-08-12

### Added

- 显式 `conflict_key`、可审核 Memory 冲突 Candidate 与人工解决命令。
- SQLite `BEGIN IMMEDIATE` 并发幂等写入、10 秒 busy timeout 和修订并发保护。
- AgentPack 默认历史链闭包、引用校验、事务化导入与显式冲突策略。
- Scope 保护的 `pam_get_asset`、`pam_get_evidence` 和 Recall 内联 Evidence。
- MCP Tool 扩展为十个，并在 CI 中覆盖 MCP SDK 1.x/2.x stdio。
- MCP 客户端配置优先使用当前虚拟环境的绝对 `pam-mcp` 路径。

### Changed

- 无 Scope 的 Asset Resource 被安全 Tool 取代。
- AgentPack 同 ID 导入由隐式覆盖改为默认拒绝，覆盖必须显式选择。

## 0.1.0 - 2026-08-12

### Added

- Python 3.11+ 的 local-first 核心实现。
- SQLite + FTS5 存储、多词/CJK 检索回退与相关性、置信度、Scope、时效综合排序。
- Memory、Role、Skill、Evidence 与 Feedback Canonical Model。
- 组织、用户、项目、Agent、会话五级 Scope。
- Candidate、Active、Archived 与 Rejected 生命周期。
- 重复成功轨迹到 Skill Candidate 的规则提炼器。
- Memory 幂等去重、Evidence 合并、有效期过滤和可追溯修订链。
- MCP stdio Server 和八个 Tool，包括 Memory 修订、历史与 Trace 摄取。
- MCP Python SDK 1.x `FastMCP` 与 2.x `MCPServer` 兼容入口。
- LangGraph 与 OpenAI Agents 双向 Adapter，可注入召回上下文并归一化运行轨迹。
- 人工治理 CLI。
- 带 Manifest、SHA-256 和路径检查的 AgentPack 1.0。
- Agent Skills、Prompt、OpenAI Agents SDK 与 LangGraph 编译目标。
- 单元测试、安全回归、mypy strict 和 GitHub Actions CI。
- 仓库内 `.pam/` 默认数据目录和可移动相对配置。

### Security

- Role/Skill 默认 Candidate，晋升需要显式人工批准。
- MCP 不提供晋升、删除、导入导出和编译操作。
- AgentPack 导入拒绝路径穿越和校验和不一致。
- Scope 隔离、删除不可见和 Candidate 编译隔离均有回归测试。
