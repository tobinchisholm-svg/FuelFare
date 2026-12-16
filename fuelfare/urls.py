from django.urls import path

from .views import TripDetailView, TripListView, TripCreateView, TripUpdateView, TripDeleteView, TripPriceView, TripResultsView, TripRouteView

urlpatterns = [
    path("", TripListView.as_view(), name="trip-list"),
    path("<int:pk>/", TripDetailView.as_view(), name="trip-detail"),
    path("new/", TripCreateView.as_view(), name="trip-create"),
    path("results/", TripResultsView.as_view(), name="trip-results"),
    path("route/", TripRouteView.as_view(), name="trip-route"),
    path("price/", TripPriceView.as_view(), name="trip-price"),
    path("<int:pk>/edit/", TripUpdateView.as_view(), name="trip-update"),
    path("<int:pk>/delete/", TripDeleteView.as_view(), name="trip-delete"),
]
