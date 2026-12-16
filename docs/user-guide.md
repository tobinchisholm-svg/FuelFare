# FuelFare — User Guide

A short walkthrough of what a driver can do in FuelFare, what each message means, and who can see what.

The examples use the seeded demo data (see [README → Seed data](../README.md#seed-data)).

---

## Access rules

| Page | Login needed? | Who can see or change it |
|---|---|---|
| Home `/` | No | Everyone. You need to log in to see a trip's results. |
| Add Vehicle `/vehicles/` | Only to save | Everyone (read-only list) |
| Gas Prices `/prices/`, Help `/help/`, Contact `/contact/` | No | Everyone |
| My Garage `/garage/...` | Yes | Only the driver who owns the garage entries |
| Calculate Trip and Saved Trips `/trips/...` | Yes | Only the driver who owns the trips |
| Account `/account/` | Yes | Only you |
| Create account, log in, log out `/accounts/...` | No | Everyone |

- If you aren't logged in, a garage or trip page sends you to **Log in**. After logging in you go back to the page you wanted, or to **Saved Trips**.
- Opening another driver's trip or garage entry (for example by typing its URL) shows **404 Not Found**. FuelFare doesn't reveal that the record exists.
- Anyone can make an account with **Create an account** on the Log In page. The seed command also makes two sample drivers (`sample_driver`, `sample_commuter`).

## 1. Log in

1. Click **Log in** in the top bar.
2. Enter `sample_driver` and the demo password (the `FUELFARE_DEMO_PASSWORD` value from `.env`).
3. The top bar now shows **Account**. **Log Out** is on that page.

## 2. Add a vehicle

1. Go to **My Garage**, then **Add Vehicle**.
2. Pick a **year**, **make**, **model**, then **engine / trim**. Each list only shows what matches the ones before it.
3. The **Vehicle preview** shows its fuel economy and the gas cost per 100 km in your price zone (from your home town or last trip, or Zone 5 if you have neither).
4. Optionally add a nickname and the tank size in litres. The tank size is in the owner's manual. Leave it blank if you don't know.
5. Click **Save to My Garage**.

There are 28,044 gas and diesel vehicles from 1995 to 2026. Electric, plug-in, ethanol and natural gas vehicles aren't included. If yours is missing, click **Enter it yourself** and type in its details. Only you can see a car you typed in.

## 3. Your garage

- **My Garage** shows each car's tank size, number of trips, litres used and total spent, plus totals for all your trips.
- Click a car to see its full details, how far a full tank goes, and every trip you took in it.
- **Edit** changes the nickname or tank size. **Remove** (then confirm) takes a car out of your garage. It doesn't delete any trips.

## 4. Calculate a trip

1. Use the **Trip Calculator** on the home page, or **Calculate Trip** for every option.
2. Fill in:
   - **Vehicle**: one of the cars in your garage
   - **Start location**: start typing and pick a Nova Scotia community from the list (e.g. `Mulgrave, Guysborough County`). You can also type a name yourself, like `Truro`
   - **Destination**: required
   - **Distance (km)**: one way. Fills in by itself from the driving route once you pick both towns. You can type over it, or click **Use … km** to go back
   - **Round trip**: tick to double the distance
   - **People**: at least 1
   - **Starting fuel (L)**: optional; can't be more than the vehicle's tank
   - **Trip date**: on or after **2026-11-06** with the seeded prices
   - **Gas price (¢/L)**: fills in by itself with the zone's maximum price once the vehicle and start location are set. You can type over it, or click **Use zone price** to go back. Blank also means the zone price.
   - **Name** and **description**: optional
3. Click **Calculate Trip**. FuelFare finds the starting zone, uses the newest gas price on or before the trip date, and calculates:
   - litres = total km × combined L/100 km ÷ 100
   - price = the price you typed, or the zone price if you didn't change it
   - cost = litres × price per litre (both rounded to the cent)
4. **Trip Results** opens, showing the cost, distance, litres, price, zone and a map. Nothing is saved until you click **Save Trip**.
   - **Show round-trip cost** and **Change vehicle** work the trip out again. On a saved trip, they only show you the difference. The saved trip doesn't change.
   - **Same trip in your other vehicles** compares the cost in each car in your garage.
5. If FuelFare knows the tank size, it also says if you'll need to stop for gas. It assumes a full tank unless you entered a starting fuel, and keeps 10% of the tank in reserve.

**Worked example (seed data):** a 2015 Honda Civic (7.6 L/100 km) on a 270 km round trip from Port Hawkesbury (NS Zone 5, Regular $1.591/L) uses 41.04 L and costs **$65.29**.

## 5. View, edit and delete trips

- **Saved Trips** lists your trips, newest first. Click one to open it.
- **Edit** changes any field.
  - Changing only the name, description, people or starting fuel keeps the original price and cost.
  - Changing the gas price recalculates the cost for that trip only. Saved gas stops are kept.
  - Changing the route (vehicle, start, destination, distance, round trip or date) **recalculates** the zone, price, litres and cost. A price you typed yourself is kept unless the form replaces it, which happens when the zone or fuel type changes. It also removes any saved gas stops, because they no longer fit the route.
- **Delete**, then **Yes, Delete**, removes the trip and its gas stops. **Cancel** keeps it.

## 6. Other pages

- **Gas Prices** shows the maximum price in every zone this week. Type a town to find its zone.
- **Account** has light and dark mode, your username and email, and your home town and usual car, which fill in new trips. **Reset Password** needs your current password. **Delete my account** also deletes your garage and trips.
- **Contact** saves your message. Whoever runs FuelFare reads it in the admin site under **Contact messages**.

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
