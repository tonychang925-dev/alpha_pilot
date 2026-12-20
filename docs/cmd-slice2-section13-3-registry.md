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

## 全仓数字口径对账

<!-- MACHINE-COUNTS-BEGIN
head: e3cdeb31dff5f0d8675fb08d0cca1cdc97e236e3
generated_at: 2026-12-20T10:48:44+08:00
probe_steps: 164
probe_applied_commands: 17
probe_readback_records: 25
pytest_collected: 804
MACHINE-COUNTS-END -->

- 历史口径（仅存档、非现行证据）：切片 2 首版回执（评论 7859996695）记 610 passed / 118 skipped / 551 subtests；其后一轮登记口径为 617 passed / 708 tests / 收集 735 项 / 探针 36 个步骤标签，该组数字已被 AP-CMD-S2-04 判为陈旧（36 标签与当时代码即已不符），不得再作现行数字引用。
- 现行口径（第十三轮 S2-04 机器生成，下方 MACHINE-COUNTS 块同源）：pytest 全仓为 **686 passed / 118 skipped / 551 subtests**，于 2026-12-20 在第十三轮交付树（基线 e3cdeb31＋本轮 S2-03/S2-04 改动）实测。较基线时点（683 passed）净增 3 passed，恰为本轮新增的文档计数断言测试 3 项（tests/unit/test_cmd_slice2_doc_counts.py）；skipped 与 subtests 两口径不变。
- unittest discover 口径：现行实测 **Ran 777 tests, OK (skipped=118)**（同一交付树、同一时点）。
- pytest 收集 804 项 vs discover 777 项，差 27 项：tests/unit/test_official_root_resolver.py 与 tests/unit/test_df07_split_statements.py 中的模块级函数式测试由 pytest 收集执行，unittest discover 只计 TestCase 方法、不计此 27 项。此即两口径的全部差额，无隐藏缺口。收集数由 tests/unit/test_cmd_slice2_doc_counts.py 每次运行以 --collect-only 机器复算断言，漂移即红。
- 探针证据（现行）：切片 2 探针集成测试在新隔离 schema 真跑通过（**164 个步骤标签全 OK 且全唯一、17 条 APPLIED、25 条 AC-06 产出腿读回记录全 VERIFIED、public 0/0/0**）。三项计数由 tests/integration/test_cmd_slice2_db.py 对真跑结果精确断言（EXPECTED_PROBE_STEPS / EXPECTED_APPLIED_COMMANDS / EXPECTED_READBACK_RECORDS），并由文档计数测试与本块交叉断言；步数较 S2-01/S2-02 交付时点的 163 步净增 1，恰为本轮 S2-03 新增的隔离来源存储回读验证步（slice2-fix13-s203-source-assets-in-isolated-storage），其余步数无变化。另注：切片 1 探针集成测试在本轮基线 e3cdeb31 与本轮交付树上均为同一处失败（审批入口 Root 网格守卫的断言文案与第十二轮生产守卫文案不一致，establish-approval-root-grid-gate），系存量问题、与本轮 S2-03/S2-04 改动无关，本轮不扩围修，登记待切片 1 侧处理。

落款：Julia（Muse）
