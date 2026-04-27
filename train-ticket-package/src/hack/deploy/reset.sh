#!/bin/bash

TT_ROOT=$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )

source "$TT_ROOT/utils.sh"

namespace="$1"

kubectl delete -f deployment/kubernetes-manifests/quickstart-k8s/yamls -n $namespace --ignore-not-found=true

helm ls -n $namespace | awk '$1 ~ /^ts-/ {print $1}' | xargs -r helm uninstall -n $namespace

helm uninstall $rabbitmqRelease -n $namespace >/dev/null 2>&1 || true
helm uninstall $nacosRelease -n $namespace >/dev/null 2>&1 || true
helm uninstall $nacosDBRelease -n $namespace >/dev/null 2>&1 || true

kubectl get pvc -n "$namespace" --no-headers -o custom-columns=NAME:.metadata.name \
	| awk '/^data-(nacosdb-mysql|tsdb-mysql|ts-.*-mysql)-[0-9]+$/ {print $1}' \
	| xargs -r -I{} kubectl -n "$namespace" delete pvc {} --ignore-not-found=true >/dev/null


kubectl delete -f deployment/kubernetes-manifests/skywalking -n $namespace --ignore-not-found=true

