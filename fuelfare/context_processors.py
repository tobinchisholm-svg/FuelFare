from .models import DriverSettings


def theme(request):
    """The colours to use: light, dark, or auto. The cookie covers the logged-out pages."""
    picked = request.COOKIES.get("theme", "")
    if request.user.is_authenticated:
        saved = DriverSettings.objects.filter(user=request.user).values_list("theme", flat=True)
        picked = saved.first() or DriverSettings.Theme.LIGHT
    return {"theme": picked if picked in DriverSettings.Theme.values else "light"}
