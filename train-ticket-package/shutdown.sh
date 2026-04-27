#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

# 默认参数
NAMESPACE="default"

# 颜色输出
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m'

function usage() {
    echo "Train Ticket K8s 清理脚本"
    echo ""
    echo "用法: $0 [选项]"
    echo ""
    echo "选项:"
    echo "  --namespace <ns>         指定清理的命名空间 (默认: default)"
    echo "  -h, --help               显示此帮助信息"
    echo ""
    echo "示例:"
    echo "  $0 --namespace tt"
}

# 解析参数
while [[ $# -gt 0 ]]; do
    case $1 in
        --namespace)
            NAMESPACE="$2"
            shift 2
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "未知参数: $1"
            usage
            exit 1
            ;;
    esac
done

echo -e "${YELLOW}========================================${NC}"
echo -e "${YELLOW}  Train Ticket K8s 清理脚本${NC}"
echo -e "${YELLOW}========================================${NC}"
echo "命名空间: $NAMESPACE"
echo ""

YAML_DIR="$SCRIPT_DIR/src/deployment/kubernetes-manifests/quickstart-k8s/yamls"

NACOS_DB_RELEASE="nacosdb"
NACOS_RELEASE="nacos"
RABBITMQ_RELEASE="rabbitmq"
TS_MYSQL_NAME="tsdb"

echo -e "${YELLOW}[1/4] 删除 Train-Ticket 服务资源${NC}"
kubectl delete -f $YAML_DIR/deploy.yaml -n $NAMESPACE --ignore-not-found=true >/dev/null 2>&1 || true
kubectl delete -f $YAML_DIR/sw_deploy.yaml -n $NAMESPACE --ignore-not-found=true >/dev/null 2>&1 || true
kubectl delete -f $YAML_DIR/svc.yaml -n $NAMESPACE --ignore-not-found=true >/dev/null 2>&1 || true
kubectl delete -f $YAML_DIR/secret.yaml -n $NAMESPACE --ignore-not-found=true >/dev/null 2>&1 || true

echo -e "${YELLOW}[2/4] 删除 SkyWalking${NC}"
kubectl delete -f "$SCRIPT_DIR/src/deployment/kubernetes-manifests/skywalking" -n $NAMESPACE --ignore-not-found=true >/dev/null 2>&1 || true

echo -e "${YELLOW}[3/4] 删除 Helm Releases${NC}"
helm uninstall $RABBITMQ_RELEASE -n $NAMESPACE >/dev/null 2>&1 || true
helm uninstall $NACOS_RELEASE -n $NAMESPACE >/dev/null 2>&1 || true
helm uninstall $NACOS_DB_RELEASE -n $NAMESPACE >/dev/null 2>&1 || true
helm uninstall $TS_MYSQL_NAME -n $NAMESPACE >/dev/null 2>&1 || true

# 删除独立数据库模式的 releases
SVC_LIST="assurance auth config consign-price consign contacts delivery food food-delivery inside-payment notification order-other order payment price route security station-food station ticket-office train-food train travel travel2 user voucher wait-order"
for s in $SVC_LIST; do
    helm uninstall "ts-$s" -n $NAMESPACE >/dev/null 2>&1 || true
done

echo -e "${YELLOW}[4/4] 清理 PVC${NC}"
kubectl get pvc -n "$NAMESPACE" --no-headers -o custom-columns=NAME:.metadata.name 2>/dev/null \
    | awk '/^data-(nacosdb-mysql|tsdb-mysql|ts-.*-mysql)-[0-9]+$/ {print $1}' \
    | xargs -r kubectl delete pvc -n "$NAMESPACE" --ignore-not-found=true >/dev/null 2>&1 || true

echo ""
echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  清理完成!${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""
echo "如需完全删除命名空间，可执行:"
echo "  kubectl delete namespace $NAMESPACE"
echo ""
