from django import template
from django.utils import timezone

register = template.Library()


@register.filter
def cents(dollars):
    """Show a $/L price the way a pump sign does: 1.533 becomes 153.3."""
    return "" if dollars in (None, "") else f"{dollars * 100:.1f}"


@register.filter
def days_ago(day):
    """Turn a date into 'today', 'yesterday' or '5 days ago'."""
    days = (timezone.localdate() - day).days
    if days <= 0:
        return "today"
    return "yesterday" if days == 1 else f"{days} days ago"


@register.filter
def short_zone(zone):
    """'NS Zone 5' becomes 'Zone 5'."""
    return str(zone).removeprefix("NS ")
