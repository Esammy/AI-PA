from django.test import TestCase
from rest_framework.test import APIClient


class CookieCheckTests(TestCase):
    def setUp(self):
        self.client = APIClient()

    def test_cookie_check_no_cookie(self):
        resp = self.client.get('/api/v1/internal/cookie-check/')
        assert resp.status_code == 200
        assert resp.data.get('access_token_present') is False

    def test_cookie_check_with_cookie(self):
        # Set cookie on client and ensure endpoint sees it
        self.client.cookies['access_token'] = 'dummy-token'
        resp = self.client.get('/api/v1/internal/cookie-check/')
        assert resp.status_code == 200
        assert resp.data.get('access_token_present') is True
