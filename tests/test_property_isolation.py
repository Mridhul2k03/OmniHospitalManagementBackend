"""
Comprehensive security and isolation tests for Segment 04:
- Organization-level & Property-level isolation + Multi-property access
- JWT middleware enforcement, X-Tenant-ID / X-Property-ID validation, SuperAdmin fail-closed & auditing
- IDOR prevention across direct object IDs, FK assignments, nested serializers, self-service wizard
- Bulk operations, KPI reports, CSV/PDF exports
- Tenant-aware background tasks, caching, file storage, and WebSocket subscriptions
"""
import asyncio
import pytest
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied, ValidationError as DjangoValidationError
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.accounts.serializers import UserSerializer
from apps.billing.models import Folio, ChargeEvent
from apps.guests.models import GuestProfile
from apps.organizations.models import Organization
from apps.properties.models import Property
from apps.reservations.models import Reservation, ReservationRoom
from apps.rooms.models import Room, RoomType
from apps.operations.consumers import HMOSGatewayConsumer
from common.context import (
    clear_current_property,
    clear_current_tenant,
    get_current_property,
    get_current_tenant,
    set_current_property,
    set_current_tenant,
)
from common.storage import assert_tenant_storage_path, tenant_upload_path
from common.tenancy.cache import tenant_cache_get, tenant_cache_set
from common.tenancy.tasks import tenant_task, tenant_task_context


def _jwt_client(user, tenant_id=None, property_id=None):
    client = APIClient()
    token = str(RefreshToken.for_user(user).access_token)
    headers = {"HTTP_AUTHORIZATION": f"Bearer {token}"}
    if tenant_id is not None:
        headers["HTTP_X_TENANT_ID"] = str(tenant_id)
    if property_id is not None:
        headers["HTTP_X_PROPERTY_ID"] = str(property_id)
    client.credentials(**headers)
    return client


@pytest.mark.django_db
class TestTenantAndPropertyIsolationSecurity:
    def setup_method(self):
        clear_current_property()
        clear_current_tenant()

        self.org_a = Organization.objects.create(
            name="Alpha Hospitality Group",
            code="ALPHA",
            contact_email="ops@alpha.example",
        )
        self.org_b = Organization.objects.create(
            name="Beta Resorts International",
            code="BETA",
            contact_email="ops@beta.example",
        )

        # Org A properties: P1, P2, P3
        self.prop_a1 = Property.objects.create(
            organization=self.org_a, name="Alpha Downtown", code="ALP-1",
            address="100 Main St", city="New York", state="NY", country="US",
        )
        self.prop_a2 = Property.objects.create(
            organization=self.org_a, name="Alpha Airport", code="ALP-2",
            address="200 Jet Way", city="New York", state="NY", country="US",
        )
        self.prop_a3 = Property.objects.create(
            organization=self.org_a, name="Alpha Beachfront", code="ALP-3",
            address="300 Ocean Ave", city="Miami", state="FL", country="US",
        )

        # Org B property: B1
        self.prop_b1 = Property.objects.create(
            organization=self.org_b, name="Beta Grand", code="BET-1",
            address="900 Sunset Blvd", city="LA", state="CA", country="US",
        )

        # Users
        self.admin_a = User.objects.create_user(
            email="admin_a@alpha.example", username="admin_a", password="Password123!",
            organization=self.org_a, role="ORG_ADMIN",
        )
        self.staff_a1 = User.objects.create_user(
            email="staff_a1@alpha.example", username="staff_a1", password="Password123!",
            organization=self.org_a, role="FRONT_DESK",
        )
        self.staff_a1.assigned_properties.add(self.prop_a1)

        self.multi_prop_mgr = User.objects.create_user(
            email="mgr_a12@alpha.example", username="mgr_a12", password="Password123!",
            organization=self.org_a, role="PROPERTY_MANAGER",
        )
        self.multi_prop_mgr.assigned_properties.add(self.prop_a1, self.prop_a2)

        self.staff_b1 = User.objects.create_user(
            email="staff_b1@beta.example", username="staff_b1", password="Password123!",
            organization=self.org_b, role="FRONT_DESK",
        )
        self.staff_b1.assigned_properties.add(self.prop_b1)

        self.superadmin = User.objects.create_superuser(
            email="root@omni.example", username="root_sa", password="Password123!",
            organization=None, role="SUPER_ADMIN",
        )

        # RoomTypes & Rooms
        self.rt_a1 = RoomType.objects.create(
            property=self.prop_a1, name="Deluxe A1", code="DLX-A1", base_price=Decimal("200.00"), max_occupancy=2,
        )
        self.rt_a2 = RoomType.objects.create(
            property=self.prop_a2, name="Deluxe A2", code="DLX-A2", base_price=Decimal("250.00"), max_occupancy=2,
        )
        self.rt_a3 = RoomType.objects.create(
            property=self.prop_a3, name="Suite A3", code="SUI-A3", base_price=Decimal("450.00"), max_occupancy=4,
        )
        self.rt_b1 = RoomType.objects.create(
            property=self.prop_b1, name="Beta Royal", code="ROY-B1", base_price=Decimal("500.00"), max_occupancy=2,
        )

        self.room_a1 = Room.objects.create(property=self.prop_a1, room_type=self.rt_a1, room_number="101")
        self.room_a1_alt = Room.objects.create(property=self.prop_a1, room_type=self.rt_a1, room_number="102")
        self.room_a2 = Room.objects.create(property=self.prop_a2, room_type=self.rt_a2, room_number="201")
        self.room_a3 = Room.objects.create(property=self.prop_a3, room_type=self.rt_a3, room_number="301")
        self.room_b1 = Room.objects.create(property=self.prop_b1, room_type=self.rt_b1, room_number="B101")

        # Guests, Reservations, Folios
        self.guest_a = GuestProfile.objects.create(
            organization=self.org_a, first_name="Alice", last_name="Alpha",
            email="alice@guest.example", phone_number="+15550001",
            id_document_type="PASSPORT", id_document_number="P-A1",
        )
        self.guest_b = GuestProfile.objects.create(
            organization=self.org_b, first_name="Bob", last_name="Beta",
            email="bob@guest.example", phone_number="+15550002",
            id_document_type="PASSPORT", id_document_number="P-B1",
        )

        today = date.today()
        self.res_a1 = Reservation.objects.create(
            organization=self.org_a, property=self.prop_a1, guest=self.guest_a,
            confirmation_code="RES-ALP1", check_in_date=today, check_out_date=today + timedelta(days=2),
            total_amount=Decimal("400.00"), status="CONFIRMED",
        )
        ReservationRoom.objects.create(
            reservation=self.res_a1, room_type=self.rt_a1, nightly_rate=Decimal("200.00"),
            allocated_room=self.room_a1,
        )
        self.res_a2 = Reservation.objects.create(
            organization=self.org_a, property=self.prop_a2, guest=self.guest_a,
            confirmation_code="RES-ALP2", check_in_date=today, check_out_date=today + timedelta(days=2),
            total_amount=Decimal("500.00"), status="CONFIRMED",
        )
        ReservationRoom.objects.create(
            reservation=self.res_a2, room_type=self.rt_a2, nightly_rate=Decimal("250.00"),
            allocated_room=self.room_a2,
        )
        self.res_b1 = Reservation.objects.create(
            organization=self.org_b, property=self.prop_b1, guest=self.guest_b,
            confirmation_code="RES-BET1", check_in_date=today, check_out_date=today + timedelta(days=2),
            total_amount=Decimal("1000.00"), status="CONFIRMED",
        )
        ReservationRoom.objects.create(
            reservation=self.res_b1, room_type=self.rt_b1, nightly_rate=Decimal("500.00"),
            allocated_room=self.room_b1,
        )

        self.folio_a1 = Folio.objects.create(
            organization=self.org_a, property=self.prop_a1, reservation=self.res_a1,
            guest=self.guest_a, folio_number="FOL-A1", total_charges=Decimal("400.00"), status="OPEN",
        )
        self.folio_a2 = Folio.objects.create(
            organization=self.org_a, property=self.prop_a2, reservation=self.res_a2,
            guest=self.guest_a, folio_number="FOL-A2", total_charges=Decimal("500.00"), status="OPEN",
        )
        self.folio_b1 = Folio.objects.create(
            organization=self.org_b, property=self.prop_b1, reservation=self.res_b1,
            guest=self.guest_b, folio_number="FOL-B1", total_charges=Decimal("1000.00"), status="OPEN",
        )
        ChargeEvent.objects.create(
            organization=self.org_a, property=self.prop_a1, folio=self.folio_a1,
            guest=self.guest_a, event_id="EVT-A1", idempotency_key="IDEM-A1",
            source="ROOM_RATE", description="Charge A1-Only", amount=Decimal("400.00"),
            total_amount=Decimal("400.00"), posted_by=self.admin_a,
        )
        ChargeEvent.objects.create(
            organization=self.org_a, property=self.prop_a2, folio=self.folio_a2,
            guest=self.guest_a, event_id="EVT-A2", idempotency_key="IDEM-A2",
            source="ROOM_RATE", description="Charge A2-Secret", amount=Decimal("500.00"),
            total_amount=Decimal("500.00"), posted_by=self.admin_a,
        )
        ChargeEvent.objects.create(
            organization=self.org_b, property=self.prop_b1, folio=self.folio_b1,
            guest=self.guest_b, event_id="EVT-B1", idempotency_key="IDEM-B1",
            source="ROOM_RATE", description="Charge B1-Secret", amount=Decimal("1000.00"),
            total_amount=Decimal("1000.00"), posted_by=self.staff_b1,
        )

    def teardown_method(self):
        clear_current_property()
        clear_current_tenant()

    # ── 1. Tenant Switching & JWT Middleware Enforcement ──

    def test_jwt_cross_tenant_header_spoofing_blocked_403(self):
        client = _jwt_client(self.staff_a1, tenant_id=self.org_b.id)
        resp = client.get("/api/v1/reservations/")
        assert resp.status_code == 403
        assert get_current_tenant() is None

        resp_switch = _jwt_client(self.staff_a1).post(
            "/api/v1/auth/switch-tenant/", {"tenant_id": str(self.org_b.id)}, format="json"
        )
        assert resp_switch.status_code == 403

        resp_retrieve = _jwt_client(self.staff_a1).get(f"/api/v1/auth/tenants/{self.org_b.id}/")
        assert resp_retrieve.status_code in (403, 404)

    def test_superadmin_fails_closed_without_tenant_and_audits_cross_tenant(self):
        # SuperAdmin with NO organization and NO X-Tenant-ID sees 0 records everywhere
        client_no_tenant = _jwt_client(self.superadmin)
        resp_res = client_no_tenant.get("/api/v1/reservations/")
        assert resp_res.status_code == 200
        assert len(resp_res.data.get("results", resp_res.data)) == 0

        resp_kpi = client_no_tenant.get("/api/v1/corporate/kpis/")
        assert resp_kpi.status_code == 200
        assert resp_kpi.data["data"]["summary"]["total_properties"] == 0

        # SuperAdmin WITH explicit X-Tenant-ID switches cleanly and logs an audit event
        with patch("common.tenancy.middleware.emit_audit_event") as mock_audit:
            client_b = _jwt_client(self.superadmin, tenant_id=self.org_b.id)
            resp_b = client_b.get("/api/v1/reservations/")
            assert resp_b.status_code == 200
            items = resp_b.data.get("results", resp_b.data)
            assert [r["confirmation_code"] for r in items] == ["RES-BET1"]
            assert any(
                call.kwargs.get("action") == "SUPERADMIN_CROSS_TENANT_ACCESS"
                for call in mock_audit.call_args_list
            )

    # ── 2. Property Isolation & Multi-Property Access ──

    def test_single_property_staff_isolated_from_sibling_properties_and_direct_ids(self):
        client_a1 = _jwt_client(self.staff_a1, tenant_id=self.org_a.id)

        # Rooms list only shows P1 rooms
        rooms_resp = client_a1.get("/api/v1/rooms/")
        assert rooms_resp.status_code == 200
        room_nums = {r["room_number"] for r in rooms_resp.data.get("results", rooms_resp.data)}
        assert room_nums == {"101", "102"}

        # Direct IDOR to P2 room, P2 reservation, and Org B room all fail
        assert client_a1.get(f"/api/v1/rooms/{self.room_a2.id}/").status_code == 404
        assert client_a1.get(f"/api/v1/rooms/{self.room_b1.id}/").status_code == 404
        assert client_a1.get(f"/api/v1/reservations/{self.res_a2.id}/").status_code == 404

        # IDOR on operational POST endpoints (check-in, payment create, room transfer)
        resp_checkin = client_a1.post(
            "/api/v1/frontoffice/check-in/",
            {"reservation_id": str(self.res_a2.id), "room_id": str(self.room_a2.id), "is_id_verified": True},
            format="json",
        )
        assert resp_checkin.status_code == 404
        assert "application/json" in resp_checkin["Content-Type"]

        resp_pay = client_a1.post(
            "/api/v1/payments/",
            {"folio_id": str(self.folio_a2.id), "amount": "50.00"},
            format="json",
        )
        assert resp_pay.status_code == 404

        resp_transfer = client_a1.post(
            f"/api/v1/rooms/{self.room_a1.id}/transfer/",
            {"target_room_id": str(self.room_a2.id)},
            format="json",
        )
        assert resp_transfer.status_code == 404

    def test_multi_property_access_and_property_switching(self):
        client_mgr = _jwt_client(self.multi_prop_mgr, tenant_id=self.org_a.id)

        # Multi-property manager sees P1 & P2, NOT P3
        rooms_resp = client_mgr.get("/api/v1/rooms/")
        assert rooms_resp.status_code == 200
        room_nums = {r["room_number"] for r in rooms_resp.data.get("results", rooms_resp.data)}
        assert room_nums == {"101", "102", "201"}
        assert "301" not in room_nums

        # Switch property via endpoint succeeds for P2, blocked for P3 & B1
        ok_switch = client_mgr.post("/api/v1/auth/switch-property/", {"property_id": str(self.prop_a2.id)}, format="json")
        assert ok_switch.status_code == 200
        assert ok_switch.data["active_property"]["code"] == "ALP-2"

        bad_switch_p3 = client_mgr.post("/api/v1/auth/switch-property/", {"property_id": str(self.prop_a3.id)}, format="json")
        assert bad_switch_p3.status_code == 403

        bad_switch_b1 = client_mgr.post("/api/v1/auth/switch-property/", {"property_id": str(self.prop_b1.id)}, format="json")
        assert bad_switch_b1.status_code == 403

        # X-Property-ID narrows multi-property view strictly to P2
        scoped_p2 = _jwt_client(self.multi_prop_mgr, tenant_id=self.org_a.id, property_id=self.prop_a2.id)
        p2_rooms = scoped_p2.get("/api/v1/rooms/")
        assert p2_rooms.status_code == 200
        assert {r["room_number"] for r in p2_rooms.data.get("results", p2_rooms.data)} == {"201"}

        # X-Property-ID pointing to unauthorized P3 fails at middleware (403)
        spoof_p3 = _jwt_client(self.multi_prop_mgr, tenant_id=self.org_a.id, property_id=self.prop_a3.id)
        assert spoof_p3.get("/api/v1/rooms/").status_code == 403

        # CurrentUserView reports accessible properties accurately
        me_resp = scoped_p2.get("/api/v1/auth/me/")
        assert me_resp.status_code == 200
        assert {p["code"] for p in me_resp.data["accessible_properties"]} == {"ALP-1", "ALP-2"}
        assert me_resp.data["active_property"]["code"] == "ALP-2"

    # ── 3. Model, FK, Nested Serializer, and Contactless Wizard Validation ──

    def test_cross_tenant_fk_and_serializer_validation_blocked(self):
        # Model.save() rejects property owned by another organization
        with pytest.raises(DjangoValidationError):
            Folio.objects.create(
                organization=self.org_a,
                property=self.prop_b1,
                reservation=self.res_a1,
                guest=self.guest_a,
                folio_number="BAD-FK-01",
            )

        # UserSerializer rejects assigning Org B properties to Org A user
        ser = UserSerializer(
            data={
                "email": "crossprop@alpha.example",
                "username": "crossprop",
                "role": "FRONT_DESK",
                "organization": str(self.org_a.id),
                "assigned_properties": [str(self.prop_b1.id)],
            }
        )
        assert not ser.is_valid()
        assert "assigned_properties" in ser.errors

        # Org Admin A cannot create a user with Org B or SUPER_ADMIN via API
        admin_client = _jwt_client(self.admin_a, tenant_id=self.org_a.id)
        esc_resp = admin_client.post(
            "/api/v1/auth/users/",
            {
                "email": "escalated@alpha.example",
                "username": "escalated_user",
                "password": "Password123!",
                "role": "SUPER_ADMIN",
                "organization": str(self.org_b.id),
            },
            format="json",
        )
        assert esc_resp.status_code == 400

        # Self-service check-in wizard requires X-Tenant-ID when anonymous and blocks cross-tenant confirmation code
        anon = APIClient()
        no_tenant_wiz = anon.post("/api/v1/reservations/wizard-submit/", {"reservation_code": "RES-BET1"}, format="json")
        assert no_tenant_wiz.status_code == 403

        wrong_tenant_wiz = anon.post(
            "/api/v1/reservations/wizard-submit/",
            {"reservation_code": "RES-BET1"},
            format="json",
            HTTP_X_TENANT_ID=str(self.org_a.id),
        )
        assert wrong_tenant_wiz.status_code == 404
        assert wrong_tenant_wiz.data["error"]["code"] == "NOT_FOUND"

    # ── 4. Bulk Operations, Reports, and Exports ──

    def test_bulk_night_audit_reports_and_csv_export_strictly_scoped(self):
        client_a1 = _jwt_client(self.staff_a1, tenant_id=self.org_a.id)

        # Night audit only counts P1 open folios ($400.00), never P2 ($500.00) or Org B ($1000.00)
        audit_resp = client_a1.post("/api/v1/folios/night-audit/")
        assert audit_resp.status_code == 200
        assert audit_resp.data["open_folios_count"] == 1
        assert audit_resp.data["total_daily_revenue"] == 400.0

        # GL CSV export only contains Charge A1-Only, never A2-Secret or B1-Secret
        csv_resp = client_a1.get("/api/v1/finance/gl-export/")
        assert csv_resp.status_code == 200
        csv_text = csv_resp.content.decode("utf-8")
        assert "Charge A1-Only" in csv_text
        assert "Charge A2-Secret" not in csv_text
        assert "Charge B1-Secret" not in csv_text

        # Corporate KPI denied to FRONT_DESK (RBAC) and property-scoped to 2 properties for multi_prop_mgr vs 3 for admin_a
        assert client_a1.get("/api/v1/corporate/kpis/").status_code == 403

        mgr_client = _jwt_client(self.multi_prop_mgr, tenant_id=self.org_a.id)
        kpi_mgr = mgr_client.get("/api/v1/corporate/kpis/")
        assert kpi_mgr.status_code == 200
        assert kpi_mgr.data["data"]["summary"]["total_properties"] == 2

        admin_client = _jwt_client(self.admin_a, tenant_id=self.org_a.id)
        kpi_admin = admin_client.get("/api/v1/corporate/kpis/")
        assert kpi_admin.status_code == 200
        assert kpi_admin.data["data"]["summary"]["total_properties"] == 3

    # ── 5. Background Tasks, Caching, and File Storage ──

    def test_background_task_cache_and_storage_isolation(self):
        # Task fails closed without organization_id or with cross-tenant property
        with pytest.raises(ValueError):
            with tenant_task_context(None):
                pass

        with pytest.raises(PermissionError):
            with tenant_task_context(self.org_a.id, property_id=self.prop_b1.id):
                pass

        @tenant_task
        def sample_job(organization_id=None, property_id=None):
            assert get_current_tenant().id == self.org_a.id
            assert get_current_property().id == self.prop_a1.id
            return "ok"

        assert sample_job(organization_id=self.org_a.id, property_id=self.prop_a1.id) == "ok"
        assert get_current_tenant() is None
        assert get_current_property() is None

        # Cache fails closed without tenant context and isolates identical keys across orgs/properties
        with pytest.raises(ValueError):
            tenant_cache_get("kpis")

        tenant_cache_set("kpis", {"occ": 82}, organization=self.org_a, property_obj=self.prop_a1)
        tenant_cache_set("kpis", {"occ": 95}, organization=self.org_b, property_obj=self.prop_b1)
        assert tenant_cache_get("kpis", organization=self.org_a, property_obj=self.prop_a1) == {"occ": 82}
        assert tenant_cache_get("kpis", organization=self.org_b, property_obj=self.prop_b1) == {"occ": 95}
        assert tenant_cache_get("kpis", organization=self.org_a, property_obj=self.prop_a2) is None

        # Storage paths embed org + property and prevent traversal/cross-tenant reads
        stored_path = tenant_upload_path(self.folio_a1, "../../secret/invoice.pdf", category="folios")
        assert stored_path.startswith(f"tenants/{self.org_a.id}/properties/{self.prop_a1.id}/folios/")
        assert ".." not in stored_path
        assert assert_tenant_storage_path(stored_path, self.org_a.id, self.prop_a1.id) == stored_path

        with pytest.raises(DjangoPermissionDenied):
            assert_tenant_storage_path(stored_path, self.org_b.id)
        with pytest.raises(DjangoPermissionDenied):
            assert_tenant_storage_path(f"tenants/{self.org_a.id}/../other/file.txt", self.org_a.id)

@pytest.mark.django_db(transaction=True)
class TestWebSocketPropertyIsolation:
    def test_websocket_property_and_org_subscription_authorization(self):
        org_a = Organization.objects.create(
            name="WS Alpha", code="WSALP", contact_email="ws@alpha.example",
        )
        org_b = Organization.objects.create(
            name="WS Beta", code="WSBET", contact_email="ws@beta.example",
        )
        prop_a1 = Property.objects.create(
            organization=org_a, name="WS P1", code="WSP1",
            address="1 Way", city="NYC", state="NY", country="US",
        )
        prop_a2 = Property.objects.create(
            organization=org_a, name="WS P2", code="WSP2",
            address="2 Way", city="NYC", state="NY", country="US",
        )
        prop_b1 = Property.objects.create(
            organization=org_b, name="WS B1", code="WSB1",
            address="3 Way", city="LA", state="CA", country="US",
        )
        staff_a1 = User.objects.create_user(
            email="ws_staff@alpha.example", username="ws_staff", password="Password123!",
            organization=org_a, role="FRONT_DESK",
        )
        staff_a1.assigned_properties.add(prop_a1)
        admin_a = User.objects.create_user(
            email="ws_admin@alpha.example", username="ws_admin", password="Password123!",
            organization=org_a, role="ORG_ADMIN",
        )

        async def run_ws_checks():
            consumer = HMOSGatewayConsumer()
            consumer.user = staff_a1
            consumer.organization = org_a
            consumer.allowed_properties = await consumer._get_user_properties(staff_a1)

            # UUID strings should now match properly (previous int/UUID mismatch bug fixed)
            assert consumer.allowed_properties == [str(prop_a1.id)]
            assert await consumer._authorize_subscription(f"property_{prop_a1.id}") is True
            assert await consumer._authorize_subscription(f"kot_{prop_a1.id}") is True

            # Unauthorized sibling property P2 and Org B property B1 rejected
            assert await consumer._authorize_subscription(f"property_{prop_a2.id}") is False
            assert await consumer._authorize_subscription(f"frontdesk_{prop_b1.id}") is False

            # User and org channels strictly scoped
            assert await consumer._authorize_subscription(f"notifications_user_{staff_a1.id}") is True
            assert await consumer._authorize_subscription(f"notifications_user_{admin_a.id}") is False
            assert await consumer._authorize_subscription(f"notifications_{org_a.id}") is True
            assert await consumer._authorize_subscription(f"notifications_{org_b.id}") is False

        asyncio.run(run_ws_checks())
