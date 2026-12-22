from django.conf import settings

from .cart import Cart


def shop(request):
    return {
        "STORE_NAME": settings.STORE_NAME,
        "STORE_EMAIL": settings.STORE_EMAIL,
        "cart_count": len(Cart(request)) if hasattr(request, "session") else 0,
    }
