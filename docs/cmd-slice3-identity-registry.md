# CMD 切片 3 登记文档（批次 1：隔离身份信任根）

真源：冻结设计 v0.1.8《AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1.md》（主干提交 `5ef924b0`，SHA-256 `fb0f44044152594a1061dea15452a81f6b70110bcc371737da2b4e09d70b3e0d`）与冻结合同 v0.1《AP-PHASE1A-CMD-CONTRACT-v0.1.md》（主干提交 `906332aa`，SHA-256 `9292d75c61fdd6cbd7ae9cb8cb6d87d6a7ee9ff73cf6a7e42bb33ed2e968a005`）。引用前已实测哈希比对，两文件均与冻结登记一致。

本文件只登记批次 1 的落点、自选口径与机器计数；正式判定恒 `NOT_RUN`，活体证据与正式验收分开。UB-09、UB-18、UB-15 入口恒 `BLOCKED` 不变；记录头本体延期硬门不变。

## 批次 1 落点

| 项 | 落点 |
|---|---|
| 存储实现 | `source_adapters/market/cmd_identity_postgres.py` |
| 活体探针 | `runtime/cmd_slice3_probe.py`（16 步） |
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
- 表级授权矩阵（身份两表 `GRANT SELECT, INSERT`、属主需读表 SELECT 归 `cmd_rls_func_owner`）：§4.4.2 六（行 3377–3383 附近）。
- 摘要纳入键集：§7.4.1（行 4933–5052）——`TrustedIdentityRegistration` 9 项、`IdentityRevocationEvent` 6 项、`EnvironmentBinding` 4 项。
- `EnvironmentBinding` 派生：§9.2.1（行 5434–5460）；隔离验收形（独立临时库或隔离 schema）：§9.2.3–§9.2.4。

## 自选口径登记（设计未给字面值、按冻结规则机械落地的选择，逐项待 Mira 预审裁认）

- **S3-REG-01（计数口径）**：设计散文多处称 `principal_kind` 为「17 类」，但 §4.3 枚举封闭集、§4.4.2 组角色名单与 §4.6 隔离链名单逐项枚举均为 **18** 个值（含 `OP_OPINION` 与 `TEMP_ASSET_ASSEMBLER`）。本批按枚举清单落地 18 类主体、18 个组角色；散文计数与枚举不一致已在回执中登记，请设计侧裁认是否修订散文。
- **S3-REG-02（IRE 插入策略模板代入缺口）**：策略闭环矩阵将 `IdentityRevocationEvent` 的 INSERT 策略标为 `TPL-INS-SINGLE`，但该模板须绑定行为人 verified identity ref 列，而 §4.2 的撤销 DTO 无此列（`identity_registration_ref` 指向被撤销登记而非行为人）。本批按失败关闭落地：`verify_current_principal_role(env, ['CMD_IDENTITY_REGISTRAR'])` ＋ 行为人同主体同类核对（`revoked_by_principal_id` 须等于会话主体自身登记行的 `principal_id`）＋ `revoked_at >= 被撤销登记.verified_at`（§4.2 明文规则）。比模板字面更严、不放宽；请 Mira/设计侧裁认模板在此表的正式代入口径。
- **S3-REG-03（隔离物理形）**：§9.2.4 允许隔离验收形落「独立临时库或隔离 schema」；本批选独立隔离库（5434 上 `alphapilot_cmd_iso_slice3`），库内 schema 名按 §4.4.2 原名 `cmd_core` / `cmd_sec`。`alphapilot_m12` 零写入，public 三项计数每步复核为 0。
- **S3-REG-04（主体命名）**：登录角色按设计形 `u_cmd_<env>_<principal_id>`，隔离链 env 标签取 `iso`；`principal_id` 取 `<kind 小写下划线形>_01`（如 `cmd_identity_registrar_01`）。设计未给隔离链字面 `principal_id`，此为本链自选命名，后续批次沿用。
- **S3-REG-05（正式历史读域配给）**：`allowed_formal_history_domains` 按 §4.3 逐行读域 fail-closed 落地：仅 `CMD_AUDIT_READER` 登记全六域（其行注「全部正式历史（经 G14）」），其余 17 类登记空元组。
- **S3-REG-06（函数批次前置）**：身份两表的策略与批次 1 活体证据（撤销后拒识）机械依赖核验函数 (A)/(B)，本批先行按 §4.4.2 原文落地 (A)/(B) 两函数；(C)–(F) 四函数仍归批次 2，不在本批范围。
- **S3-REG-07（引用值字面形）**：`credential_binding_ref = cred:iso:<principal_id>`、`identity_provider_ref = idp:alphapilot-cmd-iso`、登记号 `tir-iso-<principal_id 连字符形>`、撤销号 `ire-iso-<principal_id 连字符形>` 为隔离链数据值自选形，非设计字面值，登记备查。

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
