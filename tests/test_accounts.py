import re
import pytest
from datetime import timedelta
from django.core import mail
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APIClient
from rest_framework import status
from apps.organizations.models import Organization
from apps.accounts.models import User, RegistrationOTP


@pytest.mark.django_db
class TestAccountsAndAuth:
    def setup_method(self):
        self.client = APIClient()
        self.org = Organization.objects.create(
            name="Grand Horizon Group",
            code="grand-horizon",
            contact_email="admin@grandhorizon.com"
        )
        self.user = User.objects.create_user(
            email="manager@grandhorizon.com",
            username="gh_manager",
            password="SecurePassword123!",
            organization=self.org,
            role="PROPERTY_MANAGER",
            first_name="Alexander",
            last_name="Wright"
        )

    def test_user_creation_and_properties(self):
        assert self.user.email == "manager@grandhorizon.com"
        assert self.user.role == "PROPERTY_MANAGER"
        assert self.user.organization == self.org
        assert self.user.check_password("SecurePassword123!") is True
        assert self.user.full_name == "Alexander Wright"

    def test_jwt_login_success(self):
        url = reverse('token_obtain_pair')
        response = self.client.post(url, {
            'email': 'manager@grandhorizon.com',
            'password': 'SecurePassword123!'
        }, format='json')

        assert response.status_code == status.HTTP_200_OK
        assert 'access' in response.data
        assert 'refresh' in response.data
        assert 'user' in response.data
        assert response.data['user']['email'] == 'manager@grandhorizon.com'
        assert response.data['user']['role'] == 'PROPERTY_MANAGER'
        assert response.data['user']['organization_id'] == str(self.org.id)

    def test_jwt_login_failure(self):
        url = reverse('token_obtain_pair')
        response = self.client.post(url, {
            'email': 'manager@grandhorizon.com',
            'password': 'WrongPassword!'
        }, format='json')

        assert response.status_code == status.HTTP_401_UNAUTHORIZED

    def test_current_user_profile(self):
        self.client.force_authenticate(user=self.user)
        url = reverse('current_user')
        response = self.client.get(url)

        assert response.status_code == status.HTTP_200_OK
        assert response.data['success'] is True
        assert response.data['user']['email'] == self.user.email
        assert response.data['user']['role'] == 'PROPERTY_MANAGER'

    def test_register_requires_otp_verification(self):
        url = reverse('register')
        response = self.client.post(url, {
            'email': 'neworg@example.com',
            'password': 'SecurePassword123!',
            'organization_name': 'Oceanic Resorts',
            'first_name': 'Olivia',
            'last_name': 'Reed',
        }, format='json')
        assert response.status_code == status.HTTP_400_BAD_REQUEST

    def test_email_otp_two_step_registration(self):
        mail.outbox.clear()
        send_url = reverse('register_send_otp')
        verify_url = reverse('register_verify_otp')
        register_url = reverse('register')

        # 1. Send email OTP
        res_send = self.client.post(send_url, {
            'channel': 'email',
            'email': 'founder@oceanicresorts.com',
        }, format='json')
        assert res_send.status_code == status.HTTP_200_OK
        assert res_send.data['success'] is True
        assert res_send.data['channel'] == 'email'
        assert len(mail.outbox) == 1
        match = re.search(r'\b(\d{6})\b', mail.outbox[0].body)
        assert match is not None
        otp_code = match.group(1)

        # 2. Verify OTP -> get verification_token
        res_verify = self.client.post(verify_url, {
            'channel': 'email',
            'email': 'founder@oceanicresorts.com',
            'otp': otp_code,
        }, format='json')
        assert res_verify.status_code == status.HTTP_200_OK
        assert res_verify.data['verified'] is True
        verification_token = res_verify.data['verification_token']

        # 3. Mismatched email rejected
        res_mismatch = self.client.post(register_url, {
            'email': 'other@oceanicresorts.com',
            'password': 'SecurePassword123!',
            'organization_name': 'Oceanic Resorts',
            'verification_token': verification_token,
        }, format='json')
        assert res_mismatch.status_code == status.HTTP_400_BAD_REQUEST

        # 4. Complete registration with matching email & token
        res_reg = self.client.post(register_url, {
            'email': 'founder@oceanicresorts.com',
            'password': 'SecurePassword123!',
            'organization_name': 'Oceanic Resorts',
            'first_name': 'Clara',
            'last_name': 'Vega',
            'verification_token': verification_token,
        }, format='json')
        assert res_reg.status_code == status.HTTP_201_CREATED
        assert res_reg.data['success'] is True
        assert res_reg.data['user']['is_email_verified'] is True
        assert res_reg.data['user']['is_phone_verified'] is False
        assert 'access' in res_reg.data
        assert 'refresh' in res_reg.data

        created_user = User.objects.get(email='founder@oceanicresorts.com')
        assert created_user.is_email_verified is True
        assert created_user.role == 'ORG_ADMIN'

        # 5. Token cannot be reused
        res_reuse = self.client.post(register_url, {
            'email': 'founder2@oceanicresorts.com',
            'password': 'SecurePassword123!',
            'organization_name': 'Oceanic Two',
            'verification_token': verification_token,
        }, format='json')
        assert res_reuse.status_code == status.HTTP_400_BAD_REQUEST

    def test_phone_otp_inline_registration(self, monkeypatch):
        captured = {}

        def fake_sms(phone_number, otp_code, expiry_minutes):
            captured['phone'] = phone_number
            captured['otp'] = otp_code

        monkeypatch.setattr('apps.accounts.services._dispatch_sms_otp', fake_sms)

        send_url = reverse('register_send_otp')
        register_url = reverse('register')

        res_send = self.client.post(send_url, {
            'channel': 'phone',
            'phone_number': '+1 (555) 234-5678',
        }, format='json')
        assert res_send.status_code == status.HTTP_200_OK
        assert res_send.data['channel'] == 'phone'
        assert captured['phone'] == '+15552345678'

        res_reg = self.client.post(register_url, {
            'email': 'owner@cresthotels.com',
            'phone_number': '+1 555-234-5678',
            'password': 'SecurePassword123!',
            'organization_name': 'Crest Hotels',
            'otp': captured['otp'],
            'otp_channel': 'phone',
        }, format='json')
        assert res_reg.status_code == status.HTTP_201_CREATED
        assert res_reg.data['user']['is_phone_verified'] is True
        assert res_reg.data['user']['is_email_verified'] is False
        assert res_reg.data['user']['phone_number'] == '+15552345678'

    def test_otp_resend_cooldown_and_max_attempts(self):
        mail.outbox.clear()
        send_url = reverse('register_send_otp')
        verify_url = reverse('register_verify_otp')

        res1 = self.client.post(send_url, {
            'channel': 'email',
            'email': 'cooldown@example.com',
        }, format='json')
        assert res1.status_code == status.HTTP_200_OK

        # Immediate resend blocked by cooldown
        res2 = self.client.post(send_url, {
            'channel': 'email',
            'email': 'cooldown@example.com',
        }, format='json')
        assert res2.status_code == status.HTTP_429_TOO_MANY_REQUESTS

        # 5 wrong attempts lock out the OTP
        for _ in range(5):
            res_bad = self.client.post(verify_url, {
                'channel': 'email',
                'email': 'cooldown@example.com',
                'otp': '000000',
            }, format='json')
            assert res_bad.status_code == status.HTTP_400_BAD_REQUEST

        otp_record = RegistrationOTP.objects.filter(target='cooldown@example.com').first()
        assert otp_record.is_consumed is True

        # Expired OTP rejected
        otp_record.is_consumed = False
        otp_record.attempts = 0
        otp_record.expires_at = timezone.now() - timedelta(minutes=1)
        otp_record.save()
        res_exp = self.client.post(verify_url, {
            'channel': 'email',
            'email': 'cooldown@example.com',
            'otp': '123456',
        }, format='json')
        assert res_exp.status_code == status.HTTP_400_BAD_REQUEST

    def test_login_sets_httponly_cookies_and_rich_user_context(self):
        from apps.properties.models import Property

        prop = Property.objects.create(
            organization=self.org, name="Grand Tower", code="GT-1",
            address="1 Plaza", city="NYC", state="NY", country="US",
        )
        self.user.assigned_properties.add(prop)

        login_res = self.client.post(reverse('token_obtain_pair'), {
            'email': 'manager@grandhorizon.com',
            'password': 'SecurePassword123!',
        }, format='json')
        assert login_res.status_code == status.HTTP_200_OK
        assert login_res.cookies['access_token']['httponly'] is True
        assert login_res.cookies['refresh_token']['httponly'] is True
        assert 'PROPERTY_MANAGER' in login_res.data['roles']
        assert 'reservations:manage' in login_res.data['permissions']
        assert 'pms' in login_res.data['enabled_modules']
        assert [p['code'] for p in login_res.data['accessible_properties']] == ['GT-1']

        # Cookie-based /me/ hydration returns full frontend user context
        cookie_client = APIClient()
        cookie_client.cookies['access_token'] = login_res.data['access']
        me_res = cookie_client.get(reverse('current_user'))
        assert me_res.status_code == status.HTTP_200_OK
        assert me_res.data['organization']['id'] == str(self.org.id)
        assert me_res.data['roles'] == ['PROPERTY_MANAGER']
        assert 'reservations:manage' in me_res.data['permissions']
        assert 'frontoffice' in me_res.data['enabled_modules']
        assert me_res.data['user']['assigned_property_ids'] == [str(prop.id)]

    def test_refresh_token_rotation_and_blacklist_replay_protection(self):
        login_res = self.client.post(reverse('token_obtain_pair'), {
            'email': 'manager@grandhorizon.com',
            'password': 'SecurePassword123!',
        }, format='json')
        refresh_1 = login_res.data['refresh']

        # Rotate via body
        ref_res = self.client.post(reverse('token_refresh'), {'refresh': refresh_1}, format='json')
        assert ref_res.status_code == status.HTTP_200_OK
        refresh_2 = ref_res.data['refresh']
        assert refresh_2 != refresh_1
        assert 'access_token' in ref_res.cookies

        # Replay of rotated refresh_1 rejected cleanly
        replay_res = self.client.post(reverse('token_refresh'), {'refresh': refresh_1}, format='json')
        assert replay_res.status_code == status.HTTP_401_UNAUTHORIZED

        # Cookie-based refresh using refresh_2 succeeds and rotates again
        cookie_client = APIClient()
        cookie_client.cookies['refresh_token'] = refresh_2
        cookie_ref = cookie_client.post(reverse('token_refresh'), {}, format='json')
        assert cookie_ref.status_code == status.HTTP_200_OK
        assert cookie_ref.data['refresh'] != refresh_2

    def test_logout_revokes_refresh_token_and_clears_cookies(self):
        login_res = self.client.post(reverse('token_obtain_pair'), {
            'email': 'manager@grandhorizon.com',
            'password': 'SecurePassword123!',
        }, format='json')
        access = login_res.data['access']
        refresh = login_res.data['refresh']

        auth_client = APIClient()
        auth_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")
        out_res = auth_client.post(
            reverse('token_logout'),
            {'refresh': refresh, 'logout_all': True},
            format='json',
        )
        assert out_res.status_code == status.HTTP_200_OK
        assert out_res.cookies['access_token'].value == ''
        assert out_res.cookies['refresh_token'].value == ''

        # Refresh token blacklisted and access token version revoked
        assert self.client.post(reverse('token_refresh'), {'refresh': refresh}, format='json').status_code == 401
        assert auth_client.get(reverse('current_user')).status_code == 401

    def test_cookie_auth_enforces_csrf_on_unsafe_methods(self):
        from apps.properties.models import Property

        prop = Property.objects.create(
            organization=self.org, name="CSRF Plaza", code="CSRF-1",
            address="9 St", city="NYC", state="NY", country="US",
        )
        login_res = self.client.post(reverse('token_obtain_pair'), {
            'email': 'manager@grandhorizon.com',
            'password': 'SecurePassword123!',
        }, format='json')
        access = login_res.data['access']

        csrf_client = APIClient(enforce_csrf_checks=True)
        csrf_client.cookies['access_token'] = access

        # Safe GET works via HttpOnly cookie
        assert csrf_client.get(reverse('current_user')).status_code == status.HTTP_200_OK

        # Unsafe POST without CSRF header fails closed (403)
        denied = csrf_client.post(
            reverse('switch_property'),
            {'property_id': str(prop.id)},
            format='json',
        )
        assert denied.status_code == status.HTTP_403_FORBIDDEN

        # Obtain CSRF cookie and send double-submit header -> succeeds
        csrf_init = csrf_client.get(reverse('csrf_token'))
        assert csrf_init.status_code == status.HTTP_200_OK
        csrf_token = csrf_client.cookies['csrftoken'].value
        allowed = csrf_client.post(
            reverse('switch_property'),
            {'property_id': str(prop.id)},
            format='json',
            HTTP_X_CSRFTOKEN=csrf_token,
        )
        assert allowed.status_code == status.HTTP_200_OK

    def test_change_password_enforces_validators_and_revokes_existing_tokens(self):
        login_res = self.client.post(reverse('token_obtain_pair'), {
            'email': 'manager@grandhorizon.com',
            'password': 'SecurePassword123!',
        }, format='json')
        access = login_res.data['access']
        refresh = login_res.data['refresh']

        auth_client = APIClient()
        auth_client.credentials(HTTP_AUTHORIZATION=f"Bearer {access}")

        # Weak / short password rejected by Django validators
        weak_res = auth_client.post(reverse('change_password'), {
            'old_password': 'SecurePassword123!',
            'new_password': '123',
        }, format='json')
        assert weak_res.status_code == status.HTTP_400_BAD_REQUEST

        # Strong password change succeeds and revokes old access + refresh tokens
        ok_res = auth_client.post(reverse('change_password'), {
            'old_password': 'SecurePassword123!',
            'new_password': 'NewStrongPassword!99',
        }, format='json')
        assert ok_res.status_code == status.HTTP_200_OK

        assert auth_client.get(reverse('current_user')).status_code == status.HTTP_401_UNAUTHORIZED
        assert self.client.post(reverse('token_refresh'), {'refresh': refresh}, format='json').status_code == status.HTTP_401_UNAUTHORIZED

    def test_otp_password_reset_and_no_secret_in_logs(self, caplog):
        mail.outbox.clear()
        login_res = self.client.post(reverse('token_obtain_pair'), {
            'email': 'manager@grandhorizon.com',
            'password': 'SecurePassword123!',
        }, format='json')
        old_access = login_res.data['access']

        # Unknown email still returns 200 (anti-enumeration) without sending mail
        unk_res = self.client.post(reverse('password_reset_request'), {
            'channel': 'email',
            'email': 'nobody@example.com',
        }, format='json')
        assert unk_res.status_code == status.HTTP_200_OK
        assert len(mail.outbox) == 0

        # Active user receives email OTP
        req_res = self.client.post(reverse('password_reset_request'), {
            'channel': 'email',
            'email': 'manager@grandhorizon.com',
        }, format='json')
        assert req_res.status_code == status.HTTP_200_OK
        assert len(mail.outbox) == 1
        otp_code = re.search(r'\b(\d{6})\b', mail.outbox[0].body).group(1)

        # Verify reset OTP for verification_token
        ver_res = self.client.post(reverse('verify_otp'), {
            'channel': 'email',
            'email': 'manager@grandhorizon.com',
            'otp': otp_code,
            'purpose': 'password_reset',
        }, format='json')
        assert ver_res.status_code == status.HTTP_200_OK
        reset_token = ver_res.data['verification_token']

        # Confirm reset with strong password
        conf_res = self.client.post(reverse('password_reset_confirm'), {
            'email': 'manager@grandhorizon.com',
            'verification_token': reset_token,
            'new_password': 'ResetPasswordStrong!77',
        }, format='json')
        assert conf_res.status_code == status.HTTP_200_OK

        # Old access token revoked; replay blocked; new password works
        old_client = APIClient()
        old_client.credentials(HTTP_AUTHORIZATION=f"Bearer {old_access}")
        assert old_client.get(reverse('current_user')).status_code == status.HTTP_401_UNAUTHORIZED

        replay_res = self.client.post(reverse('password_reset_confirm'), {
            'email': 'manager@grandhorizon.com',
            'verification_token': reset_token,
            'new_password': 'AnotherStrongPassword!88',
        }, format='json')
        assert replay_res.status_code == status.HTTP_400_BAD_REQUEST

        new_login = self.client.post(reverse('token_obtain_pair'), {
            'email': 'manager@grandhorizon.com',
            'password': 'ResetPasswordStrong!77',
        }, format='json')
        assert new_login.status_code == status.HTTP_200_OK

        # Phone OTP logging never exposes raw 6-digit OTP code in log records
        from apps.accounts.services import _dispatch_sms_otp
        caplog.set_level('INFO')
        _dispatch_sms_otp('+15551234567', '987654', 10)
        assert '987654' not in caplog.text

    def test_user_deactivation_activation_and_privilege_escalation_guards(self):
        org_admin = User.objects.create_user(
            email="orgadmin@grandhorizon.com", username="gh_orgadmin", password="SecurePassword123!",
            organization=self.org, role="ORG_ADMIN",
        )
        superadmin = User.objects.create_superuser(
            email="platform@omni.com", username="sa_omni", password="SecurePassword123!",
            organization=self.org, role="SUPER_ADMIN",
        )

        # Manager logs in first
        mgr_login = self.client.post(reverse('token_obtain_pair'), {
            'email': 'manager@grandhorizon.com',
            'password': 'SecurePassword123!',
        }, format='json')
        mgr_access = mgr_login.data['access']

        admin_client = APIClient()
        admin_client.force_authenticate(user=org_admin)

        # ORG_ADMIN cannot see or deactivate SUPER_ADMIN even in same org
        assert admin_client.post(f"/api/v1/auth/users/{superadmin.id}/deactivate/").status_code == 404

        # ORG_ADMIN cannot self-deactivate
        assert admin_client.post(f"/api/v1/auth/users/{org_admin.id}/deactivate/").status_code == 400

        # ORG_ADMIN deactivates manager -> active JWT revoked + login blocked
        deact_res = admin_client.post(f"/api/v1/auth/users/{self.user.id}/deactivate/")
        assert deact_res.status_code == status.HTTP_200_OK
        assert deact_res.data['is_active'] is False

        mgr_client = APIClient()
        mgr_client.credentials(HTTP_AUTHORIZATION=f"Bearer {mgr_access}")
        assert mgr_client.get(reverse('current_user')).status_code == status.HTTP_401_UNAUTHORIZED

        # Reactivate restores login capability
        act_res = admin_client.post(f"/api/v1/auth/users/{self.user.id}/activate/")
        assert act_res.status_code == status.HTTP_200_OK
        assert act_res.data['is_active'] is True

    def test_django_admin_user_change_and_add_views_render(self):
        from django.test import Client

        superadmin = User.objects.create_superuser(
            email="adminpanel@omni.com",
            username="sa_adminpanel",
            password="SecurePassword123!",
            role="SUPER_ADMIN",
        )
        django_client = Client()
        django_client.force_login(superadmin)

        change_res = django_client.get(f"/admin/accounts/user/{self.user.id}/change/")
        assert change_res.status_code == 200

        add_res = django_client.get("/admin/accounts/user/add/")
        assert add_res.status_code == 200

    def test_send_otp_delivery_failure_rolls_back_record_and_returns_503(self):
        from unittest.mock import patch
        from apps.accounts.models import RegistrationOTP

        target_email = "smtpfail@example.com"
        with patch("apps.accounts.services.send_mail", side_effect=ConnectionRefusedError("SMTP down")):
            res = self.client.post(
                reverse("register_send_otp"),
                {"channel": "email", "email": target_email},
                format="json",
            )

        assert res.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
        assert res.data["success"] is False
        assert RegistrationOTP.objects.filter(target=target_email).count() == 0

    def test_admin_create_user_derives_username_when_omitted(self):
        org_admin = User.objects.create_user(
            email="staffmgr@grandhorizon.com",
            username="gh_staffmgr",
            password="SecurePassword123!",
            organization=self.org,
            role="ORG_ADMIN",
        )
        admin_client = APIClient()
        admin_client.force_authenticate(user=org_admin)

        res1 = admin_client.post(
            "/api/v1/auth/users/",
            {
                "email": "frontstaff@example.com",
                "first_name": "Staff",
                "last_name": "FrontDesk",
                "password": "StrongStaffPass!2026",
                "role": "FRONT_DESK",
            },
            format="json",
        )
        assert res1.status_code == status.HTTP_201_CREATED
        assert res1.data["username"] == "frontstaff"
        assert res1.data["role"] == "FRONT_DESK"

        # Same email local-part from another domain auto-deduplicates username cleanly
        res2 = admin_client.post(
            "/api/v1/auth/users/",
            {
                "email": "frontstaff@otherdomain.com",
                "first_name": "Staff Two",
                "last_name": "FrontDesk",
                "password": "StrongStaffPass!2026",
                "role": "FRONT_DESK",
            },
            format="json",
        )
        assert res2.status_code == status.HTTP_201_CREATED
        assert res2.data["username"].startswith("frontstaff_")
