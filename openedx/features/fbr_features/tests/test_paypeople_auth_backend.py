"""
Tests for the PayPeople SSO backend.
"""
from unittest import mock

from django.test import RequestFactory, TestCase
from social_core.backends.oauth import BaseOAuth2

from openedx.features.fbr_features.paypeople_auth_backend import (
    PAYPEOPLE_REQUEST_TIMEOUT_SECONDS,
    PayPeopleOAuth2,
)

BACKEND_MODULE = 'openedx.features.fbr_features.paypeople_auth_backend'
AUTH_CODE = 'g0XX+code/with+plus=='
ACCESS_TOKEN = 'access-token-value'


class PayPeopleOAuth2Test(TestCase):
    """
    Tests for PayPeopleOAuth2.
    """

    def setUp(self):
        super().setUp()
        request = RequestFactory().get('/', HTTP_HOST='lms.example.com')
        strategy = mock.Mock(request=request)
        strategy.setting.side_effect = lambda name, default=None, backend=None: default
        self.backend = PayPeopleOAuth2(strategy=strategy)

    def test_origin_is_the_request_host(self):
        """
        PayPeople drops redirect_uri unless origin is the caller's own host.
        """
        with mock.patch.object(BaseOAuth2, 'auth_params', return_value={}):
            params = self.backend.auth_params(state='state-value')

        assert params['origin'] == 'lms.example.com'

    def test_token_exchange_has_timeout_and_does_not_log_secrets(self):
        """
        The token exchange fails fast, and neither the code nor the token reaches the logs.
        """
        self.backend.data = {'code': AUTH_CODE.replace('+', ' ')}
        token_response = {'ResultSet': {'Token': ACCESS_TOKEN, 'EmployeeID': 7}}

        # Patch at the HTTP layer so the real social-core get_json() signature is exercised.
        with mock.patch('social_core.backends.base.requests.request') as http_request, \
                mock.patch.object(self.backend, '_fetch_and_log_employees'), \
                mock.patch(f'{BACKEND_MODULE}.log') as log:
            http_request.return_value.json.return_value = token_response
            self.backend.auth_complete()
            self.backend.get_user_details(token_response['ResultSet'])
            self.backend.user_data(ACCESS_TOKEN, response=token_response['ResultSet'])

        assert http_request.call_args.kwargs['timeout'] == PAYPEOPLE_REQUEST_TIMEOUT_SECONDS
        assert AUTH_CODE in http_request.call_args.kwargs['data']
        logged = str(log.mock_calls)
        assert AUTH_CODE not in logged
        assert ACCESS_TOKEN not in logged
