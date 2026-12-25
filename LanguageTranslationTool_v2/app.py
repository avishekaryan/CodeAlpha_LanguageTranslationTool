"""Language Translation Tool - Tkinter GUI.
Features: 100+ languages, auto-detect, swap, copy, paste, text-to-speech,
history, character counter, background threads, Google->MyMemory fallback."""
import threading
import tkinter as tk
from tkinter import ttk, messagebox

import translator_core as core


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Language Translation Tool")
        self.geometry("780x620")
        self.minsize(680, 560)
        try:
            self.langs = core.get_languages()
        except Exception as exc:
            messagebox.showerror("No connection", f"Could not load languages:\n{exc}")
            self.destroy()
            return
        self.code_to_name = {v: k for k, v in self.langs.items()}
        self.src = tk.StringVar(value="auto detect")
        self.dst = tk.StringVar(value="nepali")
        self.status = tk.StringVar(value="Ready")
        self.counter = tk.StringVar(value=f"0 / {core.MAX_CHARS}")
        self._build()

    # ---------- UI ----------
    def _build(self):
        names = sorted(self.langs)
        top = ttk.Frame(self, padding=10)
        top.pack(fill="x")
        ttk.Label(top, text="From:").pack(side="left")
        ttk.Combobox(top, textvariable=self.src, values=["auto detect"] + names,
                     state="readonly", width=18).pack(side="left", padx=5)
        ttk.Button(top, text="\u21c4 Swap", command=self.swap).pack(side="left", padx=8)
        ttk.Label(top, text="To:").pack(side="left")
        ttk.Combobox(top, textvariable=self.dst, values=names,
                     state="readonly", width=18).pack(side="left", padx=5)

        ttk.Label(self, text="Enter text").pack(anchor="w", padx=10)
        self.inp = tk.Text(self, height=8, wrap="word", font=("Segoe UI", 11))
        self.inp.pack(fill="both", expand=True, padx=10)
        self.inp.bind("<<Modified>>", self._on_edit)
        row = ttk.Frame(self, padding=(10, 4))
        row.pack(fill="x")
        ttk.Button(row, text="Paste", command=self.paste).pack(side="left")
        ttk.Button(row, text="Clear", command=self.clear).pack(side="left", padx=5)
        ttk.Label(row, textvariable=self.counter).pack(side="right")

        act = ttk.Frame(self, padding=(10, 4))
        act.pack(fill="x")
        self.btn = ttk.Button(act, text="Translate  (Ctrl+Enter)", command=self.start_translate)
        self.btn.pack(side="left")
        self.bind("<Control-Return>", lambda e: self.start_translate())

        ttk.Label(self, text="Translation").pack(anchor="w", padx=10)
        self.out = tk.Text(self, height=8, wrap="word", font=("Segoe UI", 11), state="disabled")
        self.out.pack(fill="both", expand=True, padx=10)
        row2 = ttk.Frame(self, padding=(10, 4))
        row2.pack(fill="x")
        ttk.Button(row2, text="Copy", command=self.copy).pack(side="left")
        ttk.Button(row2, text="\U0001f50a Speak", command=self.speak).pack(side="left", padx=5)
        ttk.Button(row2, text="History", command=self.show_history).pack(side="left")
        ttk.Label(self, textvariable=self.status, relief="sunken", anchor="w").pack(fill="x", side="bottom")

    # ---------- helpers ----------
    def _code(self, var):
        return "auto" if var.get() == "auto detect" else self.langs[var.get()]

    def _set_output(self, text):
        self.out.config(state="normal")
        self.out.delete("1.0", "end")
        self.out.insert("1.0", text)
        self.out.config(state="disabled")

    def _on_edit(self, _=None):
        if self.inp.edit_modified():
            self.counter.set(f"{len(self.inp.get('1.0', 'end').strip())} / {core.MAX_CHARS}")
            self.inp.edit_modified(False)

    # ---------- actions ----------
    def swap(self):
        if self.src.get() == "auto detect":
            messagebox.showinfo("Swap", "Choose a specific source language to swap.")
            return
        a, b = self.src.get(), self.dst.get()
        self.src.set(b)
        self.dst.set(a)
        result = self.out.get("1.0", "end").strip()
        if result:
            self.inp.delete("1.0", "end")
            self.inp.insert("1.0", result)
            self._set_output("")

    def paste(self):
        try:
            self.inp.insert("end", self.clipboard_get())
        except tk.TclError:
            pass

    def clear(self):
        self.inp.delete("1.0", "end")
        self._set_output("")

    def copy(self):
        text = self.out.get("1.0", "end").strip()
        if text:
            self.clipboard_clear()
            self.clipboard_append(text)
            self.status.set("Copied to clipboard")

    def start_translate(self):
        text = self.inp.get("1.0", "end").strip()
        src, dst = self._code(self.src), self._code(self.dst)
        self.btn.config(state="disabled")
        self.status.set("Translating...")
        threading.Thread(target=self._worker, args=(text, src, dst), daemon=True).start()

    def _worker(self, text, src, dst):
        try:
            result, backend = core.translate_with_fallback(text, src, dst)
            core.add_history({"source": src, "target": dst, "text": text, "result": result})
            self.after(0, self._done, result, f"Done ({backend})")
        except (ValueError, RuntimeError) as exc:
            self.after(0, self._fail, str(exc))

    def _done(self, result, msg):
        self._set_output(result)
        self.status.set(msg)
        self.btn.config(state="normal")

    def _fail(self, msg):
        messagebox.showerror("Error", msg)
        self.status.set("Failed")
        self.btn.config(state="normal")

    def speak(self):
        text = self.out.get("1.0", "end").strip()
        if not text:
            return
        code = self._code(self.dst)
        self.status.set("Generating speech...")

        def run():
            try:
                core.speak(text, code)
                self.after(0, self.status.set, "Playing audio")
            except Exception as exc:
                self.after(0, messagebox.showerror, "Speech error", str(exc))
        threading.Thread(target=run, daemon=True).start()

    def show_history(self):
        win = tk.Toplevel(self)
        win.title("Translation history")
        win.geometry("620x400")
        box = tk.Text(win, wrap="word")
        box.pack(fill="both", expand=True)
        items = core.load_history()
        for it in items:
            box.insert("end", f"[{it['time']}] {it['source']} -> {it['target']}\n{it['text']}\n=> {it['result']}\n\n")
        if not items:
            box.insert("end", "No history yet.")
        box.config(state="disabled")
        ttk.Button(win, text="Clear history", command=lambda: (core.clear_history(), win.destroy())).pack()


if __name__ == "__main__":
    App().mainloop()
