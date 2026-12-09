def process_aeroflot(page, state):
    text = page.get_text()
    
    # 1. Паспорт (Документ: 6910437299) - ищем в основном блоке, оставляем 4 цифры
    for m in re.finditer(r"(?i)(Документ|Паспорт|ПАСПОРТ|ПС)[^\d]{0,20}(\d{10})", text):
        num = m.group(2)
        state['seen_passports'].add(num)
        for rect in page.search_for(num):
            chars_width = rect.width / 10.0
            redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * 6, rect.y1)
            page.add_redact_annot(redact_rect, fill=None)

    # 2. Дубли внизу (P/2712/... или просто 2712) - стираем ПОЛНОСТЬЮ
    # Ищем любые 4 цифры в контексте P/... или похожем
    for m in re.finditer(r"P/(\d{4})/\d+", text):
        dob_str = m.group(1)
        for rect in page.search_for(dob_str):
            page.add_redact_annot(rect, fill=None) # Стираем полностью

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

def process_alrosa(page, state):
    text = page.get_text()
    
    # 1. Сначала ищем паспорт в основном блоке "Документ" (оставляем ровно 4 цифры)
    for m in re.finditer(r"(?i)(Документ|Паспорт|ПАСПОРТ|ПС)[^\d]{0,20}(\d{10})", text):
        num = m.group(2)
        state['seen_passports'].add(num) 
        for rect in page.search_for(num):
            # Вычисляем ширину 10 символов и берем ширину 6 символов для затирания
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
                # Если не видели выше (например, это обрезанный файл), оставляем 4
                chars_width = rect.width / 10.0
                redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * 6, rect.y1)
                page.add_redact_annot(redact_rect, fill=None)

def process_rzd(page, state):
    text = page.get_text()
    
    # 1. Паспорт (ПАСПОРТ РФ 6224 6219) - оставляем РОВНО 4 последние цифры
    # Ищем весь блок (4 пробел 6)
    for m in re.finditer(r"(?i)ПАСПОРТ\s*РФ[\s:]*(\d{4}\s?\d{6})", text):
        original_num = m.group(1)
        # Убираем пробелы для точного поиска координат
        clean_num = original_num.replace(" ", "")
        
        for rect in page.search_for(original_num):
            # Стираем всё, кроме последних 4 цифр.
            # Вычисляем ширину одного символа
            chars_width = rect.width / len(clean_num)
            # Затираем от начала до (всего - 4 цифры)
            redact_rect = pymupdf.Rect(rect.x0, rect.y0, rect.x0 + chars_width * (len(clean_num) - 4), rect.y1)
            page.add_redact_annot(redact_rect, fill=None)

    # 2. Дата рождения + RUS Ж (удаляем всю строку с датой и буквами)
    # Регулярка ловит: 24.05.1977 RUS Ж
    for m in re.finditer(r"\b(\d{1,2}[./-]\d{1,2}[./-]\d{4}).{0,10}RUS.{0,5}", text):
        date_str = m.group(1)
        # Стираем саму дату
        for rect in page.search_for(date_str):
            page.add_redact_annot(rect, fill=None)
        # Стираем RUS (если он отдельно)
        for rect in page.search_for("RUS"):
            page.add_redact_annot(rect, fill=None)
        # Если есть буква "Ж" рядом
        for rect in page.search_for("Ж"):
            page.add_redact_annot(rect, fill=None)
            
    # 3. Боковушка (полностью удаляем вертикальный текст)
    for block in page.get_text("dict")["blocks"]:
        if "lines" not in block: continue
        for line in block["lines"]:
            if line["dir"] == (0, -1) or line["dir"] == (0, 1):
                for span in line["spans"]:
                    rect = pymupdf.Rect(span["bbox"])
                    page.add_redact_annot(rect, fill=None)
