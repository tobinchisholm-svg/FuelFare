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

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        trip = self.instance
        if trip.pk:
            cents = (trip.price_per_litre * 100).quantize(Decimal("0.1"))
            self.initial["price_cents"] = cents
            if trip.price_source == Trip.PriceSource.ZONE:
                self.initial["auto_price_cents"] = cents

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
    year = forms.TypedChoiceField(required=False, coerce=int, empty_value=None)
    make = forms.ChoiceField(required=False)
    model = forms.CharField(required=False, max_length=80)
    engine_litres = forms.ChoiceField(required=False, label="Engine size (L)")
    zone = forms.ModelChoiceField(
        queryset=PriceZone.objects.all(), required=False, label="Price zone"
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        vehicles = Vehicle.objects.all()
        self.fields["year"].choices = [("", "Any year")] + [
            (y, y) for y in vehicles.values_list("year", flat=True).distinct().order_by("-year")
        ]
        self.fields["make"].choices = [("", "Any make")] + [
            (m, m) for m in vehicles.values_list("make", flat=True).distinct().order_by("make")
        ]
        self.fields["engine_litres"].choices = [("", "Any engine")] + [
            (str(e), f"{e} L")
            for e in vehicles.values_list("engine_litres", flat=True).distinct().order_by("engine_litres")
        ]
class GarageVehicleForm(forms.ModelForm):
    class Meta:
        model = GarageVehicle
        fields = ["nickname"]
        labels = {"nickname": "Nickname (optional)"}