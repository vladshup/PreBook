"""Графический интерфейс PreBook."""

from __future__ import annotations

import queue
import threading
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from prebook import Config, run_batch

SETTINGS = Path(__file__).with_name("settings.json")


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.cfg = Config.load(SETTINGS)
        self.messages: queue.Queue[tuple[str, object]] = queue.Queue()
        self.cancel = threading.Event()
        self.busy = False
        root.title("PreBook — подготовка текста для Drama 3")
        root.geometry("780x640")
        root.minsize(640, 480)
        self._build()
        root.after(100, self._drain)

    def _build(self) -> None:
        frame = ttk.Frame(self.root, padding=10)
        frame.pack(fill="both", expand=True)

        self.in_dir = tk.StringVar(value="input")
        self.out_dir = tk.StringVar(value="output")
        self.endpoint = tk.StringVar(value=self.cfg.endpoint)
        self.model = tk.StringVar(value=self.cfg.model)
        self.do_normalize = tk.BooleanVar(value=self.cfg.do_normalize)
        self.do_yo = tk.BooleanVar(value=self.cfg.do_yo)
        self.do_llm_norm = tk.BooleanVar(value=self.cfg.do_llm_norm)
        self.do_intonation = tk.BooleanVar(value=self.cfg.do_intonation)
        self.do_voices = tk.BooleanVar(value=self.cfg.do_voices)
        self.chunk_chars = tk.StringVar(value=str(self.cfg.chunk_chars))
        self.temperature = tk.StringVar(value=str(self.cfg.temperature))

        row = 0
        for label, var in (("Папка input:", self.in_dir), ("Папка output:", self.out_dir)):
            ttk.Label(frame, text=label).grid(row=row, column=0, sticky="w", pady=3)
            ttk.Entry(frame, textvariable=var).grid(row=row, column=1, columnspan=2, sticky="ew", pady=3)
            ttk.Button(frame, text="Обзор", command=lambda v=var: self._pick(v), width=9).grid(row=row, column=3, pady=3)
            row += 1

        ttk.Label(frame, text="llama-server URL:").grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(frame, textvariable=self.endpoint).grid(row=row, column=1, columnspan=3, sticky="ew", pady=3)
        row += 1
        ttk.Label(frame, text="Модель (alias):").grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(frame, textvariable=self.model).grid(row=row, column=1, columnspan=3, sticky="ew", pady=3)
        row += 1

        opts = ttk.Frame(frame)
        opts.grid(row=row, column=0, columnspan=4, sticky="w", pady=6)
        ttk.Checkbutton(opts, text="Нормализация", variable=self.do_normalize).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(opts, text="Ё-фикация", variable=self.do_yo).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(opts, text="LLM-нормализация", variable=self.do_llm_norm).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(opts, text="Интонация [ремарки]", variable=self.do_intonation).pack(side="left", padx=(0, 12))
        ttk.Checkbutton(opts, text="Голоса <|speaker:N|>", variable=self.do_voices).pack(side="left")
        row += 1

        ttk.Label(frame, text="Размер фрагмента, симв.:").grid(row=row, column=0, sticky="w", pady=3)
        ttk.Entry(frame, textvariable=self.chunk_chars, width=10).grid(row=row, column=1, sticky="w", pady=3)
        ttk.Label(frame, text="Temperature:").grid(row=row, column=2, sticky="e", pady=3)
        ttk.Entry(frame, textvariable=self.temperature, width=10).grid(row=row, column=3, sticky="w", pady=3)
        row += 1

        buttons = ttk.Frame(frame)
        buttons.grid(row=row, column=0, columnspan=4, sticky="ew", pady=8)
        self.start_btn = ttk.Button(buttons, text="Запустить", command=self._start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(buttons, text="Стоп", command=self._stop, state="disabled")
        self.stop_btn.pack(side="left", padx=6)
        self.progress = ttk.Progressbar(buttons, mode="indeterminate")
        self.progress.pack(side="left", fill="x", expand=True, padx=(12, 0))
        row += 1

        self.log = tk.Text(frame, height=16, wrap="word", state="disabled")
        self.log.grid(row=row, column=0, columnspan=3, sticky="nsew", pady=(4, 0))
        scroll = ttk.Scrollbar(frame, orient="vertical", command=self.log.yview)
        scroll.grid(row=row, column=3, sticky="ns", pady=(4, 0))
        self.log.configure(yscrollcommand=scroll.set)
        frame.columnconfigure(1, weight=1)
        frame.rowconfigure(row, weight=1)

    def _pick(self, var: tk.StringVar) -> None:
        folder = filedialog.askdirectory(initialdir=var.get() or ".")
        if folder:
            var.set(folder)

    def _write_log(self, text: str) -> None:
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def _collect(self) -> bool:
        try:
            cfg = Config(
                endpoint=self.endpoint.get().strip(),
                model=self.model.get().strip(),
                do_normalize=self.do_normalize.get(),
                do_yo=self.do_yo.get(),
                do_llm_norm=self.do_llm_norm.get(),
                do_intonation=self.do_intonation.get(),
                do_voices=self.do_voices.get(),
                chunk_chars=int(self.chunk_chars.get()),
                temperature=float(self.temperature.get().replace(",", ".")),
            )
        except ValueError as exc:
            messagebox.showerror("Ошибка", f"Проверьте числовые поля: {exc}")
            return False
        if not Path(self.in_dir.get()).is_dir():
            messagebox.showerror("Ошибка", "Папка input не существует")
            return False
        self.cfg = cfg
        cfg.save(SETTINGS)
        return True

    def _start(self) -> None:
        if self.busy or not self._collect():
            return
        self.busy = True
        self.cancel.clear()
        self.start_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.progress.start(12)
        threading.Thread(target=self._work, daemon=True).start()

    def _stop(self) -> None:
        self.cancel.set()
        self._write_log("Остановка после текущего фрагмента...")

    def _work(self) -> None:
        def log(message: object) -> None:
            self.messages.put(("log", str(message)))

        try:
            ok, errors = run_batch(
                Path(self.in_dir.get()), Path(self.out_dir.get()), self.cfg, log, self.cancel
            )
            self.messages.put(("done", (ok, errors)))
        except Exception as exc:
            self.messages.put(("error", str(exc)))

    def _drain(self) -> None:
        while True:
            try:
                kind, payload = self.messages.get_nowait()
            except queue.Empty:
                break
            if kind == "log":
                self._write_log(str(payload))
            else:
                self.busy = False
                self.progress.stop()
                self.start_btn.configure(state="normal")
                self.stop_btn.configure(state="disabled")
                if kind == "error":
                    self._write_log(f"ОШИБКА: {payload}")
                    messagebox.showerror("Ошибка", str(payload))
                else:
                    ok, errors = payload
                    self._write_log(f"Завершено: файлов {ok}, ошибок {errors}")
        self.root.after(100, self._drain)


def main() -> None:
    root = tk.Tk()
    App(root)
    root.mainloop()


if __name__ == "__main__":
    main()