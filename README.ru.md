# 📖 pdf2audiobook

[![Лицензия: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)

**Конвертируйте PDF-книги в MP3-аудиокниги** с помощью бесплатного Text-to-Speech от Microsoft Edge.

> 🇬🇧 [English documentation](README.md)

---

## ✨ Возможности

- 🎙 **200+ голосов** на 60+ языках (на базе [edge-tts](https://github.com/rany2/edge-tts))
- 📦 **Генерация батчами** — обработка книг любой длины, разбивая текст на настраиваемые блоки
- 📊 **Прогресс в реальном времени** — отображение процентов для каждого батча через стриминг
- 🔄 **Автовозобновление** — перезапустите скрипт в любой момент, уже готовые батчи будут пропущены
- 🔁 **Повтор при ошибке** — настраиваемый таймаут и количество попыток для каждого батча
- 🎨 **Обложка** — встраивание обложки альбома в готовый MP3-файл
- 🧙 **Интерактивный режим** — просто запустите `python pdf2audiobook.py` без аргументов для пошагового мастера настройки
- 🆓 **Полностью бесплатно** — без API-ключей, без платных сервисов

---

## 🚀 Установка

```bash
git clone https://github.com/maaduukaar/pdf2audiobook.git
cd pdf2audiobook
pip install -r requirements.txt
```

Или установите как пакет:

```bash
pip install .
```

---

## 📖 Использование

### Структура папок

```
pdf2audiobook/
├── input/      ← кладите сюда PDF-файлы
├── output/     ← сюда сохраняются готовые MP3-аудиокниги
└── covers/     ← обложки (JPG/PNG)
```

### Интерактивный режим (рекомендуется)

Просто запустите скрипт без аргументов:

```bash
python pdf2audiobook.py
```

Вы получите красивый пошаговый мастер, где можно выбирать файлы стрелками на клавиатуре, выбрать голос и настроить параметры — всё без запоминания команд.

### Режим CLI

Также можно использовать прямые команды:

```bash
# Вся книга
python pdf2audiobook.py convert input/book.pdf -o output/audiobook.mp3

# Тестовый режим (только первая страница — быстрая проверка)
python pdf2audiobook.py convert input/book.pdf --test

# С другим голосом и размером батча
python pdf2audiobook.py convert input/book.pdf --voice en-US-AriaNeural --batch-size 20000
```

### Добавить обложку к MP3

```bash
python pdf2audiobook.py cover output/audiobook.mp3 covers/cover.jpg
```

### Список доступных голосов

```bash
# Все голоса
python pdf2audiobook.py voices

# Фильтр по языку
python pdf2audiobook.py voices --language ru
python pdf2audiobook.py voices --language en
```

---

## ⚙️ Параметры

### Подкоманда `convert`

| Параметр | По умолчанию | Описание |
|---|---|---|
| `input` | — | Путь к входному PDF-файлу |
| `-o`, `--output` | `<input>.mp3` | Путь к выходному MP3-файлу |
| `--voice` | `ru-RU-DmitryNeural` | Имя голоса TTS |
| `--batch-size` | `35000` | Макс. символов за один запрос к TTS |
| `--timeout` | `1200` | Таймаут на батч в секундах |
| `--retries` | `3` | Макс. количество повторных попыток |
| `--test` | — | Конвертировать только первую страницу |
| `--keep-batches` | — | Оставить временные файлы батчей после склейки |

### Подкоманда `cover`

| Аргумент | Описание |
|---|---|
| `mp3` | Путь к MP3-файлу |
| `image` | Путь к обложке (JPG/PNG) |

### Подкоманда `voices`

| Параметр | Описание |
|---|---|
| `-l`, `--language` | Фильтр по коду языка (`ru`, `en`, `de` и т.д.) |

---

## 🔧 Как это работает

1. **Извлечение текста** из PDF с помощью [pypdf](https://github.com/py-pdf/pypdf)
2. **Очистка** от битых переносов строк и лишних пробелов
3. **Разбиение** текста на батчи (по умолчанию: 35 000 символов)
4. **Генерация** аудио для каждого батча через [edge-tts](https://github.com/rany2/edge-tts) с прогрессом в реальном времени
5. **Склейка** всех батчей в один MP3-файл
6. По желанию — **встраивание обложки** с помощью [mutagen](https://github.com/quodlibet/mutagen)

---

## 📋 Требования

- Python 3.9+
- Подключение к интернету (для Edge TTS)

---

## 📄 Лицензия

[MIT](LICENSE)
