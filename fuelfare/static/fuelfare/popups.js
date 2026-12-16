// Opens "Are you sure?" pages as a popup. If this script doesn't run, the link
// opens the page instead.

const popup = document.createElement("dialog");
popup.setAttribute("aria-labelledby", "popup-title");
document.body.append(popup);

document.addEventListener("click", async (event) => {
  const link = event.target.closest("a[data-popup]");
  if (!link || event.ctrlKey || event.metaKey || event.shiftKey) return;
  event.preventDefault();
  try {
    const response = await fetch(link.href);
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    const card = page.querySelector(".dialog-card");
    card.querySelector("form").action = link.href;
    popup.replaceChildren(card);
    popup.showModal();
  } catch {
    location.href = link.href;
  }
});

popup.addEventListener("click", (event) => {
  // Cancel, or a click on the dark background
  if (event.target === popup || event.target.closest("[data-cancel]")) {
    event.preventDefault();
    popup.close();
  }
});
