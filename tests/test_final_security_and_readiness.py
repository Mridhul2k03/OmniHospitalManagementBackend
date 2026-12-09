"""
Final Security Audit, Hardening & Infrastructure Readiness Tests (Segment 14):
- Mass-assignment protection on Property, GuestProfile, & Room PATCH/PUT
- File upload extension, size, empty-file, & filename traversal validation
- Scoped API rate limiting (429 RATE_LIMITED on OTP endpoints)
- ORM SQL-injection parameterization safety across search filters
- Health (/api/v1/health/) & Readiness (/api/v1/ready/) probes (200 healthy, 503 degraded)
- Production settings invariants (secure cookies, SSL redirect, X-Frame-Options, Redis, WS policy)
"""
from types import SimpleNamespace
from decimal import Decimal
from unittest.mock import patch
import pytest
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.guests.models import GuestProfile
from apps.organizations.models import Organization
from apps.properties.models import Property
from apps.rooms.models import Room, RoomType
from common.storage import validate_uploaded_file


@pytest.mark.django_db
class TestFinalSecurityAndReadiness:
    def setup_method(self):
        self.org_a = Organization.objects.create(
            name="Fortress Hotels", code="FORTRESS", contact_email="sec@fortress.example"
        )
        self.org_b = Organization.objects.create(
            name="Rival Hotels", code="RIVAL", contact_email="sec@rival.example"
        )
        self.prop_a = Property.objects.create(
            organization=self.org_a, name="Fortress Alpha", code="FRT-A",
            address="1 Guard Way", city="Chicago", country="US",
            contact_email="a@fortress.example", contact_phone="+13125550101",
        )
        self.prop_b = Property.objects.create(
            organization=self.org_b, name="Rival Beta", code="RVL-B",
            address="2 Rival Rd", city="Miami", country="US",
            contact_email="b@rival.example", contact_phone="+13055550102",
        )
        self.rt_a = RoomType.objects.create(
            property=self.prop_a, name="Vault King", code="VLK", base_price=Decimal("220.00")
        )
        self.room_a = Room.objects.create(
            property=self.prop_a, room_type=self.rt_a, room_number="101", status="AVAILABLE"
        )
        self.guest_a = GuestProfile.objects.create(
            organization=self.org_a, first_name="Jane", last_name="Doe", email="jane@guest.example"
        )
        self.admin_a = User.objects.create_user(
            username="sec_admin_a", email="admin@fortress.example", password="Password123!",
            first_name="Alex", last_name="Admin", role="ORG_ADMIN", organization=self.org_a,
        )
        self.admin_a.assigned_properties.add(self.prop_a)

    def _client(self, user=None):
        c = APIClient()
        if user:
            c.force_authenticate(user=user)
        return c

    def test_mass_assignment_and_room_state_bypass_prevented(self):
        client = self._client(self.admin_a)

        # Non-superadmin cannot reassign Property.organization via PATCH
        prop_patch = client.patch(
            f"/api/v1/properties/{self.prop_a.id}/",
            {"organization": str(self.org_b.id), "name": "Fortress Alpha Updated"},
            format="json",
        )
        assert prop_patch.status_code == status.HTTP_200_OK
        self.prop_a.refresh_from_db()
        assert self.prop_a.organization_id == self.org_a.id
        assert self.prop_a.name == "Fortress Alpha Updated"

        # Non-superadmin cannot reassign GuestProfile.organization via PATCH
        guest_patch = client.patch(
            f"/api/v1/guests/{self.guest_a.id}/",
            {"organization": str(self.org_b.id), "first_name": "Janet"},
            format="json",
        )
        assert guest_patch.status_code == status.HTTP_200_OK
        self.guest_a.refresh_from_db()
        assert self.guest_a.organization_id == self.org_a.id
        assert self.guest_a.first_name == "Janet"

        # Direct Room PATCH cannot bypass state machine or reassign to Org B property
        bad_prop_room = client.patch(
            f"/api/v1/rooms/{self.room_a.id}/",
            {"property": str(self.prop_b.id)},
            format="json",
        )
        assert bad_prop_room.status_code == status.HTTP_403_FORBIDDEN

        # Invalid transition AVAILABLE -> CLEANING (skipping OCCUPIED/DIRTY? Note check common/pms_states)
        # Transition AVAILABLE -> CHECKED_IN is invalid enum, or DIRTY -> AVAILABLE requires CLEANING/INSPECTING
        self.room_a.status = "DIRTY"
        self.room_a.save(update_fields=["status"])
        bypass_room = client.patch(
            f"/api/v1/rooms/{self.room_a.id}/",
            {"status": "OCCUPIED"},
            format="json",
        )
        assert bypass_room.status_code == status.HTTP_400_BAD_REQUEST

    def test_file_upload_validation_and_sql_injection_safety(self):
        valid_pdf = SimpleUploadedFile("invoice.pdf", b"%PDF-1.4\n%%EOF", content_type="application/pdf")
        assert validate_uploaded_file(valid_pdf) == "invoice.pdf"

        bad_ext = SimpleUploadedFile("payload.exe", b"MZ", content_type="application/octet-stream")
        with pytest.raises(DjangoValidationError):
            validate_uploaded_file(bad_ext)

        empty_file = SimpleUploadedFile("empty.png", b"", content_type="image/png")
        with pytest.raises(DjangoValidationError):
            validate_uploaded_file(empty_file)

        traversal = SimpleNamespace(name="../../etc/passwd.png", size=7)
        with pytest.raises(DjangoValidationError):
            validate_uploaded_file(traversal)

        oversized = SimpleUploadedFile("big.csv", b"a" * 200, content_type="text/csv")
        with pytest.raises(DjangoValidationError):
            validate_uploaded_file(oversized, max_bytes=100)

        # SQL injection payloads in search parameters remain cleanly parameterized
        client = self._client(self.admin_a)
        sqli_resp = client.get("/api/v1/rooms/?search=' OR '1'='1'; DROP TABLE rooms_room;--")
        assert sqli_resp.status_code == status.HTTP_200_OK
        assert sqli_resp.data["meta"]["count"] == 0

    def test_otp_rate_limiting_and_health_readiness_probes(self):
        anon = self._client()
        from django.core.cache import cache
        from rest_framework.throttling import ScopedRateThrottle
        cache.clear()

        with patch.dict(ScopedRateThrottle.THROTTLE_RATES, {"auth_otp": "2/min", "anon": "100/min"}):
            r1 = anon.post("/api/v1/auth/send-otp/", {"email": "t1@example.com", "channel": "email"}, format="json")
            r2 = anon.post("/api/v1/auth/send-otp/", {"email": "t2@example.com", "channel": "email"}, format="json")
            r3 = anon.post("/api/v1/auth/send-otp/", {"email": "t3@example.com", "channel": "email"}, format="json")
            assert r1.status_code == status.HTTP_200_OK
            assert r2.status_code == status.HTTP_200_OK
            assert r3.status_code == status.HTTP_429_TOO_MANY_REQUESTS
            assert r3.data["error"]["code"] == "RATE_LIMITED"

        # Health & Readiness probes return 200 when healthy
        h_ok = anon.get("/api/v1/health/")
        assert h_ok.status_code == status.HTTP_200_OK
        assert h_ok.data["status"] == "healthy"

        r_ok = anon.get("/api/v1/ready/")
        assert r_ok.status_code == status.HTTP_200_OK
        assert r_ok.data["status"] == "ready"
        assert r_ok.data["checks"]["database"] == "operational"

        # Readiness returns 503 when channel layer or cache fails
        with patch("channels.layers.get_channel_layer", return_value=None):
            r_deg = anon.get("/api/v1/ready/")
            assert r_deg.status_code == status.HTTP_503_SERVICE_UNAVAILABLE
            assert r_deg.data["status"] == "not_ready"

    def test_production_settings_hardening_invariants(self):
        from config.settings import production as prod
        assert prod.DEBUG is False
        assert prod.SECURE_SSL_REDIRECT is True
        assert prod.SESSION_COOKIE_SECURE is True
        assert prod.CSRF_COOKIE_SECURE is True
        assert prod.X_FRAME_OPTIONS == "DENY"
        assert prod.WS_ALLOW_QUERY_TOKEN is False
        assert prod.CHANNEL_LAYERS["default"]["BACKEND"] == "channels_redis.core.RedisChannelLayer"
        assert prod.CACHES["default"]["BACKEND"] == "django.core.cache.backends.redis.RedisCache"
