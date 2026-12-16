from decimal import Decimal

from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import UserCreationForm
from django.utils import timezone

from .models import ContactMessage, DriverSettings, FuelType, GarageVehicle, PriceZone, Trip, Vehicle, ZoneArea
from .services import TripSaveError, find_zone, get_settings


class TripForm(forms.ModelForm):
    # Drivers see cents per litre, like a pump sign. Trips store dollars.
    price_cents = forms.DecimalField(
        label="Gas price",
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
            "trip_date": forms.DateInput(format="%Y-%m-%d", attrs={"type": "date"}),
            "start_location": forms.TextInput(attrs={"list": "places", "autocomplete": "off", "placeholder": "Start typing a town"}),
            "destination": forms.TextInput(attrs={"list": "places", "autocomplete": "off", "placeholder": "Start typing a town"}),
        }
        labels = {
            "name": "Trip name (optional)",
            "description": "Notes (optional)",
            "start_location": "From",
            "destination": "To",
            "distance_km": "Distance (one way)",
            "is_round_trip": "Round trip",
            "people_count": "People",
            "starting_fuel_litres": "Fuel in your tank (optional)",
        }
        help_texts = {"distance_km": ""}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        trip = self.instance
        # Only offer the driver's own cars, plus the one an edited trip already uses.
        self.garage = {
            car.vehicle_id: car
            for car in GarageVehicle.objects.filter(user=user).select_related("vehicle")
        } if user.is_authenticated else {}
        self.fields["vehicle"].queryset = Vehicle.objects.filter(
            pk__in=[*self.garage, trip.vehicle_id]
        )
        self.fields["vehicle"].label_from_instance = self.vehicle_label
        self.fields["vehicle"].empty_label = "Pick a car from My Garage"
        if not trip.pk:
            self.initial.setdefault("trip_date", timezone.localdate())
            if user.is_authenticated:
                saved = get_settings(user)
                self.initial.setdefault("start_location", saved.home_town)
                if saved.usual_car:
                    self.initial.setdefault("vehicle", saved.usual_car.vehicle_id)
            if len(self.garage) == 1:
                self.initial.setdefault("vehicle", next(iter(self.garage)))
        if trip.pk:
            cents = (trip.price_per_litre * 100).quantize(Decimal("0.1"))
            self.initial["price_cents"] = cents
            if trip.price_source == Trip.PriceSource.ZONE:
                self.initial["auto_price_cents"] = cents

    def vehicle_label(self, vehicle):
        car = self.garage.get(vehicle.pk)
        return f"{car.nickname} ({vehicle})" if car and car.nickname else str(vehicle)

    @staticmethod
    def places():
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

def engine_label(vehicle):
    """Like '1.8 L 4 cyl · Manual 6-speed · Regular'."""
    transmission = vehicle.transmission_name.replace(",", "")
    return (
        f"{vehicle.engine_litres} L {vehicle.cylinders} cyl · {transmission} · {vehicle.fuel_type}"
    )


class VehicleSearchForm(forms.Form):
    """Year, make, model, then engine. Each list only has what matches the ones before it."""

    year = forms.TypedChoiceField(required=False, coerce=int, empty_value=None)
    make = forms.ChoiceField(required=False)
    model = forms.ChoiceField(required=False)
    engine = forms.ChoiceField(required=False, label="Engine / trim")
    zone = forms.ModelChoiceField(
        queryset=PriceZone.objects.all(), required=False, label="Price zone"
    )

    def __init__(self, data=None, *args, **kwargs):
        data = data.copy() if data else None
        super().__init__(data, *args, **kwargs)
        picked = data or {}
        vehicles = Vehicle.objects.filter(is_custom=False).order_by()

        years = vehicles.values_list("year", flat=True).distinct().order_by("-year")
        self.fields["year"].choices = [("", "Pick a year")] + [(y, y) for y in years]
        if picked.get("year", "").isdigit():
            vehicles = vehicles.filter(year=picked["year"])

        self.limit("make", "Pick a make", vehicles)
        if picked.get("make"):
            vehicles = vehicles.filter(make=picked["make"])
            self.limit("model", "Pick a model", vehicles)
        else:
            self.fields["model"].choices = [("", "Pick a model")]
            picked.pop("model", None)

        # The last list has the exact versions, once the first three are picked.
        engines = []
        if all(picked.get(name) for name in ("year", "make", "model")):
            vehicles = vehicles.filter(model=picked["model"]).select_related("fuel_type")
            engines = [
                (str(v.pk), engine_label(v))
                for v in vehicles.order_by("engine_litres", "transmission", "fuel_type__name")
            ]
            if len(engines) == 1:
                picked["engine"] = engines[0][0]
        self.fields["engine"].choices = [("", "Pick an engine")] + engines
        if picked.get("engine") and picked["engine"] not in dict(engines):
            picked["engine"] = ""

        # Grey out each list until the one before it is picked.
        for before, name in [("year", "make"), ("make", "model"), ("model", "engine")]:
            self.fields[name].locked = not (picked.get(before) or picked.get(name))
            if self.fields[name].locked:
                self.fields[name].widget.attrs["disabled"] = True

    def limit(self, name, blank, vehicles):
        """Offer only the values these vehicles have, and clear a pick that no longer fits."""
        values = list(vehicles.values_list(name, flat=True).distinct().order_by(name))
        self.fields[name].choices = [("", blank)] + [(value, value) for value in values]
        if self.data.get(name) and self.data[name] not in values:
            self.data[name] = ""


class GarageVehicleForm(forms.ModelForm):
    tank_litres = forms.DecimalField(
        label="Tank size (optional)",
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


class OwnVehicleForm(GarageVehicleForm):
    """A car that isn't in the official data, typed in by the driver."""

    year = forms.IntegerField(min_value=1900)
    make = forms.CharField(max_length=50)
    model = forms.CharField(max_length=80)
    fuel_type = forms.ModelChoiceField(queryset=FuelType.objects.all(), empty_label="Pick a fuel")
    combined_l_100km = forms.DecimalField(
        label="Combined fuel economy", max_digits=3, decimal_places=1, min_value=1, max_value=60,
        help_text="How much gas your car uses. It's often shown on the dashboard.",
    )
    city_l_100km = forms.DecimalField(
        label="City (optional)", required=False,
        max_digits=3, decimal_places=1, min_value=1, max_value=60,
    )
    highway_l_100km = forms.DecimalField(
        label="Highway (optional)", required=False,
        max_digits=3, decimal_places=1, min_value=1, max_value=60,
    )

    def clean_year(self):
        year = self.cleaned_data["year"]
        if year > timezone.localdate().year + 1:
            raise forms.ValidationError("Enter the year the car was made.")
        return year


class SignUpForm(UserCreationForm):
    """Django checks that the username is free and the password is strong enough."""

    class Meta(UserCreationForm.Meta):
        model = get_user_model()
        fields = ["username", "email"]
        labels = {"email": "Email (optional)"}
        help_texts = {"username": ""}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].help_text = (
            "Use at least 8 characters, not only numbers. Avoid your username and common passwords."
        )
        self.fields["password2"].label = "Password again"
        self.fields["password2"].help_text = ""


class AccountForm(forms.ModelForm):
    class Meta:
        model = get_user_model()
        fields = ["username", "email"]
        help_texts = {"username": ""}


class DriverSettingsForm(forms.ModelForm):
    """What to fill in on a new trip. The theme saves on its own."""

    class Meta:
        model = DriverSettings
        fields = ["home_town", "usual_car"]
        widgets = {
            "home_town": forms.TextInput(
                attrs={"list": "places", "autocomplete": "off", "placeholder": "Start typing a town"}
            ),
        }
        help_texts = {
            "home_town": "Fills in From on a new trip, and sets your local gas price.",
            "usual_car": "Picked for you on a new trip.",
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["usual_car"].queryset = GarageVehicle.objects.filter(
            user=self.instance.user
        ).select_related("vehicle")
        self.fields["usual_car"].empty_label = "None"

    def clean_home_town(self):
        town = self.cleaned_data["home_town"]
        if town:
            try:
                find_zone(town)
            except TripSaveError as error:
                raise forms.ValidationError(str(error))
        return town


class DeleteAccountForm(forms.Form):
    password = forms.CharField(
        label="Your password", strip=False,
        widget=forms.PasswordInput(attrs={"autocomplete": "current-password"}),
    )

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user

    def clean_password(self):
        password = self.cleaned_data["password"]
        if not self.user.check_password(password):
            raise forms.ValidationError("That isn't your password.")
        return password


class ContactForm(forms.ModelForm):
    class Meta:
        model = ContactMessage
        fields = ["name", "email", "topic", "message"]
        labels = {"topic": "What is it about?"}
        widgets = {"message": forms.Textarea(attrs={"class": "tall"})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["topic"].choices = [("", "Pick one")] + ContactMessage.Topic.choices
