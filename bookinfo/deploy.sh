#!/bin/bash

if command -v istioctl &> /dev/null; then
    echo "istioctl 已安装，跳过安装步骤"
else
    echo "istioctl 未安装，开始安装..."
    
    curl -L https://istio.io/downloadIstio | sh -
    
    chmod +x install_istio.sh && ./install_istio.sh && source ~/.bashrc
    
    ISTIO_PATH=$(find ~ -name istioctl | xargs dirname 2>/dev/null | head -1)
    if [ -n "$ISTIO_PATH" ]; then
        echo "export PATH=\"\$PATH:$ISTIO_PATH\"" >> ~/.bashrc
        source ~/.bashrc
        echo "export PATH=\"\$PATH:$ISTIO_PATH\"" >> ~/.profile
        source ~/.profile
    fi
fi

if ! istioctl version &> /dev/null; then
    echo "错误: istioctl 版本检查失败"
    exit 1
fi
echo "istioctl 版本: $(istioctl version --short 2>/dev/null)"

kubectl label namespace default istio-injection=enabled

#配置zipkin解决bookinfo服务发现的问题
ISTIO_VERSION=1.28.2
istioctl install --set profile=demo -y

kubectl get configmap istio -n istio-system -o yaml > ./istio-cm.yaml

# 使用 awk 确保只在第一次匹配时追加 zipkin 配置，避免破坏 last-applied-configuration
awk '/service: jaeger-collector.istio-system.svc.cluster.local/ && !done {
    print $0
    print "    - name: zipkin"
    print "      zipkin:"
    print "        service: jaeger-collector.istio-system.svc.cluster.local"
    print "        port: 9411"
    done=1
    next
} 1' ./istio-cm.yaml > temp-cm.yaml && mv temp-cm.yaml ./istio-cm.yaml

kubectl apply -f ./istio-cm.yaml || { echo "ConfigMap 更新失败"; exit 1; }
rm ./istio-cm.yaml

kubectl rollout restart deployment/istiod -n istio-system
kubectl apply -f telemetry.yaml

echo "部署jaeger..."
if ! kubectl apply -f ./istio-${ISTIO_VERSION}/samples/addons/jaeger.yaml; then
    echo "错误: jaeger 部署失败"
fi

echo "部署bookinfo..."
if ! kubectl apply -f istio-${ISTIO_VERSION}/samples/bookinfo/platform/kube/bookinfo.yaml; then
    echo "错误: bookinfo 部署失败"
    exit 1
fi

echo "部署成功!"
