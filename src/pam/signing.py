"""Optional Ed25519 signing helpers for AgentPack publisher identity."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path
from typing import Any

from pam.errors import PackValidationError


def generate_keypair(private_path: Path, public_path: Path) -> tuple[Path, Path]:
    Ed25519PrivateKey, Encoding, PrivateFormat, PublicFormat, NoEncryption = _crypto()
    private_key = Ed25519PrivateKey.generate()
    private_path.parent.mkdir(parents=True, exist_ok=True)
    public_path.parent.mkdir(parents=True, exist_ok=True)
    private_path.write_bytes(
        private_key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
    )
    public_path.write_bytes(
        private_key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo)
    )
    return private_path, public_path


def sign_checksums(checksums: dict[str, str], private_path: Path, publisher: str) -> dict[str, Any]:
    if not publisher.strip():
        raise ValueError("publisher must not be empty")
    Ed25519PrivateKey, Encoding, _, PublicFormat, _ = _crypto()
    serialization = _serialization()
    private_key = serialization.load_pem_private_key(private_path.read_bytes(), password=None)
    if not isinstance(private_key, Ed25519PrivateKey):
        raise PackValidationError("signing key must be an Ed25519 private key")
    public_bytes = private_key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    envelope = {
        "algorithm": "Ed25519",
        "publisher": publisher,
        "key_fingerprint": hashlib.sha256(public_bytes).hexdigest(),
        "checksums_sha256": hashlib.sha256(_canonical(checksums)).hexdigest(),
    }
    signature = private_key.sign(_canonical(envelope))
    return {"envelope": envelope, "signature": base64.b64encode(signature).decode("ascii")}


def verify_signature(
    signature_document: dict[str, Any],
    checksums: dict[str, str],
    public_path: Path,
) -> dict[str, Any]:
    Ed25519PrivateKey, Encoding, _, PublicFormat, _ = _crypto()
    del Ed25519PrivateKey, Encoding, PublicFormat
    serialization = _serialization()
    public_key = serialization.load_pem_public_key(public_path.read_bytes())
    envelope = signature_document.get("envelope")
    signature = signature_document.get("signature")
    if not isinstance(envelope, dict) or not isinstance(signature, str):
        raise PackValidationError("invalid AgentPack signature document")
    expected = hashlib.sha256(_canonical(checksums)).hexdigest()
    if envelope.get("checksums_sha256") != expected:
        raise PackValidationError("AgentPack signature does not match checksums")
    raw_public = public_key.public_bytes(
        serialization.Encoding.Raw, serialization.PublicFormat.Raw
    )
    fingerprint = hashlib.sha256(raw_public).hexdigest()
    if envelope.get("key_fingerprint") != fingerprint:
        raise PackValidationError("AgentPack signer key fingerprint does not match trusted key")
    try:
        public_key.verify(base64.b64decode(signature, validate=True), _canonical(envelope))
    except Exception as error:
        raise PackValidationError("AgentPack publisher signature is invalid") from error
    return envelope


def _canonical(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()


def _serialization() -> Any:
    try:
        from cryptography.hazmat.primitives import serialization
    except ImportError as error:
        raise RuntimeError(
            "AgentPack signing requires the optional crypto dependency: "
            "pip install 'portable-agent-memory[crypto]'"
        ) from error
    return serialization


def _crypto() -> tuple[Any, Any, Any, Any, Any]:
    serialization = _serialization()
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    except ImportError as error:
        raise RuntimeError("installed cryptography package lacks Ed25519 support") from error
    return (
        Ed25519PrivateKey,
        serialization.Encoding,
        serialization.PrivateFormat,
        serialization.PublicFormat,
        serialization.NoEncryption,
    )
