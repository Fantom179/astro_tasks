from django import template
from tasks.models import Subject

register = template.Library()

@register.simple_tag
def get_subjects():
    return Subject.objects.all()