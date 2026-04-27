该目录为 `bookinfo`、`social_network`、`train-ticket` 提供了独立的测试脚本。

## 目录

- `bookinfo/deploy.sh` + `bookinfo/clean_up.sh`
- `social_network/swarm_ops.sh`
- `train-ticket/deploy.sh` + `train-ticket/shutdown.sh`


## 单独部署示例

详见各个微服务的Readme，根据各个微服务不同特性拥有不同的部署方案。


## 压测脚本

新增 3 个 Python 脚本用于不同 QPS 下测量 latency 并写入 CSV：

- `bench_bookinfo.py`
- `bench_social_network.py`
- `bench_train_ticket.py`

示例：

```bash

# bookinfo
python3 bench_bookinfo.py --qps 20,50,70,100,120,150,170,200,220,250,270,300,320,350,370,400,420,450,470,500,520,550,570,600,620,650,670,700,720,750,770,800,820,850,870,900,920,950,970,1000,1050,1100,1150,1200,1250,1300 --threads 16 --duration 60s --output bookinfo_latency.csv

# social network
python3 bench_social_network.py --qps 100,200,300,400,500,600,700,800,900,1000,1100,1200,1300,1400,1500,1600,1700,1800 --threads 16 --duration 60s --output SN_0.01_latency.csv


# train-ticket
python3 bench_train_ticket.py --qps 20,50,70,100,120,150,170,200,220,250,270,300,320,350,370,400,420,450,470,500,520,550,570,600,620,650,670,700,720,750,770,800,820,850,870,900,920,950,970,1000,1050,1100,1150,1200,1250,1300 --threads 16 --duration 60s --output TT_Tracezip_0.01Sampling_latency.csv
```

TT:
结论先说：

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
