"""Risk-based tests for tools/release_publisher.py (signing, URL safety, archive safety, owner gates)."""
from __future__ import annotations

import json
import sys
import tarfile
import zipfile
from pathlib import Path

import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from tools import release_publisher as rp  # noqa: E402


def _gen_ed25519_pems() -> tuple[bytes, bytes]:
    priv = Ed25519PrivateKey.generate()
    priv_pem = priv.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    pub_pem = priv.public_key().public_bytes(
        serialization.Encoding.PEM,
        serialization.PublicFormat.SubjectPublicKeyInfo,
    )
    return priv_pem, pub_pem


@pytest.mark.parametrize(
    "bad_url",
    [
        "http://downloads.jibidyos.com/jos-daw/beta/0.1.0/app.run",
        "https://github.com/JibidyOperatingSystem/jibidy-os/actions/runs/123456/artifacts/789",
        "https://api.github.com/repos/org/repo/actions/artifacts/999/zip",
        "https://bucket.s3.amazonaws.com/app.exe?X-Amz-Signature=deadbeef&X-Amz-Expires=3600",
        "https://storage.blob.core.windows.net/rel/app.dmg?se=2026-12-11&sig=abcd",
        "https://storage.blob.core.windows.net/rel/app.dmg?sv=2022-11-02&sig=abcd",
        "https://cdn.example.com/app.run?Policy=eyJ&Signature=abc",
        "javascript:alert(1)",
        "",
    ],
)
def test_rejects_unsafe_and_expiring_urls(bad_url: str) -> None:
    with pytest.raises(rp.ReleaseValidationError):
        rp.validate_public_url(bad_url)


def test_accepts_stable_https_url() -> None:
    u = "https://downloads.jibidyos.com/jos-daw/beta/0.1.0-beta.2/jos-daw-0.1.0-beta.2-linux-x86_64.run"
    assert rp.validate_public_url(u) == u


def test_archive_traversal_and_escaping_symlinks_rejected(tmp_path: Path) -> None:
    bad_zip = tmp_path / "traversal.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../../etc/cron.d/pwn", "evil")
    with pytest.raises(rp.ReleaseValidationError, match="Unsafe zip entry"):
        rp.audit_archive_safety(bad_zip)

    bad_tar = tmp_path / "escape.tar.gz"
    with tarfile.open(bad_tar, "w:gz") as tf:
        info = tarfile.TarInfo("Contents/Resources/link")
        info.type = tarfile.SYMTYPE
        info.linkname = "../../../../etc/passwd"
        tf.addfile(info)
    with pytest.raises(rp.ReleaseValidationError, match="Escaping link"):
        rp.audit_archive_safety(bad_tar)

    abs_tar = tmp_path / "abs.tar.gz"
    with tarfile.open(abs_tar, "w:gz") as tf:
        info = tarfile.TarInfo("/usr/local/bin/bad")
        info.size = 0
        tf.addfile(info)
    with pytest.raises(rp.ReleaseValidationError, match="Unsafe tar entry"):
        rp.audit_archive_safety(abs_tar)


def test_stage_sign_verify_and_tamper_detection(tmp_path: Path) -> None:
    priv_pem, pub_pem = _gen_ed25519_pems()
    linux_run = tmp_path / "jos-daw-0.1.0-beta.2-linux-x86_64.run"
    linux_run.write_bytes(b"#!/bin/sh\necho JOS DAW\n")
    win_exe = tmp_path / "jos-daw-0.1.0-beta.2-wizard-setup-win64.exe"
    win_exe.write_bytes(b"MZ" + b"\x00" * 64)

    manifest, sums = rp.build_release_bundle(
        product_id="jos-daw",
        product_name="JOS DAW",
        channel="beta",
        version="0.1.0-beta.2",
        base_url="https://downloads.jibidyos.com",
        assets=[
            {"platform_key": "linux_x86_64_offline", "file_path": str(linux_run)},
            {
                "platform_key": "windows_x86_64_offline",
                "file_path": str(win_exe),
                "signing_status": "Authenticode Signed",
            },
        ],
        release_notes="Beta RC verification",
        commit_sha="abcdef12",
    )
    out = tmp_path / "stage"
    paths = rp.stage_release_artifacts(
        out_dir=out,
        manifest=manifest,
        sums_text=sums,
        private_key_pem=priv_pem,
        public_key_pem=pub_pem,
    )
    sig_b64 = paths["signature"].read_text(encoding="utf-8")
    loaded = json.loads(paths["manifest"].read_text(encoding="utf-8"))
    assert rp.verify_manifest_signature(loaded, sig_b64, pub_pem) is True

    # Tamper any single byte -> verification must fail
    loaded["version"] = "0.1.0-beta.3"
    assert rp.verify_manifest_signature(loaded, sig_b64, pub_pem) is False


def test_blocks_unsigned_macos_from_public_promotion(tmp_path: Path) -> None:
    dmg = tmp_path / "jos-daw-0.1.0-beta.2-macos-arm64.dmg"
    dmg.write_bytes(b"DMG-PLACEHOLDER")

    with pytest.raises(rp.ReleaseValidationError, match="cannot be promoted publicly"):
        rp.build_release_bundle(
            product_id="jos-daw",
            product_name="JOS DAW",
            channel="beta",
            version="0.1.0-beta.2",
            base_url="https://downloads.jibidyos.com",
            assets=[
                {
                    "platform_key": "macos_arm64_offline",
                    "file_path": str(dmg),
                    "signing_status": "private_test_unsigned",
                    "min_os_version": "macOS 12.0+",
                }
            ],
            allow_private_test_assets=False,
        )

    # allow_private_test_assets=True is forbidden on public channels ('beta'/'stable')
    with pytest.raises(rp.ReleaseValidationError, match="restricted to channel='rc'"):
        rp.build_release_bundle(
            product_id="jos-daw",
            product_name="JOS DAW",
            channel="beta",
            version="0.1.0-beta.2",
            base_url="https://downloads.jibidyos.com",
            assets=[
                {
                    "platform_key": "macos_arm64_offline",
                    "file_path": str(dmg),
                    "signing_status": "ad-hoc",
                }
            ],
            allow_private_test_assets=True,
        )

    # Allowed for private RC staging only, still blocked from public catalog promotion
    manifest, _ = rp.build_release_bundle(
        product_id="jos-daw",
        product_name="JOS DAW",
        channel="rc",
        version="0.1.0-beta.2",
        base_url="https://downloads.jibidyos.com",
        assets=[
            {
                "platform_key": "macos_arm64_offline",
                "file_path": str(dmg),
                "signing_status": "private_test_unsigned",
                "min_os_version": "macOS 12.0+",
            }
        ],
        allow_private_test_assets=True,
    )
    catalog_path = Path(__file__).resolve().parents[1] / "downloads" / "catalog.json"
    with pytest.raises(rp.ReleaseValidationError, match="RC builds cannot be promoted"):
        rp.update_catalog(catalog_path, manifest=manifest, base_url="https://downloads.jibidyos.com", owner_approved=True)


def test_owner_approval_gate_and_rollback_history(tmp_path: Path) -> None:
    priv_pem, _ = _gen_ed25519_pems()
    asset = tmp_path / "jos-daw-0.1.0-beta.2-linux-x86_64.run"
    asset.write_bytes(b"linux-installer")

    catalog_copy = tmp_path / "catalog.json"
    orig_catalog = json.loads((Path(__file__).resolve().parents[1] / "downloads" / "catalog.json").read_text(encoding="utf-8"))
    orig_catalog["products"]["jos-daw"]["channels"]["beta"]["approved_version"] = "0.1.0-beta.1"
    orig_catalog["products"]["jos-daw"]["channels"]["beta"]["manifest_url"] = (
        "https://downloads.jibidyos.com/jos-daw/beta/0.1.0-beta.1/manifest.json"
    )
    catalog_copy.write_text(json.dumps(orig_catalog), encoding="utf-8")

    manifest, _ = rp.build_release_bundle(
        product_id="jos-daw",
        product_name="JOS DAW",
        channel="beta",
        version="0.1.0-beta.2",
        base_url="https://downloads.jibidyos.com",
        assets=[{"platform_key": "linux_x86_64_offline", "file_path": str(asset)}],
    )

    with pytest.raises(rp.ReleaseValidationError, match="--owner-approved"):
        rp.update_catalog(catalog_copy, manifest=manifest, base_url="https://downloads.jibidyos.com", owner_approved=False)

    promoted = rp.update_catalog(
        catalog_copy,
        manifest=manifest,
        base_url="https://downloads.jibidyos.com",
        owner_approved=True,
    )
    beta = promoted["products"]["jos-daw"]["channels"]["beta"]
    assert beta["approved_version"] == "0.1.0-beta.2"
    assert beta["previous_approved_versions"][0]["version"] == "0.1.0-beta.1"
    assert priv_pem  # unused check satisfied
