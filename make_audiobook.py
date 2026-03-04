import asyncio
import edge_tts
from pypdf import PdfReader
import re
import sys
import os
import shutil

# Максимальный размер батча в символах (по умолчанию 35 000)
BATCH_SIZE = 35000 

def chunk_text(text, max_len):
    """
    Разбивает текст на части (батчи), не превышающие max_len символов.
    Старается разделить по концам предложений (.!?) или хотя бы пробелу.
    """
    chunks = []
    while len(text) > max_len:
        # Смотрим кусок с конца (до max_len), чтобы найти ближайший конец предложения
        sub_text = text[:max_len]
        
        # Ищем последнюю точку, знак вопроса, восклицательный или перенос строки
        match = re.search(r'[.!?\n]', sub_text[::-1])
        if match:
            # Возвращаем индекс в прямом порядке
            split_idx = max_len - match.start()
        else:
            # Если знаков препинания не нашлось, ищем хотя бы последний пробел
            split_idx = sub_text.rfind(' ')
            if split_idx == -1:
                split_idx = max_len # Режем как есть, если даже пробелов нет
                
        chunks.append(text[:split_idx].strip())
        text = text[split_idx:].strip()
        
    if text:
        chunks.append(text)
        
    return chunks

async def generate_audio(test_mode=True):
    current_dir = os.path.dirname(os.path.abspath(__file__))
    pdf_path = os.path.join(current_dir, 'kak_vyrastit_rebeka_zdorovym_vopreki_vracham.pdf')
    
    if test_mode:
        print("Running in TEST MODE (first page with text)...")
        output_file = os.path.join(current_dir, "audiobook_test.mp3")
    else:
        print("Running in FULL MODE (All pages)...")
        output_file = os.path.join(current_dir, "audiobook_full.mp3")
        
    if not os.path.exists(pdf_path):
        print(f"Error: PDF not found at {pdf_path}")
        sys.exit(1)
        
    reader = PdfReader(pdf_path)
    total_pages = len(reader.pages)
    
    full_text = ""
    # Для теста тоже можно задать батчи, но сам текст будет коротким.
    # В тестовом режиме берем одну страницу для скорости.
    pages_processed = 0
    
    for i in range(total_pages): 
        page_text = reader.pages[i].extract_text()
        if page_text and page_text.strip():
            # Очистка текста: убираем лишние переносы, чтобы не разрывать предложения
            cleaned_text = re.sub(r'(?<![.!?])\n', ' ', page_text)
            cleaned_text = re.sub(r' +', ' ', cleaned_text)
            full_text += cleaned_text + "\n"
            pages_processed += 1
            
            if test_mode and pages_processed >= 1:
                break
            
    if not full_text.strip():
        print("Error: No text extracted.")
        sys.exit(1)

    print(f"Total text length: {len(full_text)} chars")
    
    text_chunks = chunk_text(full_text, BATCH_SIZE)
    print(f"Split text into {len(text_chunks)} batches (max {BATCH_SIZE} chars each).")
    
    VOICE = "ru-RU-DmitryNeural"
    temp_files = []
    
    # Генерируем аудио по батчам файлов
    import time
    
    for idx, chunk in enumerate(text_chunks):
        temp_filename = os.path.join(current_dir, f"temp_batch_{idx+1}.mp3")
        temp_files.append(temp_filename)
        
        # Пропускаем, если файл уже был успешно сгенерирован (полезно при перезапуске)
        if os.path.exists(temp_filename) and os.path.getsize(temp_filename) > 0:
            print(f"[{idx+1}/{len(text_chunks)}] Skipping: {temp_filename} already exists.")
            continue
            
        print(f"[{idx+1}/{len(text_chunks)}] Generating batch of {len(chunk)} chars... ", end="", flush=True)
        
        max_retries = 3
        retry_count = 0
        success = False
        
        while retry_count < max_retries and not success:
            try:
                start_time = time.time()
                
                async def save_with_progress():
                    char_count = 0
                    total_chars = len(chunk)
                    communicate = edge_tts.Communicate(chunk, VOICE)
                    # Открываем файл для записи бинарных аудио-данных
                    with open(temp_filename, "wb") as f:
                        async for msg in communicate.stream():
                            if msg["type"] == "audio":
                                f.write(msg["data"])
                            elif msg["type"] == "SentenceBoundary":
                                # Приблизительно оцениваем прогресс по количеству озвученных букв в предложении
                                char_count += len(msg["text"])
                                percent = min(100.0, (char_count / total_chars) * 100)
                                print(f"\r[{idx+1}/{len(text_chunks)}] Generating batch of {total_chars} chars... {percent:.1f}% ", end="", flush=True)

                # Таймаут на весь процесс генерации одного батча (на всякий случай увеличим до 20 минут)
                await asyncio.wait_for(save_with_progress(), timeout=1200.0)
                
                elapsed = time.time() - start_time
                print(f"\r[{idx+1}/{len(text_chunks)}] Generating batch of {len(chunk)} chars... DONE (in {elapsed:.1f}s)    ", flush=True)
                success = True
                
            except asyncio.TimeoutError:
                retry_count += 1
                print(f"\n[!] Timeout error (600s). Retrying ({retry_count}/{max_retries})... ", end="", flush=True)
            except Exception as e:
                retry_count += 1
                print(f"\n[!] Error: {e}. Retrying ({retry_count}/{max_retries})... ", end="", flush=True)
                # Небольшая пауза перед повтором
                await asyncio.sleep(5)
                
        if not success:
            print(f"\n[FATAL] Failed to generate batch {idx+1} after {max_retries} retries.")
            print("To resume later, simply run the script again. It will skip already generated batches.")
            sys.exit(1)
        
    # Склеиваем все батчи в один файл
    print(f"\nConcatenating {len(temp_files)} audio chunks into '{os.path.basename(output_file)}'...")
    with open(output_file, 'wb') as outfile:
        for tmp_f in temp_files:
            with open(tmp_f, 'rb') as infile:
                shutil.copyfileobj(infile, outfile)
            # Временные файлы НЕ удаляем на всякий случай, чтобы если склейка прервется, их можно было использовать.
            # os.remove(tmp_f)
            
    print(f"Audiobook generation complete! Saved to: {output_file}")


if __name__ == "__main__":
    # Test mode flag is passed as command line argument
    test_mode = True
    if len(sys.argv) > 1 and sys.argv[1] == "--full":
        test_mode = False
        
    asyncio.run(generate_audio(test_mode=test_mode))
