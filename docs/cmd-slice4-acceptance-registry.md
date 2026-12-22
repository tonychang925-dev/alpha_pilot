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
- **S4-REG-04（不存在尝试的上报口径，段一必修附带次要项）**：已认证调用方上报不存在的 attempt，冻结设计未给字面口径。本段定为**准入拒绝落盘**：审计者以 ADMISSION_REJECTION 落一行（attempt_kind＝NONE、不绑不存在的尝试、主体＝实测调用方），failure_code 自选 `ATTEMPT_NOT_FOUND`（§8.2 只关闭 failure_code 为非空规范码、未给此情形字面码），接口返回 BLOCKED，不再抛无审计行的异常、不静默。自选码待 Mira 裁认。
- **S4-REG-05（自报路径入参契约）**：`report_execution_failure` 自报分支新增两入参并登记契约：①`termination_kind` 封闭二值 DETERMINISTIC_REJECTION／TECHNICAL_FAILURE，failure_outcome 由其机械派生（前者 BLOCKED、后者 FAILED，依 §8.2 第 3 项与 §3.9.2），调用方不得自由选 outcome；②`rollback_confirmed` 必须为真（调用方按主事务实测回滚状态传入），未确认回滚不构成失败终态（属执行者自身 COMMIT_UNKNOWN 结果事件），接口以显式异常拒绝且零落盘。两入参之外的值域一律显式异常、无落盘、无吞错。**两入参均为必填、无默认值**（2026-12-22 复预审定点必修后补注）：签名不提供缺省，调用方不传即在调用层显式失败、不落盘；探针全部调用点显式传参，自报步详情表述与实参一致。
- **S4-REG-06（段一必修修法选择：甲）**：Mira 段一预审必修（#15 评论 7950460340）给甲乙二选，本段**选甲**并登记理由：§8.2 第 3 项的同事务配对是冻结设计的正解，配对写入策略与夹具写形在切片 3 已全部就位，段一交付库内 att-s4-0001 的悬空审计行由配对补齐语义在重跑时补齐终态（不另造数据、不改已落行）；选乙只是把正解推迟到后续段、且段一证据面须降格，自报路径已交付在外，没有收窄的收益。落地形：审计者单一连接单一事务、写序固定为失败审计行→结果事件终态→（仅确定性拒绝）队列终局事件；同 request 重报按 failed_audit_id 校验后补齐缺失的配对行（幂等），尝试已在他人审计行下终态时结果事件唯一索引使整包回滚、接口零残留、异常如实传播。探针新增四步断言：配对绑定、技术故障 FAILED 配对、整包回滚负例、不存在尝试落准入拒绝。施工实测补记：审计者会话因授权收窄无法求值队列事件表的 SELECT 策略（其实测 permission denied for table proposal_registration；执行者／草稿者会话可直读，逐一实测），且已存在终局时插入会被策略以「已存在终局」先于唯一索引拒绝——故队列终局的存在性判定走调用方会话读（与草稿 queue_version_id 同属调用方腿，只作幂等路由、不作放行依据），写仍在审计者事务内过插入策略校验，另保留确定性编号＋保存点插入吸收终局唯一索引冲突作竞态兜底；幂等语义不变、不放宽审计者任何授权。
