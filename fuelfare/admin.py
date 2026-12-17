from io import StringIO

from django.contrib import admin, messages
from django.core.exceptions import PermissionDenied
from django.core.management import CommandError, call_command
from django.http import Http404
from django.shortcuts import redirect
from django.template.response import TemplateResponse
from django.urls import path, reverse
from django.views.decorators.http import require_POST

from .models import (
    ContactMessage,
    DriverSettings,
    FuelType,
    GarageVehicle,
    GasPrice,
    PriceZone,
    Trip,
    TripFuelStop,
    Update,
    Vehicle,
    ZoneArea,
)
from .updates import COMMANDS


@admin.register(GasPrice)
class GasPriceAdmin(admin.ModelAdmin):
    list_display = ["zone", "fuel_type", "week_start", "min_price_per_litre",
                    "price_per_litre", "source"]
    list_filter = ["zone", "fuel_type", "source"]
    ordering = ["-week_start", "zone", "fuel_type"]


@admin.register(Vehicle)
class VehicleAdmin(admin.ModelAdmin):
    list_display = ["year", "make", "model", "engine_litres", "fuel_type",
                    "combined_l_100km", "tank_litres", "is_custom"]
    list_filter = ["is_custom", "make", "year", "fuel_type"]
    search_fields = ["year", "make", "model"]


@admin.register(ZoneArea)
class ZoneAreaAdmin(admin.ModelAdmin):
    list_display = ["county", "community", "zone", "province"]
    list_filter = ["zone", "county"]
    search_fields = ["community", "county"]


class TripFuelStopInline(admin.TabularInline):
    model = TripFuelStop
    extra = 0


@admin.register(Trip)
class TripAdmin(admin.ModelAdmin):
    autocomplete_fields = ["vehicle"]
    list_display = ["__str__", "user", "vehicle", "trip_date", "total_cost"]
    list_filter = ["zone", "trip_date"]
    inlines = [TripFuelStopInline]


@admin.register(GarageVehicle)
class GarageVehicleAdmin(admin.ModelAdmin):
    list_display = ["__str__", "user", "vehicle", "tank_litres"]
    autocomplete_fields = ["vehicle"]


@admin.register(ContactMessage)
class ContactMessageAdmin(admin.ModelAdmin):
    list_display = ["created_at", "topic", "name", "email"]
    list_filter = ["topic"]
    readonly_fields = ["created_at"]


@admin.register(Update)
class UpdateAdmin(admin.ModelAdmin):
    """One page with a button for each update, in place of the usual list. Superusers only."""

    def has_view_permission(self, request, obj=None):
        return request.user.is_active and request.user.is_superuser

    def has_module_permission(self, request):
        return self.has_view_permission(request)

    # The rows are written by the updates themselves.
    def has_add_permission(self, request):
        return False

    def has_change_permission(self, request, obj=None):
        return False

    def has_delete_permission(self, request, obj=None):
        return False

    def get_urls(self):
        run = self.admin_site.admin_view(require_POST(self.run_update))
        return [path("run/<str:kind>/", run, name="fuelfare_update_run"), *super().get_urls()]

    def changelist_view(self, request, extra_context=None):
        if not self.has_view_permission(request):
            raise PermissionDenied
        last = {update.kind: update for update in Update.objects.all()}
        newest = GasPrice.objects.order_by("-week_start").first()
        return TemplateResponse(request, "admin/updates.html", {
            **self.admin_site.each_context(request),
            "title": "Updates",
            "opts": self.model._meta,
            "prices": last.get(Update.Kind.PRICES),
            "places": last.get(Update.Kind.PLACES),
            "vehicles": last.get(Update.Kind.VEHICLES),
            "price_week": newest and newest.week_start,
            "place_count": ZoneArea.objects.exclude(community="").count(),
            "vehicle_count": Vehicle.objects.filter(is_custom=False).count(),
        })

    def run_update(self, request, kind):
        if not self.has_view_permission(request):
            raise PermissionDenied
        if kind not in COMMANDS:
            raise Http404
        try:
            call_command(COMMANDS[kind], stdout=StringIO())
        except CommandError as error:
            messages.error(request, f"{Update.Kind(kind).label}: {error}")
        else:
            update = Update.objects.get(kind=kind)
            messages.success(request, f"{update}: {update.message}")
        return redirect(reverse("admin:fuelfare_update_changelist"))


admin.site.register(DriverSettings)
admin.site.register(FuelType)
admin.site.register(PriceZone)
