import os
import sys
from mutagen.mp3 import MP3
from mutagen.id3 import ID3, APIC, error

def add_cover(mp3_path, img_path):
    print(f"Adding cover '{os.path.basename(img_path)}' to '{os.path.basename(mp3_path)}'...")
    try:
        audio = MP3(mp3_path, ID3=ID3)
    except Exception as e:
        print(f"Error loading {mp3_path}: {e}")
        return

    # Add ID3 tag if it doesn't exist
    try:
        audio.add_tags()
    except error:
        pass

    try:
        with open(img_path, 'rb') as img:
            img_data = img.read()
            
        audio.tags.add(
            APIC(
                encoding=3,  # 3 is for utf-8
                mime='image/jpeg',  # image/jpeg
                type=3,  # 3 is for the cover front image
                desc=u'Cover',
                data=img_data
            )
        )
        audio.save()
        print("Success! Cover added ✨")
    except Exception as e:
        print(f"Failed to add cover: {e}")

if __name__ == "__main__":
    # Если запуск без аргументов, используем текущие файлы
    if len(sys.argv) < 3:
        mp3_name = "Как вырастить ребёнка здоровым вопреки врачам.mp3"
        jpg_name = "lable.jpg"
    else:
        mp3_name = sys.argv[1]
        jpg_name = sys.argv[2]
        
    current_dir = os.path.dirname(os.path.abspath(__file__))
    mp3_path = os.path.join(current_dir, mp3_name)
    jpg_path = os.path.join(current_dir, jpg_name)
        
    if not os.path.exists(mp3_path):
        print(f"Error: audio file not found '{mp3_name}'")
        sys.exit(1)
        
    if not os.path.exists(jpg_path):
        print(f"Error: image file not found '{jpg_name}'")
        sys.exit(1)
        
    add_cover(mp3_path, jpg_path)
