# FuelFare — User Guide

A short walkthrough of what a driver can do in FuelFare, what each message means, and who can see what.

The examples use the seeded demo data (see [README → Seed data](../README.md#seed-data)).

---

## Access rules

| Page | Login needed? | Who can see or change it |
|---|---|---|
| Home `/` | No | Everyone |
| Find a vehicle `/vehicles/` | No | Everyone (read-only catalogue) |
| My garage `/garage/...` | Yes | Only the driver who owns the garage entries |
| My trips `/trips/...` | Yes | Only the driver who owns the trips |
| Log in / log out `/accounts/...` | No | Everyone |

- If you aren't logged in, a garage or trip page sends you to **Log in**. After logging in you land on **My trips**.
- Opening another driver's trip or garage entry (for example by typing its URL) shows **404 Not Found**. FuelFare doesn't reveal that the record exists.
- There is no sign-up page. Accounts are created by the seed command (`sample_driver`, `sample_commuter`) or by an operator with `createsuperuser`.

## 1. Log in

1. Click **Log in** in the top bar.
2. Enter `sample_driver` and the demo password (the `FUELFARE_DEMO_PASSWORD` value from `.env`).
3. The top bar now shows **Log out**.

## 2. Find a vehicle

1. Click **Find a vehicle**.
2. Pick a **year**, then a **make**, then a **model**. Each list only shows what matches the ones before it. You can also change the **price zone**.
3. The versions that match appear by themselves. If they don't, click **Search**. **Clear** starts over.

Results show each version's cylinders, transmission, fuel type, combined L/100 km and **cost per 100 km**. The cost is the combined rating × the newest gas price for that fuel in the chosen zone. The cheapest is listed first, up to 100 at a time. With no zone picked, FuelFare uses **NS Zone 5**. There are 28,044 gas and diesel vehicles from 1995 to 2026. Electric, plug-in, ethanol and natural gas vehicles aren't included.

## 3. Build your garage

1. On **Find a vehicle**, click **Add to my garage** next to a vehicle.
2. Optionally give it a nickname (e.g. "Daily Civic") and its tank size in litres, then save. The tank size is in the owner's manual. Leave it blank if you don't know.
3. **My garage** lists each vehicle with its tank size, number of trips, litres used and total spent, plus totals for all your trips.
4. Use **Edit** to change the nickname or tank size, or **Remove** (then confirm) to take it out of your garage. Removing a garage entry doesn't delete any trips.

## 4. Plan a trip

1. Click **Plan a trip**.
2. Fill in:
   - **Vehicle**: one of the cars in your garage
   - **Start location**: start typing and pick a Nova Scotia community from the list (e.g. `Mulgrave, Guysborough County`). You can also type a name yourself, like `Truro`
   - **Destination**: required
   - **Distance (km)**: one way
   - **Round trip**: tick to double the distance
   - **People**: at least 1
   - **Starting fuel (L)**: optional; can't be more than the vehicle's tank
   - **Trip date**: on or after **2026-11-06** with the seeded prices
   - **Gas price (¢/L)**: fills in by itself with the zone's maximum price once the vehicle and start location are set. You can type over it, or click **Use zone price** to go back. Blank also means the zone price.
   - **Name** and **description**: optional
3. Click **Save**. FuelFare finds the starting zone, uses the newest gas price on or before the trip date, and calculates:
   - litres = total km × combined L/100 km ÷ 100
   - price = the price you typed, or the zone price if you didn't change it
   - cost = litres × price per litre (both rounded to the cent)
4. The trip detail page opens, showing the route, zone, litres, the price at the time, and the total cost.
5. If FuelFare knows the tank size, it also says if you'll need to stop for gas. It assumes a full tank unless you entered a starting fuel, and keeps 10% of the tank in reserve.

**Worked example (seed data):** a 2015 Honda Civic (7.6 L/100 km) on a 270 km round trip from Port Hawkesbury (NS Zone 5, Regular $1.591/L) uses 41.04 L and costs **$65.29**.

## 5. View, edit and delete trips

- **My trips** lists your trips, newest first. Click one to open it.
- **Edit** changes any field.
  - Changing only the name, description, people or starting fuel keeps the original price and cost.
  - Changing the gas price recalculates the cost for that trip only. Saved gas stops are kept.
  - Changing the route (vehicle, start, destination, distance, round trip or date) **recalculates** the zone, price, litres and cost. A price you typed yourself is kept unless the form replaces it, which happens when the zone or fuel type changes. It also removes any saved gas stops, because they no longer fit the route.
- **Delete**, then **Confirm**, removes the trip and its gas stops. **Cancel** returns to the trip.

## Validation messages

| Message | When it appears | What to do |
|---|---|---|
| *This field is required.* | A required field (start, destination, distance, date, vehicle) is empty | Fill it in |
| *FuelFare doesn't have a price zone for that location yet. Pick a place from the list.* | The start location isn't a known community, or a county that's all in one zone | Pick a place from the list |
| *There's more than one Middleton. Add the county: ...* | The name is used in more than one price zone | Pick the one with the right county |
| *No gas price for this zone and fuel type on that date.* | There's no price for the zone and fuel on or before the trip date | Pick a later date (2026-11-06 or after with the seed) |
| *Starting fuel can't be more than the 2015 Honda Civic 1.8L's 50.0 L tank.* | Starting fuel is more than the vehicle's tank size | Enter a smaller amount, or leave it blank |
| *Distance must be above 0.* / *A trip needs at least 1 person.* | Distance is 0 or less, or people is below 1 | Correct the value. The form or the database constraint may reject it first, with similar wording. |
| *Enter the price in cents per litre, like 156.6.* | The gas price is below 50 or above 400 | Enter cents, not dollars |
| *This vehicle is already in your garage.* | Adding a vehicle you've already saved | Use the existing garage entry |
| *Select a valid choice...* (search) | A search filter value isn't in the catalogue | Choose from the list. The results stay empty instead of widening the search. |
| *Please enter a correct username and password...* | Wrong login | Check the username and the demo password in `.env` |

Every rejected action saves nothing. The page shows the message, and your data stays as it was.
