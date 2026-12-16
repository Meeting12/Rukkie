from django.test import SimpleTestCase, override_settings


@override_settings(STORAGES={
    'default': {'BACKEND': 'django.core.files.storage.FileSystemStorage'},
    'staticfiles': {'BACKEND': 'django.contrib.staticfiles.storage.StaticFilesStorage'},
})
class StorefrontRoutingTests(SimpleTestCase):
    def test_private_paths_return_uncacheable_404s(self):
        for path in ('/.npmrc', '/backend/.env', '/%2f%2eenv', '/actuator/configprops', '/server-status'):
            with self.subTest(path=path):
                response = self.client.get(path, secure=True)
                self.assertEqual(response.status_code, 404)
                self.assertEqual(response['Cache-Control'], 'no-store')

    def test_storefront_html_revalidates_and_personalized_pages_are_private(self):
        for path in ('/', '/product/sample-product'):
            with self.subTest(path=path):
                response = self.client.get(path, secure=True)
                self.assertContains(response, 'id="root"')
                self.assertEqual(response['Cache-Control'], 'no-cache')

        response = self.client.get('/account', secure=True)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response['Cache-Control'], 'private, no-store')

    def test_robots_api_and_missing_assets_keep_their_routes(self):
        self.assertEqual(self.client.get('/robots.txt', secure=True)['Content-Type'], 'text/plain; charset=utf-8')
        self.assertEqual(self.client.get('/api/health/', secure=True).status_code, 200)
        self.assertEqual(self.client.get('/static/assets/missing-test-chunk.js', secure=True).status_code, 404)
