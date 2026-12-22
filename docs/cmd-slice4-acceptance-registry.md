# CMD 切片 4（验收绑定）登记

本文件是切片 4 的施工登记与自选口径登记真源。施工依据：冻结设计 v0.1.8（alpha-pilot-knowledge 主干 `5ef924b0`，文件 `03-Design/AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1.md`，SHA-256 `fb0f44044152594a1061dea15452a81f6b70110bcc371737da2b4e09d70b3e0d`）与冻结合同 v0.1（主干 `906332aa`，文件 `04-Contracts/AP-PHASE1A-CMD-CONTRACT-v0.1.md`，SHA-256 `9292d75c61fdd6cbd7ae9cb8cb6d87d6a7ee9ff73cf6a7e42bb33ed2e968a005`），2026-12-22 开工前实测哈希与冻结登记一致。派单唯一准据：知识库议题 #15 评论 7949377044（简版 7949348515 已作废）；接单帖：#15 评论 7949612456。

## 范围与分段

同 PR #21 同分支 `feat/julia-cmd-slice1-20261218` 续作；只在 5434 隔离环境施工与活体（交付库 `alphapilot_cmd_iso_slice4`，运行域 `cmd-slice4-delivery-20261222`），public 终核全零、正式库零写入；零替身（含连接层）、真实角色登录；禁止 fallback／回退／吞错。

- 段一：PERM-38b 服务层本体（§8.2 受控失败审计接口＋调用方认证硬门，关联 S3-REG-26）＋ env_18 落点（§9.11 G03 环境第一判据，关联 m-02 登记）。ETA 2026-12-23 15:00。
- 段二：CMD-A10 本体（§5.6 受控入口／状态机呈现，关联 S3-REG-23）＋ CMD-A13 验收行本体（§3.10 状态机层，关联 S3-REG-24）。ETA 2026-12-24 15:00。
- 段三：AC-06 消费腿本体（合同行 389 写后双分形核证＋适用消费方真读回）。ETA 2026-12-25 15:00。
- 段四：验收绑定执行准备（A04 双路径逐值比对、A11 五模块样本登记、A12 失败关闭）＋整片回执。ETA 2026-12-26 15:00。

红线：UB-09／UB-18／UB-15 入口恒 BLOCKED；正式判定 A04／A11／A12／A13／FINAL 恒 NOT_RUN，隔离证据不冒充正式验收；记录头本体为正式首单与 A11 前硬门，本片不绕过、不冒充完成；不合并、不冻结。

## 段一设计出处（冻结设计行号）

- §8.2 第 4 项（行 5255 起）：受控接口调用方认证硬门——审计者接收 EXECUTION_FAILURE 报告时先认证真实调用方会话主体，并核对 caller == 目标尝试的 executor/producer 主体；伪报或替他主体上报一律 BLOCKED。三项受控例外（锁内主体撤销、已撤回命令残留 APPLYING 收口、组查实无 Attempt 成员收口）主体三字段定死填审计者实测主体，本段不涉及、不冒充。
- §13.12.2 PERM-38b（行 7182）：`CMD_EXECUTOR` 经受控接口伪报他人尝试失败 → BLOCKED。
- §8.2 第 2 项：准入拒绝由 `CMD_FAILURE_AUDITOR` 以独立事务写入 `FailedAttemptAuditLedger`；未认证请求不伪造主体引用（主体三列全空，M-03 已对齐可空性）。
- §13.12.3 ENV-18（行 7225）：正式环境合法读主体遭遇带 ISOLATED 绑定的截面持久化行，M12 正式读门 G03 环境第一判据拦截 → ST5（引 §9.2.1、§9.11 G03）。
- 落点实现：`source_adapters/market/cmd_controlled_entry_postgres.py`（受控失败审计接口 `report_execution_failure`＋读门 `read_section_via_gate`）；活体证据：`runtime/cmd_slice4_probe.py`（9 步）；门控集成测试：`tests/integration/test_cmd_slice4_db.py`（`ALPHAPILOT_CMD_SLICE4_PROBE=1`）。

## 自选口径登记（逐项待 Mira 预审裁认）

- **S4-REG-01（伪报拒绝的 failure_code 自选码）**：§8.2 只关闭 failure_code 为「非空规范码」、未给伪报情形字面码。本段自选 `FAILURE_REPORT_CALLER_MISMATCH`：认证通过的调用方上报他人尝试失败时，审计者以 ADMISSION_REJECTION 落盘（主体＝实测调用方、attempt 绑目标尝试、outcome BLOCKED），接口返回 BLOCKED。未认证情形沿用设计夹具族已有字面码 `CALLER_UNAUTHENTICATED`，不自选。
- **S4-REG-02（ENV-18 的读门单元形）**：本段在单个隔离库内登记双环境绑定——presented binding 由真实数据库身份（pg_control_system／库 oid／schema oid）＋环境种类（FORMAL／ISOLATED）经 `EnvironmentBinding.derive` 机械派生（与切片 3 探针 formal_env 派生同法），不采信载荷自报；读门以读者自身会话读行、比对行内 binding digest，不等放行 payload、等值才返回。此为 §13.12.3 所标「读门单元／隔离双库」前置中的读门单元形；正式环境真库读门不在本片范围。
- **S4-REG-03（段一隔离库与运行域）**：切片 4 交付库定为 `alphapilot_cmd_iso_slice4`、运行域 `cmd-slice4-delivery-20261222`，与切片 3 交付库隔离，避免覆盖切片 3 已收口证据；绑定经 `identity.derive_binding(admin, run_scope=...)` 按运行域派生（切片 3 非交付运行域同法）。
