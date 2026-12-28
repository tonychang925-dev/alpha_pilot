# CMD §13.3 四域测试矩阵逐行登记（切片 2 修复轮必修第 11 项）

真源：冻结设计 §13.3（CMD-T01a–CMD-T36g2，共 111 行，设计文件 SHA-256 fb0f4404…，行 6577–6692）。本登记只做覆盖归类，不改变设计矩阵的执行状态：矩阵行在设计侧仍全为 NOT_RUN；「可达已覆盖」指已有探针/测试固化证据（注明标签），不等于设计验收通过。正式判定恒 NOT_RUN。

汇总：可达已覆盖 28 行；可达未覆盖 38 行；NOT_COVERED 45 行（逐行注 UB/纠错片/§6.9 依赖）。

| ID | 层级 | 唯一预期状态 | 落点章节 | 覆盖归类 | 证据/依赖 |
| --- | --- | --- | --- | --- | --- |
| CMD-T01a | 真库事务 | `APPLIED` | §2.5.2、§14.1 | 可达已覆盖 | 切片 2 探针 slice2-establish-applied（隔离形 ESTABLISH APPLIED） |
| CMD-T01b | 真库事务 | `BLOCKED` | §2.5.2、§14.1 | 可达未覆盖 | 正式环境 ESTABLISH 未演练（正式判定恒 NOT_RUN） |
| CMD-T02a1 | 真库事务 | `APPLIED` | §2.5.2、§14.1 | 可达已覆盖 | 切片 2 探针 slice2-restart-applied（退潮退出后同集重启） |
| CMD-T02a2 | 真库事务 | `APPLIED` | §2.5.2、§14.1 | 可达未覆盖 | 非退潮退出后重启形未固化（探针重启走退潮退出前置） |
| CMD-T02b | 真库事务 | `BLOCKED` | §14.1、§14.8 | 可达未覆盖 | 集外撤销字面值目标的 RESTART 拒识形未固化 |
| CMD-T02c | 真库事务 | `BLOCKED` | §14.1、§14.8 | 可达未覆盖 | 集外退市字面值目标的 RESTART 拒识形未固化 |
| CMD-T02d | 真库事务 | `APPLIED` | §2.5.2、§14.1 | 可达未覆盖 | 隔离新建身份 EXIT_LIVE 后同身份重启的全周期闭环形未固化 |
| CMD-T03 | 真库事务 | `BLOCKED` | §2.5.3、§3.1、§4.4.2、§10.7.1 | 可达已覆盖 | 切片 1 探针 CMD-T03 四入口之审核确认入口 |
| CMD-T03b | 真库事务 | `BLOCKED` | §3.1、§3.9.1、§4.4.2、§14.8 | 可达已覆盖 | 切片 1 探针 CMD-T03 四入口之批准 APPROVED 入口 |
| CMD-T03c | 真库事务 | `BLOCKED` | §3.1、§3.9.1、§4.4.2、§14.8 | 可达已覆盖 | 切片 1 探针 CMD-T03 四入口之否决 NOT_APPROVED 入口 |
| CMD-T03d | 真库事务 | `BLOCKED` | §2.5.3、§3.1、§5.4、§14.8 | 可达已覆盖 | 切片 1 探针 CMD-T03 四入口之执行入口 |
| CMD-T04 | 真库事务 | `BLOCKED` | §2.5.3、§3.1、§4.4.2、§10.7.1 | 可达已覆盖 | 切片 1 探针 CMD-T04 四入口之审核确认入口 |
| CMD-T04b | 真库事务 | `BLOCKED` | §3.1、§3.9.1、§4.4.2、§14.8 | 可达已覆盖 | 切片 1 探针 CMD-T04 四入口之批准 APPROVED 入口 |
| CMD-T04c | 真库事务 | `BLOCKED` | §3.1、§3.9.1、§4.4.2、§14.8 | 可达已覆盖 | 切片 1 探针 CMD-T04 四入口之否决 NOT_APPROVED 入口 |
| CMD-T04d | 真库事务 | `BLOCKED` | §2.5.3、§3.1、§5.4、§14.8 | 可达已覆盖 | 切片 1 探针 CMD-T04 四入口之执行入口 |
| CMD-T05a | 真库事务 | `BLOCKED` | §2.6.2、§14.2 | 可达已覆盖 | 切片 1 探针 CMD-T05a；切片 2 探针 slice2-ub09-blocked |
| CMD-T05b1 | 真库事务 | `APPLIED` | §2.6.1、§2.6.2 | 可达已覆盖 | 随 slice2-establish-applied 的 Scope 版本分配与绑定断言 |
| CMD-T05b2 | 真库事务 | `APPLIED` | §2.6.1、§2.6.2 | 可达已覆盖 | 随 slice2-restart-applied 的 Scope 版本分配与绑定断言 |
| CMD-T06a | 真库事务 | `APPLIED` | §2.7.1、§14.3 | 可达已覆盖 | 切片 2 探针 slice2-fade-applied |
| CMD-T06b | 真库事务 | `BLOCKED` | §2.7.1、§9.4.4 | 可达未覆盖 | M09 R2 资产直作 CONFIRM_FADE 输入的拒识形未固化 |
| CMD-T06c1 | 真库事务 | `R2_CANDIDATE_CONFIRMED_AWAITING_R1` | §2.7.1、§3.3.1、§4.4.1–§4.4.2、§9.4.4、§10.3–§10.7.1 | 可达已覆盖 | 切片 1 探针 R2 候选确认段（OWNER_CONFIRMED_R2_FADE_CANDIDATE 推进与零草稿断言） |
| CMD-T06c2 | 真库事务 | `BLOCKED` | §2.7.1、§9.4.4、§14.3 | 可达未覆盖 | R2 候选后跳过 R1 直提 CONFIRM_FADE/EXIT_LIVE 的拒识形未固化 |
| CMD-T07a | 真库事务 | `APPLIED` | §2.7.2、§2.13.2 | 可达已覆盖 | 切片 2 探针 slice2-exitlive-applied（退潮形 + LIVE_EXITED_POOL_PENDING 登记） |
| CMD-T07b | 真库事务 | `APPLIED` | §2.7.2、§14.3 | 可达未覆盖 | 非退潮无池段 EXIT_LIVE 形未固化（探针非退潮形带池段） |
| CMD-T07c | 真库事务 | `APPLIED` | §2.7.3、§2.10.3、§2.13.2、§5.0.3 | 可达已覆盖 | 切片 2 探针 slice2-exitlive-nonfade-applied（UB-14 同事务池退出） |
| CMD-T07d | 真库事务 | `BLOCKED` | §2.10.3、§14.6 | 可达未覆盖 | EXIT_POOL 冒用专用原因 EXIT_MAINLINE_NON_FADE_LIVE_EXIT 的拒识形未固化 |
| CMD-T08 | 真库事务 | `APPLIED` | §2.8.1、§14.4 | 可达已覆盖 | 切片 2 探针 slice2-annotate-applied |
| CMD-T09 | 真库事务 | `APPLIED` | §2.9.1、§14.5 | 可达已覆盖 | 切片 2 探针 slice2-appoint-applied |
| CMD-T09b | 真库事务 | `BLOCKED` | §2.9.4、§14.5 | 可达未覆盖 | UB-11 同周期再任命 BLOCKED 已于本轮调试实测（UB11_REAPPOINT_BLOCKED），未固化为探针标签 |
| CMD-T10a | 真库事务 | `APPLIED` | §2.9.3、§14.5 | 可达已覆盖 | 切片 2 探针 slice2-replace-applied（M01 日历真核 prev_trading_day） |
| CMD-T10b | 真库事务 | `BLOCKED` | §2.9.3 | 可达未覆盖 | business_effective_date <= old.valid_from 的 REPLACE 拒识形未固化（日历门已实现） |
| CMD-T10c | 真库事务 | `BLOCKED` | §2.9.3、§6.4.3 | 可达未覆盖 | 缺日历引用 REPLACE fail-closed 已实现（CALENDAR_REF_MISSING），探针未固化 |
| CMD-T11 | 真库事务 | `APPLIED` | §2.9.4、§14.5 | 可达已覆盖 | 切片 2 探针 slice2-revoke-applied |
| CMD-T12 | 真库事务 | `APPLIED` | §2.9.3、§9.6.4 | 可达已覆盖 | 切片 2 探针 slice2-normalend-applied |
| CMD-T13 | 真库事务 | `BLOCKED` | §2.9.4、§14.5 | 可达已覆盖 | 切片 2 探针 slice2-ub04-zhongjun-blocked |
| CMD-T13b | 真库事务 | `BLOCKED` | §2.9.4、§14.5 | 可达未覆盖 | 同 UB-04 门，仅 APPOINT 形固化；REPLACE 中军形未固化 |
| CMD-T13c | 真库事务 | `BLOCKED` | §2.9.4、§14.5 | 可达未覆盖 | 同 UB-04 门；REVOKE 中军形未固化 |
| CMD-T13d | 真库事务 | `BLOCKED` | §2.9.4、§14.5 | 可达未覆盖 | 同 UB-04 门；NORMAL_END 中军形未固化 |
| CMD-T14a1 | 真库事务 | `APPLIED` | §2.9.4 | 可达未覆盖 | 跨主线同股任命（M1）形未固化 |
| CMD-T14a2 | 真库事务 | `APPLIED` | §2.9.4 | 可达未覆盖 | 跨主线同股任命（M2 隔离）形未固化 |
| CMD-T14b1 | 真库事务 | `APPLIED` | §2.10.4 | 可达未覆盖 | 跨主线同股入池（M1）形未固化 |
| CMD-T14b2 | 真库事务 | `APPLIED` | §2.10.4 | 可达未覆盖 | 跨主线同股入池（M2 隔离）形未固化 |
| CMD-T15 | 真库事务 | `APPLIED` | §2.10.2、§5.4 | 可达已覆盖 | 切片 2 探针 slice2-admit-applied |
| CMD-T16a | 真库事务 | `APPLIED` | §2.10.3、§14.6 | 可达未覆盖 | 三项正式退出原因仅 FORMAL_FADE 形固化（slice2-exitpool-applied）；MA10_BREAK 形未固化 |
| CMD-T16b | 真库事务 | `BLOCKED` | §2.10.3、§14.6 | 可达未覆盖 | 禁用原因 EXIT_REVIEW_10D_EXPIRED 的拒识形未固化 |
| CMD-T17a | 未来条件/不可达 | `NOT_COVERED` | §2.10.2、§14.6 | NOT_COVERED | 依赖 UB-15（独立二连板入池 DTO 未定，入口恒 BLOCKED） |
| CMD-T17b | 真库事务 | `BLOCKED` | §2.10.2、§14.6 | 可达未覆盖 | 缺固定观察记录的 INDEPENDENT_TWO_BOARD 拒识形未单列固化 |
| CMD-T17c | 真库事务 | `BLOCKED` | §2.10.2、§3.5、§14.6 | 可达已覆盖 | 切片 2 探针 slice2-ub15-blocked（入口恒 BLOCKED） |
| CMD-T18 | 未来条件/不可达 | `NOT_COVERED` | §2.10.2、§2.10.4、§14.6 | NOT_COVERED | 依赖 UB-15 与 UB-13（独立二连板出池提案无从产出） |
| CMD-T19a | 真库事务 | `APPLIED` | §2.11.1、§2.11.2 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归切片 4 后独立纠错片（Mira 已裁，维持 fail-closed） |
| CMD-T19b | 真库事务 | `APPLIED` | §2.11.1、§2.11.2 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归切片 4 后独立纠错片（Mira 已裁，维持 fail-closed） |
| CMD-T20 | 真库事务 | `BLOCKED` | §2.12.1、§2.12.2 | 可达未覆盖 | catchup_locked 草稿拒识已覆盖（slice2-catchup-locked-refused）；已登记 CatchupPlan 的生产执行形未固化 |
| CMD-T21 | 真库事务 | `ANALYST_REJECTED` | §3.6、§10.7.1 | 可达已覆盖 | 切片 1 探针 CMD-T21 |
| CMD-T22 | 隔离一致性夹具 | `APPLIED` | §2.11.1、§14.7 | NOT_COVERED | CORRECT_FORMAL_HISTORY ADD_MISSING_OBJECT + 登记项 30 夹具未通，归独立纠错片 |
| CMD-T23 | 真库事务 | `APPLIED` | §2.2.6、§5.0.3 | 可达未覆盖 | 同日 ADMIT 后于 T-1 派生前 EXIT 的同日序形未固化 |
| CMD-T24a | 真库事务 | `APPLIED` | §3.1、§3.1.2、§5.0.1 | 可达未覆盖 | EstablishTargetKey 草稿形已由切片 1 探针矩阵段覆盖；锁内 EstablishKeyBindingRecord 落盘形未固化 |
| CMD-T24b | 真库事务 | `BLOCKED` | §3.1.2 | 可达未覆盖 | 非 ESTABLISH 误用 EstablishTargetKey 的草稿拒识形未固化 |
| CMD-T24c | 纯函数 | `BLOCKED` | §3.1.2 | 可达未覆盖 | 纯函数三键集交集负例未固化 |
| CMD-T24d | 真库事务 | `BLOCKED` | §3.1.2 | 可达未覆盖 | 错域预期键负例未固化 |
| CMD-T25 | 真库事务 | `BLOCKED` | §2.11.1、§14.7 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归独立纠错片 |
| CMD-T26 | 真库事务 | `APPLIED` | §2.11.1、§2.11.2 | NOT_COVERED | CommandGroup VOID_OBJECT 归独立纠错片（组执行维持 fail-closed） |
| CMD-T27 | 真库事务 | `APPLIED` | §2.11.1、§2.11.2 | NOT_COVERED | CommandGroup VOID_OBJECT 归独立纠错片 |
| CMD-T28 | 真库事务 | `APPLIED` | §2.11.1、§2.11.2 | NOT_COVERED | CommandGroup VOID_OBJECT 归独立纠错片 |
| CMD-T29a | 真库事务 | `BLOCKED` | §2.11.2、§6.11.4 | NOT_COVERED | CommandGroup 残缺冲正归独立纠错片 |
| CMD-T29b | 真库事务 | `BLOCKED` | §2.11.2、§6.11.4 | NOT_COVERED | CommandGroup 残缺冲正归独立纠错片 |
| CMD-T29c | 真库事务 | `BLOCKED` | §2.11.2、§6.11.4 | NOT_COVERED | CommandGroup 残缺冲正归独立纠错片 |
| CMD-T29d | 真库事务 | `BLOCKED` | §2.11.2、§6.11.4 | NOT_COVERED | CommandGroup VOID_OBJECT 归独立纠错片 |
| CMD-T29e | 未来条件/不可达 | `NOT_COVERED` | §2.11.2、§10.3 | NOT_COVERED | 设计自标前置不可构造（不可达），禁发明组内未来引用 |
| CMD-T29f | 真库事务 | `BLOCKED` | §2.11.2、§6.11.4 | NOT_COVERED | CommandGroup VOID_OBJECT 归独立纠错片 |
| CMD-T29g | 隔离一致性夹具 | `APPLIED` | §2.11.2、§2.13.2 | NOT_COVERED | 登记项 30 隔离一致性夹具未通，归独立纠错片 |
| CMD-T29h | 隔离一致性夹具 | `APPLIED` | §2.11.2、§2.13.2 | NOT_COVERED | 登记项 30 隔离一致性夹具未通，归独立纠错片 |
| CMD-T30 | 真库事务 | `BLOCKED` | §2.11.1、§2.11.2 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归独立纠错片 |
| CMD-T31a | 日历依赖真库 | `SUCCEEDED` | §2.14、§6.9 | NOT_COVERED | 依赖 §6.9 T-1 派生（待裁③：须在 A04/A11 验收前落地，排期见修复回执） |
| CMD-T31b | 日历依赖真库 | `SUCCEEDED` | §2.14、§6.9 | NOT_COVERED | 依赖 §6.9 T-1 派生（同 CMD-T31a 排期） |
| CMD-T31c | 真库事务 | `BLOCKED` | §2.14、§5.7.2 | 可达未覆盖 | 依赖 §6.9 派生落地后可达；NO_CHANGE_DERIVATION 拦截形未固化 |
| CMD-T31d | 真库事务 | `SUCCEEDED` | §2.14、§6.9 | NOT_COVERED | 依赖 §6.9 T-1 派生（同 CMD-T31a 排期） |
| CMD-T31e | 真库事务 | `SUCCEEDED` | §2.14、§6.9、§6.10 | NOT_COVERED | 依赖 §6.9 T-1 派生（同 CMD-T31a 排期） |
| CMD-T32a | 真库事务 | `SUCCEEDED` | §5.0.3、§6.10 | 可达未覆盖 | 基线池段投影同事务 INSERT 已实现（第 14 项）；探针基线 ACTIVE_POOL 为空集形，含 1 条活跃池段的初始化验证形未固化 |
| CMD-T32b | 未来条件/不可达 | `NOT_COVERED` | §5.0.3、§6.10、§14.6 | NOT_COVERED | 依赖 UB-13（基线无 CMD 时间恒 UNKNOWN，待正式首单逐行裁定） |
| CMD-T32c | 隔离一致性夹具 | `APPLIED` | §2.11.1、§2.14、§14.7 | NOT_COVERED | CORRECT_FORMAL_HISTORY REGISTRATION_REPAIR 归独立纠错片 |
| CMD-T32d | 真库事务 | `APPLIED` | §2.11.1、§5.0.3 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归独立纠错片 |
| CMD-T32e | 真库事务 | `BLOCKED` | §2.11.1、§14.7 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归独立纠错片 |
| CMD-T33 | 日历依赖真库 | `SUCCEEDED` | §5.4、§6.9 | NOT_COVERED | 依赖 §6.9 T-1 派生（同 CMD-T31a 排期） |
| CMD-T34a | 真库事务 | `BLOCKED` | §2.11.1、§14.7 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归独立纠错片 |
| CMD-T34b | 真库事务 | `BLOCKED` | §2.11.1、§14.7 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归独立纠错片 |
| CMD-T34c | 真库事务 | `BLOCKED` | §2.11.1、§14.7 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归独立纠错片 |
| CMD-T34d | 真库事务 | `BLOCKED` | §2.11.1、§2.10.3、§14.7 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归独立纠错片 |
| CMD-T34e | 真库事务 | `APPLIED` | §2.11.1、§3.3、§14.7 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归独立纠错片 |
| CMD-T34f | 隔离一致性夹具 | `APPLIED` | §2.11.1、§5.0.1、§14.7 | NOT_COVERED | 登记项 30 夹具未通，归独立纠错片 |
| CMD-T34g | 真库事务 | `BLOCKED` | §2.11.1、§14.7 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归独立纠错片 |
| CMD-T34h | 真库事务 | `BLOCKED` | §2.11.1、§14.7 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归独立纠错片 |
| CMD-T34i | 隔离一致性夹具 | `APPLIED` | §2.11.1、§2.14、§14.7 | NOT_COVERED | 登记项 30 夹具未通，归独立纠错片 |
| CMD-T35a | 真库事务 | `BLOCKED` | §3.1.3、§10.4 | 可达已覆盖 | 切片 2 探针 slice2-ub17-approve-blocked（Live 集子集重叠同形，基线 Live 腿） |
| CMD-T35b | 真库事务 | `BLOCKED` | §3.1.3、§3.9.1、§10.4 | 可达未覆盖 | 纯函数层已覆盖（test_cmd_slice2_contracts 的 approved-pending 用例判 HELD_UB17）；真库批准入口双道闸门形未固化 |
| CMD-T31f | 日历依赖真库 | `SUCCEEDED` | §2.14、§6.9 | NOT_COVERED | 依赖 §6.9 T-1 派生（同 CMD-T31a 排期） |
| CMD-T31g | 日历依赖真库 | `SUCCEEDED` | §2.14、§6.9 | NOT_COVERED | 依赖 §6.9 T-1 派生（同 CMD-T31a 排期） |
| CMD-T35c | 真库事务 | `BLOCKED` | §10.4、§14.1 | 可达未覆盖 | 同集 ESTABLISH 执行侧守卫已实现（ROOT_GRID_SAME_SET_USE_RESTART），真库形未固化 |
| CMD-T35d | 真库事务 | `BLOCKED` | §10.4、§14.1、附录 B.1 | 可达未覆盖 | UB-18 真子集形未固化（同门部分重叠形已固化于 slice2-ub18-held） |
| CMD-T35e | 真库事务 | `BLOCKED` | §10.4、§14.1、附录 B.1 | 可达未覆盖 | UB-18 真超集形未固化（同上） |
| CMD-T35f | 真库事务 | `BLOCKED` | §10.4、§14.1、附录 B.1 | 可达已覆盖 | 切片 2 探针 slice2-ub18-held（历史部分重叠 BLOCKED） |
| CMD-T36a | 真库事务 | `SUCCEEDED` | §3.11 TM-07b、§6.8.2 | NOT_COVERED | 依赖 §6.9 派生（同 CMD-T31a 排期） |
| CMD-T36b1 | 纯函数 | `BLOCKED` | §1.4.2 表 A1、§9.4.3 | 可达未覆盖 | 纯函数守卫解析集外字面值负例未固化 |
| CMD-T36b2 | 纯函数 | `BLOCKED` | §1.4.2 表 A1、§9.4.3 | 可达未覆盖 | 纯函数守卫解析跨命名空间负例未固化 |
| CMD-T36c | 真库事务 | `BLOCKED` | §2.11.1 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归独立纠错片 |
| CMD-T36d | 隔离一致性夹具 | `APPLIED` | §2.11.1、§5.0.1 | NOT_COVERED | 登记项 30 夹具未通，归独立纠错片 |
| CMD-T36d2 | 隔离一致性夹具 | `APPLIED` | §2.11.1、§5.0.1 | NOT_COVERED | 登记项 30 夹具未通，归独立纠错片 |
| CMD-T36e1 | 真库事务 | `BLOCKED` | §2.11.1 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归独立纠错片 |
| CMD-T36e2 | 真库事务 | `BLOCKED` | §2.11.1 | NOT_COVERED | CORRECT_FORMAL_HISTORY 归独立纠错片 |
| CMD-T36f | 纯函数 | `BLOCKED` | §2.11.1、§2.14 | NOT_COVERED | 基线遗漏补入明标待裁，归独立纠错片口径 |
| CMD-T36g1 | 真库事务 | `BLOCKED` | §2.14、§10.4 | 可达未覆盖 | 同门已由切片 1 探针 establish-gate 以无基线环境在批准入口固化（UNKNOWN_BLOCKED）；切片 2 执行入口形未固化 |
| CMD-T36g2 | 真库事务 | `BLOCKED` | §2.14、§10.4 | 可达未覆盖 | 历史真源缺失的 RESTART fail-closed 形未固化 |

## 硬门与登记观察（第十三轮残留第四批登记，Mira 7882421478 第 3 项 + 7882515475 登记观察）

- **记录头硬门（扩宽，Codex 第 2 轮 R2-01 子项 ①；第十三轮修复批次 7）**：记录头本体缺失为**全域**问题，不止任期两字段——§2.1 的 14 字段 `UnifiedFormalRecordHeader`（`record_provenance_kind` / `origin_command_id` / `origin_approval_ref` / `origin_cmd_applied_at` / `last_change_command_id` / `last_change_approval_ref` / `last_change_cmd_applied_at` / `cmd_applied_at` / `baseline_source_ref` / `baseline_source_digest` / `initialization_manifest_ref` / `record_source` / `is_cmd_effective` / `is_confirmed`）、`record_source`（§2.1.1 八值：`CMD_IDENTITY` / `CMD_SCOPE` / `CMD_ROLE` / `CMD_ROLE_CHANGE` / `CMD_POOL` / `CMD_FADE_CONFIRMATION` / `CMD_LIVE_EXIT` / `CMD_FORMAL_ANNOTATION`，其中 `CMD_ROLE_CHANGE` 为 `CMD_ROLE_CHANGE` 事件记录的唯一允许值）与 `is_cmd_effective`（§2.3.1 / §2.9.5）在六个记录域（REGISTRY_RECORD、SCOPE_RECORD、ROLE_TENURE、POOL_QUALIFICATION_RECORD、FADE_CONFIRMATION_EVENT 与 LIVE_EXIT_EVENT、MAINLINE_ANNOTATION）的现行体上均未落地，基线封闭键集甚至携带不了记录头；切片内以台账行 `cmd_applied_at` 经归约 `record_applied` 映射代行（代理戳），不以代理戳等价结案。**延期状态（批次 8 更正）**：Tony 已于 2026-12-20 20:18（北京时间）批准记录头本体延期（Mira #15 评论 7886633884 转报）——记录头本体正式设为**正式首单 / A11 验收前硬门**：记录头缺失**不再阻断切片 2 放行**，未补齐前不得正式首单、不得通过 A11，硬门不变；登记状态由「待 Owner 裁定」更新为「**Owner 已批准延期**」。批次 7 关于「无 Owner 裁定、Blocker 维持、切片 2 门不放行」的表述自本批起失效，不得再引用；G10 正文全形维持正式首单与 A11 硬门明示（读门不替代写侧义务）。另：本行原列的 14 字段名单与设计 §2.1 真名单几乎不重合、`record_source` 原记「五值」亦误，批次 8 已按 §2.1／§2.1.1 原文更正如上（7886681103 第 4 项）。
- **is_cmd_effective 硬门**：UB-12 第 ⑤ 项守卫 `is_cmd_effective` 的生成尚未落地（任期体无此字段），现行以 origin / last_change 两头应用戳门代行；与记录头本体同属 Owner 已批准延期项（见上行，Tony 2026-12-20 批准），延期期间不得以代行口径结案。
- **三域基线播种缺口（已关闭，批次 7；原登记「影响面：无」更正）**：归约函数 `_reduce` 原只播种 REGISTRY / LIVE_SCOPE / ACTIVE_POOL 三域基线，角色 / 退潮 / 标注三域基线漏播种（违 §2.14 七域 BaselineSource），且 FORMAL_FADE_CMD / FORMAL_ANNOTATION 两域连基线承载（注册形状）都没有。**原登记的影响表述「影响面：无」不成立，更正如下**：角色域为 fail-open 可达——基线活跃龙头对规划与截面不可见，可被重复任命，且可被派生成 VERIFIED_ABSENT 假证明；退潮 / 标注域为承载能力缺失（注册入口空 kind 集即拒，「已有基线可重复创建」在当时不可达，但承载一旦单独补齐而播种不补，重复创建即刻可达）。批次 7 已同批补齐：SAME_DAY 唯一角色基线播种（PRIOR 共享同一 role_baseline_id、不复制）、退潮 / 标注承载与播种（保留 provenance / 身份 / 有效期再叠未 VOID 事件），规划与截面消费同一完整归约；回归见 `tests/unit/test_cmd_slice2_r20.py`（基线活跃龙头在场 APPOINT 必 BLOCKED、无命令时基线段保留于截面、基线退潮可支撑合法 EXIT_LIVE）。命令腿 PRIOR 的无戳 UNKNOWN 分支在播种后仍为防御性 fail-closed 守卫（基线任期不带 `record_applied` 戳、其 T-1 槽位由初始化腿口径处理）；UB-13 在现行生产路径的实际落点为初始化腿两腿（第四批已改判，槽位 UNKNOWN + 冻结码 `BASELINE_CMD_TIME_UNAVAILABLE`）。
- **观察 O3（已关闭，批次 7）**：覆盖校验器原对 `records` 正文只验 `record_kind` 与对象键字段、对 `same_day_role_changes` 只验 `record_kind`，不验正文全形——原登记理由（校验器冻结职责为 §2.2.3 覆盖结构）已被 Codex 第 2 轮 R2-01 子项 ② 推翻：写侧校验义务源为 §2.1 / §2.3.4 封闭键集 + §2.2.3 C8「产出腿」条款，G10（读门）不替代写侧义务。批次 7 已在覆盖校验器写侧路径对 `records` / `historical_records` / `same_day_role_changes` 三腿逐条核封闭键集全等（`_SECTION_RECORD_BODY_KEYS`，含基线承载三 kind 与 ROLE_CHANGE_EVENT），缺字段 / 多余字段 / 未知 kind 一律拒绝；反例见 `tests/unit/test_cmd_slice2_r20.py`。值级语义（日期严格形等）仍由构造入口与基线值校验承担，口径不变。
- **观察 O4 余项（已关闭，批次 7）**：任期 `valid_from` 的严格 ISO 形已于第四批在覆盖校验器与基线值校验两处收口；REGISTRY 正文的 `valid_from` 原只有非空白守卫与类型守卫、未验严格 ISO 形——批次 7（R2-03）已统一收口：Registry `valid_from` 与非 Live `valid_to`、Scope `valid_from` 改统一严格 ISO 解析（`_iso_date_or_none`），核 `valid_from ≤ valid_to` 与 Scope `valid_from` 与批准业务日一致，畸形 / 缺席 / 假值整初始化事务带稳定码 BLOCKED；反例见 `tests/unit/test_cmd_slice2_r20.py`（not-a-date、假日历日、序反转、Scope 业务日不符四形红、干净形绿）。
- **TM-03 入口守卫（第四批补钉）**：未来业务日守卫（`FUTURE_BUSINESS_EFFECTIVE_DATE`）自第四批起由探针步 `slice2-fix17-tm03-future-business-date-blocked` 端到端钉住（删守卫即红，变异验证见第四批回执）；此前批次文案中「探针已端到端钉住」类表述不实，已在 r16 测试 docstring 一并更正。

## 第十三轮残留第五批（Mira 7883564378）

- **残留必修（已修）**：`record_applied` 戳元组元素为 None 时 fail-open——(None, None) / (None, 有戳) / (有戳, None) 三形任期曾全入 PRIOR records 成 VERIFIED_PRESENT、unknown 为空，绕过 UB-13（第四批的畸形戳守卫逐元素显式豁免 None）。收口按 Mira 二选一中的 BLOCKED 带码形：新增整元组校验 `_require_applied_stamp_tuple`，任一元素不可用（None、畸形串、naive 等）即以 `RECORD_APPLIED_STAMP_MALFORMED`（自选码，沿用第四批第 7 项）拒绝，元数不对或裸非元组值同拒、不再逃逸为裸 IndexError / TypeError。落点三处：PRIOR 任期腿、PRIOR registry origin 槽位门（元组缺席仍为基线合法无戳、只有在场元组受检）、section 戳复制（REGISTRY / LIVE_SCOPE / FADE / ANNOTATION 四域的 §2.4 规则 3 contains 派生入口）。反例见 `tests/unit/test_cmd_slice2_r18.py`：基线头 e221ccd2 上 11 红 / 5 对照绿，新头全绿。（计数更正，Mira 7884096217 细注：第五批回执曾记 10 红、漏计文档钉 `test_observations_registered_in_registry_doc` 一条——该钉在基线文档状态下同红，钉更强、仅计数表述更正；第六批亲跑复核 11 红逐条属实。）
- **裁认记录**：回滚版本 (revoked, ended) 双 None 口径经 Mira 7884096217 裁认接受、不构成残留——两戳为任期体互斥结束字段、非 `record_applied` 元组，冻结设计字段表定死其余须 None，双 None / 半 None 为唯一合法形；第五批回执列明待裁定的处置正确，双 None 合法形不受整元组门影响。
- **观察 1（登记）**：active 任期体带合形结束字段（aware 未来戳 + valid_to=None）现行被 section 与覆盖校验器放行——结束字段验形只验形状不验语义，未设「五字段全 None」守卫。理由：结束效力由 `_tenure_ended_by` 的合取判定在 valid_to 非空时把关，active 体的结束戳不参与任何现行判定；影响面：带未来结束戳的 active 体可入信封 records，其结束效力在 valid_to 仍为空时不被任何下游读取。是否增设五字段全 None 守卫，待后续轮次裁定。
- **观察 2（登记）**：attestation 的 domain 守卫缺位（`_require_attested_coverage` 不验 domain 字段，生产调用点恒传内部常量、外部不可达）；覆盖校验器对 coverage 其余字段值与 diagnostics code 的码形不验。理由：三处均为现行构造入口不产出坏形的形状/值面，扩展校验面涉及校验器冻结职责边界；影响面：仅手建坏形输入可达，无现行产出差异。是否扩展，待后续轮次裁定。
- **观察 3（登记）**：PRIOR 初始化腿 valid_from > prev 的任期以 `continue` 静默跳过、其槽位不在全集时由覆盖层派生 ABSENT；命令腿回滚版本 valid_from > prev 同形静默跳过（`effective["valid_from"] > prev_trade_date: continue`）。理由：T-1 全集按 §2.2.4 来源集定义，valid_from 晚于 T-1 的对象在 T-1 不存在，ABSENT 为定义内读法；影响面：无现行产出差异。是否改显式登记或 UNKNOWN，待后续轮次裁定。（第六批补记，Mira 7884096217 细注：同形 `continue` 实有三处——除本行已列的初始化腿与命令腿回滚后 `effective` 检查外，PRIOR 命令腿本体过滤 `body["valid_from"] > prev_trade_date: continue` 为第三处，第五批登记时未单列；三处同口径。）

## 第十三轮残留第六批（Mira 7884096217）

- **残留必修 1（已修）**：SAME_DAY `change_applied_at` 在场畸形静默排除——缺席 / None 已以 `SAME_DAY_CHANGE_APPLIED_STAMP_MISSING` BLOCKED，但垃圾串、无时区 ISO 串、无时区 datetime 对象、整数、date 对象、空串、字节串七形在场畸形经 `_local_date8` 返回 None 后与锚日不等、静默不入 `same_day_role_changes`、无码 fail-open，与缺席 BLOCKED 及畸形戳纪律不一致。收口：在场不可用即以 `SAME_DAY_CHANGE_APPLIED_STAMP_MALFORMED` BLOCKED（自选码——Mira 二选一中选定畸形码形，缺席码保持其无戳原义；测试中标明自选定并以码值钉死）。反例见 `tests/unit/test_cmd_slice2_r19.py`：基线头 40e2cdbf 上七形全红、新头全绿；缺席 / None 仍为缺席码、aware 当日戳仍入选、aware 他日戳仍静默排除（对照）。
- **残留必修 2（已修）**：回滚版本只验第一个非 None 戳——`_t_minus_1_tenure_body` 旧形优先读 revoked 戳，revoked 合形掩盖 ended 垃圾 / naive 戳；双戳皆 None 的版本带垃圾结束日期入选后被调用方五字段重置抹除；同坏体 valid_to 在场时却被在场验形拦截，两边不对称。收口：walk 对每个候选版本先以 `_validate_tenure_end_shapes` 在场全验（两结束戳、两结束日期与 valid_to），拒绝码为第四批自选码 `ROLE_TENURE_END_STAMP_MALFORMED` / `ROLE_TENURE_END_DATE_MALFORMED`，旧的第一戳畸形分支由验形器同口径吸收。双 None 合法形不受影响（裁认见第五批小节裁认记录）。反例见 `tests/unit/test_cmd_slice2_r19.py`：基线头 40e2cdbf 上四形全红（revoked 合形 + ended 垃圾戳、revoked 合形 + ended naive 戳、双 None + `ended_trade_date` 垃圾、双 None + `revoked_or_replaced_trade_date` 垃圾），新头全绿；双 None 创建形与双戳合形仍正常回滚入 records（对照）。
- **观察 4（登记）**：`_section_records_changed_on`（§2.4 规则 3 contains 派生）对 section 内 `record_applied_stamps` 不再验形，畸形戳经 `_local_date8` 返回 None 后读作「当日未变更」。理由：生产路径只接受 `_section_for_domain` 产出的 section，其戳复制已经整元组校验（第五批），现行不可达；影响面：仅手建 section 输入可达，无现行产出差异。是否给派生入口加验形，待后续轮次裁定。
- **观察 5（登记）**：`record_applied` / `change_applied_at` 容器为非 dict、或身份字段含不可哈希分量时，归约读点可逃逸为裸 TypeError / AttributeError（合成态；Mira 7884429123 细注：登记中一处读点实为 AttributeError、非裸 TypeError，与本观察同族并入本行表述）。理由：两映射均由归约自身构造、身份分量恒为可哈希值，现行构造入口不产出坏形；影响面：仅手建坏形输入可达，无现行产出差异。是否在归约入口加容器守卫，待后续轮次裁定。
- **观察 6（登记）**：双结束戳并存且双合形时，`_t_minus_1_tenure_body` 与合取结束判定均以 revoked 戳优先、不因双戳并存拒绝。理由：两戳同指同一结束写的应用时点时优先序不改变现行判定；Mira 注：并入第五批观察 1（结束字段语义）的待裁定范围。影响面：无现行产出差异。

## 第十三轮 Codex 第 2 轮必修批（修复批次 7，Mira 7885386117 更正合并版派单）

- **R2-01 子项 ② 写侧正文全形（已修）**：覆盖校验器写侧路径新增封闭键集全等核验（见观察 O3 关闭行）；G10 维持读门定位、不替代写侧义务。
- **R2-01 子项 ③ T-1 水位守卫（已修）**：初始化腿 PRIOR_ROLE_T_MINUS_1 / ACTIVE_POOL_T_MINUS_1 在截面生产时强制 `local_date_utc8(ledger_as_of) < trade_date`（§2.3.1 / TM-09a），违例整事务以 `T_MINUS_1_LEDGER_AS_OF_NOT_BEFORE_TRADE_DATE`（自选码：设计只给规则、未给字面码）BLOCKED；水位经 `register_initialization_baselines(ledger_as_of=...)` 由获准清单口径注入。（批次 8 更正两处：①本行原记「缺省仍为装配时钟」已失效——缺省自批次 8 起 fail-closed（`INITIALIZATION_LEDGER_AS_OF_REQUIRED`），且七域信封一律携带清单水位、另设装配时钟未来上界守卫，见批次 8 小节；②反例文件位置原记 `tests/unit/test_cmd_slice2_r20.py` 有误、应为 `tests/integration/test_cmd_slice2_r20_db.py`，本批顺带更正（7886550728 第 3 项细注）。）命令腿不设此守卫（其 T-1 信封 `ledger_as_of` 恒等于 `cmd_applied_at`、`trade_date` 恒为应用本地日，不等式按构造永不成立；命令腿 T-1 纪律在记录级 UB-12 门）。反例见 `tests/integration/test_cmd_slice2_r20_db.py`（同日 / 越日两形红、无截面落盘断言、干净形绿）。
- **R2-01 子项 ④ 命令腿枚举证明（已修）**：命令腿 VERIFIED 的固定来源改为**基线 attestation + 台账水位组合**（§2.2.2 / §2.2.5）：attested 键集与当前全集之差须被台账在水位前触及的对象键集完全覆盖，覆盖成立则 VERIFIED 且来源引用记组合形、摘要对当前全集重算；覆盖不成立降 UNKNOWN（引用与摘要丢弃）。初始化腿维持 attested 严格等式不变。反例见 `tests/unit/test_cmd_slice2_r20.py`（增长被台账覆盖 → VERIFIED + 组合引用；未被覆盖 → UNKNOWN）。（**批次 8 更正**：本项原触及集只读**本域**台账——§2.2.4 定死 Scope / 退潮 / 标注 / 角色四域的全集来源是身份台账 / companion 身份集，而 ESTABLISH 只在 REGISTRY 域写事件、在该四域不写本域事件，第二主线成立后四域全集增长永远无法被本域触及集解释、信封必降 UNKNOWN；批次 7 回执「未覆盖增长经生产入口不可达、登记已明示界限」的表述**撤回**。批次 8 已按 §2.2.4 将 REGISTRY 域台账事件投影并入触及集（Scope 取主线、退潮 / 标注取（主线，周期）、角色两域取（主线，周期）× 两槽位；池域全集来源为池台账本身、不投影），并收口降级后 ABSENT 项证据（不再引不覆盖该键的 attested ref、改引本截面版本）。反例见 `tests/integration/test_cmd_slice2_r21_db.py`（ESTABLISH 后 REPLACE / ANNOTATE / EXIT_LIVE 三命令的 SAME_DAY / ANNOTATION / FADE 信封 VERIFIED + 组合引用）与 `tests/unit/test_cmd_slice2_r21.py`（ABSENT 证据两态）。）
- **R2-01 子项 ① 记录头本体**：未实现——单列待 Owner 裁定候选（见记录头硬门扩宽行）；裁定前 Blocker 维持、切片 2 门不放行。
- **R2-02 三域播种（已修）**：见三域基线播种缺口关闭行（含原「影响面：无」更正）。
- **R2-03 基线日期严格校验（已修）**：见观察 O4 余项关闭行。
- **R2-04 命令期资产核验（已修）**：新增正式只读固定资产契约（隔离表按 (asset_ref, version_ref) 主键、只读端口；与枚举端口为不同契约、不复用）。Scope 成立 / 重启在草稿构建前核资产存在、成员集与 root_member_mapping_ref 一致、as-of/cutoff 与草稿一致、source_digest 按固定内容重算；基线 Scope 注册同步纳入同一核验（fail-closed）。CONFIRM_FADE 在版本绑定后核候选资产：`candidate_version_ref="latest"` 明禁（§2.7.1）、entry_kind=E3_FADE_R1、六项交接守卫逐项核验（资产类型 / entry_kind、direct_candidate_eligible is True、required_next_step、formal_fade_confirmed 与 live_exit_applied 均 False、mainline_id / live_snapshot_version / scope_version 与目标及父截面精确一致、candidate_digest 对原资产重算），缺失 / 不可读 / 不一致整命令 BLOCKED。反例见 `tests/unit/test_cmd_slice2_r20.py`。
- **表述细注更正（Mira 7884429123）**：第六批回执「r14–r17 合跑 229 条」系计数虚高——四文件合跑实测 **119 条**全绿，本批起以 119 为准；r19 文档钉已补钉观察 4–6 标题、第五批 11 红计数更正与观察 3 第三处 `continue`（`test_cmd_slice2_r19.py` 文档钉扩展）；观察 5 表述已并入 AttributeError 同族（见观察 5 行）。
- **待 Owner 裁定候选（本批单列，不自裁）**：①记录头本体延期（工作量与影响见批次 7 回执）；②退潮 / 标注承载延期——本批已选「承载与播种同批补齐」落地，本候选仅登记其若延期的影响供对照，不再待裁。

## 第十三轮批次 8（预审 7886550728 残留四项 + 补充派单 7886681103 四项）

- **原 1 · R2-01④ 组合证明跨域缺口（已修）**：见 R2-01 子项 ④ 行的批次 8 更正——触及集按 §2.2.4 并入 REGISTRY 域台账事件的跨域投影，ESTABLISH 后 SAME_DAY / ANNOTATION / FADE 三信封 VERIFIED + 组合引用（`tests/integration/test_cmd_slice2_r21_db.py`）；降级后 ABSENT 项证据改引本截面版本（`tests/unit/test_cmd_slice2_r21.py`，Minor 同步收口）。
- **原 2 · R2-02 退出查重与跨域配对（已修）**：`_plan_exit_live` 新增查重——基线已携带同周期 `LIVE_EXIT_EVENT` 时第二次 EXIT_LIVE 以 `LIVE_EXIT_ALREADY_PRESENT`（自选码）BLOCKED，不再静默替换基线退出事件，真库回归见 r21_db。同批收口以**注册期硬门**实现（非静默）：`_validate_baseline_cross_domain_pairing` 对 REGISTRY 基线周期集核验——SAME_DAY 任期与 FADE / ANNOTATION 记录的（主线，周期）必须配对（`BASELINE_RECORD_CYCLE_UNPAIRED`，自选码）、同槽至多一条活跃任期（`BASELINE_TENURE_DOUBLE_ACTIVE`，自选码），违例注册整批拒绝；三形反例见 r21_db。
- **原 3 · R2-04 成员字段畸形（已修）**：新增 `_scope_asset_member_ids`——成员字段须为字符串列表 / 元组或缺席，标量与字符串两形在摘要与集合比较之前以 `SCOPE_SOURCE_ASSET_UNREADABLE` 拒绝；单元两形反例与真库基线腿反例见 r21 两文件。登记反例文件位置更正见 T-1 水位守卫行。
- **原 4 · 非 T-1 五域信封时钟（已修，选「修正」路）**：`_produce_snapshot` 七域一律携带清单水位（删除原 T-1 两域条件与 `_now()` 铸造）；理由：五域全集来源是 companion / 清单快照、其 as-of 即清单水位，§2.3.1 清单口径本就要求派生水位取自获准清单，铸造装配时钟既无设计依据又使信封 as-of 不可复核。真库七域水位全等反例见 r21_db。
- **补 1 · 派生上下文播种基线任期（已修）**：`ledger_service` 派生上下文与 `_reduce` 同序播种基线任期（正文原样播种、`effective_from` 对齐、台账事件后覆盖），基线龙头 REPLACE_ROLE 真库回归 APPLIED；`_reduce` 三域基线种子畸形记录改 fail-closed、未知事件 kind 改 fail-closed（`INTERMEDIATE_STATE_REGISTRATION` 为设计内伴随事件、单列放行并注记）；持久化篡改回归见 r21_db。
- **补 2 · 六守卫负例与端口裸异常（已修）**：退潮六交接守卫逐项纯函数负例见 r21 单元（删守卫变异验证：删守卫 1、2 后对应负例转红）；Scope / 候选 / 基线三腿的端口抛错与摘要异常统一转 UNREADABLE 码族（`SCOPE_SOURCE_ASSET_UNREADABLE` / `FADE_CANDIDATE_ASSET_UNREADABLE`，基线腿为 `CmdContractError` 同码），不裸穿规划器；固定资产重复播种负例（主键拒绝、首版内容不变）见 r21_db。RESTART 腿与 ESTABLISH 腿共用同一 Scope 核验函数，负例在该共享函数层绑定、两腿同受约束。
- **补 3 · 水位缺省与未来上界（已修）**：注册入口水位缺省 fail-closed（`INITIALIZATION_LEDGER_AS_OF_REQUIRED`，自选码）、非感知水位带码拒绝（`INITIALIZATION_LEDGER_AS_OF_MALFORMED`，自选码）；INITIALIZATION 生产入口加装配时钟上界（§2.3.1 / TM-11：`LEDGER_AS_OF_AFTER_ASSEMBLY_CLOCK`，自选码），违例零落盘；反例见 r21_db。字符串水位与不可哈希 kind 两处裸异常已在注册器入口带码收口（原 4 附带项）。
- **补 4 · 记录头名单更正（已改）**：见记录头硬门扩宽行——14 字段按 §2.1 真名单更正、`record_source` 八值含 `CMD_ROLE_CHANGE`、状态按 Tony 2026-12-20 批准改「Owner 已批准延期」。
- **两摘要口径明示（Minor）**：`scope_asset_content_digest` 与 `fade_candidate_content_digest` 均为本切片**隔离期自定口径**（canonical 编码摘要；冻结设计未给源资产摘要算法），登记在此明示，不冒充设计口径；摘要均绑定登记在案的字段集，字段漂移即摘要不符拒绝。
- **记录头本体状态**：Owner 已批准延期（Tony 2026-12-20 20:18，#15 评论 7886633884）——正式首单 / A11 前硬门，不再阻断切片 2 放行；批次 7 小节「待 Owner 裁定候选 ①记录头本体延期」与「裁定前 Blocker 维持、切片 2 门不放行」表述自本批起失效。

## 第十三轮批次 9（批次 8 预审 7897914853 必修 1 项）

- **幽灵 ACTIVE_POOL 基线段配对（已修）**：批次 8 预审亲跑实证——`ACTIVE_POOL_T_MINUS_1` 基线段 `poolseg-b8a-ghost` 的 `qualification_key.domain_id`、`identity_cycle_id`、`registry_identity_ref` 全指向不存在身份时仍 REGISTERED 且 ACTIVE_POOL 信封 coverage=VERIFIED；根因是 `_validate_baseline_cross_domain_pairing` 只覆盖 SAME_DAY / FADE / ANNOTATION，未覆盖 ACTIVE_POOL。本批将配对守卫扩到 ACTIVE_POOL 基线段：MAINLINE 路径段的三腿必须配对——（domain_id，identity_cycle_id）须配 Registry 基线记录或历史条目（`BASELINE_POOL_IDENTITY_UNPAIRED`，自选码）、`registry_identity_ref` 须指向本次初始化注册的 REGISTRY_LIVE_IDENTITY 基线（`BASELINE_POOL_REGISTRY_REF_UNPAIRED`，自选码）、`scope_version_ref` 须配同周期 Scope 基线记录（`BASELINE_POOL_SCOPE_UNPAIRED`，自选码），违例注册整批拒绝、零落盘。非 MAINLINE 段（独立二连板路径不命名主线身份）与无结构化 MAINLINE 资格键的畸形记录仍归形状守卫，与此前一致。反例见 `tests/integration/test_cmd_slice2_r21_db.py` 的 `PoolPairingGuardDbTest`（幽灵段带码拒绝且零落盘、registry 引用未配对、scope 引用未配对、完整配对正例注册成功）；基线 `2371db4` 红对照：三幽灵例全红、正例绿。
- **数字口径补注（随批 Minor 第 1 项）**：本登记与各批回执中的全量 pytest 数字（如批次 8 的 920 passed / 117 skipped）均为**门控口径**——须在环境变量 `ALPHAPILOT_CMD_SLICE2_PROBE=1` 下运行，探针集成测试才真跑；无门控运行同一树时探针集成测试整批 skip，数字相应位移（批次 8 树无门控推算 899 passed / 138 skipped）。对账时先对口径、再对数字；下方机器块同为门控口径生成。

## 第十三轮批次 10（批次 9 复预审 7898563782 必修 1 项）

- **registry_identity_ref 腿真绑定（已修，选方案 1）**：批次 9 复预审亲跑实证——配对守卫 registry 腿只验形状（str＋前缀 `REGISTRY_LIVE_IDENTITY:`＋后缀非空），前缀合法幽灵形 `REGISTRY_LIVE_IDENTITY:cmd-test-ml-ghost` 与 `REGISTRY_LIVE_IDENTITY:v9-nonexistent` 均 REGISTERED 落盘；且正例夹具 ref=`REGISTRY_LIVE_IDENTITY:v0-baseline` 与本次注册实际生产的 Registry 快照版本 `REGISTRY_LIVE_IDENTITY:v1` 未配对，正例本身即未配对。本批按方案 1 真绑定（不选方案 2 形状守卫降格——与批次 8/9 回执宣称及配对守卫方向冲突）：配对集为本次初始化为 `REGISTRY_LIVE_IDENTITY` 域生产的快照版本单点集——注册器在守卫调用前按生产函数 `_produce_snapshot` 自身规则（revision＝既有版本行数＋1）算出期望版本传入守卫，守卫改精确等式比对，不等即 `BASELINE_POOL_REGISTRY_REF_UNPAIRED`（自选码不变）整批拒绝、零落盘。依据：冻结详细设计 §2.10.2（L962：`registry_identity_ref` 精确等于 companion `REGISTRY_LIVE_IDENTITY` 截面固定 `snapshot_version`）与入池载荷字段定义（L1942：与 §2.10.2 及 `companion_bindings` 精确一致、禁 `latest`）；入池命令腿同口径真配对（`REGISTRY_IDENTITY_REF_MISMATCH`）为既有先例。正例夹具修正为真配对值：r21_db `_pool_record` 默认 ref 改 `REGISTRY_LIVE_IDENTITY:v1`；探针同类未配对夹具一并修正——specs3 两段（`_seg_aaa`/`_seg_zzz`）、specs6/specs7 基线段由 `v0-baseline` 改 `v1`，`_pool_dup`/`_pool_flat`/`_pool_q6a` 三负例的 ref 由 `v0` 改 `v1`（使其各自隔离的缺陷——重复键／扁平形／重复资格键与未生效——仍是唯一拒因，不被 registry 腿抢先）。新增反例见 `tests/integration/test_cmd_slice2_r21_db.py` 的 `PoolPairingGuardDbTest` 两形（幽灵后缀形、未知版本形，均带码拒绝＋`snapshot_version_registry` 与 `snapshot_production_registration` 双表零落盘亲核）；基线 `1b50d8f` 红对照：仅回退生产文件时两新反例转红（未抛拒绝、被注册）、正例绿；新头全绿。

## 第十三轮批次 11（Codex 审计第 3 轮 7901127969 唯一 Blocker B3-01 ＋ 补充亲跑证据 7901158573）

- **ACTIVE_POOL 基线段自身日期与必填字段语义守卫（已修）**：第 3 轮审计亲跑实证——`ACTIVE_POOL_T_MINUS_1` 基线记录自身缺 T-1 日期及必填字段语义守卫，entry 为 not-a-date／与 trade_date 同日／未来日、admitted 不等、origin 空白均 ACCEPTED 且进 VERIFIED_PRESENT，可形成伪造的在池段；根因是 `_validate_baseline_body_values` 的 POOL 分支只核 `qualification_key` 四字段与 `is_effective`。本批在同分支内按冻结详细设计 §2.10.2（字段表 L949–975）逐字段补齐：`qualification_segment_id` 非空非空白字符串（`BASELINE_POOL_SEGMENT_ID_BLANK`）；`previous_qualification_segment_id` 为 None 或非空非空白固定引用（`BASELINE_POOL_PREVIOUS_SEGMENT_ID_INVALID`）；`entry_trade_date` 严格 ISO（`BASELINE_POOL_ENTRY_DATE_INVALID`）；`business_date`（＝初始化 `trade_date`，注册入口已贯通）缺席或非 ISO 时 fail-closed、不许跳过日期序核验（`BASELINE_POOL_BUSINESS_DATE_MISSING`）；`entry_trade_date` 严格小于初始化 `trade_date`（`BASELINE_POOL_ENTRY_DATE_NOT_BEFORE_TRADE_DATE`）；`admitted_trade_date` 严格 ISO（`BASELINE_POOL_ADMITTED_DATE_INVALID`）且与 entry 精确相等（`BASELINE_POOL_ADMITTED_DATE_MISMATCH`）；`origin_attribution` 非空非空白（`BASELINE_POOL_ORIGIN_ATTRIBUTION_BLANK`）；domain 分形必填／须 None 一并核全——MAINLINE 段 `related_observation_ref` 须 None 且 companion 三 ref（`scope_version_ref`／`identity_cycle_id`／`registry_identity_ref`）须非空非空白，独立二连板段 `related_observation_ref` 须非空非空白且三 ref 须 None（`BASELINE_POOL_OBSERVATION_REF_FRACTAL`／`BASELINE_POOL_COMPANION_REF_FRACTAL`）。十码均为自选码（冻结文本无字面值）；分形腿只核存在与形状，配对语义仍归跨域配对守卫、不重复放宽。反例见 `tests/unit/test_cmd_slice2_r21.py` 的 `PoolBodyDateGuardTest`（27 例：Mira 亲跑 13 坏变体＋ `qualification_segment_id` 空白＋扩展形，逐一断言带码拒绝、正例双形不误杀）与 `tests/integration/test_cmd_slice2_r21_db.py` 的 `PoolBodyDateGuardDbTest`（12 例：真库注册整批拒绝＋ ACTIVE_POOL 注册表／信封表／生产注册表／投影表四表零落盘＋ public 快照前后不变）；基线 `8ccff1c` 红对照：仅回退生产文件时 unit 24 拒例全红（3 正例保持绿）、DB 12 例全红。
- **夹具修正（如实登记）**：① `tests/unit/test_cmd_slice2_contracts.py` 三个批次 6 池形状测试补传 `business_date="2026-12-18"`——值守卫对 `business_date` 缺席 fail-closed 后，无日期上下文的旧调用形不再成立；夹具 entry 2026-12-17 严格小于 2026-12-18，三测试各自隔离缺陷（重复资格键／未生效／正例通过）不变。② 探针五处基线池夹具 entry／admitted 由 2026-12-17 改 2026-12-16（`_pool_dup`、`_pool_q6a`（含派生的 `_pool_q6b`／`_pool_q6c`）、`_seg_aaa`／`_seg_zzz`、`_seg6_base`；各自场景初始化 `trade_date` 均为 2026-12-17，隔离缺陷与排序陷阱不变，specs3 两段 entry 仍相等）。`_pool_flat`（闭集检查先于值守卫拒绝）未动。
- **未决（待 Mira 裁定，本批未擅自处理）**：探针 fix7 环境基线段 `_seg7_base` 的 `entry_trade_date=2026-12-18` 按其场景设计（7865403430 组 1）等于该环境账本命令的 admission 日期——同日 churn 下与账本段形成 entry 日期平局、按统一平局规则取后插入的账本段为 previous；该日期与其初始化 `trade_date=2026-12-17` 结构性冲突（entry 须等于未来命令的 admission 日，恒大于初始化日，无日期平移可两全）。新守卫在该环境注册步以 `BASELINE_POOL_ENTRY_DATE_NOT_BEFORE_TRADE_DATE` 拒绝，探针自该步起未继续执行（fix7 后续步与读回本批未验，探针步数无新证据）。该场景的重构或守卫口径裁定超出本批定点范围，待 Mira 裁定；裁定前全量门控实测为 963 passed／117 skipped／567 subtests／2 failed（失败为探针该步与下方机器块陈旧两项），机器计数块因生成器对探针失败按其纪律拒绝盖章而未再生成，块内仍为批次 10 口径（head `da1a93777c7c…`、收集 1043；本批实测收集 1082）。

## 第十三轮批次 12（批次 11 预审 7901989902 定点收尾）

- **fix7 平局场景合法重构（已修，批次 11 未决项销账）**：Mira 裁定（7901989902）守卫不让步、场景重构——冻结 §2.10.2 明文 entry 须严格小于初始化 trade_date，fix7 基线段 `_seg7_base` 的 entry=2026-12-18 对初始化日 2026-12-17 本就是非法基线、正是 B3-01 缺口本身；且合法数据下基线段（entry 恒小于初始化日）与账本段（entry 恒为初始化后命令日）entry 平局不可达，该平局形无需保留。本批只改探针 `runtime/cmd_slice2_probe.py`：基线段 entry／admitted 改 2026-12-16（严格小于初始化日）；统一平局规则（entry 最大、后插入胜）改以同日账本双段平局合法构造覆盖——exit 基线段后 admit 第一账本段（entry 2026-12-18）→exit→admit 第二账本段（entry 同为 2026-12-18，其 previous 按最大 entry 胜出为第一账本段）→exit→再 admit，断言其 previous 为后插入的第二账本段（两账本段 entry 平局、后插入胜），派生上下文与规划体同读一规则。守卫生产代码未动、entry 序未放宽、平局断言未删；探针全程跑完（步数与 APPLIED／读回数见下方机器块与集成测试常量断言）。交付前逐场景自查：探针内其余基线池段 entry 均为 2026-12-16（严格小于各自初始化日 2026-12-17），`_pool_flat` 为闭集先行拒绝的蓄意负例（拒因不变）、非同类残留。
- **机器计数块再生成（已办）**：探针转绿后按生成器自身流程（`runtime/cmd_slice2_doc_counts.py`，门控口径）重新生成下方机器块，`test_cmd_slice2_doc_counts` 转绿；全量门控亲跑零 failed（计数见机器块）。

## 全仓数字口径对账

<!-- MACHINE-COUNTS-BEGIN
head: b5df284197973607b662101b9c107a986c016e01
generated_at: 2026-12-28T19:15:58+08:00
probe_steps: 169
probe_applied_commands: 17
probe_readback_records: 25
pytest_collected: 1142
pytest_passed: 1010
pytest_skipped: 132
pytest_subtests: 870
unittest_discover_tests: 1115
MACHINE-COUNTS-END -->

- 历史口径（仅存档、非现行证据）：切片 2 首版回执（评论 7859996695）记 610 passed / 118 skipped / 551 subtests；其后一轮登记口径为 617 passed / 708 tests / 收集 735 项 / 探针 36 个步骤标签，该组数字已被 AP-CMD-S2-04 判为陈旧（36 标签与当时代码即已不符），不得再作现行数字引用。
- 现行口径：现行计数（HEAD、生成时点、pytest 全仓 passed/skipped/subtests、收集数、unittest discover 数、探针步数/APPLIED/读回数）一律以上方 MACHINE-COUNTS 机器块为准——该块由落仓脚本 runtime/cmd_slice2_doc_counts.py 真跑生成，tests/unit/test_cmd_slice2_doc_counts.py 对块中 head（绑当前 HEAD）、探针三数（对集成测试常量）与收集数（--collect-only 复算）逐项断言，漂移即红；正文不再手写现行数字（第十三轮残留第 5 项整改）。
- pytest 收集数与 unittest discover 数的口径差：tests/unit/test_official_root_resolver.py 与 tests/unit/test_df07_split_statements.py 中的模块级函数式测试由 pytest 收集执行，unittest discover 只计 TestCase 方法、不计该批函数式测试；差额逐项数字见机器块两口径对照，无隐藏缺口。
- 探针证据（现行）：切片 2 探针集成测试在新隔离 schema 真跑通过（步骤标签全 OK 且全唯一、AC-06 产出腿读回记录全 VERIFIED、public 0/0/0；步数等逐项数字见机器块）。三项计数由 tests/integration/test_cmd_slice2_db.py 对真跑结果精确断言（EXPECTED_PROBE_STEPS / EXPECTED_APPLIED_COMMANDS / EXPECTED_READBACK_RECORDS），并由文档计数测试与本块交叉断言。另注：切片 1 探针集成测试在第十三轮基线 e3cdeb31 与该轮交付树上均为同一处失败（审批入口 Root 网格守卫的断言文案与第十二轮生产守卫文案不一致，establish-approval-root-grid-gate），系存量问题、与 S2-03/S2-04 改动无关，登记待切片 1 侧处理。

落款：Julia（Muse）
