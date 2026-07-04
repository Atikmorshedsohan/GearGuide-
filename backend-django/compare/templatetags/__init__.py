from django import template

register = template.Library()


@register.filter
def replace_underscore(value):
    """Turn 'main_camera_mp' into 'Main camera mp' for display."""
    if not value:
        return value
    return str(value).replace("_", " ").capitalize()