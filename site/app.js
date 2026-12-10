(() => {
  const repository = "BrainLeech198/lan_chat";
  const versionNodes = [
    document.querySelector("#latest-version"),
    document.querySelector("#footer-version"),
  ];
  const assetsByPlatform = {
    windows: (assets) =>
      assets.find((asset) => /-Setup-x64\.exe$/i.test(asset.name)),
    android: (assets) =>
      assets.find((asset) => /-android-arm64\.apk$/i.test(asset.name)),
    "android-x86_64": (assets) =>
      assets.find((asset) => /-android-x86_64\.apk$/i.test(asset.name)),
    "linux-deb": (assets) =>
      assets.find((asset) => /-linux-amd64\.deb$/i.test(asset.name)),
    "linux-tar": (assets) =>
      assets.find((asset) => /-linux-amd64\.tar\.gz$/i.test(asset.name)),
    macos: (assets) =>
      assets.find((asset) => /-macos-arm64\.dmg$/i.test(asset.name)),
  };

  const downloadLinks = [...document.querySelectorAll("[data-asset]")];
  const downloadStatus = document.querySelector("#download-status");
  const latestRelease = fetch(
    `https://api.github.com/repos/${repository}/releases/latest`,
    {
      headers: { Accept: "application/vnd.github+json" },
    },
  )
    .then((response) => {
      if (!response.ok) throw new Error("GitHub release lookup failed");
      return response.json();
    })
    .then((release) => {
      if (!release.tag_name || !Array.isArray(release.assets)) {
        throw new Error("Latest release has no downloadable assets");
      }
      versionNodes.forEach((node) => {
        if (node) node.textContent = release.tag_name;
      });
      return release;
    });

  function assetUrl(link, release) {
    const findAsset = assetsByPlatform[link.dataset.asset];
    const asset = findAsset?.(release.assets);
    if (!asset?.browser_download_url) {
      throw new Error(`No release asset for ${link.dataset.asset}`);
    }
    return asset.browser_download_url;
  }

  function showDownloadError() {
    if (downloadStatus) downloadStatus.hidden = false;
  }

  downloadLinks.forEach((link) => {
    link.addEventListener("click", async (event) => {
      if (link.dataset.downloadUrl) return;
      event.preventDefault();
      if (link.dataset.pending === "true") return;

      link.dataset.pending = "true";
      link.setAttribute("aria-busy", "true");
      try {
        const release = await latestRelease;
        const url = assetUrl(link, release);
        link.href = url;
        link.dataset.downloadUrl = url;
        window.location.assign(url);
      } catch {
        showDownloadError();
      } finally {
        delete link.dataset.pending;
        link.removeAttribute("aria-busy");
      }
    });
  });

  latestRelease
    .then((release) => {
      downloadLinks.forEach((link) => {
        try {
          const url = assetUrl(link, release);
          link.href = url;
          link.dataset.downloadUrl = url;
        } catch {
          showDownloadError();
        }
      });
    })
    .catch(showDownloadError);
})();
