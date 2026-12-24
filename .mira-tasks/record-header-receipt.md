# CMD 记录头硬门施工回执（Antigravity / Orca）

- **任务卡**：`/tmp/record-header-task-2026-12-24.md`（Tony 2026-12-24 22:03 北京时间批准；Mira 预审，Julia 独立审计；施工方不自审、不发 GitHub 评论、不推送、不合并、不冻结、不删分支）
- **分支与工作区**：`tonychang925-dev/record-header-body`（独立 worktree `/Users/admin/orca/workspaces/alphapilot/record-header-body`，`main` 工作区零改动）
- **基线主干**：`938961d45c8fe572fb8ccd5c1bfd83eb35a5c422`（`main` PR #21 已合并基线）
- **主体代码提交**：`0247362f3a7911d9404232d7161164ada5dc508e`（`feat(cmd): implement 14-field UnifiedFormalRecordHeader hard gate and G10 validation`）
- **后续机算提交链说明**：本回执提交之后，同分支紧接两笔仅改登记簿机算块的自动生成提交——`runtime/cmd_slice3_doc_counts.py --write`（更新 `docs/cmd-slice3-identity-registry.md`，绑定至本回执提交）与 `runtime/cmd_slice2_doc_counts.py`（更新 `docs/cmd-slice2-section13-3-registry.md`，绑定至切片 3 机算提交），以满足 `test_cmd_slice3_doc_counts.py` 与 `test_cmd_slice2_doc_counts.py` 的 HEAD 绑定断言，确保最终分支 HEAD 全量测试 `0 failed`。
- **必读原件亲核 SHA-256（开工前逐字核验与冻结登记一致）**：
  - 冻结详细设计 v0.1.8：`alpha-pilot-knowledge/03-Design/AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1.md` — `fb0f44044152594a1061dea15452a81f6b70110bcc371737da2b4e09d70b3e0d`
  - 冻结 Contract v0.1：`alpha-pilot-knowledge/04-Contracts/AP-PHASE1A-CMD-CONTRACT-v0.1.md` — `9292d75c61fdd6cbd7ae9cb8cb6d87d6a7ee9ff73cf6a7e42bb33ed2e968a005`

---

## 一、Diff 范围（相对基线 `938961d45c8f`，仅记录头本体）

主体提交 `0247362` 共改动 **16 个文件（+3,580 / -568 行）**：

| 文件 | 变更性质 | 变更摘要 |
| --- | --- | --- |
| `core/contracts/cmd.py` | 修改（+887/-） | 14 字段封闭键集 `UnifiedFormalRecordHeader`（双分形）、§2.1.1 8 值 `record_source` 与 16 值禁用集、`validate_record_source`、`assert_payload_forbids_record_header`、`FORMAL_OBJECT_BODY_KEYS`、`extract_record_header`/`strip_record_header`、§2.11.1 `TypedFormalObject` |
| `engines/cmd_engine/ledger_service.py` | 修改（+21/-） | 草稿注册入口阻断命令载荷自填记录头字段；派生上下文剥离 14 字段记录头后再送草稿期 `derive_expected_effect_specs` |
| `engines/cmd_engine/write_set.py` | 修改（+581/-） | 六正式域九类记录/事件于初始化与命令写口按 provenance 生成真实 14 字段记录头；淘汰 `record_applied`/`change_applied_at` 代理戳，改直读记录头字段（含真实 `is_cmd_effective` / UB-12 第 ⑤ 项与 UB-13 基线判别）；写口 `_validate_snapshot_coverage` 强制封闭键集、记录头与时间链 |
| `source_adapters/market/cmd_ac06_readback_postgres.py` | 修改（+290/-） | G10 读门补全 `validate_g10_snapshot_records`（封闭键集、14 字段双分形记录头、`record_source` 白名单/16 值禁用集、exact bool、时间链含 T-1 UTC+8 日 `< trade_date` 与基线 `valid_from <= local_date_utc8(ledger_as_of)`），违约返回 `ST5` |
| `runtime/cmd_slice4_seg4_prep.py` | 修改（+28/-） | `run_a11_sample_integrity_checks` 同步校验 14 字段记录头 / 8 值白名单 / 16 值禁用集 / `TypedFormalObject` 已落地；正式 `A11` 维持 `NOT_RUN` |
| `runtime/cmd_slice4_probe.py` | 修改（+722/-） | 全部 AC-06 截面夹具升级为真实 §2.5–§2.10 闭集业务字段 + 14 字段 `UnifiedFormalRecordHeader`；新增 6 步记录头 5434 活体探针（43 → 49 步）；默认交付库切至独立库 `alphapilot_cmd_iso_record_header`（`RH-REG-03`） |
| `docs/cmd-slice4-acceptance-registry.md` | 修改（+15） | 登记记录头硬门落点与 `RH-REG-01`..`RH-REG-03` 待裁口径 |
| `tests/unit/test_cmd_record_header.py` | 新增（+970） | 18 条单元测试 / 270 个子测试覆盖任务卡全部 6 项要求（零测试替身） |
| `tests/unit/test_cmd_slice2_{s201,r14..r20}.py` | 修改（8 文件） | 既有切片 2 单元测试夹具从无头字典 / 退休代理戳 `record_applied` 升级为真实 14 字段 `UnifiedFormalRecordHeader` |

另在本回执之后由既有生成器自动更新两份机器计数登记文档：`docs/cmd-slice3-identity-registry.md` 与 `docs/cmd-slice2-section13-3-registry.md`（不涉及任何生产逻辑改动）。冻结 M09/M10/M11/M12/M14 合同文件零改动。

---

## 二、逐项设计出处对照（任务卡 6 项）

| 任务项 | 冻结设计 / 合同出处 | 落点实现 | 验证覆盖 |
| --- | --- | --- | --- |
| **1. 14 字段封闭键集 `UnifiedFormalRecordHeader` & 禁载荷自填** | 设计 §2.1（L440–L475）、§1.4.2 | `core/contracts/cmd.py`：`RECORD_HEADER_FIELDS`（14 键精确闭集）、`RECORD_PROVENANCE_KINDS = {"CMD", "INITIALIZATION_BASELINE"}`、`UnifiedFormalRecordHeader`（CMD 分形：`origin_*` + `last_change_*` + `cmd_applied_at == last_change_cmd_applied_at` 全非空 aware 且 `origin <= last_change`、baseline 三键恒 `None`、`is_cmd_effective is True`、`is_confirmed is True`；基线分形：7 个 CMD 键恒 `None`、baseline 三键非空且 64 hex 摘要、`is_cmd_effective is None`、`is_confirmed is True`）；`assert_payload_forbids_record_header` 接入 `_payload_mapping` 与 `CmdChainService.register_draft` | `test_cmd_record_header.py::UnifiedFormalRecordHeaderContractTest`（6 测试含全 14 键 + `record_header` 递归自填拒识）；探针步 `rh_cmd_fractal_positive`、`rh_baseline_fractal_positive`、`rh_cross_fractal_violations_rejected`、`rh_payload_self_fill_and_typed_formal_object_guards` |
| **2. `record_source` 8 值唯一绑定 + 16 值禁用集** | 设计 §2.1.1（L477–L515） | `core/contracts/cmd.py`：`FORMAL_RECORD_SOURCES`（8 值：`CMD_IDENTITY`, `CMD_SCOPE`, `CMD_ROLE`, `CMD_ROLE_CHANGE`, `CMD_POOL`, `CMD_FADE_CONFIRMATION`, `CMD_LIVE_EXIT`, `CMD_FORMAL_ANNOTATION`）、`RECORD_SOURCE_BY_OBJECT_KIND`、`ALLOWED_RECORD_SOURCES_BY_DOMAIN`、`M12_FORBIDDEN_RECORD_SOURCES`（11 值含 `TMP_MEMORY`）、`M10_ADDITIONAL_FORBIDDEN_RECORD_SOURCES`（5 值：`CSV`, `LEGACY_REPORT`, `NOMINATED`, `M4E_SCORE`, `JIUYAN_RAW35`）、`FORBIDDEN_CMD_RECORD_SOURCES`（16 值）、`validate_record_source`（无别名、无自动转换） | `test_cmd_record_header.py::RecordSourceClosedSetTest`（全 9 对象类×8 值错绑、全 16 禁用值、大小写/空格别名全拒）；探针步 `rh_record_source_cross_bind_and_forbidden_rejected`（写侧 + 真库 G10 `ST5`） |
| **3. 六正式记录域本体携带记录头 & 淘汰代理戳** | 设计 §2.5–§2.10（`RegistryRecord`, `ScopeRecord`, `FormalRoleTenure`, `RoleChangeEvent`, `FormalPoolQualificationRecord`, `FormalPoolExitEvent`, `FormalFadeConfirmationEvent`, `LiveExitEvent`, `FormalMainlineAnnotation`）、§2.4、UB-12 第 ⑤ 项 | `engines/cmd_engine/write_set.py`：`_attach_cmd_record_header` / `_attach_baseline_record_header` 于命令与初始化写口为全部 9 类记录/事件生成 14 字段记录头；`_reduce` 彻底移除 `record_applied` 与 `change_applied_at` 代理映射；新增 `_extract_header_stamps` 直读记录头 `record_provenance_kind`/`is_cmd_effective`/`origin_cmd_applied_at`/`last_change_cmd_applied_at`/`cmd_applied_at`；`_validate_snapshot_coverage` 强制闭集 + 14 字段记录头校验 | `test_cmd_record_header.py::WritePortAndUb13HeaderTest`；既有 `test_cmd_slice2_{s201,r14..r20}.py` + `test_cmd_slice2_db.py` + `test_cmd_slice2_r20_db.py` + `test_cmd_slice2_r21_db.py` 全真库通过 |
| **4. G10 读门封闭键集 / 记录头 / `record_source` / 时间链校验（ST5）** | 设计 §9.11 G10（L5662–L5710）、合同 §6.1 G10 | `source_adapters/market/cmd_ac06_readback_postgres.py`：`validate_g10_snapshot_records` 接入 `read_formal_snapshot_g01_g14`，核验每条 `records`/`historical_records`/`same_day_role_changes` 的 `record_kind` 判别、闭集业务键 + 14 字段记录头、§2.1.1 白名单与 16 值禁用集、exact `bool`、时间等式链 `origin <= last_change == cmd_applied_at <= ledger_as_of <= cutoff_at <= req.cutoff_at`（aware）、T-1 域 UTC+8 本地日 `< trade_date`、基线 `valid_from <= local_date_utc8(ledger_as_of)`，违约一律返回 `BLOCKED / ST5`、`envelope=None` 并落 `AuditAccessRecord(DENIED)` | `test_cmd_record_header.py::G10ReadGateRecordHeaderValidationTest`（全 7 域 CMD+基线正例 & S01r–S19 全部负例）；探针步 `rh_g10_read_gate_st5_temporal_and_keys` + 全 13 步 AC-06 真读回 |
| **5. `TypedFormalObject` 对齐 §2.11.1** | 设计 §2.11.1（L1005–L1085） | `core/contracts/cmd.py::TypedFormalObject`：`DRAFT_FORM` 强制 `record_header is None`；`EFFECTIVE_FORM` 强制非空 `UnifiedFormalRecordHeader`、精确 `record_source`（含 `INTERMEDIATE_STATE_REGISTRATION` 按 `state_kind` 映射）及非空主标识符；`typed_body` 强制纯业务闭集禁混入记录头键；提供 `to_effective_record` / `from_effective_record` 与确定性 `canonical_encode` | `test_cmd_record_header.py::TypedFormalObjectLifecycleTest`（全 9 类 `EFFECTIVE_FORM` CMD/基线往返、3 类中间态 `state_kind` 绑定、`DRAFT_FORM` / `EFFECTIVE_FORM` 负例）；探针步 `rh_payload_self_fill_and_typed_formal_object_guards` |
| **6. UB-13 基线消费传播核验与诚实登记** | 设计 §2.1 取时落点 2（L466–L475）、附录 B UB-13 | `engines/cmd_engine/write_set.py`：`PRIOR_ROLE_T_MINUS_1` / `SAME_DAY_ROLE_AS_OF_T` 的 UB-13 `BASELINE_CMD_TIME_UNAVAILABLE` 路径已切至直读记录头 `record_provenance_kind == "INITIALIZATION_BASELINE"`（`is_cmd_effective is None`）且零回归；冻结 M10/M11 消费 DTO 未覆盖部分见下方「七、诚实未覆盖项」 | `test_cmd_record_header.py::WritePortAndUb13HeaderTest`；`test_cmd_slice2_r14..r20.py` 与 `test_cmd_slice2_db.py` 全绿不回归 |

---

## 三、亲跑真实数字与基线差额说明

### 1. 活体探针（5434 隔离集群，分进程双跑全绿）

- **交付库与运行域**：`alphapilot_cmd_iso_record_header` / `cmd-record-header-delivery-20261224`（`RH-REG-03`，既有 `alphapilot_cmd_iso_slice4` 及历史临时库零触碰）
- **实测命令**：`python3 runtime/cmd_slice4_probe.py && python3 runtime/cmd_slice4_probe.py`（两个独立 Python 进程）
- **结果**：
  - 进程 1：**49 / 49 PASS**，`registrations=18`，`public` 6 项全 `0`
  - 进程 2：**49 / 49 PASS**，`registrations=18`，`public` 6 项全 `0`
- **较基线 43 步差额说明（`+6` 步）**：既有 43 步全部保留通过（段一 14 步 + 段二 11 步 + 段三 AC-06 13 步 + 段四准备 5 步，其中步骤 42 `seg4_a11_samples_m09_asymmetry_and_hard_gate` 同步核验硬门 1 已落地且正式 `A11 = NOT_RUN`），新增 6 步记录头硬门活体探针：
  1. `rh_cmd_fractal_positive`（CMD 分形真库写读 → `COMPLETE / ST1` + `AuditAccessRecord(ALLOWED)`）
  2. `rh_baseline_fractal_positive`（`INITIALIZATION_BASELINE` 分形真库写读 → `COMPLETE / ST1` + `AuditAccessRecord(ALLOWED)`）
  3. `rh_cross_fractal_violations_rejected`（4/4 写侧交叉违约拒识 + 真库混合坏行 → G10 `ST5` + `DENIED`）
  4. `rh_record_source_cross_bind_and_forbidden_rejected`（4/4 写侧 + 3/3 真库错绑/M12 `TMP_MEMORY`/M10 `JIUYAN_RAW35` → G10 `ST5` + `DENIED`）
  5. `rh_payload_self_fill_and_typed_formal_object_guards`（5/5 载荷自填记录头拒识 + `TypedFormalObject` `DRAFT_FORM`/`EFFECTIVE_FORM` 守卫）
  6. `rh_g10_read_gate_st5_temporal_and_keys`（4/4 真库坏行：S01r 缺 origin 键、S03r `cmd_applied_at` 不等、S05r T-1 同日泄漏、S07r 非 exact bool → 全部 `ST5` + `envelope=None` + `DENIED`）

### 2. 全量 Pytest（不带门与带门，较基线差额逐项说明）

| 口径 | 基线 `938961d` | 本次实测（机算提交后最终 HEAD 实跑核实） | 差额说明 |
| --- | --- | --- | --- |
| `pytest --collect-only -q tests/` | `1085` | **`1103`** | **`+18`**（新增 `tests/unit/test_cmd_record_header.py` 18 条测试 / 270 子测试） |
| 不带门 `pytest tests/ -q` | `956 passed, 129 skipped`（基线 `938961d` 合并提交导致 1 项 doc_counts 头校验红） | **`974 passed, 129 skipped, 0 failed`**（837 subtests） | **`+18 passed, 0 failed`**（`974 + 129 == 1103`） |
| 带门 `ALPHAPILOT_CMD_SLICE2_PROBE=1 ALPHAPILOT_CMD_SLICE3_PROBE=1 ALPHAPILOT_CMD_SLICE4_PROBE=1 pytest tests/ -q` | 切片 2/3/4 全部 12 项活体集成测试通过 | **`986 passed, 117 skipped, 0 failed`**（837 subtests） | 切片 2（`test_cmd_slice2_db` + `r20_db` + `r21_db`）、切片 3（`test_cmd_slice3_identity_db`）、切片 4（`test_cmd_slice4_db` 49 步新库）全部真库通过（`986 + 117 == 1103`） |
| 附注：`ALPHAPILOT_CMD_SLICE1_PROBE=1` 存量项 | 既有 `docs/cmd-slice2-section13-3-registry.md` L209 已登记 | 仅存量 `test_cmd_slice1_db.py::test_slice1_probe`（`establish-approval-root-grid-gate` 断言文案）保持原存量状态 | 非本次引入，见切片 2 登记 L209 原记录；未擅改切片 1 探针 |

---

## 四、Public 六项终核全零实证

执行 `source_adapters.market.cmd_identity_postgres.public_counts()`（5434 `alphapilot_m12.public`）：

```json
{
  "m12_assets": 0,
  "m12_audit_records": 0,
  "m12_formal_history_snapshots": 0,
  "identity_tables_in_public": 0,
  "extra_tables_in_public": 0,
  "cmd_schemas_in_formal": 0
}
```

全部 6 项严格为 **`0`**；正式库零 DDL、零写入、零首单、零发布；既有临时库（含 `alphapilot_cmd_iso_slice4`、`alphapilot_cmd_iso_slice3`）零删除、零修改。

---

## 五、零替身静态扫描实证

对本次全部新增与修改行（`git diff` 新增行 + `tests/unit/test_cmd_record_header.py` 全文，共 **3,565 行**）扫描正则 `\b(MagicMock|AsyncMock|unittest\.mock|monkeypatch|pytest_mock|stub|fake|mock|fallback)\b|兜底`（忽略大小写）：

- **命中数：`0`（`DIFF_AND_NEW_LINES: 3565 DOUBLE_HITS: 0`）**
- 生产目录（`core/`、`engines/`、`source_adapters/`、`apps/`）A04 文件 fallback 扫描同样为 `79 files scanned, 0 hits`。

---

## 六、待裁登记（`RH-REG-*`，同步落盘于 `docs/cmd-slice4-acceptance-registry.md`）

1. **`RH-REG-01`（CMD 首次变更 `INITIALIZATION_BASELINE` 记录的分形迁移）**：冻结设计 §2.1 仅定义 `CMD` 与 `INITIALIZATION_BASELINE` 两互斥分形（无混合态）。当正常命令（如 `EXIT_LIVE` 退出基线 Live 主线或 `REPLACE_ROLE` 结束基线龙头）在 `DomainEventLedger` 首次落盘该对象变更事件时，原基线行在不可变 `initialization_baseline` 表保持原样，新事件按 `CMD` 分形生成 14 字段记录头（`origin_*` 与 `last_change_*` 均绑本次首次变更命令，baseline 三键置 `None`，`is_cmd_effective=True`）。待 Mira / Julia 裁认。
2. **`RH-REG-02`（批 7 `R2-03` `ScopeRecord.valid_from == trade_date`、批 8 单初始化水位与 G10 基线 `valid_from <= local_date_utc8(ledger_as_of)` 的交互）**：既有批 7/批 8 单水位初始化回归以同一 `ledger_as_of`（UTC+8 本地日 `< trade_date`）共享于七域而 `ScopeRecord.valid_from == trade_date`。为不破坏既有切片 2 回归，写口 `_validate_snapshot_coverage` 暂不对基线行强拦 `valid_from > local_date_utc8(ledger_as_of)`，而 M12 正式读门 G10（`validate_g10_snapshot_records`）严格执行 §9.11 G10 原文 `valid_from <= local_date_utc8(ledger_as_of)`。待 Mira / Julia 裁认统一初始化双水位或 `R2-03` 协同口径。
3. **`RH-REG-03`（记录头硬门专用隔离交付库）**：`runtime/cmd_slice4_probe.py` 默认交付库切至新建独立库 `alphapilot_cmd_iso_record_header`（运行域 `cmd-record-header-delivery-20261224`），确保既有 `alphapilot_cmd_iso_slice4` 及历史临时库零删除、零修改。待 Mira / Julia 确认。

---

## 七、诚实未覆盖项与红线声明

1. **UB-13 在 M10 / M11 消费适配器 DTO 层的完整 `PARTIAL` + `coverage_items` 传播（未扩范围）**：
   - `engines/cmd_engine/write_set.py` 中既有 UB-13 路径（`PRIOR_ROLE_T_MINUS_1` / `SAME_DAY_ROLE_AS_OF_T` 的 `BASELINE_CMD_TIME_UNAVAILABLE` 识别）已切至直读 14 字段记录头且不回归。
   - 冻结设计 §2.1 取时落点 2 中涉及 M10 / M11 消费侧 3 域 / 5 DTO 的基线无 CMD 生效时间降级传播依赖尚未合入冻结 `core/contracts/m10.py` / `m11.py` / `m12.py` 的工程提案（`IF-02` / `IF-03` / `IF-04` / `IF-06` / `IF-09`）。按任务卡红线，本次未改动冻结 M10/M11/M12 合同、未自造假适配器，如实登记待后续 IF 合同合入专题承接。
2. **形式化/验收红线保持不变**：
   - 正式判定 **`A04` / `A11` / `A12` / `A13` / `FINAL` 全部维持 `NOT_RUN`**（记录头硬门代码落地不冒充正式验收，不解锁正式首单；须待 Mira 预审、Julia 独立审计及后续全部正式门禁闭环）。
   - **`UB-09` / `UB-18` / `UB-15` 入口维持 `BLOCKED`**。
   - 本地提交仅在 `tonychang925-dev/record-header-body` 分支完成：**未推送、未发 GitHub 评论、未合并、未冻结、未删分支、未触碰 `main` 工作区**。
