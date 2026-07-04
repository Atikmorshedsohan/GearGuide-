from django import template

register = template.Library()


@register.filter
def replace_underscore(value):
    """Turn 'main_camera_mp' into 'Main camera mp' for display."""
    if not value:
        return value
    return str(value).replace("_", " ").capitalize()


@register.filter
def get_item(d, key):
    """dict[key] lookup that survives missing keys without raising."""
    if not d:
        return None
    if hasattr(d, "get"):
        return d.get(key)
    return None


@register.simple_tag
def device_image_src(device):
    """Return the best image URL for a Device, or None when no image is set.

    Precedence: uploaded ``image`` > remote ``image_url`` > None.
    Templates can use ``{% device_image_src d as src %}{% if src %}…{% endif %}``.
    """
    if not device:
        return None
    img = getattr(device, "image", None)
    if img:
        try:
            return img.url  # may raise if file missing on disk
        except (ValueError, OSError):
            pass
    url = getattr(device, "image_url", None)
    return url or None