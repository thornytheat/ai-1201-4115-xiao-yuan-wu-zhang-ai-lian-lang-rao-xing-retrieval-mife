# 校园无障碍连廊绕行检索业务模块和回归

- 领域为 AI/ML - 搜索与推荐。
- 校园交通与无障碍值班员由连廊坡道与入口连通记录生成附路段版本和可用入口的无障碍路线。
- 状态路径为 连廊状态版 → 避开断开边的路线图 → 门禁与坡度复验 → 绕行路线单。

## 功能模块

| 模块 | 工作内容 | 入口 | 核心文件 | 测试 |
| --- | --- | --- | --- | --- |
| M1 连廊发布簿 | 连廊发布簿 | `/api/campus/route` | `src/stepfree_paths/corridor_revisions/contracts.py` `src/stepfree_paths/corridor_revisions/index_storage.py` `src/stepfree_paths/corridor_revisions/itineraries.py` `src/stepfree_paths/corridor_revisions/service.py` | `tests/test_corridor_revisions.py` `tests/test_itinerary_receipts.py` |
| M2 出入口路径查询 | 出入口路径查询 | `/api/campus/route` | `src/stepfree_paths/waypoint_intake/contracts.py` `src/stepfree_paths/waypoint_intake/formulation.py` `src/stepfree_paths/waypoint_intake/service.py` | `tests/test_waypoint_intake.py` |
| M3 连廊图召回 | 连廊图召回 | `/api/campus/route` | `src/stepfree_paths/walkway_graph/contracts.py` `src/stepfree_paths/walkway_graph/matching.py` `src/stepfree_paths/walkway_graph/service.py` | `tests/test_walkway_graph.py` |
| M4 坡度及通行核验 | 坡度及通行核验 | `/api/campus/route` | `src/stepfree_paths/ramp_constraints/contracts.py` `src/stepfree_paths/ramp_constraints/conditions.py` `src/stepfree_paths/ramp_constraints/service.py` | `tests/test_ramp_constraints.py` |
| M5 门禁时段 | 门禁时段 | `/api/campus/route` | `src/stepfree_paths/gate_windows/contracts.py` `src/stepfree_paths/gate_windows/observations.py` `src/stepfree_paths/gate_windows/service.py` | `tests/test_gate_windows.py` |
| M6 绕行优先级 | 绕行优先级 | `/api/campus/route` | `src/stepfree_paths/safe_detours/contracts.py` `src/stepfree_paths/safe_detours/selection.py` `src/stepfree_paths/safe_detours/service.py` | `tests/test_safe_detours.py` |
| M7 通行路线单 | 通行路线单 | `/api/campus/route` | `src/stepfree_paths/route_sheet/contracts.py` `src/stepfree_paths/route_sheet/receipt.py` `src/stepfree_paths/route_sheet/service.py` | `tests/test_route_sheet.py` |

## 边界条件与证据

| 类型 | 触发 | 影响 | 处理 | 处理位置 | 测试 |
| --- | --- | --- | --- | --- | --- |
| TRAP-54 | 发布版本与倒排错配 | 变更后历史版误用新倒排 | 按历史版本读取索引并验证回滚 | `src/stepfree_paths/corridor_revisions/index_storage.py` | `tests/test_corridor_revisions.py::TestReleaseLedger::test_release_restores_previous_postings` |
| TRAP-45 | Unicode 展开偏移 | 用归一化字符位置切原文 | 保留原始字符区间 | `src/stepfree_paths/waypoint_intake/formulation.py` | `tests/test_waypoint_intake.py::TestQueryIntake::test_offsets_point_back_to_original_input` |
| TRAP-53 | 批次内输入顺序变化 | 同一个检索被同批其他记录影响 | 按独立查询评分并确定性打破并列 | `src/stepfree_paths/walkway_graph/matching.py` | `tests/test_walkway_graph.py::TestRetrieval::test_permuting_visible_records_keeps_same_order` |
| TRAP-44 | 异常行污染候选 | 无效时钟越过资格筛选 | 逐条掩码和记录原因 | `src/stepfree_paths/ramp_constraints/conditions.py` | `tests/test_ramp_constraints.py::TestEligibility::test_malformed_dates_are_masked_independently` |
| TRAP-42 | 观察数据发生在请求以后 | 未来记录抬高线上值 | 观测和接收时间同时对齐 | `src/stepfree_paths/gate_windows/observations.py` | `tests/test_gate_windows.py::TestOperationalSignals::test_invalid_source_clock_is_excluded` |
| TRAP-32 | 无效排序数值 | NaN 破坏顺序和 JSON | 在排序前拦截非有限值 | `src/stepfree_paths/safe_detours/selection.py` | `tests/test_safe_detours.py::TestLiveSelection::test_irrelevant_numeric_outlier_does_not_propagate` |
| TRAP-19 | 异常发布中的业务前置条件 | 按正常流程继续下发项目 | 输出领域兜底或对应经核验的备用估算 | `src/stepfree_paths/route_sheet/receipt.py` | `tests/test_route_sheet.py::TestIssuedResult::test_malformed_input_yields_an_auditable_fallback` |
| 并发改版 | 两批各自通过试算、合起来堵死同一行程备选走法 | 一律作废旧回执会拖住无关改动 | 发布时按依赖路段与谱系判定回执可用性，必要时按当前线上版复验 | `src/stepfree_paths/corridor_revisions/service.py` | `tests/test_itinerary_receipts.py::TestTrialReceipts::test_concurrent_batches_that_each_pass_can_block_together` |
