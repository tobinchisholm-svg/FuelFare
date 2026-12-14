from datetime import date

from django.contrib.auth.mixins import LoginRequiredMixin
from django.db.models import DecimalField, ExpressionWrapper, F, OuterRef, Subquery, Q, Count, Sum
from django.shortcuts import redirect
from django.urls import reverse_lazy
from django.views.generic import DeleteView, DetailView, FormView, ListView, UpdateView

from .forms import TripForm, VehicleSearchForm
from .models import GasPrice, PriceZone, Trip, Vehicle, GarageVehicle
from .services import TripSaveError, find_zone, save_trip_with_stops, update_trip

from django.shortcuts import get_object_or_404, redirect

from .forms import GarageVehicleForm, TripForm, VehicleSearchForm
from .services import (
    GarageError,
    TripSaveError,
    add_to_garage,
    find_zone,
    save_trip_with_stops,
    update_trip,
)


class DriverTripMixin(LoginRequiredMixin):
    """Drivers must log in and can only see their own trips (rule 8)."""

    def get_queryset(self):
        return Trip.objects.filter(user=self.request.user).select_related(
            "vehicle", "zone"
        )


class TripListView(DriverTripMixin, ListView):
    template_name = "fuelfare/trip_list.html"
    context_object_name = "trips"


class TripDetailView(DriverTripMixin, DetailView):
    template_name = "fuelfare/trip_detail.html"
    context_object_name = "trip"

class TripCreateView(LoginRequiredMixin, FormView):
    form_class = TripForm
    template_name = "fuelfare/trip_form.html"

    def form_valid(self, form):
        data = form.cleaned_data
        try:
            zone = find_zone(data["start_location"])
            trip = save_trip_with_stops(user=self.request.user, zone=zone, **data)
        except TripSaveError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        return redirect("trip-detail", pk=trip.pk)

class TripUpdateView(DriverTripMixin, UpdateView):
    form_class = TripForm
    template_name = "fuelfare/trip_form.html"

    def form_valid(self, form):
        try:
            trip = update_trip(form.instance)
        except TripSaveError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
        return redirect("trip-detail", pk=trip.pk)

class TripDeleteView(DriverTripMixin, DeleteView):
    template_name = "fuelfare/trip_confirm_delete.html"
    context_object_name = "trip"
    success_url = reverse_lazy("trip-list")

class VehicleSearchView(ListView):
    template_name = "fuelfare/vehicle_search.html"
    context_object_name = "vehicles"

    def get_queryset(self):
        self.form = VehicleSearchForm(self.request.GET or None)
        vehicles = Vehicle.objects.select_related("fuel_type")
        zone = None

        if self.form.is_bound and not self.form.is_valid():
            # Invalid input, like a year that isn't in the catalogue
            self.zone = None
            return vehicles.none()

        if self.form.is_valid():
            data = self.form.cleaned_data
            if data["year"]:
                vehicles = vehicles.filter(year=data["year"])
            if data["make"]:
                vehicles = vehicles.filter(make=data["make"])
            if data["model"]:
                vehicles = vehicles.filter(model__icontains=data["model"])
            if data["engine_litres"]:
                vehicles = vehicles.filter(engine_litres=data["engine_litres"])
            zone = data["zone"]

        # Default to NS Zone 5 when no zone is picked
        self.zone = zone or PriceZone.objects.filter(name="NS Zone 5").first()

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
            .order_by(F("cost_per_100km").asc(nulls_last=True), "make")
        )

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["form"] = self.form
        context["zone"] = self.zone
        return context

class GarageAddView(LoginRequiredMixin, FormView):
    form_class = GarageVehicleForm
    template_name = "fuelfare/garage_add.html"

    def setup(self, request, *args, **kwargs):
        super().setup(request, *args, **kwargs)
        self.vehicle = get_object_or_404(Vehicle, pk=kwargs["vehicle_pk"])

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["vehicle"] = self.vehicle
        return context

    def form_valid(self, form):
        try:
            add_to_garage(self.request.user, self.vehicle, form.cleaned_data["nickname"])
        except GarageError as error:
            form.add_error(None, str(error))
            return self.form_invalid(form)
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
        context["totals"] = Trip.objects.filter(user=self.request.user).aggregate(
            trip_count=Count("id"),
            total_spent=Sum("total_cost"),
        )
        return context

class DriverGarageMixin(LoginRequiredMixin):
    """Drivers can only change their own garage."""

    def get_queryset(self):
        return GarageVehicle.objects.filter(user=self.request.user).select_related("vehicle")


class GarageUpdateView(DriverGarageMixin, UpdateView):
    form_class = GarageVehicleForm
    template_name = "fuelfare/garage_form.html"
    context_object_name = "car"
    success_url = reverse_lazy("garage-list")


class GarageDeleteView(DriverGarageMixin, DeleteView):
    template_name = "fuelfare/garage_confirm_delete.html"
    context_object_name = "car"
    success_url = reverse_lazy("garage-list")