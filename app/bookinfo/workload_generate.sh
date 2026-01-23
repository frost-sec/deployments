#!/bin/bash

kubectl apply -f loadgen.yaml

echo "等待Pod启动..."
for i in {1..30}; do
    if kubectl get pods -n loadgen 2>/dev/null | grep -q "Running"; then
        echo "Pod已就绪"
        break
    fi
    sleep 2
    echo -n "."
done

if ! kubectl get pods -n loadgen 2>/dev/null | grep -q "Running"; then
    echo "异常: Pod未就绪"
    exit 1
fi

POD_NAME=$(kubectl get pods -n loadgen -o name | head -1)
# 这里修改生成参数
kubectl exec -it -n loadgen $POD_NAME -- /bin/sh -c "wrk -t16 -c64 -d30s -R100 http://productpage.default:9080/productpage"
