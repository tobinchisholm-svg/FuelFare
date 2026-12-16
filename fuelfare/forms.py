from decimal import Decimal

from django import forms

from .models import GarageVehicle, PriceZone, Trip, Vehicle, ZoneArea


class TripForm(forms.ModelForm):
    # Drivers see cents per litre, like a pump sign. Trips store dollars.
    price_cents = forms.DecimalField(
        label="Gas price (¢/L)",
        required=False,
        max_digits=4,
        decimal_places=1,
        min_value=50,
        max_value=400,
        error_messages={
            "min_value": "Enter the price in cents per litre, like 156.6.",
            "max_value": "Enter the price in cents per litre, like 156.6.",
        },
    )
    # The price trip_price.js filled in. If price_cents still matches it, the
    # driver didn't change the price, so the trip uses the zone price.
    auto_price_cents = forms.DecimalField(required=False, widget=forms.HiddenInput)

    class Meta:
        model = Trip
        fields = [
            "name",
            "description",
            "vehicle",
            "start_location",
            "destination",
            "distance_km",
            "is_round_trip",
            "people_count",
            "starting_fuel_litres",
            "trip_date",
        ]
        widgets = {
            "description": forms.Textarea(attrs={"rows": 3}),
            "trip_date": forms.DateInput(attrs={"type": "date"}),
            "start_location": forms.TextInput(attrs={"list": "places", "autocomplete": "off"}),
            "destination": forms.TextInput(attrs={"list": "places", "autocomplete": "off"}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        trip = self.instance
        # Only offer the driver's own cars, plus the one an edited trip already uses.
        self.garage = {
            car.vehicle_id: car
            for car in GarageVehicle.objects.filter(user=user).select_related("vehicle")
        }
        self.fields["vehicle"].queryset = Vehicle.objects.filter(
            pk__in=[*self.garage, trip.vehicle_id]
        )
        self.fields["vehicle"].label_from_instance = self.vehicle_label
        if len(self.garage) == 1 and not trip.pk:
            self.initial["vehicle"] = next(iter(self.garage))
        if trip.pk:
            cents = (trip.price_per_litre * 100).quantize(Decimal("0.1"))
            self.initial["price_cents"] = cents
            if trip.price_source == Trip.PriceSource.ZONE:
                self.initial["auto_price_cents"] = cents

    def vehicle_label(self, vehicle):
        car = self.garage.get(vehicle.pk)
        return f"{car.nickname} ({vehicle})" if car and car.nickname else str(vehicle)

    def places(self):
        """Every known community, for the suggestions under the location boxes."""
        return (
            ZoneArea.objects.exclude(community="")
            .order_by("community", "county")
            .values_list("community", "county")
        )

    def clean(self):
        data = super().clean()
        cents = data.pop("price_cents", None)
        auto_cents = data.pop("auto_price_cents", None)
        # None means "use the zone price".
        data["custom_price"] = None
        if cents is not None and cents != auto_cents:
            data["custom_price"] = cents / 100
        return data

class VehicleSearchForm(forms.Form):
    """Year, then make, then model. Each list only has what matches the ones before it."""

    year = forms.TypedChoiceField(required=False, coerce=int, empty_value=None)
    make = forms.ChoiceField(required=False)
    model = forms.ChoiceField(required=False)
    zone = forms.ModelChoiceField(
        queryset=PriceZone.objects.all(), required=False, label="Price zone"
    )

    def __init__(self, data=None, *args, **kwargs):
        data = data.copy() if data else None
        super().__init__(data, *args, **kwargs)
        picked = data or {}
        vehicles = Vehicle.objects.order_by()

        years = vehicles.values_list("year", flat=True).distinct().order_by("-year")
        self.fields["year"].choices = [("", "Any year")] + [(y, y) for y in years]
        if picked.get("year", "").isdigit():
            vehicles = vehicles.filter(year=picked["year"])

        self.limit("make", "Any make", vehicles)
        if picked.get("make"):
            vehicles = vehicles.filter(make=picked["make"])
            self.limit("model", "Any model", vehicles)
        else:
            self.fields["model"].choices = [("", "Pick a make first")]
            picked.pop("model", None)

    def limit(self, name, blank, vehicles):
        """Offer only the values these vehicles have, and clear a pick that no longer fits."""
        values = list(vehicles.values_list(name, flat=True).distinct().order_by(name))
        self.fields[name].choices = [("", blank)] + [(value, value) for value in values]
        if self.data.get(name) and self.data[name] not in values:
            self.data[name] = ""


class GarageVehicleForm(forms.ModelForm):
    tank_litres = forms.DecimalField(
        label="Tank size in litres (optional)",
        required=False,
        max_digits=4,
        decimal_places=1,
        min_value=10,
        max_value=250,
        help_text="It's in the owner's manual. Leave it blank if you don't know. FuelFare "
        "uses it to tell you if you'll need to stop for gas.",
    )

    class Meta:
        model = GarageVehicle
        fields = ["nickname", "tank_litres"]
        labels = {"nickname": "Nickname (optional)"}
