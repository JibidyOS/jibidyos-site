#!/usr/bin/env python3
"""Deterministic release manifest, Ed25519 signing, archive audit, and catalog publisher for jibidyos.com.

Safety & distribution invariants:
1. Public catalog/manifest URLs MUST be HTTPS and MUST NOT point to expiring CI artifacts or presigned blobs.
2. Public promotion (setting a non-null `approved_version` in `downloads/catalog.json`) requires `--owner-approved`.
3. Private unsigned macOS artifacts (`signing_status == "private_test_unsigned"`) are strictly blocked from public promotion.
4. All archive payloads (.zip, .tar.*) are verified against path traversal (`..`, absolute paths, escaping symlinks/hardlinks).
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import hashlib
import json
import os
import re
import tarfile
import urllib.parse
import zipfile
from pathlib import Path
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives import serialization

EXPIRING_URL_PATTERNS = (
    re.compile(r"/actions/runs/", re.I),
    re.compile(r"/suites/\d+/artifacts", re.I),
    re.compile(r"/artifacts/\d+", re.I),
    re.compile(r"[?&]X-Amz-Signature=", re.I),
    re.compile(r"[?&]X-Amz-Expires=", re.I),
    re.compile(r"[?&]X-Goog-Signature=", re.I),
    re.compile(r"[?&]Policy=", re.I),
    re.compile(r"[?&]Signature=", re.I),
    re.compile(r"[?&]Expires=", re.I),
    re.compile(r"[?&]token=", re.I),
)

ALLOWED_PLATFORMS = {
    "windows_x86_64_smart",
    "windows_x86_64_offline",
    "linux_x86_64_smart",
    "linux_x86_64_offline",
    "macos_universal_offline",
    "macos_arm64_offline",
    "macos_x86_64_offline",
    "macos_offline",
}

BLOCKED_PUBLIC_SIGNING_STATES = {"private_test_unsigned", "unsigned", "ad-hoc", "adhoc", "self-signed"}


class ReleaseValidationError(ValueError):
    """Raised when a release asset, manifest, URL, or archive violates distribution invariants."""


def validate_public_url(url: str) -> str:
    """Ensure URL is HTTPS and not an expiring CI artifact or presigned URL."""
    if not isinstance(url, str) or not url.strip():
        raise ReleaseValidationError("Empty download URL")
    parsed = urllib.parse.urlparse(url.strip())
    if parsed.scheme != "https" or not parsed.netloc:
        raise ReleaseValidationError(f"Public download URL must use https:// with host: {url!r}")
    for pat in EXPIRING_URL_PATTERNS:
        if pat.search(url):
            raise ReleaseValidationError(f"Expiring CI or presigned URL forbidden for public distribution: {url!r}")
    if re.search(r"[?&]sig=", url, re.I) and re.search(r"[?&](?:se|sv)=", url, re.I):
        raise ReleaseValidationError(f"Expiring SAS URL forbidden for public distribution: {url!r}")
    return url.strip()


def sha256_file(path: Path) -> tuple[str, int]:
    """Compute SHA-256 hex digest and byte length of a file."""
    h = hashlib.sha256()
    size = 0
    with path.open("rb") as fh:
        while chunk := fh.read(1024 * 1024):
            h.update(chunk)
            size += len(chunk)
    return h.hexdigest(), size


def _is_unsafe_archive_member_name(name: str) -> bool:
    if not name or "\x00" in name:
        return True
    normalized = name.replace("\\", "/")
    if normalized.startswith("/") or re.match(r"^[A-Za-z]:", normalized):
        return True
    parts = [p for p in normalized.split("/") if p not in ("", ".")]
    if ".." in parts:
        return True
    return False


def audit_archive_safety(archive_path: Path) -> None:
    """Reject archives containing traversal entries, absolute paths, or escaping symlinks/hardlinks."""
    name_lower = archive_path.name.lower()
    if name_lower.endswith(".zip"):
        with zipfile.ZipFile(archive_path, "r") as zf:
            for info in zf.infolist():
                if _is_unsafe_archive_member_name(info.filename):
                    raise ReleaseValidationError(f"Unsafe zip entry {info.filename!r} in {archive_path.name}")
                # Check Unix symlink mode in external_attr
                unix_mode = (info.external_attr >> 16) & 0o170000
                if unix_mode == 0o120000:
                    target = zf.read(info).decode("utf-8", errors="replace")
                    if _is_unsafe_archive_member_name(target):
                        raise ReleaseValidationError(
                            f"Escaping symlink {info.filename!r} -> {target!r} in {archive_path.name}"
                        )
    elif name_lower.endswith((".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tar")):
        try:
            with tarfile.open(archive_path, "r:*") as tf:
                for member in tf.getmembers():
                    if _is_unsafe_archive_member_name(member.name):
                        raise ReleaseValidationError(f"Unsafe tar entry {member.name!r} in {archive_path.name}")
                    if member.issym() or member.islnk():
                        if _is_unsafe_archive_member_name(member.linkname):
                            raise ReleaseValidationError(
                                f"Escaping link {member.name!r} -> {member.linkname!r} in {archive_path.name}"
                            )
        except tarfile.TarError as exc:
            raise ReleaseValidationError(f"Invalid or unsupported tar archive {archive_path.name}: {exc}") from exc
    elif name_lower.endswith((".tar.zst", ".tzst")):
        raise ReleaseValidationError(f"Unsupported .tar.zst archive without zstd verifier: {archive_path.name}")


def canonical_manifest_bytes(manifest: dict[str, Any]) -> bytes:
    """Deterministic UTF-8 JSON serialization used for Ed25519 signing/verification."""
    return json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sign_manifest(manifest: dict[str, Any], private_key_pem: bytes) -> str:
    """Sign canonical manifest bytes with an Ed25519 private key and return base64 signature."""
    key = serialization.load_pem_private_key(private_key_pem, password=None)
    if not isinstance(key, Ed25519PrivateKey):
        raise ReleaseValidationError("Signing key must be Ed25519PrivateKey")
    sig = key.sign(canonical_manifest_bytes(manifest))
    return base64.b64encode(sig).decode("ascii")


def verify_manifest_signature(manifest: dict[str, Any], signature_b64: str, public_key_pem: bytes) -> bool:
    """Verify detached base64 Ed25519 signature against canonical manifest bytes."""
    pub = serialization.load_pem_public_key(public_key_pem)
    if not isinstance(pub, Ed25519PublicKey):
        raise ReleaseValidationError("Verification key must be Ed25519PublicKey")
    try:
        sig = base64.b64decode(signature_b64.strip(), validate=True)
        pub.verify(sig, canonical_manifest_bytes(manifest))
        return True
    except (InvalidSignature, ValueError):
        return False


def build_release_bundle(
    *,
    product_id: str,
    product_name: str,
    channel: str,
    version: str,
    base_url: str,
    assets: list[dict[str, Any]],
    release_notes: str = "",
    commit_sha: str | None = None,
    min_os_defaults: dict[str, str] | None = None,
    allow_private_test_assets: bool = False,
) -> tuple[dict[str, Any], str]:
    """Validate assets and construct signed-ready manifest dict + SHA256SUMS.txt text."""
    base = validate_public_url(base_url).rstrip("/")
    if channel not in ("beta", "stable", "rc"):
        raise ReleaseValidationError(f"Unsupported channel: {channel!r}")
    if allow_private_test_assets and channel != "rc":
        raise ReleaseValidationError("allow_private_test_assets=True is restricted to channel='rc'")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+(?:-[A-Za-z0-9.]+)?", version):
        raise ReleaseValidationError(f"Invalid semantic version: {version!r}")

    installers: dict[str, Any] = {}
    checksum_lines: list[str] = []
    min_os_defaults = min_os_defaults or {}

    for spec in assets:
        key = spec["platform_key"]
        if key not in ALLOWED_PLATFORMS:
            raise ReleaseValidationError(f"Unsupported platform key: {key!r}")
        file_path = Path(spec["file_path"])
        if not file_path.is_file():
            raise ReleaseValidationError(f"Missing release asset: {file_path}")
        if "/" in file_path.name or "\\" in file_path.name or ".." in file_path.name:
            raise ReleaseValidationError(f"Unsafe asset filename: {file_path.name}")

        audit_archive_safety(file_path)
        digest, size = sha256_file(file_path)

        signing_status = str(spec.get("signing_status", "Ed25519 Signed Manifest + SHA-256")).strip()
        if not allow_private_test_assets and signing_status.lower() in BLOCKED_PUBLIC_SIGNING_STATES:
            raise ReleaseValidationError(
                f"Asset {file_path.name} has signing_status={signing_status!r} and cannot be promoted publicly"
            )
        if key.startswith("macos_") and not allow_private_test_assets:
            if "notarized" not in signing_status.lower() or "developer id" not in signing_status.lower():
                raise ReleaseValidationError(
                    f"Public macOS asset {file_path.name} must be Developer ID signed & notarized (got {signing_status!r})"
                )

        url = spec.get("url") or f"{base}/{product_id}/{channel}/{version}/{file_path.name}"
        validate_public_url(url)

        entry: dict[str, Any] = {
            "filename": file_path.name,
            "url": url,
            "size": size,
            "sha256": digest,
            "signing_status": signing_status,
        }
        min_os = spec.get("min_os_version") or min_os_defaults.get(key)
        if min_os:
            entry["min_os_version"] = min_os

        installers[key] = entry
        checksum_lines.append(f"{digest}  {file_path.name}")

    now_iso = dt.datetime.now(dt.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    manifest = {
        "schema": "jos-release-manifest/1",
        "product_id": product_id,
        "product_name": product_name,
        "channel": channel,
        "version": version,
        "published_at": now_iso,
        "commit_sha": commit_sha,
        "release_notes": release_notes,
        "installers": installers,
    }
    sums_text = "\n".join(sorted(checksum_lines)) + ("\n" if checksum_lines else "")
    return manifest, sums_text


def update_catalog(
    catalog_path: Path,
    *,
    manifest: dict[str, Any],
    base_url: str,
    owner_approved: bool,
) -> dict[str, Any]:
    """Update catalog.json cleanly; refuses public promotion unless owner_approved=True."""
    if not owner_approved:
        raise ReleaseValidationError(
            "Refusing to set approved_version in public catalog.json without explicit --owner-approved flag"
        )
    channel = manifest["channel"]
    if channel == "rc":
        raise ReleaseValidationError("RC builds cannot be promoted directly to public catalog channels")

    for pkey, entry in manifest["installers"].items():
        validate_public_url(entry["url"])
        status_str = str(entry.get("signing_status", "")).strip().lower()
        if not status_str or status_str in BLOCKED_PUBLIC_SIGNING_STATES:
            raise ReleaseValidationError(f"Cannot promote unapproved/unsigned build ({pkey}: {status_str!r}) to public catalog")
        if pkey.startswith("macos_") and ("developer id" not in status_str or "notarized" not in status_str):
            raise ReleaseValidationError(
                f"Cannot promote macOS build without Developer ID + notarization ({pkey}: {status_str!r})"
            )

    data = json.loads(catalog_path.read_text(encoding="utf-8"))
    prod = data["products"][manifest["product_id"]]
    ch_obj = prod["channels"][channel]

    prev_ver = ch_obj.get("approved_version")
    prev_manifest = ch_obj.get("manifest_url")
    if prev_ver and prev_ver != manifest["version"] and prev_manifest:
        history = ch_obj.setdefault("previous_approved_versions", [])
        if not any(item.get("version") == prev_ver for item in history):
            history.insert(0, {"version": prev_ver, "manifest_url": prev_manifest})

    base = validate_public_url(base_url).rstrip("/")
    ver = manifest["version"]
    pid = manifest["product_id"]
    ch_obj["approved_version"] = ver
    ch_obj["manifest_url"] = validate_public_url(f"{base}/{pid}/{channel}/{ver}/manifest.json")
    ch_obj["signature_url"] = validate_public_url(f"{base}/{pid}/{channel}/{ver}/manifest.json.sig")
    ch_obj["sha256sums_url"] = validate_public_url(f"{base}/{pid}/{channel}/{ver}/SHA256SUMS.txt")
    ch_obj["release_notes"] = manifest.get("release_notes", "")
    ch_obj["approved_at"] = manifest["published_at"]
    ch_obj["installers"] = manifest["installers"]
    data["updated_at"] = manifest["published_at"]
    return data


def stage_release_artifacts(
    *,
    out_dir: Path,
    manifest: dict[str, Any],
    sums_text: str,
    private_key_pem: bytes,
    public_key_pem: bytes | None = None,
) -> dict[str, Path]:
    """Write manifest.json, SHA256SUMS.txt, and manifest.json.sig cleanly to staging directory."""
    out_dir.mkdir(parents=True, exist_ok=True)
    sig_b64 = sign_manifest(manifest, private_key_pem)
    if public_key_pem and not verify_manifest_signature(manifest, sig_b64, public_key_pem):
        raise ReleaseValidationError("Self-verification of generated Ed25519 signature failed")

    manifest_path = out_dir / "manifest.json"
    sums_path = out_dir / "SHA256SUMS.txt"
    sig_path = out_dir / "manifest.json.sig"

    manifest_path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    sums_path.write_text(sums_text, encoding="utf-8")
    sig_path.write_text(sig_b64 + "\n", encoding="utf-8")
    return {"manifest": manifest_path, "sha256sums": sums_path, "signature": sig_path}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage or promote signed JOS DAW release manifests.")
    parser.add_argument("--product", default="jos-daw")
    parser.add_argument("--product-name", default="JOS DAW")
    parser.add_argument("--channel", default="beta", choices=["beta", "stable", "rc"])
    parser.add_argument("--version", required=True)
    parser.add_argument("--base-url", default="https://downloads.jibidyos.com")
    parser.add_argument("--asset", action="append", default=[], help="platform_key=path[:signing_status]")
    parser.add_argument("--signing-key", required=True, help="Path to Ed25519 private key PEM")
    parser.add_argument("--out-dir", required=True, help="Directory for manifest.json, .sig, SHA256SUMS.txt")
    parser.add_argument("--catalog", help="Optional path to downloads/catalog.json to update")
    parser.add_argument("--owner-approved", action="store_true", help="Explicit owner gate for public catalog update")
    parser.add_argument("--allow-private-test", action="store_true", help="Allow staging unsigned private test builds (never public catalog)")
    parser.add_argument("--release-notes", default="")
    args = parser.parse_args(argv)

    parsed_assets: list[dict[str, Any]] = []
    for item in args.asset:
        parts = item.split(":", 2)
        left = parts[0]
        if "=" not in left:
            raise ReleaseValidationError(f"--asset must be platform_key=path[:signing_status], got {item!r}")
        pkey, fpath = left.split("=", 1)
        spec: dict[str, Any] = {"platform_key": pkey, "file_path": fpath}
        if len(parts) >= 2 and parts[1]:
            spec["signing_status"] = parts[1]
        if len(parts) == 3 and parts[2]:
            spec["min_os_version"] = parts[2]
        parsed_assets.append(spec)

    manifest, sums_text = build_release_bundle(
        product_id=args.product,
        product_name=args.product_name,
        channel=args.channel,
        version=args.version,
        base_url=args.base_url,
        assets=parsed_assets,
        release_notes=args.release_notes,
        allow_private_test_assets=args.allow_private_test,
    )
    priv_pem = Path(args.signing_key).read_bytes()
    stage_release_artifacts(
        out_dir=Path(args.out_dir),
        manifest=manifest,
        sums_text=sums_text,
        private_key_pem=priv_pem,
    )

    if args.catalog:
        updated = update_catalog(
            Path(args.catalog),
            manifest=manifest,
            base_url=args.base_url,
            owner_approved=args.owner_approved,
        )
        Path(args.catalog).write_text(json.dumps(updated, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
