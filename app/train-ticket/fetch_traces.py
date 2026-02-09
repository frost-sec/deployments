import requests
import json
from datetime import datetime, timedelta

# ================= 配置区域 =================

# SkyWalking OAP GraphQL 入口
SKYWALKING_GRAPHQL = "http://10.96.1.192:12800/graphql"

# 时间窗口：默认最近 1 小时
TIME_WINDOW_HOURS = 1

# BasicTraces 分页参数
PAGE_SIZE = 50          # 每页拉多少条 BasicTrace
MAX_PAGES = 20          # 最多多少页（防止数据量过大）

# 最多拉多少条 trace 的详细 spans（避免一次性打爆 OAP）
MAX_TRACE_DETAILS = 200

# ==========================================

END_TIME = datetime.now()
START_TIME = END_TIME - timedelta(hours=TIME_WINDOW_HOURS)

def fmt_duration(dt: datetime) -> str:
    return dt.strftime("%Y%m%d%H%M")


def fmt_human(dt: datetime) -> str:
    """人类可读格式，仅用于打印"""
    return dt.strftime("%Y-%m-%d %H:%M:%S")


BASIC_TRACES_QUERY = """
query queryTraces($condition: TraceQueryCondition) {
  traces: queryBasicTraces(condition: $condition) {
    total
    traces {
      traceIds
      endpointNames
      duration
      start
      isError
    }
  }
}
"""

TRACE_DETAIL_QUERY = """
query traceDetail($traceId: ID!) {
  trace: queryTrace(traceId: $traceId) {
    spans {
      segmentId
      spanId
      parentSpanId
      endpointName
      startTime
      endTime
      isError
    }
  }
}
"""

def call_graphql(query: str, variables: dict):
    payload = {
        "query": query,
        "variables": variables
    }
    resp = requests.post(SKYWALKING_GRAPHQL, json=payload)
    resp.raise_for_status()
    data = resp.json()
    if "errors" in data:
        raise RuntimeError(f"GraphQL error: {data['errors']}")
    return data["data"]

def fetch_basic_traces(page_size=PAGE_SIZE, max_pages=MAX_PAGES):
    """
    拉取时间窗口内的 BasicTrace 列表（不按服务过滤）.
    返回的每项包含：traceIds, endpointNames, duration, start, isError。
    """
    all_traces = []
    page_num = 1

    while page_num <= max_pages:
        condition = {
            "queryDuration": {
                "start": fmt_duration(START_TIME),
                "end": fmt_duration(END_TIME),
                "step": "MINUTE"
            },
            "traceState": "ALL",
            "queryOrder": "BY_START_TIME",
            "paging": {
                "pageNum": page_num,
                "pageSize": page_size,
                "needTotal": page_num == 1
            }
        }

        data = call_graphql(BASIC_TRACES_QUERY, {"condition": condition})
        traces_wrapper = data["traces"]
        total = traces_wrapper.get("total", 0)
        traces = traces_wrapper.get("traces", [])

        print(f"Page {page_num}: got {len(traces)} traces (total={total})")

        if not traces:
            break

        all_traces.extend(traces)

        if len(traces) < page_size:
            break

        page_num += 1

    print(f"\n=== Total basic traces collected: {len(all_traces)} ===")
    return all_traces


def fetch_trace_detail(trace_id: str):
    """按 traceId 拉取完整 spans 列表"""
    data = call_graphql(TRACE_DETAIL_QUERY, {"traceId": trace_id})
    trace = data.get("trace")
    if not trace:
        return []
    return trace.get("spans", [])

def main():
    print("=== SkyWalking trace fetch ===")
    print(f"Time window (human)   : {fmt_human(START_TIME)} -> {fmt_human(END_TIME)}")
    print(f"Time window (Duration): {fmt_duration(START_TIME)} -> {fmt_duration(END_TIME)}\n")

    # 2. 拉 BasicTrace 列表
    basic_traces = fetch_basic_traces()

    # 3. 对前 N 条 trace 拉取详细 spans
    traces_with_spans = []
    detail_count = 0

    for bt in basic_traces:
        trace_ids = bt.get("traceIds") or []
        if not trace_ids:
            continue

        # 一个 BasicTrace 可能有多个 traceId，这里先取第一个
        trace_id = trace_ids[0]

        spans = fetch_trace_detail(trace_id)
        detail_count += 1

        traces_with_spans.append({
            "traceId": trace_id,
            "endpointNames": bt.get("endpointNames"),
            "duration": bt.get("duration"),
            "start": bt.get("start"),
            "isError": bt.get("isError"),
            "spans": spans,
        })

        print(f"Fetched detail for traceId={trace_id}, spans={len(spans)}")

        if detail_count >= MAX_TRACE_DETAILS:
            print(f"\nReached MAX_TRACE_DETAILS={MAX_TRACE_DETAILS}, stop fetching more details.")
            break

    print(f"\n=== Total traces with spans: {len(traces_with_spans)} ===")

    # 4. 写出到文件
    output = {
        "time_window": {
            "start": fmt_duration(START_TIME),
            "end": fmt_duration(END_TIME),
            "human_start": fmt_human(START_TIME),
            "human_end": fmt_human(END_TIME),
        },
        "traces": traces_with_spans
    }

    with open("traces_with_spans.json", "w", encoding="utf-8") as f:
        json.dump(output, f, ensure_ascii=False, indent=2)

    print('\nSaved detailed traces to "traces_with_spans.json"')


if __name__ == "__main__":
    main()
