from django import template

register = template.Library()

@register.filter
def get_item(dictionary, key):
    return dictionary.get(key)

@register.filter
def make_list(value):
    return list(str(value))

@register.filter
def split(value, arg):
    return value.split(arg)

@register.filter
def get_hours(value):
    try:
        return int(float(value))
    except (ValueError, TypeError):
        return 1

@register.filter
def get_minutes(value):
    try:
        minutes = round((float(value) % 1) * 60)
        # Округляем до 0 или 30
        return 30 if 15 <= minutes < 45 else 0
    except (ValueError, TypeError):
        return 0