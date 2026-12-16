// Draws the trip on an OpenStreetMap map: the roads if there's a driving route, or a
// dashed straight line if there isn't.
import { drivingTime } from "./driving_time.js";

const { start, end, startName, endName, url, km } = JSON.parse(
  document.getElementById("route-data").textContent
);

const map = L.map("route-map", { scrollWheelZoom: false });
map.attributionControl.setPrefix('<a href="https://leafletjs.com">Leaflet</a>');
L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
  maxZoom: 19,
  attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>' +
    ' (<a href="https://www.openstreetmap.org/fixthemap">fix the map</a>)',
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

function show(line) {
  map.fitBounds(line, { padding: [40, 40], maxZoom: 13 });
}

async function drawRoute() {
  let route = {};
  try {
    route = await (await fetch(url)).json();
  } catch {
    // No connection, so it gets the straight line.
  }
  if (!route.line) {
    L.polyline([start, end], { color: "#D72638", weight: 4, dashArray: "8 8" }).addTo(map);
    return;
  }
  L.polyline(route.line, { color: "#D72638", weight: 5 }).addTo(map);
  show(route.line);
  map.attributionControl.addAttribution(
    'Route: <a href="https://routing.openstreetmap.de/about.html">OSRM, FOSSGIS</a>'
  );
  const different = Math.abs(route.km - km) >= 1 ? ` Your trip uses ${km} km.` : "";
  document.getElementById("route-note").textContent =
    `Driving route: ${route.km} km, about ${drivingTime(route.minutes)} each way.${different}`;
}

addPin(start, startName, "start");
addPin(end, endName, "end");
show([start, end]);
drawRoute();
