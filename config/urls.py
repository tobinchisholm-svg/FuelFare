"""
URL configuration for config project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import include, path
from django.views.generic import TemplateView
from fuelfare.views import (
    AccountView,
    ContactView,
    DeleteAccountView,
    GarageAddView,
    GarageDeleteView,
    GarageDetailView,
    GarageListView,
    GarageUpdateView,
    GasPricesView,
    HomeView,
    OwnVehicleView,
    ResetPasswordView,
    SignUpView,
    ThemeView,
    VehicleSearchView,
)


urlpatterns = [
       path("admin/", admin.site.urls),
       path("", HomeView.as_view(), name="home"),
       path("trips/", include("fuelfare.urls")),
       path("accounts/signup/", SignUpView.as_view(), name="signup"),
       path("accounts/", include("django.contrib.auth.urls")),
       path("vehicles/", VehicleSearchView.as_view(), name="vehicle-search"),
       path("garage/add/<int:vehicle_pk>/", GarageAddView.as_view(), name="garage-add"),
       path("garage/", GarageListView.as_view(), name="garage-list"),
       path("garage/<int:pk>/", GarageDetailView.as_view(), name="garage-detail"),
       path("garage/update/<int:pk>/", GarageUpdateView.as_view(), name="garage-update"),
       path("garage/delete/<int:pk>/", GarageDeleteView.as_view(), name="garage-delete"),
       path("garage/own/", OwnVehicleView.as_view(), name="garage-own"),
       path("prices/", GasPricesView.as_view(), name="gas-prices"),
       path("account/", AccountView.as_view(), name="account"),
       path("account/theme/", ThemeView.as_view(), name="account-theme"),
       path("account/password/", ResetPasswordView.as_view(), name="account-password"),
       path("account/delete/", DeleteAccountView.as_view(), name="account-delete"),
       path("help/", TemplateView.as_view(template_name="fuelfare/help.html"), name="help"),
       path("contact/", ContactView.as_view(), name="contact"),
]