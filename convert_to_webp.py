import os
from PIL import Image

# Путь к директории с изображениями
MEDIA_DIR = 'media/lot_images'

# Поддерживаемые расширения
SUPPORTED_EXTS = ('.jpg', '.jpeg', '.png')

# Проходим по всем файлам в директории
for root, dirs, files in os.walk(MEDIA_DIR):
    for file in files:
        if file.lower().endswith(SUPPORTED_EXTS):
            full_path = os.path.join(root, file)
            base, _ = os.path.splitext(full_path)
            webp_path = f"{base}.webp"

            try:
                with Image.open(full_path) as img:
                    img = img.convert('RGB')  # WebP не поддерживает прозрачность
                    img.save(webp_path, 'webp', quality=80, optimize=True)
                    print(f"✅ Сжато: {file} → {os.path.basename(webp_path)}")

                # Удаляем оригинал (необязательно)
                os.remove(full_path)
                print(f"❌ Удалено: {file}")
            except Exception as e:
                print(f"⚠️ Ошибка с {file}: {e}")
