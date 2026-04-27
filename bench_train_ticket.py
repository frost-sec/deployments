#!/usr/bin/env python3
import argparse
import csv
import http.cookiejar
import json
import re
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path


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


def build_http_opener():
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))


def is_http_reachable(url: str, timeout: float = 2.0) -> bool:
    req = urllib.request.Request(url, method="GET")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 500
    except Exception:
        return False


def detect_gateway_base_url() -> str:
    # 1) Prefer NodePort reachable from host machine.
    try:
        node_port = subprocess.check_output(
            [
                "kubectl",
                "-n",
                "default",
                "get",
                "svc",
                "ts-gateway-service",
                "-o",
                "jsonpath={.spec.ports[0].nodePort}",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        node_port = ""

    if node_port:
        node_ips = []
        try:
            ips = subprocess.check_output(
                [
                    "kubectl",
                    "get",
                    "nodes",
                    "-o",
                    "jsonpath={range .items[*]}{.status.addresses[?(@.type==\"InternalIP\")].address}{\"\\n\"}{end}",
                ],
                text=True,
                stderr=subprocess.DEVNULL,
            )
            node_ips = [x.strip() for x in ips.splitlines() if x.strip()]
        except Exception:
            node_ips = []

        for ip in node_ips:
            candidate = f"http://{ip}:{node_port}"
            if is_http_reachable(f"{candidate}/api/v1/verifycode/generate"):
                return candidate

    # 2) Fallback to ClusterIP:port (works only if host can route into Service CIDR).
    try:
        out = subprocess.check_output(
            [
                "kubectl",
                "-n",
                "default",
                "get",
                "svc",
                "ts-gateway-service",
                "-o",
                "jsonpath={.spec.clusterIP}:{.spec.ports[0].port}",
            ],
            text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
        if out and ":" in out:
            candidate = f"http://{out}"
            if is_http_reachable(f"{candidate}/api/v1/verifycode/generate"):
                return candidate
    except Exception:
        pass

    raise RuntimeError(
        "自动探测不到可达的 ts-gateway-service 地址。"
        "请显式传入 --base-url，例如: --base-url http://222.201.145.50:30467"
    )


def fetch_token(base_url: str, username: str, password: str, verify_code: str) -> str:
    opener = build_http_opener()

    verify_req = urllib.request.Request(f"{base_url}/api/v1/verifycode/generate", method="GET")
    try:
        opener.open(verify_req, timeout=10).read()
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="ignore")[:300]
        except Exception:
            pass
        raise RuntimeError(f"验证码接口返回 HTTP {e.code}: {body}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"验证码接口不可达: {base_url}/api/v1/verifycode/generate, err={e}") from e

    body = json.dumps(
        {
            "username": username,
            "password": password,
            "verificationCode": verify_code,
        }
    ).encode("utf-8")

    login_req = urllib.request.Request(
        f"{base_url}/api/v1/users/login",
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        raw = opener.open(login_req, timeout=10).read().decode("utf-8", errors="ignore")
    except urllib.error.HTTPError as e:
        body = ""
        try:
            body = e.read().decode("utf-8", errors="ignore")[:300]
        except Exception:
            pass
        raise RuntimeError(f"登录接口返回 HTTP {e.code}: {body}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(f"登录接口不可达: {base_url}/api/v1/users/login, err={e}") from e

    try:
        token = json.loads(raw).get("data", {}).get("token")
    except Exception:
        token = None

    if not token:
        m = re.search(r'"token"\s*:\s*"([^"]+)"', raw)
        token = m.group(1) if m else None

    if not token:
        raise RuntimeError("登录成功但未解析到 token")

    return token


def build_temp_lua(lua_template: Path, token: str) -> str:
    content = lua_template.read_text(encoding="utf-8")
    auth_line = f'wrk.headers["Authorization"] = "Bearer {token}"'

    if 'wrk.headers["Authorization"]' in content:
        content = re.sub(
            r'^wrk\.headers\["Authorization"\].*$',
            auth_line,
            content,
            flags=re.MULTILINE,
        )
    else:
        content = content.rstrip() + "\n" + auth_line + "\n"

    tmp = tempfile.NamedTemporaryFile(mode="w", suffix=".lua", delete=False, encoding="utf-8")
    tmp.write(content)
    tmp.flush()
    tmp.close()
    return tmp.name


def resolve_lua_template(lua_template_arg: str) -> Path:
    script_dir = Path(__file__).resolve().parent

    candidates = []
    raw = Path(lua_template_arg)

    # 1) User-provided path (absolute or cwd-relative).
    candidates.append(raw if raw.is_absolute() else (Path.cwd() / raw))

    # 2) Common workspace-relative locations.
    candidates.extend(
        [
            script_dir / "query.lua",
            script_dir.parent / "train-ticket" / "query.lua",
            Path("/home/ubuntu/deployment/app/train-ticket/query.lua"),
            Path("/home/ubuntu/xa_jiang/Tracezip/deployment/app/train-ticket/query.lua"),
        ]
    )

    seen = set()
    deduped = []
    for c in candidates:
        p = c.resolve()
        if str(p) not in seen:
            seen.add(str(p))
            deduped.append(p)

    for p in deduped:
        if p.exists():
            return p

    searched = "\n".join(f"- {p}" for p in deduped)
    raise FileNotFoundError(
        "Lua 模板不存在，已尝试以下路径:\n"
        f"{searched}\n"
        "可通过 --lua-template 显式指定文件。"
    )


def run_wrk(args, qps: int, lua_file: str):
    cmd = [
        args.wrk_bin,
        "-D",
        args.arrival_dist,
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
        "-s",
        lua_file,
        args.url,
    ]
    print("Running:", " ".join(cmd))
    proc = subprocess.run(cmd, capture_output=True, text=True)
    combined = (proc.stdout or "") + "\n" + (proc.stderr or "")
    return combined, proc.returncode, cmd


def dump_raw_output(raw_output_dir: str, qps: int, output: str):
    if not raw_output_dir:
        return None

    out_dir = Path(raw_output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    ts = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_file = out_dir / f"wrk_qps{qps}_{ts}.log"
    out_file.write_text(output, encoding="utf-8", errors="ignore")
    return str(out_file)


def main():
    parser = argparse.ArgumentParser(description="Train-Ticket latency benchmark with wrk")
    parser.add_argument("--wrk-bin", default="/home/ubuntu/micro-services-app/DeathStarBench/wrk2/wrk")
    parser.add_argument("--base-url", default=None)
    parser.add_argument("--url", default=None)
    parser.add_argument("--lua-template", default="/home/ubuntu/xa_jiang/Tracezip/deployment/app/train-ticket/query.lua")
    parser.add_argument("--username", default="fdse_microservice")
    parser.add_argument("--password", default="111111")
    parser.add_argument("--verify-code", default="1234")
    parser.add_argument("--qps", default="20,50,100,200")
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--connections", type=int, default=400)
    parser.add_argument("--duration", default="30s")
    parser.add_argument("--timeout", default="20s")
    parser.add_argument("--arrival-dist", choices=["fixed", "exp"], default="fixed")
    parser.add_argument("--sleep-between", type=float, default=2.0)
    parser.add_argument("--output", default="train_ticket_latency.csv")
    parser.add_argument("--raw-output-dir", default=None, help="保存每轮 wrk 原始输出日志的目录")
    parser.add_argument("--continue-on-error", action="store_true", help="某一轮 wrk 失败时继续后续 qps")
    args = parser.parse_args()

    if not args.base_url:
        args.base_url = detect_gateway_base_url()
    if not args.url:
        args.url = f"{args.base_url}/api/v1/travelservice/trips/left"

    lua_template = resolve_lua_template(args.lua_template)

    token = fetch_token(args.base_url, args.username, args.password, args.verify_code)
    lua_file = build_temp_lua(lua_template, token)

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
        "wrk_exit_code",
        "wrk_raw_log",
        "target_url",
    ]

    with open(args.output, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fields)
        writer.writeheader()
        f.flush()

        try:
            for qps in qps_values:
                output, wrk_exit_code, wrk_cmd = run_wrk(args, qps, lua_file)
                parsed = parse_wrk_output(output)
                parsed["qps_target"] = qps
                parsed["timestamp"] = datetime.now().isoformat(timespec="seconds")
                parsed["wrk_exit_code"] = wrk_exit_code
                parsed["wrk_raw_log"] = dump_raw_output(args.raw_output_dir, qps, output)
                parsed["target_url"] = args.url

                writer.writerow(parsed)
                f.flush()

                print(f"[{parsed['timestamp']}] qps={qps}, p99={parsed['latency_p99_ms']}ms, rps={parsed['requests_per_sec']}")

                if wrk_exit_code != 0:
                    msg = f"qps={qps} wrk 退出码={wrk_exit_code}, cmd={' '.join(wrk_cmd)}"
                    if args.continue_on_error:
                        print(f"WARNING: {msg}")
                    else:
                        raise RuntimeError(msg)

                time.sleep(args.sleep_between)
        finally:
            try:
                Path(lua_file).unlink(missing_ok=True)
            except Exception:
                pass

    print(f"Finished. All streaming data saved to CSV: {args.output}")

if __name__ == "__main__":
    main()