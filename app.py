import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import pymupdf
import re
import os
import threading

PASSPORT_RE = re.compile(r"\b\d{4}\s*[- ]?\s*\d{6}\b")
PHONE_RE = re.compile(r"(\+7|8)[\s\-\(]*\d{3}[\s\-\)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}")
DATE_RE = re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-]\d{4}\b")
TICKET_RE = re.compile(r"(?i)(членск\w*\s+билет\w*)\s*[№#]?\s*\d+")

def process_files():
    folder = filedialog.askdirectory(title="Выберите папку с PDF файлами")
    if not folder: return
    out_folder = os.path.join(folder, "output_redacted")
    if not os.path.exists(out_folder): os.makedirs(out_folder)
    files = [f for f in os.listdir(folder) if f.lower().endswith('.pdf')]
    if not files:
        messagebox.showwarning("Внимание", "В папке нет PDF!")
        return

    btn.config(state=tk.DISABLED)
    progress['maximum'] = len(files)
    progress['value'] = 0
    log_text.delete(1.0, tk.END)
    
    def worker():
        for idx, filename in enumerate(files):
            in_path = os.path.join(folder, filename)
            out_path = os.path.join(out_folder, filename)
            log_text.insert(tk.END, f"Обработка: {filename}...\n")
            log_text.see(tk.END)
            try:
                doc = pymupdf.open(in_path)
                for page in doc:
                    text = page.get_text()
                    if not text.strip(): continue
                    for m in PASSPORT_RE.finditer(text):
                        original = m.group()
                        digits = re.sub(r"\D", "", original)
                        replacement = "******" + digits[-4:] if len(digits) >= 4 else "[ПАСПОРТ]"
                        for rect in page.search_for(original):
                            page.add_redact_annot(rect, text=replacement, fill=(0, 0, 0), text_color=(1, 1, 1))
                    for m in PHONE_RE.finditer(text):
                        for rect in page.search_for(m.group()):
                            page.add_redact_annot(rect, text="[ТЕЛЕФОН]", fill=(0, 0, 0), text_color=(1, 1, 1))
                    for m in DATE_RE.finditer(text):
                        for rect in page.search_for(m.group()):
                            page.add_redact_annot(rect, text="[ДАТА]", fill=(0, 0, 0), text_color=(1, 1, 1))
                    for m in TICKET_RE.finditer(text):
                        for rect in page.search_for(m.group()):
                            page.add_redact_annot(rect, text="[БИЛЕТ]", fill=(0, 0, 0), text_color=(1, 1, 1))
                    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_PIXELS)
                doc.save(out_path, garbage=4, deflate=True)
                doc.close()
                log_text.insert(tk.END, f"✅ Готово: {filename}\n")
            except Exception as e:
                log_text.insert(tk.END, f"❌ Ошибка: {str(e)}\n")
            progress['value'] = idx + 1
            root.update_idletasks()
        btn.config(state=tk.NORMAL)
        messagebox.showinfo("Успех", f"Обработано: {len(files)} файлов\n{out_folder}")

    threading.Thread(target=worker, daemon=True).start()

root = tk.Tk()
root.title("PII Redactor")
root.geometry("500x400")
tk.Label(root, text="Обезличивание PDF", font=("Arial", 14, "bold")).pack(pady=10)
btn = tk.Button(root, text="Выбрать папку и обработать", font=("Arial", 12), bg="#4CAF50", fg="white", command=process_files)
btn.pack(pady=15, ipadx=10, ipady=5)
progress = ttk.Progressbar(root, orient="horizontal", length=400, mode="determinate")
progress.pack(pady=10)
log_text = tk.Text(root, height=10, width=60)
log_text.pack(pady=10)
root.mainloop()
