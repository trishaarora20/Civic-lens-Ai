(() => {
  const mapElement = document.getElementById("issue-location-map");
  if (!mapElement) {
    return;
  }

  const latitudeInput = document.getElementById("latitude");
  const longitudeInput = document.getElementById("longitude");
  const status = document.getElementById("location-picker-status");
  const clearButton = document.getElementById("clear-issue-location");
  if (!latitudeInput || !longitudeInput || !status || !clearButton) {
    return;
  }

  if (!window.L) {
    status.textContent =
      "The map is unavailable. Enter both coordinates manually, or leave them blank.";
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

  let marker = null;
  const removeMarker = () => {
    if (marker) {
      map.removeLayer(marker);
      marker = null;
    }
  };

  const setLocation = (latitude, longitude, updateInputs = true) => {
    const point = L.latLng(latitude, longitude);
    if (!Number.isFinite(point.lat) || !Number.isFinite(point.lng)) {
      return;
    }

    if (updateInputs) {
      latitudeInput.value = point.lat.toFixed(6);
      longitudeInput.value = point.lng.toFixed(6);
    }
    if (marker) {
      marker.setLatLng(point);
    } else {
      marker = L.marker(point, { draggable: true }).addTo(map);
      marker.on("dragend", () => {
        const movedPoint = marker.getLatLng();
        setLocation(movedPoint.lat, movedPoint.lng);
      });
    }
    status.textContent =
      `Selected issue location: ${point.lat.toFixed(6)}, ${point.lng.toFixed(6)}.`;
  };

  const updateFromInputs = () => {
    const rawLatitude = latitudeInput.value.trim();
    const rawLongitude = longitudeInput.value.trim();
    if (!rawLatitude && !rawLongitude) {
      removeMarker();
      status.textContent =
        "No location selected. Click the map or enter both coordinates below.";
      return;
    }

    const latitude = Number(rawLatitude);
    const longitude = Number(rawLongitude);
    if (
      Number.isFinite(latitude) &&
      Number.isFinite(longitude) &&
      latitude >= -90 &&
      latitude <= 90 &&
      longitude >= -180 &&
      longitude <= 180
    ) {
      setLocation(latitude, longitude, false);
      return;
    }

    removeMarker();
    status.textContent =
      "Enter both valid coordinates or select a point on the map.";
  };

  map.on("click", (event) => {
    setLocation(event.latlng.lat, event.latlng.lng);
  });
  latitudeInput.addEventListener("input", updateFromInputs);
  longitudeInput.addEventListener("input", updateFromInputs);
  clearButton.addEventListener("click", () => {
    latitudeInput.value = "";
    longitudeInput.value = "";
    removeMarker();
    status.textContent =
      "No location selected. Click the map or enter both coordinates below.";
  });

  const initialLatitude = latitudeInput.value.trim();
  const initialLongitude = longitudeInput.value.trim();
  if (initialLatitude && initialLongitude) {
    updateFromInputs();
  }
})();
