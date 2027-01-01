"""CPU inference for the bundled BGE model. No model downloads or Torch imports."""

from pathlib import Path

import numpy as np


class BgeEncoder:
    """Run the same CLS pooling and L2 normalization as the packaged Transformer."""

    def __init__(self, directory: Path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding(pad_id=0, pad_token="[PAD]")

        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 3
        opts.inter_op_num_threads = 1
        opts.add_session_config_entry("session.intra_op.allow_spinning", "0")
        self.session = ort.InferenceSession(
            str(directory / "encoder.onnx"), sess_options=opts, providers=["CPUExecutionProvider"],
        )

    def get_sentence_embedding_dimension(self) -> int:
        return 512

    def encode(self, texts: str | list[str], *, normalize_embeddings: bool, show_progress_bar: bool) -> np.ndarray:
        """Match SentenceTransformer.encode for the normalized inference used by RAG."""
        if not normalize_embeddings:
            raise ValueError("The BGE graph always returns normalized embeddings")
        single = isinstance(texts, str)
        inputs = [texts] if single else texts
        result = np.empty((len(inputs), self.get_sentence_embedding_dimension()), dtype=np.float32)
        # Bound attention memory and padding when short notes and full pages are mixed.
        order = sorted(range(len(inputs)), key=lambda i: len(inputs[i]), reverse=True)
        for start in range(0, len(order), 16):
            indices = order[start:start + 16]
            tokens = self.tokenizer.encode_batch([inputs[i].strip().lower() for i in indices])
            batch = {
                "input_ids": np.asarray([t.ids for t in tokens], dtype=np.int64),
                "token_type_ids": np.asarray([t.type_ids for t in tokens], dtype=np.int64),
                "attention_mask": np.asarray([t.attention_mask for t in tokens], dtype=np.int64),
            }
            result[indices] = self.session.run(["embedding"], batch)[0]
        return result[0] if single else result
