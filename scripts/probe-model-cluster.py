"""Run on both DGX nodes inside the pinned model image before model loading."""

import argparse
from datetime import timedelta

import torch
import torch.distributed as dist

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--rank", type=int, choices=(0, 1), required=True)
parser.add_argument("--head", required=True)
args = parser.parse_args()
torch.cuda.set_device(0)
dist.init_process_group(
    backend="nccl",
    init_method=f"tcp://{args.head}:29501",
    rank=args.rank,
    world_size=2,
    timeout=timedelta(seconds=90),
)
try:
    value = torch.tensor([args.rank + 1.0], device="cuda")
    dist.all_reduce(value)
    torch.cuda.synchronize()
    if value.item() != 3.0:
        raise RuntimeError(f"Unexpected all-reduce result: {value.item()}")
    print(f"PASS rank={args.rank} world_size=2 sum={value.item()}", flush=True)
finally:
    dist.destroy_process_group()
