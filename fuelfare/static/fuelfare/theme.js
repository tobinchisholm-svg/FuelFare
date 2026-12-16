// Changes the colours as soon as one is picked, and saves the choice. If this
// script doesn't run, there's a button that does the same thing.

const themeForm = document.getElementById("theme-form");
const themeMessage = document.getElementById("theme-message");

themeForm.addEventListener("change", async () => {
  const old = document.documentElement.dataset.theme;
  document.documentElement.dataset.theme = themeForm.elements.theme.value;
  themeMessage.hidden = true;
  try {
    const response = await fetch(themeForm.action, {
      method: "POST",
      body: new FormData(themeForm),
    });
    if (!response.ok) throw new Error(response.status);
  } catch {
    document.documentElement.dataset.theme = old;
    themeForm.elements.theme.value = old;
    themeMessage.textContent = "That didn't save. Check your connection and try again.";
    themeMessage.hidden = false;
  }
});
