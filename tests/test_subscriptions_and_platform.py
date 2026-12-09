"""
Comprehensive SaaS Platform & Subscription Entitlement Tests (Segment 07):
- Configurable SubscriptionPlan limits (properties, users, rooms, modules, feature_flags)
- Plan upgrade & downgrade enforcement (over-limit downgrade rejection)
- Suspended, expired, and trial-expired tenant blocking + safe ORG_ADMIN recovery & SuperAdmin exceptions
- Real MRR, ARR, and recognized revenue from configured plans & PAID billing records (no fake pricing)
- Persisted PlatformAuditLog querying & filtering + live DB/cache health probe
"""
import pytest
from datetime import timedelta
from decimal import Decimal
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APIClient

from apps.accounts.models import User
from apps.organizations.models import (
    Organization,
    OrganizationSubscription,
    SubscriptionBillingRecord,
    SubscriptionPlan,
)
from apps.properties.models import Property
from apps.rooms.models import Room, RoomType
from common.context import clear_current_property, clear_current_tenant


@pytest.mark.django_db
class TestSaaSPlatformAndSubscriptions:
    def setup_method(self):
        clear_current_property()
        clear_current_tenant()

        self.superadmin = User.objects.create_superuser(
            email="saas_root@omni.example",
            username="saas_root",
            password="SecurePassword123!",
            role="SUPER_ADMIN",
        )
        self.starter_plan = SubscriptionPlan.objects.create(
            code="STARTER",
            name="Starter Plan",
            monthly_price=Decimal("100.00"),
            annual_price=Decimal("1000.00"),
            enabled_modules=["pms", "frontoffice", "rooms", "reservations", "guests", "billing", "payments"],
            max_properties=1,
            max_users=2,
            max_rooms=2,
            feature_flags={"loyalty": False, "corporate": False},
        )
        self.enterprise_plan = SubscriptionPlan.objects.create(
            code="ENTERPRISE",
            name="Enterprise Plan",
            monthly_price=Decimal("500.00"),
            annual_price=Decimal("5000.00"),
            enabled_modules=[
                "pms", "frontoffice", "rooms", "reservations", "guests",
                "billing", "payments", "loyalty", "corporate", "dining",
            ],
            max_properties=None,
            max_users=None,
            max_rooms=None,
            feature_flags={"loyalty": True, "corporate": True},
        )

        self.org = Organization.objects.create(
            name="Horizon Starter",
            code="HORIZON-S",
            contact_email="admin@horizon.example",
            subscription_tier="STARTER",
        )
        self.sub = OrganizationSubscription.objects.create(
            organization=self.org,
            plan=self.starter_plan,
            status="ACTIVE",
        )
        self.org_admin = User.objects.create_user(
            email="admin@horizon.example",
            username="horizon_admin",
            password="SecurePassword123!",
            organization=self.org,
            role="ORG_ADMIN",
        )
        self.staff = User.objects.create_user(
            email="desk@horizon.example",
            username="horizon_desk",
            password="SecurePassword123!",
            organization=self.org,
            role="FRONT_DESK",
        )
        self.prop_1 = Property.objects.create(
            organization=self.org,
            name="Horizon Flagship",
            code="HRZ-1",
            address="100 Hotel Rd",
            city="Austin",
            state="TX",
            country="US",
        )
        self.rt_1 = RoomType.objects.create(
            property=self.prop_1, name="Standard", code="STD-1", base_price=Decimal("150.00"), max_occupancy=2
        )

    def teardown_method(self):
        clear_current_property()
        clear_current_tenant()

    def _auth_client(self, user):
        c = APIClient()
        c.force_authenticate(user=user)
        return c

    def test_module_and_resource_limits_enforced_from_configured_plan(self):
        c_admin = self._auth_client(self.org_admin)

        # STARTER plan blocks unentitled modules (loyalty/dining) even for ORG_ADMIN
        assert c_admin.get("/api/v1/loyalty/tiers/").status_code == status.HTTP_403_FORBIDDEN
        assert c_admin.get("/api/v1/dining/tables/").status_code == status.HTTP_403_FORBIDDEN

        # STARTER plan allows entitled modules (reservations)
        assert c_admin.get("/api/v1/reservations/").status_code == status.HTTP_200_OK

        # Property limit (max_properties=1 already occupied by prop_1) blocks creating a 2nd property
        p2_res = c_admin.post("/api/v1/properties/", {
            "organization": str(self.org.id),
            "name": "Horizon Second",
            "code": "HRZ-2",
            "address": "200 Hotel Rd",
            "city": "Austin",
            "state": "TX",
            "country": "US",
            "postal_code": "78701",
            "contact_email": "p2@horizon.example",
            "contact_phone": "+15125550102",
        }, format="json")
        assert p2_res.status_code == status.HTTP_403_FORBIDDEN

        # User limit (max_users=2 already occupied by org_admin + staff) blocks creating a 3rd user
        u3_res = c_admin.post("/api/v1/auth/users/", {
            "email": "extra@horizon.example",
            "username": "extra_staff",
            "password": "StrongPassword!99",
            "role": "FRONT_DESK",
        }, format="json")
        assert u3_res.status_code == status.HTTP_403_FORBIDDEN

        # Room limit (max_rooms=2): 2 allowed, 3rd denied
        for num in ("101", "102"):
            assert c_admin.post("/api/v1/rooms/", {
                "property": str(self.prop_1.id),
                "room_type": str(self.rt_1.id),
                "room_number": num,
            }, format="json").status_code == status.HTTP_201_CREATED
        assert c_admin.post("/api/v1/rooms/", {
            "property": str(self.prop_1.id),
            "room_type": str(self.rt_1.id),
            "room_number": "103",
        }, format="json").status_code == status.HTTP_403_FORBIDDEN

    def test_plan_upgrade_unlocks_modules_and_overquota_downgrade_blocked(self):
        c_admin = self._auth_client(self.org_admin)

        # Upgrade to ENTERPRISE via switch-plan
        up_res = c_admin.post("/api/v1/organizations/switch-plan/", {"subscription_tier": "ENTERPRISE"}, format="json")
        assert up_res.status_code == status.HTTP_200_OK
        assert up_res.data["subscription_tier"] == "enterprise"

        # Loyalty module is now unlocked, and 2nd property creation succeeds
        assert c_admin.get("/api/v1/loyalty/tiers/").status_code == status.HTTP_200_OK
        p2_res = c_admin.post("/api/v1/properties/", {
            "organization": str(self.org.id),
            "name": "Horizon Second",
            "code": "HRZ-2",
            "address": "200 Hotel Rd",
            "city": "Austin",
            "state": "TX",
            "country": "US",
            "postal_code": "78701",
            "contact_email": "p2@horizon.example",
            "contact_phone": "+15125550102",
        }, format="json")
        assert p2_res.status_code == status.HTTP_201_CREATED

        # Attempt downgrade back to STARTER (max_properties=1 while org now has 2) -> rejected 400
        down_res = c_admin.post("/api/v1/organizations/switch-plan/", {"subscription_tier": "STARTER"}, format="json")
        assert down_res.status_code == status.HTTP_400_BAD_REQUEST

    def test_suspended_and_trial_expired_org_blocking_and_recovery_exceptions(self):
        from rest_framework_simplejwt.tokens import RefreshToken

        c_sa = self._auth_client(self.superadmin)
        # Suspend org via Platform API
        tog = c_sa.post(f"/api/v1/platform/tenants/{self.org.id}/toggle-status/")
        assert tog.status_code == status.HTTP_200_OK
        assert tog.data["is_active"] is False

        # Non-admin staff JWT blocked cleanly (403 SUBSCRIPTION_INACTIVE) at middleware on operational endpoint
        staff_token = str(RefreshToken.for_user(self.staff).access_token)
        c_staff_jwt = APIClient()
        c_staff_jwt.credentials(HTTP_AUTHORIZATION=f"Bearer {staff_token}")
        blocked_staff = c_staff_jwt.get("/api/v1/reservations/")
        assert blocked_staff.status_code == status.HTTP_403_FORBIDDEN
        assert blocked_staff.json()["code"] == "SUBSCRIPTION_INACTIVE"

        # ORG_ADMIN JWT ALSO blocked on operational endpoints, EXCEPT safe subscription recovery endpoints!
        admin_token = str(RefreshToken.for_user(self.org_admin).access_token)
        c_admin_jwt = APIClient()
        c_admin_jwt.credentials(HTTP_AUTHORIZATION=f"Bearer {admin_token}")
        assert c_admin_jwt.get("/api/v1/reservations/").status_code == status.HTTP_403_FORBIDDEN
        assert c_admin_jwt.get("/api/v1/organizations/subscription/").status_code == status.HTTP_200_OK
        assert c_admin_jwt.get("/api/v1/auth/me/").status_code == status.HTTP_200_OK

        # ORG_ADMIN recovers subscription via switch-plan, restoring operational access
        rec_res = c_admin_jwt.post("/api/v1/organizations/switch-plan/", {"subscription_tier": "ENTERPRISE"}, format="json")
        assert rec_res.status_code == status.HTTP_200_OK
        assert c_staff_jwt.get("/api/v1/reservations/").status_code == status.HTTP_200_OK

        # Trial expiration also blocks operational access cleanly
        self.sub.refresh_from_db()
        self.sub.status = "TRIAL"
        self.sub.trial_ends_at = timezone.now() - timedelta(days=1)
        self.sub.save()
        assert c_staff_jwt.get("/api/v1/reservations/").status_code == status.HTTP_403_FORBIDDEN

    def test_real_mrr_arr_metrics_audit_logs_and_health_probe(self):
        # Set org_2 on Enterprise custom contract + mark a billing record PAID
        org_2 = Organization.objects.create(
            name="Regal Group", code="REGAL", contact_email="billing@regal.example", subscription_tier="ENTERPRISE"
        )
        sub_2 = OrganizationSubscription.objects.create(
            organization=org_2,
            plan=self.enterprise_plan,
            status="ACTIVE",
            contracted_monthly_amount=Decimal("750.00"),
        )
        SubscriptionBillingRecord.objects.create(
            organization=org_2,
            subscription=sub_2,
            invoice_number="INV-SUB-001",
            amount=Decimal("750.00"),
            status="PAID",
            paid_at=timezone.now(),
        )

        # Platform MRR = 100.00 (horizon STARTER plan) + 750.00 (regal contracted) = 850.00; ARR = 10200.00
        c_sa = self._auth_client(self.superadmin)
        stats_res = c_sa.get(reverse("platform-stats"))
        assert stats_res.status_code == status.HTTP_200_OK
        assert stats_res.data["mrr"] == 850.0
        assert stats_res.data["arr"] == 10200.0
        assert stats_res.data["recognized_subscription_revenue"] == 750.0
        assert stats_res.data["paying_tenants"] == 2

        # When both plans have 0 price & no contract override, MRR reports 0.00 honestly (no fake pricing)
        self.starter_plan.monthly_price = Decimal("0.00")
        self.starter_plan.save()
        sub_2.contracted_monthly_amount = Decimal("0.00")
        sub_2.save()
        zero_stats = c_sa.get(reverse("platform-stats"))
        assert zero_stats.data["mrr"] == 0.0
        assert zero_stats.data["arr"] == 0.0

        # Real persisted PlatformAuditLog records created via tenant toggle/tier actions
        c_sa.post(f"/api/v1/platform/tenants/{self.org.id}/toggle-status/")
        audit_res = c_sa.get(reverse("platform-audit-logs"), {"action": "TENANT_SUSPENDED"})
        assert audit_res.status_code == status.HTTP_200_OK
        assert audit_res.data["count"] >= 1
        assert audit_res.data["results"][0]["action"] == "TENANT_SUSPENDED"

        # Health endpoint runs real DB + cache probes
        health_res = c_sa.get(reverse("platform-health"))
        assert health_res.status_code == status.HTTP_200_OK
        assert health_res.data["database"] == "operational"
        assert health_res.data["cache"] == "operational"
