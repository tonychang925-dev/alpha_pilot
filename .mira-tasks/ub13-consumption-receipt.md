# UB-13 消费传播施工回执（Antigravity / Orca，线二）

- **任务卡**：`/tmp/ub13-task-2026-12-25.md`（Tony 2026-12-25 10:49 北京时间裁定三线并行，本卡为线二 UB-13 消费传播施工；Mira 安排与预审，Julia 独立审计；施工方不自审、不自宣 PASS、不推送、不发 GitHub 评论、不合并、不冻结、不删分支）
- **分支与工作区**：`tonychang925-dev/ub13-consumption`（独立 worktree `/Users/admin/orca/workspaces/alphapilot/ub13-consumption`，`main` 工作区及其他两线工作树/分支零触碰）
- **基线主干**：`40728ac653967f3faf034260cd92e9bdca0a2d85`（`main` PR #22 记录头硬门已合并基线）
- **主体代码提交**：`5d90f8d1ac54ee6a98a534d914f29e559c82aad8`（`feat(cmd): implement UB-13 three-domain consumption propagation and minimal IF carriers`）
- **后续机算提交链说明**：本回执提交之后，同分支紧接两笔仅改登记簿机算块的自动生成提交——`python3 -m runtime.cmd_slice3_doc_counts --write`（更新 `docs/cmd-slice3-identity-registry.md`，绑定至本回执提交）与 `python3 runtime/cmd_slice2_doc_counts.py`（更新 `docs/cmd-slice2-section13-3-registry.md`，绑定至切片 3 机算提交），以满足 `test_cmd_slice3_doc_counts.py` 与 `test_cmd_slice2_doc_counts.py` 的 HEAD 绑定断言，确保最终分支 HEAD 全量测试 `0 failed`。
- **必读原件亲核 SHA-256（开工前逐字核验与冻结登记一致）**：
  - 冻结详细设计 v0.1.8：`alpha-pilot-knowledge/03-Design/AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1.md`（7,918 行）— `fb0f44044152594a1061dea15452a81f6b70110bcc371737da2b4e09d70b3e0d`
  - 冻结 Contract v0.1：`alpha-pilot-knowledge/04-Contracts/AP-PHASE1A-CMD-CONTRACT-v0.1.md`（501 行）— `9292d75c61fdd6cbd7ae9cb8cb6d87d6a7ee9ff73cf6a7e42bb33ed2e968a005`

---

## 一、Diff 范围（相对基线 `40728ac65396`，主体代码提交 `5d90f8d`）

主体提交 `5d90f8d` 共改动 **13 个文件（+4,015 / -402 行）**：

| 文件 | 变更性质 | 变更摘要 |
| --- | --- | --- |
| `core/contracts/cmd.py` | 修改（+571/-0） | 新增封闭触发集 `CMD_TIME_REQUIRED_KINDS`（4 值）、`UB13_BASELINE_REASON_CODE = "BASELINE_CMD_TIME_UNAVAILABLE"`、`CoverageItem`（§2.2.1 7 字段封闭形状）、`detect_formal_object_kind`、`extract_record_object_key_parts`、`is_ub13_baseline_record`、`recompute_ub13_read_status`、`Ub13PropagationResult`、`apply_ub13_propagation`（§2.1 三域统一传播等式 (a)(b)(c)） |
| `engines/cmd_engine/write_set.py` | 修改（+18/-1） | 保持既有 `PRIOR_ROLE_T_MINUS_1` / `SAME_DAY_ROLE_AS_OF_T` 记录头 UB-13 判别不回归，并补齐 `_section_for_domain("SAME_DAY_ROLE_AS_OF_T")` 与 `_initialization_section` 一致的记录头 UB-13 改写（`BASELINE_CMD_TIME_UNAVAILABLE`） |
| `core/contracts/m12.py` | 修改（+9/-6） | **仅最小 IF-09 载体**：`FormalHistorySnapshotEnvelope` 允许 `read_status == PARTIAL`（强制 `is_verified_legal_empty is None` 与 `empty_kind is None`），新增 `coverage_items: tuple[Any, ...] = ()`；其余 17 既有字段与冻结语义零改动 |
| `core/contracts/m10.py` | 修改（+5/-3） | **仅最小 IF-02 载体**：`PinnedLiveSnapshotReadResult` 与 `PinnedPriorRoleSnapshotReadResult` 允许 `PARTIAL` 并新增 `coverage_items: tuple[Any, ...] = ()`；其余冻结语义零改动 |
| `core/contracts/m11.py` | 修改（+34/-10） | **仅最小 IF-03 / IF-04 / IF-06 载体**：四读结果（Live/Pool/Role/Fade）允许 `PARTIAL` 并新增 `coverage_items: tuple[Any, ...] = ()`；`MainlineRoleSnapshotEntry` 新增逐槽位 `leader_presence_state` / `zhongjun_presence_state`（IF-04，保留可选兼容位 `role_presence_state` 护冻结单测）；其余冻结语义零改动 |
| `engines/support_engine/m12_collaboration.py` | 修改（+22/-1） | 同步 IF-09 验证器：`project_snapshot` 支持 `ST_PARTIAL` 与 `coverage_items` 透传；`check_snapshot_envelope` 支持 `PARTIAL`（`is_verified_legal_empty=None`、`empty_kind=None`），`UNKNOWN` 恒要求 `records == ()` 守卫零放宽 |
| `engines/theme_engine/m10_role_research.py` | 修改（+45/-8） | 同步 IF-02 验证器：`_run_shared_admission` 与 `_validate_prior_role_snapshot_boundary` 支持 `PARTIAL`（含 `PARTIAL` 两槽混合态 `FORMAL_ANCHOR_PRESENT` + `IDENTITY_UNKNOWN`），非 `COMPLETE`/`PARTIAL` 守卫零放宽 |
| `engines/theme_engine/m11_strong_stock.py` | 修改（+95/-20） | 同步 IF-03 / IF-04 / IF-06 验证器：`_validate_live_snapshot`、`_validate_pool_snapshot`、`_validate_role_snapshot`（逐槽位 `leader_presence_state`/`zhongjun_presence_state` 基数校验）、`_validate_fade_snapshot`（`FADE_STATUS_UNKNOWN` 允许 `record_source=""` 且要求确认/退出标志与时间全 `None`）；非 `COMPLETE`/`PARTIAL` 时记录/条目恒 `()` 守卫零放宽；E1/E3 消费 `_entry_has_unknown_role` 适配逐槽位态 |
| `source_adapters/market/cmd_ac06_readback_postgres.py` | 修改（+974/-341） | `read_formal_snapshot_g01_g14` 落地 UB-13 读投影传播（重算 `read_status`/`records`/`coverage_items`/`diagnostics` 并透传至 IF-09 `FormalHistorySnapshotEnvelope`）；新增 6 个消费投影器（覆盖 5 个消费 DTO + `LiveScopeEntryView` 无时间对照）并接入 `_verify_m10_*` / `_verify_m11_*`；G10 对齐 §9.6.3 基线池 `is_effective=None` |
| `runtime/cmd_slice4_probe.py` | 修改（+866/-16） | 新增 7 步 UB-13 5434 活体探针（49 → 56 步，覆盖角色/池/退潮三域混合 `PARTIAL`、全基线 `UNKNOWN`、CMD 对照 `COMPLETE` 及基线 `LiveScopeEntryView` 照常投影）；默认交付库切至新建独立库 `alphapilot_cmd_iso_ub13_consumption`（`UB13-REG-03`） |
| `tests/unit/test_cmd_ub13_consumption.py` | 新增（+1,311） | 13 条零替身单元测试覆盖封闭触发集、IF-09/02/03/04/06 最小载体、全部 5 个消费 DTO、M11 E3 端到端混合消费、`LiveScopeEntryView` 对照与写集一致性 |
| `tests/unit/test_cmd_slice2_s201.py` | 修改（+10/-2） | 既有 `SectionReductionTest` 的 `SAME_DAY_ROLE_AS_OF_T` 两条测试任职段补齐真实 14 字段 CMD 记录头（与 `chg-1` 同口径），匹配 `write_set.py` `_section_for_domain("SAME_DAY_ROLE_AS_OF_T")` 记录头直读门控 |
| `docs/cmd-slice4-acceptance-registry.md` | 修改（+16/-0） | 登记 UB-13 消费传播落点与 `UB13-REG-01`..`UB13-REG-03` 待裁口径 |

另在本回执之后由既有生成器自动更新两份机器计数登记文档：`docs/cmd-slice3-identity-registry.md` 与 `docs/cmd-slice2-section13-3-registry.md`（不涉及任何生产逻辑改动）。

---

## 二、逐项设计 / Contract 出处对照（任务卡 5 项范围）

| 施工项 | 冻结设计 v0.1.8 / Contract v0.1 精确出处（章节 + 行号） | 落点实现 | 验证覆盖 |
| --- | --- | --- | --- |
| **1. 封闭触发集与判据** | 设计 §2.1 取时落点 2（L335–L342）、附录 B.1.1 `UB-13`（L7500）；Contract §4.5 第 3 项（L203–L204）、§5 `UB-13`（L216） | `core/contracts/cmd.py`：`CMD_TIME_REQUIRED_KINDS = frozenset({"ROLE_TENURE", "POOL_QUALIFICATION_RECORD", "FADE_CONFIRMATION_EVENT", "LIVE_EXIT_EVENT"})`、`is_ub13_baseline_record`（角色/池段判 `record_provenance_kind == "INITIALIZATION_BASELINE" ∧ origin_cmd_applied_at is None`；退潮/退出事件判 `fade_confirmation_cmd_applied_at is None` / `live_exit_cmd_applied_at is None` 或记录头 CMD 时间为 `None`；畸形 CMD 无时间行不误判 UB-13 仍留结构拒识；非时间类对象 `REGISTRY_RECORD`/`SCOPE_RECORD`/`MAINLINE_ANNOTATION` 恒返回 `False`） | `test_cmd_ub13_consumption.py::Ub13TriggerClosedSetTest`（全 4 类正负例 + CMD 缺时间非误判 + 基线 Registry/Scope 恒 `False`） |
| **2. 5 个消费 DTO 全覆盖 & §2.1 (a)(b)(c) 传播等式 + `LiveScopeEntryView` 对照** | 设计 §2.1 (a)(b)(c)（L335–L342）、§9.5.1–§9.5.4（L5576–L5658）、§9.6.2–§9.6.7（L5688–L5844）、§9.12.1（L6094–L6105）；Contract §4.5 第 3 项（L203–L204） | `core/contracts/cmd.py::apply_ub13_propagation` + `recompute_ub13_read_status`；`source_adapters/market/cmd_ac06_readback_postgres.py`：`read_formal_snapshot_g01_g14` + `project_m10_prior_role_snapshot`（DTO #1 M10 `FormalRoleRecordView` + DTO #2 M10 `FormalAnchorIdentityRecord`）、`project_m11_role_snapshot`（DTO #3 M11 正式角色视图，覆 T-1 与同日）、`project_m11_pool_snapshot`（DTO #4 M11 `ActivePoolQualificationRecordView`）、`project_m11_fade_snapshot`（DTO #5 M11 `MainlineFormalFadeRecordView`）、`project_m10_live_snapshot` / `project_m11_live_snapshot`（`LiveScopeEntryView` 无时间对照）。三域均严格落地：(a) `coverage_items` 改写 `UNKNOWN` + `reason_code="BASELINE_CMD_TIME_UNAVAILABLE"` 并在信封与 DTO `diagnostics` 追加对应 `Diagnostic`；(b) 角色槽恒映 `IDENTITY_UNKNOWN`（基线不入 `prior_formal_leaders`/`prior_formal_zhongjuns`/`active_formal_roles`）、池四元键恒 `UNKNOWN`（基线不入 `active_records`）、退潮最新周期恒 `UNKNOWN` 且 `PARTIAL` 下确定性映 `fade_state=FADE_STATUS_UNKNOWN`（`record_source=""`，绝不落 `VERIFIED_ABSENT`/`LIVE_EXISTING`）；(c) 重算 `read_status`（余有已核证→`PARTIAL` 且 `is_verified_legal_empty=None`；无余已核证→`UNKNOWN` 且记录/条目恒 `()`；`K_ub13 == ∅` 全核证→`COMPLETE`） | `test_cmd_ub13_consumption.py` 全部 13 测试（含 M11 E3 端到端消费 `PARTIAL` 池/角色/退潮）；5434 活体探针 7 步 `ub13_*`（含 `ub13_live_scope_baseline_projects_complete_unharmed`） |
| **3. 最小 IF 载体（IF-09 / IF-02 / IF-03 / IF-04 / IF-06）与验证器同步** | 设计 §2.3.2–§2.3.3（L546–L598）、§9.5.2（L5600–L5620）、§9.6.3–§9.6.7（L5713–L5844）、§9.12.2（L6123–L6137）；Contract §6.3（L271–L280） | `core/contracts/m12.py` + `engines/support_engine/m12_collaboration.py`（IF-09 `PARTIAL` + `coverage_items`/`diagnostics`）；`core/contracts/m10.py` + `engines/theme_engine/m10_role_research.py`（IF-02 两读结果 `PARTIAL` + `coverage_items`）；`core/contracts/m11.py` + `engines/theme_engine/m11_strong_stock.py`（IF-03 四读结果 `PARTIAL` + `coverage_items`、IF-04 逐槽位 `leader_presence_state`/`zhongjun_presence_state`、IF-06 `FADE_STATUS_UNKNOWN` 确定性映射与 `record_source=""` 核验）。非 `COMPLETE`/`PARTIAL` 时记录/条目恒 `()` 之既有守卫零放宽 | `test_cmd_ub13_consumption.py::If09EnvelopeAndM12ValidationTest`、`M10PriorRoleUb13PropagationTest`、`M11RolePoolFadeUb13PropagationTest`（含 `UNKNOWN` 夹带非空记录/条目仍被 M12/M11 拒识负例）；既有 `test_m10/m11/m12_contract.py` 零回归 |
| **4. 写集 UB-13 路径不回归与一致性** | 设计 §2.1（L335–L342）、§2.9.5（L898）；记录头回执 §二.6 | `engines/cmd_engine/write_set.py`：`PRIOR_ROLE_T_MINUS_1`（`_section_for_domain` L3614 & `_initialization_section` L4555）与 `SAME_DAY_ROLE_AS_OF_T`（`_initialization_section` L4572 + 本线补齐 `_section_for_domain` L3757）均直读 14 字段记录头，统一改写基线角色槽为 `UNKNOWN` + `BASELINE_CMD_TIME_UNAVAILABLE` | `test_cmd_ub13_consumption.py::LiveScopeNonTimeControlAndWriteSetConsistencyTest::test_write_set_same_day_and_prior_role_ub13_consistent`；既有 `test_cmd_record_header.py`、`test_cmd_slice2_*.py` 全通过 |
| **5. 基线池首次出池与独立二连板出池口径不变** | Contract §5 `UB-13`/`UB-15`（L216–L218）、§3.1 命令 14 行（L116） | `engines/cmd_engine/write_set.py` L2842 `UB15_INDEPENDENT_TWO_BOARD_BLOCKED` 与基线池出池首期 `BLOCKED`/`NOT_COVERED` 口径零放宽，未自创 E3 提案判据或独立入池 DTO | 既有 `test_cmd_slice2_db.py` 与全量测试零回归 |

---

## 三、亲跑真实数字与基线差额说明

### 1. 活体探针（5434 隔离集群，分进程双跑全绿）

- **交付库与运行域**：`alphapilot_cmd_iso_ub13_consumption` / `cmd-ub13-consumption-delivery-20261225`（`UB13-REG-03`，既有 `alphapilot_cmd_iso_record_header`、`alphapilot_cmd_iso_slice4`、`alphapilot_cmd_iso_slice3` 及全部历史临时库零删除、零修改）
- **实测命令**：`python3 runtime/cmd_slice4_probe.py && python3 runtime/cmd_slice4_probe.py`（两个独立 Python 进程）
- **结果**：
  - 进程 1：**56 / 56 PASS**，`registrations=18`，`public` 6 项全 `0`
  - 进程 2：**56 / 56 PASS**，`registrations=18`，`public` 6 项全 `0`
- **较基线 49 步差额说明（`+7` 步）**：既有 49 步全部保留通过（段一 14 步 + 段二 11 步 + 段三 AC-06 13 步 + 段四准备 5 步 + 记录头 6 步），新增 7 步 UB-13 消费传播活体探针：
  1. `ub13_role_mixed_partial_m10_and_m11`（角色混合：CMD 龙头 + 基线中军 → 真库 G01–G14 → IF-09 信封 `PARTIAL`、`is_verified_legal_empty=None`、M10 `PARTIAL` + 1 条 `FormalAnchorIdentityRecord` + 中军 `IDENTITY_UNKNOWN`、M11 IF-04 `leader=PRESENT`/`zhongjun=IDENTITY_UNKNOWN`、真引擎校验通过）
  2. `ub13_role_all_baseline_unknown_and_cmd_complete`（角色全基线 → `UNKNOWN` + `records/entries=()` + `IDENTITY_UNKNOWN`×2 + `BASELINE_CMD_TIME_UNAVAILABLE`、绝不落 `VERIFIED_ABSENT`；纯 CMD 对照 → `COMPLETE`）
  3. `ub13_pool_mixed_partial_m11`（池混合：CMD `p3/p4` + 基线 `seg-ub13-base-001` → 真库 G01–G14 含 G11 台账全归约 → `PARTIAL`、基线不入 `active_records`、四元键 `UNKNOWN` + `BASELINE_CMD_TIME_UNAVAILABLE`、M11 `_validate_pool_snapshot` 通过）
  4. `ub13_pool_all_baseline_unknown_and_cmd_complete`（池全基线 → `UNKNOWN` + `active_records=()` + `BASELINE_CMD_TIME_UNAVAILABLE`；纯 CMD 对照 → `COMPLETE` + 2 条 `active_records`）
  5. `ub13_fade_mixed_partial_if06_m11`（退潮混合：CMD `EXITED_FORMAL_FADE` + 基线 `FADE_CONFIRMATION_EVENT` + 基线 `LIVE_EXIT_EVENT` → 真库 G01–G14 → `PARTIAL`、IF-06 确定性 `FADE_STATUS_UNKNOWN` 且 `record_source=""`、绝不落 `LIVE_EXISTING`/`VERIFIED_ABSENT`、M11 `_validate_fade_snapshot` 通过）
  6. `ub13_fade_all_baseline_unknown_and_cmd_complete`（退潮全基线 → `UNKNOWN` + `entries=()` + `BASELINE_CMD_TIME_UNAVAILABLE`；纯 CMD 对照 → `COMPLETE` + `EXITED_FORMAL_FADE` & `LIVE_EXISTING`）
  7. `ub13_live_scope_baseline_projects_complete_unharmed`（无时间字段 `LiveScopeEntryView` 对照：已核证基线 `REGISTRY_LIVE_IDENTITY` + `LIVE_SCOPE` → `COMPLETE`、零 `BASELINE_CMD_TIME_UNAVAILABLE`、M10 `_run_shared_admission` 与 M11 `_validate_live_snapshot` 双通过）

### 2. 全量 Pytest（不带门与带门，较基线差额逐项说明）

| 口径 | 基线 `40728ac`（记录头交付基线） | 本次实测（机算提交后最终 HEAD 实跑核实） | 差额说明 |
| --- | --- | --- | --- |
| `pytest --collect-only -q tests/` | `1103` | **`1116`** | **`+13`**（新增 `tests/unit/test_cmd_ub13_consumption.py` 13 条零替身单测） |
| 不带门 `pytest tests/ -q` | `974 passed, 129 skipped` | **`987 passed, 129 skipped, 0 failed`**（837 subtests） | **`+13 passed, 0 failed`**（`987 + 129 == 1116`） |
| 带门 `ALPHAPILOT_CMD_SLICE2_PROBE=1 ALPHAPILOT_CMD_SLICE3_PROBE=1 ALPHAPILOT_CMD_SLICE4_PROBE=1 pytest tests/ -q` | `986 passed, 117 skipped` | **`999 passed, 117 skipped, 0 failed`**（837 subtests） | **`+13 passed, 0 failed`**；切片 2（`test_cmd_slice2_db` + `r20_db` + `r21_db`）、切片 3（`test_cmd_slice3_identity_db`）、切片 4（`test_cmd_slice4_db` 56 步新库）全部真库通过（`999 + 117 == 1116`） |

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

全部 6 项严格为 **`0`**；正式库零 DDL、零写入、零首单、零发布；历史临时库零删除、零修改。

---

## 五、零替身静态扫描实证

对本次主体提交全部新增与修改行（`git diff 40728ac..5d90f8d` 新增行 + `tests/unit/test_cmd_ub13_consumption.py` 全文，共 **4,015 行**）执行零替身正则扫描：

- **命中数：`0`（`DIFF_AND_NEW_LINES: 4015 DOUBLE_HITS: 0`）**
- 生产目录（`core/`、`engines/`、`source_adapters/`、`apps/`）`verify_no_production_file_fallback()` 扫描：**`79 files scanned, 0 hits`**。

---

## 六、待裁登记（`UB13-REG-*`，同步落盘于 `docs/cmd-slice4-acceptance-registry.md`）

1. **`UB13-REG-01`（写集基线保留与消费层 UB-13 统一判别边界）**：`write_set.py` 对 `PRIOR_ROLE_T_MINUS_1` / `SAME_DAY_ROLE_AS_OF_T` 在写/派生侧即将基线角色槽位改写为 `UNKNOWN`（`BASELINE_CMD_TIME_UNAVAILABLE`），而 `ACTIVE_POOL_T_MINUS_1` / `FORMAL_FADE_CMD` 持久化快照保留合法 14 字段 `INITIALIZATION_BASELINE` 记录体（保障 G11 历史池全归约及 UB-14 非退潮退出同事务移池零回归），由 M12 正常读门投影信封与 5 个消费 DTO 统一执行 §2.1 三域传播等式，并同步在 G10 对齐设计 §9.6.3（基线池 `is_effective=None`）。待 Mira / Julia 裁认。
2. **`UB13-REG-02`（最小 IF 载体边界与非 UB-13 必需 IF 项延期）**：本线仅落地 UB-13 传播必需的最小 `IF-02`/`03`/`04`/`06`/`09` 载体（其中 `MainlineRoleSnapshotEntry` 保留可选兼容位 `role_presence_state` 护既有冻结 M11 单测零回归，CMD 适配器恒填充逐槽位 `leader_presence_state`/`zhongjun_presence_state`）；非 UB-13 必需项（`IF-01`/`05`/`07`/`08`/`10`/`11`、`IF-04` 正常结束段字段、`IF-06` 新增两态 `CONFIRMED_NOT_EXITED`/`EXITED_NON_FADE`、`IF-07` 四分离字段、`IF-09` 其余 16 字段及两工程 `SnapshotDomain` 枚举）不在本线范围，留待后续 IF 专题。待 Mira / Julia 裁认。
3. **`UB13-REG-03`（UB-13 消费传播专用隔离交付库）**：`runtime/cmd_slice4_probe.py` 默认交付库切至新建独立库 `alphapilot_cmd_iso_ub13_consumption`（运行域 `cmd-ub13-consumption-delivery-20261225`），保护 `alphapilot_cmd_iso_record_header`、`alphapilot_cmd_iso_slice4` 及一切历史临时库零删除、零修改。待 Mira / Julia 确认。

---

## 七、诚实未覆盖项与红线声明

1. **非 UB-13 必需的其余 IF 工程提案未扩入本线**：`IF-01`（M09 `PARTIAL`）、`IF-04` 正常结束段（`ended_formal_roles` / `ended_trade_date` / `ended_cmd_applied_at`）、`IF-05`（`same_day_role_changes`）、`IF-06` 新增两态（`CONFIRMED_NOT_EXITED` / `EXITED_NON_FADE`）、`IF-07`（退潮确认/退出四分离字段）、`IF-08`（M14 `PARTIAL`）、`IF-09` 其余 16 个非 UB-13 必需字段与两新 `SnapshotDomain` 枚举、`IF-10`（观察域专属门）、`IF-11`（`FormalAnnotationReadResult` 与 `JointSnapshotReadRequest`）均按任务卡边界未扩改，待后续对应专题承接。
2. **形式化/验收红线保持不变**：
   - 正式判定 **`A04` / `A11` / `A12` / `A13` / `FINAL` 恒 `NOT_RUN`**（本施工不冒充正式验收、不解锁正式首单）。
   - **`UB-09` / `UB-18` / `UB-15` 恒 `BLOCKED`**；基线主线池段首次出池与独立二连板出池首期 `BLOCKED` / `NOT_COVERED` 口径不变。
   - 本地提交仅在 `tonychang925-dev/ub13-consumption` 分支完成：**未推送、未发 GitHub 评论、未合并、未冻结、未删分支、未触碰 `main` 及另外两线工作树/分支**。交付后待 Mira 预审亲跑与 Julia 独立审计（审计 PASS 亦不构成合并/冻结授权，待 Tony 裁定）。
