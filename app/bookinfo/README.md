# 使用指导（默认所需环境已全部就绪）

## 部署
chmod +x deploy.sh
./deploy.sh
## 生成workload
chmod +x workload_generate.sh
./workload_generate.sh  

## 提取trace
python3 jaeger_query.py --jaeger-address $(kubectl -n istio-system get svc tracing -o=jsonpath='{.spec.clusterIP}') --jaeger-port 16685 --service-name productpage.default --start-time "1d ago"

## 清理
./clean_up.sh

## 查看observability UI
先在服务器执行：
istioctl dashboard jaeger   #在本地开启端口转发，将Jaeger UI端口从Kubernetes集群映射到本地localhost:16686
回到自己电脑上：
ssh -L 16686:localhost:16686 user@ip  #ip为输入上一条命令所在服务器ip
浏览器访问：
http://localhost:16686

# extra
理想目录如下：
├── clean_up.sh
├── deploy.sh
├── install_istio.sh    
├── istio-1.28.2    # 安装的istio所在位置
├── jaeger  # mkdir jaeger，在里面git clone https://github.com/jaegertracing/jaeger-idl.git
├── jaeger_query.py 
├── loadgen.yaml
├── README.md
├── telemetry.yaml
├── tracing.yml
└── workload_generate.sh