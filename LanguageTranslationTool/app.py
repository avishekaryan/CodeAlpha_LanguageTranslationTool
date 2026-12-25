import tkinter as tk
from tkinter import ttk, messagebox
from deep_translator import GoogleTranslator

LANGS = GoogleTranslator().get_supported_languages(as_dict=True)


def translate():
    text = source_box.get("1.0", "end").strip()
    if not text:
        messagebox.showwarning("Empty", "Enter some text first.")
        return
    try:
        result = GoogleTranslator(source=choices[src.get()], target=LANGS[dst.get()]).translate(text)
    except Exception as e:
        messagebox.showerror("Translation failed", str(e))
        return
    output_box.delete("1.0", "end")
    output_box.insert("1.0", result or "")


def copy():
    root.clipboard_clear()
    root.clipboard_append(output_box.get("1.0", "end").strip())


root = tk.Tk()
root.title("Language Translation Tool")
choices = {"auto": "auto", **LANGS}
src, dst = tk.StringVar(value="auto"), tk.StringVar(value="nepali")

top = ttk.Frame(root, padding=10)
top.pack()
ttk.Label(top, text="From").grid(row=0, column=0)
ttk.Combobox(top, textvariable=src, values=list(choices), state="readonly").grid(row=0, column=1, padx=5)
ttk.Label(top, text="To").grid(row=0, column=2)
ttk.Combobox(top, textvariable=dst, values=list(LANGS), state="readonly").grid(row=0, column=3, padx=5)

source_box = tk.Text(root, height=8, width=60, wrap="word")
source_box.pack(padx=10)
buttons = ttk.Frame(root, padding=8)
buttons.pack()
ttk.Button(buttons, text="Translate", command=translate).pack(side="left", padx=5)
ttk.Button(buttons, text="Copy result", command=copy).pack(side="left", padx=5)
output_box = tk.Text(root, height=8, width=60, wrap="word")
output_box.pack(padx=10, pady=(0, 10))
root.mainloop()
