# RH-REG-02（选项 B）+ G-1 计数块再生施工回执（Antigravity，Orca 派单）

- **任务卡**：`/tmp/rh-reg02-task.md`（Tony 2026-12-25 15:48 北京时间裁定 RH-REG-02 选 B（R2-03 协同），同步并入 G-1 计数块再生；死线 2026-12-27 15:00 北京时间；交付后待 Mira 预审亲跑与 Julia 独立审计；施工方不自审、不合并、不冻结、不首单、不发 GitHub #15 结论帖）
- **分支与工作区**：`tonychang925-dev/rh-reg02-b`（独立 worktree `/Users/admin/orca/workspaces/alphapilot/rh-reg02-b`，`main` 及其他工作区零触碰）
- **基线主干**：`547389d8645464a4b65786a23cea3150e02ea028`（`main` PR #23 UB-13 消费传播合并提交，开工前 `git rev-parse HEAD` 亲核一致）
- **主体代码提交**：`2957746ef443a6eb61c7a5d95b91ba3fef03d4db`（`feat(cmd): enforce RH-REG-02 Option B baseline valid_from write/read parity`）
- **后续机算提交链说明**：本回执提交之后，同分支紧接两笔仅改登记簿机算块的自动生成提交——`python3 -m runtime.cmd_slice3_doc_counts --write`（更新 `docs/cmd-slice3-identity-registry.md`，绑定至本回执提交）与 `python3 runtime/cmd_slice2_doc_counts.py`（更新 `docs/cmd-slice2-section13-3-registry.md`，绑定至切片 3 机算提交，关闭基线 `547389d` 上合并提交引发的 G-1 计数块失配）——两笔脚本均零改动口径原样执行，确保最终分支 HEAD 全量不带门与带门测试均为 `0 failed`。

---

## 一、改动清单与范围核对（相对基线 `547389d`）

主体代码提交 `2957746ef443` 共改动 **7 个文件（+616 / -38 行）**，仅覆盖 RH-REG-02 写口强拦、切片 2 回归夹具、正负例测试、活体探针与切片 4 登记簿更新，无范围蔓延；随后仅新增本回执 `.mira-tasks/rh-reg02-receipt.md` 与两份机算块再生文档（`docs/cmd-slice3-identity-registry.md`、`docs/cmd-slice2-section13-3-registry.md`）：

| 文件 | 变更性质 | 变更摘要 |
| --- | --- | --- |
| `engines/cmd_engine/write_set.py` | 修改（+72/-19） | ① `_validate_snapshot_coverage`：将 `trade_date` 严格解析为 `date`，对 `records`/`historical_records`/`same_day_role_changes` 中一切携带非空 `valid_from` 的记录解析严格 ISO 日期并传给 `_hdr.validate_temporal_chain(..., valid_from=_valid_from_obj)`，对全部含 `valid_from` 基线记录强拦 `valid_from > local_date_utc8(ledger_as_of)`，违约走既有 `refuse(...)` → `Slice2Blocked("SNAPSHOT_COVERAGE_VALIDATION_FAILED", ...)`（零新发明错误码）；② `_validate_baseline_body_values`：保留直调方传入 `business_date` 时的 R2-03 相等校验语义；③ `_validate_baseline_record_shapes` 与 `register_initialization_baselines`：单水位初始化对 `SCOPE_RECORD` 不再把 `initialization_manifest.trade_date` 误作原件批准业务日传入 `business_date`，并同步传入 `ledger_as_of_date=_local_date8(ledger_as_of)`，对全部含 `valid_from` 基线记录（含 UB-13 降级移出快照 `records` 的基线 `ROLE_TENURE` 及非选定历史 `REGISTRY_RECORD` 周期）统一以既有 `Slice2Blocked("SNAPSHOT_COVERAGE_VALIDATION_FAILED", ...)` 强拦 `valid_from > local_date_utc8(ledger_as_of)`，整初始化事务原子回滚（零写入） |
| `runtime/cmd_slice2_probe.py` | 修改（+8/-8） | 切片 2 单水位初始化（`trade_date="2026-12-17"`、`_T1_LEDGER_AS_OF=2026-12-16T23:59:59+08:00`）四组 Live 基线夹具（`ml-base-live`、`_z_live`/`_z_scope`、`_p_live`/`_p_scope`、`_t_live`/`_t_scope`）之 `valid_from` 从 `"2026-12-17"` 改为原件日口径 `"2026-12-16"`（`<= 水位日`）；其余六域与 169 步探针断言常量零回归 |
| `tests/integration/test_cmd_slice2_r20_db.py` | 修改（+111/-2） | ① 批 7 单水位初始化夹具 `live`（`REGISTRY_RECORD`）与 `scope_rec`（`SCOPE_RECORD`）之 `valid_from` 从 `TRADE_DATE`（`"2026-12-17"`）改为 `BASELINE_ORIGIN_DATE = "2026-12-16"`（`<= local_date_utc8(T1_WATERMARK)`）；② 新增 `RhReg02BaselineValidFromDbTest` 3 条真实 5434 库集成测试（Scope 基线 `valid_from > 水位日` 整初始化 `Slice2Blocked` 零落行；Registry 与 Role 基线 `valid_from > 水位日` 同样 `Slice2Blocked` 零落行；原件日 `"2026-12-15" < 水位日` 写口落盘与读门 `validate_g10_snapshot_records` 双通过） |
| `tests/integration/test_cmd_slice2_r21_db.py` | 修改（+5/-2） | 批 8 单水位初始化夹具 `live`（`REGISTRY_RECORD`）与 `scope_rec`（`SCOPE_RECORD`）之 `valid_from` 从 `TRADE_DATE` 改为 `BASELINE_ORIGIN_DATE = "2026-12-16"`（`<= local_date_utc8(T1_WATERMARK)`）；其余测试零改动 |
| `tests/unit/test_cmd_record_header.py` | 修改（+171/-0） | 既有 18 条单测（含 G10 读门基线 `valid_from > 水位日` ST5 负例）零改动不回归；新增 `RhReg02WriteReadParityTest` 4 条纯值单测（写口 `_validate_snapshot_coverage` 与读门 `validate_g10_snapshot_records` 全基线域同口径拦截 `valid_from > 水位日`、畸形 `valid_from` 写口拒识、原件日 `< 水位日` 与 `== 水位日` 及 CMD 分形正例写读双通、UTC+8 跨午夜边界写读同口径） |
| `runtime/cmd_slice4_probe.py` | 修改（+247/-7） | 默认交付库切至新建独立隔离库 `alphapilot_cmd_iso_rh_reg02`（运行域 `cmd-rh-reg02-delivery-20261225`，保护既有 `alphapilot_cmd_iso_ub13_consumption` / `alphapilot_cmd_iso_record_header` / `alphapilot_cmd_iso_slice4` 及全部历史库零删除、零修改）；既有 56 步零回归，新增 2 步 RH-REG-02 活体探针（56 → 58 步） |
| `docs/cmd-slice4-acceptance-registry.md` | 修改（+1/-1） | `RH-REG-02` 行更新为「Tony 2026-12-25 裁定 B，施工中/待审计关闭」，不预先写关闭，登记实际写口覆盖面、专用隔离库与三项未定处待办 |

---

## 二、写口与读门覆盖面核对（任务卡 §二.1）

冻结设计 §9.11 G10 原文对 `INITIALIZATION_BASELINE` 记录的 `valid_from <= local_date_utc8(ledger_as_of)` 未区分域，读门 `validate_g10_snapshot_records` 统一对所有携带 `valid_from` 的基线记录执行检查。本次写口强拦（`_validate_snapshot_coverage` + `_validate_baseline_record_shapes`）与 G10 读门严格保持同口径，实际覆盖面逐域登记如下：

| 正式域 | 基线记录类 | 是否含 `valid_from` | 写口强拦与 G10 读门口径 |
| --- | --- | --- | --- |
| `LIVE_SCOPE` | `SCOPE_RECORD` | 是 | 写口 `_validate_baseline_record_shapes` + `_validate_snapshot_coverage` 与读门 `validate_g10_snapshot_records` 均强拦 `valid_from > local_date_utc8(ledger_as_of)`（写口 `Slice2Blocked(SNAPSHOT_COVERAGE_VALIDATION_FAILED)` / 读门 `ST5(G10_TEMPORAL_CHAIN_VIOLATION)`） |
| `REGISTRY_LIVE_IDENTITY` | `REGISTRY_RECORD` | 是 | 同上，写读全口径一致（含选定当前周期与基线内非选定历史周期） |
| `PRIOR_ROLE_T_MINUS_1` | `ROLE_TENURE` | 是 | 写口 `_validate_snapshot_coverage` 与读门同口径强拦（初始化通过共享角色基线登记） |
| `SAME_DAY_ROLE_AS_OF_T` | `ROLE_TENURE` / `ROLE_CHANGE_EVENT` | 是 | 写口 `_validate_baseline_record_shapes`（覆盖 UB-13 移出快照 `records` 的基线任职段）+ `_validate_snapshot_coverage` 与读门同口径强拦 |
| `ACTIVE_POOL_T_MINUS_1` | `POOL_QUALIFICATION_RECORD` | 否 | 无 `valid_from` 字段；既有 B3-01 `entry_trade_date < trade_date` 强拦不回归 |
| `FORMAL_FADE_CMD` | `FADE_CONFIRMATION_EVENT` / `LIVE_EXIT_EVENT` | 否 | 无 `valid_from` 字段（采用 `business_effective_date`），不回归 |
| `FORMAL_ANNOTATION` | `MAINLINE_ANNOTATION` | 否 | 无 `valid_from` 字段（采用 `business_effective_date`），不回归 |

同时保留 R2-03 直接调用校验语义：`tests/unit/test_cmd_slice2_r20.py` 中直接调用 `_validate_baseline_body_values(DOMAIN_SCOPE, "SCOPE_RECORD", ..., business_date=...)` 仍严格校验 `valid_from == business_date`（批准业务日即原件日），全部 R2-03 单测零改动通过。

---

## 三、验收证据（全部亲跑实测）

### 1. 活体探针分进程双跑（5434 隔离集群）

- **专用隔离交付库与运行域**：`alphapilot_cmd_iso_rh_reg02` / `cmd-rh-reg02-delivery-20261225`（既有 `alphapilot_cmd_iso_ub13_consumption`、`alphapilot_cmd_iso_record_header`、`alphapilot_cmd_iso_slice4`、`alphapilot_cmd_iso_slice3` 及一切历史临时库零删除、零修改）
- **实测命令**：`python3 runtime/cmd_slice4_probe.py && echo "=== SECOND PROCESS ===" && python3 runtime/cmd_slice4_probe.py`
- **结果**：
  - 进程 1：**58 / 58 PASS**，`FAIL: 0`，`registrations=18`，`public` 六项全 `0`
  - 进程 2：**58 / 58 PASS**，`FAIL: 0`，`registrations=18`，`public` 六项全 `0`
- **步数变化说明（56 → 58，+2 步）**：既有 56 步全部保留通过，新增 2 步 RH-REG-02 活体步：
  1. `rh_reg02_write_and_read_gates_block_baseline_valid_from_after_watermark`：基线 `valid_from="2026-12-03" > 水位本地日 2026-12-02` → 写口 `_validate_snapshot_coverage` 对 `LIVE_SCOPE` / `REGISTRY_LIVE_IDENTITY` / `PRIOR_ROLE_T_MINUS_1` 均返回 `SNAPSHOT_COVERAGE_VALIDATION_FAILED`，且 5434 真库 G01–G14 读门返回 `BLOCKED / ST5 / G10_TEMPORAL_CHAIN_VIOLATION` 并落盘 `AuditAccessRecord (DENIED)`。
  2. `rh_reg02_baseline_scope_valid_from_le_watermark_write_and_read_pass`：基线 `REGISTRY_RECORD` + `SCOPE_RECORD` 取原件日边界 `valid_from="2026-12-02" == 水位本地日 2026-12-02` → 写口通过、5434 真库 G01–G14 读门 `COMPLETE (ST1)`、真实 M10 (`_run_shared_admission`) 与 M11 (`_validate_live_snapshot`) 消费适配器均 `VERIFIED`。

### 2. 全量测试（不带门与带门，G-1 机算块再生后 0 failed）

- **G-1 脚本口径核对**：`runtime/cmd_slice3_doc_counts.py` 与 `runtime/cmd_slice2_doc_counts.py` 均**零改动**，按原口径依次执行再生机器计数块，关闭基线 `547389d`（PR #23 合并提交）引起的 `test_cmd_slice2_doc_counts.py` 失配。
- **数量对照（相对基线 `547389d` / UB-13 `bdce0e4`）**：

| 口径 | 基线 `547389d`（合并后 G-1 红） | 本分支最终 HEAD（机算提交后亲跑复核） | 差额说明 |
| --- | --- | --- | --- |
| `pytest --collect-only -q tests/` | `1116` | **`1123`** | **`+7`**（`test_cmd_record_header.py` `+4` 单测 + `test_cmd_slice2_r20_db.py` `+3` 真库集成测） |
| 不带门 `pytest tests/ -q` | `986 passed, 129 skipped, 1 failed`（G-1） | **`991 passed, 132 skipped, 0 failed`**（845 subtests） | **`+4` 新单测通过 + G-1 复绿（`991 + 132 == 1123`）；`+3` skipped 为新增门控 DB 测** |
| 带门 `ALPHAPILOT_CMD_SLICE2_PROBE=1 ALPHAPILOT_CMD_SLICE3_PROBE=1 ALPHAPILOT_CMD_SLICE4_PROBE=1 pytest tests/ -q` | `998 passed, 117 skipped, 1 failed`（G-1） | **`1006 passed, 117 skipped, 0 failed`**（845 subtests） | **`+7` 新测试全通 + G-1 复绿（`1006 + 117 == 1123`）；含切片 2 探针 169 步 / `r20_db` / `r21_db` 42 条、切片 3 探针、切片 4 探针 58 步全绿** |

### 3. Public 六项终核全零实证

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

全部 6 项严格为 **`0`**；正式库零 DDL、零写入、零首单、零发布。

### 4. 零替身静态扫描实证

- 主体代码提交全部新增行扫描（`git diff 547389d..2957746` 新增 **616 行**，含生产代码、夹具、单测、集成测、探针与登记簿）：**`DOUBLE_HITS: 0`**（零测试替身、零生产替身；注：本回执正文自述中出现「零替身」字样属回执说明文字，不计入代码命中）。
- 生产目录 `runtime.cmd_slice4_seg4_prep.verify_no_production_file_fallback()` 扫描：`core/`、`engines/`、`source_adapters/`、`apps/` 共 **79 文件，`0` 命中**。

---

## 四、三项未定处登记（严格不发明、不擅改冻结原文）

按任务卡 §三逐项如实登记待后续设计修订与 Tony 审批：

1. **原件签发日 vs 批准业务日优先级（待设计修订定死）**：本片未新发明初始化清单字段语义；写口与夹具仅强制已裁定的 `valid_from <= local_date_utc8(ledger_as_of)` 口径（回归夹具保持批准业务日即原件日）。存量基线清单逐条引用时，若原件签发日与批准业务日并存或不一致的取值优先级，留待设计修订定死。
2. **无原件日 / 原件日晚于水位日的 Scope 基线处置（`UNKNOWN` 覆盖 vs 整初始化 `BLOCKED`，待设计修订呈 Tony 批准）**：本片写口对所有含 `valid_from` 基线记录之 `valid_from > local_date_utc8(ledger_as_of)`（及非合法 ISO 日期）一律按 fail-closed 拒识整初始化事务 `BLOCKED`（复用既有 `Slice2Blocked("SNAPSHOT_COVERAGE_VALIDATION_FAILED", ...)`，与 R2-03 畸形整事务拒识一致）；若未来需改为单对象 `UNKNOWN` 覆盖口径，须经设计修订呈 Tony 批准，本片不擅自实现。
3. **冻结设计 §2.6.1 补基线形一行（属冻结设计修订流程，本片不改冻结原文）**：本片零触碰 `alpha-pilot-knowledge` 冻结设计原文（v0.1.8 `fb0f4404…`）与冻结 Contract（v0.1 `9292d75c…`），登记该补行待办，留待 Tony 批准设计修订与重冻流程。

---

## 五、红线复核声明

- 正式判定 **`A04` / `A11` / `A12` / `A13` / `FINAL` 恒 `NOT_RUN`**，隔离探针与测试证据不冒充正式验收，不解锁正式首单。
- **`UB-09` / `UB-18` / `UB-15` 入口恒 `BLOCKED`**，零放宽。
- 零替身（生产与测试均无 fallback/mock/stub/fake），全量 5434 隔离 schema / 独立隔离交付库运行，不写 `public`，`public` 六项终核全零。
- 登记簿 `RH-REG-02` 标为「Tony 2026-12-25 裁定 B，施工中/待审计关闭」，未预先写关闭。
- 仅推送分支 `tonychang925-dev/rh-reg02-b` 并创建 PR；**不自审、不合并、不冻结、不删分支、不发 GitHub #15 结论帖**（交付后由 Mira 预审亲跑与发帖、Julia 独立审计、Tony 裁定合并）。
