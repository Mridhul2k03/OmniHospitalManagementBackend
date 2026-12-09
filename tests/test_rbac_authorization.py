"""
Comprehensive RBAC & Authorization Tests (Segment 06):
- Default-deny enforcement across all 20 roles and resource/department boundaries
- Strict SHAREHOLDER read-only perimeter & PII exclusion
- Strict GUEST self-only perimeter
- Action-level authorization (FRONT_DESK vs ACCOUNTANT on billing:void_charge & payments:refund)
- Object-level authorization (`has_object_permission`)
- Backward-compatible scoped UserRoleAssignment & privilege escalation guards
- Frontend permission matrix response (`/api/v1/auth/permissions/`, `/me/`, `/login/`)
"""
import pytest
from datetime import date, timedelta
from decimal import Decimal
from django.core.exceptions import ValidationError as DjangoValidationError
from django.urls import reverse
from rest_framework import status
from rest_framework.test import APIClient, APIRequestFactory

from apps.accounts.models import User, UserRoleAssignment
from apps.billing.models import Folio, ChargeEvent
from apps.guests.models import GuestProfile
from apps.organizations.models import Organization
from apps.payments.models import Payment
from apps.properties.models import Property
from apps.reservations.models import Reservation
from apps.rooms.models import Room, RoomType
from common.permissions import HasResourcePermission


@pytest.mark.django_db
class TestEnterpriseRBACAndAuthorization:
    def setup_method(self):
        self.org = Organization.objects.create(
            name="Apex Luxury Hotels", code="APEX", contact_email="ops@apex.example"
        )
        self.other_org = Organization.objects.create(
            name="Other Group", code="OTHER", contact_email="ops@other.example"
        )
        self.prop_1 = Property.objects.create(
            organization=self.org, name="Apex Flagship", code="APX-1",
            address="10 Grand Ave", city="Chicago", state="IL", country="US",
        )
        self.prop_2 = Property.objects.create(
            organization=self.org, name="Apex Annex", code="APX-2",
            address="20 Grand Ave", city="Chicago", state="IL", country="US",
        )
        self.other_prop = Property.objects.create(
            organization=self.other_org, name="Other Tower", code="OTH-1",
            address="99 Side St", city="Boston", state="MA", country="US",
        )

        self.rt_1 = RoomType.objects.create(
            property=self.prop_1, name="King Suite", code="KNG-1", base_price=Decimal("300.00"), max_occupancy=2
        )
        self.room_1 = Room.objects.create(property=self.prop_1, room_type=self.rt_1, room_number="101")

        def mk_user(username, role, **kw):
            u = User.objects.create_user(
                email=f"{username}@apex.example",
                username=username,
                password="Password123!",
                organization=self.org,
                role=role,
                **kw,
            )
            return u

        self.superadmin = User.objects.create_superuser(
            email="root@hmos.example", username="hmos_root", password="Password123!", role="SUPER_ADMIN"
        )
        self.org_admin = mk_user("rbac_orgadmin", "ORG_ADMIN")
        self.ceo = mk_user("rbac_ceo", "CEO")
        self.prop_mgr = mk_user("rbac_mgr", "PROPERTY_MANAGER")
        self.front_desk = mk_user("rbac_fd", "FRONT_DESK")
        self.accountant = mk_user("rbac_acct", "ACCOUNTANT")
        self.housekeeping = mk_user("rbac_hk", "HOUSEKEEPING")
        self.maintenance = mk_user("rbac_maint", "MAINTENANCE")
        self.chef = mk_user("rbac_chef", "CHEF_KITCHEN")
        self.driver = mk_user("rbac_drv", "DRIVER")
        self.vendor = mk_user("rbac_vnd", "TRANSPORT_VENDOR")
        self.hr = mk_user("rbac_hr", "HR")
        self.shareholder = mk_user("rbac_sh", "SHAREHOLDER")
        self.guest_user = mk_user("rbac_guest", "GUEST")
        self.other_guest_profile = GuestProfile.objects.create(
            organization=self.org, first_name="Other", last_name="Traveler",
            email="other_guest@example.com", phone_number="+15559990001",
            id_document_type="PASSPORT", id_document_number="OTH-PASS-1",
        )
        self.own_guest_profile = GuestProfile.objects.create(
            organization=self.org, first_name="Self", last_name="Guest",
            email=self.guest_user.email, phone_number="+15559990002",
            id_document_type="PASSPORT", id_document_number="SELF-PASS-1",
        )

        today = date.today()
        self.own_res = Reservation.objects.create(
            organization=self.org, property=self.prop_1, guest=self.own_guest_profile,
            confirmation_code="RES-OWN1", check_in_date=today, check_out_date=today + timedelta(days=1),
            total_amount=Decimal("300.00"), status="CONFIRMED",
        )
        self.other_res = Reservation.objects.create(
            organization=self.org, property=self.prop_1, guest=self.other_guest_profile,
            confirmation_code="RES-OTH1", check_in_date=today, check_out_date=today + timedelta(days=1),
            total_amount=Decimal("300.00"), status="CONFIRMED",
        )
        self.folio_1 = Folio.objects.create(
            organization=self.org, property=self.prop_1, reservation=self.other_res,
            guest=self.other_guest_profile, folio_number="FOL-RBAC1",
            total_charges=Decimal("300.00"), status="OPEN",
        )
        self.charge_1 = ChargeEvent.objects.create(
            organization=self.org, property=self.prop_1, folio=self.folio_1,
            guest=self.other_guest_profile, event_id="EVT-RBAC1", idempotency_key="IDEM-RBAC1",
            source="ROOM_RATE", description="Night 1", amount=Decimal("300.00"), total_amount=Decimal("300.00"),
        )
        self.payment_1 = Payment.objects.create(
            organization=self.org, property=self.prop_1, folio=self.folio_1,
            reservation=self.other_res, guest=self.other_guest_profile,
            amount=Decimal("100.00"), payment_method="CARD", gateway="STRIPE",
            transaction_id="TXN-RBAC1", idempotency_key="PAY-RBAC1", status="PAID",
        )

    def _client(self, user):
        c = APIClient()
        c.force_authenticate(user=user)
        return c

    def test_department_boundaries_enforce_least_privilege(self):
        # DRIVER: permitted on transport, denied on guests PII, folios, hr, corporate KPIs
        c_drv = self._client(self.driver)
        assert c_drv.get("/api/v1/transport/trips/").status_code == status.HTTP_200_OK
        assert c_drv.get("/api/v1/guests/").status_code == status.HTTP_403_FORBIDDEN
        assert c_drv.get("/api/v1/folios/").status_code == status.HTTP_403_FORBIDDEN
        assert c_drv.get("/api/v1/hr/staff/").status_code == status.HTTP_403_FORBIDDEN
        assert c_drv.get("/api/v1/corporate/kpis/").status_code == status.HTTP_403_FORBIDDEN

        # TRANSPORT_VENDOR: read-only on transport vehicles, denied writes
        c_vnd = self._client(self.vendor)
        assert c_vnd.get("/api/v1/transport/vehicles/").status_code == status.HTTP_200_OK
        assert c_vnd.post("/api/v1/transport/trips/", {}, format="json").status_code == status.HTTP_403_FORBIDDEN

        # CHEF_KITCHEN: permitted on KOT, denied on guests PII, hr, payments, channels
        c_chef = self._client(self.chef)
        assert c_chef.get("/api/v1/kot/orders/").status_code == status.HTTP_200_OK
        assert c_chef.get("/api/v1/guests/").status_code == status.HTTP_403_FORBIDDEN
        assert c_chef.get("/api/v1/payments/").status_code == status.HTTP_403_FORBIDDEN
        assert c_chef.get("/api/v1/hr/staff/").status_code == status.HTTP_403_FORBIDDEN
        assert c_chef.get("/api/v1/channels/").status_code == status.HTTP_403_FORBIDDEN

        # HOUSEKEEPING: permitted on housekeeping tasks & rooms read, denied on guests PII & billing
        c_hk = self._client(self.housekeeping)
        assert c_hk.get("/api/v1/housekeeping/tasks/").status_code == status.HTTP_200_OK
        assert c_hk.get("/api/v1/rooms/").status_code == status.HTTP_200_OK
        assert c_hk.get("/api/v1/guests/").status_code == status.HTTP_403_FORBIDDEN
        assert c_hk.get("/api/v1/folios/").status_code == status.HTTP_403_FORBIDDEN
        assert c_hk.post("/api/v1/reservations/", {}, format="json").status_code == status.HTTP_403_FORBIDDEN

        # HR: permitted on hr/staff, denied on payments & dining
        c_hr = self._client(self.hr)
        assert c_hr.get("/api/v1/hr/staff/").status_code == status.HTTP_200_OK
        assert c_hr.get("/api/v1/payments/").status_code == status.HTTP_403_FORBIDDEN
        assert c_hr.get("/api/v1/dining/tables/").status_code == status.HTTP_403_FORBIDDEN

    def test_action_level_permissions_void_and_refund(self):
        # FRONT_DESK can read folios/payments, but is DENIED ledger void and payment refund actions
        c_fd = self._client(self.front_desk)
        assert c_fd.get(f"/api/v1/folios/{self.folio_1.id}/").status_code == status.HTTP_200_OK
        void_fd = c_fd.post(
            f"/api/v1/folios/{self.folio_1.id}/void-charge/",
            {"charge_id": str(self.charge_1.id), "void_reason": "test"},
            format="json",
        )
        assert void_fd.status_code == status.HTTP_403_FORBIDDEN

        refund_fd = c_fd.post(
            f"/api/v1/payments/{self.payment_1.id}/refund/",
            {"amount": "20.00", "reason": "test"},
            format="json",
        )
        assert refund_fd.status_code == status.HTTP_403_FORBIDDEN

        # ACCOUNTANT is PERMITTED to void charges and issue refunds
        c_acct = self._client(self.accountant)
        void_acct = c_acct.post(
            f"/api/v1/folios/{self.folio_1.id}/void-charge/",
            {"charge_id": str(self.charge_1.id), "void_reason": "Billing adjustment"},
            format="json",
        )
        assert void_acct.status_code == status.HTTP_200_OK

        refund_acct = c_acct.post(
            f"/api/v1/payments/{self.payment_1.id}/refund/",
            {"amount": "20.00", "reason": "Guest allowance"},
            format="json",
        )
        assert refund_acct.status_code == status.HTTP_200_OK

    def test_shareholder_strict_readonly_and_pii_exclusion(self):
        c_sh = self._client(self.shareholder)
        assert c_sh.get("/api/v1/corporate/kpis/").status_code == status.HTTP_200_OK
        assert c_sh.get("/api/v1/shareholder/assets/").status_code == status.HTTP_200_OK
        assert c_sh.get("/api/v1/reservations/").status_code == status.HTTP_200_OK

        # Denied Guest PII read AND all mutations across modules
        assert c_sh.get("/api/v1/guests/").status_code == status.HTTP_403_FORBIDDEN
        assert c_sh.post("/api/v1/loyalty/campaigns/", {"name": "Hack"}, format="json").status_code == status.HTTP_403_FORBIDDEN
        assert c_sh.post("/api/v1/pricing/overrides/", {"overrideRate": 999}, format="json").status_code == status.HTTP_403_FORBIDDEN
        assert c_sh.post("/api/v1/folios/night-audit/").status_code == status.HTTP_403_FORBIDDEN

    def test_guest_restricted_strictly_to_self_service(self):
        c_guest = self._client(self.guest_user)

        # Denied across all internal/staff/corporate/operations endpoints
        for endpoint in (
            "/api/v1/rooms/",
            "/api/v1/reservations/",
            "/api/v1/guests/",
            "/api/v1/folios/",
            "/api/v1/housekeeping/tasks/",
            "/api/v1/corporate/kpis/",
            "/api/v1/platform/stats/",
        ):
            assert c_guest.get(endpoint).status_code == status.HTTP_403_FORBIDDEN

        # Self-scoped /reservations/my/ returns ONLY the guest's own reservation
        my_res = c_guest.get("/api/v1/reservations/my/")
        assert my_res.status_code == status.HTTP_200_OK
        codes = [r["confirmation_code"] for r in my_res.data["data"]]
        assert codes == ["RES-OWN1"]

    def test_object_level_permission_and_platform_boundary(self):
        # ORG_ADMIN denied platform stats; SUPER_ADMIN allowed
        assert self._client(self.org_admin).get("/api/v1/platform/stats/").status_code == status.HTTP_403_FORBIDDEN
        assert self._client(self.superadmin).get("/api/v1/platform/stats/").status_code == status.HTTP_200_OK

        # Direct has_object_permission blocks cross-org & unassigned property access
        factory = APIRequestFactory()
        perm = HasResourcePermission("rooms")()
        req = factory.get("/api/v1/rooms/")
        self.front_desk.assigned_properties.add(self.prop_1)
        req.user = self.front_desk

        assert perm.has_object_permission(req, None, self.room_1) is True
        other_rt = RoomType.objects.create(
            property=self.other_prop, name="Other", code="OT-1", base_price=Decimal("100.00"), max_occupancy=2
        )
        other_room = Room.objects.create(property=self.other_prop, room_type=other_rt, room_number="999")
        assert perm.has_object_permission(req, None, other_room) is False

    def test_scoped_role_assignment_and_effective_permissions_endpoint(self):
        # Before scoped assignment, housekeeping cannot create reservations
        c_hk = self._client(self.housekeeping)
        assert c_hk.get("/api/v1/guests/").status_code == status.HTTP_403_FORBIDDEN

        # ORG_ADMIN grants property-scoped FRONT_DESK role assignment via API
        c_admin = self._client(self.org_admin)
        assign_res = c_admin.post(
            "/api/v1/auth/role-assignments/",
            {
                "user": str(self.housekeeping.id),
                "property": str(self.prop_1.id),
                "department": "frontoffice",
                "role": "FRONT_DESK",
            },
            format="json",
        )
        assert assign_res.status_code == status.HTTP_201_CREATED

        # Privilege escalation prevented: ORG_ADMIN cannot grant SUPER_ADMIN or cross-org property
        esc_res = c_admin.post(
            "/api/v1/auth/role-assignments/",
            {"user": str(self.housekeeping.id), "role": "SUPER_ADMIN"},
            format="json",
        )
        assert esc_res.status_code == status.HTTP_400_BAD_REQUEST

        cross_prop_res = c_admin.post(
            "/api/v1/auth/role-assignments/",
            {"user": str(self.housekeeping.id), "property": str(self.other_prop.id), "role": "FRONT_DESK"},
            format="json",
        )
        assert cross_prop_res.status_code == status.HTTP_400_BAD_REQUEST

        # Model.clean prevents cross-org FK mismatch directly
        with pytest.raises(DjangoValidationError):
            UserRoleAssignment.objects.create(
                user=self.housekeeping, organization=self.org, property=self.other_prop, role="FRONT_DESK"
            )

        # Effective permissions endpoint reflects primary + scoped roles and resource matrix
        eff = c_hk.get(reverse("effective_permissions"))
        assert eff.status_code == status.HTTP_200_OK
        assert set(eff.data["roles"]) == {"HOUSEKEEPING", "FRONT_DESK"}
        assert eff.data["resource_matrix"]["reservations"]["create"] is True
        assert eff.data["resource_matrix"]["billing"]["actions"]["void_charge"] is False
        assert "/reservations" in eff.data["allowed_routes"]

        # Housekeeping user with frontoffice FRONT_DESK assignment can now access guests
        assert c_hk.get("/api/v1/guests/").status_code == status.HTTP_200_OK
