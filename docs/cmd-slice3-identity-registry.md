# CMD 切片 3 登记文档（批次 1：隔离身份信任根）

真源：冻结设计 v0.1.8《AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1.md》（主干提交 `5ef924b0`，SHA-256 `fb0f44044152594a1061dea15452a81f6b70110bcc371737da2b4e09d70b3e0d`）与冻结合同 v0.1《AP-PHASE1A-CMD-CONTRACT-v0.1.md》（主干提交 `906332aa`，SHA-256 `9292d75c61fdd6cbd7ae9cb8cb6d87d6a7ee9ff73cf6a7e42bb33ed2e968a005`）。引用前已实测哈希比对，两文件均与冻结登记一致。

本文件只登记批次 1 的落点、自选口径与机器计数；正式判定恒 `NOT_RUN`，活体证据与正式验收分开。UB-09、UB-18、UB-15 入口恒 `BLOCKED` 不变；记录头本体延期硬门不变。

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

## 机器计数块

<!-- MACHINE-COUNTS-BEGIN
head: f53d15fa0240485d90079141685cbf4558f1d321
generated_at: 2026-12-22T03:37:47Z
pytest_collected: 1084
probe_steps: 16
probe_registrations: 19
cmd_tests_passed: 1
cmd_tests_skipped: 0
cmd_tests_failed: 0
MACHINE-COUNTS-END -->

- 现行口径：现行计数（HEAD、生成时点、pytest 全仓收集数、探针步数、登记链行数、生成器门控亲跑的切片 3 真库集成测试 passed/skipped/failed）一律以上方 MACHINE-COUNTS 机器块为准——该块由落仓脚本 `runtime/cmd_slice3_doc_counts.py` 真跑生成，`tests/unit/test_cmd_slice3_doc_counts.py` 对块中 head（绑当前 HEAD）、探针两数（对集成测试常量）与收集数（`--collect-only` 复算）逐项断言，漂移即红；正文不再手写现行数字。
