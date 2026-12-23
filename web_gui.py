"""HTML-GUI для PreBook: те же возможности CLI, плюс два формата вывода.

Запуск: python web_gui.py   (или PreBook.exe — откроет http://127.0.0.1:8767)
"""
from __future__ import annotations

import io
import os
import sys
import threading
import time
import webbrowser
from dataclasses import asdict
from pathlib import Path

import uvicorn
from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from prebook import Config, VERSION, run_batch

FROZEN = getattr(sys, "frozen", False)
BASE = Path(sys.executable).parent if FROZEN else Path(__file__).resolve().parent
STATIC = Path(getattr(sys, "_MEIPASS", BASE)) / "static"
SETTINGS = BASE / "settings.json"
PORT = 8767

if FROZEN:  # windowed-сборка: у uvicorn не должно быть консоли
    sys.stdout = sys.stderr = io.StringIO()

app = FastAPI(title="PreBook")
app.mount("/static", StaticFiles(directory=str(STATIC)), name="static")


class RunIn(BaseModel):
    input_dir: str
    output_dir: str
    profile: str = "drama3"
    endpoint: str = "http://127.0.0.1:8080/v1/chat/completions"
    model: str = "gemma4"
    do_normalize: bool = True
    do_yo: bool = True
    do_llm_norm: bool = True
    do_intonation: bool = True
    do_voices: bool = True
    chunk_chars: int = 10000
    temperature: float = 0.2
    timeout: int = 600


state: dict = {"status": "idle", "log": [], "done": 0, "errors": 0}
_lock = threading.Lock()
_cancel = threading.Event()
_busy = False


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


@app.get("/api/settings")
def settings():
    cfg = Config.load(SETTINGS)
    return {**asdict(cfg), "version": VERSION, "input_dir": str(BASE / "input"),
            "output_dir": str(BASE / "output")}


@app.post("/api/run")
def start(body: RunIn):
    global _busy
    if _busy:
        return {"ok": False, "message": "уже идёт обработка", "code": "busy"}
    profile = body.profile if body.profile in ("drama3", "tinyvanya") else "drama3"
    cfg = Config(
        profile=profile, endpoint=body.endpoint.strip(), model=body.model.strip(),
        do_normalize=body.do_normalize, do_yo=body.do_yo, do_llm_norm=body.do_llm_norm,
        do_intonation=body.do_intonation,
        do_voices=body.do_voices, chunk_chars=body.chunk_chars,
        temperature=body.temperature, timeout=body.timeout,
    )
    cfg.save(SETTINGS)
    _cancel.clear()
    with _lock:
        state.update(status="running", log=[], done=0, errors=0)
    _busy = True

    def worker():
        global _busy
        def log(message: object) -> None:
            with _lock:
                state["log"].append(str(message))
                if len(state["log"]) > 1000:
                    del state["log"][:-1000]
        try:
            ok, errors = run_batch(Path(body.input_dir), Path(body.output_dir),
                                   cfg, log, _cancel)
            with _lock:
                state.update(status="cancelled" if _cancel.is_set() else "done",
                             done=ok, errors=errors)
        except Exception as exc:
            log(f"ОШИБКА: {exc}")
            with _lock:
                state["status"] = "error"
        finally:
            _busy = False

    threading.Thread(target=worker, daemon=True).start()
    return {"ok": True, "message": "started"}


@app.get("/api/status")
def status():
    with _lock:
        return {**state, "log": list(state["log"]), "busy": _busy}


@app.post("/api/cancel")
def cancel():
    _cancel.set()
    return {"ok": True}


@app.post("/api/shutdown")
def shutdown():
    threading.Thread(target=lambda: (time.sleep(0.5), os._exit(0)), daemon=True).start()
    return {"ok": True}


if __name__ == "__main__":
    STATIC.mkdir(parents=True, exist_ok=True)
    threading.Timer(1.0, lambda: webbrowser.open(f"http://127.0.0.1:{PORT}/")).start()
    uvicorn.run(app, host="127.0.0.1", port=PORT)
