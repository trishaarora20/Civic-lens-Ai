(() => {
  const mapElement = document.getElementById("officer-issue-map");
  if (!mapElement) {
    return;
  }

  const status = document.getElementById("officer-map-status");
  if (!window.L) {
    if (status) {
      status.textContent = "The officer map is unavailable right now.";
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
  const markers = [];
  reports.forEach((report) => {
    const popup = document.createElement("div");
    const title = document.createElement("strong");
    title.textContent = `#${report.id} · ${report.title}`;
    const metadata = document.createElement("p");
    metadata.textContent =
      `${report.category} · ${report.severity} · ${report.status} · ${report.location} · ${report.submitted}`;
    const link = document.createElement("a");
    link.href = report.url;
    link.textContent = mapElement.dataset.linkLabel || "Review report";
    popup.append(title, metadata, link);

    const marker = L.marker([report.latitude, report.longitude])
      .addTo(map)
      .bindPopup(popup);
    markers.push(marker);
  });

  if (markers.length === 1) {
    map.setView(markers[0].getLatLng(), Math.max(map.getZoom(), 14));
  } else if (markers.length > 1) {
    map.fitBounds(L.featureGroup(markers).getBounds().pad(0.12), { maxZoom: 16 });
  }
})();
