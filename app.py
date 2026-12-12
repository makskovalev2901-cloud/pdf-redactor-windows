import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import pymupdf
import re
import os
import threading
import time

# --- ФУНКЦИИ ОБРАБОТКИ (Роутер) ---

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
    for m in re.finditer(r"(?i)ПАСПОРТ\s*РФ[\s:]*(\d{4}\s?\d{6})", text):
        original_num = m.group(1)
        clean_num = original_num.replace(" ", "")
        for rect in page.search_for(original_num):
            chars_width = rect.width / len(clean_num)
            redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * (len(clean_num) - 4), rect.y1)
            page.add_redact_annot(redact_rect, fill=None)

    for m in re.finditer(r"\b(\d{1,2}[./-]\d{1,2}[./-]\d{4})\b", text):
        date_str = m.group(1)
        for rect in page.search_for(date_str):
            page.add_redact_annot(rect, fill=None)
            
    for word in ["RUS", "Ж", "М", "F", "M"]:
        for rect in page.search_for(word):
            if len(word) == 1:
                if rect.width < 20:
                    page.add_redact_annot(rect, fill=None)
            else:
                page.add_redact_annot(rect, fill=None)

    for block in page.get_text("dict")["blocks"]:
        if "lines" not in block: continue
        for line in block["lines"]:
            if line["dir"] == (0, -1) or line["dir"] == (0, 1):
                for span in line["spans"]:
                    rect = pymupdf.Rect(span["bbox"])
                    page.add_redact_annot(rect, fill=None)

def process_alrosa(page, state):
    text = page.get_text()
    for m in re.finditer(r"(?i)(Документ|Паспорт|ПАСПОРТ|ПС)[^\d]{0,20}(\d{10})", text):
        num = m.group(2)
        state['seen_passports'].add(num) 
        for rect in page.search_for(num):
            chars_width = rect.width / 10.0
            redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * 6, rect.y1)
            page.add_redact_annot(redact_rect, fill=(0, 0, 0))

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

# --- ИЗВЛЕЧЕНИЕ ФИО ДЛЯ СОРТИРОВКИ ---
def extract_passenger_name(page):
    """Ищет ФИО пассажира по самым крупным шрифтам на странице"""
    raw_dict = page.get_text("dict")
    max_size = 0
    candidate_text = ""

    for block in raw_dict.get("blocks", []):
        if "lines" not in block: continue
        for line in block["lines"]:
            for span in line["spans"]:
                text = span["text"].strip()
                # Пропускаем служебные слова
                if text.lower() in ["маршрутная квитанция", "электронный билет", "аэрофлот", "s7", "ржд", "пассажир", "пассажиры"]:
                    continue
                
                # Если шрифт крупный и это похоже на имя (содержит буквы)
                if span["size"] > max_size and re.search(r"[А-Яа-яЁёA-Za-z]", text):
                    max_size = span["size"]
                    candidate_text = text

    # Очищаем от лишних пробелов и символов
    if candidate_text:
        # Оставляем только буквы и пробелы
        clean_name = re.sub(r"[^А-Яа-яЁёA-Za-z\s]", "", candidate_text).strip()
        # Убираем лишние пробелы
        clean_name = re.sub(r"\s+", " ", clean_name)
        return clean_name
    return "Unknown"

def process_files():
    folder = filedialog.askdirectory(title="Выберите папку с PDF файлами")
    if not folder: return
    
    out_folder = os.path.join(folder, "Без ПД")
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
            log_text.insert(tk.END, f"Обработка: {filename}...\n")
            log_text.see(tk.END)
            root.update_idletasks() # Обновляем UI
            
            try:
                doc = pymupdf.open(in_path)
                state = {'seen_passports': set()}
                
                # Определяем ФИО (берем с первой страницы)
                name = "Неизвестный"
                if doc.page_count > 0:
                    name = extract_passenger_name(doc[0])
                    if not name or len(name) < 3:
                        name = "Неизвестный"
                
                # Создаем папку для этого ФИО
                safe_name = re.sub(r'[<>:"/\\|?*]', '_', name).strip()
                passenger_folder = os.path.join(out_folder, safe_name)
                if not os.path.exists(passenger_folder):
                    os.makedirs(passenger_folder)
                
                out_path = os.path.join(passenger_folder, filename)
                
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

                    page.apply_redactions(images=1)

                doc.save(out_path, garbage=4, deflate=True)
                doc.close()
                log_text.insert(tk.END, f"✅ {filename} -> {safe_name}\n")
            except Exception as e:
                log_text.insert(tk.END, f"❌ Ошибка {filename}: {str(e)}\n")
            
            progress['value'] = idx + 1
            root.update_idletasks()
            time.sleep(0.05) # Небольшая пауза для плавности
            
        btn.config(state=tk.NORMAL)
        messagebox.showinfo("Успех", f"Обработано файлов: {len(files)}\nРезультаты в папке:\n{out_folder}")

    threading.Thread(target=worker, daemon=True).start()

# --- СОВРЕМЕННЫЙ ИНТЕРФЕЙС ---
def setup_styles():
    style = ttk.Style()
    style.theme_use('clam') # Базовая тема для кастомизации
    
    # Цвета
    BG_COLOR = "#1e1e2e"      # Темный фон
    ACCENT_COLOR = "#89b4fa"  # Голубой акцент
    FG_COLOR = "#cdd6f4"      # Светлый текст
    BTN_BG = "#313244"        # Фон кнопок
    BTN_HOVER = "#45475a"     # Фон кнопок при наведении
    
    root.configure(bg=BG_COLOR)
    
    # Стили для Label
    style.configure("TLabel", background=BG_COLOR, foreground=FG_COLOR, font=("Segoe UI", 10))
    style.configure("Header.TLabel", font=("Segoe UI", 16, "bold"), foreground=ACCENT_COLOR, background=BG_COLOR)
    
    # Стили для Button
    style.configure("TButton", 
                    background=BTN_BG, 
                    foreground=FG_COLOR, 
                    borderwidth=0, 
                    focusthickness=0, 
                    focuscolor='none',
                    padding=10,
                    font=("Segoe UI", 11))
    style.map("TButton", 
              background=[('active', BTN_HOVER), ('disabled', '#2a2a3a')],
              foreground=[('disabled', '#666')])
    
    # Стили для Progressbar
    style.configure("TProgressbar", 
                    troughcolor=BG_COLOR, 
                    background=ACCENT_COLOR, 
                    thickness=10)

def create_ui():
    global root, btn, progress, log_text

    root = tk.Tk()
    root.title("PII Redactor - Обезличивание билетов")
    root.geometry("550x600")
    setup_styles()

    # Контейнер
    main_frame = tk.Frame(root, bg="#1e1e2e", padx=30, pady=30)
    main_frame.pack(expand=True, fill="both")

    # Заголовок
    ttk.Label(main_frame, text="PII Redactor", style="Header.TLabel").pack(pady=(0, 5))
    ttk.Label(main_frame, text="Умное удаление персональных данных из PDF", font=("Segoe UI", 9)).pack(pady=(0, 20))

    # Кнопка
    btn = ttk.Button(main_frame, text="Выбрать папку с PDF", command=process_files)
    btn.pack(fill="x", pady=10)

    # Прогресс-бар
    progress = ttk.Progressbar(main_frame, orient="horizontal", mode="determinate")
    progress.pack(fill="x", pady=10)

    # Лог (Текстовое поле в стиле консоли)
    log_frame = tk.Frame(main_frame, bg="#11111b", padx=2, pady=2)
    log_frame.pack(fill="both", expand=True, pady=(10, 0))
    
    log_text = tk.Text(log_frame, 
                       height=12, 
                       bg="#11111b", 
                       fg="#a6e3a1", # Зеленоватый текст
                       font=("Consolas", 10), 
                       borderwidth=0, 
                       highlightthickness=0)
    log_text.pack(fill="both", expand=True, padx=10, pady=10)

    # Подвал
    ttk.Label(main_frame, text="Работает полностью офлайн", font=("Segoe UI", 8), foreground="#6c7086").pack(pady=(10, 0))

    root.mainloop()

if __name__ == "__main__":
    create_ui()
