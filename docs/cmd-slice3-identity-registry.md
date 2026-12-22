# CMD 切片 3 登记文档（批次 1：隔离身份信任根；批次 2：核验函数 (C)–(F) 与身份/提案域 RLS）

真源：冻结设计 v0.1.8《AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1.md》（主干提交 `5ef924b0`，SHA-256 `fb0f44044152594a1061dea15452a81f6b70110bcc371737da2b4e09d70b3e0d`）与冻结合同 v0.1《AP-PHASE1A-CMD-CONTRACT-v0.1.md》（主干提交 `906332aa`，SHA-256 `9292d75c61fdd6cbd7ae9cb8cb6d87d6a7ee9ff73cf6a7e42bb33ed2e968a005`）。引用前已实测哈希比对，两文件均与冻结登记一致。

本文件只登记批次 1–2 的落点、自选口径与机器计数；正式判定恒 `NOT_RUN`，活体证据与正式验收分开。UB-09、UB-18、UB-15 入口恒 `BLOCKED` 不变；记录头本体延期硬门不变。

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
- **S3-REG-09（无 §7.4.1 键集对象的夹具摘要自选值）**：`ManualProposalLedger`、`QueueVersionRegistration`、`QueueVersionEventLedger` 三对象在 §7.4.1 无登记键集，其夹具摘要（`payload_digest`、`proposal_digest`、`event_digest`）与 `snapshot_production_attempt_ledger.production_digest` 取固定标签字符串的 sha256（`_fixture_digest`）；草稿摘要走有键集的 `CMD-COMMAND-DIGEST-v1`、`typed_payload` 在规范编码下取空元组（规范编码禁 dict/list，只收元组与带 `_canonical_keys` 的闭合对象）。夹具时间戳取确定性递增时钟（固定纪元 + 每调用 +1 秒）：登记摘要内嵌时间戳，重跑须复算同值，此为探针幂等的机械前提，非设计字面值。
- **S3-REG-10（care 表物理列补齐）**：`command_attempt_result_event_ledger` 的 §4.4.2 物理形须含 `environment_binding_digest` 列——函数 (E) 与 `care_insert_policy` 均引用该列（SQL 语言函数创建期即校验列存在）；切片 1/2 的隔离 schema 存储表无此列，本批 DDL 按 §4.4.2 函数/策略引用补列，夹具插入同步补值。
- **S3-REG-11（ExactProposalKey 规范编码补登）**：`core/contracts/cmd.py` 的 `ExactProposalKey`（§10.2）原本未带 `_canonical_keys` / `as_fields`，`canonical_encode` 对其抛 `CmdContractError`，`digest_of("ProposalRegistration", ...)` 根本无法编码。本批按同文件 `ObjectKey` 的既有模式为其补登两成员（键序＝其三字段声明序：`producer_module_or_source`、`proposal_id`、`pinned_version_ref`），编码形为闭合 O-tag 对象。此为合同层补登、非语义变更，请 Mira/设计侧裁认。
- **接线注记（非自选口径，备查）**：qve 诊断列沿切片 1 物理名 `held_diagnostics`（设计 §10.6 名为 `diagnostics`）；组批准行 `oa-iso-grp-0001` 的 `command_id` 取组 id 以避 `owner_approval_ledger` 的 `UNIQUE(env, command_id)` 与成员批准行冲突；`proposal_registration` 的 exact-key 形状 CHECK 出处为切片 1 已审计 DDL 与 §10.5 字段表；`uq_qve_command_blocked_terminal` 以 `IF NOT EXISTS` 幂等适配；设计 §4.4.2 内唯一索引经全文核对只有 `uq_qve_command_blocked_terminal` 一条，先前以为存在的两条 `proposal_registration` 唯一索引在设计原文中不存在，未自造。

## 批次 2 修复轮（2026-12-22，Mira 预审评论 7938994408 定点打回一项）

- **打回项**：DB26b 活体负例证据无效。探针伪填插入的 `exact_proposal_key` 字面量在 `MANUAL_PROPOSER` 后多一个引号（求值形为 `""`），插入在 JSON 解析期即以 `InvalidTextRepresentation`（SQLSTATE 22P02）失败、未到达 RLS 策略判定；`_expect_error` 接受任意异常，该步在未真正验证伪填被 RLS 拒绝时报绿，批次 2 回执「伪填被拒」与亲跑明细不符。认下属实。
- **修复一（字面量）**：去掉多余引号；修复后字面量求值经 `json.loads` 验证合法，键集三字段与 §10.2 `ExactProposalKey` 一致（`producer_module_or_source`、`proposal_id`、`pinned_version_ref`）。
- **修复二（断言收紧）**：`_expect_error` 废止，代以 `_expect_sqlstate(fn, label, sqlstate)`——异常 SQLSTATE 与所验机制不符即抛 `AssertionError`、整轮探针红，不再有任意异常充数。
- **负例自查清单（16 处调用点，修复前先在 scratch 库逐项实测真实异常类型、再逐项钉码）**：钉 42501（`InsufficientPrivilege`，表权/RLS/函数 EXECUTE/SET ROLE 拒绝）共 15 处——executor insert、registrar update、registrar delete、set role（批次 1 步）、backdated revocation（RLS）、db26b forge（RLS）、db26b set role、function (D) grant（EXECUTE 权）、second CBT（RLS）、forged R2 event（RLS）、foreign withdrawal（RLS）、care executor BLOCKED（RLS）、care cross-attempt（RLS）、spa RWOP DERIVATION（RLS）、auditor draft read（表权）；钉 23505（`UniqueViolation`）1 处——duplicate revocation（`identity_revocation_event_identity_registration_ref_key`）。JSON 解析类错误（22P02）自此不得出现在任何机制验证负例中。
- **修复后活体**：全新 scratch 库（`alphapilot_cmd_iso_b2fix2`）首跑与交付库双跑均 32/32 全绿；DB26b 伪填实测 `InsufficientPrivilege`（42501，`new row violates row-level security policy for table "proposal_registration"`），提案登记行 5/5 不变（零落盘）；生产代码零改动（本轮仅探针文件、登记文档与机器计数块）。

## 机器计数块

<!-- MACHINE-COUNTS-BEGIN
head: 0d1849b150ea550e1622d847573a56bd286ab8f8
generated_at: 2026-12-22T06:10:29Z
pytest_collected: 1084
probe_steps: 32
probe_registrations: 18
cmd_tests_passed: 1
cmd_tests_skipped: 0
cmd_tests_failed: 0
MACHINE-COUNTS-END -->

- 现行口径：现行计数（HEAD、生成时点、pytest 全仓收集数、探针步数、登记链行数、生成器门控亲跑的切片 3 真库集成测试 passed/skipped/failed）一律以上方 MACHINE-COUNTS 机器块为准——该块由落仓脚本 `runtime/cmd_slice3_doc_counts.py` 真跑生成，`tests/unit/test_cmd_slice3_doc_counts.py` 对块中 head（绑当前 HEAD）、探针两数（对集成测试常量）与收集数（`--collect-only` 复算）逐项断言，漂移即红；正文不再手写现行数字。
