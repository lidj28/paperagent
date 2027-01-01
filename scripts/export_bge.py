"""Regenerate the bundled CPU graph without duplicating 96 MB of BGE weights.

Run python scripts/export_bge.py with PyTorch, Transformers and ONNX installed.
All inputs are local. Graph initializers point to ranges of the pinned safetensors
file. Regenerate and recheck embeddings whenever that file changes.
"""
import io
import json
from pathlib import Path

import onnx
from onnx import TensorProto
import torch
from transformers import BertModel


SNAPSHOT = (Path(__file__).resolve().parents[1] / "models" / "bge-small-zh-v1.5" /
            "models--BAAI--bge-small-zh-v1.5" / "snapshots" / "7999e1d3359715c523056ef9478215996d62a620")


class ClsEncoder(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.bert = BertModel.from_pretrained(
            SNAPSHOT, add_pooling_layer=False, attn_implementation="eager", local_files_only=True,
        )

    def forward(self, input_ids, attention_mask, token_type_ids):
        hidden = self.bert(input_ids, attention_mask, token_type_ids, return_dict=False)[0]
        return torch.nn.functional.normalize(hidden[:, 0, :], dim=1)


def export():
    torch.set_num_threads(2)
    inputs = ["input_ids", "attention_mask", "token_type_ids"]
    ids = torch.tensor([[101, 102, 0], [101, 105, 102]], dtype=torch.long)
    output = io.BytesIO()
    with torch.inference_mode():
        torch.onnx.export(
            ClsEncoder().eval(), (ids, (ids != 0).long(), torch.zeros_like(ids)), output,
            input_names=inputs, output_names=["embedding"], dynamo=False,
            dynamic_axes={**{name: {0: "batch", 1: "length"} for name in inputs},
                          "embedding": {0: "batch"}},
            opset_version=17, export_params=False, do_constant_folding=False,
        )

    model = onnx.load_model_from_string(output.getvalue())
    weights = SNAPSHOT / "model.safetensors"
    with weights.open("rb") as f:
        size = int.from_bytes(f.read(8), "little")
        header = json.loads(f.read(size))

    for param in list(model.graph.input):
        if param.name in inputs:
            continue
        entry = header[param.name.removeprefix("bert.")]
        dims = [d.dim_value for d in param.type.tensor_type.shape.dim]
        if entry["shape"] != dims or entry["dtype"] != "F32":
            raise ValueError(f"Unexpected BGE tensor {param.name}")
        start, end = entry["data_offsets"]
        tensor = model.graph.initializer.add(
            name=param.name, dims=dims, data_type=TensorProto.FLOAT, data_location=TensorProto.EXTERNAL,
        )
        tensor.external_data.add(key="location", value=weights.name)
        tensor.external_data.add(key="offset", value=str(8 + size + start))
        tensor.external_data.add(key="length", value=str(end - start))
        model.graph.input.remove(param)
    target = SNAPSHOT / "encoder.onnx"
    target.write_bytes(model.SerializeToString())
    onnx.checker.check_model(str(target))
    print(f"Verified {target.name}: {target.stat().st_size} bytes, {len(model.graph.initializer)} weights")


if __name__ == "__main__":
    export()
