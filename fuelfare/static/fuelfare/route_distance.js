// Fills in the distance from the driving route once both towns are picked. The
// driver can type over it. If this doesn't work, they type it in themselves.
import { drivingTime } from "./driving_time.js";

const form = document.getElementById("trip-form");
const start = form.elements.start_location;
const destination = form.elements.destination;
const distance = form.elements.distance_km;
const info = document.getElementById("distance-info");
const useRoute = document.getElementById("use-route-distance");

let route = null; // the last route Django sent
let lastRequest = 0;
let timer = null;

const isRouteDistance = () => route && Number(distance.value) === Number(route.km);

function fill() {
  distance.value = route.km;
  showStatus();
}

function showStatus() {
  useRoute.hidden = !route || isRouteDistance();
  if (!route) return;
  useRoute.textContent = `Use ${route.km} km`;
  info.textContent = isRouteDistance()
    ? `About ${drivingTime(route.minutes)} of driving. You can change it.`
    : `The driving route is ${route.km} km.`;
}

async function findRoute() {
  const request = ++lastRequest;
  const query = new URLSearchParams({
    start_location: start.value,
    destination: destination.value,
  });

  let result;
  if (!start.value.trim() || !destination.value.trim()) {
    result = { error: "Pick both towns to fill this in." };
  } else {
    info.textContent = "Looking up the driving route…";
    try {
      result = await (await fetch(`${info.dataset.routeUrl}?${query}`)).json();
    } catch {
      result = { error: "Couldn't look up the distance. Type it in instead." };
    }
  }
  if (request !== lastRequest) return; // a newer lookup has started

  // A distance we filled in belongs to the old towns. One the driver typed stays.
  const replace = !distance.value || isRouteDistance();
  if (result.error) {
    if (replace) distance.value = "";
    route = null;
    info.textContent = result.error;
    showStatus();
    return;
  }
  route = result;
  if (replace) fill();
  else showStatus();
}

function findSoon() {
  clearTimeout(timer);
  timer = setTimeout(findRoute, 600); // wait for the driver to stop typing
}

start.addEventListener("input", findSoon);
destination.addEventListener("input", findSoon);
distance.addEventListener("input", showStatus);
useRoute.addEventListener("click", fill);
findRoute();
