#!/usr/bin/env python3
import argparse
import csv
import os
import re
import shlex
import socket
import subprocess
import tempfile
import time
from datetime import datetime
from typing import List, Optional, Tuple
from urllib.parse import urlparse, urlunparse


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
        "latency_sample_count": None,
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

    # wrk may output 0.00us percentiles when no latency sample is recorded.
    m = re.search(r"Total count\s*=\s*([0-9]+)", output)
    if m:
        sample_count = int(m.group(1))
        data["latency_sample_count"] = sample_count
        if sample_count == 0:
            data["latency_avg_ms"] = None
            data["latency_stdev_ms"] = None
            data["latency_max_ms"] = None
            data["latency_p50_ms"] = None
            data["latency_p90_ms"] = None
            data["latency_p95_ms"] = None
            data["latency_p99_ms"] = None
            if not data["error"]:
                data["error"] = "no latency samples recorded (wrk Total count=0, likely timeouts)"

    return data


def _is_loopback_host(host: str) -> bool:
    return host in {"127.0.0.1", "localhost", "::1"}


def _can_connect(host: str, port: int, timeout: float = 1.2) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _replace_url_host(url: str, host: str) -> str:
    parsed = urlparse(url)
    if not parsed.scheme or not parsed.netloc:
        return url
    port = parsed.port
    if port is None:
        return url
    netloc = f"{host}:{port}"
    return urlunparse((parsed.scheme, netloc, parsed.path, parsed.params, parsed.query, parsed.fragment))


def discover_node_ips() -> List[str]:
    try:
        out = subprocess.check_output(
            [
                "kubectl",
                "get",
                "nodes",
                "-o",
                "jsonpath={range .items[*]}{range .status.addresses[?(@.type=='InternalIP')]}{.address}{'\n'}{end}{end}",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=4,
        )
        ips = [line.strip() for line in out.splitlines() if line.strip()]
        return ips
    except (subprocess.SubprocessError, OSError):
        return []


def resolve_target_url(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname
    port = parsed.port
    if not host or port is None:
        return url

    if _is_loopback_host(host) and not _can_connect(host, port):
        for node_ip in discover_node_ips():
            if _can_connect(node_ip, port):
                switched = _replace_url_host(url, node_ip)
                print(f"[auto] localhost:{port} 不可达，切换到 {node_ip}:{port}")
                return switched
    return url


def try_start_port_forward(namespace: str, service: str, local_port: int, remote_port: int) -> Optional[subprocess.Popen]:
    cmd = [
        "kubectl",
        "-n",
        namespace,
        "port-forward",
        f"svc/{service}",
        f"{local_port}:{remote_port}",
        "--address",
        "127.0.0.1",
    ]
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            text=True,
        )
    except OSError:
        return None

    for _ in range(20):
        if proc.poll() is not None:
            return None
        if _can_connect("127.0.0.1", local_port, timeout=0.5):
            return proc
        time.sleep(0.2)

    try:
        proc.terminate()
    except OSError:
        pass
    return None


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
                f"找不到 loadgen Pod(namespace={args.loadgen_namespace})，请先 kubectl apply -f {args.loadgen_yaml}。"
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


def build_dapr_timeline_lua(args) -> str:
    # Build a temporary wrk lua script for Dapr invoke API.
    lua = f"""
math.randomseed(os.time())
math.random(); math.random(); math.random()

local max_user_index = {args.max_user_index}
local posts = {args.posts}
local endpoint = "{args.endpoint}"

request = function()
  local user_id = tostring(math.random(0, max_user_index - 1))
  local body = string.format('{{"user_id":"%s","user_tl":false,"earl_unix_milli":0,"posts":%d,"send_unix_ms":0}}', user_id, posts)
  local headers = {{}}
  headers["Content-Type"] = "application/json"
  return wrk.format("POST", endpoint, headers, body)
end
""".strip()
    fd, path = tempfile.mkstemp(prefix="wrk_dapr_timeline_", suffix=".lua")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(lua)
    return path


def build_legacy_mixed_lua(args) -> str:
    # Build a host-agnostic mixed workload script:
    # 60% read home timeline, 30% read user timeline, 10% compose post.
    lua = f"""
math.randomseed(os.time())
math.random(); math.random(); math.random()

local max_user_index = {args.max_user_index}
local charset = {{'q', 'w', 'e', 'r', 't', 'y', 'u', 'i', 'o', 'p', 'a', 's',
    'd', 'f', 'g', 'h', 'j', 'k', 'l', 'z', 'x', 'c', 'v', 'b', 'n', 'm', 'Q',
    'W', 'E', 'R', 'T', 'Y', 'U', 'I', 'O', 'P', 'A', 'S', 'D', 'F', 'G', 'H',
    'J', 'K', 'L', 'Z', 'X', 'C', 'V', 'B', 'N', 'M', '1', '2', '3', '4', '5',
    '6', '7', '8', '9', '0'}}
local decset = {{'1', '2', '3', '4', '5', '6', '7', '8', '9', '0'}}

local function stringRandom(length)
    if length > 0 then
        return stringRandom(length - 1) .. charset[math.random(1, #charset)]
    else
        return ""
    end
end

local function decRandom(length)
    if length > 0 then
        return decRandom(length - 1) .. decset[math.random(1, #decset)]
    else
        return ""
    end
end

local function read_home_timeline()
    local user_id = tostring(math.random(0, max_user_index - 1))
    local start = tostring(math.random(0, 100))
    local stop = tostring(start + 10)
    local query = "user_id=" .. user_id .. "&start=" .. start .. "&stop=" .. stop
    return wrk.format("GET", "/wrk2-api/home-timeline/read?" .. query, {{["Content-Type"]="application/x-www-form-urlencoded"}}, nil)
end

local function read_user_timeline()
    local user_id = tostring(math.random(0, max_user_index - 1))
    local start = tostring(math.random(0, 100))
    local stop = tostring(start + 10)
    local query = "user_id=" .. user_id .. "&start=" .. start .. "&stop=" .. stop
    return wrk.format("GET", "/wrk2-api/user-timeline/read?" .. query, {{["Content-Type"]="application/x-www-form-urlencoded"}}, nil)
end

local function compose_post()
    local user_index = math.random(0, max_user_index - 1)
    local username = "username_" .. tostring(user_index)
    local user_id = tostring(user_index)
    local text = stringRandom(256)
    local num_user_mentions = math.random(0, 5)
    local num_urls = math.random(0, 5)
    local num_media = math.random(0, 4)
    local media_ids = '['
    local media_types = '['

    for _ = 0, num_user_mentions, 1 do
        local user_mention_id
        while true do
            user_mention_id = math.random(0, max_user_index - 1)
            if user_index ~= user_mention_id then
                break
            end
        end
        text = text .. " @username_" .. tostring(user_mention_id)
    end

    for _ = 0, num_urls, 1 do
        text = text .. " http://" .. stringRandom(64)
    end

    for _ = 0, num_media, 1 do
        local media_id = decRandom(18)
        media_ids = media_ids .. "\\\"" .. media_id .. "\\\"," 
        media_types = media_types .. "\\\"png\\\"," 
    end

    media_ids = media_ids:sub(1, #media_ids - 1) .. "]"
    media_types = media_types:sub(1, #media_types - 1) .. "]"
    local body = "username=" .. username .. "&user_id=" .. user_id ..
            "&text=" .. text .. "&media_ids=" .. media_ids ..
            "&media_types=" .. media_types .. "&post_type=0"
    return wrk.format("POST", "/wrk2-api/post/compose", {{["Content-Type"]="application/x-www-form-urlencoded"}}, body)
end

request = function()
    local coin = math.random()
    if coin < 0.60 then
        return read_home_timeline()
    elseif coin < 0.90 then
        return read_user_timeline()
    else
        return compose_post()
    end
end
""".strip()
    fd, path = tempfile.mkstemp(prefix="wrk_legacy_mixed_", suffix=".lua")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(lua)
    return path


def run_wrk(args, qps: int, lua_script: str, target_url: str, log_fp) -> Tuple[str, int]:
    wrk_bin = args.wrk_bin
    if args.run_in_loadgen and wrk_bin == "/home/ubuntu/micro-services-app/DeathStarBench/wrk2/wrk":
        wrk_bin = args.loadgen_wrk_bin

    wrk_cmd = [
        wrk_bin,
        "-t",
        str(args.threads),
        "-c",
        str(args.connections),
        "-d",
        args.duration,
        "--timeout",
        args.timeout,
        "--latency",
        "-s",
        lua_script,
        target_url,
    ]

    if not args.disable_rate_limit:
        rate_args = ["-R", str(qps)]
        if args.distribution:
            rate_args[0:0] = ["-D", args.distribution]
        wrk_cmd[1:1] = rate_args

    if args.run_in_loadgen:
        pod = ensure_loadgen_pod(args)
        remote_lua_script = f"/tmp/{os.path.basename(lua_script)}"
        cp_cmd = [
            "kubectl",
            "-n",
            args.loadgen_namespace,
            "cp",
            lua_script,
            f"{pod}:{remote_lua_script}",
        ]
        cp_proc = subprocess.run(cp_cmd, capture_output=True, text=True)
        if cp_proc.returncode != 0:
            cp_output = (cp_proc.stdout or "") + "\n" + (cp_proc.stderr or "")
            log_fp.write(cp_output)
            log_fp.flush()
            return cp_output, cp_proc.returncode

        patched_wrk_cmd = list(wrk_cmd)
        patched_wrk_cmd[patched_wrk_cmd.index(lua_script)] = remote_lua_script
        wrk_cmd_text = " ".join(shlex.quote(x) for x in patched_wrk_cmd)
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
        print("Running:", " ".join(wrk_cmd))

    log_fp.write(f"\n=== qps={qps} @ {datetime.now().isoformat(timespec='seconds')} ===\n")
    log_fp.write("CMD: " + " ".join(cmd) + "\n")
    log_fp.flush()

    proc = subprocess.run(cmd, capture_output=True, text=True)
    output = (proc.stdout or "") + "\n" + (proc.stderr or "")
    if args.verbose_wrk and output:
        print(output, end="" if output.endswith("\n") else "\n")
    log_fp.write(output)
    log_fp.flush()
    return output, proc.returncode


def main():
    parser = argparse.ArgumentParser(description="Social Network latency benchmark with wrk")
    parser.add_argument("--wrk-bin", default="/home/ubuntu/micro-services-app/DeathStarBench/wrk2/wrk")
    parser.add_argument("--mode", choices=["dapr_timeline", "legacy_lua"], default="legacy_lua")
    parser.add_argument("--url", default="http://127.0.0.1:8080")
    parser.add_argument("--run-in-loadgen", action="store_true", default=False)
    parser.add_argument("--loadgen-namespace", default="loadgen")
    parser.add_argument("--loadgen-yaml", default="/home/ubuntu/deployment/app/bookinfo/loadgen.yaml")
    parser.add_argument("--loadgen-wrk-bin", default="wrk")
    parser.add_argument("--auto-apply-loadgen", action="store_true", default=True)
    parser.add_argument("--no-auto-apply-loadgen", dest="auto_apply_loadgen", action="store_false")
    parser.add_argument("--loadgen-wait-seconds", type=int, default=180)
    parser.add_argument("--in-cluster-url", default="http://dapr-socialnet-frontend-service.yanqizhang.svc.cluster.local:31989")
    parser.add_argument("--lua-script", default="/home/ubuntu/micro-services-app/DeathStarBench/socialNetwork/wrk2/scripts/social-network/read-home-timeline.lua")
    parser.add_argument("--endpoint", default="/v1.0/invoke/dapr-socialnet-frontend/method/timeline")
    parser.add_argument("--k8s-namespace", default="yanqizhang")
    parser.add_argument("--k8s-service", default="dapr-socialnet-frontend-service")
    parser.add_argument("--port-forward-local-port", type=int, default=18089)
    parser.add_argument("--max-user-index", type=int, default=962)
    parser.add_argument("--posts", type=int, default=10)
    parser.add_argument("--qps", default="10,20,50,100")
    parser.add_argument("--distribution", default="", help="optional wrk2 distribution, e.g. exp")
    parser.add_argument("--disable-rate-limit", action="store_true", default=False)
    parser.add_argument("--threads", type=int, default=4)
    parser.add_argument("--connections", type=int, default=128)
    parser.add_argument("--duration", default="30s")
    parser.add_argument("--timeout", default="10s")
    parser.add_argument("--sleep-between", type=float, default=2.0)
    parser.add_argument("--output", default="social_network_latency.csv")
    parser.add_argument("--append", action="store_true", default=True, help="append to existing CSV instead of overwrite")
    parser.add_argument("--overwrite", dest="append", action="store_false", help="overwrite output CSV")
    parser.add_argument("--stream-log", default="social_network_wrk_stream.log")
    parser.add_argument("--verbose-wrk", action="store_true", default=False, help="print full wrk output to terminal")
    args = parser.parse_args()

    qps_values = parse_qps_list(args.qps)
    pf_proc = None

    fields = [
        "timestamp",
        "qps_target",
        "target_url",
        "wrk_exit_code",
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
        "latency_sample_count",
        "error",
    ]

    file_exists = os.path.exists(args.output)
    file_non_empty = file_exists and os.path.getsize(args.output) > 0
    csv_mode = "a" if args.append else "w"
    log_exists = os.path.exists(args.stream_log)
    log_mode = "a" if (args.append and log_exists) else "w"

    tmp_lua = None
    try:
        if args.mode == "dapr_timeline":
            tmp_lua = build_dapr_timeline_lua(args)
            lua_script = tmp_lua
            target_url = args.url
        else:
            # Prefer generated script to avoid hardcoded localhost in upstream lua.
            # Default legacy workload is mixed to reflect real behavior.
            tmp_lua = build_legacy_mixed_lua(args)
            lua_script = tmp_lua
            target_url = args.url

        if args.run_in_loadgen:
            parsed_target = urlparse(target_url)
            if parsed_target.hostname and _is_loopback_host(parsed_target.hostname):
                target_url = args.in_cluster_url
                print(f"[auto] run-in-loadgen 模式下切换目标地址为 {target_url}")
        else:
            target_url = resolve_target_url(target_url)
            parsed_target = urlparse(target_url)
            if parsed_target.hostname and parsed_target.port and _is_loopback_host(parsed_target.hostname):
                if not _can_connect(parsed_target.hostname, parsed_target.port):
                    pf_proc = try_start_port_forward(
                        args.k8s_namespace,
                        args.k8s_service,
                        args.port_forward_local_port,
                        parsed_target.port,
                    )
                    if pf_proc:
                        target_url = _replace_url_host(target_url, "127.0.0.1")
                        target_url = target_url.replace(
                            f":{parsed_target.port}",
                            f":{args.port_forward_local_port}",
                            1,
                        )
                        print(
                            f"[auto] 启动 port-forward svc/{args.k8s_service} "
                            f"127.0.0.1:{args.port_forward_local_port}->{parsed_target.port}"
                        )
                    else:
                        print(
                            f"[warn] localhost:{parsed_target.port} 不可达，且自动 port-forward 失败。"
                            "可手动传 --url http://<node-ip>:31989 或先检查 Service/Pod 状态。"
                        )

        print(f"Target URL: {target_url}")

        with open(args.stream_log, log_mode, encoding="utf-8") as log_fp, open(
            args.output, csv_mode, newline="", encoding="utf-8"
        ) as csv_fp:
            if log_mode == "a":
                log_fp.write("\n\n")
                log_fp.write(f"=== APPEND RUN @ {datetime.now().isoformat(timespec='seconds')} ===\n")
            writer = csv.DictWriter(csv_fp, fieldnames=fields)
            if (not args.append) or (args.append and not file_non_empty):
                writer.writeheader()
                csv_fp.flush()

            for qps in qps_values:
                output, return_code = run_wrk(args, qps, lua_script, target_url, log_fp)
                parsed = parse_wrk_output(output)
                parsed["qps_target"] = qps
                parsed["timestamp"] = datetime.now().isoformat(timespec="seconds")
                parsed["wrk_exit_code"] = return_code
                parsed["target_url"] = target_url

                if return_code != 0 or parsed["requests_per_sec"] is None:
                    first_line = (output.strip().splitlines() or ["unknown error"])[0]
                    parsed["error"] = first_line[:300]
                    print(f"qps={qps}, failed: {parsed['error']}")
                else:
                    if parsed.get("latency_sample_count") == 0 and not parsed.get("error"):
                        parsed["error"] = "no latency samples recorded (all requests timed out or aborted)"
                    print(
                        f"qps={qps}, exit={return_code}, "
                        f"p99={parsed['latency_p99_ms']}ms, rps={parsed['requests_per_sec']}"
                    )

                writer.writerow(parsed)
                csv_fp.flush()
                time.sleep(args.sleep_between)
    finally:
        if pf_proc is not None and pf_proc.poll() is None:
            try:
                pf_proc.terminate()
                pf_proc.wait(timeout=3)
            except (subprocess.SubprocessError, OSError):
                pass
        if tmp_lua and os.path.exists(tmp_lua):
            os.remove(tmp_lua)

    print(f"Saved CSV: {args.output}")
    print(f"Saved stream log: {args.stream_log}")


if __name__ == "__main__":
    main()
