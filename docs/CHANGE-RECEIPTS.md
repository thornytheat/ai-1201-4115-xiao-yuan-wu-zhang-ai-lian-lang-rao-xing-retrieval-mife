# 校园无障碍连廊绕行检索变更回执

`sample_data/request.json` 是完整查询实例。`sample_data/field_catalog.json` 包含初始目录和演练变更。选择任一已记录的行更正，会在后续回执里看到该行的新版本。

运维需要对比 `access_segment` 数据时，先查看 `release`、`live_release` 和记录的 `row_version`，再检查观察证据的 `rules_revision`。目录回滚可以恢复正常旧索引，永久撤回保持生效。

## 试算回执与正式发布判定

发布接口分两段：先试算，再正式发布。试算（发布体带 `trial: true`）对 `base` 指定的线上版本套用改版，用绕行检索复验 `registered_itineraries` 登记的无障碍行程，返回能否上线的回执；试算不生成新版本，同一 `operation_id` 重试返回同一回执。

回执绑定改版内容（`base`、`upsert`、`remove`、`ban`、`settings`），并记录试算用到的路段 `depends`。正式发布出示回执时，系统按当前线上状态判定回执是否仍可用：

- 试算用到的任一路段被永久撤下（`ban`），旧回执一律不得再放行（`receipt-revoked`），需重新试算。
- 回执基线之后只有无关改动（未触碰 `depends`、版本配置未变、谱系未回滚）时，回执直接可用（`receipt_status: accepted`），无关改动不被拖住。
- 其余情况按当前线上版本重新复验（`receipt_status: revalidated`）：两批各自通过试算的改版，合起来堵死同一行程备选走法时，后到的发布以 `itinerary-blocked` 拒绝并保留线上原版。

判定与落库在同一写事务内完成，并发提交按到达顺序串行重判。正式发布本身无论是否出示回执都会复验登记行程；同一发布申请重试只生效一次。
