#!/usr/bin/env python3
"""
pdf2audiobook — Convert PDF books to MP3 audiobooks using Microsoft Edge TTS.

Features:
  • Batched TTS generation (configurable batch size)
  • Streaming progress with percentage display
  • Auto-resume: skips already-generated batch files on restart
  • Retry with configurable timeout
  • Cover art embedding via mutagen
  • Voice listing with optional language filter

Usage:
  pdf2audiobook convert book.pdf -o audiobook.mp3
  pdf2audiobook convert book.pdf --test
  pdf2audiobook cover audiobook.mp3 cover.jpg
  pdf2audiobook voices --language ru
"""

import argparse
import asyncio
import os
import re
import shutil
import sys
import time

# ---------------------------------------------------------------------------
# Constants / defaults
# ---------------------------------------------------------------------------

DEFAULT_BATCH_SIZE = 35_000      # characters per TTS request
DEFAULT_TIMEOUT = 1200           # seconds (20 min) per batch
DEFAULT_RETRIES = 3
DEFAULT_VOICE = "ru-RU-DmitryNeural"

# ---------------------------------------------------------------------------
# Text helpers
# ---------------------------------------------------------------------------

def extract_text_from_pdf(
    pdf_path: str, *, test_mode: bool = False, start_page: int = 1,
) -> str:
    """Read a PDF and return cleaned-up plain text.

    *start_page* is 1-indexed (i.e. the first page of the book is 1).
    """
    from pypdf import PdfReader
    
    # Optional OCR logic
    try:
        import pypdfium2 as pdfium
        import numpy as np
        from rapidocr_onnxruntime import RapidOCR
        has_ocr = True
    except ImportError:
        has_ocr = False

    reader = PdfReader(pdf_path)
    total_pages = len(reader.pages)
    # Convert 1-indexed start_page to 0-indexed
    start_idx = max(0, start_page - 1)
    parts: list[str] = []
    ocr_engine = None

    for i in range(start_idx, total_pages):
        page_text = reader.pages[i].extract_text()
        
        # If traditional extraction gets nothing, fallback to OCR for this page
        if not page_text or not page_text.strip():
            if has_ocr:
                if not ocr_engine:
                    print("   🔍 No text found, running OCR on scanned pages...")
                    ocr_engine = RapidOCR()
                
                print(f"\r   🔍 OCR: processing scanned page {i + 1}/{total_pages}...", end="", flush=True)
                
                try:
                    doc = pdfium.PdfDocument(pdf_path)
                    page = doc[i]
                    # Render page to image suitable for OCR
                    img = page.render(scale=2.0).to_pil()
                    result, _ = ocr_engine(np.array(img))
                    
                    if result:
                        # result is a list of [bbox, text, confidence]
                        page_text = "\n".join([item[1] for item in result])
                except Exception as e:
                    print(f"\n   ⚠️ OCR failed on page {i + 1}: {e}", file=sys.stderr)

        if page_text and page_text.strip():
            # Join lines that were broken mid-sentence by the PDF formatter
            cleaned = re.sub(r'(?<![.!?])\n', ' ', page_text)
            cleaned = re.sub(r' +', ' ', cleaned)
            parts.append(cleaned)
            if test_mode:
                break

    if ocr_engine:
        print()  # Add a newline after the progress indicator finishes

    full_text = "\n".join(parts)
    if not full_text.strip():
        print("Error: no text could be extracted from the PDF.", file=sys.stderr)
        if not has_ocr:
            print("\n💡 Note: This appears to be a scanned PDF.", file=sys.stderr)
            print("To enable automatic OCR, install the required packages:", file=sys.stderr)
            print("  pip install pypdfium2 rapidocr-onnxruntime\n", file=sys.stderr)
        sys.exit(1)

    return full_text


def chunk_text(text: str, max_len: int) -> list[str]:
    """Split *text* into chunks of at most *max_len* characters.

    Tries to split on sentence-ending punctuation, then on whitespace.
    """
    chunks: list[str] = []
    while len(text) > max_len:
        sub = text[:max_len]
        # Look for the last sentence-ending punctuation
        match = re.search(r'[.!?\n]', sub[::-1])
        if match:
            split_idx = max_len - match.start()
        else:
            split_idx = sub.rfind(' ')
            if split_idx == -1:
                split_idx = max_len
        chunks.append(text[:split_idx].strip())
        text = text[split_idx:].strip()
    if text:
        chunks.append(text)
    return chunks

# ---------------------------------------------------------------------------
# TTS generation
# ---------------------------------------------------------------------------

async def _generate_batches(
    text_chunks: list[str],
    voice: str,
    output_dir: str,
    *,
    timeout: int,
    max_retries: int,
) -> list[str]:
    """Generate one MP3 per text chunk and return the list of file paths."""
    import edge_tts

    temp_files: list[str] = []
    total = len(text_chunks)

    for idx, chunk in enumerate(text_chunks):
        temp_path = os.path.join(output_dir, f"temp_batch_{idx + 1}.mp3")
        temp_files.append(temp_path)

        # Skip already-generated files (resume support)
        if os.path.exists(temp_path) and os.path.getsize(temp_path) > 0:
            print(f"[{idx + 1}/{total}] Skipping (already exists): {os.path.basename(temp_path)}")
            continue

        print(
            f"[{idx + 1}/{total}] Generating batch of {len(chunk)} chars... ",
            end="", flush=True,
        )

        retry_count = 0
        success = False

        while retry_count < max_retries and not success:
            try:
                start = time.time()

                async def _save_with_progress() -> None:
                    char_count = 0
                    total_chars = len(chunk)
                    comm = edge_tts.Communicate(chunk, voice)
                    with open(temp_path, "wb") as f:
                        async for msg in comm.stream():
                            if msg["type"] == "audio":
                                f.write(msg["data"])
                            elif msg["type"] == "SentenceBoundary":
                                char_count += len(msg["text"])
                                pct = min(100.0, char_count / total_chars * 100)
                                print(
                                    f"\r[{idx + 1}/{total}] Generating batch of "
                                    f"{total_chars} chars... {pct:.1f}% ",
                                    end="", flush=True,
                                )

                await asyncio.wait_for(_save_with_progress(), timeout=timeout)
                elapsed = time.time() - start
                print(
                    f"\r[{idx + 1}/{total}] Generating batch of {len(chunk)} "
                    f"chars... DONE ({elapsed:.1f}s)    ",
                    flush=True,
                )
                success = True

            except asyncio.TimeoutError:
                retry_count += 1
                print(
                    f"\n[!] Timeout ({timeout}s). "
                    f"Retrying ({retry_count}/{max_retries})... ",
                    end="", flush=True,
                )
            except Exception as exc:
                retry_count += 1
                print(
                    f"\n[!] Error: {exc}. "
                    f"Retrying ({retry_count}/{max_retries})... ",
                    end="", flush=True,
                )
                await asyncio.sleep(5)

        if not success:
            print(
                f"\n[FATAL] Failed to generate batch {idx + 1} "
                f"after {max_retries} retries.",
                file=sys.stderr,
            )
            print(
                "Run the command again to resume — already generated "
                "batches will be skipped.",
                file=sys.stderr,
            )
            sys.exit(1)

    return temp_files


def _concatenate(temp_files: list[str], output_path: str) -> None:
    """Concatenate MP3 chunks into a single output file."""
    print(f"\nConcatenating {len(temp_files)} chunks into '{os.path.basename(output_path)}'...")
    with open(output_path, "wb") as out:
        for path in temp_files:
            with open(path, "rb") as inp:
                shutil.copyfileobj(inp, out)
    print(f"Audiobook saved to: {output_path}")

# ---------------------------------------------------------------------------
# Subcommand: convert
# ---------------------------------------------------------------------------

def cmd_convert(args: argparse.Namespace) -> None:
    """Handle the ``convert`` subcommand."""
    pdf_path: str = args.input
    if not os.path.isfile(pdf_path):
        print(f"Error: file not found '{pdf_path}'", file=sys.stderr)
        sys.exit(1)

    # Determine output path
    if args.output:
        output_path = args.output
    else:
        base = os.path.splitext(os.path.basename(pdf_path))[0]
        suffix = "_test" if args.test else ""
        output_path = os.path.join(os.path.dirname(pdf_path) or ".", f"{base}{suffix}.mp3")

    output_dir = os.path.dirname(output_path) or "."

    start_page = getattr(args, 'start_page', 1) or 1
    mode_label = "TEST (first page)" if args.test else "FULL"
    print(f"Mode:  {mode_label}")
    print(f"PDF:   {pdf_path}")
    print(f"Start: page {start_page}")
    print(f"Out:   {output_path}")
    print(f"Voice: {args.voice}")
    print()

    text = extract_text_from_pdf(pdf_path, test_mode=args.test, start_page=start_page)
    print(f"Total text length: {len(text)} characters")

    chunks = chunk_text(text, args.batch_size)
    print(f"Split into {len(chunks)} batches (max {args.batch_size} chars each)\n")

    temp_files = asyncio.run(
        _generate_batches(
            chunks,
            args.voice,
            output_dir,
            timeout=args.timeout,
            max_retries=args.retries,
        )
    )

    _concatenate(temp_files, output_path)

    if not args.keep_batches:
        print("Cleaning up temporary batch files...")
        for f in temp_files:
            if os.path.exists(f):
                os.remove(f)
    else:
        print("Temporary batch files kept (--keep-batches).")

    if getattr(args, "cover", None) and os.path.isfile(args.cover):
        print()
        cmd_cover(argparse.Namespace(mp3=output_path, image=args.cover))

    print("\n✅ Done!")

# ---------------------------------------------------------------------------
# Subcommand: cover
# ---------------------------------------------------------------------------

def cmd_cover(args: argparse.Namespace) -> None:
    """Handle the ``cover`` subcommand."""
    from mutagen.mp3 import MP3
    from mutagen.id3 import ID3, APIC, error as ID3Error

    mp3_path: str = args.mp3
    img_path: str = args.image

    for label, path in [("MP3", mp3_path), ("Image", img_path)]:
        if not os.path.isfile(path):
            print(f"Error: {label} file not found '{path}'", file=sys.stderr)
            sys.exit(1)

    # Detect MIME type from extension
    ext = os.path.splitext(img_path)[1].lower()
    mime_map = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
    mime = mime_map.get(ext, "image/jpeg")

    print(f"Adding cover '{os.path.basename(img_path)}' to '{os.path.basename(mp3_path)}'...")

    try:
        audio = MP3(mp3_path, ID3=ID3)
    except Exception as exc:
        print(f"Error loading MP3: {exc}", file=sys.stderr)
        sys.exit(1)

    try:
        audio.add_tags()
    except ID3Error:
        pass  # tags already exist

    with open(img_path, "rb") as f:
        img_data = f.read()

    audio.tags.add(
        APIC(encoding=3, mime=mime, type=3, desc="Cover", data=img_data)
    )
    audio.save()
    print("✅ Cover added!")

# ---------------------------------------------------------------------------
# Subcommand: voices
# ---------------------------------------------------------------------------

def cmd_voices(args: argparse.Namespace) -> None:
    """Handle the ``voices`` subcommand."""
    import edge_tts

    voices = asyncio.run(edge_tts.list_voices())

    if args.language:
        lang = args.language.lower()
        voices = [v for v in voices if v["Locale"].lower().startswith(lang)]

    if not voices:
        print("No voices found for the given filter.")
        return

    # Pretty-print
    print(f"{'Short Name':<35} {'Gender':<10} {'Locale':<12}")
    print("-" * 57)
    for v in sorted(voices, key=lambda x: x["ShortName"]):
        print(f"{v['ShortName']:<35} {v['Gender']:<10} {v['Locale']:<12}")

    print(f"\nTotal: {len(voices)} voice(s)")

# ---------------------------------------------------------------------------
# CLI entry point (argparse)
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pdf2audiobook",
        description="Convert PDF books to MP3 audiobooks using Microsoft Edge TTS.",
    )
    sub = parser.add_subparsers(dest="command")

    # --- convert ---
    p_conv = sub.add_parser("convert", help="Convert a PDF to an MP3 audiobook")
    p_conv.add_argument("input", help="Path to the input PDF file")
    p_conv.add_argument("-o", "--output", help="Path to the output MP3 file (default: <input>.mp3)")
    p_conv.add_argument("--voice", default=DEFAULT_VOICE, help=f"TTS voice name (default: {DEFAULT_VOICE})")
    p_conv.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help=f"Max characters per TTS batch (default: {DEFAULT_BATCH_SIZE})")
    p_conv.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help=f"Timeout in seconds per batch (default: {DEFAULT_TIMEOUT})")
    p_conv.add_argument("--retries", type=int, default=DEFAULT_RETRIES, help=f"Max retries per batch (default: {DEFAULT_RETRIES})")
    p_conv.add_argument("--start-page", type=int, default=1, help="Page number to start from, 1-indexed (default: 1)")
    p_conv.add_argument("--cover", help="Path to cover image to embed after concatenation")
    p_conv.add_argument("--test", action="store_true", help="Test mode: convert only the first page")
    p_conv.add_argument("--keep-batches", action="store_true", help="Keep temporary batch MP3 files after concatenation")
    p_conv.set_defaults(func=cmd_convert)

    # --- cover ---
    p_cov = sub.add_parser("cover", help="Add cover art to an MP3 file")
    p_cov.add_argument("mp3", help="Path to the MP3 file")
    p_cov.add_argument("image", help="Path to the cover image (JPG/PNG)")
    p_cov.set_defaults(func=cmd_cover)

    # --- voices ---
    p_voc = sub.add_parser("voices", help="List available TTS voices")
    p_voc.add_argument("--language", "-l", help="Filter by language code (e.g. ru, en, de)")
    p_voc.set_defaults(func=cmd_voices)

    return parser

# ---------------------------------------------------------------------------
# Interactive wizard (questionary)
# ---------------------------------------------------------------------------

def _get_project_dir() -> str:
    """Return the project root directory (where the script lives)."""
    return os.path.dirname(os.path.abspath(__file__))


def _list_files(folder: str, extensions: tuple[str, ...]) -> list[str]:
    """List files with given extensions in a folder."""
    if not os.path.isdir(folder):
        return []
    return sorted(
        f for f in os.listdir(folder)
        if os.path.isfile(os.path.join(folder, f))
        and f.lower().endswith(extensions)
        and not f.startswith(".")
    )


def _paginate_choices(q, title: str, choices: list, page_size: int = 10):
    """Prompt the user with a paginated list of choices."""
    if not choices:
        return None
        
    dict_choices = []
    for c in choices:
        if isinstance(c, str):
            dict_choices.append({"name": c, "value": c})
        else:
            dict_choices.append(c)
            
    total_pages = (len(dict_choices) + page_size - 1) // page_size

    if total_pages <= 1:
        return q.select(title, choices=dict_choices, use_arrow_keys=True, use_indicator=True).ask()

    page = 0
    while True:
        start = page * page_size
        end = start + page_size
        current_choices = dict_choices[start:end]

        display_choices = []
        if page > 0:
            display_choices.append({"name": "⬅  Previous page", "value": "__prev__"})
        
        display_choices.extend(current_choices)
        
        if page < total_pages - 1:
            display_choices.append({"name": "➡  Next page", "value": "__next__"})
            
        display_choices.append({"name": "🚪 Cancel", "value": "__cancel__"})

        page_title = f"{title} (Page {page + 1}/{total_pages})"
        ans = q.select(page_title, choices=display_choices, use_arrow_keys=True, use_indicator=True).ask()

        if ans is None or ans == "__cancel__":
            return None
        elif ans == "__prev__":
            page -= 1
        elif ans == "__next__":
            page += 1
        else:
            return ans


def _cyrillic_confirm(q, message: str, **kwargs):
    """Wrapper around q.confirm to silently accept Cyrillic y/n (н/т)."""
    question = q.confirm(message, **kwargs)
    
    def find_and_add(binds):
        if hasattr(binds, 'bindings') and hasattr(binds, 'add') and callable(binds.add):
            y_handler = next((b.handler for b in binds.bindings if b.keys == ('y',)), None)
            n_handler = next((b.handler for b in binds.bindings if b.keys == ('n',)), None)
            
            if y_handler and n_handler:
                binds.add("н")(y_handler)
                binds.add("Н")(y_handler)
                binds.add("т")(n_handler)
                binds.add("Т")(n_handler)
                return True
                
        if hasattr(binds, 'registries'):
            for r in binds.registries:
                if find_and_add(r): return True
                
        if hasattr(binds, 'get_key_bindings') and callable(binds.get_key_bindings):
            inner = binds.get_key_bindings()
            if inner is not None:
                if find_and_add(inner): return True
                
        return False
        
    if hasattr(question, 'application') and hasattr(question.application, 'key_bindings'):
        find_and_add(question.application.key_bindings)
            
    return question.ask()


def _wizard_convert(q) -> None:
    """Interactive wizard for the 'convert' action."""
    root = _get_project_dir()
    input_dir = os.path.join(root, "pdf")
    output_dir = os.path.join(root, "audiobook")

    # --- Pick PDF ---
    pdf_files = _list_files(input_dir, (".pdf",))
    if not pdf_files:
        print("\n⚠️  No PDF files found in the pdf/ folder.")
        print("   Place your PDF files into the pdf/ folder and try again.\n")
        return

    pdf_name = _paginate_choices(q, "📄 Select a PDF file:", pdf_files)
    if pdf_name is None:
        return
    pdf_path = os.path.join(input_dir, pdf_name)

    # --- Get total pages to show to user ---
    from pypdf import PdfReader
    reader = PdfReader(pdf_path)
    total_pages = len(reader.pages)
    print(f"   ℹ️  This PDF has {total_pages} pages.")

    # --- Start page ---
    start_page_str = q.text(
        f"📑 Start from page (1-{total_pages}):",
        default="1",
        validate=lambda v: (
            v.isdigit() and 1 <= int(v) <= total_pages
        ) or f"Enter a number between 1 and {total_pages}",
    ).ask()
    if start_page_str is None:
        return
    start_page = int(start_page_str)

    # --- Mode ---
    mode = q.select(
        "⚡ Conversion mode:",
        choices=[
            {"name": "📖 Full book", "value": "full"},
            {"name": "🧪 Test (first page only)", "value": "test"},
        ],
        use_arrow_keys=True,
        use_indicator=True,
    ).ask()
    if mode is None:
        return

    # --- Voice: first pick language, then pick voice ---
    import edge_tts
    print("   ⏳ Loading available voices...")
    all_voices = asyncio.run(edge_tts.list_voices())

    # Build a dict of unique languages: {"ru": "Russian", "en": "English", ...}
    lang_map: dict[str, str] = {}
    for v in all_voices:
        code = v["Locale"].split("-")[0].lower()
        # Use the locale as-is for display
        if code not in lang_map:
            lang_map[code] = v["Locale"]

    # Popular languages first, then the rest
    popular = ["ru", "en", "de", "fr", "es", "zh", "ja", "ko", "pt", "it"]
    sorted_langs = [l for l in popular if l in lang_map]
    sorted_langs += sorted(l for l in lang_map if l not in popular)

    lang_choices = [{"name": f"{code.upper()} ({lang_map[code]})", "value": code} for code in sorted_langs]

    lang_code = _paginate_choices(q, "🌐 Voice language:", lang_choices)
    if lang_code is None:
        return

    # Filter voices by selected language
    filtered = [
        v for v in all_voices
        if v["Locale"].lower().startswith(lang_code)
    ]
    voice_choices = [
        {
            "name": f"{v['ShortName']} ({v['Gender']})",
            "value": v["ShortName"],
        }
        for v in sorted(filtered, key=lambda x: x["ShortName"])
    ]

    voice_option = _paginate_choices(q, "🎙 Voice:", voice_choices)
    if voice_option is None:
        return

    # --- Output filename ---
    base = os.path.splitext(pdf_name)[0]
    suffix = "_test" if mode == "test" else ""
    default_output = f"{base}{suffix}.mp3"

    output_name = q.text(
        "💾 Output filename:",
        default=default_output,
    ).ask()
    if output_name is None:
        return
    output_path = os.path.join(output_dir, output_name)

    # --- Keep batches? ---
    keep = _cyrillic_confirm(q, "📦 Keep temporary batch files after concatenation?", default=False)
    if keep is None:
        return

    # --- Pick cover image ---
    covers_dir = os.path.join(root, "covers")
    img_files = _list_files(covers_dir, (".jpg", ".jpeg", ".png"))
    cover_path = None
    selected_cover = "None"
    
    if img_files:
        cover_choices = [{"name": "🚫 No cover", "value": "NO_COVER"}]
        cover_choices.extend([{"name": f"🖼  {f}", "value": f} for f in img_files])
        
        choice = _paginate_choices(q, "🎨 Add a cover image?", cover_choices)
        
        if choice is None:
            return
            
        if choice != "NO_COVER":
            cover_path = os.path.join(covers_dir, choice)
            selected_cover = choice

    # --- Confirm ---
    print()
    print("┌─────────────────────────────────────")
    print(f"│ PDF:    {pdf_name}")
    print(f"│ Start:  page {start_page} of {total_pages}")
    print(f"│ Mode:   {'Test (1 page)' if mode == 'test' else 'Full book'}")
    print(f"│ Voice:  {voice_option}")
    print(f"│ Output: audiobook/{output_name}")
    print(f"│ Cover:  {selected_cover}")
    print(f"│ Batch:  {DEFAULT_BATCH_SIZE} chars")
    print("└─────────────────────────────────────")
    print()

    go = _cyrillic_confirm(q, "🚀 Start conversion?", default=True)
    if not go:
        print("Cancelled.")
        return

    # Build a namespace that looks like argparse output
    args = argparse.Namespace(
        input=pdf_path,
        output=output_path,
        voice=voice_option,
        batch_size=DEFAULT_BATCH_SIZE,
        timeout=DEFAULT_TIMEOUT,
        retries=DEFAULT_RETRIES,
        test=(mode == "test"),
        keep_batches=keep,
        start_page=start_page,
        cover=cover_path,
    )
    print()
    cmd_convert(args)


def _wizard_cover(q) -> None:
    """Interactive wizard for the 'cover' action."""
    root = _get_project_dir()
    output_dir = os.path.join(root, "audiobook")
    covers_dir = os.path.join(root, "covers")

    # --- Pick MP3 ---
    mp3_files = _list_files(output_dir, (".mp3",))
    if not mp3_files:
        print("\n⚠️  No MP3 files found in the audiobook/ folder.")
        print("   First convert a PDF, then try again.\n")
        return

    mp3_name = _paginate_choices(q, "🎵 Select an MP3 file:", mp3_files)
    if mp3_name is None:
        return

    # --- Pick cover image ---
    img_files = _list_files(covers_dir, (".jpg", ".jpeg", ".png"))
    if not img_files:
        print("\n⚠️  No image files found in the covers/ folder.")
        print("   Place JPG/PNG cover images into the covers/ folder and try again.\n")
        return

    img_name = _paginate_choices(q, "🖼  Select a cover image:", img_files)
    if img_name is None:
        return

    args = argparse.Namespace(
        mp3=os.path.join(output_dir, mp3_name),
        image=os.path.join(covers_dir, img_name),
    )
    print()
    cmd_cover(args)


def _wizard_voices(q) -> None:
    """Interactive wizard for the 'voices' action."""
    lang = q.text(
        "🌐 Filter by language code (leave empty for all):",
        default="",
    ).ask()
    if lang is None:
        return
    args = argparse.Namespace(language=lang.strip() or None)
    print()
    cmd_voices(args)


def interactive_wizard() -> None:
    """Launch the interactive TUI wizard."""
    try:
        import questionary
    except ImportError:
        print("Interactive mode requires 'questionary'. Install it:")
        print("  pip install questionary")
        sys.exit(1)

    print()
    print("╔══════════════════════════════════════════╗")
    print("║        📖  pdf2audiobook  v1.0.0         ║")
    print("║  PDF → MP3 audiobook via Edge TTS        ║")
    print("╚══════════════════════════════════════════╝")
    print()

    while True:
        action = questionary.select(
            "What would you like to do?",
            choices=[
                {"name": "📖 Convert PDF to audiobook", "value": "convert"},
                {"name": "🎨 Add cover art to MP3", "value": "cover"},
                {"name": "🎙 List available voices", "value": "voices"},
                questionary.Separator(),
                {"name": "🚪 Exit", "value": "exit"},
            ],
            use_arrow_keys=True,
            use_indicator=True,
        ).ask()

        if action is None or action == "exit":
            print("\nBye! 👋\n")
            break

        print()
        if action == "convert":
            _wizard_convert(questionary)
        elif action == "cover":
            _wizard_cover(questionary)
        elif action == "voices":
            _wizard_voices(questionary)
        print()


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> None:
    # If no arguments provided, launch the interactive wizard
    if len(sys.argv) == 1:
        interactive_wizard()
        return

    parser = build_parser()
    args = parser.parse_args()
    if not args.command:
        interactive_wizard()
        return
    args.func(args)


if __name__ == "__main__":
    main()

