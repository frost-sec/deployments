前置
Docker
Docker-compose
Python 3.5+ (with asyncio and aiohttp)
libssl-dev (sudo apt-get install libssl-dev)
libz-dev (sudo apt-get install libz-dev)
luarocks (sudo apt-get install luarocks)
luasocket (sudo luarocks install luasocket)

### 下载dapr
curl -x http://127.0.0.1:8000 -fsSL https://raw.githubusercontent.com/dapr/cli/master/install/install.sh | /bin/bash



helm repo add bitnami https://charts.bitnami.com/bitnami
kubectl apply -f https://raw.githubusercontent.com/rancher/local-path-provisioner/master/deploy/local-path-storage.yaml
kubectl get sc 能看到local-path   rancher.io/local-path
kubectl patch sc local-path \
  -p '{"metadata": {"annotations": {"storageclass.kubernetes.io/is-default-class": "true"}}}'
storageclass.storage.k8s.io/local-path patched
改服务yaml。删掉dapr.io/sidecar-image: "daprio/daprd:1.8.3"


export HTTPS_PROXY=http://127.0.0.1:8000
export NO_PROXY=localhost,127.0.0.1,apiserver.cluster.local,.svc,.cluster.local


./deploy_all.sh

# docker部署
调jaeger-config采样率
要把.yml中的jaeger版本改成image: jaegertracing/all-in-one:1.62.0

ssh -L 8080:222.201.145.49:8080 ubuntu@222.201.145.49
ssh -L 16686:222.201.145.49:16686 ubuntu@222.201.145.49

curl http://localhost:16686/api/services

## 部署
在源码socialnetwork目录下docker-compose up -d

## 生成workload
cd ../socialNetwork

../wrk2/wrk -D exp -t 2 -c 40 -d 30 -L -s ./wrk2/scripts/social-network/compose-post.lua http://localhost:8080/wrk2-api/home-timeline/read -R 5

../wrk2/wrk -D exp -t 12 -c 400 -d 300 -L -s ./wrk2/scripts/social-network/read-user-timeline.lua http://localhost:8080/wrk2-api/user-timeline/read -R 10

## 提取trace
```
python trace_to_json.py
```
里面可以改参数

## 清理
```
docker compose down
```