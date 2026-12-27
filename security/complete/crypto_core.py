"""Cryptographic primitives and measurements used by the Solo Crypto Lab."""

from __future__ import annotations

import hashlib
import os
import statistics
import base64
import time
from dataclasses import dataclass
from pathlib import Path

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    PrivateFormat,
    PublicFormat,
    NoEncryption,
)

PBKDF2_ITERATIONS = 310_000
AES_KEY_BYTES = 32
GCM_NONCE_BYTES = 12
GCM_SALT_BYTES = 16
AES_BLOCK_BYTES = 16


@dataclass(frozen=True)
class EncryptedPayload:
    ciphertext: bytes
    salt: bytes
    nonce: bytes


def _ticket_master_key(key_path: Path | None = None) -> bytes:
    """Load the support-ticket key from configuration or create a local key file."""
    configured = os.getenv("SUPPORT_TICKET_MASTER_KEY")
    if configured:
        try:
            key = base64.b64decode(configured, validate=True)
        except (ValueError, base64.binascii.Error) as exc:
            raise ValueError("SUPPORT_TICKET_MASTER_KEY must be Base64-encoded 32-byte data.") from exc
        if len(key) != AES_KEY_BYTES:
            raise ValueError("SUPPORT_TICKET_MASTER_KEY must decode to exactly 32 bytes.")
        return key

    path = key_path or Path(os.getenv("SUPPORT_TICKET_KEY_PATH", "./data/support_ticket_master.key"))
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("xb") as key_file:
            key = os.urandom(AES_KEY_BYTES)
            key_file.write(key)
    except FileExistsError:
        key = path.read_bytes()
    if len(key) != AES_KEY_BYTES:
        raise ValueError(f"Support ticket master key at {path} must be exactly 32 bytes.")
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return key


def encrypt_managed_ticket(
    plaintext: bytes,
    ticket_id: str,
    *,
    key_path: Path | None = None,
) -> tuple[bytes, bytes, bytes, bytes]:
    """Encrypt ticket bytes and wrap a per-ticket AES key with the server key."""
    master_key = _ticket_master_key(key_path)
    data_key = os.urandom(AES_KEY_BYTES)
    nonce = os.urandom(GCM_NONCE_BYTES)
    ciphertext = AESGCM(data_key).encrypt(nonce, plaintext, ticket_id.encode("ascii"))
    wrap_nonce = os.urandom(GCM_NONCE_BYTES)
    wrapped_key = wrap_nonce + AESGCM(master_key).encrypt(
        wrap_nonce, data_key, f"ticket-key:{ticket_id}".encode("ascii")
    )
    return os.urandom(GCM_SALT_BYTES), nonce, ciphertext, wrapped_key


def decrypt_managed_ticket(
    ciphertext: bytes,
    ticket_id: str,
    nonce: bytes,
    wrapped_key: bytes,
    *,
    key_path: Path | None = None,
) -> bytes:
    """Unwrap the per-ticket key and authenticate/decrypt ticket bytes."""
    if len(wrapped_key) != GCM_NONCE_BYTES + AES_KEY_BYTES + 16:
        raise ValueError("Wrapped support-ticket key has an invalid length.")
    master_key = _ticket_master_key(key_path)
    wrap_nonce, wrapped_data_key = wrapped_key[:GCM_NONCE_BYTES], wrapped_key[GCM_NONCE_BYTES:]
    data_key = AESGCM(master_key).decrypt(
        wrap_nonce, wrapped_data_key, f"ticket-key:{ticket_id}".encode("ascii")
    )
    return AESGCM(data_key).decrypt(nonce, ciphertext, ticket_id.encode("ascii"))


def derive_key(passphrase: str, salt: bytes) -> bytes:
    """Derive a 256-bit AES key from a passphrase and per-message salt."""
    if not passphrase:
        raise ValueError("A non-empty passphrase is required.")
    if len(salt) != GCM_SALT_BYTES:
        raise ValueError("Salt must be 16 bytes.")
    kdf = PBKDF2HMAC(
        algorithm=hashes.SHA256(),
        length=AES_KEY_BYTES,
        salt=salt,
        iterations=PBKDF2_ITERATIONS,
    )
    return kdf.derive(passphrase.encode("utf-8"))


def encrypt_bytes(
    plaintext: bytes,
    passphrase: str,
    *,
    associated_data: bytes = b"",
) -> EncryptedPayload:
    """Encrypt bytes with AES-256-GCM; ciphertext includes the auth tag."""
    salt = os.urandom(GCM_SALT_BYTES)
    nonce = os.urandom(GCM_NONCE_BYTES)
    key = derive_key(passphrase, salt)
    ciphertext = AESGCM(key).encrypt(nonce, plaintext, associated_data)
    return EncryptedPayload(ciphertext=ciphertext, salt=salt, nonce=nonce)


def decrypt_bytes(
    ciphertext: bytes,
    passphrase: str,
    salt: bytes,
    nonce: bytes,
    *,
    associated_data: bytes = b"",
) -> bytes:
    """Decrypt and authenticate an AES-256-GCM ciphertext."""
    if len(nonce) != GCM_NONCE_BYTES:
        raise ValueError("Nonce must be 12 bytes.")
    key = derive_key(passphrase, salt)
    return AESGCM(key).decrypt(nonce, ciphertext, associated_data)


def sha256_digest(data: bytes) -> str:
    """Return a lowercase hexadecimal SHA-256 digest."""
    return hashlib.sha256(data).hexdigest()


def _aes_block(key: bytes, block: bytes) -> bytes:
    encryptor = Cipher(algorithms.AES(key), modes.ECB()).encryptor()
    return encryptor.update(block) + encryptor.finalize()


def _changed_bits(first: bytes, second: bytes) -> int:
    return sum((left ^ right).bit_count() for left, right in zip(first, second))


def _changed_characters(first: bytes, second: bytes) -> int:
    return sum(left != right for left, right in zip(first, second))


def measure_cipher_metrics(sample_text: str) -> dict[str, float | int | str]:
    """Measure AES block-cipher input and key sensitivity for a text sample."""
    if not sample_text:
        raise ValueError("Enter text to measure.")
    key = os.urandom(AES_KEY_BYTES)
    block = hashlib.sha256(sample_text.encode("utf-8")).digest()[:AES_BLOCK_BYTES]
    original = _aes_block(key, block)
    output_bits = len(original) * 8

    input_perturbations: list[tuple[int, int]] = []
    for bit_index in range(AES_BLOCK_BYTES * 8):
        changed_block = bytearray(block)
        changed_block[bit_index // 8] ^= 1 << (bit_index % 8)
        changed_output = _aes_block(key, bytes(changed_block))
        input_perturbations.append(
            (
                _changed_bits(original, changed_output),
                _changed_characters(original, changed_output),
            )
        )

    changed_key = bytearray(key)
    changed_key[0] ^= 1
    key_changed_output = _aes_block(bytes(changed_key), block)
    avg_input_bits = statistics.mean(bits for bits, _ in input_perturbations)
    avg_input_chars = statistics.mean(chars for _, chars in input_perturbations)
    key_changed_bits = _changed_bits(original, key_changed_output)
    key_changed_chars = _changed_characters(original, key_changed_output)

    return {
        "sample": sample_text,
        "block_bits": output_bits,
        "diffusion_bit_percent": round(avg_input_bits / output_bits * 100, 2),
        "avalanche_bit_percent": round(avg_input_bits / output_bits * 100, 2),
        "diffusion_char_percent": round(avg_input_chars / len(original) * 100, 2),
        "avalanche_char_percent": round(avg_input_chars / len(original) * 100, 2),
        "confusion_key_bit_percent": round(key_changed_bits / output_bits * 100, 2),
        "confusion_key_char_percent": round(key_changed_chars / len(original) * 100, 2),
    }


def benchmark_aes_gcm(
    payload_sizes: tuple[int, ...] = (32, 1024, 16384, 262144),
    repetitions: int = 5,
) -> list[dict[str, float | int]]:
    """Return median AES-GCM encrypt/decrypt times and throughput by size."""
    if repetitions < 1:
        raise ValueError("At least one benchmark repetition is required.")
    key = os.urandom(AES_KEY_BYTES)
    cipher = AESGCM(key)
    results: list[dict[str, float | int]] = []

    for size in payload_sizes:
        if size < 1:
            raise ValueError("Payload sizes must be positive.")
        plaintext = os.urandom(size)
        encrypt_times: list[float] = []
        decrypt_times: list[float] = []
        for _ in range(repetitions):
            nonce = os.urandom(GCM_NONCE_BYTES)
            started = time.perf_counter_ns()
            ciphertext = cipher.encrypt(nonce, plaintext, None)
            encrypt_times.append((time.perf_counter_ns() - started) / 1_000_000)

            started = time.perf_counter_ns()
            restored = cipher.decrypt(nonce, ciphertext, None)
            decrypt_times.append((time.perf_counter_ns() - started) / 1_000_000)
            if restored != plaintext:
                raise RuntimeError("AES-GCM benchmark round-trip mismatch.")

        encrypt_ms = statistics.median(encrypt_times)
        decrypt_ms = statistics.median(decrypt_times)
        size_mb = size / (1024 * 1024)
        results.append(
            {
                "bytes": size,
                "encrypt_ms": round(encrypt_ms, 4),
                "decrypt_ms": round(decrypt_ms, 4),
                "encrypt_mbps": round(size_mb / (encrypt_ms / 1000), 3)
                if encrypt_ms
                else 0,
                "decrypt_mbps": round(size_mb / (decrypt_ms / 1000), 3)
                if decrypt_ms
                else 0,
                "samples": repetitions,
            }
        )
    return results


def generate_signing_key() -> ec.EllipticCurvePrivateKey:
    """Create an ECDSA P-256 key for authenticity/integrity demonstrations."""
    return ec.generate_private_key(ec.SECP256R1())


def export_public_key(
    private_key: ec.EllipticCurvePrivateKey,
) -> bytes:
    return private_key.public_key().public_bytes(
        Encoding.DER,
        PublicFormat.SubjectPublicKeyInfo,
    )


def sign_bytes(
    private_key: ec.EllipticCurvePrivateKey,
    message: bytes,
) -> bytes:
    return private_key.sign(message, ec.ECDSA(hashes.SHA256()))


def verify_signature(
    public_key: ec.EllipticCurvePublicKey,
    message: bytes,
    signature: bytes,
) -> bool:
    from cryptography.exceptions import InvalidSignature

    try:
        public_key.verify(signature, message, ec.ECDSA(hashes.SHA256()))
        return True
    except InvalidSignature:
        return False


def export_private_key_pem(
    private_key: ec.EllipticCurvePrivateKey,
) -> bytes:
    """Serialize a demo private key; do not use unencrypted PEM in production."""
    return private_key.private_bytes(
        Encoding.PEM,
        PrivateFormat.PKCS8,
        NoEncryption(),
    )
