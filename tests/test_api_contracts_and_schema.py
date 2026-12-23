"""
Comprehensive API Standardization, OpenAPI Schema & Backward Compatibility Tests (Segment 13):
- OpenAPI /api/schema/, Swagger UI, and ReDoc HTTP 200 & zero-error schema generation
- schema.yml synchronization with live router paths and BearerAuth security scheme
- Standardized error envelopes (400/401/403/404) with X-Correlation-ID meta propagation
- Standard pagination ({success, data, results, meta}), filtering, searching, ordering
- ISO-8601 datetimes, Decimal monetary fields, and preserved camelCase / snake_case contracts
- Frontend user context, effective permissions, module entitlements, & tenant/property switching
"""
from decimal import Decimal
from pathlib import Path
import yaml
import pytest
from drf_spectacular.generators import SchemaGenerator
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.organizations.models import Organization
from apps.pricing.models import DemandBand, DynamicPricingRule
from apps.properties.models import Property
from apps.rooms.models import Room, RoomType


@pytest.mark.django_db
class TestAPIStandardizationAndContracts:
    def setup_method(self):
        self.org = Organization.objects.create(
            name="Contract Crest Hospitality",
            code="CONTRACT",
            contact_email="api@contract.example",
            subscription_tier="ENTERPRISE",
        )
        self.prop = Property.objects.create(
            organization=self.org,
            name="Contract Palace",
            code="CNT-1",
            address="1 API Plaza",
            city="Austin",
            country="US",
            contact_email="p@contract.example",
            contact_phone="+15125550199",
        )
        self.rt = RoomType.objects.create(
            property=self.prop, name="Standard King", code="SDK", base_price=Decimal("180.00")
        )
        self.r1 = Room.objects.create(property=self.prop, room_type=self.rt, room_number="201", status="AVAILABLE")
        self.r2 = Room.objects.create(property=self.prop, room_type=self.rt, room_number="202", status="AVAILABLE")
        self.r3 = Room.objects.create(property=self.prop, room_type=self.rt, room_number="301", status="OCCUPIED")

        DynamicPricingRule.objects.create(
            organization=self.org, room_type=self.rt, demand_band=DemandBand.NORMAL, surge_multiplier=Decimal("1.00")
        )

        self.admin = User.objects.create_user(
            username="contract_admin",
            email="admin@contract.example",
            password="Password123!",
            first_name="Cora",
            last_name="Admin",
            role="ORG_ADMIN",
            organization=self.org,
        )
        self.admin.assigned_properties.add(self.prop)

        self.hk = User.objects.create_user(
            username="contract_hk",
            email="hk@contract.example",
            password="Password123!",
            first_name="Hank",
            last_name="Housekeeping",
            role="HOUSEKEEPING",
            organization=self.org,
        )
        self.hk.assigned_properties.add(self.prop)

    def _client(self, user=None):
        c = APIClient()
        if user:
            c.force_authenticate(user=user)
        return c

    def test_openapi_schema_swagger_redoc_and_schema_yml_sync(self):
        client = self._client()
        schema_resp = client.get("/api/schema/")
        assert schema_resp.status_code == status.HTTP_200_OK

        swagger_resp = client.get("/api/schema/swagger-ui/")
        assert swagger_resp.status_code == status.HTTP_200_OK
        assert "text/html" in swagger_resp["Content-Type"]

        redoc_resp = client.get("/api/schema/redoc/")
        assert redoc_resp.status_code == status.HTTP_200_OK
        assert "text/html" in redoc_resp["Content-Type"]

        generator = SchemaGenerator()
        live_schema = generator.get_schema(public=True)
        assert "BearerAuth" in live_schema["components"]["securitySchemes"]
        assert "/api/v1/auth/login/" in live_schema["paths"]
        assert "/api/v1/events/replay/" in live_schema["paths"]
        assert "/api/v1/pricing/effective-rates/" in live_schema["paths"]

        disk_schema = yaml.safe_load(Path("schema.yml").read_text(encoding="utf-8"))
        assert set(live_schema["paths"].keys()) == set(disk_schema["paths"].keys())

    def test_standardized_error_envelopes_and_correlation_id(self):
        corr_id = "req-seg13-corr-001"
        anon = self._client()
        r401 = anon.get("/api/v1/rooms/", HTTP_X_CORRELATION_ID=corr_id)
        assert r401.status_code == status.HTTP_401_UNAUTHORIZED
        assert r401.data["success"] is False
        assert r401.data["error"]["code"] == "AUTHENTICATION_FAILED"
        assert r401.data["meta"]["request_id"] == corr_id
        assert r401["X-Correlation-ID"] == corr_id

        c_hk = self._client(self.hk)
        r403 = c_hk.get("/api/v1/corporate/kpis/", HTTP_X_CORRELATION_ID=corr_id)
        assert r403.status_code == status.HTTP_403_FORBIDDEN
        assert r403.data["success"] is False
        assert r403.data["error"]["code"] == "PERMISSION_DENIED"
        assert r403.data["meta"]["request_id"] == corr_id

        c_admin = self._client(self.admin)
        r404 = c_admin.get("/api/v1/rooms/00000000-0000-0000-0000-000000000999/")
        assert r404.status_code == status.HTTP_404_NOT_FOUND
        assert r404.data["success"] is False
        assert r404.data["error"]["code"] == "NOT_FOUND"

        r400 = c_admin.post("/api/v1/auth/send-otp/", {"target": "", "channel": "email"}, format="json")
        assert r400.status_code == status.HTTP_400_BAD_REQUEST
        assert r400.data["success"] is False
        assert r400.data["error"]["code"] == "VALIDATION_ERROR"

    def test_pagination_filtering_searching_ordering_and_casing_compatibility(self):
        c_admin = self._client(self.admin)

        # Standard ViewSet pagination + search + filter + ordering (snake_case contract preserved)
        rooms_resp = c_admin.get("/api/v1/rooms/?page=1&page_size=2&search=20&ordering=-room_number")
        assert rooms_resp.status_code == status.HTTP_200_OK
        assert rooms_resp.data["success"] is True
        assert rooms_resp.data["meta"]["count"] == 2
        assert rooms_resp.data["meta"]["page_size"] == 2
        assert rooms_resp.data["meta"]["current_page"] == 1
        assert [r["room_number"] for r in rooms_resp.data["results"]] == ["202", "201"]
        assert rooms_resp.data["data"] == rooms_resp.data["results"]

        # RoomType preserves Decimal money serialization (snake_case)
        rt_resp = c_admin.get(f"/api/v1/rooms/types/{self.rt.id}/")
        assert rt_resp.status_code == status.HTTP_200_OK
        assert rt_resp.data["base_price"] == "180.00"

        # Pricing & Loyalty preserve unpaginated camelCase frontend contracts
        pr_resp = c_admin.get("/api/v1/pricing/rules/")
        assert pr_resp.status_code == status.HTTP_200_OK
        assert isinstance(pr_resp.data, list)
        assert pr_resp.data[0]["roomTypeName"] == "Standard King"
        assert pr_resp.data[0]["calculatedRate"] == 180.0

        loy_resp = c_admin.get("/api/v1/loyalty/tiers/")
        assert loy_resp.status_code == status.HTTP_200_OK
        assert "silverCount" in loy_resp.data

    def test_frontend_user_context_permissions_and_switching_contracts(self):
        c_admin = self._client(self.admin)

        me_resp = c_admin.get("/api/v1/auth/me/")
        assert me_resp.status_code == status.HTTP_200_OK
        for key in ("id", "email", "role", "roles"):
            assert key in me_resp.data["user"], key
        for key in (
            "user", "organization", "active_tenant", "accessible_tenants",
            "accessible_properties", "roles", "permissions", "resource_matrix",
            "enabled_modules", "allowed_routes", "scopes",
        ):
            assert key in me_resp.data, key

        perm_resp = c_admin.get("/api/v1/auth/permissions/")
        assert perm_resp.status_code == status.HTTP_200_OK
        assert "rooms:view" in perm_resp.data["permissions"]
        assert "/rooms" in perm_resp.data["allowed_routes"]
        assert "subscription" in perm_resp.data

        sw_prop = c_admin.post("/api/v1/auth/switch-property/", {"property_id": str(self.prop.id)}, format="json")
        assert sw_prop.status_code == status.HTTP_200_OK
        assert sw_prop.data["active_property"]["id"] == str(self.prop.id)

        sw_tenant = c_admin.post("/api/v1/auth/switch-tenant/", {"tenant_id": str(self.org.id)}, format="json")
        assert sw_tenant.status_code == status.HTTP_200_OK
        assert sw_tenant.data["active_tenant"]["id"] == str(self.org.id)

    def test_room_type_property_resolution_and_validation(self):
        # 1. Organization with zero properties gets clear 400 VALIDATION_ERROR instead of misleading 403
        empty_org = Organization.objects.create(
            name="Fresh Empty Org",
            code="FRESHORG",
            contact_email="fresh@contract.example",
            subscription_tier="ENTERPRISE",
        )
        fresh_admin = User.objects.create_user(
            email="freshadmin@contract.example",
            username="freshadmin",
            password="SecurePassword123!",
            organization=empty_org,
            role="ORG_ADMIN",
        )
        c_fresh = self._client(fresh_admin)
        no_prop_res = c_fresh.post(
            "/api/v1/rooms/types/",
            {
                "name": "Deluxe Category",
                "base_price": 300,
                "max_occupancy": 2,
                "base_occupancy": 2,
                "description": "",
                "property": "",
            },
            format="json",
        )
        assert no_prop_res.status_code == status.HTTP_400_BAD_REQUEST
        assert no_prop_res.data["error"]["code"] == "VALIDATION_ERROR"
        assert "property" in no_prop_res.data["error"]["details"]

        # 2. Organization with an active property auto-resolves blank/omitted property -> 201 Created
        c_admin = self._client(self.admin)
        ok_res = c_admin.post(
            "/api/v1/rooms/types/",
            {
                "name": "Executive Suite",
                "base_price": 300,
                "max_occupancy": 2,
                "base_occupancy": 2,
                "description": "",
                "property": "",
            },
            format="json",
        )
        assert ok_res.status_code == status.HTTP_201_CREATED
        assert str(ok_res.data["property"]) == str(self.prop.id)

        # 3. Invalid occupancy constraints return clean 400 instead of DB 500
        bad_occ_res = c_admin.post(
            "/api/v1/rooms/types/",
            {
                "name": "Invalid Occ",
                "base_price": 150,
                "base_occupancy": 4,
                "max_occupancy": 2,
                "property": str(self.prop.id),
            },
            format="json",
        )
        assert bad_occ_res.status_code == status.HTTP_400_BAD_REQUEST
        assert bad_occ_res.data["error"]["code"] == "VALIDATION_ERROR"

        # 4. Property-restricted user with unauthorized property scope gets 403
        prop_b = Property.objects.create(
            organization=self.org,
            name="Contract Annex",
            code="CNT-B",
            address="2 Contract Rd",
            city="Austin",
            state="TX",
            country="US",
            postal_code="78702",
            contact_email="annex@contract.example",
            contact_phone="+15125550102",
        )
        mgr_a = User.objects.create_user(
            email="mgra@contract.example",
            username="mgra_contract",
            password="SecurePassword123!",
            organization=self.org,
            role="PROPERTY_MANAGER",
        )
        mgr_a.assigned_properties.add(self.prop)
        from rest_framework_simplejwt.tokens import RefreshToken

        mgr_client = APIClient()
        mgr_token = str(RefreshToken.for_user(mgr_a).access_token)
        mgr_client.credentials(HTTP_AUTHORIZATION=f"Bearer {mgr_token}")

        # Explicit unauthorized sibling property returns 403
        forbidden_explicit = mgr_client.post(
            "/api/v1/rooms/types/",
            {
                "name": "Unauthorized Category",
                "base_price": 200,
                "max_occupancy": 2,
                "base_occupancy": 1,
                "property": str(prop_b.id),
            },
            format="json",
        )
        assert forbidden_explicit.status_code == status.HTTP_403_FORBIDDEN

        # Unauthorized X-Property-ID header returns 403 via TenantMiddleware
        forbidden_res = mgr_client.post(
            "/api/v1/rooms/types/",
            {
                "name": "Unauthorized Category 2",
                "base_price": 200,
                "max_occupancy": 2,
                "base_occupancy": 1,
                "property": "",
            },
            format="json",
            HTTP_X_PROPERTY_ID=str(prop_b.id),
        )
        assert forbidden_res.status_code == status.HTTP_403_FORBIDDEN
