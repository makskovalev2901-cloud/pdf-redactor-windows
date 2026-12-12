import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import pymupdf
import re
import os
import threading
import time

# --- ПОИСК ФИО (для лога, не для названия файла) ---
def get_passenger_name(page):
    text = page.get_text()
    patterns = [
        r"(?i)Пассажир[s]?[\s:\n]*([А-ЯЁA-Z][А-ЯЁA-Zа-яёa-z\s\-/]+)",
        r"(?i)Name of passenger[\s:\n]*([А-ЯЁA-Z][А-ЯЁA-Zа-яёa-z\s\-/]+)",
        r"(?i)Фамилия пассажира[\s:\n]*([А-ЯЁA-Z][А-ЯЁA-Zа-яёa-z\s\-/]+)",
    ]
    for pattern in patterns:
        match = re.search(pattern, text)
        if match:
            name = match.group(1).strip().split('\n')[0]
            name = re.sub(r'[^А-Яа-яЁёA-Za-z\s_\-]', '', name).strip()
            if len(name) > 3:
                return name.replace(" ", "_")
    return "Unknown"

# --- ПРАВИЛА ДЛЯ S7 ---
def process_s7(page, state):
    raw_dict = page.get_text("rawdict")
    for block in raw_dict["blocks"]:
        if "lines" not in block: continue
        for line in block["lines"]:
            line_text = "".join([span["text"] for span in line["spans"]])
            
            if re.search(r"[А-ЯЁA-Z]{3,}", line_text) and not any(w in line_text.lower() for w in ["s7", "авиа", "квитанция", "билет", "пассажир", "airlines"]):
                for span in line["spans"]:
                    digits = [c for c in span["chars"] if c["c"].isdigit()]
                    text_digits = "".join([c["c"] for c in digits])
                    
                    if len(text_digits) == 13: continue
                    
                    if len(text_digits) in [4, 9, 10]:
                        if len(digits) > 4:
                            start_char = digits[0]
                            end_char = digits[-(5)] 
                            rect = pymupdf.Rect(
                                start_char["bbox"][0], start_char["bbox"][1], 
                                end_char["bbox"][2], end_char["bbox"][3]
                            )
                            page.add_redact_annot(rect, fill=None)
                        else:
                            page.add_redact_annot(pymupdf.Rect(span["bbox"]), fill=None)
                            
            # Отдельно ищем 9-значные ЧЛП
            for span in line["spans"]:
                digits = [c for c in span["chars"] if c["c"].isdigit()]
                text_digits = "".join([c["c"] for c in digits])
                if len(text_digits) == 9:
                    if len(digits) > 4:
                        start_char = digits[0]
                        end_char = digits[-(5)] 
                        rect = pymupdf.Rect(
                            start_char["bbox"][0], start_char["bbox"][1], 
                            end_char["bbox"][2], end_char["bbox"][3]
                        )
                        page.add_redact_annot(rect, fill=None)

# --- ПРАВИЛА ДЛЯ АЭРОФЛОТА ---
def process_aeroflot(page, state):
    text = page.get_text()
    for m in re.finditer(r"(?i)(Документ|Паспорт|ПАСПОРТ|ПС)[^\d]{0,20}(\d{10})", text):
        num = m.group(2)
        for rect in page.search_for(num):
            char_w = rect.width / 10.0
            page.add_redact_annot(pymupdf.Rect(rect.x0, rect.y0, rect.x0 + char_w*6, rect.y1), fill=None)
            
    for m in re.finditer(r"(?i)(Bonus|Бонус)[^\d]{0,20}(\d{4,})", text):
        num = m.group(2)
        for rect in page.search_for(num):
            char_w = rect.width / len(num)
            page.add_redact_annot(pymupdf.Rect(rect.x0, rect.y0, rect.x0 + char_w*(len(num)-4), rect.y1), fill=None)
            
    for m in re.finditer(r"P\s*(\d{4,10})\s*/\s*DOB", text):
        passport = m.group(1)
        for rect in page.search_for(passport):
            char_w = rect.width / len(passport)
            if len(passport) == 10:
                page.add_redact_annot(pymupdf.Rect(rect.x0, rect.y0, rect.x0 + char_w*6, rect.y1), fill=None)
            else:
                page.add_redact_annot(rect, fill=None)
                
    for m in re.finditer(r"(?i)DOB\s*(\d{2}[A-Z]{3}\d{2,4}|\d{1,2}[./-]\d{1,2}[./-]\d{2,4})", text):
        for rect in page.search_for(m.group(1)):
            page.add_redact_annot(rect, fill=None)
            
    for m in re.finditer(r"P\s*(\d{4,10})\s*/\s*(\d{2}[A-Z]{3}\d{2,4}|\d{1,2}[./-]\d{1,2}[./-]\d{2,4})", text):
        date_str = m.group(2)
        for rect in page.search_for(date_str):
            page.add_redact_annot(rect, fill=None)
            
    for rect in page.search_for("DOB"):
        page.add_redact_annot(rect, fill=None)

# --- ПРАВИЛА ДЛЯ АЛЬЯНСА/ТКП (С РАЗДЕЛЕНИЕМ ПО ПЕРЕВОЗЧИКУ) ---
def process_alians(page, state):
    text = page.get_text().lower()
    
    # 1. Аэрофлот внутри Альянса/ТКП
    if "аэрофлот" in text or "aeroflot" in text or "су, публичное" in text:
        for m in re.finditer(r"(?i)(Документ|Паспорт|ПАСПОРТ|ПС)[^\d]{0,20}(\d{10})", text):
            num = m.group(2)
            for rect in page.search_for(num):
                char_w = rect.width / 10.0
                page.add_redact_annot(pymupdf.Rect(rect.x0, rect.y0, rect.x0 + char_w*6, rect.y1), fill=None)
                
        for m in re.finditer(r"P\s*(\d{4,10})\s*/\s*DOB", text):
            passport = m.group(1)
            for rect in page.search_for(passport):
                char_w = rect.width / len(passport)
                if len(passport) == 10:
                    page.add_redact_annot(pymupdf.Rect(rect.x0, rect.y0, rect.x0 + char_w*6, rect.y1), fill=None)
                else:
                    page.add_redact_annot(rect, fill=None)
                    
        for m in re.finditer(r"(?i)DOB\s*(\d{2}[A-Z]{3}\d{2,4}|\d{1,2}[./-]\d{1,2}[./-]\d{2,4})", text):
            for rect in page.search_for(m.group(1)):
                page.add_redact_annot(rect, fill=None)
                
        for rect in page.search_for("DOB"):
            page.add_redact_annot(rect, fill=None)

    # 2. S7 внутри Альянса/ТКП
    elif "s7" in text or "сибирь" in text:
        raw_dict = page.get_text("rawdict")
        for block in raw_dict["blocks"]:
            if "lines" not in block: continue
            for line in block["lines"]:
                line_text = "".join([span["text"] for span in line["spans"]])
                if re.search(r"[А-ЯЁA-Z]{3,}", line_text):
                    for span in line["spans"]:
                        digits = [c for c in span["chars"] if c["c"].isdigit()]
                        text_digits = "".join([c["c"] for c in digits])
                        if len(text_digits) == 10:
                            rect = pymupdf.Rect(
                                digits[0]["bbox"][0], digits[0]["bbox"][1], 
                                digits[-(5)]["bbox"][2], digits[-(5)]["bbox"][3]
                            )
                            page.add_redact_annot(rect, fill=None)

    # 3. Остальные (Северсталь, ЮТэйр, Алроса и т.д.)
    else:
        for m in re.finditer(r"(?i)(ПС|ДОК|PSPT|Документ|Паспорт|IDPP|ADT)[^\d]{0,30}(\d{4,10})", text):
            num = m.group(2)
            for rect in page.search_for(num):
                char_w = rect.width / len(num)
                if len(num) >= 10:
                    page.add_redact_annot(pymupdf.Rect(rect.x0, rect.y0, rect.x0 + char_w*6, rect.y1), fill=None)
                else:
                    page.add_redact_annot(rect, fill=None)

        lines = page.get_text().split('\n')
        for line in lines:
            line = line.strip()
            if re.fullmatch(r"\d{4}", line):
                if not (1900 < int(line) < 2100):
                    for rect in page.search_for(line):
                        page.add_redact_annot(rect, fill=None)

        raw_dict = page.get_text("rawdict")
        for block in raw_dict["blocks"]:
            if "lines" not in block: continue
            for line in block["lines"]:
                line_text = "".join([span["text"] for span in line["spans"]])
                if re.search(r"[А-ЯЁA-Z]{3,}", line_text) and not any(w in line_text.lower() for w in ["альянс", "авиа", "квитанция", "билет", "пассажир", "северсталь", "ткп"]):
                    for span in line["spans"]:
                        digits = [c for c in span["chars"] if c["c"].isdigit()]
                        text_digits = "".join([c["c"] for c in digits])
                        
                        if len(text_digits) == 4 and not (1900 < int(text_digits) < 2100):
                            page.add_redact_annot(pymupdf.Rect(span["bbox"]), fill=None)
                        elif len(text_digits) == 10:
                            start_idx = max(0, text.find(text_digits) - 30)
                            context = text[start_idx:start_idx+50].lower()
                            if "инн" not in context and "билет" not in context and "кпп" not in context:
                                rect = pymupdf.Rect(
                                    digits[0]["bbox"][0], digits[0]["bbox"][1], 
                                    digits[-(5)]["bbox"][2], digits[-(5)]["bbox"][3]
                                )
                                page.add_redact_annot(rect, fill=None)

        for m in re.finditer(r"P\s*(\d{4,10})\s*/\s*DOB", text):
            passport = m.group(1)
            for rect in page.search_for(passport):
                char_w = rect.width / len(passport)
                if len(passport) >= 10:
                    page.add_redact_annot(pymupdf.Rect(rect.x0, rect.y0, rect.x0 + char_w*6, rect.y1), fill=None)
                else:
                    page.add_redact_annot(rect, fill=None)
        for rect in page.search_for("DOB"):
            page.add_redact_annot(rect, fill=None)

# --- ПРАВИЛА ДЛЯ РЖД ---
def process_rzd(page, state):
    text = page.get_text()
    
    for m in re.finditer(r"(?i)ПАСПОРТ\s*РФ[\s:]*(\d{4}\s?\d{6})", text):
        original_num = m.group(1)
        clean_num = original_num.replace(" ", "")
        for rect in page.search_for(original_num):
            chars_width = rect.width / len(clean_num)
            page.add_redact_annot(pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * (len(clean_num) - 4), rect.y1), fill=None)

    for m in re.finditer(r"\b(\d{1,2}[./-]\d{1,2}[./-]\d{4})\b", text):
        date_str = m.group(1)
        start_idx = max(0, m.start() - 30)
        end_idx = min(len(text), m.end() + 30)
        context = text[start_idx:end_idx].lower()
        if "рожд" in context or "rus" in context:
            for rect in page.search_for(date_str):
                page.add_redact_annot(rect, fill=None)

    for m in re.finditer(r"(?i)(Сумма к возврату|Amount to be returned)[^\d]{0,20}(\d+)", text):
        for rect in page.search_for(m.group(2)):
            page.add_redact_annot(rect, fill=None)

    for rect in page.search_for("RUS"):
        page.add_redact_annot(rect, fill=None)

    for block in page.get_text("dict")["blocks"]:
        if "lines" not in block: continue
        for line in block["lines"]:
            if line["dir"] == (0, -1) or line["dir"] == (0, 1):
                for span in line["spans"]:
                    page.add_redact_annot(pymupdf.Rect(span["bbox"]), fill=None)

# --- ГЛАВНАЯ ЛОГИКА ---
def process_files():
    folder = filedialog.askdirectory(title="Выберите папку с PDF")
    if not folder: return
    
    out_folder = os.path.join(folder, "Без_ПД")
    if not os.path.exists(out_folder): os.makedirs(out_folder)
    
    files = [f for f in os.listdir(folder) if f.lower().endswith('.pdf')]
    if not files: return

    btn.config(state=tk.DISABLED)
    progress['maximum'] = len(files)
    progress['value'] = 0
    log_text.delete(1.0, tk.END)
    
    def worker():
        for idx, filename in enumerate(files):
            in_path = os.path.join(folder, filename)
            out_path = os.path.join(out_folder, filename)
            
            try:
                doc = pymupdf.open(in_path)
                state = {'seen': set()}
                
                for page in doc:
                    text = page.get_text().lower()
                    
                    # РОУТЕР
                    if "s7 airlines" in text:
                        process_s7(page, state)
                    elif "аэрофлот" in text:
                        process_aeroflot(page, state)
                    elif "пао ржд" in text or "контрольный купон" in text:
                        process_rzd(page, state)
                    elif "альянс авиа" in text or "ткп" in text or "агентство делового туризма" in text or "северсталь" in text or "alavia" in text:
                        process_alians(page, state)
                    else:
                        process_alians(page, state) # На всякий случай
                    
                    # Телефоны
                    for m in re.finditer(r"(\+7|8)[\s\-\(]*\d{3}[\s\-\)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}", page.get_text()):
                        for rect in page.search_for(m.group()):
                            page.add_redact_annot(rect, fill=None)

                    page.apply_redactions(images=0)

                doc.save(out_path, garbage=4, deflate=True)
                doc.close()
                log_text.insert(tk.END, f"✅ Готово: {filename}\n")
            except Exception as e:
                log_text.insert(tk.END, f"❌ Ошибка {filename}: {str(e)}\n")
            
            progress['value'] = idx + 1
            root.update_idletasks()
            time.sleep(0.05)
            
        btn.config(state=tk.NORMAL)
        messagebox.showinfo("Успех", f"Готово! Файлы в папке:\n{out_folder}")

    threading.Thread(target=worker, daemon=True).start()

# --- ИНТЕРФЕЙС ---
def setup_styles():
    style = ttk.Style()
    style.theme_use('clam')
    BG_COLOR = "#1e1e2e"
    ACCENT_COLOR = "#89b4fa"
    FG_COLOR = "#cdd6f4"
    BTN_BG = "#313244"
    root.configure(bg=BG_COLOR)
    style.configure("TLabel", background=BG_COLOR, foreground=FG_COLOR, font=("Segoe UI", 10))
    style.configure("Header.TLabel", font=("Segoe UI", 16, "bold"), foreground=ACCENT_COLOR, background=BG_COLOR)
    style.configure("TButton", background=BTN_BG, foreground=FG_COLOR, borderwidth=0, focusthickness=0, padding=10, font=("Segoe UI", 11))
    style.map("TButton", background=[('active', "#45475a"), ('disabled', '#2a2a3a')], foreground=[('disabled', '#666')])
    style.configure("TProgressbar", troughcolor=BG_COLOR, background=ACCENT_COLOR, thickness=10)

def create_ui():
    global root, btn, progress, log_text
    root = tk.Tk()
    root.title("PII Redactor - Финальная версия")
    root.geometry("550x600")
    setup_styles()

    main_frame = tk.Frame(root, bg="#1e1e2e", padx=30, pady=30)
    main_frame.pack(expand=True, fill="both")

    ttk.Label(main_frame, text="PII Redactor", style="Header.TLabel").pack(pady=(0, 5))
    ttk.Label(main_frame, text="Умное удаление данных", font=("Segoe UI", 9)).pack(pady=(0, 20))

    btn = ttk.Button(main_frame, text="Выбрать папку с PDF", command=process_files)
    btn.pack(fill="x", pady=10)

    progress = ttk.Progressbar(main_frame, orient="horizontal", mode="determinate")
    progress.pack(fill="x", pady=10)

    log_frame = tk.Frame(main_frame, bg="#11111b", padx=2, pady=2)
    log_frame.pack(fill="both", expand=True, pady=(10, 0))
    
    log_text = tk.Text(log_frame, height=12, bg="#11111b", fg="#a6e3a1", font=("Consolas", 10), borderwidth=0, highlightthickness=0)
    log_text.pack(fill="both", expand=True, padx=10, pady=10)

    root.mainloop()

if __name__ == "__main__":
    create_ui()
