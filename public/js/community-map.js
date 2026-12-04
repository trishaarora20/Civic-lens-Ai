(() => {
  const mapElement = document.getElementById("community-issue-map");
  if (!mapElement) {
    return;
  }

  const status = document.getElementById("community-map-status");
  if (!window.L) {
    if (status) {
      status.textContent = "The community map is unavailable right now.";
    }
    return;
  }

  const map = L.map(mapElement, { scrollWheelZoom: false }).setView(
    [
      Number(mapElement.dataset.centerLatitude),
      Number(mapElement.dataset.centerLongitude),
    ],
    Number(mapElement.dataset.defaultZoom),
  );
  L.tileLayer(mapElement.dataset.tileUrl, {
    attribution: mapElement.dataset.tileAttribution,
    maxZoom: 19,
  }).addTo(map);

  const reports = JSON.parse(mapElement.dataset.reports);
  reports.forEach((report) => {
    const popup = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = report.title;
    const metadata = document.createElement("p");
    metadata.textContent =
      `${report.category} · ${report.status} · ${report.location}`;
    const link = document.createElement("a");
    link.href = report.url;
    link.textContent = "View report";
    popup.append(title, metadata, link);

    L.marker([report.latitude, report.longitude])
      .addTo(map)
      .bindPopup(popup);
  });
})();
