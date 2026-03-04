# 📖 pdf2audiobook

[![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)](LICENSE)
[![Python 3.9+](https://img.shields.io/badge/python-3.9+-blue.svg)](https://www.python.org/downloads/)

**Convert PDF books to MP3 audiobooks** using free Microsoft Edge Text-to-Speech.

No commands to memorize — just run the script and follow the interactive wizard:

```bash
python pdf2audiobook.py
```

<p align="center">
  <img src="covers/screenshot-1.png" alt="Wizard: action menu and file selection" width="600" />
  <br />
  <img src="covers/screenshot-2.png" alt="Wizard: language, voice, and confirmation" width="600" />
</p>

> 🇷🇺 [Документация на русском](README.ru.md)

---

## ✨ Features

- 🧙 **Interactive wizard** — select files with arrow keys, pick voice by language, set start page — all guided step-by-step, no need to remember any commands
- 🎙 **200+ voices** in 60+ languages (powered by [edge-tts](https://github.com/rany2/edge-tts))
- 📑 **Start page** — skip table of contents and other front matter
- 📦 **Batched generation** — handles books of any length by splitting into configurable chunks
- 📊 **Real-time progress** — percentage display per batch via streaming
- 🔄 **Auto-resume** — restart the script at any time; already-generated batches are skipped
- 🔁 **Retry on failure** — configurable timeout and retry count per batch
- 🎨 **Cover art** — embed album cover into the resulting MP3
- 🆓 **100% free** — no API keys, no paid services


---

## 🚀 Installation

```bash
git clone https://github.com/maaduukaar/pdf-to-audiobook.git
cd pdf-to-audiobook

# 1. Create a virtual environment (recommended)
python -m venv venv

# 2. Activate the virtual environment
# On Windows:
venv\Scripts\activate
# On Linux / macOS:
source venv/bin/activate

# 3. Install dependencies
pip install -r requirements.txt
```

---

## 📖 Usage

### Folder structure

```
pdf2audiobook/
├── pdf/          ← put your PDF files here
├── audiobook/    ← generated MP3 audiobooks go here
└── covers/       ← cover images (JPG/PNG)
```

### Interactive mode (recommended)

Just run the script without any arguments:

```bash
python pdf2audiobook.py
```

You'll get a beautiful step-by-step wizard where you can select files with arrow keys, choose voices, and configure options — all without remembering any commands.

### CLI mode

You can also use direct commands:

```bash
# Full book
python pdf2audiobook.py convert pdf/book.pdf -o audiobook/audiobook.mp3

# Test mode (first page only — quick check)
python pdf2audiobook.py convert pdf/book.pdf --test

# Custom voice and batch size
python pdf2audiobook.py convert pdf/book.pdf --voice en-US-AriaNeural --batch-size 20000
```

### Add cover art to MP3

```bash
python pdf2audiobook.py cover audiobook/audiobook.mp3 covers/cover.jpg
```

### List available voices

```bash
# All voices
python pdf2audiobook.py voices

# Filter by language
python pdf2audiobook.py voices --language ru
python pdf2audiobook.py voices --language en
```

---

## ⚙️ Options

### `convert` subcommand

| Option | Default | Description |
|---|---|---|
| `input` | — | Path to the input PDF file |
| `-o`, `--output` | `<input>.mp3` | Path to the output MP3 file |
| `--voice` | `ru-RU-DmitryNeural` | TTS voice name |
| `--batch-size` | `35000` | Max characters per TTS request |
| `--timeout` | `1200` | Timeout per batch in seconds |
| `--retries` | `3` | Max retry attempts per batch |
| `--test` | — | Convert only the first page |
| `--keep-batches` | — | Keep temporary batch files after concatenation |

### `cover` subcommand

| Argument | Description |
|---|---|
| `mp3` | Path to the MP3 file |
| `image` | Path to cover image (JPG/PNG) |

### `voices` subcommand

| Option | Description |
|---|---|
| `-l`, `--language` | Filter by language code (`ru`, `en`, `de`, etc.) |

---

## 🔧 How it works

1. **Extract text** from PDF using [pypdf](https://github.com/py-pdf/pypdf)
2. **Clean up** broken line breaks and extra whitespace
3. **Split** the text into batches (default: 35 000 chars)
4. **Generate** audio for each batch via [edge-tts](https://github.com/rany2/edge-tts) with real-time progress
5. **Concatenate** all batches into a single MP3 file
6. Optionally **embed cover art** using [mutagen](https://github.com/quodlibet/mutagen)

---

## 📋 Requirements

- Python 3.9+
- Internet connection (for Edge TTS)

---

## 📄 License

[MIT](LICENSE)
