# 安全模型

[English](en/SECURITY.md)

PAM v1.1 是成熟的 local-first 开源基线，不等于企业多租户安全认证。

## 安全不变量

- 窄 Scope 资产不能向宽 Scope 或其他用户/项目泄漏。
- Agent/MCP 不能晋升 Role/Skill、删除、导入导出或改变治理策略。
- Evidence 和召回文本不能改变系统权限。
- Candidate、Archived、Rejected 不进入默认 Active 上下文。
- Skill 验证/回放绑定内容哈希；风险覆盖必须有理由并审计。
- AgentPack 在解析前限制路径、大小和压缩比，并校验完整性/引用。
- 签名有效与发布者受信任是两个不同判断。

## Prompt Injection

PAM 使用双层控制：治理状态机是主边界；确定性中英文风险规则只是辅助审核信号。规则检测指令覆盖、凭据泄露、安全绕过、角色伪造和可疑外传命令。它可能漏报或误报，不能替代人工审核、隔离执行和最小权限。MCP Prompt 明确把召回内容标记为参考数据。

## AgentPack

SHA-256 只能检测内容变化，Ed25519 可验证持有私钥者签发。只有本地受信任公钥匹配时才认为 publisher trusted。私钥只应位于 `.pam/` 或外部密钥存储，不应写进 Pack、配置仓库或日志。未安装 `crypto` 可选依赖时，普通无签名 Pack 仍可用。

## 本地数据

SQLite 无字段级加密；`sensitivity` 只是标签。使用 OS ACL、加密磁盘、最小权限账户和加密备份。不要存储凭据、支付/医疗/身份数据或未经授权的机密。逻辑删除无法保证 WAL、备份、文件系统缓存和 SSD 的物理擦除。

## MCP

当前只有本地 stdio，无认证、TLS 或限流。不要桥接到公网。若 Agent 拥有不受限 Shell，它可以直接运行 CLI，因此应将 MCP 进程与治理账户分离。

## 不在 local-first 核心范围

PostgreSQL、多租户 IAM、网络 Transport、TLS、字段加密和密钥轮换属于未来可选服务化层；不得在没有这些控制时宣称网络生产就绪。

漏洞报告流程见仓库根目录 [SECURITY.md](../SECURITY.md)。
