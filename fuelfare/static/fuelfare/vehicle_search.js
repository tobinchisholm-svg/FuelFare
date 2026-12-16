// Updates the make and model lists, and the results, as soon as the driver picks
// something. If this script doesn't run, the Search button does the same thing.

const searchForm = document.getElementById("vehicle-search");
const results = document.getElementById("results");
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
    results.textContent = "The search didn't work. Press Search to try again.";
    return;
  }
  if (request !== latestSearch) return; // the driver has already picked something else

  for (const name of ["make", "model"]) {
    const fresh = page.querySelector(`[name=${name}]`);
    const select = searchForm.elements[name];
    const value = fresh.value;
    select.replaceChildren(...fresh.children);
    select.value = value;
  }
  results.innerHTML = page.getElementById("results").innerHTML;
  history.replaceState(null, "", url); // so Back returns to the same search
}

searchForm.addEventListener("change", search);
