// Extras for Chrome and Edge, which let a page style open lists: the calendar under
// a date box, and the garage links at the bottom of the vehicle list. Other
// browsers keep their own calendar and list.

const canStyle = CSS.supports("appearance", "base-select");

function addGarageLinks(select) {
  const links = [["Add a new vehicle", select.dataset.addUrl, "add"],
                 ["Manage My Garage", select.dataset.garageUrl, "add manage"]];
  select.append(document.createElement("hr"));
  for (const [text, url, className] of links) {
    const option = new Option(text, "");
    option.className = className;
    option.dataset.url = url;
    select.append(option);
  }
  select.addEventListener("change", (event) => {
    const { url } = select.selectedOptions[0].dataset;
    if (!url) return;
    event.stopImmediatePropagation(); // it isn't a car, so don't look up a gas price
    location.href = url;
  });
}

function addCalendar(input) {
  const box = input.closest(".box");
  box.classList.add("has-calendar");
  const button = document.createElement("button");
  button.type = "button";
  button.className = "calendar-button";
  button.setAttribute("aria-label", "Pick a date");
  button.setAttribute("aria-expanded", "false");
  const calendar = document.createElement("div");
  calendar.className = "panel calendar";
  calendar.setAttribute("role", "group");
  calendar.setAttribute("aria-label", "Calendar");
  calendar.hidden = true;
  box.append(button, calendar);
  let month; // the first day of the month on screen

  const isoDate = (date) =>
    [date.getFullYear(), date.getMonth() + 1, date.getDate()]
      .map((part) => String(part).padStart(2, "0")).join("-");

  function makeButton(text, label, onClick) {
    const made = document.createElement("button");
    made.type = "button";
    made.textContent = text;
    if (label) made.setAttribute("aria-label", label);
    made.addEventListener("click", onClick);
    return made;
  }

  function move(months) {
    month = new Date(month.getFullYear(), month.getMonth() + months, 1);
    draw();
    calendar.querySelectorAll("header button")[months < 0 ? 0 : 1].focus();
  }

  function close(focus = true) {
    calendar.hidden = true;
    button.setAttribute("aria-expanded", "false");
    if (focus) button.focus();
  }

  function draw() {
    const header = document.createElement("header");
    const name = document.createElement("span");
    name.setAttribute("aria-live", "polite");
    name.textContent = month.toLocaleDateString("en-CA", { month: "long", year: "numeric" });
    header.append(makeButton("‹", "Previous month", () => move(-1)), name,
                  makeButton("›", "Next month", () => move(1)));

    const days = document.createElement("div");
    days.className = "days";
    for (const day of ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"]) {
      const heading = document.createElement("span");
      heading.textContent = day;
      days.append(heading);
    }
    const count = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
    for (let day = 1; day <= count; day++) {
      const date = new Date(month.getFullYear(), month.getMonth(), day);
      const value = isoDate(date);
      const label = date.toLocaleDateString("en-CA", { dateStyle: "full" });
      const cell = makeButton(day, label, () => {
        input.value = value;
        input.dispatchEvent(new Event("change", { bubbles: true }));
        close();
      });
      cell.setAttribute("aria-pressed", value === input.value);
      if (day === 1) cell.style.gridColumnStart = date.getDay() + 1;
      days.append(cell);
    }
    calendar.replaceChildren(header, days);
  }

  button.addEventListener("click", () => {
    if (!calendar.hidden) return close();
    const picked = input.value ? new Date(`${input.value}T00:00`) : new Date();
    month = new Date(picked.getFullYear(), picked.getMonth(), 1);
    draw();
    calendar.hidden = false;
    button.setAttribute("aria-expanded", "true");
    (calendar.querySelector('[aria-pressed="true"]') || calendar.querySelector("button")).focus();
  });
  box.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !calendar.hidden) close();
  });
  document.addEventListener("click", (event) => {
    // composedPath, because redrawing removes the button that was clicked
    if (!calendar.hidden && !event.composedPath().includes(box)) close(false);
  });
}

if (canStyle) {
  document.querySelectorAll("select[data-add-url]").forEach(addGarageLinks);
  document.querySelectorAll('input[type="date"]').forEach(addCalendar);
}
