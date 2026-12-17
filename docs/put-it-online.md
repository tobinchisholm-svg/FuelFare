# Put FuelFare online

FuelFare can run on [Render](https://render.com) for free. The setup is in [render.yaml](../render.yaml).

1. Push everything to `main`.
2. Sign in to https://dashboard.render.com with GitHub.
3. Click **New**, then **Blueprint**, and pick this repo.
4. Type a password for `FUELFARE_DEMO_PASSWORD`. The sample drivers log in with it. Don't reuse one of your own.
   Then type a different one for `FUELFARE_ADMIN_PASSWORD`. You log in to `/admin/` with it, as `fuelfare_admin`. Keep it to yourself.
5. Click **Deploy Blueprint**. The first start takes several minutes, because it builds the image and loads every place and vehicle.
6. Open the web service's address, and log in as `sample_driver` with that password.

## Good to know

- The free site sleeps after 15 minutes without visitors. The next visit takes about a minute.
- The free database is deleted some time after 30 days. Nothing on your own computer is affected.
- Every push to `main` updates the site.
- Gas prices are checked when the site wakes up, then every 3 hours while it's awake.
- To check for new prices yourself, log in to `/admin/` and click **Update gas prices, places and vehicles**.
- If something breaks, look at **Logs** on the web service.

## What's different online

Debug pages are off, gunicorn runs the site, WhiteNoise sends the CSS and JavaScript, and cookies need HTTPS. `python manage.py start_online` sets up the database the first time. On your own computer, nothing changes.
