# CMD 切片 3 登记文档（批次 1：隔离身份信任根；批次 2：核验函数 (C)–(F) 与身份/提案域 RLS；合并交付甲：PERM/ENV 环境矩阵与审计链；合并交付乙：spre/G14/CMD-A10/A13 总装；独立审计定点修复轮）

真源：冻结设计 v0.1.8《AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1.md》（主干提交 `5ef924b0`，SHA-256 `fb0f44044152594a1061dea15452a81f6b70110bcc371737da2b4e09d70b3e0d`）与冻结合同 v0.1《AP-PHASE1A-CMD-CONTRACT-v0.1.md》（主干提交 `906332aa`，SHA-256 `9292d75c61fdd6cbd7ae9cb8cb6d87d6a7ee9ff73cf6a7e42bb33ed2e968a005`）。引用前已实测哈希比对，两文件均与冻结登记一致。

本文件登记切片 3 全片（批次 1、批次 2、合并交付甲、合并交付乙）及独立审计定点修复轮的落点、自选口径与机器计数；正式判定恒 `NOT_RUN`，活体证据与正式验收分开。UB-09、UB-18、UB-15 入口恒 `BLOCKED` 不变；记录头本体延期硬门不变。

## 批次 1 落点

| 项 | 落点 |
|---|---|
| 存储实现 | `source_adapters/market/cmd_identity_postgres.py` |
| 活体探针 | `runtime/cmd_slice3_probe.py`（17 步） |
| 真库集成测试 | `tests/integration/test_cmd_slice3_identity_db.py`（环境门 `ALPHAPILOT_CMD_SLICE3_PROBE=1`，每跑新建 HEAD 绑定隔离库） |
| 机器计数生成器 | `runtime/cmd_slice3_doc_counts.py` |
| 机器计数断言 | `tests/unit/test_cmd_slice3_doc_counts.py` |
| 摘要键集补登 | `core/contracts/cmd.py` 的 `DIGEST_KEY_SETS` 新增 `IdentityRevocationEvent` 与 `EnvironmentBinding` 两条，逐字取自设计 §7.4.1 真列表 |
| 隔离库（交付链） | 5434 集群独立隔离库 `alphapilot_cmd_iso_slice3`，`run_scope = cmd-slice3-20261222` |
| 隔离主体口令文件 | `/Users/admin/alphapilot-pg/credentials/pgpass-cmd-iso-slice3`（0600，部署时一次性生成、永不静默重置） |

## 设计出处（行号为冻结设计文件行号）

- 身份两表字段、唯一约束、零可变字段与撤销规则：§4.2（行 2445–2477）。
- `principal_kind` 封闭集枚举：§4.3（行 2483）；隔离测试主体链：§4.6（行 4019–4038）与 §13.2（行 6557–6577）。
- 属主角色、17/18 组角色、登录角色命名形与禁 `SET ROLE`：§4.4.2 二（行 2526–2546）。
- Bootstrap 一次性超级用户 seed：§4.4.2 三（行 2543–2546）。
- 核验函数 (A) `verify_current_principal` 与 (B) `verify_current_principal_role` 全文及授权：§4.4.2（行 2588–2658）。
- 身份两表 SELECT 策略显式 SQL：§4.4.2 #1.1/#1.2（行 3004–3035）；INSERT 模板 TPL-INS-ROLE / TPL-INS-SINGLE 与策略闭环矩阵第 1、2 行：§4.4.2（行 3859–3886、3960–3961）。
- schema 授权名单（`cmd_core, cmd_sec` 授 16 个正式组、`cmd_sec` 授 `role_temp_asset_assembler`、属主需读表 SELECT 归 `cmd_rls_func_owner`、`REVOKE ALL ON SCHEMA ... FROM PUBLIC`）：§4.4.2 〇/二（行 2548–2587）；身份两表读写集（写者仅 `CMD_IDENTITY_REGISTRAR`、读者 15 类、`AI_OP` 零权限）：§8.6 矩阵第 1、2 行（行 5350–5351）。批次 1 首版曾误引「§4.4.2 六」为授权矩阵出处，修复轮已订正。
- 摘要纳入键集：§7.4.1（行 4933–5052）——`TrustedIdentityRegistration` 9 项、`IdentityRevocationEvent` 6 项、`EnvironmentBinding` 4 项。
- `EnvironmentBinding` 派生：§9.2.1（行 5434–5460）；隔离验收形（独立临时库或隔离 schema）：§9.2.3–§9.2.4。

## 自选口径登记（设计未给字面值、按冻结规则机械落地的选择，逐项待 Mira 预审裁认）

- **S3-REG-01（计数口径，已按 Mira 预审裁认更正）**：批次 1 首版登记称「§4.3 枚举、§4.4.2 组角色名单与 §4.6 隔离链名单逐项枚举均为 18 个值」，该前提不成立——Mira 预审（#15 评论 7936421405）亲核：§4.3 枚举恰 17 类（行 2484–2500）、§4.4.2 组角色恰 17 个（行 2541）、§4.6/§13.2 隔离链均无 `OP_OPINION` 主体；`OP_OPINION` 是 §4.4.1 的 `proposal_source_kind`、由 `AI_OP` 提交，非 `principal_kind`。首版集外新增 `OP_OPINION` 主体/`role_op_opinion`/登记违 §4.2「集外一律 BLOCKED」。修复轮已删除该主体、组角色与登记，现行计数为 **17 类主体 / 17 个组角色 / 18 条登记**（17 主体 + 1 撤销夹具）。本项自选前提撤回，不再请裁。
- **S3-REG-02（IRE 插入策略模板代入缺口）**：策略闭环矩阵将 `IdentityRevocationEvent` 的 INSERT 策略标为 `TPL-INS-SINGLE`，但该模板须绑定行为人 verified identity ref 列，而 §4.2 的撤销 DTO 无此列（`identity_registration_ref` 指向被撤销登记而非行为人）。本批按失败关闭落地：`verify_current_principal_role(env, ['CMD_IDENTITY_REGISTRAR'])` ＋ 行为人同主体同类核对（`revoked_by_principal_id` 须等于会话主体自身登记行的 `principal_id`）＋ `revoked_at >= 被撤销登记.verified_at`（§4.2 明文规则）。比模板字面更严、不放宽；请 Mira/设计侧裁认模板在此表的正式代入口径。
- **S3-REG-03（隔离物理形）**：§9.2.4 允许隔离验收形落「独立临时库或隔离 schema」；本批选独立隔离库（5434 上 `alphapilot_cmd_iso_slice3`），库内 schema 名按 §4.4.2 原名 `cmd_core` / `cmd_sec`。`alphapilot_m12` 零写入，public 三项计数每步复核为 0。
- **S3-REG-04（主体命名）**：登录角色按设计形 `u_cmd_<env>_<principal_id>`，隔离链 env 标签取 `iso`；`principal_id` 取 `<kind 小写下划线形>_01`（如 `cmd_identity_registrar_01`）。设计未给隔离链字面 `principal_id`，此为本链自选命名，后续批次沿用。
- **S3-REG-05（正式历史读域配给，修复轮定死）**：批次 1 首版仅 `CMD_AUDIT_READER` 登记六域、其余登记空元组，与 §4.6-9/§13.2 及 §8.6 冲突，修复轮按设计原文定死配给：`M12_CONSUMER_READER` 登记设计八值全集（§13.2「覆盖正式七域与观察池」、§4.6 第 9 项含 `OBSERVATION_POOL_T_MINUS_1` 域配给）；`CMD_DRAFT_BUILDER` 登记观察域 `OBSERVATION_POOL_T_MINUS_1`（§8.6 `ObservationSnapshot` 行「持观察域配给」）；`CMD_AUDIT_READER` 登记设计八值全集（沿首版「全部正式历史（经 G14）」口径，值集由六值改设计八值）；其余各类登记空元组 fail-closed（§4.3 逐域配给默认空集）。**八值/六值差登记**：设计 §1.4.1 `SnapshotDomain` 为八值（含 Tony 2026-12-17 批准的工程域 `FORMAL_ANNOTATION`、`SAME_DAY_ROLE_AS_OF_T`），现行冻结 M12 代码枚举（`core/contracts/m12.py`）仅六值；本模块配给值集按设计八值以字面字符串承载（与 `core/contracts/cmd.py` 的 `DOMAIN_ORDER` 同形），不改 M12 冻结枚举（不在本批授权内），待 M12 合同升版时对齐。**零可变与变更路径**：登记一律零可变，本批配给已定死、不延期；后续如需变更配给，唯一路径为撤销旧登记 + 新登记（append-only），不做原地更新。另：`allowed_formal_history_domains` 列类型已由 `jsonb` 改 `text[]`，与设计函数 (C) 的 `ANY(该列)` 逐字兼容（修复轮第 4 项）。
- **S3-REG-06（函数批次前置）**：身份两表的策略与批次 1 活体证据（撤销后拒识）机械依赖核验函数 (A)/(B)，本批先行按 §4.4.2 原文落地 (A)/(B) 两函数；(C)–(F) 四函数仍归批次 2，不在本批范围。
- **S3-REG-07（引用值字面形）**：`credential_binding_ref = cred:iso:<principal_id>`、`identity_provider_ref = idp:alphapilot-cmd-iso`、登记号 `tir-iso-<principal_id 连字符形>`、撤销号 `ire-iso-<principal_id 连字符形>` 为隔离链数据值自选形，非设计字面值，登记备查。

## 批次 1 修复轮（2026-12-22，Mira 预审 7936421405 打回四项）

1. **S3-REG-01**：删除 `OP_OPINION` 主体、`role_op_opinion` 组角色与对应登记，计数改 17 类 / 17 组 / 登记 18（见 S3-REG-01 更正条）。
2. **表级 / schema 超授**：`_grants_sql` 按 §8.6 与 §4.4.2 名单重写——身份两表 `SELECT` 仅 15 读者组、`INSERT` 仅登记员组；schema `USAGE` 按名单（16 正式组得 `cmd_core, cmd_sec`，TEMP 仅 `cmd_sec`）；补 `REVOKE ALL ON SCHEMA cmd_core, cmd_sec FROM PUBLIC`，并带收敛 REVOKE 使重部署自动消除首版超授。探针新增 `grant_matrix_and_allocations` 步（AI_OP / TEMP 表权负例、PUBLIC 与 TEMP 的 schema 负例、OP_OPINION 角色不存在断言、三项配给断言），探针 16 步 → 17 步。
3. **S3-REG-05**：配给按 §4.6-9 / §13.2 / §8.6 定死（见 S3-REG-05 重写条），八值/六值差与零可变变更路径一并登记。
4. **列类型**：`allowed_formal_history_domains` 由 `jsonb` 改 `text[]`。

交付链已在隔离库 `alphapilot_cmd_iso_slice3` 整库重建（旧库删除后按新代码重部署），`role_op_opinion` 与 `u_cmd_iso_op_opinion_01` 两角色已自集群删除（其余隔离测试库内仅撤销其授权、不动数据）。

## 批次 2 落点（2026-12-22）

| 项 | 落点 |
|---|---|
| 域存储实现 | `source_adapters/market/cmd_domain_postgres.py`（13 张 `cmd_core` 表 DDL、核验函数 (C)–(F)、26 条 RLS 策略、§8.6 表级授权、`deploy_domain()` 幂等部署、经各写主体本人 RLS 会话落盘的夹具链 `DomainFixtures`） |
| 活体探针 | `runtime/cmd_slice3_probe.py` 扩至 32 步（批次 1 的 17 步 + 批次 2 的 15 步） |
| 规范编码补登 | `core/contracts/cmd.py` 的 `ExactProposalKey` 补 `_canonical_keys` / `as_fields`（见 S3-REG-11） |
| 隔离库（交付链） | 同批次 1：5434 独立隔离库 `alphapilot_cmd_iso_slice3`，`run_scope = cmd-slice3-20261222`；`alphapilot_m12` 零写入、public 三项计数为 0 |

13 张表：`proposal_registration`、`manual_proposal_ledger`、`queue_version_registration`、`queue_version_event_ledger`、`command_group_ledger`、`command_draft_ledger`、`command_attempt_ledger`、`command_attempt_result_event_ledger`、`failed_attempt_audit_ledger`、`owner_approval_ledger`、`analyst_review_ledger`、`owner_decision_event_ledger`、`snapshot_production_attempt_ledger`。属主 `cmd_rls_func_owner` 对其中 12 张获 `SELECT`（`snapshot_production_attempt_ledger` 不在 §4.4.2 的 14 张属主需读表内——其 SELECT 策略无属主首分支——属主对全域恰读 14 表＝身份两表 + 本批 12 表，探针 `owner_reads_exactly_14` 步断言）。

## 批次 2 设计出处（行号为冻结设计文件行号）

- 核验函数 (C) `verify_current_principal_domain_read`、(D) `verify_group_exists`、(E) `verify_command_blocked_terminal_release`、(F) `verify_qve_event_link` 全文及授权名单：§4.4.2（行 2661–3010），逐字落地（落仓前已与设计原文逐块机械比对一致）；四函数均为 `LANGUAGE sql`、`STABLE`、`SECURITY DEFINER`、`SET search_path = pg_catalog`、属主 `cmd_rls_func_owner`、`REVOKE EXECUTE FROM PUBLIC` 后按名单授 `EXECUTE`。
- SELECT 策略 1.3–1.14（care/faa/cd/qve/qvr/mp/oa/cg/ca/spa/ar/ode）：§4.4.2 第 1 节，逐字落地。
- `proposal_registration` 的 source-shape CHECK 与 INSERT/SELECT 策略：§4.4.2 第 2 节，逐字落地（四分形与 producer/pinned 约束照原文）。
- `qve_insert_policy` 全文与部分唯一索引 `uq_qve_command_blocked_terminal`：§4.4.2 第 4 节，逐字落地（13 类 event_kind 显式互斥分形）。
- `care_insert_policy` 全文：§4.4.2 第 6 节，逐字落地。
- INSERT 模板 TPL-INS-SINGLE / TPL-INS-ROLE / TPL-INS-PROD-KIND 与策略闭环矩阵：§4.4.2 第 7、8 节；本批 10 条模板实例化策略（mp/qvr/cd/cg/oa/ar/ode/ca/faa/spa 的 `*_insert_policy`）的策略名与写主体逐行按闭环矩阵（qvr 与 faa 为 TPL-INS-ROLE，其余为 TPL-INS-SINGLE，spa 为 TPL-INS-PROD-KIND）。
- 表级授权（先对 17 组 + PUBLIC 全量 REVOKE 收敛、再按矩阵 GRANT）：§8.6。
- 唯一性约束：ode `UNIQUE(env, command_id, decision_kind)`、care 终态部分唯一索引、faa 部分唯一 `(attempt_id, failure_class)`、ca 部分唯一 `(group_attempt_id, command_id)` 与耦合 CHECK、spa 唯一键 `(production_attempt_id)`：§4.x（行 4164–4177）；qvr/oa/ar/ca 唯一键沿切片 1 已审计 DDL。
- DB26a/b 活体：§13.6（行 6864–6865）——AI_OP 独立隔离登录角色（隶属 `role_ai_op`、禁 SET ROLE、对身份两表零 SELECT）经函数 (A) 核验写入 `ProposalRegistration(OP_OPINION)` 预期 SUCCEEDED 且保持身份表零直读（DB26a）；同角色伪填他人 `producer_principal_id` 或 SET ROLE 后写入预期 BLOCKED（DB26b）。探针步 `db26a_op_opinion_registered` / `db26b_impersonation_blocked` 覆盖，含登记摘要按存储行复算与零落盘断言。

## 批次 2 自选口径登记（续编号，逐项待 Mira 预审裁认）

- **S3-REG-08（范围切分）**：§4.4.2 第 4 节中 `qtae_insert_policy`、`crel_insert_policy`、`grel_insert_policy` 三策略分别依赖 `queue_judgment_record`、`catchup_plan_ledger` 等表，不在本批函数 (C)–(F) 与身份/提案域策略的依赖集内，本批未建、未落地，拟续编号登记延期至批次 3；同理逐域四表与 `AuditAccessRecord` / `RunAuthorizationRegistration` 归批次 3/5、`spre_insert_policy` 归批次 5。`GroupProposalRegistration`、`QueueThemeRegistration` 两表不在本批函数/策略依赖内、未建。以上切分已在批次 2 接单帖（#15 评论 7937532023）明示，请 Mira 裁认。
- **S3-REG-09（夹具摘要自选值，前提更正——审计修复轮 m-02）**：原登记称 `ManualProposalLedger`、`QueueVersionRegistration`、`QueueVersionEventLedger` 三对象在 §7.4.1 无登记键集，前提失准，现更正：§7.4.1（行 4990–5012）对 `MANUAL_PROPOSAL`（10 键）、`QueueVersionRegistration`（11 键）、`QueueVersionEvent`（17 键）与 `SnapshotProductionAttempt`（9 键）均有正式登记，仅 `core/contracts/cmd.py` 的 `DIGEST_KEY_SETS` 尚未补齐这四组。本片夹具摘要（`payload_digest`、`proposal_digest`、`event_digest`）与 `snapshot_production_attempt_ledger.production_digest` 仍取固定标签字符串的 sha256（`_fixture_digest`）作为隔离夹具值，不冒充按 §7.4.1 键集重算的正式摘要；合同层键集补齐后夹具摘要应改按登记键集重算，归后续切片处理。草稿摘要走有键集的 `CMD-COMMAND-DIGEST-v1`、`typed_payload` 在规范编码下取空元组（规范编码禁 dict/list，只收元组与带 `_canonical_keys` 的闭合对象）。夹具时间戳取确定性递增时钟（固定纪元 + 每调用 +1 秒）：登记摘要内嵌时间戳，重跑须复算同值，此为探针幂等的机械前提，非设计字面值。
- **S3-REG-10（care 表物理列补齐）**：`command_attempt_result_event_ledger` 的 §4.4.2 物理形须含 `environment_binding_digest` 列——函数 (E) 与 `care_insert_policy` 均引用该列（SQL 语言函数创建期即校验列存在）；切片 1/2 的隔离 schema 存储表无此列，本批 DDL 按 §4.4.2 函数/策略引用补列，夹具插入同步补值。
- **S3-REG-11（ExactProposalKey 规范编码补登）**：`core/contracts/cmd.py` 的 `ExactProposalKey`（§10.2）原本未带 `_canonical_keys` / `as_fields`，`canonical_encode` 对其抛 `CmdContractError`，`digest_of("ProposalRegistration", ...)` 根本无法编码。本批按同文件 `ObjectKey` 的既有模式为其补登两成员（键序＝其三字段声明序：`producer_module_or_source`、`proposal_id`、`pinned_version_ref`），编码形为闭合 O-tag 对象。此为合同层补登、非语义变更，请 Mira/设计侧裁认。
- **接线注记（非自选口径，备查）**：qve 诊断列沿切片 1 物理名 `held_diagnostics`（设计 §10.6 名为 `diagnostics`）；组批准行 `oa-iso-grp-0001` 的 `command_id` 取组 id 以避 `owner_approval_ledger` 的 `UNIQUE(env, command_id)` 与成员批准行冲突；`proposal_registration` 的 exact-key 形状 CHECK 出处为切片 1 已审计 DDL 与 §10.5 字段表；`uq_qve_command_blocked_terminal` 以 `IF NOT EXISTS` 幂等适配；设计 §4.4.2 内唯一索引经全文核对只有 `uq_qve_command_blocked_terminal` 一条，先前以为存在的两条 `proposal_registration` 唯一索引在设计原文中不存在，未自造。

## 批次 2 修复轮（2026-12-22，Mira 预审评论 7938994408 定点打回一项）

- **打回项**：DB26b 活体负例证据无效。探针伪填插入的 `exact_proposal_key` 字面量在 `MANUAL_PROPOSER` 后多一个引号（求值形为 `""`），插入在 JSON 解析期即以 `InvalidTextRepresentation`（SQLSTATE 22P02）失败、未到达 RLS 策略判定；`_expect_error` 接受任意异常，该步在未真正验证伪填被 RLS 拒绝时报绿，批次 2 回执「伪填被拒」与亲跑明细不符。认下属实。
- **修复一（字面量）**：去掉多余引号；修复后字面量求值经 `json.loads` 验证合法，键集三字段与 §10.2 `ExactProposalKey` 一致（`producer_module_or_source`、`proposal_id`、`pinned_version_ref`）。
- **修复二（断言收紧）**：`_expect_error` 废止，代以 `_expect_sqlstate(fn, label, sqlstate)`——异常 SQLSTATE 与所验机制不符即抛 `AssertionError`、整轮探针红，不再有任意异常充数。
- **负例自查清单（16 处调用点，修复前先在 scratch 库逐项实测真实异常类型、再逐项钉码）**：钉 42501（`InsufficientPrivilege`，表权/RLS/函数 EXECUTE/SET ROLE 拒绝）共 15 处——executor insert、registrar update、registrar delete、set role（批次 1 步）、backdated revocation（RLS）、db26b forge（RLS）、db26b set role、function (D) grant（EXECUTE 权）、second CBT（RLS）、forged R2 event（RLS）、foreign withdrawal（RLS）、care executor BLOCKED（RLS）、care cross-attempt（RLS）、spa RWOP DERIVATION（RLS）、auditor draft read（表权）；钉 23505（`UniqueViolation`）1 处——duplicate revocation（`identity_revocation_event_identity_registration_ref_key`）。JSON 解析类错误（22P02）自此不得出现在任何机制验证负例中。
- **修复后活体**：全新 scratch 库（`alphapilot_cmd_iso_b2fix2`）首跑与交付库双跑均 32/32 全绿；DB26b 伪填实测 `InsufficientPrivilege`（42501，`new row violates row-level security policy for table "proposal_registration"`），提案登记行 5/5 不变（零落盘）；生产代码零改动（本轮仅探针文件、登记文档与机器计数块）。


## 合并交付甲落点（2026-12-22，原批次 3＋4 合并交付）

| 项 | 落点 |
|---|---|
| 矩阵存储实现 | `source_adapters/market/cmd_matrix_postgres.py`（其余 32 张 `cmd_core` 表 + `cmd_iso.temp_asset_fixture` DDL、65 条 RLS 策略、§8.6 表级授权、§8.2 无 Attempt 分形唯一索引、`deploy_matrix()` 幂等部署、经各写主体本人 RLS 会话落盘的夹具链 `MatrixFixtures`） |
| 活体探针 | `runtime/cmd_slice3_probe.py` 扩至 136 步（批次 1–2 的 32 步 + 合并甲 104 步：部署对账 1、PERM 71、§8.6 对账与 §8.6.2 隔离 2、ENV 21、审计链 9） |
| 隔离库（交付链） | 同前批：5434 独立隔离库 `alphapilot_cmd_iso_slice3`，`run_scope = cmd-slice3-20261222`；`alphapilot_m12` 零写入、public 三项计数为 0 |

32 张矩阵表：`group_proposal_registration`、`queue_theme_registration`、`queue_judgment_record`、`queue_theme_assignment_event_ledger`、`catchup_plan_ledger`、`catchup_registration_event_ledger`、`group_reconciliation_event_ledger`、`run_authorization_registration`、`run_manifest_ledger`、`initialization_authorization_registration`、`initialization_manifest_ledger`、`snapshot_production_result_event_ledger`、`snapshot_production_registration`、`snapshot_production_result_set_ledger`、`snapshot_production_audit_ledger`、`command_ledger`、`domain_event_ledger`、`active_pool_segment_projection`、`formal_history_snapshot`、`snapshot_version_registry`、`publication_set_ledger`、`cmd_manifest`、`intermediate_state_registration`、`intermediate_state_release_event`、`command_audit_ledger`、`stop_registry`、`stop_release_event`、`applied_command_receipt`、`post_commit_readback_record`、`rw_observation_manifest_ledger`、`observation_snapshot`、`audit_access_record`。属主 `cmd_rls_func_owner` 新增 6 表 `SELECT`（`formal_history_snapshot`、`snapshot_version_registry`、`domain_event_ledger`、`observation_snapshot`、`audit_access_record`、`run_authorization_registration`——均 §4.4.2 模板/显式策略的属主首分支表），对全域恰读 20 表，探针 `owner_reads_exactly_20` 步断言。

## 合并交付甲设计出处（行号为冻结设计文件行号）

- §8.6 权限矩阵（行 5344–5422，48 行）：逐表读者/写者集落 `_GRANTS` 并逐行对账（探针 `matrix_grants_reconciled` 以 `information_schema.role_table_grants` 全量比对）；全表 UPDATE/DELETE/TRUNCATE 禁止、唯一例外 `active_pool_segment_projection` 仅 CMD_EXECUTOR 锁内同步三权。
- §13.12.2 PERM-01a–48a 与 PERM-RLS-01–03（71 行）、§13.12.3 ENV-01–18（21 行）：逐行活体，负例一律 `_expect_sqlstate` 钉 42501 并逐项断言零落盘；域可见性行（29b/31b/32b）按 S3-REG-13 落形。
- §4.4.2 闭环矩阵与模板区（行 3855–4009）：显式 SQL（qtae/crel/grel 双策略/audit_access 双策略/run_authorization select/spre 仅 SELECT）逐字落地；TPL-INS-SINGLE / TPL-INS-ROLE / TPL-INS-PROD-KIND / TPL-ALL-ROLE / TPL-SEL-ROLE / TPL-SEL-SELF-OR-ROLE / TPL-SEL-DOMAIN / TPL-ISOLATED-ONLY 按矩阵逐表实例化，新策略 65 条（cmd_core 63 + cmd_iso 2）。
- §8.1–§8.5 审计链（行 5190–5343）：审计同事务对（`command_ledger` + `command_audit_ledger` 同一执行者事务落盘）；§8.2 三类入口分离与三类受控例外分形（S3-REG-19 落形）；§8.3 缺审计检出与停写守卫（S3-REG-16 落形）；§8.4 停止登记 scope 形 DDL CHECK（DOMAIN_WRITE_PATH 必带域、ENVIRONMENT_WRITE_PATH 恒空，混填 23514）；§8.5 失败语义封闭集逐行核验。
- S3-REG-08 落位：qtae/crel/grel 三策略及依赖表、逐域四表全部落入本交付；`AuditAccessRecord` 与 `RunAuthorizationRegistration` 两表按合并甲指令在本交付完整落位（含 `audit_access_record_insert_policy` 显式 SQL），原 3/5 切分就此收口（S3-REG-14）；仅 `spre_insert_policy` 与 G14 落盘行为腿、CMD-R11/R12a/R12b 与 A13 总装归合并交付乙。

## 合并交付甲自选口径登记（续编号，逐项待 Mira 预审裁认）

- **S3-REG-12（catchup_plan_ledger 写入模板代入）**：`CatchupPlan` DTO（§2.12.1）无行为人三元组，闭环矩阵标 TPL-INS-SINGLE 无列可绑（同 S3-REG-02 的 IRE 代入缺口类）→ 按 TPL-INS-ROLE 形（`ARRAY['CMD_DRAFT_BUILDER']`）失败关闭落地。
- **S3-REG-13（PERM-29b/31b 等价形）**：两行字面前置「无 FORMAL_ANNOTATION／LIVE_SCOPE 配给之 M12_CONSUMER_READER」在本链不存在——M12 登记为八值全集（S3-REG-05 定死，探针步内实测断言其登记确含该两域）。改以同机制等价形执行：配给仅观察域的 CMD_DRAFT_BUILDER 对 FORMAL_ANNOTATION 域事件行／LIVE_SCOPE 截面行 SELECT 得零行（管理员侧行存在）；PERM-32b 为字面形（CMD_VERSION_READER 配给空集）。
- **S3-REG-14（spre 与两表落位收口）**：`snapshot_production_result_event_ledger` 本交付落表本体 + TPL-SEL-SELF-OR-ROLE SELECT 策略 + §8.6 授权，INSERT 无策略失败关闭（PERM-24a/24b 以 42501 验证）；`spre_insert_policy` 与 G14 落盘行为腿归交付乙。`audit_access_record`、`run_authorization_registration` 两表在甲完整落位，乙保留 CMD-R11/R12a/R12b 活体与 G14 读门行为活体。
- **S3-REG-15（faa 无 Attempt 分形唯一索引补建）**：§8.2 的 (env, command_id, failure_code, request_ref) 唯一绑定在批次 2 落盘形中缺失，本交付补建部分唯一索引 `uq_faa_no_attempt_fractal`（`attempt_id IS NULL AND command_id IS NOT NULL`），NONE 分形同四元组二次落盘实测 23505；非改批次 2 既有口径。
- **S3-REG-16（§8.3 停写守卫活体层形）**：守卫是受控入口准入判据（§4.5 第 5 步停机检查 + §3.9.3）、非 RLS 策略；探针以设计准入判据谓词（同环境未解除 StopRegistration 存在性）在 SQL 层演示「检出孤儿命令 → 停机登记 → 守卫阻断 → 解除释放 → 守卫清除」全序，层形如实标注为受控入口准入层。
- **S3-REG-17（ENV-18 的 DB 层形）**：ENV-18 的 DB 层形 = 核验函数 (C) 的环境第一判据——M12 以 FORMAL 摘要调用恒 false、ISOLATED 摘要 + 已配给域为 true，且 FORMAL 环境行对其零可见；ST5 命名属 §9.11 G03 读门层，读门本体活体归交付乙。
- **S3-REG-18（cmd_iso 夹具表物理名）**：设计仅给逻辑对象 `IsolatedTempAssetTables`，物理名自选 `cmd_iso.temp_asset_fixture`。
- **S3-REG-19（§8.2 三类受控例外的 DB 层形）**：三类例外的 DB 层形 = 审计者专属写路径 + 分形落盘形 + 终态唯一活体；三项客观证据前置（锁内撤销事件、Owner 撤回事件、无 Attempt 证明）属受控接口职责、非 DB 约束，层形如实标注。
- **S3-REG-20（物理列补齐通则）**：DTO 以 EnvironmentBinding 对象承载者一律落 `environment_binding_digest` 物理列（S3-REG-10 先例通则化）；`post_commit_readback_record` 逐域唯一以 (env, production_result_set_ref, target_domain) 落地。

## 合并交付甲探针维护注记（非口径变更，备查）

- 批次 2 探针步 `domain_chain_counts` 与 `care_insert_guards` 的全表计数在合并甲夹具行（`att-mx-*` / `faa-mx-*` / `care-mx-*` / `ode-mx-*`）落盘后于复跑时漂移；两步计数已收窄至批次 2 自有夹具行（`att-iso-%` / `faa-iso-%` / `care-iso-%` / `ode-iso-%`），断言对象与原步完全一致、仅计数域收窄，复跑幂等恢复。§8.3 停机/释放两行与三类例外分形行改存在性守卫插入，同为复跑幂等机械前提。


## 合并交付乙落点（2026-12-22，原批次 5＋6 合并交付）

- `snapshot_production_result_event_ledger` 的 `spre_insert_policy`（§4.4.2 第 6 项显式 SQL 逐字）落位，与既有 TPL-SEL-SELF-OR-ROLE SELECT 策略并存（该表策略 2 条）；G14 落盘行为腿随之活体：生产者分支（CMD_EXECUTOR 的 DERIVATION SUCCEEDED／COMMIT_UNKNOWN、RW_OBSERVATION_PRODUCER 的 RW_OBSERVATION SUCCEEDED）与审计者分支（CMD_FAILURE_AUDITOR 对他人 Attempt 的 BLOCKED、绑定 PRODUCTION_ATTEMPT 失败审计）均经各自登录会话落盘，五条负例（执行者写 BLOCKED、审计者写 SUCCEEDED、RW 生产者写 DERIVATION 结果、SUCCEEDED 携带失败审计引用、审计者 BLOCKED 绑定他人失败审计）全数 42501 零落盘。S3-REG-08 归批次 5 延期项至此全部落入乙、结清。
- `snapshot_production_attempt_ledger` 物理列 `manifest_digest` 补齐（S3-REG-21）：矩阵部署层 `ADD COLUMN IF NOT EXISTS` + 既有夹具行以各自 `command_digest` 回填，域模块 DDL 同步带列、新库出生即完整；spre 审计者分支 EXISTS 的 manifest 绑定由此可达。
- G14 行为腿（CMD-R11／R12a／R12b）在隔离真库以真实角色活体：R11＝M12_CONSUMER_READER 经自身会话写 ALLOWED 审计行（已核验调用者＝自身）与 DENIED 审计行（未认证调用者 verified 为 NULL、declared 原样保留），CMD_AUDIT_READER 读回；R12b＝CMD_EXECUTOR 直写 `audit_access_record` 被 §8.6 特权矩阵拒绝（42501、零落盘）；R12a＝按设计 §13 确定性夹具 REVOKE 消费组对 `audit_access_record` 的 INSERT 后 G14 写以真实 42501 失败关闭（撤销尝试前后行数不变、无审计行落盘），步内恢复授权后同一写落盘成功。PERM-29b／31b 沿 S3-REG-13 以**等价形**执行（非字面行），PERM-32b 为字面形，均在本片活体证据内。
- CMD-A10 的 DB 层负例前置落位：未获目标域配给的 CMD_VERSION_READER 查询 LIVE_SCOPE 版本清单得零行（管理员侧行存在），机制与 PERM-32b 同；受控入口／状态机本体归切片 4（S3-REG-23）。
- A13 活体总装：17 类隔离主体逐一以自身登录角色连接（session_user＝`u_cmd_iso_<principal>`）并经核验函数 (B) 对自身登记核验全过；SET ROLE 切入外组对执行者与草案构建者均 42501；消费会话冒充他人为已核验调用者写 G14 审计行被插入策略拒绝（已核验调用者绑定由 session_user 派生）；提案侧冒充由批次 2 的 DB26b 覆盖。CMD-A13 验收行本体（命令 APPLIED 后执行前撤回→BLOCKED）属受控入口状态机层、DB 层无对应约束，本片只登记层形（S3-REG-24），不冒充。
- 探针步数 136→146（新增十步：`spre_insert_policy_deployed`、`spre_producer_branches_land`、`spre_auditor_branch_lands`、`spre_negative_branches_blocked`、`g14_r11_allowed_denied_land`、`g14_r12b_executor_direct_write_blocked`、`g14_r12a_revoke_insert_fail_closed`、`cmd_a10_version_reader_blocked`、`a13_full_chain_login_verify`、`a13_set_role_impersonation_blocked`），隔离库双跑（分进程）均 146/146 全绿、public 三项＋身份表终核 0/0/0/0；正式判定恒 NOT_RUN、UB 恒 BLOCKED 不变。

## 合并交付乙设计出处（行号为冻结设计文件行号）

- §4.4.2 第 6 项（行 3789–3855）：`spre_insert_policy` 显式 SQL 全文逐字落位（生产者两分支 + 审计者分支，EXISTS 绑定 spa 的 manifest_digest 与 faa 的 PRODUCTION_ATTEMPT 审计行）。
- §8.1.1／§9.11 G14 与 CMD-R11／R12a／R12b（行 6923–6925）：消费者经读门读合法截面、G14 写 AuditAccessRecord 成功返回（R11）；REVOKE INSERT 致 G14 写失败、读失败关闭不返回（R12a，§13 确定性夹具）；非消费者直写被拒、绕行写不入本表（R12b）。
- CMD-A10（行 6756，引 §5.6、§4.4.2）：未获配给的版本读者查版本清单 BLOCKED——本片落 DB 层负例形。
- CMD-A13（行 6759，引 §3.10 行 2279 起）与 §13.2 隔离主体链：本片落隔离角色活体总装（登录核验、禁 SET ROLE、冒充负例）；验收行状态机本体归切片 4。

## 合并交付乙自选口径登记（续编号，逐项待 Mira 预审裁认）

- **S3-REG-21（已废止——独立审计 B-01 裁定）**：原口径「spa 的 manifest_digest 物理列补齐 + 既有行以 command_digest 回填」经 Antigravity 整片独立审计（2026-12-22）裁定违反 §6.8「全表零 command_id、零 UPDATE」与 Mira 专项裁定，**回填口径废止，严禁带入切片 4 与正式部署**。修复轮已按 §6.8.1 对齐物理表形：`snapshot_production_attempt_ledger` 移除 `command_id`/`command_group_id`/`command_digest`，补 `manifest_ref text NOT NULL` 与 `manifest_digest text NOT NULL`；`snapshot_production_result_event_ledger.manifest_digest` 改 NOT NULL；全部 spa 夹具（`build_spa`、`spa-iso-rw-0001`、`spa-b-ce-0001/0002`、perm 的 `_spa_row`）在插入时直接写入各自的 `manifest_ref` 与独立 `manifest_digest`，不再借用任何命令摘要；部署层回填 UPDATE 已删除。另经审计实查更正历史口径：该表并非切片 1/2 遗留，而是切片 3 批次 2 首次新建。
- **S3-REG-22（G14 行为腿的 DB 层形）**：R11 的 DB 层形 = 消费者自身会话经 `audit_access_record_insert_policy` 落 ALLOWED／DENIED 两行 + 审计读者读回；R12b 的 DB 层形 = §8.6 特权矩阵无 INSERT 授权的真实拒绝；R12a 按设计自带确定性夹具（REVOKE INSERT）落形、三者均为活体证据、与正式验收分开报告，正式判定恒 NOT_RUN。
- **S3-REG-23（CMD-A10 的 DB 层形）**：本片只落 DB 层负例（未配给读者零可见），与 PERM-32b 机制同一但按验收行独立取证；受控入口对 BLOCKED 的状态机呈现归切片 4，不在本片冒充。
- **S3-REG-24（CMD-A13 的层形登记）**：本片 A13 证据 = §13.2 隔离主体链活体总装（17 主体登录核验 + SET ROLE 拒绝 + 会话冒充拒绝）；验收行「APPLIED 后写执行前撤回事件→BLOCKED」的阻断属受控入口状态机层（§3.10）、DB 层无对应约束，只登记层形、归切片 4 本体。
- **S3-REG-25（探针计数口径注记，合并甲收口注记的结清）**：探针幂等口径定为**分进程复跑**——每进程完整运行一次、步步 insert-if-absent／存在性守卫，跨进程双跑实测均 146/146；同进程内二次调用 `run_probe` 不在支持口径内（夹具计数按进程一次设计），计数块与回执数字一律以分进程单跑为准。另两处批次 2 步计数随乙夹具行落盘作同类收窄（断言对象不变、仅计数域收窄至批次 2 自有夹具行）：`spa_prod_kind_fractals` 全表计数收窄至 `spa-iso-%`；`domain_chain_counts` 的 spa 项同收窄。R12a 步断言由「撤销中零行」改为「撤销尝试前后行数不变 + 恢复后落盘 1 行」，以容复跑时既有行在位。

## 独立审计定点修复轮（2026-12-22，Antigravity 整片审计 REVISION_REQUIRED：阻断 2／重大 4／次要 3）

审计报告：PR #21 评论 7948275070（SHA-256 648ed009…89ec，审计时头 c0f93756）；Mira 逐条核验认下并派定点修复（知识库议题 #15 评论 7948279669）。九项逐项落点：

| 审计项 | 修复落点 |
|---|---|
| B-01 回填与 §6.8 表形 | 见 S3-REG-21 改写：删回填 UPDATE、spa 表按 §6.8.1 对齐（零 command_id/command_digest、manifest_ref/manifest_digest NOT NULL）、spre 表 manifest_digest 改 NOT NULL、夹具直写各自清单值；spre 终态部分唯一索引（§5.2）一并补齐 |
| B-02 属主越权 6 表 | `OWNER_READ_TABLES_A` 授权删除，部署收敛阶段显式 `REVOKE SELECT` 六表（formal_history_snapshot、snapshot_version_registry、domain_event_ledger、observation_snapshot、audit_access_record、run_authorization_registration）；探针恢复 `owner_reads_exactly_14`，按授权目录与权限核验双路精确比对 §4.4.2 的 14 表名单 |
| M-01 物理不可变触发器 | 共享函数 `cmd_sec.raise_immutable_violation()`（42501）；46 张 cmd_core 不可变表（身份 2＋域 13＋矩阵 31）各挂 BEFORE UPDATE OR DELETE OR TRUNCATE 触发器，三个 deploy 幂等部署；探针步 `immutable_triggers_deployed` 核存在性 46/46 并实测管理员连接 UPDATE/DELETE/TRUNCATE 三路均被触发器以 42501 拒绝 |
| M-02 终核陈旧快照 | `public_counts()` 调用移至探针末尾步内实时执行；第四项收紧为 public 表集全核（既有 3 表之外为 0）＋正式库无 cmd_core/cmd_sec/cmd_iso schema |
| M-03 faa 主体三列 | principal 三列放开可空并加同空同非空 CHECK（`faa_principal_all_or_none`）；`request_ref` 按 §8.2 改 NOT NULL、`environment_binding_digest` 按 §8.2 改可空（见 S3-REG-27）；探针新增步 `faa_unauthenticated_admission_lands`：未认证 ADMISSION_REJECTION 经审计者会话落盘、三列全 NULL 活体 |
| M-04 证据真判定四项 | `ai_op_zero_visibility` 改双表 `_expect_sqlstate(..., "42501")`；perm_38b 换表撤销并诚实登记（S3-REG-26）；新增步 `audit_pair_rollback_negative`（CMD-DB04 形：确定性 REVOKE INSERT 夹具→同事务命令+审计写 42501 整包回滚、command_ledger 零残留、夹具内恢复授权）；`revocation_backdated_denied` 与 `audit_missing_detected_stop_guard` 两步区分首跑阻断证据与复跑幂等确认，不再自适配报绿 |
| m-01 §5.2 约束补齐 | proposal_registration 唯一 (env, exact_proposal_key)；queue_version_event_ledger 有效审核部分唯一索引；spre 终态部分唯一索引；group_reconciliation_event_ledger 机械序唯一约束＋round_step_seq 耦合 CHECK；rw_observation_manifest_ledger 唯一 (env, authorization_ref)；active_pool_segment_projection 唯一 (env, qualification_key) |
| m-02 局部失准 | S3-REG-09 前提更正（见上）；env_18 残留句改为「引擎读门归切片 4（不在合并交付乙）」；夹具枚举改回封闭集（catchup_plan_ledger.case_domain = HISTORICAL_CASE、post_commit_readback_record.readback_kind = SNAPSHOT_READBACK）；`_prop_row` 按 source_kind 传入合法 source-shape（SYSTEM→pinned v1＋M08、MANUAL/OP_OPINION→双 NULL），负例单变量化 |
| m-03 登记导语 | 本文件标题与导语已同步为全片覆盖（见文件头） |

- **S3-REG-26（PERM-38b 层形诚实登记）**：§13.12.2 的 PERM-38b 目标是 `FailedAttemptAuditLedger` 受控接口（执行者伪报他人尝试失败），属服务层、本体归切片 4。此前探针以 `command_attempt_result_event_ledger` 的 BLOCKED 行充当该步证据（与 perm_22a 实质重复），现撤销该替代行，探针步 `perm_38b` 只断言替代行不存在并明示层形边界，不再计作 PERM-38b 证据。
- **S3-REG-27（faa 两列按 §8.2 可空性对齐）**：§8.2 定 `request_ref` 不可空、`environment_binding` 未确认环境时可空；原 DDL 恰相反（request_ref 可空、environment_binding_digest NOT NULL）。修复轮对齐为 request_ref NOT NULL、environment_binding_digest 可空；全部既有夹具行均填真实 request_ref（原三处 None 已改具体值）。影响面：spre/faa 策略中以 environment_binding_digest 等值绑定的分支对 env 为 NULL 的行 fail-closed（不放行），与 §8.2「未确认环境不信任载荷自报」一致。

## 机器计数块

<!-- MACHINE-COUNTS-BEGIN
head: ff9d83d354a9cdd87a00b161c08261951909bdf3
generated_at: 2026-12-22T13:04:17Z
pytest_collected: 1085
probe_steps: 149
probe_registrations: 18
cmd_tests_passed: 1
cmd_tests_skipped: 0
cmd_tests_failed: 0
MACHINE-COUNTS-END -->

- 现行口径：现行计数（HEAD、生成时点、pytest 全仓收集数、探针步数、登记链行数、生成器门控亲跑的切片 3 真库集成测试 passed/skipped/failed）一律以上方 MACHINE-COUNTS 机器块为准——该块由落仓脚本 `runtime/cmd_slice3_doc_counts.py` 真跑生成，`tests/unit/test_cmd_slice3_doc_counts.py` 对块中 head（绑当前 HEAD）、探针两数（对集成测试常量）与收集数（`--collect-only` 复算）逐项断言，漂移即红；正文不再手写现行数字。
