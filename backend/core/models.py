from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import make_password, check_password
from django.core.validators import RegexValidator
from django.db import models
from django.contrib.auth.models import (
    AbstractUser,
    PermissionsMixin,
    BaseUserManager
)
from django.contrib.contenttypes.fields import GenericForeignKey
from django.contrib.contenttypes.models import ContentType
from django.contrib.auth.models import Permission
from django.utils import timezone
import secrets
import uuid


from tenants.models import Tenant
from core.audit import AuditedModel


class UserManager(BaseUserManager):

    def create_user(self, email, password=None, tenant=None, **extra_fields):
        if not email:
            raise ValueError('Email is required')

        email = self.normalize_email(email)
        user = self.model(email=email, tenant=tenant, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)

        return user

    def create_superuser(self, email, password, **extra_fields):
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)

        return self.create_user(email, password, **extra_fields)


class User(AbstractUser, PermissionsMixin, AuditedModel):
    audit_ignored_fields = frozenset({'last_login', 'last_full_login_at', 'last_activity_at', 'password_reset_sent_at'})
    audit_redacted_fields = frozenset({'password', 'pin_hash'})

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, null=True, blank=True)
    email = models.EmailField(unique=True, max_length=255, verbose_name='email address')
    company = models.CharField(max_length=255, null=True)
    name = models.CharField(max_length=255, default='')
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)

    phone_regex = RegexValidator(
        regex=r'\d{7,9}$',
        message='Phone number must be entered without any special characters. Up to 9 digits allowed'
    )

    phone_number = models.CharField(max_length=9, null=True, blank=True, validators=[phone_regex])
    pin_hash = models.CharField(max_length=128, blank=True, default='')
    last_full_login_at = models.DateTimeField(null=True, blank=True)
    last_activity_at = models.DateTimeField(null=True, blank=True)
    password_reset_sent_at = models.DateTimeField(null=True, blank=True)

    objects = UserManager()
    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = []

    class Meta:
        permissions = [
            ('manage_users', 'Can manage tenant users and roles'),
        ]

    def save(self, *args, **kwargs):
        if not self.username:
            self.username = self.email
        super().save(*args, **kwargs)

    def has_permission(self, permission_codename, tenant):
        if self.is_superuser:
            return True

        # Handle both 'app_label.codename' and 'codename' formats
        if '.' in permission_codename:
            app_label, codename = permission_codename.split('.', 1)
            return UserRole.objects.filter(
                user=self,
                role__tenant=tenant,
                role__role_permissions__permission__codename=codename,
                role__role_permissions__permission__content_type__app_label=app_label
            ).exists()

        return UserRole.objects.filter(
            user=self,
            role__tenant=tenant,
            role__role_permissions__permission__codename=permission_codename
        ).exists()
        #if not request.user.has_permission('manage_users', request.tenant):
        #raise PermissionDenied()


DEFAULT_COUNTRY = "Poland"


class Address(AuditedModel):
    audit_ignored_fields = frozenset({'latitude', 'longitude', 'geocode_status', 'geocoded_at'})

    street = models.CharField(max_length=255)
    city = models.CharField(max_length=100)
    building_number = models.CharField(max_length=50)
    apartment_number = models.CharField(max_length=50, blank=True, null=True)
    # Optional: whoever takes the address rarely knows it; the map lookup fills it in.
    postal_code = models.CharField(max_length=20, blank=True, default="")
    country = models.CharField(max_length=100, blank=True, default=DEFAULT_COUNTRY)

    GEOCODE_PENDING = 'pending'
    GEOCODE_OK = 'ok'
    GEOCODE_FAILED = 'failed'
    GEOCODE_MANUAL = 'manual'
    GEOCODE_STATUS_CHOICES = [
        (GEOCODE_PENDING, 'Pending'),
        (GEOCODE_OK, 'Geocoded'),
        (GEOCODE_FAILED, 'Not found'),
        (GEOCODE_MANUAL, 'Set by hand'),
    ]

    latitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    longitude = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    geocode_status = models.CharField(max_length=10, choices=GEOCODE_STATUS_CHOICES, default=GEOCODE_PENDING)
    geocoded_at = models.DateTimeField(null=True, blank=True)

    LOCATION_FIELDS = ("street", "building_number", "postal_code", "city", "country")
    _PIN_FIELDS = ("latitude", "longitude", "geocode_status", "geocoded_at")

    def __str__(self):
        return f"{self.street} {self.building_number} {self.city}"

    @classmethod
    def from_db(cls, db, field_names, values):
        instance = super().from_db(db, field_names, values)
        instance._remember_saved_state()
        return instance

    def _remember_saved_state(self):
        self._saved_state = {f: getattr(self, f) for f in (*self.LOCATION_FIELDS, "latitude", "longitude")}

    def save(self, *args, **kwargs):
        """Wherever an address is edited (admin, customer forms, imports), a
        changed address gets a fresh map lookup, unless coordinates are being
        saved along with it."""
        if not (self.country or "").strip():
            self.country = DEFAULT_COUNTRY
        saved = getattr(self, "_saved_state", None)
        update_fields = kwargs.get("update_fields")
        location_saved = update_fields is None or bool(set(update_fields) & set(self.LOCATION_FIELDS))
        moved = saved is None or any(getattr(self, f) != saved[f] for f in self.LOCATION_FIELDS)
        pinned_now = self.latitude is not None and (
            saved is None or (self.latitude, self.longitude) != (saved["latitude"], saved["longitude"])
        )

        needs_lookup = False
        if location_saved and moved and not pinned_now:
            self.latitude = self.longitude = None
            self.geocode_status = self.GEOCODE_PENDING
            needs_lookup = True
        elif self.latitude is None and self.geocode_status in (self.GEOCODE_OK, self.GEOCODE_MANUAL):
            # "Found" without coordinates can't be drawn; look it up again.
            self.geocode_status = self.GEOCODE_PENDING
            needs_lookup = True
        if needs_lookup and update_fields is not None:
            kwargs["update_fields"] = list({*update_fields, *self._PIN_FIELDS})

        super().save(*args, **kwargs)
        self._remember_saved_state()
        if needs_lookup:
            from core.tasks import queue_geocoding
            queue_geocoding(self)

    def geocode_query(self):
        return ", ".join(filter(None, [
            f"{self.street} {self.building_number}".strip(),
            f"{self.postal_code} {self.city}".strip(),
            self.country,
        ]))


class TimeStampedModel(models.Model):
    created_on = models.DateTimeField(auto_now_add=True)
    modified_on = models.DateTimeField(auto_now=True)

    class Meta:
        abstract = True

class Note(AuditedModel):
    # What kind of contact this entry records. Additive and defaulted: existing
    # rows and any code that doesn't know about it keep behaving as plain notes.
    KIND_CHOICES = [
        ('note', 'Internal note'),
        ('call', 'Call'),
    ]

    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    content = models.TextField()
    kind = models.CharField(max_length=20, choices=KIND_CHOICES, default='note')
    # Short headline — the call's outcome, so the timeline can show what came of
    # it without the reader opening the body.
    subject = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    # Generic relation
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    content_object = GenericForeignKey("content_type", "object_id")

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            # Every detail page resolves notes via the generic FK.
            models.Index(fields=['content_type', 'object_id'], name='note_content_object_idx'),
        ]


class PicklistValue(AuditedModel):
    """
    Tenant-specific customizable picklist values for dropdown fields.
    Allows admins to define custom status values, currencies, and other dropdown options.
    This is a generic model that can be used by any app for customizable dropdown fields.
    """
    COLOR_CHOICES = [
        ('gray', 'Gray'),
        ('sky', 'Sky'),
        ('amber', 'Amber'),
        ('emerald', 'Emerald'),
        ('purple', 'Purple'),
        ('rose', 'Rose'),
        ('indigo', 'Indigo'),
        ('teal', 'Teal'),
        ('orange', 'Orange'),
        ('pink', 'Pink'),
    ]

    STATUS_ROLE_CHOICES = [
        ('initial', 'Initial'),
        ('in_progress', 'In Progress'),
        ('resolved', 'Resolved'),
        ('cancelled', 'Cancelled'),
    ]

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE)
    category = models.CharField(max_length=50, help_text="Type of picklist (e.g., 'workitem_status', 'task_status', 'currency')")
    name = models.CharField(max_length=100, help_text="Display label shown to users")
    value = models.CharField(max_length=100, help_text="Internal value stored in database")
    color = models.CharField(max_length=20, choices=COLOR_CHOICES, default='gray', blank=True, help_text="Badge color for status display")
    sort_order = models.IntegerField(default=0, help_text="Controls display order in dropdowns (lower numbers appear first)")
    is_active = models.BooleanField(default=True, help_text="Only active values can be selected by users")
    is_system = models.BooleanField(default=False, help_text="System-protected values that should not be deleted")
    # Semantic role — decouples frontend logic from hardcoded status names.
    # Only used for workitem_status and task_status categories.
    status_role = models.CharField(
        max_length=20, choices=STATUS_ROLE_CHOICES, null=True, blank=True,
        help_text="Semantic role for status values. Allows frontend to trigger role-based behaviour without depending on the status name."
    )
    # Allowed next statuses for this value. Empty list means unrestricted.
    # Stored as a list of `value` strings from the same category.
    allowed_transitions = models.JSONField(
        default=list, blank=True,
        help_text="List of status values this can transition to. Empty = unrestricted."
    )
    created_date = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['category', 'sort_order', 'name']
        constraints = [
            models.UniqueConstraint(
                fields=['tenant', 'category', 'value'],
                name='unique_picklist_value_per_tenant_category'
            )
        ]
        indexes = [
            models.Index(fields=['tenant', 'category', 'is_active'], name='idx_picklist_tenant_cat_active'),
        ]

    def usage_count(self):
        """Return how many records currently reference this value."""
        from tasks.models import WorkItem, Task
        from customers.models import Customer, Lead
        from service.models import Employee
        mapping = {
            'workitem_status': lambda: WorkItem.objects.filter(status=self.value, tenant=self.tenant).count(),
            'task_status': lambda: Task.objects.filter(status=self.value, tenant=self.tenant).count(),
            'currency': lambda: WorkItem.objects.filter(currency=self.value, tenant=self.tenant).count(),
            'workitem_type': lambda: WorkItem.objects.filter(type=self.value, tenant=self.tenant).count(),
            'workitem_priority': lambda: WorkItem.objects.filter(priority=self.value, tenant=self.tenant).count(),
            'intake_method': lambda: WorkItem.objects.filter(intake_method=self.value, tenant=self.tenant).count(),
            'dropoff_method': lambda: WorkItem.objects.filter(dropoff_method=self.value, tenant=self.tenant).count(),
            'payment_method': lambda: WorkItem.objects.filter(payment_method=self.value, tenant=self.tenant).count(),
            'employee_role': lambda: Employee.objects.filter(role=self.value, tenant=self.tenant).count(),
            'referral_source': lambda: Customer.objects.filter(referral_source=self.value, tenant=self.tenant).count(),
            'lead_status': lambda: Lead.objects.filter(status=self.value, tenant=self.tenant).count(),
        }
        fn = mapping.get(self.category)
        return fn() if fn else 0

    def __str__(self):
        return f"{self.category}: {self.name} ({self.tenant})"


class Role(AuditedModel):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='roles')
    name = models.CharField(max_length=100)
    description = models.TextField(blank=True)

    class Meta:
        unique_together = ('tenant', 'name')

    def __str__(self):
        return f"{self.name} ({self.tenant.name})"


class RolePermission(AuditedModel):
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name='role_permissions')
    permission = models.ForeignKey(Permission, on_delete=models.CASCADE)

    class Meta:
        unique_together = ('role', 'permission')

    def __str__(self):
        return f"{self.role.name} → {self.permission.codename}"

class UserRole(AuditedModel):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='user_roles')
    role = models.ForeignKey(Role, on_delete=models.CASCADE, related_name='user_roles')

    class Meta:
        unique_together = ('user', 'role')

    def __str__(self):
        return f"{self.user.email} → {self.role.name} ({self.role.tenant.name})"


class APIKey(TimeStampedModel, AuditedModel):
    """
    API keys for external system authentication.
    Each key is tenant-scoped and has role-based permissions.
    """
    audit_redacted_fields = frozenset({'key_hash'})

    # Identity
    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        related_name='api_keys',
        help_text="Tenant this API key belongs to"
    )
    name = models.CharField(
        max_length=255,
        help_text="Descriptive name (e.g., 'n8n Production Integration')"
    )

    # Security - key storage
    key_hash = models.CharField(
        max_length=255,
        unique=True,
        help_text="Hashed API key (never store plaintext)"
    )
    prefix = models.CharField(
        max_length=12,
        db_index=True,
        help_text="Key prefix for identification (e.g., 'sk_live_abcd')"
    )

    # Permissions - reuse existing role system
    role = models.ForeignKey(
        Role,
        on_delete=models.PROTECT,
        related_name='api_keys',
        help_text="Role determines what permissions this API key has"
    )

    # Optional user link for action attribution
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='api_keys',
        help_text="Optional: User whose identity is used for action attribution (e.g., note authorship). "
                  "Permissions still come from the 'role' field, not this user."
    )

    # Optional integration link
    integration = models.ForeignKey(
        'integrations.TenantIntegration',
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='api_keys',
        help_text="Optional: Link to outbound integration for bidirectional flows"
    )

    # Status
    is_active = models.BooleanField(
        default=True,
        help_text="Inactive keys cannot authenticate"
    )
    expires_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Optional expiration date for this key"
    )

    # Audit - minimal security tracking
    last_used_at = models.DateTimeField(
        null=True,
        blank=True,
        help_text="Last time this key was used successfully"
    )
    last_used_ip = models.GenericIPAddressField(
        null=True,
        blank=True,
        help_text="IP address of last successful use"
    )
    usage_count = models.IntegerField(
        default=0,
        help_text="Total number of successful authentications"
    )

    # Metadata
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='created_api_keys',
        help_text="User who created this API key"
    )
    notes = models.TextField(
        blank=True,
        help_text="Optional notes about this API key"
    )

    class Meta:
        ordering = ['-created_on']
        verbose_name = "API Key"
        verbose_name_plural = "API Keys"
        indexes = [
            models.Index(fields=['tenant', 'is_active']),
            models.Index(fields=['prefix']),
        ]

    def __str__(self):
        return f"{self.name} ({self.prefix}...)"

    def clean(self):
        super().clean()
        if self.user and self.user.tenant_id and self.user.tenant_id != self.tenant_id:
            from django.core.exceptions import ValidationError
            raise ValidationError({
                'user': 'Linked user must belong to the same tenant as the API key.'
            })

    @staticmethod
    def generate_key(environment='live'):
        """
        Generate a new API key with Stripe-style format.
        Returns: (plaintext_key, prefix, key_hash)

        Format: sk_{environment}_{32-char-random}
        Example: sk_live_abcdef1234567890abcdef1234567890
        """
        # Generate secure random string (32 characters)
        random_part = secrets.token_hex(16)  # 16 bytes = 32 hex chars

        # Create full key with prefix
        plaintext_key = f"sk_{environment}_{random_part}"

        # Create displayable prefix (first 12 chars)
        prefix = plaintext_key[:12]

        # Hash the key for storage
        key_hash = make_password(plaintext_key)

        return plaintext_key, prefix, key_hash

    def check_key(self, plaintext_key):
        """
        Validate a plaintext key against this API key's hash.

        Args:
            plaintext_key: The plaintext API key to validate

        Returns:
            bool: True if key matches, False otherwise
        """
        return check_password(plaintext_key, self.key_hash)

    def is_valid(self):
        """
        Check if this API key is currently valid.

        Returns:
            bool: True if active and not expired, False otherwise
        """
        if not self.is_active:
            return False

        if self.expires_at and timezone.now() > self.expires_at:
            return False

        return True

    def update_usage(self, ip_address=None):
        """
        Update usage tracking for this API key.

        Args:
            ip_address: Optional IP address to record
        """
        self.last_used_at = timezone.now()
        self.usage_count += 1

        if ip_address:
            self.last_used_ip = ip_address

        # Use update to avoid triggering modified_on
        APIKey.objects.filter(pk=self.pk).update(
            last_used_at=self.last_used_at,
            last_used_ip=self.last_used_ip,
            usage_count=self.usage_count
        )

    def has_permission(self, permission_codename, tenant=None):
        """
        Check if this API key has a specific permission.
        Delegates to the associated role's permissions.

        Args:
            permission_codename: Django permission codename (e.g., 'tasks.add_workitem')
            tenant: Tenant to check (defaults to API key's tenant)

        Returns:
            bool: True if permission granted, False otherwise
        """
        # API keys are never superusers
        if tenant is None:
            tenant = self.tenant

        # Check if this API key's tenant matches the requested tenant
        if self.tenant != tenant:
            return False

        # Handle both 'app_label.codename' and 'codename' formats
        if '.' in permission_codename:
            app_label, codename = permission_codename.split('.', 1)
            return RolePermission.objects.filter(
                role=self.role,
                permission__codename=codename,
                permission__content_type__app_label=app_label
            ).exists()

        return RolePermission.objects.filter(
            role=self.role,
            permission__codename=permission_codename
        ).exists()


class Setting(AuditedModel):
    """
    Custom settings supporting both global defaults (tenant=null)
    and tenant-specific overrides.
    """
    VALUE_TYPES = [
        ('string', 'String'),
        ('numeric', 'Numeric'),
        ('boolean', 'Boolean'),
        ('date', 'Date'),
    ]

    tenant = models.ForeignKey(
        Tenant,
        on_delete=models.CASCADE,
        null=True,
        blank=True,
        related_name='settings',
        help_text="Leave empty for global default settings"
    )
    key = models.CharField(
        max_length=100,
        db_index=True,
        help_text="Unique identifier for this setting (e.g., 'tax_rate', 'company_name')"
    )
    value_type = models.CharField(
        max_length=10,
        choices=VALUE_TYPES,
        help_text="The data type of this setting's value"
    )

    # Typed value columns - only one should be populated based on value_type
    value_string = models.CharField(
        max_length=500,
        blank=True,
        null=True,
        help_text="Value when type is 'string'"
    )
    value_numeric = models.DecimalField(
        max_digits=15,
        decimal_places=4,
        blank=True,
        null=True,
        help_text="Value when type is 'numeric'"
    )
    value_boolean = models.BooleanField(
        blank=True,
        null=True,
        help_text="Value when type is 'boolean'"
    )
    value_date = models.DateField(
        blank=True,
        null=True,
        help_text="Value when type is 'date'"
    )

    description = models.TextField(
        blank=True,
        help_text="Optional description of what this setting controls"
    )
    created_on = models.DateTimeField(auto_now_add=True)
    modified_on = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['key', 'tenant']
        constraints = [
            models.UniqueConstraint(
                fields=['tenant', 'key'],
                name='unique_setting_per_tenant'
            ),
        ]
        indexes = [
            models.Index(fields=['key', 'tenant'], name='idx_setting_key_tenant'),
        ]
        verbose_name = "Setting"
        verbose_name_plural = "Settings"

    def __str__(self):
        tenant_label = self.tenant.name if self.tenant else "Global"
        return f"{self.key} ({tenant_label})"

    @property
    def value(self):
        """Return the typed value based on value_type."""
        if self.value_type == 'string':
            return self.value_string
        elif self.value_type == 'numeric':
            return self.value_numeric
        elif self.value_type == 'boolean':
            return self.value_boolean
        elif self.value_type == 'date':
            return self.value_date
        return None

    @value.setter
    def value(self, val):
        """Set the appropriate typed column based on value_type."""
        # Clear all value columns first
        self.value_string = None
        self.value_numeric = None
        self.value_boolean = None
        self.value_date = None

        if self.value_type == 'string':
            self.value_string = val
        elif self.value_type == 'numeric':
            self.value_numeric = val
        elif self.value_type == 'boolean':
            self.value_boolean = val
        elif self.value_type == 'date':
            self.value_date = val

    def clean(self):
        """Validate that the appropriate value column is set for the value_type."""
        from django.core.exceptions import ValidationError

        if self.value_type == 'string' and self.value_string is None:
            raise ValidationError({'value_string': 'String value is required for string type.'})
        elif self.value_type == 'numeric' and self.value_numeric is None:
            raise ValidationError({'value_numeric': 'Numeric value is required for numeric type.'})
        elif self.value_type == 'boolean' and self.value_boolean is None:
            raise ValidationError({'value_boolean': 'Boolean value is required for boolean type.'})
        elif self.value_type == 'date' and self.value_date is None:
            raise ValidationError({'value_date': 'Date value is required for date type.'})

    @classmethod
    def get_value(cls, key, tenant=None, default=None):
        """
        Get a setting value, with tenant override taking precedence over global.

        Args:
            key: The setting key to look up
            tenant: Optional tenant for tenant-specific override
            default: Default value if setting not found

        Returns:
            The setting value (properly typed) or default
        """
        # Try tenant-specific first
        if tenant:
            try:
                setting = cls.objects.get(key=key, tenant=tenant)
                return setting.value
            except cls.DoesNotExist:
                pass

        # Fall back to global
        try:
            setting = cls.objects.get(key=key, tenant__isnull=True)
            return setting.value
        except cls.DoesNotExist:
            return default

    @classmethod
    def get_all_merged(cls, tenant):
        """
        Get all settings merged for a tenant.
        Tenant-specific settings override global defaults.

        Returns:
            dict: {key: {value, value_type, is_override, description}}
        """
        result = {}

        # First, get all global settings
        global_settings = cls.objects.filter(tenant__isnull=True)
        for setting in global_settings:
            result[setting.key] = {
                'value': setting.value,
                'value_type': setting.value_type,
                'is_override': False,
                'description': setting.description,
            }

        # Then, overlay tenant-specific settings
        if tenant:
            tenant_settings = cls.objects.filter(tenant=tenant)
            for setting in tenant_settings:
                result[setting.key] = {
                    'value': setting.value,
                    'value_type': setting.value_type,
                    'is_override': True,
                    'description': setting.description,
                }

        return result


class EmailMessage(AuditedModel):
    audit_ignored_fields = frozenset({'status', 'sent_at', 'delivered_at', 'provider_message_id', 'error_message'})
    audit_redacted_fields = frozenset({'reply_token'})

    STATUS_CHOICES = [
        ('queued', 'Queued'),
        ('sending', 'Sending'),
        ('sent', 'Sent'),
        ('delivered', 'Delivered'),
        ('bounced', 'Bounced'),
        ('complained', 'Complained'),
        ('failed', 'Failed'),
        ('received', 'Received'),
    ]
    DIRECTION_CHOICES = [('outbound', 'Outbound'), ('inbound', 'Inbound')]

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='email_messages')
    author = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True)
    direction = models.CharField(max_length=10, choices=DIRECTION_CHOICES, default='outbound', db_index=True)
    from_email = models.CharField(max_length=320, blank=True)  # resolved From (outbound) / customer address (inbound)
    to_email = models.EmailField()
    cc_emails = models.JSONField(default=list, blank=True)
    subject = models.CharField(max_length=998)
    body_html = models.TextField()
    body_text = models.TextField(blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='queued')
    error_message = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)

    # Threading / provider correlation
    provider_message_id = models.CharField(max_length=255, blank=True, db_index=True)  # ESP id (Resend UUID)
    message_id_header = models.CharField(max_length=998, blank=True)  # RFC 5322 Message-ID
    in_reply_to = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='replies')
    reply_token = models.CharField(max_length=32, blank=True, db_index=True)  # reply+<token>@REPLY_DOMAIN

    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    content_object = GenericForeignKey("content_type", "object_id")

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.UniqueConstraint(
                fields=['reply_token'],
                condition=~models.Q(reply_token=''),
                name='unique_nonempty_reply_token',
            ),
        ]
        indexes = [
            # Every detail page resolves its emails via the generic FK.
            models.Index(fields=['content_type', 'object_id'], name='email_content_object_idx'),
        ]


class EmailAttachment(AuditedModel):
    email = models.ForeignKey(EmailMessage, on_delete=models.CASCADE, related_name='attachments')
    file = models.FileField(upload_to='email_attachments/%Y/%m/')
    filename = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=100, blank=True)
    size = models.PositiveIntegerField(default=0)

    def __str__(self):
        return self.filename


class EmailTemplate(AuditedModel):
    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='email_templates')
    name = models.CharField(max_length=255)
    subject = models.CharField(max_length=998, blank=True)
    body_html = models.TextField(blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name='created_email_templates')
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name']
        unique_together = [('tenant', 'name')]

    def __str__(self):
        return f"{self.name} ({self.tenant})"


class CustomField(AuditedModel):
    MODEL_CHOICES = [
        ('workitem', 'Work Item'),
        ('task', 'Task'),
        ('customer', 'Customer'),
    ]
    FIELD_TYPES = [
        ('text', 'Short Text'),
        ('textarea', 'Long Text'),
        ('number', 'Number'),
        ('date', 'Date'),
        ('checkbox', 'Checkbox'),
        ('dropdown', 'Dropdown'),
    ]

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='custom_fields')
    model_name = models.CharField(max_length=50, choices=MODEL_CHOICES)
    label = models.CharField(max_length=100)
    field_key = models.SlugField(max_length=100)
    field_type = models.CharField(max_length=20, choices=FIELD_TYPES)
    is_required = models.BooleanField(default=False)
    config = models.JSONField(default=dict, blank=True)
    sort_order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        unique_together = [('tenant', 'model_name', 'field_key')]
        ordering = ['model_name', 'sort_order', 'label']
        permissions = [('manage_custom_fields', 'Can manage custom field definitions')]

    def __str__(self):
        return f"{self.label} ({self.model_name}, {self.tenant})"


def photo_upload_path(instance, filename):
    """Tenant-namespaced storage path: photos/{tenant}/{model}/{object_id}/{uuid}.{ext}.

    Isolating by tenant + parent object keeps a leaked/guessed path from
    reaching another tenant's files, matching FORM_DOCUMENTS_PATH's intent.
    """
    ext = (filename.rsplit('.', 1)[-1] if '.' in filename else 'jpg').lower()
    model = instance.content_type.model if instance.content_type_id else 'unknown'
    return f"photos/{instance.tenant_id}/{model}/{instance.object_id}/{uuid.uuid4().hex}.{ext}"


def photo_thumb_path(instance, filename):
    ext = (filename.rsplit('.', 1)[-1] if '.' in filename else 'jpg').lower()
    model = instance.content_type.model if instance.content_type_id else 'unknown'
    return f"photos/{instance.tenant_id}/{model}/{instance.object_id}/thumbs/{uuid.uuid4().hex}.{ext}"


class Photo(AuditedModel):
    """A photo attached to any tenant-scoped object (WorkItem, Task, Asset).

    Uses the same generic-FK shape as Note/EmailMessage so one model serves
    every attach point. Primary use is intake condition photos, so records are
    treated as evidence: no edit-in-place, soft delete only, always attributed.
    """
    CATEGORY_CHOICES = [
        ('intake', 'Intake condition'),
        ('progress', 'Repair progress'),
        ('completion', 'Completion'),
        ('other', 'Other'),
    ]
    UPLOADED_VIA_CHOICES = [
        ('web', 'Desktop upload'),
        ('mobile_link', 'QR mobile upload'),
    ]

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='photos')

    # Generic relation — same shape as Note (see above) and EmailMessage.
    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    content_object = GenericForeignKey("content_type", "object_id")

    image = models.ImageField(upload_to=photo_upload_path)
    thumbnail = models.ImageField(upload_to=photo_thumb_path, null=True, blank=True)
    filename = models.CharField(max_length=255)
    mime_type = models.CharField(max_length=100, blank=True)
    size = models.PositiveIntegerField(default=0)
    width = models.PositiveIntegerField(null=True, blank=True)
    height = models.PositiveIntegerField(null=True, blank=True)

    caption = models.CharField(max_length=255, blank=True)
    category = models.CharField(max_length=20, choices=CATEGORY_CHOICES, default='other')

    uploaded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='uploaded_photos',
    )
    uploaded_via = models.CharField(max_length=20, choices=UPLOADED_VIA_CHOICES, default='web')
    upload_link = models.ForeignKey(
        'PhotoUploadLink', on_delete=models.SET_NULL, null=True, blank=True,
        related_name='photos',
    )

    created_at = models.DateTimeField(auto_now_add=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [
            models.Index(fields=['content_type', 'object_id'], name='photo_content_object_idx'),
            models.Index(fields=['tenant', 'created_at']),
        ]

    def __str__(self):
        return self.filename or f"Photo #{self.pk}"


class PhotoUploadLink(AuditedModel):
    """Short-lived, single-object token that authorizes photo uploads from an
    unauthenticated phone (scanned QR). Hashed like APIKey; never stored
    plaintext. Unlike APIKey it targets exactly one object and expires quickly
    — it's a one-off upload session, not a standing credential.
    """
    audit_redacted_fields = frozenset({'token_hash'})

    tenant = models.ForeignKey(Tenant, on_delete=models.CASCADE, related_name='photo_upload_links')

    content_type = models.ForeignKey(ContentType, on_delete=models.CASCADE)
    object_id = models.PositiveIntegerField()
    content_object = GenericForeignKey("content_type", "object_id")

    token_hash = models.CharField(max_length=255, unique=True)
    prefix = models.CharField(max_length=12, db_index=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='created_photo_upload_links',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    used_count = models.PositiveIntegerField(default=0)
    is_active = models.BooleanField(default=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=['prefix'])]

    def __str__(self):
        return f"UploadLink {self.prefix}… ({self.tenant})"

    @staticmethod
    def generate_token():
        """Return (plaintext_token, prefix, token_hash). Plaintext is shown once."""
        plaintext = f"put_{secrets.token_urlsafe(32)}"
        prefix = plaintext[:12]
        return plaintext, prefix, make_password(plaintext)

    def check_token(self, plaintext):
        return check_password(plaintext, self.token_hash)

    def is_valid(self):
        return self.is_active and timezone.now() <= self.expires_at