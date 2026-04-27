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
