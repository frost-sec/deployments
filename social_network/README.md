# SocialNetwork 多机部署手册（Docker Swarm）

本目录把原始 docker compose 单机部署改造成多机部署，不依赖 Helm。

## 你会用到的文件

- docker-compose-swarm-normal.yml: 正常版本。
- docker-compose-swarm-tracezip.yml: Tracezip 版本（采样率固定 1%）。
- nginx-jaeger-config-tracezip.json: Tracezip 版本给 nginx-web-server 使用的 1% 采样配置。
- nodes.normal.env.example: 正常版本节点参数模板。
- nodes.tracezip.env.example: Tracezip 版本节点参数模板。
- swarm_ops.sh: 初始化集群、同步代码、部署、查看状态、查日志。

## 部署前确认

1. 每台机器都安装 Docker。
2. manager 节点可以 ssh 到每个 worker（建议免密）。
3. 所有节点上的 SOCIALNET_SRC 必须是同一个绝对路径，例如：
	/home/ubuntu/micro-services-app/DeathStarBench/socialNetwork

说明：本方案用了 bind mount，服务被调度到哪个节点，就会从该节点读取 SOCIALNET_SRC 下的文件。

## 一次性初始化（只做一次）

# 任选一个模板先生成 nodes.env，后面可按版本切换
cp nodes.normal.env.example nodes.env
vim nodes.env

# 初始化 manager
./swarm_ops.sh init-manager

# 让 workers 自动加入
./swarm_ops.sh join-workers
```

初始化完成后，后续部署只需要改 nodes.env 里的 STACK_FILE 和 STACK_NAME。

## 部署正常版本

1. 使用 normal 模板：

```bash
cd /home/ubuntu/xa_jiang/Tracezip/deployment/app/social_network/multi_host
cp nodes.normal.env.example nodes.env
vim nodes.env
```

2. 如果你要调整采样率，推荐使用一条命令（重要）：

```bash
./swarm_ops.sh set-sampling 0.01
```

说明：

- normal 版本会自动修改 `config/jaeger-config.yml` 和 `nginx-web-server/jaeger-config.json`。
- normal 版本还会自动执行 `sync-project`，并强制重启采样相关服务使配置立即生效。
- tracezip 版本会自动修改 tracezip stack 文件中的 `JAEGER_SAMPLER_PARAM` 和 `nginx-jaeger-config-tracezip.json`，然后自动 `deploy`。

不建议只手工改文件不重启服务，因为 bind mount 文件内容变化不会保证触发 Swarm 任务重建。

3. 同步代码到 workers 并部署：

```bash
./swarm_ops.sh sync-project
./swarm_ops.sh deploy
./swarm_ops.sh status
./swarm_ops.sh ps
```

## 注入数据库：
小数据：
python3 ./socialNetwork/scripts/init_social_graph.py --graph=socfb-Reed98
中数据：
python3 ./socialNetwork/scripts/init_social_graph.py --graph=ego-twitter
大数据：
python3 ./socialNetwork/scripts/init_social_graph.py --graph=soc-twitter-follows-mun

## 部署 Tracezip 版本（固定 1% 采样）
 
Tracezip 版本已经内置 1% 采样：

- 微服务通过环境变量固定为 0.01。
- nginx-web-server 使用 nginx-jaeger-config-tracezip.json（0.01）。

执行步骤：

```bash
cd /home/ubuntu/xa_jiang/Tracezip/deployment/app/social_network/multi_host
cp nodes.tracezip.env.example nodes.env
vim nodes.env

./swarm_ops.sh sync-project
./swarm_ops.sh deploy
./swarm_ops.sh status
./swarm_ops.sh ps
```

## 访问地址

- 前端: http://任一节点IP:8080
- Media 前端: http://任一节点IP:8081
- Jaeger UI: http://任一节点IP:16686

## 仅 manager 访问（你现在这个需求）

已在两个 compose 文件里做了以下调整：

1. 入口服务固定在 manager：
	- nginx-web-server
	- media-frontend
	- jaeger-query
2. 入口端口使用 host 模式发布（不是 ingress mesh）：
	- 8080
	- 8081
	- 16686
3. 核心业务服务约束到 worker（node.role == worker）。

所以效果会和你说的 k8s 使用入口节点类似：

- 你只需要访问 manager IP。
- worker 节点主要跑业务服务。
- worker 节点不会通过 routing mesh 对外暴露上述入口端口。

访问方式请用 manager IP：

- 前端: http://manager_ip:8080
- Media 前端: http://manager_ip:8081
- Jaeger UI: http://manager_ip:16686

## 常用命令

```bash
# 查看任务编排明细
./swarm_ops.sh ps

# 查看服务日志（示例）
./swarm_ops.sh logs socialnet-tracezip_nginx-web-server

# 删除当前 stack
./swarm_ops.sh remove
```

## 采样率更新（非常重要）

无论 normal 还是 tracezip，优先用下面命令更新采样率：

```bash
./swarm_ops.sh set-sampling <rate>
```

示例：

```bash
./swarm_ops.sh set-sampling 0.01
./swarm_ops.sh set-sampling 0.2
```

取值范围：

- rate 必须在 0 到 1 之间（含边界）。

如果你只修改了采样配置文件但没有执行这个命令，可能会出现“文件改了但运行中的服务仍是旧采样率”。

## 常见问题

1. 服务反复重启
	- 先看 logs。
	- 常见原因是 worker 上缺少 SOCIALNET_SRC 目录或目录内容不完整，重新执行 sync-project。

2. 端口能通但页面空白
	- 检查 nginx-web-server 和 compose-post-service 是否都 Running。

3. Jaeger 没有 trace
	- 确认 jaeger-agent、jaeger-collector、jaeger-query 都正常。
	- Tracezip 版本会固定 1%，低负载下 trace 可能较少，适当提高请求量再观察。
