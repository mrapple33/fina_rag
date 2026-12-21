"""在独立 Conda 解释器下离线检查 BGE-M3，不导入应用或调用节点。"""

import argparse
import json
import math
import os
import sys
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model_path", type=Path)
    path = parser.parse_args().model_path.resolve(strict=True)
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"

    import torch
    from FlagEmbedding import BGEM3FlagModel

    device = "xpu:0"
    assert torch.xpu.is_available(), "当前解释器无法使用 XPU"
    report = {
        "python": sys.version.split()[0],
        "torch": torch.__version__,
        "gpu": torch.xpu.get_device_name(device),
        "forward": [],
    }

    def observe(module, args, outputs):
        weight = next(module.parameters())
        report["forward"].append(
            {
                "weight": str(weight.device),
                "dtype": str(weight.dtype),
                "input": str(args[0]["input_ids"].device),
                "dense": str(outputs["dense_vecs"].device),
                "sparse": str(outputs["sparse_vecs"].device),
            }
        )

    encoder = BGEM3FlagModel(str(path), devices=device, use_fp16=True, normalize_embeddings=True)
    with encoder.model.register_forward_hook(observe):
        result = encoder.encode(
            ["虚构测试：星河储蓄产品的起存金额是多少？"],
            batch_size=2,
            max_length=8192,
            return_dense=True,
            return_sparse=True,
            return_colbert_vecs=False,
        )
    torch.xpu.synchronize()
    dense = result["dense_vecs"][0]
    sparse = {int(k): float(v) for k, v in result["lexical_weights"][0].items() if v}
    report.update(dense_dim=len(dense), sparse_nnz=len(sparse))
    assert report["forward"]
    for trace in report["forward"]:
        assert all(trace[k] == device for k in ("weight", "input", "dense", "sparse"))
        assert trace["dtype"] == "torch.float16"
    assert len(dense) == 1024 and abs(math.hypot(*dense) - 1) < 0.01
    assert sparse and all(map(math.isfinite, sparse.values()))
    report["status"] = "PASS"
    output = Path(__file__).parent / "results" / "conda_xpu.json"
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(report)


if __name__ == "__main__":
    main()
