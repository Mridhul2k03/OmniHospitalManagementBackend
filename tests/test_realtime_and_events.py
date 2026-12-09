"""
Comprehensive Real-Time Communication & Event Architecture Integration Tests (Segment 11):
- Production Redis/Channels/Celery guardrails (no silent in-memory production infrastructure)
- Transactional outbox persistence, rollback isolation, idempotency, monotonic sequence numbers
- Recursive payload sanitization (no passwords, OTPs, tokens, ID docs, raw phones)
- Delivery tracking, failure -> DEAD_LETTER escalation, retry recovery, & client ack
- Celery task explicit tenant/property context propagation (fail closed without org)
- Real-time emission for room status, front office check-in/check-out, and executive metrics
- WebSocket JWT auth (Bearer, HttpOnly Cookie, Subprotocol, Query-param policy, token_version revocation)
- Property/org/role channel subscription isolation & cross-property notification leak prevention
- REST and WebSocket missed-event recovery (`since=<seq>`) and acknowledgement
"""
import asyncio
from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import patch

import pytest
from channels.testing import WebsocketCommunicator
from django.db import transaction
from django.test import override_settings
from rest_framework import status
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken

from apps.accounts.models import User
from apps.accounts.services import revoke_user_tokens
from apps.frontoffice.services import FrontOfficeService
from apps.guests.models import GuestProfile
from apps.operations.models import OperationalEvent
from apps.operations.routing import websocket_urlpatterns
from apps.operations.services.events import (
    MAX_OUTBOX_RETRIES,
    OperationalEventService,
    sanitize_event_payload,
)
from apps.operations.tasks import (
    deliver_operational_event_task,
    emit_executive_kpi_snapshot_task,
    retry_pending_outbox_events_task,
)
from apps.organizations.models import Organization
from apps.payments.services import PaymentService
from apps.platform_admin.models import PlatformAuditLog
from apps.properties.models import Property
from apps.reservations.services import ReservationService
from apps.rooms.models import Room, RoomType
from channels.routing import URLRouter
from common.context import get_current_property, get_current_tenant
from config.settings.env import validate_production_environment


def _jwt_for(user):
    token = RefreshToken.for_user(user).access_token
    token['token_version'] = getattr(user, 'token_version', 1)
    return str(token)


def _ws_app():
    return URLRouter(websocket_urlpatterns)


@pytest.mark.django_db(transaction=True)
class TestRealtimeAndEventArchitecture:
    def setup_method(self):
        self.org_a = Organization.objects.create(
            name="Aurora Hotels",
            code="AURORA",
            contact_email="ops@aurora.example",
        )
        self.org_b = Organization.objects.create(
            name="Boreal Resorts",
            code="BOREAL",
            contact_email="ops@boreal.example",
        )
        self.prop_a1 = Property.objects.create(
            organization=self.org_a, name="Aurora City", code="AUR-1",
            address="10 Broadway", city="NYC", country="US",
            contact_email="p1@aurora.example", contact_phone="+12125550101",
        )
        self.prop_a2 = Property.objects.create(
            organization=self.org_a, name="Aurora Beach", code="AUR-2",
            address="20 Coast", city="Miami", country="US",
            contact_email="p2@aurora.example", contact_phone="+13055550102",
        )
        self.prop_b1 = Property.objects.create(
            organization=self.org_b, name="Boreal Lodge", code="BOR-1",
            address="1 Alpine", city="Denver", country="US",
            contact_email="b1@boreal.example", contact_phone="+13035550103",
        )

        self.rt_a1 = RoomType.objects.create(
            property=self.prop_a1, name="King Suite", code="KS-A1", base_price=Decimal("250.00")
        )
        self.room_101 = Room.objects.create(property=self.prop_a1, room_type=self.rt_a1, room_number="101")

        self.guest_a = GuestProfile.objects.create(
            organization=self.org_a,
            first_name="Nora",
            last_name="Vance",
            email="nora@guest.example",
            phone_number="+19175550199",
            id_document_number="PASS-SECRET-9988",
        )

        self.desk_a1 = User.objects.create_user(
            username="desk_a1", email="desk_a1@aurora.example", password="Password123!",
            first_name="Alan", last_name="Desk", role="FRONT_DESK", organization=self.org_a,
        )
        self.desk_a1.assigned_properties.add(self.prop_a1)

        self.hk_a1 = User.objects.create_user(
            username="hk_a1", email="hk_a1@aurora.example", password="Password123!",
            first_name="Hannah", last_name="Clean", role="HOUSEKEEPING", organization=self.org_a,
        )
        self.hk_a1.assigned_properties.add(self.prop_a1)

        self.ceo_a = User.objects.create_user(
            username="ceo_a", email="ceo@aurora.example", password="Password123!",
            first_name="Elena", last_name="CEO", role="CEO", organization=self.org_a,
        )
        self.staff_b1 = User.objects.create_user(
            username="staff_b1", email="staff_b1@boreal.example", password="Password123!",
            first_name="Brian", last_name="Boreal", role="FRONT_DESK", organization=self.org_b,
        )
        self.staff_b1.assigned_properties.add(self.prop_b1)

    # ------------------------------------------------------------------
    # 1. Production Infrastructure Validation
    # ------------------------------------------------------------------

    def test_production_env_rejects_inmemory_infrastructure(self):
        issues = validate_production_environment(
            secret_key="strong-prod-random-key",
            db_engine="django.db.backends.postgresql",
            allowed_hosts=["api.omnihmos.example"],
            channel_backend="channels.layers.InMemoryChannelLayer",
            cache_backend="django.core.cache.backends.locmem.LocMemCache",
            redis_url="redis://127.0.0.1:6379/0",
            celery_broker_url="memory://localhost/",
            celery_always_eager=True,
        )
        assert any("InMemoryChannelLayer" in i for i in issues)
        assert any("LocMemCache" in i for i in issues)
        assert any("loopback" in i for i in issues)
        assert any("CELERY_BROKER_URL" in i for i in issues)
        assert any("CELERY_TASK_ALWAYS_EAGER" in i for i in issues)

    # ------------------------------------------------------------------
    # 2. Outbox Atomicity, Idempotency, PII Sanitization, Retries & Ack
    # ------------------------------------------------------------------

    def test_outbox_atomicity_idempotency_redaction_and_retry_lifecycle(self):
        # Rolled-back transaction must NOT persist or broadcast an event
        try:
            with transaction.atomic():
                OperationalEventService.emit(
                    organization=self.org_a,
                    channel="housekeeping",
                    event_type="ROLLED_BACK_EVENT",
                    entity_type="Room",
                    entity_id=self.room_101.id,
                    payload={"roomNumber": "101"},
                    property_obj=self.prop_a1,
                )
                raise RuntimeError("Simulated rollback")
        except RuntimeError:
            pass
        assert not OperationalEvent.objects.filter(event_type="ROLLED_BACK_EVENT").exists()

        # Sensitive payload fields are redacted/masked before persistence & broadcast
        ev1 = OperationalEventService.emit(
            organization=self.org_a,
            channel="security",
            event_type="SECURITY_GATE_ENTRY",
            entity_type="SecurityGateLog",
            entity_id="gate-1",
            idempotency_key="gate-entry-1",
            payload={
                "badgeNumber": "PASS-100",
                "visitorPhone": "+19175559876",
                "idDocumentNumber": "DL-99887766",
                "otp_code": "123456",
                "password": "my-secret-password",
                "nested": {"access_token": "tok-abc"},
            },
            property_obj=self.prop_a1,
        )
        ev1.refresh_from_db()
        assert ev1.sequence_number == 1
        assert ev1.event_version == 1
        assert ev1.delivery_status == "BROADCAST"
        assert ev1.delivery_attempts == 1
        assert ev1.broadcast_at is not None
        assert ev1.payload["otp_code"] == "[REDACTED]"
        assert ev1.payload["password"] == "[REDACTED]"
        assert ev1.payload["idDocumentNumber"] == "[REDACTED]"
        assert ev1.payload["nested"]["access_token"] == "[REDACTED]"
        assert ev1.payload["visitorPhone"] == "***9876"

        # Idempotent duplicate emit returns the exact same event without advancing sequence
        ev1_dup = OperationalEventService.emit(
            organization=self.org_a,
            channel="security",
            event_type="SECURITY_GATE_ENTRY",
            idempotency_key="gate-entry-1",
            property_obj=self.prop_a1,
        )
        assert ev1_dup.id == ev1.id
        assert OperationalEvent.objects.filter(organization=self.org_a).count() == 1

        # Simulate transient channel layer failure -> FAILED -> DEAD_LETTER -> recovery
        with patch("channels.layers.get_channel_layer", side_effect=RuntimeError("Redis down")):
            ev2 = OperationalEventService.emit(
                organization=self.org_a,
                channel="kot",
                event_type="KOT_ORDER_FIRED",
                entity_type="KOTTicket",
                entity_id="kot-fail-1",
                property_obj=self.prop_a1,
            )
        ev2.refresh_from_db()
        assert ev2.sequence_number == 2
        assert ev2.delivery_status == "FAILED"
        assert ev2.delivery_attempts == 1
        assert "Redis down" in ev2.last_error

        # Retry recovers ev2 when Redis / ChannelLayer returns
        res = OperationalEventService.retry_pending_events(organization=self.org_a)
        assert res["succeeded"] == 1
        ev2.refresh_from_db()
        assert ev2.delivery_status == "BROADCAST"
        assert ev2.last_error == ""

        # Escalates to DEAD_LETTER cleanly once retry budget is exhausted
        with patch("channels.layers.get_channel_layer", return_value=None):
            ev3 = OperationalEventService.emit(
                organization=self.org_a,
                channel="maintenance",
                event_type="MAINTENANCE_TICKET_CREATED",
                property_obj=self.prop_a1,
            )
            for _ in range(MAX_OUTBOX_RETRIES - 1):
                OperationalEventService.deliver_event(ev3.id)
        ev3.refresh_from_db()
        assert ev3.delivery_status == "DEAD_LETTER"
        assert ev3.delivery_attempts == MAX_OUTBOX_RETRIES

    # ------------------------------------------------------------------
    # 3. Celery Tenant Context Propagation
    # ------------------------------------------------------------------

    def test_celery_tasks_require_and_isolate_tenant_context(self):
        # Fail closed without organization_id
        with pytest.raises(ValueError):
            deliver_operational_event_task("00000000-0000-0000-0000-000000000000", organization_id=None)

        # Cross-tenant property fails closed
        with pytest.raises(PermissionError):
            emit_executive_kpi_snapshot_task(
                organization_id=str(self.org_a.id),
                property_id=str(self.prop_b1.id),
            )

        res = emit_executive_kpi_snapshot_task(
            trigger="TEST_SNAPSHOT",
            organization_id=str(self.org_a.id),
            property_id=str(self.prop_a1.id),
        )
        assert res["event_id"] is not None
        assert get_current_tenant() is None
        assert get_current_property() is None
        assert OperationalEvent.objects.filter(
            organization=self.org_a, channel="executive", event_type="EXECUTIVE_KPI_UPDATED"
        ).exists()

        # Outbox retry sweeper task runs per active organization without leaking context
        ev = OperationalEvent.objects.create(
            organization=self.org_a,
            property=self.prop_a1,
            sequence_number=999,
            channel="housekeeping",
            event_type="HOUSEKEEPING_TASK_UPDATED",
            delivery_status="FAILED",
            delivery_attempts=1,
        )
        sweep = retry_pending_outbox_events_task(organization_id=str(self.org_a.id))
        assert sweep["succeeded"] == 1
        ev.refresh_from_db()
        assert ev.delivery_status == "BROADCAST"
        assert get_current_tenant() is None

    # ------------------------------------------------------------------
    # 4. Room Status & Front Office Domain Event Wiring
    # ------------------------------------------------------------------

    def test_room_status_and_frontoffice_emit_sanitized_realtime_events(self):
        res = ReservationService.create_reservation(
            organization=self.org_a,
            property_obj=self.prop_a1,
            guest=self.guest_a,
            room_type_id=self.rt_a1.id,
            check_in_date=date.today(),
            check_out_date=date.today() + timedelta(days=2),
            allocated_room=self.room_101,
            idempotency_key="seg11-res-1",
        )
        FrontOfficeService.check_in(res, self.room_101, checked_in_by=self.desk_a1, is_id_verified=True)

        assert OperationalEvent.objects.filter(
            organization=self.org_a, property=self.prop_a1, channel="room_status", event_type="ROOM_STATUS_CHANGED"
        ).exists()
        assert OperationalEvent.objects.filter(
            organization=self.org_a, property=self.prop_a1, channel="frontdesk", event_type="GUEST_CHECKED_IN"
        ).exists()
        assert OperationalEvent.objects.filter(
            organization=self.org_a, property=self.prop_a1, channel="executive", event_type="EXECUTIVE_METRICS_CHANGED"
        ).exists()

        # Front desk event payload must NOT expose guest ID document number or email
        fd_ev = OperationalEvent.objects.filter(
            organization=self.org_a, channel="frontdesk", event_type="GUEST_CHECKED_IN"
        ).latest("sequence_number")
        assert "PASS-SECRET" not in str(fd_ev.payload)
        assert "nora@guest.example" not in str(fd_ev.payload)

        # Settle folio balance before check-out (enforced by FrontOfficeService.check_out)
        res.folio.recalculate_balance()
        PaymentService.record_payment(
            folio=res.folio,
            amount=res.folio.balance,
            payment_method="CREDIT_CARD",
            recorded_by=self.desk_a1,
            idempotency_key="seg11-pay-1",
        )
        # Room status transition via API emits ROOM_STATUS_CHANGED
        client = APIClient()
        client.force_authenticate(user=self.desk_a1)
        FrontOfficeService.check_out(res, checked_out_by=self.desk_a1)
        assert OperationalEvent.objects.filter(
            organization=self.org_a, property=self.prop_a1, channel="frontdesk", event_type="GUEST_CHECKED_OUT"
        ).exists()
        trans = client.post(
            f"/api/v1/rooms/{self.room_101.id}/status-transition/",
            {"status": "CLEANING", "reason": "Turndown started"},
            format="json",
        )
        assert trans.status_code == status.HTTP_200_OK
        assert OperationalEvent.objects.filter(
            organization=self.org_a,
            property=self.prop_a1,
            channel="room_status",
            payload__status="CLEANING",
        ).exists()

    # ------------------------------------------------------------------
    # 5. WebSocket Auth, Revocation, Isolation, Ack & Replay
    # ------------------------------------------------------------------

    def test_websocket_auth_modes_revocation_isolation_and_live_broadcast(self):
        desk_tok = _jwt_for(self.desk_a1)
        ceo_tok = _jwt_for(self.ceo_a)
        seeded_ev = OperationalEventService.emit(
            organization=self.org_a,
            channel="room_status",
            event_type="ROOM_STATUS_CHANGED",
            entity_type="Room",
            entity_id=self.room_101.id,
            payload={"roomNumber": "101", "status": "AVAILABLE"},
            property_obj=self.prop_a1,
        )

        async def _scenario():
            app = _ws_app()

            # 1) No credentials -> rejected
            comm_anon = WebsocketCommunicator(app, "/ws/operations/")
            connected, code = await comm_anon.connect()
            assert not connected
            assert code == 4001

            # 2) Query-string token disallowed when WS_ALLOW_QUERY_TOKEN=False
            with override_settings(WS_ALLOW_QUERY_TOKEN=False):
                comm_qs_blocked = WebsocketCommunicator(app, f"/ws/operations/?token={desk_tok}")
                connected, code = await comm_qs_blocked.connect()
                assert not connected
                assert code == 4001

            # 3) Cookie / Bearer authentication succeeds cleanly
            comm_desk = WebsocketCommunicator(
                app,
                "/ws/operations/",
                headers=[(b"cookie", f"access_token={desk_tok}".encode())],
            )
            connected, _ = await comm_desk.connect()
            assert connected
            welcome = await comm_desk.receive_json_from()
            assert welcome["payload"]["status"] == "connected"
            assert welcome["payload"]["authorized_properties"] == [str(self.prop_a1.id)]

            # Authorized room_status_{prop_a1} succeeds
            await comm_desk.send_json_to({"action": "subscribe", "channel": f"room_status_{self.prop_a1.id}"})
            sub_ok = await comm_desk.receive_json_from()
            assert sub_ok["payload"]["status"] == "subscribed"

            # Unauthorized sibling property prop_a2, Org B prop_b1, and executive_{org_a} denied for FRONT_DESK
            for bad_chan in (
                f"room_status_{self.prop_a2.id}",
                f"kot_{self.prop_b1.id}",
                f"executive_{self.org_a.id}",
            ):
                await comm_desk.send_json_to({"action": "subscribe", "channel": bad_chan})
                denied = await comm_desk.receive_json_from()
                assert denied["payload"]["status"] == "forbidden", bad_chan

            # Direct arbitrary broadcast rejected
            await comm_desk.send_json_to({"channel": "kot", "data": {"hack": True}})
            err_msg = await comm_desk.receive_json_from()
            assert err_msg["payload"]["status"] == "error"

            # In-band WebSocket replay + ack
            await comm_desk.send_json_to({"action": "replay", "channel": "room_status", "since": 0})
            ws_replay = await comm_desk.receive_json_from()
            assert ws_replay["payload"]["status"] == "replay"
            assert any(e["eventId"] == str(seeded_ev.id) for e in ws_replay["payload"]["events"])

            await comm_desk.send_json_to({"action": "ack", "eventId": str(seeded_ev.id)})
            ws_ack = await comm_desk.receive_json_from()
            assert ws_ack["payload"]["status"] == "acked"

            # Ping / Pong
            await comm_desk.send_json_to({"action": "ping"})
            pong = await comm_desk.receive_json_from()
            assert pong["payload"]["type"] == "pong"

            await comm_desk.disconnect()

            # 4) Subprotocol auth works for CEO and grants executive_{org_a}
            comm_ceo = WebsocketCommunicator(
                app,
                "/ws/executive/",
                subprotocols=[f"bearer.{ceo_tok}"],
            )
            connected, subp = await comm_ceo.connect()
            assert connected
            assert subp == f"bearer.{ceo_tok}"
            _ = await comm_ceo.receive_json_from()
            await comm_ceo.send_json_to({"action": "subscribe", "channel": f"executive_{self.org_a.id}"})
            sub_exec = await comm_ceo.receive_json_from()
            assert sub_exec["payload"]["status"] == "subscribed"
            await comm_ceo.disconnect()

            # 5) Revoked token_version immediately rejected by WebSocket consumer
            await asyncio.to_thread(revoke_user_tokens, self.desk_a1)
            comm_revoked = WebsocketCommunicator(
                app,
                "/ws/operations/",
                headers=[(b"authorization", f"Bearer {desk_tok}".encode())],
            )
            connected, code = await comm_revoked.connect()
            assert not connected
            assert code == 4001

        asyncio.run(_scenario())
        seeded_ev.refresh_from_db()
        assert seeded_ev.delivery_status == "DELIVERED"
        assert PlatformAuditLog.objects.filter(action="WS_SUBSCRIPTION_DENIED").count() >= 3

    def test_cross_property_notification_isolation_and_rest_replay_ack(self):
        # Emit Property A2 dining event (should NOT broadcast to Desk A1 subscribed to prop_a1 & notifications_a1)
        ev_a2 = OperationalEventService.emit(
            organization=self.org_a,
            channel="dining",
            event_type="DINING_ORDER_CREATED",
            entity_type="DiningOrder",
            entity_id="ord-a2",
            payload={"orderNumber": "ORD-A2"},
            property_obj=self.prop_a2,
        )
        # Emit Property A1 room_status event (SHOULD be replayable & ackable by Desk A1)
        ev_a1 = OperationalEventService.emit(
            organization=self.org_a,
            channel="room_status",
            event_type="ROOM_STATUS_CHANGED",
            entity_type="Room",
            entity_id=self.room_101.id,
            payload={"roomNumber": "101", "status": "CLEAN"},
            property_obj=self.prop_a1,
        )

        # Desk A1 receives only prop_a1 events via /api/v1/events/replay/, never prop_a2 or executive
        client_a1 = APIClient()
        client_a1.force_authenticate(user=self.desk_a1)

        replay_room = client_a1.get("/api/v1/events/replay/?channel=room_status&since=0")
        assert replay_room.status_code == status.HTTP_200_OK
        ids = {row["eventId"] for row in replay_room.data}
        assert str(ev_a1.id) in ids
        assert str(ev_a2.id) not in ids

        # Desk A1 denied executive replay (403)
        assert client_a1.get("/api/v1/events/replay/?channel=executive&since=0").status_code == status.HTTP_403_FORBIDDEN

        # Org B user cannot replay or ack Org A event
        client_b1 = APIClient()
        client_b1.force_authenticate(user=self.staff_b1)
        assert len(client_b1.get("/api/v1/events/replay/?channel=room_status&since=0").data) == 0
        assert client_b1.post("/api/v1/events/ack/", {"eventId": str(ev_a1.id)}, format="json").status_code == status.HTTP_404_NOT_FOUND

        # Authorized client acknowledges ev_a1 -> status transitions to DELIVERED
        ack_resp = client_a1.post("/api/v1/events/ack/", {"eventId": str(ev_a1.id)}, format="json")
        assert ack_resp.status_code == status.HTTP_200_OK
        assert ack_resp.data["deliveryStatus"] == "DELIVERED"
        ev_a1.refresh_from_db()
        assert ev_a1.delivery_status == "DELIVERED"
