# 使用

## 部署
```
make deploy DeployArgs="--with-tracing --with-monitoring"
```

## workload
作者提供了train-ticket-auto-query，使用test_query.py即可生成trace

## 提取traces
提供了2种格式的trace
````
python fetch_traces.py
```````

## 清理
```
make reset-deploy
```

# Debug
下面问题都可能会出现，按实际情况进行相应策略
## 连不上mysql server：没有设置主从
```
kubectl patch pod nacosdb-mysql-0 --patch "{\"metadata\":{\"labels\":{\"role\":\"leader\"}}}"
kubectl exec -it nacosdb-mysql-0 -- bash
mysql -uroot 
SET GLOBAL read_only = 0;
kubectl get endpoints nacosdb-mysql-leader -o wide
2次exit退出
```
类似的：
```
kubectl patch pod tsdb-mysql-0 --patch "{\"metadata\":{\"labels\":{\"role\":\"leader\"}}}"
kubectl exec -it tsdb-mysql-0 -- bash
mysql -uroot 
SET GLOBAL read_only = 0;
kubectl get endpoints tsdb-mysql-leader -o wide
```

## openebs-agent可能遇到Error: kernel module nvme_core not found
```
sudo modprobe nvme_core
lsmod | grep nvme_core
```

## nacos异常，直接重启
`kubectl rollout restart statefulset nacos`

## service name
- id=dHMtc2VhdC1zZXJ2aWNl.1, name=ts-seat-service
- id=dHMtaW5zaWRlLXBheW1lbnQtc2VydmljZQ==.1, name=ts-inside-payment-service
- id=dHMtY29uc2lnbi1zZXJ2aWNl.1, name=ts-consign-service
- id=dHMtYWRtaW4tYmFzaWMtaW5mby1zZXJ2aWNl.1, name=ts-admin-basic-info-service
- id=dHMtd2FpdC1vcmRlci1zZXJ2aWNl.1, name=ts-wait-order-service
- id=dHMtdHJhdmVsLXBsYW4tc2VydmljZQ==.1, name=ts-travel-plan-service
- id=dHMtdHJhaW4tc2VydmljZQ==.1, name=ts-train-service
- id=dHMtY2FuY2VsLXNlcnZpY2U=.1, name=ts-cancel-service
- id=dHMtYWRtaW4tb3JkZXItc2VydmljZQ==.1, name=ts-admin-order-service
- id=dHMtdHJhdmVsLXNlcnZpY2U=.1, name=ts-travel-service
- id=dHMtZm9vZC1kZWxpdmVyeS1zZXJ2aWNl.1, name=ts-food-delivery-service
- id=dHMtYXV0aC1zZXJ2aWNl.1, name=ts-auth-service
- id=dHMtdHJhaW4tZm9vZC1zZXJ2aWNl.1, name=ts-train-food-service
- id=dHMtcGF5bWVudC1zZXJ2aWNl.1, name=ts-payment-service
- id=dHMtc2VjdXJpdHktc2VydmljZQ==.1, name=ts-security-service
- id=dHMtc3RhdGlvbi1zZXJ2aWNl.1, name=ts-station-service
- id=dHMtZGVsaXZlcnktc2VydmljZQ==.1, name=ts-delivery-service
- id=dHMtcHJpY2Utc2VydmljZQ==.1, name=ts-price-service
- id=dHMtcm91dGUtc2VydmljZQ==.1, name=ts-route-service
- id=dHMtY29uc2lnbi1wcmljZS1zZXJ2aWNl.1, name=ts-consign-price-service
- id=dHMtZm9vZC1zZXJ2aWNl.1, name=ts-food-service
- id=dHMtY29uZmlnLXNlcnZpY2U=.1, name=ts-config-service
- id=dHMtY29udGFjdHMtc2VydmljZQ==.1, name=ts-contacts-service
- id=dHMtc3RhdGlvbi1mb29kLXNlcnZpY2U=.1, name=ts-station-food-service
- id=dHMtb3JkZXItb3RoZXItc2VydmljZQ==.1, name=ts-order-other-service
- id=dHMtdXNlci1zZXJ2aWNl.1, name=ts-user-service
- id=dHMtb3JkZXItc2VydmljZQ==.1, name=ts-order-service
- id=dHMtbm90aWZpY2F0aW9uLXNlcnZpY2U=.1, name=ts-notification-service
- id=dHMtdHJhdmVsMi1zZXJ2aWNl.1, name=ts-travel2-service
- id=dHMtYmFzaWMtc2VydmljZQ==.1, name=ts-basic-service
- id=dHMtcHJlc2VydmUtc2VydmljZQ==.1, name=ts-preserve-service
- id=dHMtcm91dGUtcGxhbi1zZXJ2aWNl.1, name=ts-route-plan-service
- id=dHMtcmVib29rLXNlcnZpY2U=.1, name=ts-rebook-service
- id=dHMtYWRtaW4tdHJhdmVsLXNlcnZpY2U=.1, name=ts-admin-travel-service
- id=dHMtYXNzdXJhbmNlLXNlcnZpY2U=.1, name=ts-assurance-service
- id=dHMtZXhlY3V0ZS1zZXJ2aWNl.1, name=ts-execute-service
- id=dHMtcHJlc2VydmUtb3RoZXItc2VydmljZQ==.1, name=ts-preserve-other-service
- id=dHMtYWRtaW4tcm91dGUtc2VydmljZQ==.1, name=ts-admin-route-service
- id=dHMtYWRtaW4tdXNlci1zZXJ2aWNl.1, name=ts-admin-user-service
- id=dHMtdmVyaWZpY2F0aW9uLWNvZGUtc2VydmljZQ==.1, name=ts-verification-code-service
- id=dHMtZ2F0ZXdheS1zZXJ2aWNl.1, name=ts-gateway-service
Total services: 41