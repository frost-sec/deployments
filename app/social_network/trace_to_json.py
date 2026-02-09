import json
from datetime import datetime

import requests

BASE_URL = "http://localhost:16686"  # Jaeger 的地址和端口
SERVICE = "compose-post-service"     # 要查询的 service 名
LIMIT = 20                           # 要提取的 trace 条数

def fetch_traces(base_url: str, service: str, limit: int) -> dict:
    """
    从 Jaeger 查询接口拉取 trace 数据，返回 JSON（Python dict）。
    """
    url = f"{base_url.rstrip('/')}/api/traces"
    params = {
        "service": service,
        "limit": limit,
        # 如有需要，也可以加上其它过滤参数，例如：
        # "lookback": "1h",
        # "maxDuration": "1s",
        # "minDuration": "10ms",
    }

    response = requests.get(url, params=params, timeout=10)
    response.raise_for_status()
    return response.json()


def save_traces_to_file(traces_json: dict, service: str, limit: int) -> str:
    """
    将 trace JSON 写入本地文件，返回文件名。
    """
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    filename = f"{service}_{limit}_{timestamp}.json"

    with open(filename, "w", encoding="utf-8") as f:
        # 这里保存的是 Jaeger API 返回的完整 JSON，
        # 如果只想要 data 里的 trace，可以改成 json.dump(traces_json.get("data", []), ...)
        json.dump(traces_json, f, ensure_ascii=False, indent=2)

    return filename


def main():
    print(f"从 Jaeger 拉取 service={SERVICE!r}, limit={LIMIT} 的 trace...")
    traces = fetch_traces(BASE_URL, SERVICE, LIMIT)
    output_file = save_traces_to_file(traces, SERVICE, LIMIT)
    print(f"trace 已保存到文件: {output_file}")


if __name__ == "__main__":
    main()
