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
ISTIO_VERSION=$(istioctl version --short 2>/dev/null | awk '{print $3}')
istioctl install --set profile=demo -y

kubectl get configmap istio -n istio-system -o yaml > ./istio-cm.yaml
sed -i '/- name: jaeger/,/service: jaeger-collector.istio-system.svc.cluster.local/ {
    /service: jaeger-collector.istio-system.svc.cluster.local/a\
    - name: zipkin   # 添加这个\
      zipkin:\
        service: jaeger-collector.istio-system.svc.cluster.local\
        port: 9411
}' ./istio-cm.yaml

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

sleep 20
echo "测试..."
POD_NAME=$(kubectl get pod -l app=ratings -o jsonpath='{.items[0].metadata.name}' 2>/dev/null)
if kubectl exec "$POD_NAME" -c ratings -- curl -sS productpage:9080/productpage | grep -q "<title>Simple Bookstore App</title>"; then
    echo "部署成功!"
else
    echo "错误: 测试失败"
    exit 1
fi