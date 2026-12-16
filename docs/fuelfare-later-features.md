# FuelFare: features to add later

## Fuel gauge popup (asked for Dec 16, 2026)

**Why:** most people don't know how many litres are in their car. They only know what the fuel gauge shows.

**What it does:**
- A gauge button goes beside "Fuel in your tank" when you enter a trip.
- It opens a popup with a fuel gauge. The driver sets the needle to match the one in their car.
- FuelFare turns that into litres using the car's tank size, and fills in the box.
- Typing the litres still works.

**Chosen design:** Option A, the needle gauge (Tobin picked it Dec 16, 2026). Drag the needle or use the slider under it. Mockups, including dark mode: https://claude.ai/artifact/7nYxZwSpX1iEeqDvNFxVT2

**To decide before building:**
- What to do when the car has no tank size saved. Suggested: ask for it in the popup, since litres can't be worked out without it.

**Good to know:**
- A gauge is only a rough reading, so the litres should say "about".
- The existing rule still applies: starting fuel can't be more than the tank size.

## Split the gas cost (asked for Dec 16, 2026)

**Why:** people often share the cost of gas on a trip.

**What it does:**
- When planning a trip, the driver picks how many people are going.
- On Trip Results, there's a "Split the cost" box to click, like "Show round-trip cost".
- Clicking it shows what each person pays. Clicking it again goes back to the full cost.
- It should work together with round trip and with switching vehicles.

**Good to know:**
- The People box is already on Calculate Trip and saves with the trip (`people_count`). Nothing uses it yet, so this is mostly a change to Trip Results.
- The home page calculator doesn't ask for people, so those trips count as 1 person.
- With 1 person there's nothing to split. Suggested: hide the box.

**Decided:** the driver pays a share too (Tobin, Dec 16, 2026). 4 people including the driver means the cost divided by 4. The People box should say "People (including you)".

**To decide before building:**
- Rounding when it doesn't divide evenly. Suggested: round each share up to the cent, so the gas is always covered.

## Other features for later

- Best place and time to fill up, for the best price. Driving routes are in place, so this can be built on them.
- Phone and tablet pages that follow the Figma designs.
- "Forgot password" by email. FuelFare can't send email yet.
