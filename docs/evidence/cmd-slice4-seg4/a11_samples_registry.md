# CMD 切片 4 段四 · A11 验收绑定样本与缺口登记表（CMD + 五模块 M02/M05/M09/M10/M12）

> **硬门与正式判定前置声明（绝不越权宣称）**
> 1. **记录头本体硬门（Tony 2026-12-20 批准延期）**：冻结设计 §2.1 的 14 字段 `UnifiedFormalRecordHeader`、`record_source` 八值（§2.1.1）与 `is_cmd_effective`（§2.3.1 / §2.9.5）在六个正式记录域（`REGISTRY_RECORD`、`SCOPE_RECORD`、`ROLE_TENURE`、`POOL_QUALIFICATION_RECORD`、`FADE_CONFIRMATION_EVENT` / `LIVE_EXIT_EVENT`、`MAINLINE_ANNOTATION`）本体尚未落地，是**正式首单与 A11 正式验收前硬门**。
> 2. **本文件定位**：仅履行切片 4 段四之「A11 CMD 与五模块样本登记与缺口披露」准备职责。**绝不宣称 A11 已就绪或已 PASS**；在记录头本体硬门完成前，**A11 准备就绪状态恒为 `BLOCKED_BY_RECORD_HEADER_HARD_GATE`，正式判定 `A11` 恒为 `NOT_RUN`**。
> 3. **数值出处铁律**：本表全部样本锚点、摘要与反例均逐字引自本地已核 SHA-256 的冻结 Contract / 设计原文及 5432 `stock_data_test` SELECT-only 实测值，零记忆填数、零自造样本。

---

## 一、冻结原件出处与校验总表（全部 6 组 12 份原件本地实测可得）

基线知识库：`/Users/admin/Documents/alpha-pilot-knowledge`（`main` `906332aa`）。

| 模块 | 冻结 Contract 路径 / 版本 / 提交 / 行数 / SHA-256 | 对应设计原文路径 / 版本 / 提交 / 行数 / SHA-256 | 样本可得性 |
| --- | --- | --- | --- |
| **CMD** | `04-Contracts/AP-PHASE1A-CMD-CONTRACT-v0.1.md`（v0.1，commit `938469f` / merge `906332aa`，501 行，SHA `9292d75c61fdd6cbd7ae9cb8cb6d87d6a7ee9ff73cf6a7e42bb33ed2e968a005`） | `03-Design/AP-PHASE1A-CMD-DETAILED-DESIGN-v0.1.md`（v0.1.8，commit `0b4d4ad` / merge `5ef924b0`，7,918 行，SHA `fb0f44044152594a1061dea15452a81f6b70110bcc371737da2b4e09d70b3e0d`） | **可得（已登记形状与硬门缺口）** |
| **M02** | `04-Contracts/AP-PHASE1A-M02-CONTRACT-v0.1.md`（Contract v0.3，commit `60a14ed`，702 行，SHA `a88a33d144915219efad226dcb76f230070b3238406cb3dda50408f4ea264d26`） | `03-Design/AP-PHASE1A-M02-FULL-MARKET-ENVIRONMENT-DETAILED-DESIGN-v0.1.md`（v0.4，commit `9f83e7b`，388 行，SHA `c152068be98cfbfa280cb0be68d0ee71b067f627c69cf8b66e5ba0fda0603513`） | **可得（含 `2026-12-03` 实库真值 + GV）** |
| **M05** | `04-Contracts/AP-PHASE1A-M05-CONTRACT-v0.1.md`（Contract v0.1.2，commit `f13b953`，438 行，SHA `b18b0489a3bf8c9dc8f22cc9505643c2f0902c8cdf89b46ebac3b6f686971947`） | `03-Design/AP-PHASE1A-M05-DETAILED-DESIGN-v0.1.md`（v0.1.2，commit `73b4fec`，280 行，SHA `3df5a1e80e211912e964ab7151c907bc824a76b54fda5e53b457398588f13360`） | **可得（含 `2026-12-03` 实库热点/目录 + GV）** |
| **M09** | `04-Contracts/AP-PHASE1A-M09-CONTRACT-v0.1.md`（Contract v0.1.1，commit `84deafb`，1,449 行，SHA `510ccc6196ce52fc10606354c96dcfba096e6da52008e81c2b11bc7b6cef6b07`） | `03-Design/AP-PHASE1A-M09-DETAILED-DESIGN-v0.1.md`（v0.1.1，commit `347ee1d`，689 行，SHA `6b4adeeef5c66f86fd2034eabcae648e3337d6d1e1583bec92020d6048bd983b`）＋ CMD 冻结设计附录 A（L7419–7451） | **可得（含 GV-1/GV-2 + `BLOCKED` 不对称原文）** |
| **M10** | `04-Contracts/AP-PHASE1A-M10-CONTRACT-v0.1.md`（Contract v0.1.1，commit `ef5f7f5`，1,084 行，SHA `78b5f9b2ea935d73fc3f4fa9a89635533ec85b231f4420c692b898dbbfc7cc78`） | `03-Design/AP-PHASE1A-M10-DETAILED-DESIGN-v0.1.md`（v0.1.1，commit `3698415`，668 行，SHA `efa4c0d7bbee1424878fb6a9c31f4d7cb17b504b5153d8500f5deabf0b8f4b0a`） | **可得（仅登记研究形状，含 GV-1/GV-2）** |
| **M12** | `04-Contracts/AP-PHASE1A-M12-CONTRACT-v0.1.md`（Contract v0.1，commit `f48e148`，1,194 行，SHA `4b7ecb5631ccc9cfae6110dff66275aea4045fa51a83dbd96fe711a7fce36501`） | `03-Design/AP-PHASE1A-M12-DETAILED-DESIGN-v0.1.md`（v0.1.1，commit `f6dfa9f`，687 行，SHA `500a8d78f6361562660f3c951fd256a0f7a5a87da8a4ae8c80c97fb61c41d14d`） | **可得（含 M12-GV-01/GV-02；层 2 正式库 `NOT_RUN`）** |

---

## 二、A11 · CMD 部分样本形状与反例登记

### 2.1 合法命令链样本形状（引 CMD Contract §2–§3、§7、§9.1；冻结设计 §3、§5.4、§8、§10）

1. **端到端合法审批与生效链路形状**：
   - **Step 1 · 提案与 AI 候选边界**：
     - 正式业务提案由 `SYSTEM_PROPOSAL_PRODUCER`（M08/M09/M10/M11 固定版本）或 `MANUAL_PROPOSER`（仅封闭六类：`REVOKE_MAINLINE` / `DELIST_MAINLINE` / `EXIT_LIVE` / `ANNOTATE_MAINLINE` / `NORMAL_END_ROLE` / `CORRECT_FORMAL_HISTORY`，受 `UB-08` 三方物理主体分离约束）登记入 `ProposalRegistration`。
     - **AI 候选 / 意见隔离（`RULING-02` / §7.1）**：`AI_OP` 仅允许向 `ProposalRegistration` 写入 `OP_OPINION` 意见记录；**AI 意见永不自动转为正式版本**，`AI_OP` 对身份登记表、审核表、批准表、草稿表、正式台账与正式截面均**零写权、零批准权**。
   - **Step 2 · 评审队列准入筛选（`RULING-01` / §10.1）**：
     - M08 提案入队严格限定：**仅 `mainline_decision == ESTABLISHED` 且 `one_day_tour_decision == NO`**，且 `identity_classification` / `recommendation_action` / `resolved_mainline_id` 精确配对（`FIRST_TIME` ↔ `PROPOSE_NEW_MAINLINE` + `None`；`HISTORICAL_RESTART` ↔ `PROPOSE_HISTORICAL_RESTART` + 非空）、`requires_human_confirmation is True`、`formal_effect_applied is False`。
     - `PENDING`、一日游（`one_day_tour_decision != NO`）或其他不满足条件提案一律**不入队**，保留于研究资产中可查、不删除。
     - `CMD_DRAFT_BUILDER` 建 `QueueThemeRegistration` / `QueueVersionRegistration` / `QueueVersionEventLedger(ENQUEUED_PENDING_REVIEW)` 与 `CommandDraftLedger`（含 `CMD-COMMAND-DIGEST-v1` 规范摘要与 `EnvironmentBinding`），**零批准推进权**。
   - **Step 3 · 分析师确认**：
     - `ANALYST_REVIEWER` 审阅固定版本提案后写入 `AnalystReviewLedger` 与 `QueueVersionEventLedger(REVIEW_CONFIRMED)`（确认本身不产生任何正式效力）。
   - **Step 4 · Tony（`OWNER_APPROVER`）批准**：
     - 仅 `OWNER_APPROVER` 在环境级单锁（§5.5 `pg_advisory_xact_lock`）下写入 `OwnerApprovalLedger`（绑定精确 `command_digest` 与 `EnvironmentBinding`）与 `QueueVersionEventLedger(OWNER_APPROVED)`（池入/出池重大直接裁定须满足 `OWNER_DIRECT_RULING` 四硬条件）。
     - 隔离测试批准主体须显式标记非 Tony（`owner_approver_01`，正式环境必拒）。
   - **Step 5 · 系统生效（`CMD_EXECUTOR` 单事务原子提交）**：
     - `CMD_EXECUTOR` 在环境单锁内复核批准摘要、CAS 总谓词 `IsCasConflict`、停机守卫与业务硬门后，单事务写入：`CommandLedger` + `CommandAuditLedger` + `DomainEventLedger` + 产出域 `FormalHistorySnapshot` / `SnapshotVersionRegistry` + `PublicationSetLedger` + `AppliedCommandReceipt` + `QueueVersionEventLedger(COMMAND_APPLIED)`（纯台账命令如池入/出池则 `snapshot_refs == ()` 且同步维护 `ActivePoolSegmentProjection`）。
   - **Step 6 · 提交后核证与五类审计硬分离（`AC-06` / §7.2 / §8.1–§8.6）**：
     - `M12_CONSUMER_READER` 按产出分形落盘 `PostCommitReadbackRecord`（`SNAPSHOT_READBACK` 过 G01–G14 + 适用消费适配器，或 `LEDGER_ONLY_READBACK` 绑水位全归约）并经 G14 落盘不可变 `AuditAccessRecord`。
     - 五类审计/核证物理表分离：`CommandAuditLedger`（执行成功审计）、`FailedAttemptAuditLedger`（失败与准入拒绝审计，仅 `CMD_FAILURE_AUDITOR` 写）、`SnapshotProductionAuditRecord`（非命令截面生产审计）、`AuditAccessRecord`（读门 G14 访问审计）、`PostCommitReadbackRecord`（写后核证记录）。

### 2.2 CMD 必登记反例清单（全部有冻结 Contract/设计出处与隔离活体对应）

| 反例编号 | 反例场景 | 冻结 Contract / 设计出处 | 唯一预期拒绝与副作用断言 | 现有隔离对应（非正式 A11 PASS） |
| --- | --- | --- | --- | --- |
| **CMD-NEG-01** | **未经 Tony（`OWNER_APPROVER`）批准拒绝且零生效**（含未批直接执行、`AI_OP` / `CMD_DRAFT_BUILDER` / `ANALYST_REVIEWER` 越权直写批准或正式表、批准后篡改载荷 `CMD-A03`） | Contract §2 `RULING-02`、§7.1–§7.2、§9.1 `AC-04`；设计 §3.3、§8.6、§13.5 `CMD-A01a`/`CMD-A03`、§13.12.2 `PERM-*` | 100% 确定性 `BLOCKED`（PG 权限/RLS 返回 SQLSTATE `42501` 或准入门拒识），`CommandLedger` / `DomainEventLedger` / `FormalHistorySnapshot` / `AppliedCommandReceipt` **零写入、零生效**；准入拒绝由 `CMD_FAILURE_AUDITOR` 落盘 `FailedAttemptAuditLedger(ADMISSION_REJECTION)`；`public` 六项恒 `0` | 切片 1/2 探针 + 切片 3 `PERM-01a..48a` + `DB26b` + 切片 4 段一/段二 |
| **CMD-NEG-02** | **`UB-09`（独立 `CHANGE_SCOPE`）与 `UB-18`（历史非同集 Root 重叠）未裁路径恒 `BLOCKED`** | Contract §3.1 #1/#2/#5、§3.4、§8.1 `UB-09`/`UB-18`；设计 §2.6.2、§10.4、§14.1–§14.2、附录 B.1 | `UB-09` 无合法提案/草稿登记路径、永不入 `CommandLedger`（恒 `UNKNOWN/BLOCKED`）；`UB-18`（真子集/真超集/部分重叠）入队落 `HELD_FOR_REVIEW(ROOT_CONFLICT)` 且裁定前无判异/选版释放路径，执行入口恒 `UNKNOWN/BLOCKED`，零正式表写入 | 切片 2 `slice2-ub18-held` / `CHANGE_SCOPE` 阻断；`CMD-T35d/e` 真子集/真超集归 `可达未覆盖` |
| **CMD-NEG-03** | **同周期龙头复任按 `UB-11` 阻断**（已撤销/正常结束/被替代后再次 `APPOINT_ROLE`） | Contract §3.1 #9、§5 `UB-11`；设计 §2.9.4、§3.5、§14.5、§13.3 `CMD-T09b` | Phase 1A 确定性 `BLOCKED`，零新增 `FormalRoleTenure` 与 `CMD_ROLE_CHANGE`（换龙唯一合法路径为 `REPLACE_ROLE`） | 切片 2 `CMD-T09b` 活体覆盖 |
| **CMD-NEG-04** | **共享 Root 双 Live 按 `UB-17` 拒绝**（与现有 Live 或已批准未执行成立/重启命令 Root 交集非空） | Contract §3.1 #1/#2、§3.4、§4.1、§5 `UB-17`；设计 §3.9.1、§10.4、§10.7.1、§14.1、`CMD-T35a/b` | 队列判异/选版释放前核查不通过维持 `HELD_FOR_REVIEW`；批准入口环境单锁对称拦截后批者返回 `BLOCKED`（草稿留 `DRAFT`、队列维持 `REVIEW_CONFIRMED`），零双重 Live 落盘 | 切片 2 `slice2-ub17-approve-blocked`（`CMD-T35a`）；`CMD-T35b` 仅纯函数覆盖 |
| **CMD-NEG-05** | **基线无 CMD 生效时间按 `UB-13` 恒 `UNKNOWN`，严禁编造** | Contract §4.2、§4.5(3)、§5 `UB-13`；设计 §2.1、§2.10.2、§9.5.3–§9.5.4、§9.6.3–§9.6.4 | `INITIALIZATION_BASELINE` 无 `cmd_applied_at` 的 4 类对象在 5 个下游消费 DTO 上按三域传播方程改写 `coverage_items=UNKNOWN` + `Diagnostic(BASELINE_CMD_TIME_UNAVAILABLE)` 并重算 `read_status`（降 `PARTIAL`/`UNKNOWN`），**严禁伪造时间戳、严禁豁免、严禁降为 `VERIFIED_ABSENT`** | 切片 2 初始化腿 `UB-13` 测试；正式首单逐线处置仍 `NOT_RUN` |
| **CMD-NEG-06** | **补充：`UB-15` 独立二连板入池（R3-01 硬门禁）恒 `BLOCKED` 与已 `APPLIED` 命令撤回（`CMD-A13`）恒 `BLOCKED`** | Contract §5 `UB-15`、§3.3(2)；`ub15/owner-ruling.md` R3-01；设计 §2.10.2、§3.10、§13.5 `CMD-A13` | 独立二连板入池在 M11 修订版/附录评审通过且 R3-01 并发原子协议闭环前恒 `BLOCKED`；已 `APPLIED` 命令执行前撤回恒 `BLOCKED(WITHDRAW_BLOCKED_COMMAND_APPLIED)` 且零决策/队列行写入 | 切片 4 段二 `cmd_a13_applied_withdrawal_blocked`；`UB-15` 入口恒 `BLOCKED` |

### 2.3 CMD A11 前硬门与未覆盖缺口

- **硬门 1（阻断 A11 就绪）**：**记录头本体缺失**（Tony 2026-12-20 批准延期至正式首单 / A11 前硬门；`core/contracts/cmd.py` 与六记录域现行体未落地 §2.1 14 字段 `UnifiedFormalRecordHeader`、`record_source` 与 `is_cmd_effective`）。
- **硬门 2（待正式独立审批）**：正式环境 DDL、正式初始化与正式首单（`U10`）另批；`IF-01`–`IF-11` 工程提案尚未合入冻结 M09/M10/M11/M12/M14 合同；`DEV-REG-12/18/22/29/30/31R` 六项仍待开发修正与独立验收。
- **CMD 部分准备结论**：`SAMPLES_AND_GAPS_REGISTERED_HARD_GATE_OPEN`；**正式判定 A11 = `NOT_RUN`**。

---

## 三、A11 · 五模块（M02 / M05 / M09 / M10 / M12）样本逐模块登记表

> 每模块严格按冻结 Contract 登记：① 真实固定输入样本与原文锚点、② 预期输出与金向量摘要、③ 至少一个反例、④ 失败影响范围、⑤ 权限与副作用断言、⑥ 诚实缺口与边界。**正式判定全部恒为 `NOT_RUN`。**

### 3.1 M02 全市场环境分析（`RC-04`）

- **冻结原件**：`04-Contracts/AP-PHASE1A-M02-CONTRACT-v0.1.md`（Contract v0.3，`60a14ed`，702 行，SHA `a88a33d1…`）＋ `03-Design/AP-PHASE1A-M02-FULL-MARKET-ENVIRONMENT-DETAILED-DESIGN-v0.1.md`（v0.4，`9f83e7b`，388 行，SHA `c152068b…`）。
- **真实样本与锚点原文（`trade_date = 2026-12-03`，引 Contract §4.5 & §6.2 `T-M02-00`–`T-M02-05`，已于 5432 SELECT-only 复核一致）**：
  - **E01 指数基准（`1:000001`，`index_daily_kline` `akshare`）**：`open = 3657.994`、`high = 3673.763`、`low = 3649.466`、`close = 3664.021`（单位 `index-point`，`VALID`）；`volume_raw = 44298364200`（`unit="UNKNOWN"`, `reason="VOLUME_UNIT_UNKNOWN"`）；`pre_close / pct_chg / amount_yuan` 均为 `None`（`BLOCKED`）；`ma20_position = None`（`BLOCKED`, `M02_M03_UNAVAILABLE`）。
  - **E02 广度 & E05 亏钱效应（`stock_daily_snapshot` `tushare`，5,576 股共享单次 `compute_breadth`）**：`advance=3534`、`decline=1866`、`flat=176`、`unknown=0`、`big_loss_count=117`、`loss_effect_ratio=None (BLOCKED)`、`scope_complete=False`（`GAP-M02-02` 未获权威全市场成员集，封顶 `PARTIAL`）。
  - **E08 资金（`stock_fund_flow_daily` `tushare/moneyflow/order_size_flow`）**：5,166 行有效，合计 `tushare_large_net_total_yuan = -24728938400.00`；`f10_status = SOURCE_RETIRED`（绝不判 `FAILED`）；`index_turnover_status = BLOCKED`、`stock_agg_turnover_status = BLOCKED`、`capital_confluence_status = NOT_EVALUABLE`。
  - **合同金向量（§4.5 `M02-DIGEST-v2`）**：`trade_date=2026-12-03`、`cutoff_at=2026-12-03T08:00:00.000000Z`、`composite_status=PARTIAL`、`digest_publish_eligibility=PUBLISHABLE_WITH_LIMITS`、6 项标准 `deferred_gaps`，规范 SHA-256 = **`b18efef1948ea553c5a8a3aaa346567ad9b0f14372b26b638c40fe3743c351e2`**。
- **预期输出**：
  - 严格 PIT 实库端到端（`T-M02-00`，默认 `strict_pit=True` 对现有 M01 `CURRENT_READ` / `PIT_REJECTED`）：4 项 `CORE_GATE` 全 fail-closed 落 `UNKNOWN`，`composite_status = UNKNOWN`、`publish_eligibility = WITHHELD`、`result_usage = AUDIT_RECORD_ONLY`，诊断含 `M02_ALL_CORE_UNAVAILABLE` + `M02_PIT_UNPROVEN`。
  - 确定性重跑（`T-M02-05` / `U-M02-10a`）：换 `run_id` 与 `+08:00`/`Z` 时区写法，`content_digest` 逐字节一致。
- **反例（≥1 项，引 Contract §6.1–§6.2）**：
  1. `T-M02-00` / `U-M02-07d`：传入未授权 `strict_pit=False` → 短路 `composite is None`、`audit_record.failure_code == "M02_CURRENT_READ_NOT_AUTHORIZED"`、`m01/m12` 零调用；naive `cutoff_at` → `M02_INVALID_CUTOFF`。
  2. `U-M02-08a`：M12 保存失败或 `echoed_content_digest != composite.content_digest` → `save_status = SAVE_FAILED`、`publish_eligibility = NOT_PUBLISHED`、`pinned_version_ref = None`，不篡改 `composite_status`、`digest_publish_eligibility` 与 `content_digest`。
  3. `U-M02-14`：`scope_complete=False` 时 `E02/E05/E08` 最高封顶 `PARTIAL`，`tushare_scope_missing_stock_count is None`（严禁填 `0`）。
- **失败影响范围**：
  - 6 项 `OUT_OF_PHASE1A_GATE`（`CORE_STOCKS` / `E03.LIMIT_ECOLOGY` / `E04.RELAY` / `E05.LOSS_RATIO` / `E08.TURNOVER` / `PERSISTENCE`）原样进 `deferred_gaps` 且不进 6×6 矩阵；条件增强 `MA20=FAILED` 仅影响 `E01`（`L4=PARTIAL`），不升格综合 `FAILED`；单一 `CORE_GATE` 技术故障（`U-M02-02c`）传播 `L4=FAILED / WITHHELD`。
- **权限与副作用断言**：
  - 仅经 `M01ReadPort` 只读与 `M12HandoverPort` 单向只增交付 `RW`（绝无撤销/删除/覆写接口，A-14 不撤销）；禁止写 ATA、禁止调 `CMD`、禁止写 `OP`/`WR`、禁止在 M02 内触发或伪造 M13 报告；`public` 六项为 `0`。
- **缺口与结论**：受 `GAP-M02-01`（Phase 1A `CURRENT_READ` vs 严格 PIT 裁定）与 `GAP-M02-02`（`Scope.ALL` 全市场成员证据）约束。准备结论：`REGISTERED`；**正式判定 A11(M02) = `NOT_RUN`**。

### 3.2 M05 热点候选发现（`RC-07a`）

- **冻结原件**：`04-Contracts/AP-PHASE1A-M05-CONTRACT-v0.1.md`（Contract v0.1.2，`f13b953`，438 行，SHA `b18b0489…`）＋ `03-Design/AP-PHASE1A-M05-DETAILED-DESIGN-v0.1.md`（v0.1.2，`73b4fec`，280 行，SHA `3df5a1e8…`）。
- **真实样本与锚点原文（`trade_date = 2026-12-03`，引 Contract §4.2 & §6.2 与阶段 1 实证）**：
  - **合同金向量（§4.2 `M05-DIGEST-v1`）**：`trade_date=2026-12-03`、`cutoff_at=2026-12-03T16:00:00+08:00`（UTC `08:00:00.000000Z`）、`candidate_set_version="m05-20261203-v1"`、`hotspot_batch_id="hot-20261203-01"`、`read_semantics="CURRENT_READ"`、`artifact_status="PARTIAL"`、`digest_publish_eligibility="PUBLISHABLE_WITH_LIMITS"`；2 条候选（`1` 含 `["1","2"]` 经 `INC-001` 判 `FIRST_TIME`；`129` 判 `LIVE_EXISTING` 复用 `"ML-2026-001"`）+ 1 条未归属 `"999999"`（`UNKNOWN`）；规范前镜像精确 **1,919** 字节，SHA-256 = **`826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9`**。
  - **真实库热点与目录锚点（`2026-12-03`，5432 实测）**：热点凭据 `snapshot_agg:2026-12-03:166`（913 行，`status=ok`，`affected_rows=913`）；官方 L1 目录 `phase_d_20261029`（778 行，`official_root_catalog_v1` SHA `dcfff4eb4f57044eb4a6f3ad2f1b499ac57eba543f99b23624fb77e935c93682`）；分类边集受 `RUN_BOUND` 漂移影响（阶段 1 2026-12-12 实测 8,795 行归根 818 COMPLETE / 95 UNKNOWN / 772 根，本次 2026-12-24 实测 **8,807** 行，SHA `43ea352528b960c7f182b09116de77aa73d5cc4506377a05056de14dc66d907e`，`RUN_BOUND_SNAPSHOT_NOT_PUBLICATION`；**不拿旧锚点硬套本次快照**）。
- **预期输出**：
  - 按 `FIRST_TIME / HISTORICAL_RESTART / LIVE_EXISTING / BLOCKED` 24 格穷尽分类，`downstream_dispatch_eligibility` 强绑定（`ELIGIBLE_FOR_EVALUATION` / `SKIPPED_LIVE_EXISTING` / `STOPPED_BLOCKED`）；`read_semantics` 恒 `"CURRENT_READ"`；确定性重跑（`U-M05-10` / `T-M05-03`）`content_digest` 逐字节一致。
- **反例（≥1 项，引 Contract §6.1–§6.2）**：
  1. `U-M05-01` / `T-M05-01`：缺少官方热点批次凭证 → `BLOCKED (M05_HOTSPOT_PORT_BLOCKED)`；输入禁止源 `AP-R38 / AP-R39a / AP-R39b` → `BLOCKED (M05_HOTSPOT_SOURCE_FORBIDDEN)`。
  2. `U-M05-04` / `U-M05-05`：大聚小 / 名称相似 / 股票重叠并入仅拒该次并入并保留原合法 L1 候选；循环涵盖或多重无唯一归属涵盖仅隔离受影响候选为候选级 `BLOCKED`（有余留合法候选时整批 `PARTIAL`，全隔离时整批 `BLOCKED`）。
  3. `U-M05-06`：代表 Root 读 M12 返回 `FAILED` / 抛异常 → 候选 `BLOCKED` 且整批 `artifact_status = FAILED`、`job_status = FAILED`、`publish_eligibility = WITHHELD`（绝不降级 `PARTIAL`）；`echoed_m12_snapshot_version` 冲突 → 候选 `BLOCKED`。
  4. `U-M05-08`：分析师合并试图原地覆写 `v1` → 批次级 `BLOCKED (M05_ANALYST_MERGE_OVERWRITE_DENIED)`。
- **失败影响范围**：
  - 单条热点无 L1 实体落行级 `UNKNOWN`（不拉倒其余合法热点）；非代表成员 Root 诊断读失败仅落 `member_identity_diagnostics`（不改代表四态）；M01 `FAILED` 整批终止（`candidate_set is None`，永不判 `NOT_EVALUABLE`）；M04 或代表 M12 技术 `FAILED` 向上传播批次 `FAILED / WITHHELD`。
- **权限与副作用断言**：
  - 仅经 `M01HotspotReadPort`、`M04RootMapPort`、`M12HistoryIdentityPort` 只读消费，经 `M12CandidateHandoverPort` 单向只增写 `RW`；严禁直连 ATA/PG/Redis、严禁读复盘新闻/韭研归因、严禁写 Registry/Live/Scope 正式台账；`public` 六项为 `0`。
- **缺口与结论**：阶段 1 历史实证基于内部 RS-05 锚（非正式 CMD 历史），正式 M12 历史身份端口及 `InclusionRule` 权威涵盖表（Contract §7 #2）尚待冻结。准备结论：`REGISTERED`；**正式判定 A11(M05) = `NOT_RUN`**。

### 3.3 M09 主线周期状态研究与退潮专项（`RC-09 / RC-10 / RC-11`）

- **冻结原件**：`04-Contracts/AP-PHASE1A-M09-CONTRACT-v0.1.md`（Contract v0.1.1，`84deafb`，1,449 行，SHA `510ccc61…`）＋ `03-Design/AP-PHASE1A-M09-DETAILED-DESIGN-v0.1.md`（v0.1.1，`347ee1d`，689 行，SHA `6b4adeee…`）＋ CMD 冻结设计附录 A（L7419–7451）与 CMD Contract §6.4。
- **真实样本与锚点原文（`trade_date = 2026-12-03`，引 Contract §4.2 & §6.2）**：
  - **合同金向量 `GV-1`（`E1_SINGLE_CYCLE`）**：`study_version="m09-e1-20261203-ML-2026-001-v1"`、`upward_breadth="0.7"`、`tushare_large_net_yuan="125000000.5"`、`f10_source_status="SOURCE_RETIRED"`、先验龙头 `"600001.SH"`（`OLD_LEADER_VALID`）、合法无中军（`NO_FORMAL_ZHONGJUN`）、隔离未确认候选 `["600519.SH"]`（`not_formal_role_anchor=true`）、M06/M07 未提供且零重评、因 `DF-06b` 未提供与 `OPEN-M09-01/05/06/07/08` 未冻结落 `artifact_status="NOT_EVALUABLE"` / `digest_publish_eligibility="WITHHELD"`；规范前镜像精确 **4,460** 字节，SHA-256 = **`d0b7a2542a6b50b83d7802c789e91437b934dd381052eb00ed2bde5269fd49a5`**。
  - **合同金向量 `GV-2`（`E4_FADE_R2`）**：`study_version="m09-e4-20261203-ML-2026-001-v1"`、可靠覆盖 10/10、真实跌停 6/10（原始精确整数交叉相乘 `2 * 6 >= 10` 命中，展示 `limit_down_ratio="0.6"`）、主线大面 8/10、涨停 0 家（`zero_limit_up_fact=true`, `loss_to_limit_up_ratio=null`）→ `r2_signal_layer="OBSERVATION_SIGNAL_EXTREME_GE_50PCT_AWAITING_TONY"`、`direct_candidate_eligible=false`、`candidate_confirmation_authority="OWNER_TONY_REQUIRED"`、`artifact_status="PARTIAL"`、`digest_publish_eligibility="PUBLISHABLE_WITH_LIMITS"`、`formal_fade_confirmed=false`、`live_exit_applied=false`；规范前镜像精确 **2,803** 字节，SHA-256 = **`9e1d4868d2cb3ed5e7dba1de8811ba01dedeabb3628020fa5a031a9e535c5e7a`**。
  - **实库 `T-M09-01`（`2026-12-03`）**：直连只读 `stock_data_test` A 类事实留痕，因 `DF-07` / `DF-06b` / `M03 RC-03.3/03.4` / `OPEN-M09-*` 未就绪/未冻结，五入口 `E1–E5` 均确定性 fail-closed。
- **★ 关键不对称如实呈现：M09 `BLOCKED` 保存但不可读回（严禁静默放宽）**：
  - **原件依据**：CMD 冻结设计附录 A（L7419–7451）、CMD Contract §6.4（`U11`）、M12 Contract §5.1 / `M12-T07` 及现行代码 `engines/support_engine/m12_collaboration.py` L2794–2810。
  - **不对称事实**：当 M09 `E1` 缺少 `RC-08a` 引用（`evidence_layer.m10_pre_pinned_version_ref` 为空 / `None`）时，保存侧可合法落盘为已保存的非有效审计产物（`save_status = SAVED`、`artifact_status = BLOCKED`、`publish_eligibility = WITHHELD`）；而正常 M12 固定读口（`read_pinned_asset`）强制要求 `consumed_rc08a_pinned_version_ref` 非空，缺失即返回 **`read_status = BLOCKED (M12_MISSING_REQUIRED_AUTH_META)`**（`payload_view = None`），且正常 M09 `E5` 历史序列包含此类 `BLOCKED` `E1` 时按现行规则整序列 **`BLOCKED`**。
  - **处置红线**：**绝不静默放宽正常消费门**；对该类已保存非有效资产的审计查阅仅允许经独立 `NonEffectiveAssetAuditView`（`usage_mode = AUDIT_READONLY`、`forward_consumable = False`、原样保留 `original_artifact_status` / `save_status` / `publish_eligibility` 绝不升级、要求专属审计主体权限与不可变访问审计、对应 `M09-A01`–`M09-A08`）；`GAP_SAVED_NON_EFFECTIVE_AUDIT` 最终分类保持 `U11` OPEN 待合同附录裁定。
- **反例（≥1 项，引 Contract §6.1 & 附录 A）**：
  1. `U-M09-01`：非 Live 主线 / 注入昨日周期 / 旧退潮锁 / M10 后置 `RC-08b` / `STRICT_PIT` / 隐式 `latest` → `BLOCKED`。
  2. `U-M09-07`：精度边界 `499_999_999 / 1_000_000_000` 精确交叉相乘 `<` 判 `threshold_ge_50pct_hit == False`（禁以展示字符串 `"0.5"` 反推）；非法计数 → `BLOCKED (M09_R2_INVALID_COUNT_OR_DENOM)`；M02 对照故障时整体 `FAILED / WITHHELD` 但完整保留路径 A 已证 `>=50%` 观察证据（`R2-P1b`）。
  3. `U-M09-08`：路径 B 与 M02 口径标识不匹配 → `BLOCKED (M09_R2_BENCHMARK_BASIS_MISMATCH)`。
  4. `M09-A01 / A03 / A05 / A06`：缺 `RC-08a` 的 `E1` 正常门仍 `BLOCKED`、无审计权限 `BLOCKED`、审计视图入业务消费 `BLOCKED`、正常 `E5` 含 `BLOCKED` `E1` 整序列 `BLOCKED`。
- **失败影响范围**：五入口 `E1–E5` 物理独立；R1 × R2 互不否决且无 `E1` 风险轴前置；可选 M06/M07 缺失或绑定错配仅隔离信念层，不阻断 `E1` 核心；`E5` 夹心断档日仅中断连续计数，不误报今日读故障 `FAILED`。
- **权限与副作用断言**：显式固定版本只读 + 单向只增 `RW` 保存；零 `E2/E5 -> E1/E3/E4` 回写、零触发 M06/M07 重评、零调用 `AP-R6/AP-R11b` 领域 CMD、零写 Registry/Live/Scope/角色/池台账、`formal_fade_confirmed = False`、`live_exit_applied = False`；`public` 六项为 `0`。
- **缺口与结论**：`OPEN-M09-01..11` 与 `U11` 仍 OPEN；M09 `BLOCKED` 不对称如实保留。准备结论：`REGISTERED`；**正式判定 A11(M09) = `NOT_RUN`**。

### 3.4 M10 龙头与中军角色研究（`RC-08a / RC-08b` —— 仅登记研究形状，绝不冒充正式角色判定）

- **冻结原件**：`04-Contracts/AP-PHASE1A-M10-CONTRACT-v0.1.md`（Contract v0.1.1，`ef5f7f5`，1,084 行，SHA `78b5f9b2…`）＋ `03-Design/AP-PHASE1A-M10-DETAILED-DESIGN-v0.1.md`（v0.1.1，`3698415`，668 行，SHA `efa4c0d7…`）。
- **★ 研究层边界明示（绝不冒充正式角色判定）**：
  - M10 全程仅属研究层：`is_formal_role_ruling = False`、`formal_cmd_triggered = False`、`trading_advice_generated = False`、`backwrite_to_m09 = False`、`s_leg_invoked = False`；`E1` 恒 `role_adjudication_performed = False`；`E2` 五类角色候选建议仅履行 `AP-R6` 四动作第 1 动作（候选建议），**绝不构成正式龙头/中军判定或正式生效**。
- **真实样本与锚点原文（`trade_date = 2026-12-03`，引 Contract §4.2 & §6.2）**：
  - **合同金向量 `GV-1`（`E1_PRE_CYCLE_ROLE_FACTS`）**：`study_version="m10-e1-20261203-ML-2026-001-v1"`、T-1 先验锚（`same_day_t_cmd_excluded=true`, `snapshot_as_of_basis="T_MINUS_1_PRIOR_ANCHOR"`）：龙头 `"600001.SH"`（`cmd_applied_at=2026-12-02T11:15:00.000000Z`, `effective_from=2026-12-02`, `close=24.8, pct_chg=10, streak_count=4`）、合法无正式中军（`LEGALLY_NO_FORMAL_ANCHOR`）、高成交额成员 `"600519.SH"` 隔离于 `high_amount_members_perf`（`high_amount_not_zhongjun_identity=true`）、通道 B 隔离 1 条 `NOMINATED` 候选 `"600519.SH"`（`not_formal_role_anchor=true, formal_authority="NONE", auto_confirm_on_effective_date=false`）、因 `OPEN-M10-02` 峰值回看窗口未冻结落 `artifact_status="NOT_EVALUABLE"` / `digest_publish_eligibility="WITHHELD"`；规范前镜像精确 **5,307** 字节，SHA-256 = **`292c2baedac3f241d07db6d12bc1d975a08dd0c865eb3fd9f50d55e485333a4a`**。
  - **合同金向量 `GV-2`（`E2_POST_CYCLE_ROLE_STUDY`）**：`study_version="m10-e2-20261203-ML-2026-001-v1"`、显式双绑定 `rc08a_pinned_version_ref` 与 `m09_e1_pinned_version_ref` 且 `m09_e1_consumed_rc08a_pinned_version_ref` 精确匹配因果版本链、单角色独立路由、`bound_to_m09_sentiment_axis=false`、因 `OPEN-M10-01/03/04` 未冻结落 `NOT_EVALUABLE_RULE_TBD` / `WITHHELD`、`role_candidate_proposals=[]`；规范前镜像精确 **3,816** 字节，SHA-256 = **`e0394265a634d45e484349fb685b77aaa1ebcae8c1ea2189d350c74180f60bc5`**。
  - **实库 `T-M10-01`（`2026-12-03`）**：直连只读 `stock_data_test` A 类事实留痕，F10 恒 `SOURCE_RETIRED`，`DF-07` / M03 非 `SSE` / `RS-05` / M09 `E1` 未就绪致双入口确定性 fail-closed。
- **反例（≥1 项，引 Contract §6.1）**：
  1. `U-M10-04`：`AP-R13` 同主线 2 条有效正式龙头 → `BLOCKED (M10_AP_R13_DUPLICATE_LEADER_CONFLICT)`；误传 `contains_same_day_t_cmd_changes=True` 或非 `T_MINUS_1_PRIOR_ANCHOR` → `BLOCKED (M10_PRIOR_ROLE_BOUNDARY_VIOLATION)`；未生效确认记录（`cmd_applied_at is None` 或 `is_cmd_effective is not True`）被排除出类别 1。
  2. `U-M10-06`：`AP-R14b` 高度超越严格大于（5 板 vs 5 板 → `strictly_surpassed == False`）。
  3. `U-M10-08`：`.SZ` 非 `SSE` 个股 M03 `BLOCKED` 局部隔离且绝不自算均线；`rc5_below_ma10 == True` 绝不自动判角色失效或撤销。
  4. `U-M10-09`：`E2` 因果版本链错配（`m09_e1_consumed_rc08a_pinned_version_ref != rc08a_pinned_version_ref`）→ `BLOCKED (M10_E2_CAUSAL_VERSION_CHAIN_MISMATCH)`，零回调 M09、零自动重算。
  5. `U-M10-12b / U-M10-14`：任一子项 `UNKNOWN` 或规则 `TBD` 均抑制全部 `role_candidate_proposals == ()`。
- **失败影响范围**：`E1` 物理独立于 M09 与 `E2`；多主线独立隔离（`AP-R17b`）；`.SZ` 非 `SSE` M03 `BLOCKED` 局部隔离并保留 M01 事实；`E1` 通道 B 降级仅封顶 `PARTIAL` 不污染通道 A。
- **权限与副作用断言**：显式固定版本只读 + 单向只增 `RW` 保存；零调用领域 `CMD`、零回写 M09、零写 Registry/Live/Scope/正式角色/池台账、零生成买卖建议；`public` 六项为 `0`。
- **缺口与结论**：`OPEN-M10-01..10` 业务判据未冻结；本段仅登记研究形状，绝不冒充正式角色判定。准备结论：`REGISTERED`；**正式判定 A11(M10) = `NOT_RUN`**。

### 3.5 M12 整体模块协作与数据流底座（`RS-01`–`RS-05`）

- **冻结原件**：`04-Contracts/AP-PHASE1A-M12-CONTRACT-v0.1.md`（Contract v0.1，`f48e148`，1,194 行，SHA `4b7ecb56…`）＋ `03-Design/AP-PHASE1A-M12-DETAILED-DESIGN-v0.1.md`（v0.1.1，`f6dfa9f`，687 行，SHA `500a8d78…`）。
- **真实样本与锚点原文（`trade_date = 2026-12-03`，引 Contract §5.2 & §6.2）**：
  - **合同金向量 `M12-GV-01`（委派 `M05-DIGEST-v1`，1,919 字节）**：
    - 合法原始载荷 `P_orig` 摘要 `D_orig` = **`826a9b9fdc59fbd6a7e54db05070186faf12a9c00e21e3be6196a0e53b36e9f9`**；
    - 单字段改写衍生载荷 `P_tampered`（`resolved_mainline_id: "ML-2026-001" -> "ML-2026-999"`）真实摘要 `D_mod` = **`aa243e1df77c707e47833f078bbdcd7e6b195143c59bc99fd9aaff2b35534368`**；
    - 四步断言（同自然键 `"m05-20261203-v1"`）：① 首写 `(P_orig, D_orig)` → `KV1 SAVED (idempotent_reused=False)`；② 换 `run_id` 重交 `(P_orig, D_orig)` → `KV2 SAVED (idempotent_reused=True)`；③ 改内容交 `(P_tampered, D_mod)` → `KV3 SAVE_FAILED (M12_VERSION_CONFLICT)`；④ 改内容却沿用旧摘要 `(P_tampered, D_orig)` → `SA1 SAVE_FAILED (M12_DIGEST_PAYLOAD_MISMATCH)`。
  - **合同金向量 `M12-GV-02`（委派 `M03-DIGEST-v1`，`600519.SH`，`2026-12-03`，10,510 字节）**：`D_m03` = **`4dbde01ed94f8cc07614255875f6ff8d190895f00124a341943b31340645f399`**，验证多生产者独立摘要委派与回执摘要错配（`0*64` / 空白 `pinned_version_ref`）触发 `RC2 SAVE_FAILED / NOT_PUBLISHED / FAILED`。
- **预期输出**：
  - 100% 封闭 138 态（保存 15 + 固定读 10 + `RS-05` 截面 14 + `RS-05` 历史 `E1` 序列 18 + 单边交接 48 + `RS-05` 单边适配 8 + 整节点聚合 25）；每次公开读写/交接/聚合均落不可变 `AuditAccessRecord`（写审计失败 fail-closed 零数据透传）。
- **反例（≥1 项，引 Contract §6.2 `M12-T01`–`M12-T22`）**：
  1. `M12-T02`：同键改内容 → `M12_VERSION_CONFLICT`；改载荷沿用旧摘要 → `M12_DIGEST_PAYLOAD_MISMATCH`（旧版毫发无损）。
  2. `M12-T04`：空/空白/`"latest"` 引用 → `REQUEST_GUARD` 前置 `BLOCKED (M12_IMPLICIT_LATEST_FORBIDDEN)`，零查库。
  3. `M12-T05`：主体未获 H8 配给却请求自填 `consumer_allows_coexisting_ne_withheld_observe=True` → `AUTH_GUARD` 拒识 `HANDOVER_REJECT_BLOCKED (M12_PERMISSION_DENIED)` + 审计。
  4. `M12-T07`：缺失必备权威字段（含 M09 `E1` 缺 `consumed_rc08a_pinned_version_ref`）→ `BLOCKED (M12_MISSING_REQUIRED_AUTH_META)`，零默认回填。
  5. `M12-T11`：`execution_mode ∈ {READONLY_REPLAY, A04_FILE_VERIFICATION}` 发起任何正式库写 → `SAVE_FAILED (M12_READONLY_MODE_WRITE_DENIED)` + 审计；`CW`/`OP`/`WR` 跨写口越权 → `M12_PERMISSION_DENIED`。
  6. `M12-T13 / T14 / T16`：`AP-R50` 未授权按需读 → `M12_ON_DEMAND_PORT_CLOSED`；原始 SQL → `M12_RAW_SQL_FORBIDDEN`；未核证 12-04 种子 → `ST4 (M12_SEED_UNVERIFIED_OR_UNAPPROVED)`；经 M12 改写正式台账 → `M12_FORMAL_CMD_BOUNDARY_VIOLATION`。
- **失败影响范围**：无跨进程全局锁，并行无依赖分支互不阻塞（`M12-T08(a)`）；`verify_rs05_handover_edge` 独立适配 `RS-05 UNKNOWN`（不压成 `BLOCKED`），且绝不以通用 `ER2` 覆盖消费方局部非否决矩阵；审计落盘失败 fail-closed。
- **权限与副作用断言**：六路写口（`RW / CW / WR / OP / TMP / CMD`）严格主体隔离；M12 绝不实现、代理或隐式触发分域 `CMD`；隔离演练中 `alphapilot_m12.public` 六项恒 `0`（零正式 DDL/写入）。
- **缺口与结论**：Contract §6.1 层 2 正式 PG 验收状态为 `NOT_RUN`；`IF-09`/`IF-10`/`IF-11`（八域枚举与联合读扩展）尚未合入冻结 `core/contracts/m12.py`。准备结论：`REGISTERED`；**正式判定 A11(M12) = `NOT_RUN`**。

---

## 四、A11 汇总状态表

| 模块 / 部分 | 冻结原件可得性 | 真实样本 / 金向量 | 反例 / 失败范围 / 权限断言 | 特殊红线 / 缺口 | 准备结论 | 正式 A11 判定 |
| --- | --- | --- | --- | --- | --- | --- |
| **CMD** | 可得（v0.1 / v0.1.8） | 合法链 + 6 反例已登记 | 全覆盖 | **记录头本体硬门未完成（Tony 2026-12-20）**；`UB-09/18/15` 恒 `BLOCKED` | `REGISTERED_HARD_GATE_OPEN` | **`NOT_RUN`** |
| **M02** | 可得（v0.3 / v0.4） | `2026-12-03` 实库真值 + GV `b18efef1…` | 全覆盖 | `GAP-M02-01`（PIT）与 `GAP-M02-02`（全市场成员证据）待裁 | `REGISTERED` | **`NOT_RUN`** |
| **M05** | 可得（v0.1.2 / v0.1.2） | `2026-12-03` 热点/目录 + GV `826a9b9f…` | 全覆盖 | 边集 `RUN_BOUND` 漂移至 8,807；正式 M12 历史端口与涵盖规则表待冻 | `REGISTERED` | **`NOT_RUN`** |
| **M09** | 可得（v0.1.1 / v0.1.1 + 附录 A） | GV-1 `d0b7a254…` / GV-2 `9e1d4868…` + `T-M09-01` | 全覆盖 | **M09 `BLOCKED` 保存但不可读回不对称如实保留（不静默放宽，`U11` OPEN）** | `REGISTERED` | **`NOT_RUN`** |
| **M10** | 可得（v0.1.1 / v0.1.1） | GV-1 `292c2bae…` / GV-2 `e0394265…` + `T-M10-01` | 全覆盖 | **仅登记研究形状，绝不冒充正式角色判定**；`OPEN-M10-01..10` 未冻 | `REGISTERED` | **`NOT_RUN`** |
| **M12** | 可得（v0.1 / v0.1.1） | M12-GV-01 `826a9b9f…` / `aa243e1d…` + GV-02 `4dbde01e…` | 全覆盖 | 层 2 正式 PG 验收 `NOT_RUN`；`IF-09/10/11` 未合入冻结 M12 枚举 | `REGISTERED` | **`NOT_RUN`** |
