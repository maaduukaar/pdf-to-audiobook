from pypdf import PdfReader
import re

pdf_path = 'kak_vyrastit_rebeka_zdorovym_vopreki_vracham.pdf'
reader = PdfReader(pdf_path)

full_text = ""
for i in range(min(11, len(reader.pages))): 
    page_text = reader.pages[i].extract_text()
    if page_text and page_text.strip():
        cleaned_text = re.sub(r'(?<![.!?])\n', ' ', page_text)
        cleaned_text = re.sub(r' +', ' ', cleaned_text)
        full_text += cleaned_text + "\n"

print(f"Characters in first 11 pages: {len(full_text)}")
