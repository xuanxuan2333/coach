# verification-sc-nacos.md — 课程代码实测记录

> 课程：01-sc-nacos.json《Spring Cloud 注册中心：Nacos 服务发现与健康检查》
> 实测时间：2026-12-31 · 实测环境：macOS（Apple Silicon）+ Python 3.12.4 + pytest 9.2.0 + Docker 29.9.1

## 真实跑过的（本机沙盒实测，输出已写进课程 output 字段）

### 1. TDD 红绿循环：test_registry.py（先红后绿，均为真实输出）

**红（实现不存在，先写测试）**：

```bash
python3 -m pytest test_registry.py -v   # 此时 registry_sim.py 还没写
```

```
collecting ... collected 0 items / 1 error
E   ModuleNotFoundError: No module named 'registry_sim'
=============================== 1 error in 0.47s ===============================
```

**绿（实现后）**：

```bash
python3 -m pytest test_registry.py -v
```

```
test_registry.py::test_register_and_all_healthy PASSED                      [ 20%]
test_registry.py::test_heartbeat_keeps_instance_healthy PASSED              [ 40%]
test_registry.py::test_missing_heartbeat_flags_unhealthy_then_evicts PASSED [ 60%]
test_registry.py::test_pick_skips_unhealthy_instances PASSED                [ 80%]
test_registry.py::test_pick_respects_weight_distribution PASSED             [100%]
============================== 5 passed in 0.06s ===============================
```

### 2. 注册表模拟器 registry_sim.py 主流程（核心逻辑：注册/心跳/剔除/权重负载）

```bash
python3 registry_sim.py
```

真实输出（节选，全文已写入课程第 12 步 output）：

```
[t=0.0s 注册] order-service 10.0.1.11:8081 weight=9.0 meta=None
[t=0.0s 注册] order-service 10.0.1.11:8082 weight=1.0 meta={'version': 'v2'}
[t=30.0s 负载] 100 次权重随机选中端口分布: {8081: 91, 8082: 9}（接近 9:1）
[t=50.0s 巡检] order-service 10.0.1.11:8082 心跳断开 20s -> healthy=False
[t=65.0s 剔除] order-service 10.0.1.11:8082 心跳断开 35s -> 移出注册表
```

## 留给学员真机执行的（命令已写进课程步骤）

- Docker 起 Nacos：`docker run -d --name nacos-standalone -p 8848:8848 -p 9848:9848 -e MODE=standalone nacos/nacos-server:v2.3.2`
- 探活 / 查实例列表 / 更新权重 / 建命名空间的 curl 命令见课程第 2、7、15、16、17 步
- order-service / inventory-service 的 pom、yml、主类改动（Boot 3.2.5 + Cloud 2023.0.1 + SCA 2023.0.1.0），学员在 IDEA 启动验证

> 沙盒说明：本机 Docker 拉取 nacos 镜像时 registry-1.docker.io 网络超时，故 Nacos 相关 curl 输出按官方 OpenAPI 响应结构给出预期值，留学员真机确认；核心逻辑（注册表 + 心跳剔除）已用 Python 模拟器 + pytest 真实跑绿。

## 说明

- 本课核心逻辑 = 注册表 + 心跳剔除，Python 模拟器真实运行 + 5 例 pytest 真实跑绿；
- 真实 Nacos 属基础设施，按规范豁免，验证命令已全部给出。
