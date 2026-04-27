# Train Ticket 微服务系统 (Kubernetes 部署版)

本项目是 Train Ticket 订票系统的完整源码及 Kubernetes 部署包，包含 41 个微服务，支持一键部署到 K8s 集群。

## 系统架构

- **编程语言**: Java (Spring Boot / Spring Cloud)、Node.js、Python、Go
- **服务注册**: Nacos
- **消息队列**: RabbitMQ
- **数据库**: MySQL (单节点稳定版)
- **监控**: Prometheus + Grafana
- **分布式追踪**: SkyWalking + Elasticsearch

## 前置条件

- 已安装并配置好的 Kubernetes 集群 (v1.20+)
- 节点支持 PVC (推荐使用 local-path-provisioner 或 OpenEBS)
- 已安装 Helm 3
- 已安装 kubectl 并能正常连接集群

## 快速开始

### 1. 一键部署

```bash
# 基础部署
./deploy.sh --namespace tt

# 部署 + 分布式追踪 (SkyWalking)
./deploy.sh --namespace tt --with-tracing

# 部署 + 监控 (Prometheus + Grafana)
./deploy.sh --namespace tt --with-monitoring

# 部署 + 监控 + 追踪
./deploy.sh --namespace tt --with-tracing --with-monitoring

# 全功能部署 (独立数据库 + 监控 + 追踪)
./deploy.sh --namespace tt --all
```

1.由于各种原因，部署的速度会较慢，需要等待较久（并非卡死），请耐心等待。
2.当deploy运行完成时，只表明必要的nacos-db,nacos已成功运行，并且ts-*各种微服务已经成功开始部署。并不意味着部署已经完成。
最好等待10min左右所有ts-*的微服务自动起来即可。

### 2. 查看部署状态

```bash
kubectl get pods -n tt
```

等待所有 Pod 状态变为 `Running`。

### 3. 访问系统

| 服务 | 访问地址 |
|------|---------|
| **Train Ticket 前端** | `http://<Node-IP>:32677` |
| **SkyWalking UI** | `http://<Node-IP>:30005` |
| **Grafana** | `http://<Node-IP>:30005` (与 SkyWalking 同端口，需区分 Service) |
| **Prometheus** | 通过 `kubectl port-forward svc/prometheus 9090:9090 -n kube-system` 访问 |

> `<Node-IP>` 替换为集群中任意 Worker 节点的 IP 地址。

### 4. 一键清理

```bash
./shutdown.sh --namespace tt
```

如需彻底删除命名空间：
```bash
kubectl delete namespace tt
```

## 部署脚本参数说明

### deploy.sh

| 参数 | 说明 |
|------|------|
| `--namespace <ns>` | 指定部署的命名空间 (默认: default) |
| `--with-monitoring` | 部署 Prometheus + Grafana 监控体系 |
| `--with-tracing` | 部署 SkyWalking 分布式追踪 (含 Elasticsearch) |
| `--independent-db` | 每个微服务使用独立的 MySQL 实例 |
| `--all` | 启用所有选项 |
| `-h, --help` | 显示帮助 |

### shutdown.sh

| 参数 | 说明 |
|------|------|
| `--namespace <ns>` | 指定清理的命名空间 (默认: default) |
| `-h, --help` | 显示帮助 |

## 主要修复说明

相比原版项目，本部署包修复了以下关键问题：

1. **MySQL 主从集群不稳定** → 改用单节点模式，移除复杂的 Xenon 高可用组件
2. **MySQL 默认只读** → 在配置中显式关闭 `read_only` 和 `super_read_only`
3. **Nacos 密码拼写错误** → 修复 `passowrd` → `password`
4. **Nacos 2.0 集群模式兼容** → 优化启动顺序，确保集群完全进入 2.0 模式
5. **Prometheus/Grafana 镜像过旧** → 更新到兼容 containerd 2.x 的版本
6. **PVC 清理逻辑** → 增加 `ignore-not-found` 和 finalizer 处理，避免残留

## 采样策略
当前这套 train-ticket（你现在这套 with-tracing 部署）在配置上没有显式设置采样率，等价于 SkyWalking Java Agent 默认全采样（可理解为接近 100%）。

我给出的判断依据：

tracing 版部署只注入了 SkyWalking 基础变量，没有采样变量
sw_deploy.yaml:38 有 SW_AGENT_COLLECTOR_BACKEND_SERVICES，
sw_deploy.yaml:48 有 JAVA_TOOL_OPTIONS，
sw_deploy.yaml:51 通过 nacos ConfigMap 注入。
这里没有 SW_AGENT_SAMPLE_N_PER_3_SECS 一类采样参数。

nacos ConfigMap 里也只有 nacos 地址，不含 tracing 采样配置
configmap.yaml:7

with-tracing 的部署路径确认是 sw_deploy + skywalking
deploy.sh:88 解析 --with-tracing
deploy.sh:61 调用 deploy_tt_dp_sw
deploy.sh:62 调用 deploy_tracing

如何改采样率，并且最小化修改 Pods

最小改动的核心思路：先只改入口服务，而不是全量 40+ 服务一起改。

推荐方案（最小改动）：

只改网关 deployment（通常是 ts-gateway-service），让入口请求在这里做采样决策。
观察 SkyWalking 的 trace 量和关键链路覆盖，再决定是否扩到 1~2 个高价值服务。
避免一次性 rollout 全部 ts- 前缀 deployment。
可执行命令示例（你可以直接跑）：

仅改网关（最小 Pod 变更）
kubectl -n default set env deploy/ts-gateway-service SW_AGENT_SAMPLE_N_PER_3_SECS=1
kubectl -n default rollout status deploy/ts-gateway-service
含义：每个网关 Pod 每 3 秒最多采 1 条 trace。
如果网关是 N 个副本，总体上限约是 N 条/3秒。

如果要稍微放开采样
kubectl -n default set env deploy/ts-gateway-service SW_AGENT_SAMPLE_N_PER_3_SECS=3

回滚到默认（全采样）
kubectl -n default set env deploy/ts-gateway-service SW_AGENT_SAMPLE_N_PER_3_SECS-


## 目录结构

```
.
├── deploy.sh                 # 一键部署脚本
├── shutdown.sh               # 一键清理脚本
├── README.md                 # 本文件
├── pom.xml                   # Maven 根项目配置
├── image/                    # 项目图片资源
├── ts-common/                # 公共模块
├── ts-gateway-service/       # 网关服务
├── ts-ui-dashboard/          # 前端界面
├── ts-*-service/             # 各业务微服务 (共 41 个)
├── deployment/               # K8s 部署配置
│   └── kubernetes-manifests/
│       ├── quickstart-k8s/   # 核心部署 YAML
│       │   ├── charts/       # Helm Charts (MySQL, Nacos, RabbitMQ)
│       │   └── yamls/        # 服务 Deployment / Service / Secret
│       ├── skywalking/       # SkyWalking + Elasticsearch
│       └── prometheus/       # Prometheus + Grafana + Alertmanager
└── hack/                     # 构建辅助脚本
```

## 构建镜像 (可选)

如需从源码构建镜像而非使用预构建镜像：

```bash
# 需要 Maven 和 Docker
make build
```

## 常见问题

**Q: Pod 一直处于 `PodInitializing` 或 `Init:CrashLoopBackOff`？**  
A: 通常是 Nacos 的 MySQL 还没准备好。检查 `nacosdb-mysql-0` 是否已 Running，然后删除 Nacos Pod 让其重新初始化。

**Q: 服务启动报 `Nacos cluster is running with 1.X mode`？**  
A: Nacos 2.0 集群还在初始化中，等待 1-2 分钟后会自动恢复，或手动删除 Nacos Pod 重建。

**Q: 监控组件部署在 kube-system 还是业务命名空间？**  
A: Prometheus / Grafana / Alertmanager 部署在 `kube-system`，SkyWalking 部署在业务命名空间。
