import logging

from django.conf import settings
from django.utils.cache import patch_vary_headers


PRIVATE_PATHS = (
    '/admin', '/account', '/cart', '/wishlist', '/checkout', '/order/success', '/order-tracking', '/pay',
    '/api/auth', '/api/account', '/api/cart', '/api/wishlist', '/api/checkout', '/api/orders',
    '/api/payments', '/api/paypal', '/api/payment-links',
)


class OmitPaymentLinkPath(logging.Filter):
    def filter(self, record):
        path = getattr(getattr(record, 'request', None), 'path', '')
        return not path.startswith('/pay/')


class SecurityHeadersMiddleware:
    """Add common security headers: Referrer-Policy, Permissions-Policy, X-Content-Type-Options.

    This complements existing Django settings that enable HSTS, secure cookies, and CSP middleware.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        path = request.path_info.lower()
        if (
            any(path == route or path.startswith(f'{route}/') for route in PRIVATE_PATHS)
            or (path == '/' and 'payment' in request.GET)
            or settings.SESSION_COOKIE_NAME in response.cookies
            or settings.CSRF_COOKIE_NAME in response.cookies
        ):
            response['Cache-Control'] = 'private, no-store'
            patch_vary_headers(response, ('Cookie',))
        if path.startswith(('/pay/', '/api/payment-links/')):
            response['Referrer-Policy'] = 'no-referrer'
            response['X-Robots-Tag'] = 'noindex, nofollow, noarchive'
        # X-Content-Type-Options
        response.setdefault('X-Content-Type-Options', 'nosniff')
        response.setdefault('X-Frame-Options', 'DENY')
        response.setdefault('X-XSS-Protection', '1; mode=block')
        response.setdefault('Cross-Origin-Opener-Policy', 'same-origin')
        response.setdefault('Cross-Origin-Resource-Policy', 'same-origin')
        # Referrer-Policy
        try:
            ref_policy = getattr(settings, 'REFERRER_POLICY', 'same-origin')
            response.setdefault('Referrer-Policy', ref_policy)
            perm = getattr(settings, 'PERMISSIONS_POLICY', None)
            if perm:
                response.setdefault('Permissions-Policy', perm)
        except Exception:
            pass
        return response
