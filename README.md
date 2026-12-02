> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 校园无障碍连廊绕行检索

校园交通与无障碍值班员维护连廊坡道与入口连通记录，生成附路段版本和可用入口的无障碍路线。出入口按顺序寻路。阶梯、过陡坡段和超出门禁窗的边会被排除，结果列出每段版本与预计到达。

## 快速运行

在工程根目录执行以下命令。Python 使用 3.11，运行只需要标准库。

```sh
PYTHONPATH=src python3 -m stepfree_paths demo
PYTHONPATH=src python3 -m stepfree_paths seed
PYTHONPATH=src python3 -m stepfree_paths request sample_data/request.json
PYTHONPATH=src python3 -m unittest
```

`demo` 单次输出正常请求、增量变更、异常结果和回滚结果，使用临时目录。演示查询为 `gate > library`。同一批路段的临时封门覆盖行进时刻，给出人工值班联系。

容器启动后可查看服务状态及当前发布版。

```sh
docker compose up -d --build
curl -sf http://127.0.0.1:18214/healthz
curl -sf http://127.0.0.1:18214/routes
curl -sf http://127.0.0.1:18214/api/campus/route \
  -H 'Content-Type: application/json' --data-binary @sample_data/request.json
```

`seed`、`request`、`publish`、`rollback`、`health`、`routes`、`serve` 可通过 `python3 -m stepfree_paths --help` 查看。`--db` 指定持久化位置，默认 `var/catalog.sqlite`。Compose 数据存放在命名卷中，重建服务容器后仍有效。支持具备 pytest 的环境直接执行 `pytest -q`。

## 使用说明

- [接口、数据和发布约定](docs/SPEC.md)
- [业务模块与边界操作](docs/DEPTH.md)
- [实际演练步骤](docs/OPERATIONS.md)
- [维护时的隐私与权限约定](docs/ACCESS.md)
