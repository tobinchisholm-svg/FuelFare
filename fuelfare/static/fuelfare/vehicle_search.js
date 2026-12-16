// Updates the next list and the preview as soon as the driver picks something.
// If this script doesn't run, the Next button does the same thing.

const searchForm = document.getElementById("vehicle-search");
const message = document.getElementById("search-message");
let latestSearch = 0;

async function search() {
  const request = ++latestSearch;
  const url = `${location.pathname}?${new URLSearchParams(new FormData(searchForm))}`;
  let page;
  try {
    const response = await fetch(url);
    if (!response.ok) throw new Error(response.status);
    page = new DOMParser().parseFromString(await response.text(), "text/html");
  } catch {
    message.textContent = "The list didn't load. Check your connection and pick again.";
    return;
  }
  if (request !== latestSearch) return; // the driver has already picked something else

  message.textContent = "";
  for (const name of ["make", "model", "engine"]) {
    const fresh = page.querySelector(`[name=${name}]`);
    const select = searchForm.elements[name];
    const value = fresh.value;
    select.replaceChildren(...fresh.children);
    select.value = value;
    select.disabled = fresh.disabled;
    select.closest(".field").classList.toggle("locked", fresh.disabled);
  }
  for (const id of ["preview", "save-car"]) {
    document.getElementById(id).innerHTML = page.getElementById(id).innerHTML;
  }
  history.replaceState(null, "", url); // so Back returns to the same car
}

searchForm.addEventListener("change", search);
