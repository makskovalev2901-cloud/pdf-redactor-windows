import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import pymupdf
import re
import os
import threading

# --- РЕГУЛЯРКИ ---

# 1. ПАСПОРТ (ищем 10 цифр или формат ХХ ХХ ХХХХХХ) в пределах 20 символов после слова "Документ" или "Паспорт".
# .*? означает "любые символы (включая буквы ПС, пробелы, слэши) до тех пор, пока не найдем цифры"
PASSPORT_STRICT_RE = re.compile(
    r"(?i)(Документ|Паспорт|ПАСПОРТ)[^\d]{0,20}([4-6|8]\d{9}|\d{2}\s?\d{2}\s?\d{6})"
)

# 2. ЧЛП
CHLP_RE = re.compile(r"(?i)(ЧЛП|членск\w*\s+билет\w*)[\s:\-]*(\d{8,10})")

# 3. ДАТА РОЖДЕНИЯ
# 3.1 Формат DOB
DOB_SHORT_RE = re.compile(r"(?i)(DOB)(\d{2}[A-Z]{3}\d{2,4})")
# 3.2 Рядом со словом "Дата рождения"
BIRTH_CONTEXT_RE = re.compile(
    r"(?i)(дата\s*рожд\w*|дата\s*р\.|д\.?\s*р\.?|родил\w*|birth\w*)[\s:]*"
    r"(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{1,2}\s+[А-Яа-яЁёA-Za-z]+\s+\d{2,4})"
)
# 3.3 РЖД формат. Заменили \s+ на .{0,5} чтобы поймать переносы строк и невидимые символы перед RUS
RZD_DATE_RE = re.compile(r"\b(\d{1,2}[./-]\d{1,2}[./-]\d{4}).{0,5}RUS\b")

# 4. ТЕЛЕФОН
PHONE_RE = re.compile(r"(\+7|8)[\s\-\(]*\d{3}[\s\-\)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}")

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

                    # 1. ПАСПОРТ
                    for m in PASSPORT_STRICT_RE.finditer(text):
                        original_num = m.group(2)
                        digits = re.sub(r"\D", "", original_num)
                        replacement = "******" + digits[-4:] if len(digits) >= 4 else "[ПАСПОРТ]"
                        
                        for rect in page.search_for(original_num):
                            page.add_redact_annot(rect, text=replacement, fontsize=7, fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 2. ЧЛП
                    for m in CHLP_RE.finditer(text):
                        chlp_num = m.group(2)
                        digits = re.sub(r"\D", "", chlp_num)
                        replacement = "******" + digits[-4:] if len(digits) >= 4 else "[ЧЛП]"
                        for rect in page.search_for(chlp_num):
                            page.add_redact_annot(rect, text=replacement, fontsize=7, fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 3.1 ДАТА РОЖДЕНИЯ (DOB)
                    for m in DOB_SHORT_RE.finditer(text):
                        dob_str = m.group(2)
                        for rect in page.search_for(dob_str):
                            page.add_redact_annot(rect, text="[Д.Р.]", fontsize=7, fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 3.2 ДАТА РОЖДЕНИЯ (рядом со словом)
                    for m in BIRTH_CONTEXT_RE.finditer(text):
                        date_str = m.group(2)
                        for rect in page.search_for(date_str):
                            page.add_redact_annot(rect, text="[Д.Р.]", fontsize=7, fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 3.3 ДАТА РОЖДЕНИЯ (РЖД формат)
                    for m in RZD_DATE_RE.finditer(text):
                        date_str = m.group(1)
                        for rect in page.search_for(date_str):
                            page.add_redact_annot(rect, text="[Д.Р.]", fontsize=7, fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 4. ТЕЛЕФОН
                    for m in PHONE_RE.finditer(text):
                        for rect in page.search_for(m.group()):
                            page.add_redact_annot(rect, text="[ТЕЛ]", fontsize=7, fill=(0, 0, 0), text_color=(1, 1, 1))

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
