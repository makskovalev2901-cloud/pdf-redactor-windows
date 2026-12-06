import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import pymupdf
import re
import os
import threading

# --- РЕГУЛЯРКИ ---

# 1. ПАСПОРТ "В ЛОБ": Только если есть слово ПАСПОРТ/ДОКУМЕНТ
PASSPORT_STRICT_RE = re.compile(
    r"(?i)(Документ|Паспорт|ПАСПОРТ)[\s:\/]*(?:РФ)?[\s:\/]*(\d{10}|\d{2}\s?\d{2}\s?\d{6})"
)

# 2. ПАСПОРТ "БЕЗ СЛОВ": Ищем 10 цифр подряд (начиная с 4,5,6,8) или формат ХХ ХХ ХХХХХХ
# Но исключаем случаи, если рядом стоят слова ИНН, билет, КПП
PASSPORT_LOOSE_RE = re.compile(r"\b([4-6|8]\d{9}|\d{2}\s\d{2}\s\d{6})\b")

# 3. ЧЛП (Номер членского билета)
CHLP_RE = re.compile(r"(?i)(ЧЛП|членск\w*\s+билет\w*)[\s:\-]*(\d{8,10})")

# 4. ДАТА РОЖДЕНИЯ
DOB_SHORT_RE = re.compile(r"(?i)(DOB)(\d{2}[A-Z]{3}\d{2,4})")
BIRTH_CONTEXT_RE = re.compile(
    r"(?i)(дата\s*рожд\w*|дата\s*р\.|д\.?\s*р\.?|родил\w*|birth\w*|ПАСПОРТ\s*РФ)[\s:]*"
    r"(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{1,2}\s+[А-Яа-яЁёA-Za-z]+\s+\d{2,4})"
)

# 5. ТЕЛЕФОН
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

                    # Сначала собираем все найденные паспорта, чтобы не дублировать
                    found_passports = set()

                    # 1. Строгий поиск паспорта (по слову)
                    for m in PASSPORT_STRICT_RE.finditer(text):
                        original_num = m.group(2)
                        digits = re.sub(r"\D", "", original_num)
                        if len(digits) >= 4:
                            found_passports.add(original_num)
                            replacement = "******" + digits[-4:]
                            for rect in page.search_for(original_num):
                                page.add_redact_annot(rect, text=replacement, fontsize=9, fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 2. Свободный поиск паспорта (без слов, но с защитой)
                    for m in PASSPORT_LOOSE_RE.finditer(text):
                        original_num = m.group(1)
                        if original_num in found_passports:
                            continue # Уже затерли выше
                        
                        # Проверяем контекст: не ИНН ли это и не билет ли
                        # Берем 30 символов до и после найденного числа
                        start = max(0, m.start() - 30)
                        end = min(len(text), m.end() + 30)
                        context = text[start:end].lower()

                        # Если рядом есть ИНН, номер билета или КПП — пропускаем
                        if any(word in context for word in ['инн', 'билет', 'кпп', 'итого', 'тариф', 'сбор']):
                            continue

                        digits = re.sub(r"\D", "", original_num)
                        replacement = "******" + digits[-4:]
                        for rect in page.search_for(original_num):
                            page.add_redact_annot(rect, text=replacement, fontsize=9, fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 3. ЧЛП (Номер членского билета)
                    for m in CHLP_RE.finditer(text):
                        chlp_num = m.group(2)
                        digits = re.sub(r"\D", "", chlp_num)
                        replacement = "******" + digits[-4:] if len(digits) >= 4 else "[ЧЛП]"
                        for rect in page.search_for(chlp_num):
                            page.add_redact_annot(rect, text=replacement, fontsize=9, fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 4.1 ДАТА РОЖДЕНИЯ (DOB)
                    for m in DOB_SHORT_RE.finditer(text):
                        dob_str = m.group(2)
                        for rect in page.search_for(dob_str):
                            page.add_redact_annot(rect, text="[Д.Р.]", fontsize=9, fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 4.2 ДАТА РОЖДЕНИЯ (рядом со словом)
                    for m in BIRTH_CONTEXT_RE.finditer(text):
                        date_str = m.group(2)
                        for rect in page.search_for(date_str):
                            page.add_redact_annot(rect, text="[Д.Р.]", fontsize=9, fill=(0, 0, 0), text_color=(1, 1, 1))

                    # 5. ТЕЛЕФОН
                    for m in PHONE_RE.finditer(text):
                        for rect in page.search_for(m.group()):
                            page.add_redact_annot(rect, text="[ТЕЛ]", fontsize=9, fill=(0, 0, 0), text_color=(1, 1, 1))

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
