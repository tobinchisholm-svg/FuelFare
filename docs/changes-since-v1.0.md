# Changes since v1.0

v1.0 was released on December 14, 2026 (tag `v1.0.0`, image `fuelfare:1.0`). Everything below was added after it and isn't in that image. To run the newest version, follow [Start here](../README.md#start-here).

| Area | What was added |
|---|---|
| Gas prices | Read from the Nova Scotia Energy Board's weekly PDF, and checked every 3 hours by the `prices` service. The price fills in from the start town's zone, and drivers can change it. |
| Places | 2,848 Nova Scotia communities, each with its price zone |
| Vehicles | 28,044 gas and diesel vehicles from Natural Resources Canada, 1995 to 2026, and a page for a car that isn't in the list |
| Trips | Results before saving, round-trip and other-car comparisons, tank size, and gas stop advice |
| Map | Driving distance and roads from OpenStreetMap data |
| Design | Every desktop page rebuilt from the Figma design, with light and dark mode |
| Accounts | Create account, account settings, password reset and account deletion |
| New pages | Gas Prices, a page for each car, Help, and Contact |

## Database migrations

| Migration | What it does |
|---|---|
| `0003_gas_price_min_and_trip_price_source` | Minimum gas prices, and whether a trip used the zone's price or the driver's |
| `0004_garage_tank_litres` | A tank size for each garage car |
| `0005_design_pages` | Cars drivers type in, map positions for places, and contact messages |
| `0006_driver_settings` | Theme, home town and usual car |
| `0007_driving_route` | Saved driving routes |

## Tests

The suite grew from 15 tests to 103. Run it with `docker compose exec web python manage.py test`.

## Data and tools used

- Gas prices: Nova Scotia Energy Board
- Vehicle ratings and place names: Government of Canada, Open Government Licence – Canada
- Map: OpenStreetMap contributors. Routes: OSRM, run by FOSSGIS
- Leaflet (map) and Inter (font). Their licences are in `fuelfare/static/fuelfare/vendor/`
