"""Compare student answers to marking-guide statements with a local NLI model."""
import hashlib
import json
import logging
import os
import sqlite3
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path
from threading import Lock

from .config import DATA

REVISION = "e8b96a58cbfed9e8d43932208db32a2a74a98e51"
MODEL_FILES = {
    "onnx/model_quantized.onnx": ("model.onnx", "917be49acaa1b850ff0328437f0b29fdf901381295ec098962224ab50807593e"),
    "tokenizer.json": ("tokenizer.json", "4b4f60231058db4b5794e7b124bb7945bc8ade6719282de4d2e0372ee527b929"),
    "config.json": ("config.json", "325260849b9cb5997d44ab01bcfa1a636c4214bb216f68966a5768606b309b70"),
}
CACHE_VERSION = REVISION + ":256"
log = logging.getLogger(__name__)
_lock = Lock()
_model = None
_failed = False


@dataclass(frozen=True)
class Support:
    entailment: float
    contradiction: float
    neutral: float


def model_directory() -> Path:
    return Path(os.environ.get("MARKWISE_SEMANTIC_MODEL_DIR", DATA / "semantic"))


class SemanticGrader:
    def __init__(self, path: Path):
        import numpy
        import onnxruntime
        from tokenizers import Tokenizer

        self.numpy = numpy
        config = json.loads((path / "config.json").read_text())
        self.labels = {label.lower(): int(index) for index, label in config["id2label"].items()}
        self.tokenizer = Tokenizer.from_file(str(path / "tokenizer.json"))
        self.tokenizer.enable_padding(pad_id=self.tokenizer.token_to_id("[PAD]") or 0)
        self.tokenizer.enable_truncation(max_length=256, strategy="only_first")
        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = onnxruntime.InferenceSession(str(path / "model.onnx"), sess_options=options,
                                                   providers=["CPUExecutionProvider"])
        self.inputs = self.session.get_inputs()
        self.cache = DATA / "semantic-cache.sqlite3"
        with closing(sqlite3.connect(self.cache)) as cache:
            with cache:
                cache.execute("CREATE TABLE IF NOT EXISTS predictions (key TEXT PRIMARY KEY, scores TEXT NOT NULL)")

    def _infer(self, pairs: list[tuple[str, str]]) -> list[Support | None]:
        encoded = self.tokenizer.encode_batch(pairs)
        attributes = {"input_ids": "ids", "attention_mask": "attention_mask", "token_type_ids": "type_ids"}
        inputs = {item.name: self.numpy.asarray([getattr(row, attributes[item.name]) for row in encoded],
                                               dtype=self.numpy.int64) for item in self.inputs}
        logits = self.session.run(None, inputs)[0]
        shifted = self.numpy.exp(logits - logits.max(axis=1, keepdims=True))
        scores = shifted / shifted.sum(axis=1, keepdims=True)
        answer = []
        for row, probability in zip(encoded, scores):
            # Truncated comparisons must never be used to withhold credit.
            answer.append(None if row.overflowing else Support(**{
                label: float(probability[index]) for label, index in self.labels.items()
            }))
        return answer

    def compare(self, answer: str, statements: list[str]) -> dict[str, Support]:
        try:
            return self._compare(answer, statements)
        except (RuntimeError, ValueError, sqlite3.Error):
            log.exception("Local meaning check could not be completed")
            return {}

    def _compare(self, answer: str, statements: list[str]) -> dict[str, Support]:
        # The sentence-pair tokenizer must have room for both sides of the comparison.
        statements = [text for text in statements if len(text) <= 600 and len(self.tokenizer.encode(text).ids) <= 120]
        keys = {statement: hashlib.sha256(json.dumps([CACHE_VERSION, answer, statement]).encode()).hexdigest()
                for statement in statements}
        if not keys:
            return {}
        with closing(sqlite3.connect(self.cache, timeout=15)) as cache:
            placeholders = ", ".join("?" for _ in keys)
            saved = dict(cache.execute(f"SELECT key, scores FROM predictions WHERE key IN ({placeholders})",
                                       tuple(keys.values())))
            missing = [text for text, key in keys.items() if key not in saved]
            for start in range(0, len(missing), 12):
                batch = missing[start:start + 12]
                # Only the cache keys and model scores are stored.
                with _lock:
                    scores = self._infer([(answer, text) for text in batch])
                for text, score in zip(batch, scores):
                    saved[keys[text]] = json.dumps(vars(score) if score else None)
            with cache:
                cache.executemany("INSERT OR IGNORE INTO predictions VALUES (?, ?)",
                                  [(keys[text], saved[keys[text]]) for text in missing])
        return {text: Support(**score) for text, key in keys.items() if (score := json.loads(saved[key])) is not None}


def semantic_model() -> SemanticGrader | None:
    global _model, _failed
    if _model is not None or _failed:
        return _model
    path = model_directory()
    with _lock:
        if _model is None and not _failed and all((path / name).is_file() for name, _ in MODEL_FILES.values()):
            try:
                _model = SemanticGrader(path)
            except Exception:
                _failed = True
                log.exception("Couldn't load the local grading model")
    return _model
