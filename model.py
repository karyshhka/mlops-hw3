"""Локальная LLM выбирает фрагмент для экстрактивного ответа."""

from threading import Lock
from time import perf_counter
import json
from fastapi import FastAPI, HTTPException
from llama_cpp import Llama, LlamaGrammar

cfg = json.load(open("config.json"))
app = FastAPI()
lock = Lock()
model = Llama(
    model_path="model.gguf",
    n_ctx=2048,
    n_threads=2,
    n_threads_batch=2,
    seed=cfg["seed"],
    verbose=False,
)


@app.get("/")
def health():
    return cfg["model"]


@app.post("/")
def choose(body: dict):
    with lock:
        start = perf_counter()
        prompt = (
            f"<|im_start|>system\n{cfg['instruction']}<|im_end|>\n"
            f"<|im_start|>user\n{body['prompt']}<|im_end|>\n"
            "<|im_start|>assistant\n"
        )
        tokens = model.tokenize(prompt.encode(), special=True)
        if len(tokens) > cfg["input"]:
            raise HTTPException(413)
        letters = "ABCDEF"[: body["count"]]
        grammar = LlamaGrammar.from_string(f"root ::= [{letters}]", verbose=False)
        answer = model(
            tokens,
            max_tokens=cfg["output"],
            grammar=grammar,
            temperature=cfg["temperature"],
            seed=cfg["seed"],
        )
        return dict(
            choice=answer["choices"][0]["text"],
            usage=answer["usage"],
            generation=perf_counter() - start,
        )
