#!/usr/bin/env python3
"""Console companion for the Solo Crypto Lab web demo."""

from __future__ import annotations

import argparse
import base64
import struct
import sys
import time
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from security.complete.crypto_core import (
    benchmark_aes_gcm,
    decrypt_bytes,
    encrypt_bytes,
    export_public_key,
    generate_signing_key,
    measure_cipher_metrics,
    sha256_digest,
    sign_bytes,
    verify_signature,
)

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def _png_chunk(tag: bytes, data: bytes) -> bytes:
    body = tag + data
    return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body) & 0xFFFFFFFF)


def create_sample_chessboard_png() -> bytes:
    """Build a tiny original chessboard image using only the Python standard library."""
    width = height = 128
    rows = bytearray()
    for y in range(height):
        rows.append(0)
        for x in range(width):
            light_square = ((x // 16) + (y // 16)) % 2 == 0
            rgb = (232, 224, 201) if light_square else (83, 106, 77)
            rows.extend(rgb)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(bytes(rows)))
        + _png_chunk(b"IEND", b"")
    )


def noise_png(ciphertext: bytes, width: int = 128, height: int = 128) -> bytes:
    pixels = bytearray()
    for y in range(height):
        pixels.append(0)
        for x in range(width):
            offset = (y * width + x) % len(ciphertext)
            pixels.extend(
                (
                    ciphertext[offset],
                    ciphertext[(offset + 7) % len(ciphertext)],
                    ciphertext[(offset + 19) % len(ciphertext)],
                )
            )
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _png_chunk(b"IHDR", header)
        + _png_chunk(b"IDAT", zlib.compress(bytes(pixels)))
        + _png_chunk(b"IEND", b"")
    )


def _image_demo(image_path: Path | None, output_dir: Path, passphrase: str) -> None:
    if image_path:
        image_bytes = image_path.read_bytes()
        filename = image_path.name
    else:
        image_bytes = create_sample_chessboard_png()
        filename = "sample_chessboard.png"

    encrypted = encrypt_bytes(image_bytes, passphrase, associated_data=b"chess-image-demo")
    decrypted = decrypt_bytes(
        encrypted.ciphertext,
        passphrase,
        encrypted.salt,
        encrypted.nonce,
        associated_data=b"chess-image-demo",
    )
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "ciphertext_noise.png").write_bytes(noise_png(encrypted.ciphertext))
    (output_dir / "decrypted_image.png").write_bytes(decrypted)
    print(f"  Image: {filename} ({len(image_bytes)} plaintext bytes)")
    print(f"  Encrypted ciphertext: {len(encrypted.ciphertext)} bytes")
    print(f"  Ciphertext sample (Base64): {base64.b64encode(encrypted.ciphertext[:48]).decode()}…")
    print(f"  AES-GCM round-trip: {'PASS' if decrypted == image_bytes else 'FAIL'}")
    print(f"  Noise preview: {output_dir / 'ciphertext_noise.png'}")
    print(f"  Decrypted image: {output_dir / 'decrypted_image.png'}")


def run_demo(image_path: Path | None, output_dir: Path, passphrase: str) -> int:
    print("=" * 72)
    print("CAISSAMINDS SOLO CRYPTO LAB — CHESS DATA")
    print("=" * 72)
    print("\n[1] TEXT CONFIDENTIALITY — AES-256-GCM")
    plaintext = "1. e4 e5 2. Nf3 Nc6"
    start = time.perf_counter_ns()
    encrypted = encrypt_bytes(plaintext.encode(), passphrase, associated_data=b"chess-text-demo")
    encrypt_ms = (time.perf_counter_ns() - start) / 1_000_000
    print(f"  Plaintext : {plaintext}")
    print(f"  Ciphertext: {base64.b64encode(encrypted.ciphertext).decode()}")
    print(f"  Salt      : {base64.b64encode(encrypted.salt).decode()}")
    print(f"  Nonce / IV: {base64.b64encode(encrypted.nonce).decode()}")
    print(f"  Enc time  : {encrypt_ms:.4f} ms")

    start = time.perf_counter_ns()
    restored = decrypt_bytes(
        encrypted.ciphertext,
        passphrase,
        encrypted.salt,
        encrypted.nonce,
        associated_data=b"chess-text-demo",
    )
    decrypt_ms = (time.perf_counter_ns() - start) / 1_000_000
    print(f"  Decrypted : {restored.decode()}")
    print(f"  Dec time  : {decrypt_ms:.4f} ms")
    print("  Integrity : authenticated (wrong key or tampering raises an error)")

    print("\n[2] IMAGE CONFIDENTIALITY — CHESSBOARD IMAGE ROUND-TRIP")
    _image_demo(image_path, output_dir, passphrase)

    print("\n[3] AES BLOCK-CIPHER METRICS — AES-128-BIT BLOCK RESPONSE")
    metrics = measure_cipher_metrics(plaintext)
    for label, key in (
        ("Diffusion / avalanche, changed output bits", "avalanche_bit_percent"),
        ("Diffusion, changed output characters", "diffusion_char_percent"),
        ("Key confusion, changed output bits", "confusion_key_bit_percent"),
        ("Key confusion, changed output characters", "confusion_key_char_percent"),
    ):
        print(f"  {label}: {metrics[key]}%")
    print("  Reference: bit avalanche is generally near 50%; character change is measured, not guaranteed to be 100%.")

    print("\n[4] HASH — SHA-256 OF A CHESS GAME")
    start = time.perf_counter_ns()
    digest = sha256_digest(plaintext.encode())
    hash_ms = (time.perf_counter_ns() - start) / 1_000_000
    print(f"  Input   : {plaintext}")
    print(f"  Digest  : {digest}")
    print(f"  Time    : {hash_ms:.4f} ms")
    print("  Explain : pre-image, second-pre-image, and collision resistance are security properties, not proven by this one run.")

    print("\n[5] DIGITAL SIGNATURE — ECDSA P-256 / SHA-256")
    signing_key = generate_signing_key()
    public_key = signing_key.public_key()
    start = time.perf_counter_ns()
    signature = sign_bytes(signing_key, plaintext.encode())
    sign_ms = (time.perf_counter_ns() - start) / 1_000_000
    start = time.perf_counter_ns()
    valid = verify_signature(public_key, plaintext.encode(), signature)
    verify_ms = (time.perf_counter_ns() - start) / 1_000_000
    tampered_valid = verify_signature(public_key, (plaintext + " Qh5").encode(), signature)
    print(f"  Public key (Base64 DER): {base64.b64encode(export_public_key(signing_key)).decode()}")
    print(f"  Signature (Base64 DER) : {base64.b64encode(signature).decode()}")
    print(f"  Signature stored       : {output_dir / 'signature.txt'}")
    output_dir.mkdir(parents=True, exist_ok=True)
    (output_dir / "signature.txt").write_text(
        f"algorithm=ECDSA P-256 / SHA-256\nmessage={plaintext}\n"
        f"public_key_der_base64={base64.b64encode(export_public_key(signing_key)).decode()}\n"
        f"signature_der_base64={base64.b64encode(signature).decode()}\n",
        encoding="utf-8",
    )
    print(f"  Generation: {sign_ms:.4f} ms · Verification: {verify_ms:.4f} ms")
    print(f"  Original verifies: {valid} · Modified chess game verifies: {tampered_valid}")

    print("\n[6] ENCRYPTION / DECRYPTION PERFORMANCE — AES-256-GCM")
    print("  Median of 5 measurements per payload size (Python cryptography backend):")
    print("  bytes       encrypt ms    decrypt ms    enc MiB/s     dec MiB/s")
    for result in benchmark_aes_gcm():
        print(
            f"  {result['bytes']:<11} {result['encrypt_ms']:<13} "
            f"{result['decrypt_ms']:<13} {result['encrypt_mbps']:<13} {result['decrypt_mbps']}"
        )
    print("\n  Authentication: this demo verifies possession of the signing key; it does not identify a real person.")
    print("=" * 72)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Run the chess-focused Solo Crypto Lab demonstrations.")
    parser.add_argument("--image", type=Path, help="Optional chessboard image to encrypt/decrypt.")
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=Path(__file__).resolve().parent / "demo-output",
        help="Directory for generated noise image, decrypted image, and signature.",
    )
    parser.add_argument(
        "--passphrase",
        default="CaissaChessDemo-2026",
        help="Demo passphrase (supply a different one to test authenticated decryption failure).",
    )
    arguments = parser.parse_args()
    if arguments.image and not arguments.image.is_file():
        parser.error(f"Image file does not exist: {arguments.image}")
    if not arguments.passphrase:
        parser.error("Passphrase cannot be empty.")
    return run_demo(arguments.image, arguments.output_dir, arguments.passphrase)


if __name__ == "__main__":
    raise SystemExit(main())
