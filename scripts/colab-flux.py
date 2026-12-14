#!/usr/bin/env python3
"""Colab 免费 T4 一键运行 FLUX.1-schnell（4-bit NF4 双量化防爆内存版）。

用法：
  # 1) 抢卡 + 自动装依赖 + 生成测试图并下载到本地（默认输出 ./flux_out.png）
  python3 scripts/colab-flux.py "A cinematic cyberpunk cat wearing neon sunglasses in Tokyo rain, 8k"

  # 2) 生成后自动关机省免费额度
  python3 scripts/colab-flux.py "your prompt" -o out.png --stop-after
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys

REMOTE_FLUX_SCRIPT = r'''
import datetime as dt
import gc
import os
import sys
import time
import torch

prompt = os.environ.get("FLUX_PROMPT", "A cinematic photo of an orange cat astronaut sitting on the moon, earth in the background, highly detailed, 8k")
out_path = os.environ.get("FLUX_OUT", "/content/flux_out.png")
steps = int(os.environ.get("FLUX_STEPS", "4"))
width = int(os.environ.get("FLUX_WIDTH", "1024"))
height = int(os.environ.get("FLUX_HEIGHT", "1024"))

from diffusers import FluxPipeline, FluxTransformer2DModel
from transformers import BitsAndBytesConfig, T5EncoderModel

model_id = os.environ.get("FLUX_MODEL", "Freepik/flux.1-lite-8B")
guidance = float(os.environ.get("FLUX_GUIDANCE", "3.5"))
drive_dir = os.environ.get("FLUX_DRIVE_DIR", "").strip()
require_drive = os.environ.get("FLUX_REQUIRE_DRIVE", "0") == "1"
drive_mounted = os.path.isdir("/content/drive/MyDrive")
if require_drive and not drive_mounted:
    raise RuntimeError("Google Drive 尚未挂载！请先在本地终端执行: colab drivemount -s <会话名>")

if drive_dir and drive_mounted:
    hf_cache = os.path.join(drive_dir, "hf_cache")
    os.makedirs(hf_cache, exist_ok=True)
    os.environ["HF_HOME"] = hf_cache
    os.environ["HUGGINGFACE_HUB_CACHE"] = hf_cache
    print(f"[Drive] 已启用 Google Drive 模型缓存: {hf_cache}", flush=True)
bnb_config = BitsAndBytesConfig(
    load_in_4bit=True,
    bnb_4bit_quant_type="nf4",
    bnb_4bit_compute_dtype=torch.float16,
    bnb_4bit_use_double_quant=True,
)

t0 = time.time()
print("[1/4] 加载 4-bit T5 + CLIP 并编码提示词（用完即释放，防 12GB 内存溢出）...", flush=True)
text_encoder_2 = T5EncoderModel.from_pretrained(
    model_id,
    subfolder="text_encoder_2",
    quantization_config=bnb_config,
    torch_dtype=torch.float16,
    low_cpu_mem_usage=True,
    device_map={"": 0},
)
enc_pipe = FluxPipeline.from_pretrained(
    model_id,
    transformer=None,
    vae=None,
    text_encoder_2=text_encoder_2,
    torch_dtype=torch.float16,
    low_cpu_mem_usage=True,
).to("cuda")

with torch.no_grad():
    prompt_embeds, pooled_prompt_embeds, _ = enc_pipe.encode_prompt(
        prompt=prompt,
        prompt_2=None,
        max_sequence_length=512,
    )
prompt_embeds = prompt_embeds.to("cpu")
pooled_prompt_embeds = pooled_prompt_embeds.to("cpu")

del enc_pipe, text_encoder_2
gc.collect()
torch.cuda.empty_cache()

print(f"[2/4] 加载 4-bit {model_id} Transformer...", flush=True)
transformer = FluxTransformer2DModel.from_pretrained(
    model_id,
    subfolder="transformer",
    quantization_config=bnb_config,
    torch_dtype=torch.float16,
    low_cpu_mem_usage=True,
    device_map={"": 0},
)
gc.collect()

print("[3/4] 组装纯推理 Pipeline（跳过文本编码器）...", flush=True)
pipe = FluxPipeline.from_pretrained(
    model_id,
    transformer=transformer,
    text_encoder=None,
    text_encoder_2=None,
    tokenizer=None,
    tokenizer_2=None,
    torch_dtype=torch.float16,
    low_cpu_mem_usage=True,
)
pipe.vae.to("cuda")
gc.collect()
torch.cuda.empty_cache()

print(f"[4/4] 开始生图 ({width}x{height}, {steps} steps)...", flush=True)
gen_t0 = time.time()
image = pipe(
    prompt_embeds=prompt_embeds.to("cuda", dtype=torch.float16),
    pooled_prompt_embeds=pooled_prompt_embeds.to("cuda", dtype=torch.float16),
    width=width,
    height=height,
    num_inference_steps=steps,
    guidance_scale=guidance,
).images[0]
image.save(out_path)
if drive_dir and drive_mounted:
    drive_out_dir = os.path.join(drive_dir, "outputs")
    os.makedirs(drive_out_dir, exist_ok=True)
    drive_out = os.path.join(drive_out_dir, f"flux_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}.png")
    image.save(drive_out)
    print(f"[Drive] 成图已同步备份到: {drive_out}", flush=True)
print(f"DONE! 推理耗时: {time.time() - gen_t0:.1f}s | 总耗时: {time.time() - t0:.1f}s | 已保存: {out_path}", flush=True)
'''


def run_cmd(cmd: list[str], *, input_text: str | None = None) -> int:
    print(f"$ {' '.join(cmd)}", flush=True)
    proc = subprocess.run(cmd, input=input_text, text=True)
    return proc.returncode


def main() -> int:
    parser = argparse.ArgumentParser(description="在 Colab 免费 T4 上一键跑 FLUX.1-schnell 生图")
    parser.add_argument(
        "prompt",
        nargs="?",
        default="A cute ginger cat wearing tiny aviator sunglasses riding a retro scooter in Kyoto at sunset, cinematic photography, warm lighting, 8k",
        help="英文生图提示词",
    )
    parser.add_argument("-s", "--session", default="flux-t4", help="Colab 会话名（默认: flux-t4）")
    parser.add_argument("-o", "--output", default="flux_out.png", help="本地保存路径（默认: flux_out.png）")
    parser.add_argument("--model", default="Freepik/flux.1-lite-8B", help="Hugging Face 模型 ID（默认免授权: Freepik/flux.1-lite-8B）")
    parser.add_argument("--steps", type=int, default=22, help="推理步数（默认: 22）")
    parser.add_argument("--guidance", type=float, default=3.5, help="Guidance Scale（lite-8B 用 3.5，schnell 用 0.0）")
    parser.add_argument("--width", type=int, default=1024, help="图像宽度（默认: 1024）")
    parser.add_argument("--height", type=int, default=1024, help="图像高度（默认: 1024）")
    parser.add_argument("--max-attempts", type=int, default=0, help="抢卡最大轮数，0 为持续蹲守直到抢到（默认: 0）")
    parser.add_argument(
        "--drive-dir",
        default="/content/drive/MyDrive/macc-flux",
        help="Google Drive 缓存与存档目录（挂载 Drive 后自动把模型缓存存到此处，免重复下载）",
    )
    parser.add_argument(
        "--require-drive",
        action="store_true",
        help="强制检查 Google Drive 已挂载，未挂载则中止（防止误下载到临时盘）",
    )
    parser.add_argument("--stop-after", action="store_true", help="出图下载完成后自动关机")
    args = parser.parse_args()

    script_dir = os.path.dirname(os.path.abspath(__file__))
    grab_py = os.path.join(script_dir, "colab-grab.py")

    # 1. 确保有在线 T4 实例
    rc = run_cmd([sys.executable, grab_py, "-s", args.session, "--gpu", "T4", "--no-high-mem", "--max-attempts", str(args.max_attempts)])
    if rc != 0:
        return rc

    try:
        # 2. 在远端安装所需依赖（已装过会自动跳过）
        print("[本地] 正在为 Colab 环境安装/检查 diffusers + bitsandbytes 依赖...", flush=True)
        rc = run_cmd([
            "colab", "install", "-s", args.session,
            "diffusers>=0.32.0", "transformers>=4.48.0", "accelerate", "bitsandbytes", "sentencepiece", "protobuf",
        ])
        if rc != 0:
            return rc

        # 3. 执行远程生图
        print("[本地] 正在调用 Colab T4 下载模型并生成图片（首次需拉取量化权重，约需数分钟）...", flush=True)
        rc = run_cmd([
            "colab", "exec", "-s", args.session,
            "--env", f"FLUX_PROMPT={args.prompt}",
            "--env", f"FLUX_MODEL={args.model}",
            "--env", "FLUX_OUT=/content/flux_out.png",
            "--env", f"FLUX_STEPS={args.steps}",
            "--env", f"FLUX_GUIDANCE={args.guidance}",
            "--env", f"FLUX_WIDTH={args.width}",
            "--env", f"FLUX_HEIGHT={args.height}",
            "--env", f"FLUX_DRIVE_DIR={args.drive_dir}",
            "--env", f"FLUX_REQUIRE_DRIVE={'1' if args.require_drive else '0'}",
            "--timeout", "1800",
        ], input_text=REMOTE_FLUX_SCRIPT)
        if rc != 0:
            return rc

        # 4. 下载图片到本地
        out_dir = os.path.dirname(os.path.abspath(args.output))
        if out_dir:
            os.makedirs(out_dir, exist_ok=True)
        rc = run_cmd(["colab", "download", "-s", args.session, "/content/flux_out.png", args.output])
        if rc != 0:
            return rc
        print(f"🎉 生图完成并已下载到本地: {os.path.abspath(args.output)}", flush=True)
        return 0
    finally:
        if args.stop_after:
            run_cmd(["colab", "stop", "-s", args.session])


if __name__ == "__main__":
    raise SystemExit(main())
