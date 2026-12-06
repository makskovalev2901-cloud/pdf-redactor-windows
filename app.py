import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import pymupdf
import re
import os
import threading

# --- РЕГУЛЯРКИ ---

# 1. ПАСПОРТ (10 цифр подряд) - оставляем 4 последние
PASSPORT_RE = re.compile(r"\b\d{10}\b")

# 2. ТЕЛЕФОН (разные форматы, включая 8-800 и +7)
PHONE_RE = re.compile(r"(\+7|8)[\s\-\(]*\d{3}[\s\-\)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}")

# 3. ЧЛП (Номер членского билета) - ищем 9 цифр рядом со словом "ЧЛП"
CHLP_RE = re.compile(r"(?i)(ЧЛП|членск\w*\s+билет\w*)[\s:\-]*(\d{8,10})")

# 4. ДАТА РОЖДЕНИЯ (Самый сложный момент)
# 4.1 Формат DOB (как у Аэрофлота: DOB15DEC84)
DOB_SHORT_RE = re.compile(r"(?i)(DOB)(\d{2}[A-Z]{3}\d{2,4})")
# 4.2 Дата рядом со словами "Дата рождения" (для тех, где написано словами)
BIRTH_CONTEXT_RE = re.compile(
    r"(?i)(дата\s*рожд\w*|дата\s*р\.|д\.?\s*р\.?|родил\w*|birth\w*)[\s:]*"
    r"(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{1,2}\s+[А-Яа-яЁёA-Za-z]+\s+\d{2,4})"
)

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

                    # 1. ПАСПОРТ (10 цифр)
                    for m in PASSPORT_RE.finditer(text):
                        original = m.group()
                        digits = re.sub(r"\D", "", original)
                        replacement = "******" + digits[-4:] if len(digits) >= 4 else "[ПАСПОРТ]"
                        for rect in page.search_for(original):
                            page.add_redact_annot(rect, text=replacement, fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 2. ТЕЛЕФОН
                    for m in PHONE_RE.finditer(text):
                        for rect in page.search_for(m.group()):
                            page.add_redact_annot(rect, text="[ТЕЛЕФОН]", fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 3. ЧЛП
                    for m in CHLP_RE.finditer(text):
                        # Берем только цифры (группа 2), чтобы не затереть само слово "ЧЛП"
                        chlp_num = m.group(2)
                        for rect in page.search_for(chlp_num):
                            page.add_redact_annot(rect, text="[ЧЛП]", fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 4.1 ДАТА РОЖДЕНИЯ (DOB...)
                    for m in DOB_SHORT_RE.finditer(text):
                        dob_str = m.group(2) # Берем только дату (15DEC84)
                        for rect in page.search_for(dob_str):
                            page.add_redact_annot(rect, text="[ДАТА РОЖДЕНИЯ]", fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 4.2 ДАТА РОЖДЕНИЯ (рядом со словом)
                    for m in BIRTH_CONTEXT_RE.finditer(text):
                        date_str = m.group(2)
                        for rect in page.search_for(date_str):
                            page.add_redact_annot(rect, text="[ДАТА РОЖДЕНИЯ]", fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 🔥 ФИЗИЧЕСКИ ВЫРЕЗАЕМ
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
