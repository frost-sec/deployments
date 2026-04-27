#!/bin/bash

################################################################################
# Bookinfo 自动清理脚本
# 功能：自动定位并执行 cleanup.sh，清理所有 Bookinfo 相关资源
# 作者：AI Assistant
# 日期：2026-04-21
################################################################################

set -e  # 遇到错误立即退出

# 颜色定义
RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m' # No Color

# 日志函数
log_info() {
    echo -e "${BLUE}[INFO]${NC} $1"
}

log_success() {
    echo -e "${GREEN}[SUCCESS]${NC} $1"
}

log_warning() {
    echo -e "${YELLOW}[WARNING]${NC} $1"
}

log_error() {
    echo -e "${RED}[ERROR]${NC} $1"
}

# 清理函数
cleanup_bookinfo() {
    echo "======================================"
    echo "  Bookinfo 自动清理脚本"
    echo "======================================"
    echo ""
    
    # 查找 cleanup.sh 的路径
    SCRIPT_DIR="/deployment/bookinfo/istio-1.28.2/samples/bookinfo"
    CLEANUP_SCRIPT="$SCRIPT_DIR/platform/kube/cleanup.sh"
    
    log_info "正在查找清理脚本..."
    
    if [ ! -f "$CLEANUP_SCRIPT" ]; then
        log_warning "未找到 cleanup.sh 脚本: $CLEANUP_SCRIPT"
        log_info "尝试在当前目录查找..."
        
        # 尝试在当前目录查找
        CURRENT_DIR_CLEANUP=$(find . -name "cleanup.sh" -path "*/bookinfo/platform/kube/cleanup.sh" 2>/dev/null | head -1)
        
        if [ -n "$CURRENT_DIR_CLEANUP" ]; then
            CLEANUP_SCRIPT="$CURRENT_DIR_CLEANUP"
            SCRIPT_DIR=$(dirname $(dirname $(dirname "$CLEANUP_SCRIPT")))
            log_success "在当前目录找到脚本: $CLEANUP_SCRIPT"
        else
            log_error "无法找到 cleanup.sh 脚本！"
            log_info "请确保以下路径之一存在 cleanup.sh："
            log_info "  1. /deployment/bookinfo/istio-1.28.2/samples/bookinfo/platform/kube/cleanup.sh"
            log_info "  2. 当前目录下的 bookinfo/platform/kube/cleanup.sh"
            exit 1
        fi
    else
        log_success "找到清理脚本: $CLEANUP_SCRIPT"
    fi
    
    # 检查脚本是否可执行
    if [ ! -x "$CLEANUP_SCRIPT" ]; then
        log_warning "脚本不可执行，正在添加执行权限..."
        chmod +x "$CLEANUP_SCRIPT"
        log_success "已添加执行权限"
    fi
    
    # 检查 kubectl 是否可用
    if ! command -v kubectl &> /dev/null; then
        log_error "kubectl 命令未找到，请确保已安装 kubectl 并配置好 kubeconfig"
        exit 1
    fi
    
    # 检查 kubectl 连接
    if ! kubectl cluster-info &> /dev/null; then
        log_error "无法连接到 Kubernetes 集群"
        log_info "请检查："
        log_info "  1. kubeconfig 配置是否正确"
        log_info "  2. 集群是否正常运行"
        exit 1
    fi
    
    log_success "Kubernetes 集群连接正常"
    
    # 执行清理脚本
    echo ""
    log_info "开始执行清理脚本..."
    echo "--------------------------------------"
    
    if bash "$CLEANUP_SCRIPT"; then
        log_success "清理脚本执行成功！"
    else
        log_warning "清理脚本执行完成（可能有部分资源未找到）"
    fi
    
    echo "--------------------------------------"
    echo ""
    
    # 验证清理结果
    log_info "正在验证清理结果..."
    echo ""
    
    # 检查 Pods
    PODS=$(kubectl get pods 2>/dev/null | grep -E "details|productpage|ratings|reviews" | wc -l)
    if [ "$PODS" -eq 0 ]; then
        log_success "✓ 所有 Bookinfo Pods 已删除"
    else
        log_warning "⚠ 仍有 $PODS 个 Bookinfo Pods 存在"
    fi
    
    # 检查 Services
    SERVICES=$(kubectl get svc 2>/dev/null | grep -E "details|productpage|ratings|reviews" | wc -l)
    if [ "$SERVICES" -eq 0 ]; then
        log_success "✓ 所有 Bookinfo Services 已删除"
    else
        log_warning "⚠ 仍有 $SERVICES 个 Bookinfo Services 存在"
    fi
    
    # 检查 Gateway
    GATEWAYS=$(kubectl get gateway 2>/dev/null | grep -v NAME | wc -l)
    if [ "$GATEWAYS" -eq 0 ]; then
        log_success "✓ 所有 Gateway 已删除"
    else
        log_warning "⚠ 仍有 $GATEWAYS 个 Gateway 存在"
        kubectl get gateway 2>/dev/null
    fi
    
    # 检查 VirtualService
    VIRTUALSERVICES=$(kubectl get virtualservice 2>/dev/null | grep -v NAME | wc -l)
    if [ "$VIRTUALSERVICES" -eq 0 ]; then
        log_success "✓ 所有 VirtualService 已删除"
    else
        log_warning "⚠ 仍有 $VIRTUALSERVICES 个 VirtualService 存在"
        kubectl get virtualservice 2>/dev/null
    fi
    
    # 检查 DestinationRule
    DESTINATIONRULES=$(kubectl get destinationrule 2>/dev/null | grep -v NAME | wc -l)
    if [ "$DESTINATIONRULES" -eq 0 ]; then
        log_success "✓ 所有 DestinationRule 已删除"
    else
        log_warning "⚠ 仍有 $DESTINATIONRULES 个 DestinationRule 存在"
        kubectl get destinationrule 2>/dev/null
    fi
    
    echo ""
    log_info "清理完成总结："
    echo "--------------------------------------"
    echo "剩余 Pods: $PODS"
    echo "剩余 Services: $SERVICES"
    echo "剩余 Gateway: $GATEWAYS"
    echo "剩余 VirtualService: $VIRTUALSERVICES"
    echo "剩余 DestinationRule: $DESTINATIONRULES"
    echo "--------------------------------------"
    echo ""
    
    # 最终判断
    if [ "$PODS" -eq 0 ] && [ "$SERVICES" -eq 0 ] && [ "$GATEWAYS" -eq 0 ] && [ "$VIRTUALSERVICES" -eq 0 ] && [ "$DESTINATIONRULES" -eq 0 ]; then
        log_success "🎉 Bookinfo 应用已完全清理！"
        echo ""
        log_info "可以使用以下命令重新部署："
        log_info "  kubectl apply -f $SCRIPT_DIR/platform/kube/bookinfo.yaml"
        log_info "  kubectl apply -f $SCRIPT_DIR/networking/bookinfo-gateway.yaml"
    else
        log_warning "⚠ 部分资源可能未完全清理"
        log_info "建议手动检查并删除剩余资源"
    fi
    
    echo ""
    echo "======================================"
}

# 主函数
main() {
    # 捕获中断信号
    trap "log_warning '清理脚本被中断'; exit 1" INT TERM
    
    # 执行清理
    cleanup_bookinfo
    
    exit 0
}

# 执行主函数
main "$@"