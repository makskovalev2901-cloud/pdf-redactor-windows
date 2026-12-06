import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import pymupdf
import re
import os
import threading

# --- РЕГУЛЯРКИ ---
PASSPORT_STRICT_RE = re.compile(
    r"(?i)(Документ|Паспорт|ПАСПОРТ|ПС)[^\d]{0,20}([4-6|8]\d{9}|\d{2}\s?\d{2}\s?\d{6})"
)
CHLP_RE = re.compile(r"(?i)(ЧЛП|членск\w*\s+билет\w*)[\s:\-]*(\d{8,10})")
DOB_SHORT_RE = re.compile(r"(?i)(DOB)(\d{2}[A-Z]{3}\d{2,4})")
BIRTH_CONTEXT_RE = re.compile(
    r"(?i)(дата\s*рожд\w*|дата\s*р\.|д\.?\s*р\.?|родил\w*|birth\w*)[\s:]*"
    r"(\d{1,2}[./-]\d{1,2}[./-]\d{2,4}|\d{1,2}\s+[А-Яа-яЁёA-Za-z]+\s+\d{2,4})"
)
RZD_DATE_RE = re.compile(r"\b(\d{1,2}[./-]\d{1,2}[./-]\d{4}).{0,5}RUS\b")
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
                    text = page.get_text("dict")  # Получаем структуру текста (с блоками и шрифтами)
                    
                    # 1. ПАСПОРТ (10 цифр, оставляем 4)
                    for m in PASSPORT_STRICT_RE.finditer(page.get_text()):
                        original_num = m.group(2)
                        digits = re.sub(r"\D", "", original_num)
                        if len(digits) < 4: continue
                        
                        # Ищем этот текст в блоках, чтобы узнать его координаты и шрифт
                        for block in text["blocks"]:
                            if "lines" not in block: continue
                            for line in block["lines"]:
                                for span in line["spans"]:
                                    if original_num in span["text"]:
                                        rect = pymupdf.Rect(span["bbox"])
                                        font_size = span["size"]
                                        font_name = span["font"]
                                        
                                        # 1. Стираем полностью (без заливки)
                                        page.add_redact_annot(rect, fill=None)
                                        # 2. Вставляем последние 4 цифры
                                        # Считаем примерную ширину для 6 стертых цифр
                                        x_start = rect.x0 + (rect.width * 0.6) 
                                        page.insert_text(
                                            (x_start, rect.y1 - (font_size * 0.2)), 
                                            digits[-4:], 
                                            fontsize=font_size, 
                                            fontname=font_name
                                        )
                    
                    # 2. ЧЛП (9 цифр, оставляем 4)
                    for m in CHLP_RE.finditer(page.get_text()):
                        chlp_num = m.group(2)
                        digits = re.sub(r"\D", "", chlp_num)
                        if len(digits) < 4: continue
                        for block in text["blocks"]:
                            if "lines" not in block: continue
                            for line in block["lines"]:
                                for span in line["spans"]:
                                    if chlp_num in span["text"]:
                                        rect = pymupdf.Rect(span["bbox"])
                                        page.add_redact_annot(rect, fill=None)
                                        x_start = rect.x0 + (rect.width * 0.5)
                                        page.insert_text(
                                            (x_start, rect.y1 - (span["size"] * 0.2)), 
                                            digits[-4:], 
                                            fontsize=span["size"], 
                                            fontname=span["font"]
                                        )

                    # 3. Даты (удаляем полностью, без вставки)
                    for regex in [DOB_SHORT_RE, BIRTH_CONTEXT_RE, RZD_DATE_RE]:
                        for m in regex.finditer(page.get_text()):
                            val = m.group(2) if len(m.groups()) > 1 else m.group(1)
                            for rect in page.search_for(val):
                                page.add_redact_annot(rect, fill=None) # Удалить без плашки
                                
                    # 4. Телефон (удаляем полностью)
                    for m in PHONE_RE.finditer(page.get_text()):
                        for rect in page.search_for(m.group()):
                            page.add_redact_annot(rect, fill=None)

                    # 🔥 ПРИМЕНЯЕМ УДАЛЕНИЕ
                    page.apply_redactions()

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
