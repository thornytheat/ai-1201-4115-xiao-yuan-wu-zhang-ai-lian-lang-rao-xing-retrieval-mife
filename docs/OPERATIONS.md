# 校园无障碍连廊绕行检索运行演练

当校园交通与无障碍值班员验证一次变更时，先用命令行运行 `PYTHONPATH=src python3 -m stepfree_paths demo`，核对初始回执和异常回执的 `release` 与 `state`。正常请求为 `gate > library`。同一批路段的临时封门覆盖行进时刻，给出人工值班联系。

随后启动容器并调用 `/api/campus/route`。用样例请求确认当前版本和 `accessible_route`，再用管理员凭据发布 `sample_data/amendment.json`。正常场景返回 `detour-found`。样例事故后预期状态为 `contact-campus-access`，恢复请求预期为 `detour-found`。

完成时，检查正常与事故状态的原因和观测版本都能对账。重新启动同一数据目录，确认服务继续读取最后版本。遇到 409 时先读取 `/healthz`，审查操作的版本与标识再决定重试。
