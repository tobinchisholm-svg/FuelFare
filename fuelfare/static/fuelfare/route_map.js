// Draws the start and destination on an OpenStreetMap map. The line is straight,
// because FuelFare doesn't work out the driving route yet.

const { start, end, startName, endName } = JSON.parse(
  document.getElementById("route-data").textContent
);

const map = L.map("route-map", { scrollWheelZoom: false });
map.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  // OpenStreetMap refuses requests that don't say which site they're from.
  referrerPolicy: "strict-origin-when-cross-origin",
}).addTo(map);

function addPin(spot, name, className) {
  const label = document.createElement("span"); // plain text, since a driver typed it
  label.textContent = name;
  L.marker(spot, { icon: L.divIcon({ className: `map-pin ${className}` }), title: name, alt: name })
    .addTo(map)
    .bindPopup(label);
}

L.polyline([start, end], { color: "#D72638", weight: 4, dashArray: "8 8" }).addTo(map);
addPin(start, startName, "start");
addPin(end, endName, "end");
map.fitBounds([start, end], { padding: [40, 40], maxZoom: 13 });
