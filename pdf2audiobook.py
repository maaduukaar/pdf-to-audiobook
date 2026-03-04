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

def extract_text_from_pdf(pdf_path: str, *, test_mode: bool = False) -> str:
    """Read a PDF and return cleaned-up plain text."""
    from pypdf import PdfReader

    reader = PdfReader(pdf_path)
    total_pages = len(reader.pages)
    parts: list[str] = []

    for i in range(total_pages):
        page_text = reader.pages[i].extract_text()
        if page_text and page_text.strip():
            # Join lines that were broken mid-sentence by the PDF formatter
            cleaned = re.sub(r'(?<![.!?])\n', ' ', page_text)
            cleaned = re.sub(r' +', ' ', cleaned)
            parts.append(cleaned)
            if test_mode:
                break

    full_text = "\n".join(parts)
    if not full_text.strip():
        print("Error: no text could be extracted from the PDF.", file=sys.stderr)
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

    mode_label = "TEST (first page)" if args.test else "FULL"
    print(f"Mode: {mode_label}")
    print(f"PDF:  {pdf_path}")
    print(f"Out:  {output_path}")
    print(f"Voice: {args.voice}")
    print()

    text = extract_text_from_pdf(pdf_path, test_mode=args.test)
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
# CLI entry point
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="pdf2audiobook",
        description="Convert PDF books to MP3 audiobooks using Microsoft Edge TTS.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    # --- convert ---
    p_conv = sub.add_parser("convert", help="Convert a PDF to an MP3 audiobook")
    p_conv.add_argument("input", help="Path to the input PDF file")
    p_conv.add_argument("-o", "--output", help="Path to the output MP3 file (default: <input>.mp3)")
    p_conv.add_argument("--voice", default=DEFAULT_VOICE, help=f"TTS voice name (default: {DEFAULT_VOICE})")
    p_conv.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help=f"Max characters per TTS batch (default: {DEFAULT_BATCH_SIZE})")
    p_conv.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT, help=f"Timeout in seconds per batch (default: {DEFAULT_TIMEOUT})")
    p_conv.add_argument("--retries", type=int, default=DEFAULT_RETRIES, help=f"Max retries per batch (default: {DEFAULT_RETRIES})")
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


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
