#!/bin/bash
set -e

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SCRIPT_DIR"

# 默认参数
NAMESPACE="default"
WITH_MONITORING=false
WITH_TRACING=false
INDEPENDENT_DB=false
DEPLOY_ALL=false

# 颜色输出
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
NC='\033[0m' # No Color

function usage() {
    echo "Train Ticket K8s 部署脚本"
    echo ""
    echo "用法: $0 [选项]"
    echo ""
    echo "选项:"
    echo "  --namespace <ns>         指定部署的命名空间 (默认: default)"
    echo "  --with-monitoring        部署 Prometheus + Grafana 监控"
    echo "  --with-tracing           部署 SkyWalking 分布式追踪"
    echo "  --independent-db         每个服务使用独立的 MySQL 实例"
    echo "  --all                    启用所有选项 (独立DB + 监控 + 追踪)"
    echo "  -h, --help               显示此帮助信息"
    echo ""
    echo "示例:"
    echo "  $0 --namespace tt"
    echo "  $0 --namespace tt --with-tracing --with-monitoring"
    echo "  $0 --namespace tt --all"
}

# 解析参数
while [[ $# -gt 0 ]]; do
    case $1 in
        --namespace)
            NAMESPACE="$2"
            shift 2
            ;;
        --with-monitoring)
            WITH_MONITORING=true
            shift
            ;;
        --with-tracing)
            WITH_TRACING=true
            shift
            ;;
        --independent-db)
            INDEPENDENT_DB=true
            shift
            ;;
        --all)
            DEPLOY_ALL=true
            shift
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

if [ "$DEPLOY_ALL" = true ]; then
    WITH_MONITORING=true
    WITH_TRACING=true
    INDEPENDENT_DB=true
fi

echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  Train Ticket K8s 部署脚本${NC}"
echo -e "${GREEN}========================================${NC}"
echo "命名空间: $NAMESPACE"
echo "监控: $WITH_MONITORING"
echo "追踪: $WITH_TRACING"
echo "独立数据库: $INDEPENDENT_DB"
echo ""

# 检查前置条件
function check_prerequisite() {
    if ! command -v kubectl &> /dev/null; then
        echo -e "${RED}错误: 未找到 kubectl，请先安装${NC}"
        exit 1
    fi
    if ! command -v helm &> /dev/null; then
        echo -e "${RED}错误: 未找到 helm，请先安装${NC}"
        exit 1
    fi
    if ! kubectl cluster-info &> /dev/null; then
        echo -e "${RED}错误: 无法连接到 Kubernetes 集群${NC}"
        exit 1
    fi
}

# 等待 StatefulSet 就绪
function wait_statefulset() {
    local name=$1
    local ns=$2
    echo "等待 StatefulSet/$name 就绪 ..."
    kubectl rollout status statefulset/$name -n $ns --timeout=300s
}

# 等待 Deployment 就绪
function wait_deployment() {
    local name=$1
    local ns=$2
    echo "等待 Deployment/$name 就绪 ..."
    kubectl rollout status deployment/$name -n $ns --timeout=300s
}

# 清理 MySQL PVC（如果 release 不存在）
function cleanup_mysql_pvc_if_release_missing() {
    local releaseName=$1
    local appName=$2
    local ns=$3
    if ! helm status "$releaseName" -n "$ns" >/dev/null 2>&1; then
        kubectl delete pvc -n "$ns" -l app="$appName" --ignore-not-found=true >/dev/null 2>&1 || true
    fi
}

# 参数
MYSQL_CHART="$SCRIPT_DIR/src/deployment/kubernetes-manifests/quickstart-k8s/charts/mysql"
NACOS_CHART="$SCRIPT_DIR/src/deployment/kubernetes-manifests/quickstart-k8s/charts/nacos"
RABBITMQ_CHART="$SCRIPT_DIR/src/deployment/kubernetes-manifests/quickstart-k8s/charts/rabbitmq"
YAML_DIR="$SCRIPT_DIR/src/deployment/kubernetes-manifests/quickstart-k8s/yamls"

NACOS_DB_RELEASE="nacosdb"
NACOS_DB_HOST="${NACOS_DB_RELEASE}-mysql-leader"
NACOS_DB_USER="nacos"
NACOS_DB_PASS="Abcd1234#"
NACOS_DB_ROOT_PASS="Root_123456"
NACOS_DB_NAME="nacos"

NACOS_RELEASE="nacos"
RABBITMQ_RELEASE="rabbitmq"

TS_USER="ts"
TS_PASSWORD="Ts_123456"
TS_ROOT_PASSWORD="TsRoot_123456"
TS_DB="ts"

check_prerequisite

# 创建命名空间
echo -e "${YELLOW}[1/5] 创建命名空间 $NAMESPACE${NC}"
kubectl create namespace $NAMESPACE --dry-run=client -o yaml | kubectl apply -f - >/dev/null

# ============================================================
# 步骤 1: 部署基础设施 (MySQL for Nacos, Nacos, RabbitMQ)
# ============================================================
echo -e "${YELLOW}[2/5] 部署基础设施 (Nacos DB -> Nacos -> RabbitMQ)${NC}"

echo "  -> 部署 Nacos MySQL (单节点)"
cleanup_mysql_pvc_if_release_missing "$NACOS_DB_RELEASE" "${NACOS_DB_RELEASE}-mysql" "$NAMESPACE"
helm upgrade --install $NACOS_DB_RELEASE \
    --set replicaCount=1 \
    --set mysql.allowEmptyRootPassword=false \
    --set mysql.mysqlRootPassword=$NACOS_DB_ROOT_PASS \
    --set mysql.mysqlUser=$NACOS_DB_USER \
    --set mysql.mysqlPassword=$NACOS_DB_PASS \
    --set mysql.mysqlDatabase=$NACOS_DB_NAME \
    $MYSQL_CHART -n $NAMESPACE
wait_statefulset "${NACOS_DB_RELEASE}-mysql" $NAMESPACE

echo "  -> 部署 Nacos 集群"
helm upgrade --install $NACOS_RELEASE \
    --set nacos.db.host=$NACOS_DB_HOST \
    --set nacos.db.username=$NACOS_DB_USER \
    --set nacos.db.name=$NACOS_DB_NAME \
    --set nacos.db.password=$NACOS_DB_PASS \
    $NACOS_CHART -n $NAMESPACE
wait_statefulset $NACOS_RELEASE $NAMESPACE

echo "  -> 部署 RabbitMQ"
helm upgrade --install $RABBITMQ_RELEASE $RABBITMQ_CHART -n $NAMESPACE
wait_deployment $RABBITMQ_RELEASE $NAMESPACE

# ============================================================
# 步骤 2: 部署 Train-Ticket MySQL
# ============================================================
echo -e "${YELLOW}[3/5] 部署 Train-Ticket MySQL${NC}"

if [ "$INDEPENDENT_DB" = true ]; then
    echo "  -> 独立数据库模式: 每个服务一个 MySQL 实例"
    SVC_LIST="assurance auth config consign-price consign contacts delivery food food-delivery inside-payment notification order-other order payment price route security station-food station ticket-office train-food train travel travel2 user voucher wait-order"
    for s in $SVC_LIST; do
        mysqlName="ts-$s"
        cleanup_mysql_pvc_if_release_missing "$mysqlName" "${mysqlName}-mysql" "$NAMESPACE"
        helm upgrade --install $mysqlName \
            --set replicaCount=1 \
            --set mysql.allowEmptyRootPassword=false \
            --set mysql.mysqlRootPassword=$TS_ROOT_PASSWORD \
            --set mysql.mysqlUser=$TS_USER \
            --set mysql.mysqlPassword=$TS_PASSWORD \
            --set mysql.mysqlDatabase=$TS_DB \
            $MYSQL_CHART -n $NAMESPACE >/dev/null
    done
    for s in $SVC_LIST; do
        mysqlName="ts-$s"
        wait_statefulset "${mysqlName}-mysql" $NAMESPACE
    done
else
    echo "  -> 统一数据库模式: 所有服务共享一个 MySQL 实例"
    TS_MYSQL_NAME="tsdb"
    cleanup_mysql_pvc_if_release_missing "$TS_MYSQL_NAME" "${TS_MYSQL_NAME}-mysql" "$NAMESPACE"
    helm upgrade --install $TS_MYSQL_NAME \
        --set replicaCount=1 \
        --set mysql.allowEmptyRootPassword=false \
        --set mysql.mysqlRootPassword=$TS_ROOT_PASSWORD \
        --set mysql.mysqlUser=$TS_USER \
        --set mysql.mysqlPassword=$TS_PASSWORD \
        --set mysql.mysqlDatabase=$TS_DB \
        $MYSQL_CHART -n $NAMESPACE >/dev/null
    wait_statefulset "${TS_MYSQL_NAME}-mysql" $NAMESPACE
fi

# ============================================================
# 步骤 3: 部署 Train-Ticket 服务
# ============================================================
echo -e "${YELLOW}[4/5] 部署 Train-Ticket 服务${NC}"

echo "  -> 部署 Secret"
kubectl apply -f $YAML_DIR/secret.yaml -n $NAMESPACE >/dev/null

echo "  -> 部署 Service"
kubectl apply -f $YAML_DIR/svc.yaml -n $NAMESPACE >/dev/null

if [ "$WITH_TRACING" = true ]; then
    echo "  -> 部署 Train-Ticket Deployments (含 SkyWalking Agent)"
    kubectl apply -f $YAML_DIR/sw_deploy.yaml -n $NAMESPACE >/dev/null
else
    echo "  -> 部署 Train-Ticket Deployments"
    kubectl apply -f $YAML_DIR/deploy.yaml -n $NAMESPACE >/dev/null
fi

# ============================================================
# 步骤 4: 可选组件
# ============================================================
if [ "$WITH_TRACING" = true ]; then
    echo -e "${YELLOW}[5/5] 部署 SkyWalking (Elasticsearch + OAP + UI)${NC}"
    kubectl apply -f "$SCRIPT_DIR/src/deployment/kubernetes-manifests/skywalking" -n $NAMESPACE
fi

if [ "$WITH_MONITORING" = true ]; then
    echo -e "${YELLOW}[5/5] 部署 Prometheus + Grafana 监控${NC}"
    kubectl apply -f "$SCRIPT_DIR/src/deployment/kubernetes-manifests/prometheus"
fi

# ============================================================
# 完成
# ============================================================
echo ""
echo -e "${GREEN}========================================${NC}"
echo -e "${GREEN}  部署完成!${NC}"
echo -e "${GREEN}========================================${NC}"
echo ""
echo "命名空间: $NAMESPACE"
echo ""

if [ "$WITH_MONITORING" = true ] || [ "$WITH_TRACING" = true ]; then
    echo "访问地址:"
    echo "  Train Ticket UI:  http://<Node-IP>:32677"
    if [ "$WITH_TRACING" = true ]; then
        echo "  SkyWalking UI:    http://<Node-IP>:30005"
    fi
    echo ""
fi

echo "查看 Pod 状态:"
echo "  kubectl get pods -n $NAMESPACE"
echo ""
