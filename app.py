import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import pymupdf
import re
import os
import threading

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
                    # Получаем все символы (chars) с их точными координатами
                    raw_dict = page.get_text("rawdict")
                    
                    for block in raw_dict["blocks"]:
                        if "lines" not in block: continue
                        for line in block["lines"]:
                            for span in line["spans"]:
                                # Собираем текст всей строки
                                text = "".join([char["c"] for char in span["chars"]])
                                
                                # 1. Ищем ПАСПОРТ (10 цифр подряд)
                                # Проверяем, что это именно паспорт (обычно стоит в колонке Документ)
                                # Паттерн: 10 цифр
                                if re.fullmatch(r"\d{10}", text.strip()):
                                    # Это 10 цифр. Стираем первые 6.
                                    chars = span["chars"]
                                    if len(chars) >= 6:
                                        # Берем координаты первых 6 символов
                                        start_char = chars[0]
                                        end_char = chars[5]
                                        
                                        # Рисуем область для затирания (первые 6 символов)
                                        rect = pymupdf.Rect(start_char["bbox"][0], start_char["bbox"][1], end_char["bbox"][2], end_char["bbox"][3])
                                        page.add_redact_annot(rect, fill=None) # Стираем без плашки
                                
                                # 2. Ищем ЧЛП (9 цифр подряд)
                                elif re.fullmatch(r"\d{9}", text.strip()):
                                    # Это 9 цифр. Стираем первые 5.
                                    chars = span["chars"]
                                    if len(chars) >= 5:
                                        start_char = chars[0]
                                        end_char = chars[4]
                                        
                                        rect = pymupdf.Rect(start_char["bbox"][0], start_char["bbox"][1], end_char["bbox"][2], end_char["bbox"][3])
                                        page.add_redact_annot(rect, fill=None)

                    # 🔥 ПРИМЕНЯЕМ УДАЛЕНИЕ
                    # Важно: apply_redactions с параметром images=0 удаляет только текст, не трогая картинки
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
root.title("PII Redactor")
root.geometry("500x400")
tk.Label(root, text="Точное удаление символов", font=("Arial", 14, "bold")).pack(pady=10)
btn = tk.Button(root, text="Выбрать папку и обработать", font=("Arial", 12), bg="#4CAF50", fg="white", command=process_files)
btn.pack(pady=15, ipadx=10, ipady=5)
progress = ttk.Progressbar(root, orient="horizontal", length=400, mode="determinate")
progress.pack(pady=10)
log_text = tk.Text(root, height=10, width=60)
log_text.pack(pady=10)
root.mainloop()
