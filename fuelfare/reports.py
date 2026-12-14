from django.db.models import Count, Sum

from .models import Trip


def spending_by_vehicle(user):
    """Insight: trips, litres and gas cost per vehicle for one driver."""
    return (
        Trip.objects.filter(user=user)
        .values("vehicle__year", "vehicle__make", "vehicle__model")
        .annotate(
            trip_count=Count("id"),
            total_litres=Sum("litres_used"),
            total_spent=Sum("total_cost"),
        )
        .order_by("-total_spent")
    )


def trip_history(user):
    """Efficiency: load trips with related data in a fixed number of queries."""
    return (
        Trip.objects.filter(user=user)
        .select_related("vehicle__fuel_type", "zone")
        .prefetch_related("fuel_stops")
        .order_by("-trip_date", "-created_at")
    )