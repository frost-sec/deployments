#!/bin/bash

echo "开始清理istio..."
ISTIO_VERSION=$(istioctl version --short 2>/dev/null | head -1 | awk '{print $NF}')
echo "istio版本: $ISTIO_VERSION"

if kubectl delete -f loadgen.yaml; then
    echo "loadgen清理完成"
else
    echo "loadgen清理失败，继续..."
fi

chmod +x ./istio-1.28.2/samples/bookinfo/platform/kube/cleanup.sh
if ./istio-1.28.2/samples/bookinfo/platform/kube/cleanup.sh; then
    echo "bookinfo清理完成"
else
    echo "bookinfo清理失败，继续..."
fi

if [ -f "./istio-$ISTIO_VERSION/samples/addons/jaeger.yaml" ]; then
    echo "删除jaeger..."
    kubectl delete -f ./istio-$ISTIO_VERSION/samples/addons/jaeger.yaml --ignore-not-found
fi

if istioctl uninstall --purge; then
    echo "istio 已卸载"
else
    echo "istio 卸载失败，继续清理标签..."
fi

# 移除istio注入标签
kubectl label namespace default istio-injection-
echo "已移除default命名空间的istio注入标签"

echo "清理完成"