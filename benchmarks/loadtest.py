"""fina_rag 压测：三档阶梯加压，统计 QPS / RPS / P50 / P95 / P99。

用法（后端需已启动，单 worker）：

    uv run python benchmarks/loadtest.py                      # 默认 5 分钟，自动定档
    uv run python benchmarks/loadtest.py --levels 2,4,8       # 手动指定并发档位
    uv run python benchmarks/loadtest.py --no-stream          # 只压轻量与只读接口
    uv run python benchmarks/loadtest.py --duration 60        # 缩短时长试跑

并发档位按本机剩余内存与 CPU 核心数自动收敛，公式见 plan_levels()。
报告写入 benchmarks/reports/，每次运行生成一份 Markdown 与一份 JSON。
"""

from __future__ import annotations

import argparse
import asyncio
import ctypes
import json
import math
import platform
import random
import re
import statistics
import sys
import time
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent
REPORT_DIR = ROOT / "reports"

# 留给操作系统与后端进程的内存，以及每个在途请求的粗略开销
RESERVE_GB = 1.0
PER_REQUEST_GB = 0.25
MAX_LEVEL = 16

# 检索用例轮换的问题，指向 Milvus 中已有的法规文档
QUERIES = [
    "商业银行资本管理办法对资本充足率有什么要求？",
    "存款保险条例规定的最高偿付限额是多少？",
    "证券法对内幕交易有哪些禁止性规定？",
    "保险法中保险合同成立与生效的条件是什么？",
    "证券投资基金法对基金募集有什么要求？",
    "上市公司信息披露管理办法对定期报告的披露时限是怎么规定的？",
    "商业银行资本管理办法和证券法分别如何要求风险控制？",
    "今天天气怎么样？",
]


@dataclass
class Case:
    name: str
    method: str
    path: str
    weight: int
    expect: tuple[int, ...] = (200,)
    auth: bool = False
    bad_token: bool = False
    stream: bool = False
    note: str = ""


@dataclass
class Sample:
    case: str
    stage: int
    status: int | None
    ok: bool
    latency_ms: float
    ttft_ms: float | None
    bytes: int
    error: str | None


@dataclass
class StageStat:
    index: int
    concurrency: int
    seconds: float
    samples: list[Sample] = field(default_factory=list)


# --------------------------------------------------------------------------- 本机资源
def detect_memory() -> tuple[float | None, float | None]:
    """返回 (总内存 GB, 可用内存 GB)，取不到时返回 None。"""
    if sys.platform == "win32":
        class _Mem(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        stat = _Mem()
        stat.dwLength = ctypes.sizeof(stat)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
            return stat.ullTotalPhys / 2**30, stat.ullAvailPhys / 2**30
        return None, None

    meminfo = Path("/proc/meminfo")
    if meminfo.exists():
        values = {}
        for line in meminfo.read_text(encoding="utf-8").splitlines():
            key, _, rest = line.partition(":")
            values[key] = int(rest.split()[0]) * 1024
        total = values.get("MemTotal")
        avail = values.get("MemAvailable", values.get("MemFree"))
        if total and avail:
            return total / 2**30, avail / 2**30
    return None, None


def _cpu_times() -> tuple[int, int, int] | None:
    """返回 (空闲, 内核, 用户) 累计时间，单位由平台决定。"""
    if sys.platform == "win32":
        idle, kernel, user = (ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong())
        if ctypes.windll.kernel32.GetSystemTimes(
            ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)
        ):
            return idle.value, kernel.value, user.value
        return None
    stat = Path("/proc/stat")
    if stat.exists():
        parts = stat.read_text(encoding="utf-8").splitlines()[0].split()[1:]
        nums = [int(x) for x in parts]
        idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
        return idle, sum(nums), sum(nums[:3])
    return None


def cpu_percent(prev: tuple[int, int, int] | None) -> tuple[float | None, tuple[int, int, int] | None]:
    """两次采样之间的整机 CPU 使用率。"""
    now = _cpu_times()
    if now is None or prev is None:
        return None, now
    idle_d = now[0] - prev[0]
    total_d = (now[1] + now[2]) - (prev[1] + prev[2])
    if total_d <= 0:
        return None, now
    return max(0.0, 100.0 * (1 - idle_d / total_d)), now


def plan_levels(cores: int, free_gb: float | None, override: list[int] | None) -> tuple[list[int], str]:
    """按剩余内存与核心数收敛并发档位。

    CPU 上限取核心数的一半；内存上限取 (可用内存 - 预留) / 每请求开销。
    取两者较小值作为最高档，再拆成三档阶梯。命令行可覆盖。
    """
    if override:
        return override, "命令行 --levels 指定"

    by_cpu = max(1, cores // 2)
    if free_gb is None:
        budget, basis = by_cpu, f"可用内存未知，只按核心数收敛（{cores} 核 → {by_cpu}）"
    else:
        usable = free_gb - RESERVE_GB
        by_mem = max(1, int(usable / PER_REQUEST_GB))
        budget = min(by_cpu, by_mem)
        basis = (
            f"CPU {cores} 核 → 上限 {by_cpu}；可用内存 {free_gb:.1f} GB − 预留 {RESERVE_GB} GB "
            f"= {usable:.1f} GB，按每在途请求 {PER_REQUEST_GB} GB → 上限 {by_mem}；取小值 {budget}"
        )
    budget = min(budget, MAX_LEVEL)
    levels = sorted({max(1, budget // 3), max(1, budget * 2 // 3), budget})
    while len(levels) < 3 and levels[-1] < budget:
        levels.append(levels[-1] + 1)
    return levels, basis


# --------------------------------------------------------------------------- 统计
def percentile(values: list[float], p: float) -> float | None:
    """最近秩法：第 k 个值，k = ceil(p/100 * n)。"""
    if not values:
        return None
    ordered = sorted(values)
    k = max(1, math.ceil(p / 100 * len(ordered)))
    return ordered[k - 1]


def summarize(samples: list[Sample], seconds: float) -> dict:
    lat = [s.latency_ms for s in samples]
    ok = [s for s in samples if s.ok]
    ttft = [s.ttft_ms for s in samples if s.ttft_ms is not None]
    codes: dict[str, int] = {}
    errors: dict[str, int] = {}
    for s in samples:
        key = str(s.status) if s.status is not None else "异常"
        codes[key] = codes.get(key, 0) + 1
        if s.error:
            errors[s.error] = errors.get(s.error, 0) + 1
    return {
        "requests": len(samples),
        "success": len(ok),
        "failed": len(samples) - len(ok),
        "success_rate": (len(ok) / len(samples) * 100) if samples else None,
        "qps": len(samples) / seconds if seconds else None,
        "rps": len(ok) / seconds if seconds else None,
        "p50": percentile(lat, 50),
        "p95": percentile(lat, 95),
        "p99": percentile(lat, 99),
        "avg": statistics.fmean(lat) if lat else None,
        "max": max(lat) if lat else None,
        "ttft_p50": percentile(ttft, 50),
        "ttft_p95": percentile(ttft, 95),
        "ttft_p99": percentile(ttft, 99),
        "ttft_samples": len(ttft),
        "bytes": sum(s.bytes for s in samples),
        "throughput_kbps": (sum(s.bytes for s in samples) / 1024 / seconds) if seconds else None,
        "codes": codes,
        "errors": errors,
    }


def fmt(value: float | None, digits: int = 1) -> str:
    return "-" if value is None else f"{value:.{digits}f}"


# --------------------------------------------------------------------------- 压测执行
def build_cases(username: str, password: str, with_stream: bool, stream_weight: int) -> list[Case]:
    cases = [
        Case("health", "GET", "/health", 15, note="存活检查，无外部依赖"),
        Case("auth_me", "GET", "/api/auth/me", 20, auth=True, note="令牌校验"),
        Case("chat_sessions", "GET", "/api/chat/sessions", 20, auth=True, note="MongoDB 会话列表"),
        Case("ingest_tasks", "GET", "/api/ingest/tasks?limit=20", 15, auth=True, note="PostgreSQL 导入历史"),
        Case("login", "POST", "/api/auth/login", 5, note="Argon2id 校验，CPU 密集"),
        Case("unauthorized", "GET", "/api/auth/me", 10, expect=(401,), bad_token=True, note="无效令牌应返回 401"),
    ]
    if with_stream:
        cases.append(
            Case(
                "chat_stream",
                "POST",
                "/api/chat/stream",
                stream_weight,
                auth=True,
                stream=True,
                note="完整检索链路：意图 + 三路召回 + 融合 + 重排 + 生成，写入会话",
            )
        )
    return cases


async def run_case(
    client: httpx.AsyncClient,
    base: str,
    token: str,
    case: Case,
    query: str,
    stage: int,
    samples: list[Sample],
    username: str,
    password: str,
) -> None:
    headers = {}
    if case.auth:
        headers["Authorization"] = f"Bearer {token}"
    elif case.bad_token:
        headers["Authorization"] = "Bearer invalid.token.value"

    body = None
    if case.name == "login":
        body = {"username": username, "password": password}
    elif case.stream:
        body = {"session_id": None, "query": query}

    start = time.perf_counter()
    ttft: float | None = None
    size = 0
    status: int | None = None
    error: str | None = None
    try:
        if case.stream:
            pending = b""
            async with client.stream(case.method, base + case.path, json=body, headers=headers) as resp:
                status = resp.status_code
                async for chunk in resp.aiter_bytes():
                    if not chunk:
                        continue
                    size += len(chunk)
                    if ttft is not None:
                        continue
                    # 只关心第一个 token 事件，命中后不再解析
                    pending += chunk
                    while (match := re.search(rb"\r?\n\r?\n", pending)) is not None:
                        frame, pending = pending[: match.start()], pending[match.end() :]
                        if frame.startswith(b"event: token"):
                            ttft = (time.perf_counter() - start) * 1000
                            break
                    if len(pending) > 65536:
                        pending = pending[-4096:]
        else:
            resp = await client.request(case.method, base + case.path, json=body, headers=headers)
            status = resp.status_code
            size = len(resp.content)
    except Exception as exc:  # 网络与超时异常都记为失败，不中断压测
        error = f"{type(exc).__name__}: {exc}"[:160]

    latency = (time.perf_counter() - start) * 1000
    samples.append(
        Sample(
            case=case.name,
            stage=stage,
            status=status,
            ok=error is None and status in case.expect,
            latency_ms=latency,
            ttft_ms=ttft,
            bytes=size,
            error=error,
        )
    )


async def worker(
    client: httpx.AsyncClient,
    base: str,
    token: str,
    cases: list[Case],
    weights: list[int],
    stage: int,
    deadline: float,
    samples: list[Sample],
    rng: random.Random,
    username: str,
    password: str,
) -> None:
    while time.perf_counter() < deadline:
        case = rng.choices(cases, weights)[0]
        await run_case(
            client, base, token, case, rng.choice(QUERIES), stage, samples, username, password
        )


async def run_stage(
    client: httpx.AsyncClient,
    base: str,
    token: str,
    cases: list[Case],
    stage: StageStat,
    seconds: float,
    rng: random.Random,
    username: str,
    password: str,
    label: str,
) -> None:
    weights = [c.weight for c in cases]
    started = time.perf_counter()
    deadline = started + seconds
    tasks = [
        asyncio.create_task(
            worker(client, base, token, cases, weights, stage.index, deadline, stage.samples, rng, username, password)
        )
        for _ in range(stage.concurrency)
    ]
    await asyncio.gather(*tasks)
    stage.seconds = time.perf_counter() - started
    print(f"  {label} 结束：{len(stage.samples)} 个请求，用时 {stage.seconds:.1f}s", flush=True)


async def sampler(interval: float, stop: asyncio.Event, out: list[dict]) -> None:
    prev = _cpu_times()
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), timeout=interval)
        except TimeoutError:
            pass
        cpu, prev = cpu_percent(prev)
        _, free = detect_memory()
        out.append({"t": time.perf_counter(), "cpu": cpu, "free_gb": free})


# --------------------------------------------------------------------------- 报告
def render_report(args, env: dict, plan: dict, cases: list[Case], stages: list[StageStat], resources: list[dict]) -> str:
    total_seconds = sum(s.seconds for s in stages)
    all_samples = [x for s in stages for x in s.samples]
    overall = summarize(all_samples, total_seconds)

    lines: list[str] = []
    add = lines.append
    add("# fina_rag 压测报告")
    add("")
    add(f"- 生成时间：{env['finished_at']}")
    add(f"- 目标地址：`{args.base_url}`")
    add(f"- 压测时长：{total_seconds:.1f}s（预热 {args.warmup}s 不计入）")
    add(f"- 并发档位：{' → '.join(str(s.concurrency) for s in stages)}（阶梯加压）")
    add("")
    add("## 环境与定档依据")
    add("")
    add("| 项 | 值 |")
    add("|---|---|")
    add(f"| 平台 | {env['platform']} |")
    add(f"| CPU 逻辑核心 | {env['cores']} |")
    add(f"| 总内存 | {fmt(env['total_gb'])} GB |")
    add(f"| 压测开始时可用内存 | {fmt(env['free_gb'])} GB |")
    add(f"| 定档依据 | {plan['basis']} |")
    add("")
    add("## 负载构成")
    add("")
    add("| 用例 | 方法与路径 | 权重 | 说明 |")
    add("|---|---|---|---|")
    for c in cases:
        add(f"| `{c.name}` | `{c.method} {c.path}` | {c.weight} | {c.note} |")
    add("")
    add("## 总体指标")
    add("")
    add("| 指标 | 值 |")
    add("|---|---|")
    add(f"| 请求总数 | {overall['requests']} |")
    add(f"| 成功 / 失败 | {overall['success']} / {overall['failed']} |")
    add(f"| 成功率 | {fmt(overall['success_rate'])}% |")
    add(f"| **QPS**（发起请求/秒） | {fmt(overall['qps'], 2)} |")
    add(f"| **RPS**（成功响应/秒） | {fmt(overall['rps'], 2)} |")
    add(f"| **P50** | {fmt(overall['p50'])} ms |")
    add(f"| **P95** | {fmt(overall['p95'])} ms |")
    add(f"| **P99** | {fmt(overall['p99'])} ms |")
    add(f"| 平均 / 最大 | {fmt(overall['avg'])} / {fmt(overall['max'])} ms |")
    add(f"| 吞吐 | {fmt(overall['throughput_kbps'])} KB/s |")
    add("")
    add("## 分档位指标")
    add("")
    add("| 档位 | 并发 | 时长 | 请求 | 成功率 | QPS | RPS | P50 | P95 | P99 |")
    add("|---|---|---|---|---|---|---|---|---|---|")
    for s in stages:
        m = summarize(s.samples, s.seconds)
        add(
            f"| {s.index} | {s.concurrency} | {s.seconds:.1f}s | {m['requests']} | "
            f"{fmt(m['success_rate'])}% | {fmt(m['qps'], 2)} | {fmt(m['rps'], 2)} | "
            f"{fmt(m['p50'])} | {fmt(m['p95'])} | {fmt(m['p99'])} |"
        )
    add("")
    add("## 分用例指标")
    add("")
    add("| 用例 | 样本 | 成功率 | QPS | RPS | P50 | P95 | P99 | 平均 | 最大 |")
    add("|---|---|---|---|---|---|---|---|---|---|")
    for c in cases:
        picked = [x for x in all_samples if x.case == c.name]
        m = summarize(picked, total_seconds)
        add(
            f"| `{c.name}` | {m['requests']} | {fmt(m['success_rate'])}% | {fmt(m['qps'], 2)} | "
            f"{fmt(m['rps'], 2)} | {fmt(m['p50'])} | {fmt(m['p95'])} | {fmt(m['p99'])} | "
            f"{fmt(m['avg'])} | {fmt(m['max'])} |"
        )
    add("")
    stream_samples = [x for x in all_samples if x.case == "chat_stream"]
    if stream_samples:
        sm = summarize(stream_samples, total_seconds)
        add("## 检索 SSE 专项")
        add("")
        add("| 指标 | 值 |")
        add("|---|---|")
        add(f"| 请求数 | {sm['requests']} |")
        add("| 首 token P50 / P95 / P99 | "
            f"{fmt(sm['ttft_p50'])} / {fmt(sm['ttft_p95'])} / {fmt(sm['ttft_p99'])} ms |")
        add(f"| 完整耗时 P50 / P95 / P99 | {fmt(sm['p50'])} / {fmt(sm['p95'])} / {fmt(sm['p99'])} ms |")
        add(f"| 成功率 | {fmt(sm['success_rate'])}% |")
        add("")
        add("首 token 从发出请求算到收到第一段答案增量（`event: token`），"
            "包含意图识别、三路召回、融合、重排与提示词构建；节点事件帧更早到达，不计入。")
        add("")
    if resources:
        add("## 压测期间资源采样")
        add("")
        add("| 项 | 平均 | 最低 / 最高 |")
        add("|---|---|---|")
        cpu = [r["cpu"] for r in resources if r["cpu"] is not None]
        free = [r["free_gb"] for r in resources if r["free_gb"] is not None]
        if cpu:
            add(f"| 整机 CPU 使用率 | {fmt(statistics.fmean(cpu))}% | {fmt(min(cpu))}% / {fmt(max(cpu))}% |")
        if free:
            add(f"| 可用内存 | {fmt(statistics.fmean(free))} GB | {fmt(min(free))} GB / {fmt(max(free))} GB |")
        add("")
    add("## 状态码与错误")
    add("")
    add("| 状态码 | 次数 |")
    add("|---|---|")
    for code, count in sorted(overall["codes"].items(), key=lambda kv: -kv[1]):
        add(f"| {code} | {count} |")
    add("")
    if overall["errors"]:
        add("| 异常 | 次数 |")
        add("|---|---|")
        for err, count in sorted(overall["errors"].items(), key=lambda kv: -kv[1])[:10]:
            add(f"| `{err}` | {count} |")
        add("")
    add("## 口径与注意事项")
    add("")
    add("- 延迟为从发出请求到响应体读完的墙钟时间；百分位用最近秩法（k = ceil(p/100 × n)）。")
    add("- QPS = 发起请求数 / 阶段实际时长；RPS = 成功响应数 / 阶段实际时长。")
    add("- 各用例的 QPS 按整场压测时长折算，用于观察相对占比，不等于单接口的极限吞吐。")
    add("- 检索用例每次使用 `session_id=null`，会在 MongoDB 留下会话与消息，压测后需按需清理。")
    add("- 整机 CPU 含压测客户端自身，后端与客户端同机运行。")
    add("- 未覆盖：403 权限门禁（需要低权限账号）、导入上传链路（写 Milvus 并消耗解析额度）。")
    add("")
    return "\n".join(lines)


# --------------------------------------------------------------------------- 主流程
async def main_async(args) -> int:
    base = args.base_url.rstrip("/")
    total_gb, free_gb = detect_memory()
    cores = __import__("os").cpu_count() or 1
    levels, basis = plan_levels(cores, free_gb, args.levels)

    print(f"目标 {base}")
    print(f"本机 {cores} 核，总内存 {fmt(total_gb)} GB，可用 {fmt(free_gb)} GB")
    print(f"定档：{basis}")
    print(f"并发档位 {levels}，总时长 {args.duration}s（预热 {args.warmup}s）", flush=True)

    cases = build_cases(args.username, args.password, not args.no_stream, args.stream_weight)
    rng = random.Random(args.seed)
    timeout = httpx.Timeout(connect=5.0, read=args.read_timeout, write=10.0, pool=10.0)
    limits = httpx.Limits(max_connections=max(levels) * 2, max_keepalive_connections=max(levels))

    async with httpx.AsyncClient(timeout=timeout, limits=limits) as client:
        try:
            resp = await client.get(base + "/health")
            resp.raise_for_status()
        except Exception as exc:
            print(f"后端不可用：{type(exc).__name__}: {exc}", file=sys.stderr)
            print("请先启动后端：uv run python -m uvicorn api.main:app", file=sys.stderr)
            return 2

        resp = await client.post(
            base + "/api/auth/login", json={"username": args.username, "password": args.password}
        )
        if resp.status_code != 200:
            print(f"登录失败：{resp.status_code} {resp.text[:200]}", file=sys.stderr)
            return 2
        token = resp.json()["token"]
        print("登录成功，开始压测", flush=True)

        resources: list[dict] = []
        stop = asyncio.Event()
        sampler_task = asyncio.create_task(sampler(args.sample_interval, stop, resources))
        started_at = datetime.now(timezone.utc).astimezone()

        if args.warmup > 0:
            warm = StageStat(index=-1, concurrency=levels[0], seconds=0.0)
            print(f"预热 {args.warmup}s（并发 {levels[0]}）", flush=True)
            await run_stage(
                client, base, token, cases, warm, args.warmup, rng, args.username, args.password, "预热"
            )

        stages: list[StageStat] = []
        stage_seconds = (args.duration - args.warmup) / len(levels)
        for i, level in enumerate(levels, start=1):
            stage = StageStat(index=i, concurrency=level, seconds=0.0)
            print(f"档位 {i}/{len(levels)}：并发 {level}，计划 {stage_seconds:.0f}s", flush=True)
            await run_stage(
                client, base, token, cases, stage, stage_seconds, rng, args.username, args.password, f"档位 {i}"
            )
            stages.append(stage)

        stop.set()
        await sampler_task
        finished_at = datetime.now(timezone.utc).astimezone()

    env = {
        "platform": platform.platform(),
        "cores": cores,
        "total_gb": total_gb,
        "free_gb": free_gb,
        "started_at": started_at.strftime("%Y-%m-%d %H:%M:%S %z"),
        "finished_at": finished_at.strftime("%Y-%m-%d %H:%M:%S %z"),
    }
    plan = {"levels": levels, "basis": basis}
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    stamp = finished_at.strftime("%Y%m%d-%H%M%S")
    md_path = REPORT_DIR / f"loadtest-{stamp}.md"
    json_path = REPORT_DIR / f"loadtest-{stamp}.json"

    md_path.write_text(render_report(args, env, plan, cases, stages, resources), encoding="utf-8")
    payload = {
        "env": env,
        "plan": plan,
        "args": vars(args),
        "cases": [asdict(c) for c in cases],
        "stages": [
            {
                "index": s.index,
                "concurrency": s.concurrency,
                "seconds": s.seconds,
                "summary": summarize(s.samples, s.seconds),
                "samples": [asdict(x) for x in s.samples],
            }
            for s in stages
        ],
        "resources": resources,
    }
    json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    all_samples = [x for s in stages for x in s.samples]
    overall = summarize(all_samples, sum(s.seconds for s in stages))
    print("")
    print(f"请求 {overall['requests']}，成功率 {fmt(overall['success_rate'])}%")
    print(
        f"QPS {fmt(overall['qps'], 2)}  RPS {fmt(overall['rps'], 2)}  "
        f"P50 {fmt(overall['p50'])}  P95 {fmt(overall['p95'])}  P99 {fmt(overall['p99'])} ms"
    )
    print(f"报告：{md_path}")
    print(f"原始数据：{json_path}")
    return 0


def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="fina_rag 压测")
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    p.add_argument("--duration", type=float, default=300.0, help="总时长秒，含预热")
    p.add_argument("--warmup", type=float, default=15.0, help="预热秒数，不计入指标")
    p.add_argument("--levels", type=lambda s: [int(x) for x in s.split(",")], default=None)
    p.add_argument("--no-stream", action="store_true", help="不压检索 SSE")
    p.add_argument(
        "--stream-weight",
        type=int,
        default=5,
        help="检索用例权重，默认 5。单次检索约数十秒，权重高会挤占轻量接口的样本",
    )
    p.add_argument("--username", default="admin")
    p.add_argument("--password", default="admin123")
    p.add_argument("--read-timeout", type=float, default=180.0)
    p.add_argument("--sample-interval", type=float, default=5.0)
    p.add_argument("--seed", type=int, default=20261221)
    return p.parse_args()


def main() -> int:
    return asyncio.run(main_async(parse_args()))


if __name__ == "__main__":
    raise SystemExit(main())
