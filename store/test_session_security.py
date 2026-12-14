from decimal import Decimal
from unittest.mock import Mock, patch

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.sessions.models import Session
from django.test import Client, SimpleTestCase, TestCase, override_settings

from Rukkie.sentry import _scrub_request_data

from .models import Cart, Product


@override_settings(
    SESSION_COOKIE_SECURE=True,
    CSRF_COOKIE_SECURE=True,
    STORAGES={
        'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
        'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
    },
)
class SessionSecurityTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user('session-test', password='local-test-password')
        cls.product = Product.objects.create(name='Session test product', price='12.00', stock=4)

    def setUp(self):
        self.client = Client(enforce_csrf_checks=True)

    def post_json(self, path, data, *, secure=True):
        csrf = self.client.cookies[settings.CSRF_COOKIE_NAME].value
        headers = {'HTTP_ORIGIN': 'https://testserver' if secure else 'http://testserver', 'HTTP_X_CSRFTOKEN': csrf}
        return self.client.post(path, data, content_type='application/json', secure=secure, **headers)

    def login(self, *, secure=True):
        self.client.get('/api/auth/status/', secure=secure)
        return self.post_json('/api/auth/login/', {'username': self.user.username, 'password': 'local-test-password'}, secure=secure)

    def assert_private(self, response):
        cache_directives = {value.strip() for value in response.get('Cache-Control', '').split(',')}
        self.assertTrue({'private', 'no-store'} <= cache_directives)
        vary = {value.strip().lower() for value in response.get('Vary', '').split(',')}
        self.assertIn('cookie', vary)

    def test_login_rotates_session_and_preserves_guest_cart(self):
        self.client.get('/api/auth/status/', secure=True)
        self.assertEqual(self.post_json('/api/cart/add/', {'product_id': self.product.pk}).status_code, 200)
        name = settings.SESSION_COOKIE_NAME
        guest_key = self.client.cookies[name].value
        self.assertTrue(Session.objects.filter(session_key=guest_key).exists())

        response = self.login()
        self.assertEqual(response.status_code, 200)
        self.assert_private(response)
        cookie = response.cookies[name]
        self.assertTrue(cookie['secure'])
        self.assertTrue(cookie['httponly'])
        self.assertEqual(cookie['samesite'], 'Lax')
        self.assertEqual(cookie['domain'], '')
        self.assertFalse(response.cookies[settings.CSRF_COOKIE_NAME]['httponly'])
        self.assertTrue(cookie.value != guest_key, 'Login must rotate the anonymous session key.')
        self.assertFalse(Session.objects.filter(session_key=guest_key).exists())

        cart = self.client.get('/api/cart/', secure=True).json()
        self.assertEqual(cart['items'][0]['quantity'], 1)
        self.assertEqual(cart['user'], self.user.pk)
        self.assertTrue('session_key' not in cart, 'Cart responses must omit session keys.')
        self.assertIsNone(Cart.objects.get(pk=cart['id']).session_key)

    def test_logout_deletes_session_and_old_cookie_is_unauthenticated(self):
        self.assertEqual(self.login().status_code, 200)
        name = settings.SESSION_COOKIE_NAME
        session_key = self.client.cookies[name].value
        self.assertTrue(Session.objects.filter(session_key=session_key).exists())

        response = self.post_json('/api/auth/logout/', {})
        self.assertEqual(response.status_code, 200)
        self.assert_private(response)
        self.assertEqual(response.cookies[name]['max-age'], 0)
        self.assertFalse(Session.objects.filter(session_key=session_key).exists())

        previous_session = Client()
        previous_session.cookies[name] = session_key
        self.assertEqual(previous_session.get('/api/auth/status/', secure=True).json(), {'is_authenticated': False})

    def test_login_and_logout_require_csrf(self):
        payload = {'username': self.user.username, 'password': 'local-test-password'}
        denied = self.client.post('/api/auth/login/', payload, content_type='application/json', secure=True)
        self.assertEqual(denied.status_code, 403)
        self.assert_private(denied)
        self.assertEqual(self.login().status_code, 200)
        denied = self.client.post('/api/auth/logout/', {}, content_type='application/json', secure=True)
        self.assertEqual(denied.status_code, 403)
        self.assertTrue(self.client.get('/api/auth/status/', secure=True).json()['is_authenticated'])

    @override_settings(SESSION_COOKIE_SECURE=False, CSRF_COOKIE_SECURE=False, SECURE_SSL_REDIRECT=False)
    def test_login_works_on_local_http(self):
        response = self.login(secure=False)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.cookies[settings.SESSION_COOKIE_NAME]['secure'])

    def test_personalized_pages_and_api_responses_are_private(self):
        self.client.force_login(self.user)
        for path in (
            '/api/auth/status/', '/api/cart/', '/api/account/profile/', '/api/wishlist/', '/api/orders/',
            '/account', '/cart/', '/wishlist', '/checkout', '/order/success/', '/order-tracking',
            '/admin/login/', '/pay/return', '/?payment=success&provider=stripe',
        ):
            with self.subTest(path=path):
                self.assert_private(self.client.get(path, secure=True))
        for path in ('/admin', '/admin/', '/api/account/missing/'):
            with self.subTest(path=path):
                self.assert_private(self.client.get(path, secure=True))
        for path in ('/', '/products', '/api/products/', '/robots.txt'):
            with self.subTest(public_path=path):
                self.assertNotIn('no-store', self.client.get(path, secure=True).get('Cache-Control', ''))

    @override_settings(STRIPE_SECRET_KEY='sk_test_local_only')
    @patch('store.views.stripe.checkout.Session.retrieve')
    def test_guest_checkout_session_survives_payment_return(self, retrieve):
        self.client.get('/api/auth/status/', secure=True)
        self.assertEqual(self.post_json('/api/cart/add/', {'product_id': self.product.pk}).status_code, 200)
        address = {'full_name': 'Test Buyer', 'line1': 'Test Road', 'city': 'Lagos', 'postal_code': '100001', 'country': 'NG'}
        checkout = self.post_json('/api/checkout/', {'shipping_address': address, 'billing_address': address})
        self.assertEqual(checkout.status_code, 200)
        self.assert_private(checkout)
        order = checkout.json()
        retrieve.return_value = Mock(
            payment_status='paid', amount_total=int(Decimal(order['total']) * 100),
            currency='usd', metadata={'order_id': str(order['id'])}, payment_intent='pi_guest_return',
            customer_details=None, customer_email=None,
        )

        page = self.client.get('/?payment=success&provider=stripe', secure=True)
        self.assertEqual(page.status_code, 200)
        confirmation = self.post_json('/api/payments/stripe/confirm/', {'order_id': order['id'], 'session_id': 'cs_test_guest'})
        self.assertEqual(confirmation.status_code, 200)
        self.assertTrue(confirmation.json()['paid'])
        self.assert_private(confirmation)


class SessionMonitoringTests(SimpleTestCase):
    def test_sentry_request_omits_cookies(self):
        event = {'request': {
            'cookies': {'sessionid': 'synthetic-value'},
            'headers': {'COOKIE': 'synthetic-value', 'Set-Cookie': 'synthetic-value', 'Accept': 'application/json'},
        }}
        request = _scrub_request_data(event, {})['request']
        self.assertNotIn('cookies', request)
        self.assertEqual(list(request['headers']), ['Accept'])
