# JOS DAW Production Publication & Rollback Runbook (`jibidyos.com`)

## 1. Current Infrastructure & DNS State (2026-12-10)
- `https://jibidyos.com` is live on GitHub Pages (HTTP 200).
- `https://downloads.jibidyos.com` currently returns **NXDOMAIN** (DNS CNAME/bucket record not yet provisioned).
- `assets/jos-downloads.js` gracefully falls back from `https://downloads.jibidyos.com/catalog.json` to `/downloads/catalog.json` on `jibidyos.com`.
- `downloads/catalog.json` currently keeps `"approved_version": null` on both `beta` and `stable` channels until explicit owner authorization.

## 2. Non-Negotiable Release Publication Invariants
1. **No Expiring CI Artifact Links**: Public `catalog.json` and `manifest.json` MUST NEVER reference GitHub Actions run artifact URLs (`/actions/runs/.../artifacts/...`), presigned S3/GCS URLs, or HTTP links.
2. **Owner Approval Gate**: Never promote `approved_version` in `downloads/catalog.json` without explicit owner authorization (`--owner-approved` flag in `tools/release_publisher.py`).
3. **macOS Gatekeeper & Notarization Rule**: Private unsigned or ad-hoc Apple Silicon/Intel test builds (`signing_status: "private_test_unsigned"`) MUST NOT be promoted to public `catalog.json`. Public macOS promotion requires Developer ID Application signing, Apple notarization (`xcrun notarytool`), and stapling (`xcrun stapler staple`).
4. **Windows SmartScreen & Runtime Closure**: Public Windows x64 installers must pass clean-machine scrubbed-`PATH` closure checks and non-ASCII install path validation before promotion; Authenticode signing is recorded in `signing_status`.
5. **Archive Safety**: Every `.zip` / `.tar.*` asset is audited against path traversal (`..`), absolute paths, and escaping symlinks before manifest signing.

## 3. CDN / Object Storage Layout
All public release assets reside under immutable versioned paths:
```text
https://downloads.jibidyos.com/
  catalog.json
  jos-daw/
    beta/
      <version>/
        manifest.json
        manifest.json.sig          # Base64 Ed25519 signature over canonical sorted JSON
        SHA256SUMS.txt
        jos-daw-<version>-linux-x86_64.run
        jos-daw-<version>-setup-linux-x86_64.sh
        jos-daw-<version>-smart-setup-win64.exe
        jos-daw-<version>-wizard-setup-win64.exe
        jos-daw-<version>-macos-universal.dmg   # only once Developer ID signed & notarized
    stable/
      <version>/...
```

## 4. Staging & Promotion Procedure
1. **Stage Release Candidate (without public promotion)**:
   ```bash
   python3 tools/release_publisher.py \
     --channel rc \
     --version 0.1.0-beta.2 \
     --signing-key /secure/path/jos-release-ed25519.pem \
     --out-dir /tmp/rc-stage/0.1.0-beta.2 \
     --asset linux_x86_64_offline=/path/to/jos-daw-0.1.0-beta.2-linux-x86_64.run \
     --asset windows_x86_64_offline=/path/to/jos-daw-0.1.0-beta.2-wizard-setup-win64.exe
   ```
2. **Verify Checksums & Ed25519 Signature**:
   - Verify `SHA256SUMS.txt` against uploaded CDN objects over HTTPS.
   - Verify `manifest.json.sig` with the pinned Ed25519 public key.
3. **Promote After Owner Approval**:
   - Re-run `tools/release_publisher.py` with `--channel beta` (or `stable`) and `--catalog downloads/catalog.json --owner-approved`.
   - Run `pytest -v tests/test_release_publisher.py` and `python3 tests/downloads_smoke.py`.
   - Commit and deploy updated `downloads/catalog.json` atomically after objects exist on `downloads.jibidyos.com`.

## 5. Emergency Rollback
1. Point `approved_version` in `downloads/catalog.json` back to an entry from `previous_approved_versions` (or set `approved_version: null` to halt downloads immediately).
2. Deploy `downloads/catalog.json` with short cache TTL (`Cache-Control: max-age=60`).
3. Keep older `<version>/` directories intact on object storage so existing Smart Installers and pinned manifests continue resolving cleanly.
