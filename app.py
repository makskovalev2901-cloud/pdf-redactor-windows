import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import pymupdf
import re
import os
import threading

def process_s7(page, state):
    raw_dict = page.get_text("rawdict")
    for block in raw_dict["blocks"]:
        if "lines" not in block: continue
        for line in block["lines"]:
            for span in line["spans"]:
                text = "".join([char["c"] for char in span["chars"]]).strip()
                if re.fullmatch(r"\d{10}", text):
                    chars = span["chars"]
                    if len(chars) >= 6:
                        rect = pymupdf.Rect(chars[0]["bbox"][0], chars[0]["bbox"][1], chars[5]["bbox"][2], chars[5]["bbox"][3])
                        page.add_redact_annot(rect, fill=None)
                elif re.fullmatch(r"\d{9}", text):
                    chars = span["chars"]
                    if len(chars) >= 5:
                        rect = pymupdf.Rect(chars[0]["bbox"][0], chars[0]["bbox"][1], chars[4]["bbox"][2], chars[4]["bbox"][3])
                        page.add_redact_annot(rect, fill=None)

def process_aeroflot(page, state):
    text = page.get_text()
    
    # 1. Паспорт (Документ: 6910437299) - ищем в основном блоке, оставляем 4 цифры
    for m in re.finditer(r"(?i)(Документ|Паспорт|ПАСПОРТ|ПС)[^\d]{0,20}(\d{10})", text):
        num = m.group(2)
        state['seen_passports'].add(num) # Запоминаем
        for rect in page.search_for(num):
            chars_width = rect.width / 10.0
            redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * 6, rect.y1)
            page.add_redact_annot(redact_rect, fill=None)

    # 2. Поиск дублей внизу (P/1234/00R или похожие)
    # Оставляем 4 цифры в нижней строке
    for m in re.finditer(r"P/(\d{4})/\d+", text):
        dob_str = m.group(1)
        for rect in page.search_for(dob_str):
            # Не стираем, просто оставляем как есть, это уже 4 цифры
            pass

    # 3. Комбинированная строка (P6910437299/DOB15DEC84/...)
    for m in re.finditer(r"P(\d{10})/DOB(\d{2}[A-Z]{3}\d{2,4})", text):
        passport, dob = m.group(1), m.group(2)
        for rect in page.search_for(passport):
            chars_width = rect.width / 10.0
            redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * 6, rect.y1)
            page.add_redact_annot(redact_rect, fill=None)
        for rect in page.search_for(dob):
            page.add_redact_annot(rect, fill=None)
            
    # 4. Телефон
    for m in re.finditer(r"(\+7|8)[\s\-\(]*\d{3}[\s\-\)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}", text):
        for rect in page.search_for(m.group()):
            page.add_redact_annot(rect, fill=None)

def process_rzd(page, state):
    text = page.get_text()
    
    # 1. Паспорт (ПАСПОРТ РФ 6224 6219) - стираем первые 4 цифры (серию)
    for m in re.finditer(r"(?i)ПАСПОРТ\s*РФ[\s:]*(\d{4}\s?\d{6})", text):
        original_num = m.group(1)
        for rect in page.search_for(original_num):
            chars_width = rect.width / len(original_num)
            redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * 4, rect.y1)
            page.add_redact_annot(redact_rect, fill=None)

    # 2. Дата рождения + RUS
    for m in re.finditer(r"\b(\d{1,2}[./-]\d{1,2}[./-]\d{4}).{0,5}RUS\b", text):
        # Стираем дату
        for rect in page.search_for(m.group(1)):
            page.add_redact_annot(rect, fill=None)
        # Стираем RUS (если он отдельно)
        for rect in page.search_for("RUS"):
            page.add_redact_annot(rect, fill=None)
            
    # 3. Боковушка (полностью удаляем вертикальный текст)
    for block in page.get_text("dict")["blocks"]:
        if "lines" not in block: continue
        for line in block["lines"]:
            # Если текст вертикальный
            if line["dir"] == (0, -1) or line["dir"] == (0, 1):
                for span in line["spans"]:
                    rect = pymupdf.Rect(span["bbox"])
                    page.add_redact_annot(rect, fill=None)

def process_alrosa(page, state):
    text = page.get_text()
    
    # 1. Сначала ищем паспорт в основном блоке "Документ" (оставляем 4 цифры)
    for m in re.finditer(r"(?i)(Документ|Паспорт|ПАСПОРТ|ПС)[^\d]{0,20}(\d{10})", text):
        num = m.group(2)
        state['seen_passports'].add(num) # Запоминаем паспорт
        for rect in page.search_for(num):
            chars_width = rect.width / 10.0
            redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * 6, rect.y1)
            page.add_redact_annot(redact_rect, fill=None)

    # 2. Теперь ищем этот же паспорт в "Передаточных надписях" (PSPT ПС/...)
    for m in re.finditer(r"PSPT\s*ПС/(\d{10})/", text):
        passport_num = m.group(1)
        for rect in page.search_for(passport_num):
            if passport_num in state['seen_passports']:
                # Если в основном блоке уже оставили 4 цифры, тут стираем ПОЛНОСТЬЮ
                page.add_redact_annot(rect, fill=None)
            else:
                # Если не видели, оставляем 4 цифры
                chars_width = rect.width / 10.0
                redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * 6, rect.y1)
                page.add_redact_annot(redact_rect, fill=None)

def process_generic(page, state):
    text = page.get_text()
    # Общие правила - только телефон и даты
    for m in re.finditer(r"(\+7|8)[\s\-\(]*\d{3}[\s\-\)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}", text):
        for rect in page.search_for(m.group()):
            page.add_redact_annot(rect, fill=None)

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
                
                # Стейт для хранения уже найденных паспортов (чтобы не дублировать)
                state = {'seen_passports': set()}
                
                for page in doc:
                    text = page.get_text().lower()
                    
                    if "s7 airlines" in text or "маршрутная квитанция электронного билета s7" in text:
                        log_text.insert(tk.END, "  -> Тип: S7\n")
                        process_s7(page, state)
                    elif "аэрофлот" in text or "aeroflot" in text:
                        log_text.insert(tk.END, "  -> Тип: Аэрофлот\n")
                        process_aeroflot(page, state)
                    elif "пао ржд" in text or "электронный билет. контрольный купон" in text:
                        log_text.insert(tk.END, "  -> Тип: РЖД\n")
                        process_rzd(page, state)
                    elif "альянс авиа" in text or "алроса" in text:
                        log_text.insert(tk.END, "  -> Тип: Алроса\n")
                        process_alrosa(page, state)
                    else:
                        log_text.insert(tk.END, "  -> Неизвестный тип\n")
                        process_generic(page, state)

                    page.apply_redactions(images=0)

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
root.title("PII Redactor (Final)")
root.geometry("500x450")
tk.Label(root, text="Умное обезличивание", font=("Arial", 14, "bold")).pack(pady=10)
btn = tk.Button(root, text="Выбрать папку и обработать", font=("Arial", 12), bg="#4CAF50", fg="white", command=process_files)
btn.pack(pady=15, ipadx=10, ipady=5)
progress = ttk.Progressbar(root, orient="horizontal", length=400, mode="determinate")
progress.pack(pady=10)
log_text = tk.Text(root, height=12, width=60)
log_text.pack(pady=10)
root.mainloop()
