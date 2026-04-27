#!/usr/bin/env python3
import argparse
import csv
import os
import re
import shlex
import subprocess
import time
from datetime import datetime


def to_ms(value: str, unit: str) -> float:
    v = float(value)
    unit = unit.lower()
    if unit == "us":
        return v / 1000.0
    if unit == "ms":
        return v
    if unit == "s":
        return v * 1000.0
    if unit == "m":
        return v * 60000.0
    return v


def parse_qps_list(qps_text: str):
    return [int(x.strip()) for x in qps_text.split(",") if x.strip()]


def parse_wrk_output(output: str):
    data = {
        "latency_avg_ms": None,
        "latency_stdev_ms": None,
        "latency_max_ms": None,
        "latency_p50_ms": None,
        "latency_p90_ms": None,
        "latency_p95_ms": None,
        "latency_p99_ms": None,
        "requests_total": None,
        "duration_s": None,
        "requests_per_sec": None,
        "non2xx3xx": 0,
        "socket_errors_connect": 0,
        "socket_errors_read": 0,
        "socket_errors_write": 0,
        "socket_errors_timeout": 0,
        "error": "",
    }

    m = re.search(r"Latency\s+([0-9.]+)(us|ms|s|m)\s+([0-9.]+)(us|ms|s|m)\s+([0-9.]+)(us|ms|s|m)", output)
    if m:
        data["latency_avg_ms"] = to_ms(m.group(1), m.group(2))
        data["latency_stdev_ms"] = to_ms(m.group(3), m.group(4))
        data["latency_max_ms"] = to_ms(m.group(5), m.group(6))

    for p in ("50.000", "90.000", "95.000", "99.000"):
        pm = re.search(rf"{re.escape(p)}%\s+([0-9.]+)(us|ms|s|m)", output)
        if pm:
            data[f"latency_p{p.split('.')[0]}_ms"] = to_ms(pm.group(1), pm.group(2))

    m = re.search(r"([0-9]+)\s+requests\s+in\s+([0-9.]+)s", output)
    if m:
        data["requests_total"] = int(m.group(1))
        data["duration_s"] = float(m.group(2))

    m = re.search(r"Requests/sec:\s+([0-9.]+)", output)
    if m:
        data["requests_per_sec"] = float(m.group(1))

    m = re.search(r"Non-2xx or 3xx responses:\s+([0-9]+)", output)
    if m:
        data["non2xx3xx"] = int(m.group(1))

    m = re.search(r"Socket errors:\s+connect\s+([0-9]+),\s+read\s+([0-9]+),\s+write\s+([0-9]+),\s+timeout\s+([0-9]+)", output)
    if m:
        data["socket_errors_connect"] = int(m.group(1))
        data["socket_errors_read"] = int(m.group(2))
        data["socket_errors_write"] = int(m.group(3))
        data["socket_errors_timeout"] = int(m.group(4))

    return data


def build_wrk_cmd(args, qps: int):
    wrk_bin = args.wrk_bin
    if args.run_in_loadgen and wrk_bin == "/home/ubuntu/micro-services-app/DeathStarBench/wrk2/wrk":
        # In loadgen pod, use wrk from container PATH by default.
        wrk_bin = args.loadgen_wrk_bin

    cmd = [
        wrk_bin,
        "-t",
        str(args.threads),
        "-c",
        str(args.connections),
        "-d",
        args.duration,
        "--timeout",
        args.timeout,
        "-R",
        str(qps),
        "--latency",
        args.url,
    ]
    if args.distribution:
        cmd[1:1] = ["-D", args.distribution]
    return cmd


def get_loadgen_pod(namespace: str) -> str:
    cmd = [
        "kubectl",
        "get",
        "pods",
        "-n",
        namespace,
        "-l",
        "app=loadgen",
        "-o",
        "jsonpath={.items[0].metadata.name}",
    ]
    proc = subprocess.run(cmd, capture_output=True, text=True)
    pod = (proc.stdout or "").strip()
    if proc.returncode != 0 or not pod:
        raise RuntimeError(f"找不到 loadgen Pod(namespace={namespace})")
    return pod


def ensure_loadgen_pod(args) -> str:
    try:
        return get_loadgen_pod(args.loadgen_namespace)
    except RuntimeError:
        if not args.auto_apply_loadgen:
            raise RuntimeError(
                f"找不到 loadgen Pod(namespace={args.loadgen_namespace})，请先 kubectl apply -f loadgen.yaml。"
            )

    apply_cmd = ["kubectl", "apply", "-f", args.loadgen_yaml]
    print("loadgen Pod 不存在，自动执行:", " ".join(apply_cmd))
    proc = subprocess.run(apply_cmd, capture_output=True, text=True)
    if proc.returncode != 0:
        raise RuntimeError(
            "自动部署 loadgen 失败: " + ((proc.stderr or proc.stdout or "unknown error").strip())
        )

    deadline = time.time() + args.loadgen_wait_seconds
    while time.time() < deadline:
        cmd = [
            "kubectl",
            "get",
            "pods",
            "-n",
            args.loadgen_namespace,
            "-l",
            "app=loadgen",
            "-o",
            "jsonpath={.items[0].status.phase}",
        ]
        chk = subprocess.run(cmd, capture_output=True, text=True)
        phase = (chk.stdout or "").strip()
        if phase == "Running":
            return get_loadgen_pod(args.loadgen_namespace)
        time.sleep(2)

    raise RuntimeError(
        f"loadgen 未在 {args.loadgen_wait_seconds}s 内进入 Running，请检查 kubectl get pods -n {args.loadgen_namespace}"
    )


def run_wrk(args, qps: int):
    wrk_cmd = build_wrk_cmd(args, qps)

    if args.run_in_loadgen:
        pod = ensure_loadgen_pod(args)
        wrk_cmd_text = " ".join(shlex.quote(x) for x in wrk_cmd)
        cmd = [
            "kubectl",
            "exec",
            "-n",
            args.loadgen_namespace,
            pod,
            "--",
            "/bin/sh",
            "-lc",
            wrk_cmd_text,
        ]
        print(f"Running(in loadgen/{pod}): {wrk_cmd_text}")
    else:
        cmd = wrk_cmd
        print("Running:", " ".join(cmd))

    proc = subprocess.run(cmd, capture_output=True, text=True)
    output = (proc.stdout or "") + "\n" + (proc.stderr or "")
    return output, proc.returncode


def main():
    parser = argparse.ArgumentParser(description="Bookinfo latency benchmark with wrk")
    parser.add_argument("--wrk-bin", default="/home/ubuntu/micro-services-app/DeathStarBench/wrk2/wrk")
    parser.add_argument("--url", default="http://productpage.default:9080/productpage")
    parser.add_argument("--run-in-loadgen", action="store_true", default=True)
    parser.add_argument("--no-run-in-loadgen", dest="run_in_loadgen", action="store_false")
    parser.add_argument("--loadgen-namespace", default="loadgen")
    parser.add_argument("--loadgen-yaml", default="/home/ubuntu/deployment/app/bookinfo/loadgen.yaml")
    parser.add_argument("--loadgen-wrk-bin", default="wrk")
    parser.add_argument("--auto-apply-loadgen", action="store_true", default=True)
    parser.add_argument("--no-auto-apply-loadgen", dest="auto_apply_loadgen", action="store_false")
    parser.add_argument("--loadgen-wait-seconds", type=int, default=180)
    parser.add_argument("--qps", default="20,50,100,200")
    parser.add_argument("--distribution", default="", help="wrk2 distribution, e.g. exp; leave empty for compatibility")
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--connections", type=int, default=64)
    parser.add_argument("--duration", default="30s")
    parser.add_argument("--timeout", default="10s")
    parser.add_argument("--sleep-between", type=float, default=2.0)
    parser.add_argument("--output", default="bookinfo_latency.csv")
    parser.add_argument("--append", action="store_true", default=True, help="append to existing CSV instead of overwrite")
    parser.add_argument("--overwrite", dest="append", action="store_false", help="overwrite output CSV")
    args = parser.parse_args()

    qps_values = parse_qps_list(args.qps)

    fields = [
        "timestamp",
        "qps_target",
        "requests_total",
        "duration_s",
        "requests_per_sec",
        "latency_avg_ms",
        "latency_stdev_ms",
        "latency_max_ms",
        "latency_p50_ms",
        "latency_p90_ms",
        "latency_p95_ms",
        "latency_p99_ms",
        "non2xx3xx",
        "socket_errors_connect",
        "socket_errors_read",
        "socket_errors_write",
        "socket_errors_timeout",
        "error",
    ]

    file_exists = os.path.exists(args.output)
    file_non_empty = file_exists and os.path.getsize(args.output) > 0
    mode = "a" if args.append else "w"

    f = open(args.output, mode, newline="", encoding="utf-8")
    writer = csv.DictWriter(f, fieldnames=fields)

    if (not args.append) or (args.append and not file_non_empty):
        writer.writeheader()
        f.flush()

    try:
        for qps in qps_values:
            output, rc = run_wrk(args, qps)
            parsed = parse_wrk_output(output)
            parsed["qps_target"] = qps
            parsed["timestamp"] = datetime.now().isoformat(timespec="seconds")

            # If wrk failed or produced no parseable summary, keep an explicit error in CSV.
            if rc != 0 or parsed["requests_per_sec"] is None:
                first_line = (output.strip().splitlines() or ["unknown error"])[0]
                parsed["error"] = first_line[:300]
                print(f"qps={qps}, failed: {parsed['error']}")
            else:
                print(f"qps={qps}, p99={parsed['latency_p99_ms']}ms, rps={parsed['requests_per_sec']}")

            # Stream write: persist each completed QPS row immediately.
            writer.writerow(parsed)
            f.flush()
            time.sleep(args.sleep_between)
    finally:
        f.close()

    print(f"Saved CSV: {args.output}")


if __name__ == "__main__":
    main()
