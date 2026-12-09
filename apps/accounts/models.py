"""
Custom User model supporting UUID primary key, organization multi-tenancy,
and enterprise RBAC roles.
"""
import uuid
from django.contrib.auth.models import AbstractBaseUser, PermissionsMixin, BaseUserManager
from django.db import models


class UserManager(BaseUserManager):
    def create_user(self, email, username, password=None, **extra_fields):
        if not email:
            raise ValueError('The Email field must be set')
        if not username:
            raise ValueError('The Username field must be set')
        email = self.normalize_email(email)
        user = self.model(email=email, username=username, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, username, password=None, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('role', 'SUPER_ADMIN')

        if extra_fields.get('is_staff') is not True:
            raise ValueError('Superuser must have is_staff=True.')
        if extra_fields.get('is_superuser') is not True:
            raise ValueError('Superuser must have is_superuser=True.')

        return self.create_user(email, username, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    ROLE_CHOICES = [
        ('SUPER_ADMIN', 'Super Admin'),
        ('ORG_ADMIN', 'Organization Admin'),
        ('PRESIDENT', 'President'),
        ('VICE_PRESIDENT', 'Vice President'),
        ('CEO', 'CEO'),
        ('OPERATIONS_DIRECTOR', 'Operations Director'),
        ('SHAREHOLDER', 'Shareholder'),
        ('PROPERTY_MANAGER', 'Property Manager'),
        ('FRONT_DESK', 'Front Desk'),
        ('HOUSEKEEPING', 'Housekeeping'),
        ('RESTAURANT_POS', 'Restaurant / POS'),
        ('CHEF_KITCHEN', 'Chef / Kitchen'),
        ('MAINTENANCE', 'Maintenance'),
        ('ACCOUNTANT', 'Accountant'),
        ('HR', 'HR Staff'),
        ('SECURITY_STAFF', 'Security / Gate Staff'),
        ('TRANSPORT_DISPATCHER', 'Transport Dispatcher'),
        ('DRIVER', 'Driver'),
        ('TRANSPORT_VENDOR', 'Transport Vendor'),
        ('GUEST', 'Guest'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField(unique=True, db_index=True)
    username = models.CharField(max_length=150, unique=True, db_index=True)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    
    organization = models.ForeignKey(
        'organizations.Organization',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='users',
        help_text="Organization/tenant to which this user belongs"
    )
    assigned_properties = models.ManyToManyField(
        'properties.Property',
        blank=True,
        related_name='assigned_users',
        help_text="Explicit properties this user is authorized to access (empty = org-wide for legacy/admin roles)"
    )
    
    role = models.CharField(max_length=32, choices=ROLE_CHOICES, default='GUEST', db_index=True)
    phone_number = models.CharField(max_length=32, blank=True)
    is_email_verified = models.BooleanField(default=False)
    is_phone_verified = models.BooleanField(default=False)

    # Privileged Role 2FA
    is_2fa_enabled = models.BooleanField(default=False)
    two_factor_secret = models.CharField(max_length=64, blank=True)

    is_active = models.BooleanField(default=True, db_index=True)
    is_staff = models.BooleanField(default=False)
    token_version = models.PositiveIntegerField(
        default=1,
        help_text="Incremented on password reset/change, logout-all, or deactivation to revoke active JWTs."
    )
    date_joined = models.DateTimeField(auto_now_add=True)

    objects = UserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['username', 'first_name', 'last_name']

    class Meta:
        verbose_name = 'User'
        verbose_name_plural = 'Users'
        ordering = ['-date_joined']

    def __str__(self):
        return f"{self.email} ({self.role})"

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip() or self.username


class RegistrationOTP(models.Model):
    """Stores hashed one-time passcodes for email/phone verification during registration."""
    CHANNEL_CHOICES = [
        ('email', 'Email'),
        ('phone', 'Phone'),
    ]
    PURPOSE_CHOICES = [
        ('register', 'Registration'),
        ('password_reset', 'Password Reset'),
    ]

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    channel = models.CharField(max_length=16, choices=CHANNEL_CHOICES, db_index=True)
    target = models.CharField(max_length=255, db_index=True)
    purpose = models.CharField(max_length=32, choices=PURPOSE_CHOICES, default='register', db_index=True)
    otp_hash = models.CharField(max_length=128)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    is_verified = models.BooleanField(default=False)
    is_consumed = models.BooleanField(default=False)
    verification_token = models.UUIDField(null=True, blank=True, unique=True, db_index=True)
    expires_at = models.DateTimeField(db_index=True)
    verified_at = models.DateTimeField(null=True, blank=True)
    consumed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = 'Registration OTP'
        verbose_name_plural = 'Registration OTPs'
        ordering = ['-created_at']
        indexes = [
            models.Index(fields=['channel', 'target', 'purpose', '-created_at']),
        ]

    def __str__(self):
        return f"{self.channel}:{self.target} ({'verified' if self.is_verified else 'pending'})"


class UserRoleAssignment(models.Model):
    """
    Backward-compatible scoped role assignment allowing staff members to hold
    different roles across specific properties or departments without breaking `User.role`.
    """
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        User,
        on_delete=models.CASCADE,
        related_name='role_assignments',
    )
    organization = models.ForeignKey(
        'organizations.Organization',
        on_delete=models.CASCADE,
        related_name='role_assignments',
    )
    property = models.ForeignKey(
        'properties.Property',
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='role_assignments',
        help_text="Null applies organization-wide within the specified department.",
    )
    department = models.CharField(
        max_length=64,
        blank=True,
        default='',
        db_index=True,
        help_text="Department scope (e.g. frontoffice, housekeeping, dining, billing, hr). Blank = all.",
    )
    role = models.CharField(max_length=32, choices=User.ROLE_CHOICES, db_index=True)
    is_active = models.BooleanField(default=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = 'Scoped Role Assignment'
        verbose_name_plural = 'Scoped Role Assignments'
        ordering = ['user', 'role']
        constraints = [
            models.UniqueConstraint(
                fields=['user', 'organization', 'property', 'department', 'role'],
                name='unique_scoped_user_role_assignment',
            )
        ]

    def clean(self):
        from django.core.exceptions import ValidationError
        if self.property_id and self.organization_id and self.property.organization_id != self.organization_id:
            raise ValidationError("Role assignment property must belong to the same organization.")
        if self.user_id and self.user.organization_id and self.user.organization_id != self.organization_id:
            raise ValidationError("Role assignment organization must match the user's organization.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        prop_label = self.property.code if self.property_id else "ALL-PROPS"
        dept_label = self.department or "ALL-DEPTS"
        return f"{self.user.email}: {self.role} @ {prop_label}/{dept_label}"
