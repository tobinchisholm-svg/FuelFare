from django.contrib import admin

from .models import (
    ContactMessage,
    DriverSettings,
    FuelType,
    GarageVehicle,
    GasPrice,
    PriceZone,
    Trip,
    TripFuelStop,
    Vehicle,
    ZoneArea,
)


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


admin.site.register(DriverSettings)
admin.site.register(FuelType)
admin.site.register(PriceZone)
