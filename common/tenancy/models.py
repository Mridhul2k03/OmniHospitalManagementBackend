"""
Multi-tenant base models and scoped managers.
Implements Recipe B from the Multi-Tenant SaaS Architecture Blueprint.
"""
import uuid
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import models
from django.utils import timezone
from common.context import get_current_tenant


class UUIDModel(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)

    class Meta:
        abstract = True


class TimeStampedModel(models.Model):
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True


class SoftDeletableManager(models.Manager):
    def get_queryset(self):
        return super().get_queryset().filter(is_active=True)

    def unscoped(self):
        return super().get_queryset()


class SoftDeletableModel(models.Model):
    is_active = models.BooleanField(default=True, db_index=True)

    objects = SoftDeletableManager()
    all_objects = models.Manager()

    class Meta:
        abstract = True

    def soft_delete(self):
        self.is_active = False
        fields = ["is_active"] + (["updated_at"] if hasattr(self, "updated_at") else [])
        self.save(update_fields=fields)

    def restore(self):
        self.is_active = True
        fields = ["is_active"] + (["updated_at"] if hasattr(self, "updated_at") else [])
        self.save(update_fields=fields)


class TenantScopedQuerySet(models.QuerySet):
    def for_organization(self, organization):
        if not organization:
            return self.none()
        return self.filter(organization=organization)

    def for_user(self, user):
        if not user or not user.is_authenticated or not getattr(user, 'is_active', True):
            return self.none()

        from common.tenancy.access import (
            get_authorized_property_ids,
            resolve_effective_organization,
        )

        org = resolve_effective_organization(user)
        if not org:
            return self.none()

        qs = self.filter(organization=org)
        if hasattr(self.model, 'property_id'):
            allowed_ids = get_authorized_property_ids(user, org)
            if allowed_ids is not None:
                if not allowed_ids:
                    return self.none()
                prop_field = self.model._meta.get_field('property')
                if getattr(prop_field, 'null', False):
                    qs = qs.filter(
                        models.Q(property_id__in=allowed_ids) | models.Q(property__isnull=True)
                    )
                else:
                    qs = qs.filter(property_id__in=allowed_ids)
        return qs


class TenantScopedManager(models.Manager):
    def get_queryset(self):
        qs = TenantScopedQuerySet(self.model, using=self._db)
        tenant = get_current_tenant()
        if tenant is not None:
            return qs.filter(organization=tenant)
        return qs

    def for_organization(self, organization):
        return TenantScopedQuerySet(self.model, using=self._db).for_organization(organization)

    def for_user(self, user):
        return TenantScopedQuerySet(self.model, using=self._db).for_user(user)

    def unscoped(self):
        """Bypasses tenant filtering for background tasks or SuperAdmin analytics."""
        return TenantScopedQuerySet(self.model, using=self._db)


TenantManager = TenantScopedManager


class TenantScopedModel(UUIDModel, TimeStampedModel, SoftDeletableModel):
    """
    Abstract base model enforcing UUID primary key, organization scoping,
    and audit timestamps with automatic thread-safe tenant assignment.
    """
    organization = models.ForeignKey(
        'organizations.Organization',
        on_delete=models.CASCADE,
        related_name="%(app_label)s_%(class)s_set",
        db_index=True,
        help_text="The tenant/organization that owns this record."
    )

    objects = TenantScopedManager()
    all_objects = models.Manager()

    class Meta:
        abstract = True
        ordering = ['-created_at']

    @property
    def tenant(self):
        """Alias for organization in line with SaaS Blueprint."""
        return self.organization

    @tenant.setter
    def tenant(self, value):
        self.organization = value

    def save(self, *args, **kwargs):
        # Auto-derive organization from linked property if present
        if getattr(self, 'property_id', None):
            prop_org_id = self.property.organization_id
            if not self.organization_id:
                self.organization_id = prop_org_id
            elif self.organization_id != prop_org_id:
                raise DjangoValidationError(
                    "Property does not belong to the specified organization."
                )

        # Auto-inject tenant from thread context if not explicitly set
        if not self.organization_id:
            current = get_current_tenant()
            if current:
                self.organization = current
        super().save(*args, **kwargs)
