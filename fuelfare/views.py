from datetime import date

from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.mixins import LoginRequiredMixin
from django.contrib.auth.views import PasswordChangeView, RedirectURLMixin
from django.db import transaction
from django.db.models import (
    Count, DecimalField, ExpressionWrapper, F, OuterRef, Q, Subquery, Sum,
)
from django.http import HttpResponseBadRequest, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.utils.http import urlencode
from django.views import View
from django.views.generic import (
    CreateView, DeleteView, DetailView, FormView, ListView, TemplateView, UpdateView,
)

from .driving import RouteError, find_route
from .forms import (
    AccountForm, ContactForm, DeleteAccountForm, DriverSettingsForm, GarageVehicleForm,
    OwnVehicleForm, SignUpForm, TripForm, VehicleSearchForm,
)
from .models import DriverSettings, GarageVehicle, GasPrice, PriceZone, Trip, Vehicle
from .services import (
    GarageError,
    TripSaveError,
    add_own_vehicle,
    add_to_garage,
    delete_account,
    find_gas_price,
    find_spot,
    find_zone,
    full_tank_range,
    get_settings,
    home_zone,
    newest_prices,
    plan_fuel,
    remove_from_garage,
    same_trip,
    save_trip_with_stops,
    update_trip,
    work_out_trip,
)


class DriverTripMixin(LoginRequiredMixin):
    """Drivers must log in and can only see their own trips (rule 8)."""

    def get_queryset(self):
        return Trip.objects.filter(user=self.request.user).select_related(
            "vehicle", "zone"
        )


def local_gas_price(user):
    """This week's Regular price where the driver lives."""
    return newest_prices(home_zone(user)).filter(fuel_type__name="Regular").first()


def trip_totals(user, **only):
    return Trip.objects.filter(user=user, **only).aggregate(
        trip_count=Count("id"),
        total_litres=Sum("litres_used"),
        total_spent=Sum("total_cost"),
    )


def results_context(shown, link):
    """Everything the Trip Results page shows. `shown` is a Trip that may not be saved.

    link(vehicle=..., round_trip=...) returns the address of the same trip with that change.
    """
    user = shown.user
    cars = list(GarageVehicle.objects.filter(user=user).select_related("vehicle__fuel_type"))
    for car in cars:
        car.is_current = car.vehicle_id == shown.vehicle_id
        car.url = link(vehicle=car.vehicle)
        car.cost = None
        if not car.is_current:
            try:
                car.cost = same_trip(shown, car.vehicle).total_cost
            except TripSaveError:
                pass  # no price for this car's fuel, so the page says so
    return {
        "shown": shown,
        "fuel_plan": plan_fuel(shown),
        "cars": cars,
        "car": next((car for car in cars if car.is_current), None),
        "other_cars": [car for car in cars if not car.is_current],
        "round_trip_url": link(round_trip=not shown.is_round_trip),
        "recent_trips": Trip.objects.filter(user=user).order_by("-created_at")[:4],
        "route": {
            "start": find_spot(shown.start_location),
            "end": find_spot(shown.destination),
            "startName": shown.start_location,
            "endName": shown.destination,
            "url": f"{reverse('trip-route')}?" + urlencode({
                "start_location": shown.start_location,
                "destination": shown.destination,
                "line": 1,
            }),
            "km": float(shown.distance_km),
        },
    }


class TripListView(DriverTripMixin, ListView):
    template_name = "fuelfare/trip_list.html"
    context_object_name = "trips"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["totals"] = trip_totals(self.request.user)
        return context


class TripDetailView(DriverTripMixin, DetailView):
    template_name = "fuelfare/trip_detail.html"
    context_object_name = "trip"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        trip = self.object
        shown = self.other_version(trip) or trip
        context["is_other_version"] = shown is not trip

        def link(vehicle=shown.vehicle, round_trip=shown.is_round_trip):
            url = reverse("trip-detail", args=[trip.pk])
            if vehicle == trip.vehicle and round_trip == trip.is_round_trip:
                return url
            return f"{url}?vehicle={vehicle.pk}&round_trip={int(round_trip)}"

        context.update(results_context(shown, link))
        return context

    def other_version(self, trip):
        """The trip in another of the driver's cars, or one way instead of round trip.

        Only for looking at. The saved trip doesn't change.
        """
        picked = self.request.GET.get("vehicle", "")
        if not picked.isdigit():
            return None
        vehicle = trip.vehicle
        if int(picked) != vehicle.pk:
            car = GarageVehicle.objects.filter(
                user=self.request.user, vehicle=picked
            ).select_related("vehicle__fuel_type").first()
            if car is None:
                return None
            vehicle = car.vehicle
        round_trip = self.request.GET.get("round_trip") == "1"
        if vehicle == trip.vehicle and round_trip == trip.is_round_trip:
            return None
        try:
            return same_trip(trip, vehicle, round_trip)
        except TripSaveError as error:
            messages.error(self.request, str(error))
            return None

class TripFormMixin:
    """Gives TripForm the driver, so it can list their cars."""

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

class TripResultsView(LoginRequiredMixin, TripFormMixin, View):
    """Works out a trip and shows the results without saving it.

    The whole trip is in the page's address, so Save Trip can send it to TripCreateView.
    """

    def get(self, request):
        data = request.GET.copy()
        # The home page calculator doesn't ask for these.
        data.setdefault("trip_date", timezone.localdate().isoformat())
        data.setdefault("people_count", "1")
        form = TripForm(data, user=request.user)
        try:
            if not form.is_valid():
                raise TripSaveError
            trip = work_out_trip(
                user=request.user, zone=find_zone(form.cleaned_data["start_location"]),
                **form.cleaned_data,
            )
        except TripSaveError as error:
            if str(error):
                form.add_error(None, str(error))
            return render(request, "fuelfare/trip_form.html", {
                "form": form, "local_price": local_gas_price(request.user),
            })

        fields = {name: data[name] for name in form.fields if data.get(name)}

        def link(vehicle=trip.vehicle, round_trip=trip.is_round_trip):
            changed = dict(fields, vehicle=vehicle.pk)
            changed.pop("is_round_trip", None)
            if round_trip:
                changed["is_round_trip"] = "on"
            if vehicle != trip.vehicle:
                # That car has its own tank, and maybe a different fuel.
                changed.pop("starting_fuel_litres", None)
                if vehicle.fuel_type_id != trip.vehicle.fuel_type_id:
                    changed.pop("price_cents", None)
                    changed.pop("auto_price_cents", None)
            return f"{reverse('trip-results')}?{urlencode(changed)}"

        return render(request, "fuelfare/trip_detail.html", {
            "fields": fields,
            "edit_url": f"{reverse('trip-create')}?{urlencode(fields)}",
            **results_context(trip, link),
        })

class TripCreateView(LoginRequiredMixin, TripFormMixin, FormView):
    form_class = TripForm
    template_name = "fuelfare/trip_form.html"

    def get_initial(self):
        """Fill the form from the address, for Edit Trip and the home page's calculator."""
        asked = self.request.GET
        initial = {name: asked[name] for name in TripForm.base_fields if asked.get(name)}
        initial["is_round_trip"] = "is_round_trip" in asked
        return initial

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            local_price=local_gas_price(self.request.user), **kwargs
        )

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            zone = find_zone(data["start_location"])
            trip = save_trip_with_stops(user=self.request.user, zone=zone, **data)
        except TripSaveError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        return redirect("trip-detail", pk=trip.pk)

class TripUpdateView(DriverTripMixin, TripFormMixin, UpdateView):
    form_class = TripForm
    template_name = "fuelfare/trip_form.html"

    def get_context_data(self, **kwargs):
        return super().get_context_data(
            local_price=local_gas_price(self.request.user), **kwargs
        )

    def form_valid(self, form):
        try:
            trip = update_trip(form.instance, form.cleaned_data["custom_price"])
        except TripSaveError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        return redirect("trip-detail", pk=trip.pk)

class TripPriceView(LoginRequiredMixin, View):
    """JSON zone price for a start location, vehicle, and date. Used by trip_price.js."""

    def get(self, request):
        try:
            vehicle = Vehicle.objects.select_related("fuel_type").get(
                pk=request.GET.get("vehicle", "")
            )
            trip_date = parse_date(request.GET.get("trip_date", ""))
        except (Vehicle.DoesNotExist, ValueError):
            return JsonResponse({"error": "Pick a vehicle and a valid date."}, status=400)

        try:
            zone = find_zone(request.GET.get("start_location", ""))
            gas_price = find_gas_price(zone, vehicle, trip_date or date.today())
        except TripSaveError as error:
            return JsonResponse({"error": str(error)}, status=404)

        def cents(dollars):
            return None if dollars is None else f"{dollars * 100:.1f}"

        return JsonResponse({
            "zone": zone.name,
            "fuel_type": vehicle.fuel_type.name,
            "min_cents": cents(gas_price.min_price_per_litre),
            "max_cents": cents(gas_price.price_per_litre),
            "week_start": gas_price.week_start.isoformat(),
        })

class TripRouteView(LoginRequiredMixin, View):
    """JSON driving route between two places. Used by route_distance.js and route_map.js."""

    def get(self, request):
        try:
            route = find_route(
                request.GET.get("start_location", ""), request.GET.get("destination", "")
            )
        except RouteError as error:
            return JsonResponse({"error": str(error)}, status=404)
        answer = {"km": str(route.km), "minutes": route.minutes}
        if "line" in request.GET:  # only the map needs it
            answer["line"] = route.line
        return JsonResponse(answer)

class TripDeleteView(DriverTripMixin, DeleteView):
    template_name = "fuelfare/trip_confirm_delete.html"
    context_object_name = "trip"
    success_url = reverse_lazy("trip-list")

def my_garage(user):
    if not user.is_authenticated:
        return []
    return GarageVehicle.objects.filter(user=user).select_related("vehicle")

class VehicleSearchView(ListView):
    """The Add Vehicle page: pick a car from the official list."""

    max_results = 100
    template_name = "fuelfare/vehicle_search.html"
    context_object_name = "vehicles"

    def get_queryset(self):
        self.form = VehicleSearchForm(self.request.GET or None)
        self.match_count = None
        vehicles = Vehicle.objects.filter(is_custom=False).select_related("fuel_type")
        zone = None

        if self.form.is_bound and not self.form.is_valid():
            # Invalid input, like a year that isn't in the catalogue
            self.zone = None
            return vehicles.none()

        if self.form.is_valid():
            data = self.form.cleaned_data
            zone = data["zone"]
            if data["year"]:
                vehicles = vehicles.filter(year=data["year"])
            if data["make"]:
                vehicles = vehicles.filter(make=data["make"])
            if data["model"]:
                vehicles = vehicles.filter(model=data["model"])
            if data["engine"]:
                vehicles = vehicles.filter(pk=data["engine"])

        # Default to the driver's own zone when no zone is picked
        self.zone = zone or home_zone(self.request.user)

        # There are thousands of vehicles, so wait until the driver picks something.
        if not (self.form.is_valid() and any(data[f] for f in ("year", "make", "model"))):
            return vehicles.none()
        self.match_count = vehicles.count()

        # The newest price for each car's fuel type in this zone
        current_price = (
            GasPrice.objects.filter(
                zone=self.zone,
                fuel_type=OuterRef("fuel_type"),
                week_start__lte=date.today(),
            )
            .order_by("-week_start")
            .values("price_per_litre")[:1]
        )

        return (
            vehicles.annotate(current_price=Subquery(current_price))
            .annotate(
                cost_per_100km=ExpressionWrapper(
                    F("combined_l_100km") * F("current_price"),
                    output_field=DecimalField(max_digits=8, decimal_places=3),
                )
            )
            .order_by(F("cost_per_100km").asc(nulls_last=True), "make", "model", "pk")
        )[:self.max_results]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["form"] = self.form
        context["zone"] = self.zone
        context["match_count"] = self.match_count
        context["max_results"] = self.max_results
        # The exact car, once it's picked
        picked = self.form.is_valid() and self.form.cleaned_data["engine"]
        context["vehicle"] = context["vehicles"][0] if picked else None
        context["car_form"] = GarageVehicleForm()
        context["garage"] = my_garage(self.request.user)
        return context

class GarageAddView(LoginRequiredMixin, FormView):
    form_class = GarageVehicleForm
    template_name = "fuelfare/garage_add.html"

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.vehicle = get_object_or_404(Vehicle, pk=kwargs["vehicle_pk"], is_custom=False)

    def get_initial(self):
        return {"tank_litres": self.vehicle.tank_litres}

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["vehicle"] = self.vehicle
        context["garage"] = my_garage(self.request.user)
        return context

    def form_valid(self, form):
        try:
            add_to_garage(self.request.user, self.vehicle, **form.cleaned_data)
        except GarageError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        return redirect("garage-list")

class OwnVehicleView(LoginRequiredMixin, FormView):
    """Enter It Yourself: for a car that isn't in the official list."""

    form_class = OwnVehicleForm
    template_name = "fuelfare/garage_own.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["garage"] = my_garage(self.request.user)
        return context

    def form_valid(self, form):
        add_own_vehicle(self.request.user, **form.cleaned_data)
        return redirect("garage-list")

class GarageListView(LoginRequiredMixin, ListView):
    template_name = "fuelfare/garage_list.html"
    context_object_name = "garage"

    def get_queryset(self):
        user = self.request.user
        my_trips = Q(vehicle__trips__user=user)
        return (
            GarageVehicle.objects.filter(user=user)
            .select_related("vehicle__fuel_type")
            .annotate(
                trip_count=Count("vehicle__trips", filter=my_trips),
                total_litres=Sum("vehicle__trips__litres_used", filter=my_trips),
                total_spent=Sum("vehicle__trips__total_cost", filter=my_trips),
            )
            .order_by(F("total_spent").desc(nulls_last=True), "nickname")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["totals"] = trip_totals(self.request.user)
        return context

class DriverGarageMixin(LoginRequiredMixin):
    """Drivers can only change their own garage."""

    def get_queryset(self):
        return GarageVehicle.objects.filter(user=self.request.user).select_related(
            "vehicle__fuel_type"
        )


class GarageDetailView(DriverGarageMixin, DetailView):
    """One car: its details, what it's cost, and every trip in it."""

    template_name = "fuelfare/garage_detail.html"
    context_object_name = "car"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user, vehicle = self.request.user, self.object.vehicle
        trips = Trip.objects.filter(user=user, vehicle=vehicle).select_related("vehicle")
        context["trips"] = trips
        context["totals"] = trip_totals(user, vehicle=vehicle)
        context["total_km"] = sum(
            trip.distance_km * (2 if trip.is_round_trip else 1) for trip in trips
        )
        context["range_km"] = full_tank_range(self.object)
        return context


class GarageUpdateView(DriverGarageMixin, UpdateView):
    form_class = GarageVehicleForm
    template_name = "fuelfare/garage_form.html"
    context_object_name = "car"
    success_url = reverse_lazy("garage-list")

    def get_initial(self):
        return {"tank_litres": self.object.tank_size}


class GarageDeleteView(DriverGarageMixin, DeleteView):
    template_name = "fuelfare/garage_confirm_delete.html"
    context_object_name = "car"
    success_url = reverse_lazy("garage-list")

    def form_valid(self, form):
        remove_from_garage(self.object)
        return redirect(self.success_url)


class HomeView(TemplateView):
    template_name = "home.html"

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        user = self.request.user
        context["form"] = TripForm(user=user)
        context["local_price"] = local_gas_price(user)
        if user.is_authenticated:
            context["trips"] = Trip.objects.filter(user=user).order_by("-created_at")[:3]
        return context


class GasPricesView(TemplateView):
    """This week's maximum prices in every zone, and a way to look up a town's zone."""

    template_name = "fuelfare/gas_prices.html"
    fuels = ["Regular", "Premium", "Diesel"]

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        zone = home_zone(self.request.user)
        town = self.request.GET.get("town", "").strip()
        if town:
            try:
                context["town_zone"] = zone = find_zone(town)
            except TripSaveError as error:
                context["town_error"] = str(error)

        prices = {}  # {zone: {fuel name: GasPrice}}
        for price in newest_prices():
            prices.setdefault(price.zone, {})[price.fuel_type.name] = price
        context.update({
            "town": town,
            "town_price": prices.get(zone, {}).get("Regular"),
            "your_zone": zone,
            "fuels": self.fuels,
            "rows": [
                (row_zone, [found.get(fuel) for fuel in self.fuels])
                for row_zone, found in prices.items()
            ],
            "updated": max(
                (p.week_start for found in prices.values() for p in found.values()), default=None
            ),
            "places": TripForm.places(),
        })
        return context


class SignUpView(RedirectURLMixin, CreateView):
    """Makes an account, logs the driver in, and takes them to add their first car.

    If they were on their way to another page, they go there instead. RedirectURLMixin
    only follows addresses on this site.
    """

    form_class = SignUpForm
    template_name = "registration/signup.html"
    next_page = "vehicle-search"

    def dispatch(self, request, *args, **kwargs):
        if request.user.is_authenticated:
            return redirect("home")
        return super().dispatch(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        return super().get_context_data(next=self.get_redirect_url(), **kwargs)

    def form_valid(self, form):
        login(self.request, form.save())
        messages.success(self.request, "Your account is ready. Add your car to get started.")
        return redirect(self.get_success_url())


class AccountView(LoginRequiredMixin, View):
    """The driver's details and what to fill in on new trips."""

    def show(self, account_form, settings_form):
        user = self.request.user
        return render(self.request, "fuelfare/account.html", {
            "account_form": account_form,
            "settings_form": settings_form,
            "themes": DriverSettings.Theme.choices,
            "totals": trip_totals(user),
            "car_count": user.garage_vehicles.count(),
            "places": TripForm.places(),
        })

    def get(self, request):
        return self.show(
            AccountForm(instance=request.user),
            DriverSettingsForm(instance=get_settings(request.user)),
        )

    def post(self, request):
        # A separate copy, so a rejected username never shows up on the page.
        user = get_user_model().objects.get(pk=request.user.pk)
        account_form = AccountForm(request.POST, instance=user)
        settings_form = DriverSettingsForm(request.POST, instance=get_settings(user))
        if account_form.is_valid() and settings_form.is_valid():
            with transaction.atomic():
                account_form.save()
                settings_form.save()
            messages.success(request, "Your changes are saved.")
            return redirect("account")
        return self.show(account_form, settings_form)


class ThemeView(LoginRequiredMixin, View):
    """Saves light or dark mode as soon as it's picked."""

    http_method_names = ["post"]

    def post(self, request):
        theme = request.POST.get("theme")
        if theme not in DriverSettings.Theme.values:
            return HttpResponseBadRequest("Pick light, dark, or match my device.")
        DriverSettings.objects.update_or_create(user=request.user, defaults={"theme": theme})
        response = redirect("account")
        # Keeps the same colours on this device after logging out.
        response.set_cookie("theme", theme, max_age=60 * 60 * 24 * 365, samesite="Lax")
        return response


class ResetPasswordView(PasswordChangeView):
    template_name = "fuelfare/password.html"
    success_url = reverse_lazy("account")

    def form_valid(self, form):
        messages.success(self.request, "Your password is changed.")
        return super().form_valid(form)


class DeleteAccountView(LoginRequiredMixin, FormView):
    """Deletes the driver after they type their password.

    Admin accounts can't be deleted here, so nobody locks themselves out of the admin site.
    """

    form_class = DeleteAccountForm
    template_name = "fuelfare/account_delete.html"

    def get_form_kwargs(self):
        return {**super().get_form_kwargs(), "user": self.request.user}

    def form_valid(self, form):
        user = self.request.user
        if user.is_staff:
            form.add_error(None, "Admin accounts can only be deleted in the admin site.")
            return self.form_invalid(form)
        pk = user.pk
        logout(self.request)
        delete_account(get_user_model().objects.get(pk=pk))
        messages.success(self.request, "Your account is deleted.")
        return redirect("home")


class ContactView(CreateView):
    """Messages are saved in the database. They're read in the admin site."""

    form_class = ContactForm
    template_name = "fuelfare/contact.html"
    success_url = reverse_lazy("contact")

    def form_valid(self, form):
        messages.success(self.request, "Thanks! Your message was sent.")
        return super().form_valid(form)
