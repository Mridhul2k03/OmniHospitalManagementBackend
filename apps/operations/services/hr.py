"""Human Resources staff attendance, property/department validation, and authorized reporting service."""
import uuid
from datetime import date, datetime, timezone as dt_timezone
from django.db import transaction
from django.db.models import Count
from rest_framework.exceptions import PermissionDenied, ValidationError

from common.auditing import emit_audit_event
from common.tenancy.access import get_authorized_property_ids
from apps.accounts.models import User
from ..models import StaffAttendance
from ..selectors import get_staff_attendance_for_user
from .base import require_authorized_property


ATTENDANCE_STATUS_TRANSITIONS = {
    'off_duty': {'on_duty'},
    'on_duty': {'break', 'off_duty'},
    'break': {'on_duty', 'off_duty'},
}


class HRService:
    """Service enforcing employee-property membership, attendance transitions, and scoped HR reports."""

    VALID_STATUSES = {c[0] for c in StaffAttendance.STATUS_CHOICES}

    @classmethod
    def _resolve_employee(cls, organization, prop, user_id):
        try:
            uid = uuid.UUID(str(user_id))
        except (ValueError, TypeError):
            raise ValidationError("Invalid employee userId.")
        emp = User.objects.filter(organization=organization, id=uid, is_active=True).first()
        if not emp:
            raise ValidationError("Employee user does not exist in this organization.")
        if prop is not None:
            allowed_ids = get_authorized_property_ids(emp, organization)
            if allowed_ids is not None and prop.id not in allowed_ids:
                raise PermissionDenied("Employee is not authorized for the target property.")
        return emp

    @classmethod
    @transaction.atomic
    def record_attendance(cls, organization, actor, data, request=None):
        prop = require_authorized_property(organization, actor, property_id=data.get("propertyId"), request=request)
        if not prop:
            raise ValidationError("No authorized property found for HR attendance.")

        employee = None
        emp_id = data.get("userId") or data.get("employeeId")
        if emp_id:
            employee = cls._resolve_employee(organization, prop, emp_id)

        att_status = str(data.get("status", "off_duty")).lower()
        if att_status not in cls.VALID_STATUSES:
            raise ValidationError(f"Unsupported attendance status '{att_status}'.")

        raw_date = data.get("attendanceDate")
        if raw_date:
            try:
                att_date = date.fromisoformat(str(raw_date))
            except ValueError:
                raise ValidationError("Invalid attendanceDate format (expected YYYY-MM-DD).")
        else:
            att_date = date.today()

        # Prevent duplicate simultaneous 'on_duty' clock-ins for the same employee on the same date
        if employee and att_status == 'on_duty':
            already_on_duty = StaffAttendance.objects.select_for_update().filter(
                organization=organization,
                user=employee,
                attendance_date=att_date,
                status='on_duty',
            ).exists()
            if already_on_duty:
                raise ValidationError(f"Employee '{employee.full_name}' is already clocked in (on_duty) for {att_date}.")

        department = (data.get("department") or "Operations").strip()
        if not department:
            raise ValidationError("department is required.")

        clock_in = data.get("clockInTime", "")
        if att_status == 'on_duty' and not clock_in:
            clock_in = datetime.now(dt_timezone.utc).strftime("%H:%M")

        record = StaffAttendance.objects.create(
            organization=organization,
            property=prop,
            user=employee,
            name=data.get("name") or (employee.full_name if employee else "Staff Member"),
            department=department,
            role=data.get("role") or (employee.role if employee else "Associate"),
            shift=data.get("shift", "Morning (07:00 - 15:30)"),
            attendance_date=att_date,
            clock_in_time=clock_in,
            notes=data.get("notes", ""),
            status=att_status,
        )
        return record

    @classmethod
    @transaction.atomic
    def update_attendance(cls, record, data, actor=None):
        locked = StaffAttendance.objects.select_for_update().get(pk=record.pk)
        if "status" in data:
            target = str(data["status"]).lower()
            if target not in cls.VALID_STATUSES:
                raise ValidationError(f"Unsupported attendance status '{data['status']}'.")
            if target == locked.status and target == 'on_duty':
                raise ValidationError("Employee is already clocked in (on_duty).")
            if target != locked.status:
                allowed = ATTENDANCE_STATUS_TRANSITIONS.get(locked.status, set())
                if target not in allowed:
                    raise ValidationError(
                        f"Invalid attendance status transition from '{locked.status}' to '{target}'."
                    )
                now_hm = datetime.now(dt_timezone.utc).strftime("%H:%M")
                if target == 'on_duty' and not locked.clock_in_time:
                    locked.clock_in_time = now_hm
                elif target == 'off_duty' and not locked.clock_out_time:
                    locked.clock_out_time = now_hm
                locked.status = target

        if "clockInTime" in data:
            locked.clock_in_time = data["clockInTime"]
        if "clockOutTime" in data:
            locked.clock_out_time = data["clockOutTime"]
        if "shift" in data:
            locked.shift = data["shift"]
        if "department" in data and data["department"]:
            locked.department = data["department"].strip()
        if "notes" in data:
            locked.notes = data["notes"]

        locked.save()
        return locked

    @classmethod
    def build_attendance_report(cls, user, property_id=None, department=None, attendance_date=None):
        qs = get_staff_attendance_for_user(
            user,
            property_id=property_id,
            department=department,
            attendance_date=attendance_date,
        )
        by_status = {row['status']: row['count'] for row in qs.values('status').annotate(count=Count('id'))}
        by_department = list(qs.values('department', 'status').annotate(count=Count('id')).order_by('department', 'status'))

        emit_audit_event(
            action='HR_ATTENDANCE_REPORT_VIEWED',
            resource_type='StaffAttendance',
            resource_id=property_id or 'all',
            actor=user,
            organization=getattr(user, 'organization', None),
            metadata={'property_id': property_id or 'all', 'department': department or 'all'},
        )
        return {
            "totalRecords": qs.count(),
            "statusBreakdown": by_status,
            "departmentBreakdown": by_department,
        }
