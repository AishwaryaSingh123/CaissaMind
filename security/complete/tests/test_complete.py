import base64
import time

import pytest
from fastapi.testclient import TestClient
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.asymmetric.utils import decode_dss_signature

from security.complete.app import canonical_json, create_app
from security.complete.crypto_core import (
    decrypt_bytes,
    encrypt_bytes,
    measure_cipher_metrics,
    sha256_digest,
    sign_bytes,
    verify_signature,
)


def test_aes_gcm_round_trip_and_rejects_tampering():
    original = b"1. e4 e5 2. Nf3 Nc6"
    encrypted = encrypt_bytes(original, "demo passphrase", associated_data=b"chess")
    restored = decrypt_bytes(
        encrypted.ciphertext,
        "demo passphrase",
        encrypted.salt,
        encrypted.nonce,
        associated_data=b"chess",
    )
    assert restored == original

    tampered = bytearray(encrypted.ciphertext)
    tampered[0] ^= 1
    with pytest.raises(Exception):
        decrypt_bytes(bytes(tampered), "demo passphrase", encrypted.salt, encrypted.nonce, associated_data=b"chess")
    with pytest.raises(Exception):
        decrypt_bytes(encrypted.ciphertext, "wrong passphrase", encrypted.salt, encrypted.nonce, associated_data=b"chess")


def test_hash_and_signature_demo():
    game = b"1. e4 e5"
    assert len(sha256_digest(game)) == 64
    assert sha256_digest(game) != sha256_digest(game + b" 2. Nf3")
    key = ec.generate_private_key(ec.SECP256R1())
    signature = sign_bytes(key, game)
    assert verify_signature(key.public_key(), game, signature)
    assert not verify_signature(key.public_key(), game + b" altered", signature)


def test_metrics_measure_plaintext_and_key_sensitivity():
    result = measure_cipher_metrics("1. e4 e5 2. Nf3")
    assert result["block_bits"] == 128
    assert 0 <= result["avalanche_bit_percent"] <= 100
    assert 0 <= result["confusion_key_bit_percent"] <= 100
    assert 0 <= result["diffusion_char_percent"] <= 100


def make_signed_envelope() -> dict:
    metadata = {
        "room_id": "test-room",
        "sender_id": "entity-test-0001",
        "sequence": 1,
        "timestamp_ms": int(time.time() * 1000),
        "nonce": "a1" * 16,
        "kind": "text",
        "salt": base64.b64encode(b"s" * 16).decode(),
        "iv": base64.b64encode(b"i" * 12).decode(),
        "ciphertext": base64.b64encode(b"c" * 20).decode(),
        "filename": "",
        "mime_type": "text/plain;charset=utf-8",
    }
    key = ec.generate_private_key(ec.SECP256R1())
    metadata["public_key"] = base64.b64encode(
        key.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
    ).decode()
    signature_der = key.sign(canonical_json(metadata), ec.ECDSA(hashes.SHA256()))
    r, s = decode_dss_signature(signature_der)
    metadata["signature"] = base64.b64encode(r.to_bytes(32, "big") + s.to_bytes(32, "big")).decode()
    return metadata


def test_relay_accepts_signed_packet_and_rejects_replay(tmp_path):
    client = TestClient(create_app(tmp_path / "crypto.sqlite3"))
    envelope = make_signed_envelope()
    accepted = client.post("/api/messages", json=envelope)
    assert accepted.status_code == 201
    assert accepted.json()["signature_verified"] is True

    replay = client.post("/api/messages", json=envelope)
    assert replay.status_code == 409

    listed = client.get("/api/messages", params={"room_id": "test-room"})
    assert listed.status_code == 200
    assert len(listed.json()["messages"]) == 1
    assert "plaintext" not in listed.json()["messages"][0]


def test_relay_rejects_tampered_signature(tmp_path):
    client = TestClient(create_app(tmp_path / "crypto.sqlite3"))
    envelope = make_signed_envelope()
    envelope["ciphertext"] = base64.b64encode(b"x" * 20).decode()
    response = client.post("/api/messages", json=envelope)
    assert response.status_code == 401
