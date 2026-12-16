// Shows matching towns under the From, To, and Town boxes as the driver types.
// If this script doesn't run, the browser's own list of suggestions is used.

const simplify = (text) =>
  text.normalize("NFKD").toLowerCase().replace(/[^a-z0-9]/g, "");

const places = [...document.querySelectorAll("#places option")].map((option) => {
  const [town, county] = option.value.split(", ");
  return { value: option.value, town, county, key: simplify(option.value) };
});

function addSuggestions(input) {
  const list = document.createElement("ul");
  list.id = `${input.id}_suggestions`;
  list.className = "panel suggestions";
  list.setAttribute("role", "listbox");
  list.setAttribute("aria-label", "Matching towns");
  list.hidden = true;
  input.closest(".box").append(list);

  input.removeAttribute("list"); // replaces the browser's own list
  input.setAttribute("role", "combobox");
  input.setAttribute("aria-autocomplete", "list");
  input.setAttribute("aria-controls", list.id);
  let active = -1;

  function close() {
    list.hidden = true;
    active = -1;
    input.setAttribute("aria-expanded", "false");
    input.removeAttribute("aria-activedescendant");
  }

  function highlight(index) {
    active = index;
    [...list.children].forEach((item, i) => item.setAttribute("aria-selected", i === index));
    input.setAttribute("aria-activedescendant", list.children[index].id);
  }

  function pick(item) {
    input.value = item.dataset.value;
    close();
    input.dispatchEvent(new Event("input", { bubbles: true })); // updates the gas price
    close();
  }

  function show() {
    const typed = simplify(input.value);
    const matches = typed ? places.filter((place) => place.key.startsWith(typed)).slice(0, 6) : [];
    if (!matches.length || matches.some((place) => place.value === input.value)) return close();
    list.replaceChildren(...matches.map((place, i) => {
      const item = document.createElement("li");
      item.id = `${list.id}_${i}`;
      item.dataset.value = place.value;
      item.setAttribute("role", "option");
      item.append(place.town);
      const county = document.createElement("span");
      county.textContent = place.county;
      item.append(county);
      return item;
    }));
    list.hidden = false;
    input.setAttribute("aria-expanded", "true");
    highlight(0);
  }

  close();
  input.addEventListener("input", show);
  input.addEventListener("blur", close);
  input.addEventListener("keydown", (event) => {
    if (list.hidden) return;
    const last = list.children.length - 1;
    if (event.key === "ArrowDown") highlight(active === last ? 0 : active + 1);
    else if (event.key === "ArrowUp") highlight(active <= 0 ? last : active - 1);
    else if (event.key === "Enter") pick(list.children[active]);
    else if (event.key === "Escape") close();
    else return;
    event.preventDefault();
  });
  // mousedown, because the box loses focus before a click finishes
  list.addEventListener("mousedown", (event) => {
    event.preventDefault();
    const item = event.target.closest("li");
    if (item) pick(item);
  });
}

document.querySelectorAll('input[list="places"]').forEach(addSuggestions);
