// Fills in the gas price on the trip form from the start location's zone.
// The driver can type over it. If this script doesn't run, a blank price
// still saves with the zone price, because Django works it out again.

const form = document.getElementById("trip-form");
const start = form.elements.start_location;
const vehicle = form.elements.vehicle;
const tripDate = form.elements.trip_date;
const price = form.elements.price_cents;
const autoPrice = form.elements.auto_price_cents; // hidden: the price we filled in
const info = document.getElementById("price-info");
const warning = document.getElementById("price-warning");
const zoneButton = document.getElementById("use-zone-price");
const priceCard = document.getElementById("price-card"); // not on the home page

// What the card said before a town was picked, to go back to.
const cardLines = priceCard ? [...priceCard.querySelectorAll("p")] : [];
const cardStart = cardLines.map((line) => [line.textContent, line.hidden]);

let zonePrice = null; // the last price Django sent
let lastRequest = 0;
let timer = null;

// True when the driver typed their own price.
function isCustom() {
  return price.value !== "" && price.value !== autoPrice.value;
}

function fillZonePrice() {
  price.value = zonePrice.max_cents;
  autoPrice.value = zonePrice.max_cents;
}

// Update the messages and button to match what's in the price box.
function showStatus(note = "") {
  warning.textContent = note;
  zoneButton.hidden = !(zonePrice && isCustom());
  if (!zonePrice) return;

  const { fuel_type, min_cents, max_cents, week_start } = zonePrice;
  const zone = zonePrice.zone.replace("NS ", "");
  info.textContent = isCustom()
    ? `The ${zone} price is ${max_cents}¢/L.`
    : `Filled in for ${zone}. You can change it.`;
  if (priceCard) {
    const range = min_cents ? `${min_cents} to ${max_cents}¢/L` : `Up to ${max_cents}¢/L`;
    const bigPrice = priceCard.querySelector(".big-price");
    bigPrice.textContent = `${max_cents}¢/L`;
    bigPrice.hidden = false;
    priceCard.querySelector("#zone-name").textContent = `${zone} ${fuel_type} · ${range}`;
    priceCard.querySelector("#price-week").textContent = `For the week of ${week_start}`;
  }

  const typed = Number(price.value);
  const outside = typed > Number(max_cents) || (min_cents && typed < Number(min_cents));
  if (isCustom() && outside) {
    warning.textContent =
      `${note} ${price.value}¢/L is outside the ${zone} range. You can still use it.`.trim();
  }
}

// Ask Django for the price. keepPrice leaves the box alone and only shows the range.
async function loadPrice(keepPrice = false) {
  const request = ++lastRequest;
  if (!start.value.trim() || !vehicle.value) {
    noPrice("Pick a vehicle and start location to fill in the gas price.", keepPrice);
    return;
  }

  const query = new URLSearchParams({
    start_location: start.value,
    vehicle: vehicle.value,
    trip_date: tripDate.value,
  });

  let result;
  try {
    const response = await fetch(`${form.dataset.priceUrl}?${query}`);
    result = await response.json();
  } catch {
    result = { error: "Couldn't look up the gas price. Leave it blank to use the zone price." };
  }
  if (request !== lastRequest) return; // a newer lookup has started

  if (result.error) {
    noPrice(result.error, keepPrice);
    return;
  }

  const old = zonePrice;
  zonePrice = result;
  let note = "";
  if (!keepPrice) {
    const samePump = old && old.zone === result.zone && old.fuel_type === result.fuel_type;
    if (!isCustom()) {
      fillZonePrice();
    } else if (old && !samePump) {
      note = `Your price of ${price.value}¢/L was replaced because the zone or fuel type changed.`;
      fillZonePrice();
    }
  }
  showStatus(note);
}

// No zone price: clear a price we filled in, but keep one the driver typed.
function noPrice(message, keepPrice) {
  if (!keepPrice && !isCustom()) {
    price.value = "";
    autoPrice.value = "";
  }
  info.textContent = message;
  warning.textContent = "";
  zoneButton.hidden = true;
  if (!keepPrice && !isCustom()) zonePrice = null;
  cardLines.forEach((line, i) => {
    [line.textContent, line.hidden] = cardStart[i];
  });
}

// Show the details of the car that's picked.
function showCar() {
  document.querySelectorAll("[data-car]").forEach((card) => {
    card.hidden = card.dataset.car !== vehicle.value;
  });
}

function loadSoon() {
  clearTimeout(timer);
  timer = setTimeout(loadPrice, 400); // wait for the driver to stop typing
}

start.addEventListener("input", loadSoon);
vehicle.addEventListener("change", () => {
  showCar();
  loadPrice();
});
tripDate.addEventListener("change", () => loadPrice());
price.addEventListener("input", () => showStatus());
zoneButton.addEventListener("click", () => {
  fillZonePrice();
  showStatus();
});

showCar();
// A saved trip, or a form that came back with errors, keeps the price it has.
loadPrice(price.value !== "");
