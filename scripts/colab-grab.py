#!/usr/bin/env python3
"""Colab GPU 自动抢卡与任务执行脚本（基于官方 google-colab-cli）。

核心特性：
1. 自动轮询抢占紧俏显卡（默认 A100 High-RAM），带随机抖动防限流
2. 服务端真实硬件二次核验（防止 Colab 暗中降级分配低配卡白烧 CU）
3. 自动识别「暂无库存（重试）」与「账号无该卡权限（自动降级或停止）」
4. 抢到后自动核验 nvidia-smi 显存规格、CU 费率与余额，并支持一键跑脚本 + 跑完自动关机防空烧

示例用法：
  # 1) 首次登录授权并查看当前 CU 额度余额
  colab usage

  # 2) 蹲守抢一张 80GB A100 High-RAM（抢到后保持开机，供后续 colab exec / Agent 使用）
  python3 scripts/colab-grab.py -s my-a100 --gpu A100 --high-mem

  # 3) 按优先级抢卡（先试 H100，没货试 A100，无权限自动降级 L4/T4）
  python3 scripts/colab-grab.py -s work --gpu H100,A100,L4,T4 --high-mem

  # 4) 抢到卡后全自动装包 -> 跑本地脚本 -> 无论成功失败自动销毁机器省额度
  python3 scripts/colab-grab.py -s job --gpu A100 --high-mem \\
      --install transformers accelerate \\
      --exec train.py \\
      --stop-after
"""
from __future__ import annotations

import argparse
import datetime as dt
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import time
from typing import Optional

SUPPORTED_GPUS = ("H100", "A100", "L4", "G4", "T4")
HIGH_MEM_IGNORED = {"L4"}

VERIFY_CODE = """
import platform, shutil, subprocess
print("Python:", platform.python_version())
if shutil.which("nvidia-smi"):
    out = subprocess.check_output(
        ["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"],
        text=True,
    ).strip()
    print("GPU:", out)
else:
    print("GPU: NONE (nvidia-smi not found)")
""".strip()


def now_str() -> str:
    return dt.datetime.now().strftime("%H:%M:%S")


def log(msg: str) -> None:
    print(f"[{now_str()}] {msg}", flush=True)


def find_colab_bin() -> str:
    path = shutil.which("colab")
    if path:
        return path
    candidate = os.path.expanduser("~/.local/bin/colab")
    if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
        return candidate
    sys.exit("未找到 `colab` 命令，请先执行: uv tool install google-colab-cli")


class ColabRunner:
    def __init__(self, colab_bin: str, auth: str, config: Optional[str] = None):
        self.colab_bin = colab_bin
        self.auth = auth
        self.config = config

    def base_cmd(self) -> list[str]:
        cmd = [self.colab_bin, "--auth", self.auth]
        if self.config:
            cmd.extend(["--config", self.config])
        return cmd

    def run(
        self,
        args: list[str],
        *,
        input_text: Optional[str] = None,
        stream: bool = False,
        timeout: Optional[int] = None,
        env_extra: Optional[dict[str, str]] = None,
    ) -> subprocess.CompletedProcess[str]:
        env = os.environ.copy()
        if env_extra:
            env.update(env_extra)
        cmd = self.base_cmd() + args
        if stream:
            return subprocess.run(cmd, input=input_text, text=True, timeout=timeout, env=env)
        return subprocess.run(
            cmd,
            input=input_text,
            text=True,
            capture_output=True,
            timeout=timeout,
            env=env,
        )


def parse_usage(output: str) -> dict[str, str]:
    info: dict[str, str] = {}
    m_bal = re.search(r"Current balance:\s*([0-9.]+)", output)
    m_rate = re.search(r"Usage rate:\s*([0-9.]+/hr)", output)
    m_cnt = re.search(r"Active assignments:\s*(\d+)", output)
    if m_bal:
        info["balance"] = m_bal.group(1)
    if m_rate:
        info["rate"] = m_rate.group(1)
    if m_cnt:
        info["active"] = m_cnt.group(1)
    return info


def parse_sessions(output: str) -> list[dict[str, str]]:
    """解析 `colab sessions` 输出行：
    [name] endpoint | Hardware: A100 | Shape: High-RAM | Variant: GPU
    """
    items: list[dict[str, str]] = []
    pattern = re.compile(
        r"^\[(?P<name>[^\]]+)\]\s+(?P<endpoint>\S+)\s*\|\s*"
        r"Hardware:\s*(?P<hardware>[^|]+?)\s*\|\s*"
        r"Shape:\s*(?P<shape>[^|]+?)\s*\|\s*"
        r"Variant:\s*(?P<variant>[^|\n]+)",
        re.MULTILINE,
    )
    for match in pattern.finditer(output):
        items.append({k: v.strip() for k, v in match.groupdict().items()})
    return items


def check_auth_and_usage(runner: ColabRunner) -> dict[str, str]:
    """检查登录态与当前账号 CU 余额；若首次使用 oauth2 可在终端交互授权。"""
    res = runner.run(["usage"], timeout=120)
    combined = (res.stdout or "") + "\n" + (res.stderr or "")
    if res.returncode != 0:
        if "401" in combined or "403" in combined or "credentials" in combined.lower():
            log("检测到尚未完成 Google 登录授权，正在拉起交互式登录 `colab usage`...")
            interactive = runner.run(["usage"], stream=True)
            if interactive.returncode != 0:
                sys.exit("Google 登录授权未完成，请先在终端手动执行 `colab usage` 完成浏览器授权。")
            res = runner.run(["usage"], timeout=60)
            combined = (res.stdout or "") + "\n" + (res.stderr or "")
        else:
            log(f"读取 CU 额度信息告警: {combined.strip()}")
            return {}
    usage = parse_usage(combined)
    if usage:
        log(
            f"账号状态正常 | 余额: {usage.get('balance', '?')} CU | "
            f"当前费率: {usage.get('rate', '?')} | 活跃实例: {usage.get('active', '?')}"
        )
    return usage


def find_existing_session(
    runner: ColabRunner, session_name: str
) -> Optional[dict[str, str]]:
    res = runner.run(["sessions"], timeout=60)
    if res.returncode != 0:
        return None
    for item in parse_sessions(res.stdout or ""):
        if item["name"] == session_name:
            return item
    return None


def stop_session_quietly(runner: ColabRunner, session_name: str) -> None:
    log(f"正在释放会话 '{session_name}' (colab stop)...")
    res = runner.run(["stop", "-s", session_name], timeout=90)
    if res.returncode == 0:
        log(f"会话 '{session_name}' 已安全释放，停止计费。")
    else:
        err = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()
        log(f"释放会话返回非零状态（请手动执行 `colab sessions` 核查）: {err}")


def grab_gpu(
    runner: ColabRunner,
    *,
    session_name: str,
    gpus: list[str],
    high_mem: bool,
    strict_shape: bool,
    interval: float,
    jitter: float,
    max_attempts: int,
) -> dict[str, str]:
    # 1. 如果同名会话已在线且符合要求，直接复用
    existing = find_existing_session(runner, session_name)
    if existing:
        hw = existing["hardware"].upper()
        if hw in gpus:
            log(
                f"发现已在线会话 [{session_name}] ({existing['hardware']} / {existing['shape']})，直接复用！"
            )
            return existing
        log(
            f"同名会话 [{session_name}] 当前硬件为 {existing['hardware']}，不在目标列表 {gpus} 中，先释放再重抢..."
        )
        stop_session_quietly(runner, session_name)

    candidates = list(gpus)
    attempt = 0

    while candidates:
        attempt += 1
        if max_attempts > 0 and attempt > max_attempts:
            sys.exit(f"已达到最大尝试轮数 ({max_attempts})，仍未抢到 {candidates}，退出。")

        for gpu in list(candidates):
            cmd = ["new", "-s", session_name, "--gpu", gpu]
            want_hm = high_mem and gpu not in HIGH_MEM_IGNORED
            if want_hm:
                cmd.append("--high-mem")

            shape_tag = "High-RAM" if want_hm else "Standard"
            log(f"[第 {attempt} 轮] 尝试申请 {gpu} ({shape_tag}) -> 会话 '{session_name}'...")

            # 将内部单次重试调小，交给外层轮询控制节奏与多卡切换
            res = runner.run(
                cmd,
                timeout=180,
                env_extra={
                    "COLAB_CLI_ASSIGN_RETRIES": "1",
                    "COLAB_CLI_RETRY_BACKOFF": "4",
                    "COLAB_CLI_REQUEST_TIMEOUT": "60",
                },
            )
            out = ((res.stdout or "") + "\n" + (res.stderr or "")).strip()

            if res.returncode == 0:
                # 二次向服务端核验真实分配到的硬件，防止暗中降级
                assigned = find_existing_session(runner, session_name)
                actual_hw = (assigned["hardware"].upper() if assigned else gpu)
                actual_shape = (assigned["shape"] if assigned else shape_tag)

                if actual_hw != gpu:
                    log(
                        f"⚠️ 服务端实际分配为 {actual_hw}（请求的是 {gpu}），立即释放避免误烧额度！"
                    )
                    stop_session_quietly(runner, session_name)
                    continue

                if want_hm and strict_shape and actual_shape != "High-RAM":
                    log(
                        f"⚠️ 服务端实际分配为 {actual_hw} {actual_shape}（要求严格 High-RAM），释放重抢！"
                    )
                    stop_session_quietly(runner, session_name)
                    continue

                return assigned or {
                    "name": session_name,
                    "endpoint": "unknown",
                    "hardware": actual_hw,
                    "shape": actual_shape,
                    "variant": "GPU",
                }

            # 区分「账号无权限/无配额 (HTTP 400)」与「库存不足/并发受限 (HTTP 412/503)」
            lower = out.lower()
            if "backend rejected accelerator" in lower or "not have quota or entitlement" in lower:
                log(f"❌ 当前账号无 {gpu} 权限或 CU 额度不足，已从候选列表移除 {gpu}。")
                candidates.remove(gpu)
                continue

            if "allocation refused" in lower or "precondition failed" in lower:
                log(f"⏳ {gpu} 当前无空闲库存（或账号活跃实例数已达上限）。")
            else:
                first_line = out.splitlines()[-1] if out else f"exit={res.returncode}"
                log(f"⏳ 申请 {gpu} 暂未成功: {first_line}")

        if not candidates:
            sys.exit(
                "所有候选 GPU 均被服务端拒绝（账号无对应等级权限或无 CU 余额）。"
                "免费账号请尝试 `--gpu T4`（去掉 `--high-mem`）。"
            )

        wait_sec = max(5.0, interval + random.uniform(-jitter, jitter))
        log(f"休眠 {wait_sec:.1f}s 后进入下一轮抢卡（按 Ctrl+C 可随时终止）...")
        time.sleep(wait_sec)

    sys.exit("未能分配到任何可用 GPU。")


def verify_and_report(runner: ColabRunner, session_name: str, assigned: dict[str, str]) -> None:
    usage = parse_usage((runner.run(["usage"], timeout=60).stdout or ""))
    rate_str = usage.get("rate", "?")
    bal_str = usage.get("balance", "?")
    log(
        f"🎉 已成功抢到 Colab {assigned['hardware']} {assigned['shape']} GPU 实例"
        f"（会话名 {session_name}，费率 {rate_str}，余额 {bal_str} CU）！"
    )

    ver = runner.run(["exec", "-s", session_name], input_text=VERIFY_CODE, timeout=120)
    if ver.stdout:
        for line in ver.stdout.strip().splitlines():
            log(f"  [硬件核验] {line}")

    url_res = runner.run(["url", "-s", session_name], timeout=30)
    if url_res.returncode == 0 and (url_res.stdout or "").strip():
        log(f"  [网页直连] {(url_res.stdout or '').strip()}")


def parse_gpus(raw: str) -> list[str]:
    gpus = [item.strip().upper() for item in raw.split(",") if item.strip()]
    if not gpus:
        raise argparse.ArgumentTypeError("至少指定一种 GPU，例如 A100 或 A100,L4,T4")
    invalid = [g for g in gpus if g not in SUPPORTED_GPUS]
    if invalid:
        raise argparse.ArgumentTypeError(
            f"不支持的 GPU 型号 {invalid}，可选值: {', '.join(SUPPORTED_GPUS)}"
        )
    return gpus


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Google Colab GPU 自动蹲守抢卡与任务执行脚本",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    p.add_argument("-s", "--session", default="gpu-dev", help="Colab 会话名称（默认: gpu-dev）")
    p.add_argument(
        "--gpu",
        type=parse_gpus,
        default=["A100"],
        help="目标 GPU 优先级列表，逗号分隔（可选 H100,A100,L4,G4,T4；默认: A100）",
    )
    p.add_argument(
        "--high-mem",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="请求 High-RAM 大内存机型（如 80GB A100 必开；默认开启，免费号抢 T4 可传 --no-high-mem）",
    )
    p.add_argument(
        "--strict-shape",
        action="store_true",
        help="若开启 --high-mem 但分配到 Standard 内存机型，则立即释放重抢",
    )
    p.add_argument("--interval", type=float, default=25.0, help="每轮抢卡间隔秒数（默认: 25）")
    p.add_argument("--jitter", type=float, default=6.0, help="间隔随机抖动秒数（默认: 6）")
    p.add_argument("--max-attempts", type=int, default=0, help="最大尝试轮数，0 表示无限蹲守（默认: 0）")
    p.add_argument(
        "--auth",
        choices=("oauth2", "adc"),
        default="oauth2",
        help="认证方式：oauth2（默认浏览器登录）或 adc（gcloud ADC）",
    )
    p.add_argument("--config", help="自定义 sessions.json 状态文件路径（多任务隔离时可用）")
    p.add_argument("--install", nargs="+", help="抢到卡后自动安装的 Python 包列表")
    p.add_argument("--exec", dest="exec_file", help="抢到卡后自动执行的本地 .py 或 .ipynb 脚本路径")
    p.add_argument("--exec-timeout", type=int, default=0, help="脚本执行空闲超时秒数，0 为不限（默认: 0）")
    p.add_argument(
        "--stop-after",
        action="store_true",
        help="执行完 --exec（或发生异常/中断）后自动调用 colab stop 关机，防止空烧 CU",
    )
    return p


def main() -> int:
    args = build_parser().parse_args()
    if args.exec_file and not os.path.isfile(args.exec_file):
        sys.exit(f"找不到要执行的脚本文件: {args.exec_file}")

    colab_bin = find_colab_bin()
    runner = ColabRunner(colab_bin=colab_bin, auth=args.auth, config=args.config)

    check_auth_and_usage(runner)

    grabbed_session: Optional[str] = None

    def handle_sigint(signum, frame):
        print("", flush=True)
        log("收到中断信号 (Ctrl+C)。")
        if grabbed_session and args.stop_after:
            stop_session_quietly(runner, grabbed_session)
        sys.exit(130)

    signal.signal(signal.SIGINT, handle_sigint)
    signal.signal(signal.SIGTERM, handle_sigint)

    assigned = grab_gpu(
        runner,
        session_name=args.session,
        gpus=args.gpu,
        high_mem=args.high_mem,
        strict_shape=args.strict_shape,
        interval=args.interval,
        jitter=args.jitter,
        max_attempts=args.max_attempts,
    )
    grabbed_session = args.session

    try:
        verify_and_report(runner, args.session, assigned)

        if args.install:
            log(f"正在远程安装依赖: {' '.join(args.install)} ...")
            ins = runner.run(["install", "-s", args.session, *args.install], stream=True)
            if ins.returncode != 0:
                return ins.returncode

        if args.exec_file:
            log(f"开始在远端执行脚本: {args.exec_file} ...")
            exec_cmd = ["exec", "-s", args.session, "-f", args.exec_file]
            if args.exec_timeout > 0:
                exec_cmd.extend(["--timeout", str(args.exec_timeout)])
            run_res = runner.run(exec_cmd, stream=True)
            if run_res.returncode != 0:
                log(f"❌ 脚本执行返回非零退出码: {run_res.returncode}")
                return run_res.returncode
            log("✅ 远端脚本执行完成！")
        else:
            log(
                f"实例已就绪！后续可直接运行:\n"
                f"  • 执行本地脚本: colab exec -s {args.session} -f your_script.py\n"
                f"  • 执行单行命令: echo '!nvidia-smi' | colab exec -s {args.session}\n"
                f"  • 用完务必关机: colab stop -s {args.session}"
            )
        return 0
    finally:
        if grabbed_session and args.stop_after:
            stop_session_quietly(runner, grabbed_session)


if __name__ == "__main__":
    raise SystemExit(main())
