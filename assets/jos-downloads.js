/* Reusable direct-download client for jibidyos.com product pages and /downloads/ */
(() => {
  const DEFAULT_CATALOG_URLS = [
    "https://downloads.jibidyos.com/catalog.json",
    "/downloads/catalog.json",
  ];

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
      try {
        const resp = await fetch(url, { cache: "no-store" });
        if (resp.ok) {
          return await resp.json();
        }
      } catch (_err) {
        // try next fallback
      }
    }
    return null;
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
    if (currentPlatform === "macos" || currentPlatform === "ipados") {
      // Keep detected platform selected so user sees honest status, with manual switch to desktop targets
    }
    let currentMode = currentPlatform === "windows_x86_64" ? "smart" : "offline";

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

      const modeKey = `${currentPlatform}_${currentMode}`;
      const altKey = `${currentPlatform}_${currentMode === "smart" ? "offline" : "smart"}`;
      const asset = installers[modeKey] || installers[altKey] || null;
      const platLabel = (platforms.find((p) => p.id === currentPlatform) || {}).label || currentPlatform;

      let primaryHtml = "";
      if (currentPlatform === "macos") {
        primaryHtml = `
          <a class="jos-dl-btn is-disabled" aria-disabled="true" href="#macos-pending">macOS — Coming Soon</a>
          <span class="jos-dl-sub">macOS Universal builds are planned after desktop beta validation.</span>
        `;
      } else if (currentPlatform === "ipados") {
        primaryHtml = `
          <a class="jos-dl-btn is-disabled" aria-disabled="true" href="#ipados-testflight">iPadOS — TestFlight</a>
          <span class="jos-dl-sub">iPadOS builds are distributed natively via Apple TestFlight.</span>
        `;
      } else if (!approved || !asset) {
        primaryHtml = `
          <a class="jos-dl-btn is-disabled" aria-disabled="true" href="/downloads/">Awaiting Final Release Approval</a>
          <span class="jos-dl-sub">Only validated and explicitly approved builds are published to downloads.jibidyos.com.</span>
        `;
      } else {
        const sizeTxt = fmtSize(asset.size);
        const modeTxt = currentMode === "smart" ? "Smart Installer" : "Offline Installer";
        primaryHtml = `
          <a class="jos-dl-btn" href="${asset.url}" download="${asset.filename}">
            Download ${product.name} for ${platLabel}
          </a>
          <span class="jos-dl-sub">${modeTxt}${sizeTxt ? " · " + sizeTxt : ""} · v${approved} (${currentChannel})</span>
        `;
      }

      const channelOptions = Object.keys(channels)
        .map((c) => `<option value="${c}" ${c === currentChannel ? "selected" : ""}>Channel: ${c === "beta" ? "Public Beta" : "Stable"}</option>`)
        .join("");

      const platButtons = platforms
        .map((p) => `<button type="button" class="jos-dl-pill" data-plat="${p.id}" aria-pressed="${p.id === currentPlatform}">${p.label}</button>`)
        .join("");

      const modeControls =
        currentPlatform === "windows_x86_64" || currentPlatform === "linux_x86_64"
          ? `
            <button type="button" class="jos-dl-pill" data-mode="smart" aria-pressed="${currentMode === "smart"}">Smart Installer</button>
            <button type="button" class="jos-dl-pill" data-mode="offline" aria-pressed="${currentMode === "offline"}">Offline Installer</button>
          `
          : "";

      let verifyHtml = "";
      if (approved && asset) {
        const prevHtml = prevList.length
          ? `<div class="jos-dl-links"><span>Previous approved versions:</span>${prevList
              .map((p) => `<a href="${p.manifest_url}">v${p.version} manifest</a>`)
              .join("")}</div>`
          : "";
        verifyHtml = `
          <details class="jos-dl-details">
            <summary>Integrity verification, manifest &amp; rollback</summary>
            <div>File: <strong>${asset.filename}</strong> (${fmtSize(asset.size)})</div>
            <code class="jos-dl-hash">SHA-256: ${asset.sha256}</code>
            <div class="jos-dl-links">
              ${ch.manifest_url ? `<a href="${ch.manifest_url}">Signed Manifest (JSON)</a>` : ""}
              ${ch.signature_url ? `<a href="${ch.signature_url}">Ed25519 Signature (.sig)</a>` : ""}
              ${ch.sha256sums_url ? `<a href="${ch.sha256sums_url}">SHA256SUMS.txt</a>` : ""}
              <a href="/downloads/">All platforms &amp; checksums</a>
            </div>
            ${prevHtml}
          </details>
        `;
      }

      el.innerHTML = `
        <div class="jos-dl-top">
          <div>
            <strong>Direct Download · ${product.name}</strong>
            <div class="jos-dl-meta">${approved ? `Latest approved ${currentChannel}: v${approved}` : `No public ${currentChannel} build promoted yet`}</div>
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
          draw();
        });
      });
      el.querySelectorAll("[data-mode]").forEach((btn) => {
        btn.addEventListener("click", () => {
          currentMode = btn.getAttribute("data-mode");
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

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", init);
  } else {
    init();
  }
})();
