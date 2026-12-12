import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import pymupdf
import re
import os
import threading
import time

# --- ФУНКЦИИ ОБРАБОТКИ ---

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
    for m in re.finditer(r"(?i)(Документ|Паспорт|ПАСПОРТ|ПС)[^\d]{0,20}(\d{10})", text):
        num = m.group(2)
        state['seen_passports'].add(num)
        for rect in page.search_for(num):
            chars_width = rect.width / 10.0
            redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * 6, rect.y1)
            page.add_redact_annot(redact_rect, fill=None)

    for m in re.finditer(r"P/(\d{4})/\d+", text):
        dob_str = m.group(1)
        for rect in page.search_for(dob_str):
            page.add_redact_annot(rect, fill=None)

    for m in re.finditer(r"P(\d{10})/DOB(\d{2}[A-Z]{3}\d{2,4})", text):
        passport, dob = m.group(1), m.group(2)
        for rect in page.search_for(passport):
            chars_width = rect.width / 10.0
            redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * 6, rect.y1)
            page.add_redact_annot(redact_rect, fill=None)
        for rect in page.search_for(dob):
            page.add_redact_annot(rect, fill=None)

    for m in re.finditer(r"(\+7|8)[\s\-\(]*\d{3}[\s\-\)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}", text):
        for rect in page.search_for(m.group()):
            page.add_redact_annot(rect, fill=None)

def process_rzd(page, state):
    text = page.get_text()
    
    # 1. Паспорт - оставляем 4 цифры
    for m in re.finditer(r"(?i)ПАСПОРТ\s*РФ[\s:]*(\d{4}\s?\d{6})", text):
        original_num = m.group(1)
        clean_num = original_num.replace(" ", "")
        for rect in page.search_for(original_num):
            chars_width = rect.width / len(clean_num)
            redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * (len(clean_num) - 4), rect.y1)
            page.add_redact_annot(redact_rect, fill=None)

    # 2. Дата рождения - ищем дату
    date_rects = []
    for m in re.finditer(r"\b(\d{1,2}[./-]\d{1,2}[./-]\d{4})\b", text):
        date_str = m.group(1)
        for rect in page.search_for(date_str):
            page.add_redact_annot(rect, fill=None)
            date_rects.append(rect)
    
    # 3. Удаляем "RUS"
    for rect in page.search_for("RUS"):
        page.add_redact_annot(rect, fill=None)

    # 4. Удаляем одиночные "М" и "Ж" (и англ. F, M) ТОЛЬКО если они на той же линии, что и дата
    for word in ["Ж", "М", "F", "M"]:
        for rect in page.search_for(word):
            # Проверяем, что это одиночная буква (маленькая ширина)
            if rect.width < 20:
                for date_rect in date_rects:
                    # Если буква находится на той же высоте (Y), что и дата (погрешность 15 пикселей)
                    if abs(rect.y0 - date_rect.y0) < 15:
                        page.add_redact_annot(rect, fill=None)
                        break # Нашли совпадение по высоте, дальше не проверяем

    # 5. Боковушка (вертикальный текст) - удаляем полностью
    for block in page.get_text("dict")["blocks"]:
        if "lines" not in block: continue
        for line in block["lines"]:
            if line["dir"] == (0, -1) or line["dir"] == (0, 1):
                for span in line["spans"]:
                    rect = pymupdf.Rect(span["bbox"])
                    page.add_redact_annot(rect, fill=None)

def process_alrosa(page, state):
    text = page.get_text()
    # 1. ВЕРХНИЙ БЛОК (Документ) - ЧЕРНАЯ ПЛАШКА
    for m in re.finditer(r"(?i)(Документ|Паспорт|ПАСПОРТ|ПС)[^\d]{0,20}(\d{10})", text):
        num = m.group(2)
        state['seen_passports'].add(num) 
        for rect in page.search_for(num):
            chars_width = rect.width / 10.0
            redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * 6, rect.y1)
            page.add_redact_annot(redact_rect, fill=(0, 0, 0))

    # 2. НИЖНИЙ БЛОК (Передаточные надписи) - УДАЛЯЕМ
    for m in re.finditer(r"PSPT\s*ПС/(\d{10})/", text):
        passport_num = m.group(1)
        for rect in page.search_for(passport_num):
            if passport_num in state['seen_passports']:
                page.add_redact_annot(rect, fill=None)
            else:
                chars_width = rect.width / 10.0
                redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * 6, rect.y1)
                page.add_redact_annot(redact_rect, fill=(0, 0, 0))

def process_generic(page, state):
    text = page.get_text()
    for m in re.finditer(r"(\+7|8)[\s\-\(]*\d{3}[\s\-\)]*\d{3}[\s\-]*\d{2}[\s\-]*\d{2}", text):
        for rect in page.search_for(m.group()):
            page.add_redact_annot(rect, fill=None)

# --- ЛОГИКА ОБРАБОТКИ ---
def process_files():
    folder = filedialog.askdirectory(title="Выберите папку с PDF файлами")
    if not folder: return
    
    out_folder = os.path.join(folder, "Без ПД")
    if not os.path.exists(out_folder): 
        os.makedirs(out_folder)
    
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
            root.update_idletasks()
            
            try:
                doc = pymupdf.open(in_path)
                state = {'seen_passports': set()}
                
                for page in doc:
                    text = page.get_text().lower()
                    
                    if "s7 airlines" in text or "маршрутная квитанция электронного билета s7" in text:
                        process_s7(page, state)
                    elif "аэрофлот" in text or "aeroflot" in text:
                        process_aeroflot(page, state)
                    elif "пао ржд" in text or "электронный билет. контрольный купон" in text:
                        process_rzd(page, state)
                    elif "альянс авиа" in text or "алроса" in text:
                        process_alrosa(page, state)
                    else:
                        process_generic(page, state)

                    # Применяем удаление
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
        messagebox.showinfo("Успех", f"Обработано файлов: {len(files)}\nРезультаты в папке:\n{out_folder}")

    threading.Thread(target=worker, daemon=True).start()

# --- СОВРЕМЕННЫЙ ИНТЕРФЕЙС ---
def setup_styles():
    style = ttk.Style()
    style.theme_use('clam')
    
    BG_COLOR = "#1e1e2e"
    ACCENT_COLOR = "#89b4fa"
    FG_COLOR = "#cdd6f4"
    BTN_BG = "#313244"
    BTN_HOVER = "#45475a"
    
    root.configure(bg=BG_COLOR)
    
    style.configure("TLabel", background=BG_COLOR, foreground=FG_COLOR, font=("Segoe UI", 10))
    style.configure("Header.TLabel", font=("Segoe UI", 16, "bold"), foreground=ACCENT_COLOR, background=BG_COLOR)
    style.configure("TButton", background=BTN_BG, foreground=FG_COLOR, borderwidth=0, focusthickness=0, focuscolor='none', padding=10, font=("Segoe UI", 11))
    style.map("TButton", background=[('active', BTN_HOVER), ('disabled', '#2a2a3a')], foreground=[('disabled', '#666')])
    style.configure("TProgressbar", troughcolor=BG_COLOR, background=ACCENT_COLOR, thickness=10)

def create_ui():
    global root, btn, progress, log_text

    root = tk.Tk()
    root.title("PII Redactor - Обезличивание билетов")
    root.geometry("550x600")
    setup_styles()

    main_frame = tk.Frame(root, bg="#1e1e2e", padx=30, pady=30)
    main_frame.pack(expand=True, fill="both")

    ttk.Label(main_frame, text="PII Redactor", style="Header.TLabel").pack(pady=(0, 5))
    ttk.Label(main_frame, text="Умное удаление персональных данных", font=("Segoe UI", 9)).pack(pady=(0, 20))

    btn = ttk.Button(main_frame, text="Выбрать папку с PDF", command=process_files)
    btn.pack(fill="x", pady=10)

    progress = ttk.Progressbar(main_frame, orient="horizontal", mode="determinate")
    progress.pack(fill="x", pady=10)

    log_frame = tk.Frame(main_frame, bg="#11111b", padx=2, pady=2)
    log_frame.pack(fill="both", expand=True, pady=(10, 0))
    
    log_text = tk.Text(log_frame, height=12, bg="#11111b", fg="#a6e3a1", font=("Consolas", 10), borderwidth=0, highlightthickness=0)
    log_text.pack(fill="both", expand=True, padx=10, pady=10)

    ttk.Label(main_frame, text="Работает полностью офлайн", font=("Segoe UI", 8), foreground="#6c7086").pack(pady=(10, 0))

    root.mainloop()

if __name__ == "__main__":
    create_ui()
