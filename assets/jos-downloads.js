/* Reusable direct-download client for jibidyos.com product pages and /downloads/ */
(() => {
  const DEFAULT_CATALOG_URLS = [
    "https://downloads.jibidyos.com/catalog.json",
    "/downloads/catalog.json",
  ];

  const EXPIRING_URL_PATTERNS = [
    /\/actions\/runs\//i,
    /\/suites\/\d+\/artifacts/i,
    /\/artifacts\/\d+/i,
    /[?&]X-Amz-Signature=/i,
    /[?&]X-Amz-Expires=/i,
    /[?&]X-Goog-Signature=/i,
    /[?&]Policy=/i,
    /[?&]Signature=/i,
    /[?&]Expires=/i,
    /[?&]token=/i,
  ];

  function escapeHtml(value) {
    return String(value == null ? "" : value)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function isSafePublicDownloadUrl(rawUrl) {
    if (!rawUrl || typeof rawUrl !== "string") return false;
    const trimmed = rawUrl.trim();
    const isLocalPage =
      window.location.hostname === "127.0.0.1" || window.location.hostname === "localhost";
    if (!/^https:\/\//i.test(trimmed) && !(isLocalPage && /^http:\/\/(127\.0\.0\.1|localhost)(:\d+)?\//i.test(trimmed))) {
      return false;
    }
    let parsed;
    try {
      parsed = new URL(trimmed);
    } catch (_err) {
      return false;
    }
    const isLocalTarget =
      isLocalPage && (parsed.hostname === "127.0.0.1" || parsed.hostname === "localhost");
    if (parsed.protocol !== "https:" && !(isLocalTarget && parsed.protocol === "http:")) {
      return false;
    }
    const href = parsed.href;
    for (const pat of EXPIRING_URL_PATTERNS) {
      if (pat.test(href)) return false;
    }
    if (/[?&]sig=/i.test(href) && (/[?&]se=/i.test(href) || /[?&]sv=/i.test(href))) {
      return false;
    }
    return true;
  }

  function isNotarizedMacAsset(asset) {
    if (!asset || typeof asset.signing_status !== "string") return false;
    const low = asset.signing_status.toLowerCase();
    return low.includes("developer id") && low.includes("notarized");
  }

  function detectArch(platformId) {
    const ua = (navigator.userAgent || "").toLowerCase();
    const archHint = (
      (navigator.userAgentData && (navigator.userAgentData.architecture || "")) || ""
    ).toLowerCase();
    if (platformId === "macos") {
      if (archHint.includes("arm")) return "arm64";
      if (archHint.includes("x86")) return "x86_64";
      return "universal";
    }
    if (archHint.includes("arm") || ua.includes("aarch64") || ua.includes("arm64")) {
      return "arm64";
    }
    return "x86_64";
  }

  const COMPAT_REQUIREMENTS = {
    windows_x86_64: "Windows 10 / 11 (64-bit x86_64), WASAPI audio; no separate runtime install needed.",
    linux_x86_64: "Ubuntu 24.04+ / Debian / Fedora-family (64-bit x86_64, glibc 2.39+), PipeWire or ALSA, GTK 3 + PyGObject.",
    macos: "macOS 13 Ventura or newer (Apple Silicon & Intel Universal 2 once Developer ID notarized).",
    ipados: "iPadOS (Apple Silicon iPad) via Apple TestFlight — currently in development.",
  };

  function installInstructionsHtml(platformId, mode, filename) {
    const fn = escapeHtml(filename || "installer");
    if (platformId === "linux_x86_64") {
      return mode === "smart"
        ? `<code>chmod +x ${fn} &amp;&amp; ./${fn}</code> (verifies Ed25519 manifest &amp; downloads components to <code>~/.local/opt/jos-daw</code>)`
        : `<code>chmod +x ${fn} &amp;&amp; ./${fn}</code> (offline per-user install into <code>~/.local/opt/jos-daw</code> &amp; <code>~/.vst3</code>; no root required)`;
    }
    if (platformId === "windows_x86_64") {
      return `Run <code>${fn}</code> (per-user install into <code>%LOCALAPPDATA%\\JOS DAW</code> with SHA-256 verification and uninstall entry).`;
    }
    if (platformId === "macos") {
      return `Open <code>${fn}</code> and drag <strong>JOS DAW.app</strong> to Applications (requires Developer ID notarization for public builds).`;
    }
    return "Distributed via Apple TestFlight once physical-device milestone completes.";
  }

  function detectPlatform() {
    const ua = (navigator.userAgent || "").toLowerCase();
    const plat = ((navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || "").toLowerCase();
    if (/ipad|iphone|ipod/.test(ua) || (plat === "macintel" && navigator.maxTouchPoints > 1)) {
      return "ipados";
    }
    if (plat.includes("win") || ua.includes("windows")) {
      return "windows_x86_64";
    }
    if (plat.includes("mac") || ua.includes("macintosh")) {
      return "macos";
    }
    if (plat.includes("linux") || ua.includes("linux")) {
      return "linux_x86_64";
    }
    return "windows_x86_64";
  }

  function fmtSize(bytes) {
    if (!bytes || bytes <= 0) return "";
    if (bytes >= 1024 * 1024) return (bytes / (1024 * 1024)).toFixed(1) + " MB";
    if (bytes >= 1024) return Math.round(bytes / 1024) + " KB";
    return bytes + " B";
  }

  async function fetchCatalog(overrideUrl) {
    const urls = overrideUrl ? [overrideUrl] : DEFAULT_CATALOG_URLS;
    for (const url of urls) {
      const ctrl = typeof AbortController !== "undefined" ? new AbortController() : null;
      const timer = ctrl ? setTimeout(() => ctrl.abort(), 1500) : null;
      try {
        const resp = await fetch(url, {
          cache: "no-store",
          signal: ctrl ? ctrl.signal : undefined,
        });
        if (resp.ok) {
          return await resp.json();
        }
      } catch (_err) {
        // try next fallback
      } finally {
        if (timer) clearTimeout(timer);
      }
    }
    return null;
  }

  function resolveMacAsset(installers, macArch, mode) {
    const archKeys = {
      universal: [`macos_universal_${mode}`, "macos_universal_offline", `macos_${mode}`, "macos_offline"],
      arm64: [`macos_arm64_${mode}`, "macos_arm64_offline"],
      x86_64: [`macos_x86_64_${mode}`, "macos_x86_64_offline"],
    };
    const candidates = archKeys[macArch] || archKeys.universal;
    for (const k of candidates) {
      if (installers[k]) return installers[k];
    }
    return null;
  }

  function availableMacArchs(installers) {
    const defs = [
      { id: "universal", label: "Universal 2", keys: ["macos_universal_offline", "macos_universal_smart", "macos_offline", "macos_smart"] },
      { id: "arm64", label: "Apple Silicon", keys: ["macos_arm64_offline", "macos_arm64_smart"] },
      { id: "x86_64", label: "Intel x64", keys: ["macos_x86_64_offline", "macos_x86_64_smart"] },
    ];
    return defs.filter((d) => d.keys.some((k) => Boolean(installers[k])));
  }

  function renderWidget(el, catalog) {
    const productId = el.getAttribute("data-product") || "jos-daw";
    const product = catalog && catalog.products && catalog.products[productId];
    if (!product) {
      return;
    }

    const channels = product.channels || {};
    let currentChannel = product.default_channel || "beta";
    if (!channels[currentChannel]) {
      currentChannel = Object.keys(channels)[0] || "beta";
    }
    let currentPlatform = detectPlatform();
    let currentMode = currentPlatform === "windows_x86_64" ? "smart" : "offline";
    let currentMacArch = detectArch("macos");
    const detectedArch = detectArch(currentPlatform);

    const platforms = [
      { id: "windows_x86_64", label: "Windows (x64)" },
      { id: "linux_x86_64", label: "Linux (x64)" },
      { id: "macos", label: "macOS" },
      { id: "ipados", label: "iPadOS" },
    ];

    function draw() {
      const ch = channels[currentChannel] || {};
      const approved = ch.approved_version;
      const installers = ch.installers || {};
      const prevList = ch.previous_approved_versions || [];
      const macArchs = availableMacArchs(installers);
      if (macArchs.length && !macArchs.some((a) => a.id === currentMacArch)) {
        currentMacArch = macArchs[0].id;
      }

      let asset = null;
      let resolvedMode = currentMode;
      if (currentPlatform === "macos") {
        asset = resolveMacAsset(installers, currentMacArch, currentMode);
      } else if (currentPlatform !== "ipados") {
        const modeKey = `${currentPlatform}_${currentMode}`;
        const altMode = currentMode === "smart" ? "offline" : "smart";
        const altKey = `${currentPlatform}_${altMode}`;
        if (installers[modeKey]) {
          asset = installers[modeKey];
          resolvedMode = currentMode;
        } else if (installers[altKey]) {
          asset = installers[altKey];
          resolvedMode = altMode;
        }
      }

      const platLabel = (platforms.find((p) => p.id === currentPlatform) || {}).label || currentPlatform;
      const macMissingNotarization = currentPlatform === "macos" && asset && !isNotarizedMacAsset(asset);
      const hasValidUrl = asset && isSafePublicDownloadUrl(asset.url);
      const hasValidSha256 = Boolean(asset && typeof asset.sha256 === "string" && /^[0-9a-f]{64}$/i.test(asset.sha256.trim()));

      let primaryHtml = "";
      if (currentPlatform === "ipados") {
        primaryHtml = `
          <a class="jos-dl-btn is-disabled" aria-disabled="true" tabindex="-1" href="#ipados-testflight">iPadOS — TestFlight</a>
          <span class="jos-dl-sub">iPadOS builds are distributed natively via Apple TestFlight.</span>
        `;
      } else if (currentPlatform === "macos" && (!approved || !asset || macMissingNotarization)) {
        primaryHtml = `
          <a class="jos-dl-btn is-disabled" aria-disabled="true" tabindex="-1" href="#macos-pending">macOS — Coming Soon</a>
          <span class="jos-dl-sub">Public macOS builds require Developer ID signing, notarization, and final approval.</span>
        `;
      } else if (!approved || !asset) {
        primaryHtml = `
          <a class="jos-dl-btn is-disabled" aria-disabled="true" tabindex="-1" href="/downloads/">Awaiting Final Release Approval</a>
          <span class="jos-dl-sub">Only validated and explicitly approved builds are published to downloads.jibidyos.com.</span>
        `;
      } else if (!hasValidUrl) {
        primaryHtml = `
          <a class="jos-dl-btn is-disabled" aria-disabled="true" tabindex="-1" href="#blocked-url">Download URL Rejected (Safety Check)</a>
          <span class="jos-dl-sub">Public links must use stable HTTPS URLs (expiring CI artifact links are blocked).</span>
        `;
      } else if (!hasValidSha256) {
        primaryHtml = `
          <a class="jos-dl-btn is-disabled" aria-disabled="true" tabindex="-1" href="#invalid-hash">Integrity Checksum Invalid (Blocked)</a>
          <span class="jos-dl-sub">Release asset metadata is missing a valid 64-character SHA-256 digest.</span>
        `;
      } else {
        const sizeTxt = fmtSize(asset.size);
        const modeTxt =
          currentPlatform === "macos"
            ? `${(macArchs.find((a) => a.id === currentMacArch) || { label: "macOS" }).label}`
            : resolvedMode === "smart"
              ? "Smart Installer"
              : "Offline Installer";
        const minOsTxt = asset.min_os_version ? ` · ${escapeHtml(asset.min_os_version)}` : "";
        const signTxt = asset.signing_status ? ` · ${escapeHtml(asset.signing_status)}` : "";
        primaryHtml = `
          <a class="jos-dl-btn" href="${escapeHtml(asset.url)}" download="${escapeHtml(asset.filename)}">
            Download ${escapeHtml(product.name)} for ${escapeHtml(platLabel)}
          </a>
          <span class="jos-dl-sub">${escapeHtml(modeTxt)}${sizeTxt ? " · " + escapeHtml(sizeTxt) : ""} · v${escapeHtml(approved)} (${escapeHtml(currentChannel)})${minOsTxt}${signTxt}</span>
        `;
      }

      const channelOptions = Object.keys(channels)
        .map((c) => `<option value="${escapeHtml(c)}" ${c === currentChannel ? "selected" : ""}>Channel: ${c === "beta" ? "Public Beta" : escapeHtml(c === "stable" ? "Stable" : c)}</option>`)
        .join("");

      const platButtons = platforms
        .map((p) => `<button type="button" class="jos-dl-pill" data-plat="${escapeHtml(p.id)}" aria-pressed="${p.id === currentPlatform}">${escapeHtml(p.label)}</button>`)
        .join("");

      let modeControls = "";
      if (currentPlatform === "windows_x86_64" || currentPlatform === "linux_x86_64") {
        modeControls = `
          <button type="button" class="jos-dl-pill" data-mode="smart" aria-pressed="${currentMode === "smart"}">Smart Installer</button>
          <button type="button" class="jos-dl-pill" data-mode="offline" aria-pressed="${currentMode === "offline"}">Offline Installer</button>
        `;
      } else if (currentPlatform === "macos" && approved && macArchs.length > 0) {
        modeControls = macArchs
          .map((a) => `<button type="button" class="jos-dl-pill" data-mac-arch="${escapeHtml(a.id)}" aria-pressed="${a.id === currentMacArch}">${escapeHtml(a.label)}</button>`)
          .join("");
      }

      let verifyHtml = "";
      const compatText = COMPAT_REQUIREMENTS[currentPlatform] || "";
      const releaseNotesHtml = ch.release_notes
        ? `<div class="jos-dl-notes"><strong>Release notes:</strong> ${escapeHtml(ch.release_notes)}</div>`
        : "";
      const prevHtml = prevList.length
        ? `<div class="jos-dl-links"><span>Rollback / previous approved versions:</span>${prevList
            .filter((p) => isSafePublicDownloadUrl(p.manifest_url))
            .map((p) => `<a href="${escapeHtml(p.manifest_url)}">v${escapeHtml(p.version)} manifest</a>`)
            .join("")}</div>`
        : "";

      if (approved && asset && hasValidUrl && hasValidSha256 && !macMissingNotarization) {
        const installText = installInstructionsHtml(currentPlatform, resolvedMode, asset.filename);
        verifyHtml = `
          <details class="jos-dl-details">
            <summary>Integrity verification, install instructions, manifest &amp; rollback</summary>
            <div>File: <strong>${escapeHtml(asset.filename)}</strong> (${escapeHtml(fmtSize(asset.size))})</div>
            <div>Compatibility: ${escapeHtml(compatText)}</div>
            <div>Install: ${installText}</div>
            <code class="jos-dl-hash">SHA-256: ${escapeHtml(asset.sha256)}</code>
            <div class="jos-dl-links">
              ${ch.manifest_url && isSafePublicDownloadUrl(ch.manifest_url) ? `<a href="${escapeHtml(ch.manifest_url)}">Signed Manifest (JSON)</a>` : ""}
              ${ch.signature_url && isSafePublicDownloadUrl(ch.signature_url) ? `<a href="${escapeHtml(ch.signature_url)}">Ed25519 Signature (.sig)</a>` : ""}
              ${ch.sha256sums_url && isSafePublicDownloadUrl(ch.sha256sums_url) ? `<a href="${escapeHtml(ch.sha256sums_url)}">SHA256SUMS.txt</a>` : ""}
              <a href="/downloads/">All platforms &amp; checksums</a>
            </div>
            ${prevHtml}
          </details>
        `;
      } else {
        verifyHtml = `
          <div class="jos-dl-details">
            ${releaseNotesHtml}
            ${compatText ? `<div><strong>Compatibility (${escapeHtml(platLabel)}):</strong> ${escapeHtml(compatText)}</div>` : ""}
            ${prevHtml}
          </div>
        `;
      }

      el.innerHTML = `
        <div class="jos-dl-top">
          <div>
            <strong>Direct Download · ${escapeHtml(product.name)}</strong>
            <div class="jos-dl-meta">${approved ? `Latest approved ${escapeHtml(currentChannel)}: v${escapeHtml(approved)}` : `No public ${escapeHtml(currentChannel)} build promoted yet`} · Detected arch: ${escapeHtml(detectedArch)}</div>
          </div>
          <div class="jos-dl-controls">
            <select class="jos-dl-select" aria-label="Release channel">${channelOptions}</select>
            ${modeControls}
          </div>
        </div>
        <div class="jos-dl-primary-row">${primaryHtml}</div>
        <div class="jos-dl-platforms" role="group" aria-label="Select operating system">${platButtons}</div>
        ${verifyHtml}
      `;

      const sel = el.querySelector(".jos-dl-select");
      if (sel) {
        sel.addEventListener("change", (e) => {
          currentChannel = e.target.value;
          draw();
        });
      }
      el.querySelectorAll("[data-plat]").forEach((btn) => {
        btn.addEventListener("click", () => {
          currentPlatform = btn.getAttribute("data-plat");
          if (currentPlatform === "linux_x86_64") currentMode = "offline";
          if (currentPlatform === "windows_x86_64") currentMode = "smart";
          if (currentPlatform === "macos") currentMode = "offline";
          draw();
        });
      });
      el.querySelectorAll("[data-mode]").forEach((btn) => {
        btn.addEventListener("click", () => {
          currentMode = btn.getAttribute("data-mode");
          draw();
        });
      });
      el.querySelectorAll("[data-mac-arch]").forEach((btn) => {
        btn.addEventListener("click", () => {
          currentMacArch = btn.getAttribute("data-mac-arch");
          draw();
        });
      });
    }

    draw();
  }

  async function init() {
    const widgets = [...document.querySelectorAll(".jos-download-widget")];
    if (!widgets.length) return;
    const overrideUrl = widgets[0].getAttribute("data-catalog-url");
    const catalog = await fetchCatalog(overrideUrl);
    if (!catalog) return;
    widgets.forEach((w) => renderWidget(w, catalog));
  }

  if (typeof window !== "undefined") {
    window.__JOS_DOWNLOADS_TEST__ = { isSafePublicDownloadUrl, isNotarizedMacAsset, resolveMacAsset };
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
