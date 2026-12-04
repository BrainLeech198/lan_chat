(() => {
  const repository = "BrainLeech198/lan_chat";
  const releasesPage = `https://github.com/${repository}/releases/latest`;
  const versionNodes = [
    document.querySelector("#latest-version"),
    document.querySelector("#footer-version"),
  ];
  const assetsByPlatform = {
    windows: (assets) =>
      assets.find((asset) => /-Setup-x64\.exe$/i.test(asset.name)),
    android: (assets) =>
      assets.find((asset) => /-android-arm64\.apk$/i.test(asset.name)),
    "linux-deb": (assets) =>
      assets.find((asset) => /-linux-amd64\.deb$/i.test(asset.name)),
    "linux-tar": (assets) =>
      assets.find((asset) => /-linux-amd64\.tar\.gz$/i.test(asset.name)),
    macos: (assets) =>
      assets.find((asset) => /-macos-arm64\.dmg$/i.test(asset.name)),
  };

  document.querySelectorAll("[data-asset]").forEach((link) => {
    link.href = releasesPage;
  });

  fetch(`https://api.github.com/repos/${repository}/releases/latest`, {
    headers: { Accept: "application/vnd.github+json" },
  })
    .then((response) => {
      if (!response.ok) throw new Error("GitHub release lookup failed");
      return response.json();
    })
    .then((release) => {
      if (!release.tag_name || !Array.isArray(release.assets)) return;
      versionNodes.forEach((node) => {
        if (node) node.textContent = release.tag_name;
      });
      document.querySelectorAll("[data-asset]").forEach((link) => {
        const findAsset = assetsByPlatform[link.dataset.asset];
        const asset = findAsset?.(release.assets);
        if (asset?.browser_download_url) link.href = asset.browser_download_url;
      });
    })
    .catch(() => {
      // Direct links remain on the latest-release page if API access is unavailable.
    });
})();
