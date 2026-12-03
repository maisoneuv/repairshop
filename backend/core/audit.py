import contextvars

from django.conf import settings
from django.db import models
from django.utils import timezone

AUDIT_FIELDS = ('created_at', 'updated_at', 'created_by', 'updated_by')

_current_request = contextvars.ContextVar('audit_current_request', default=None)


class AuditUserMiddleware:
    """Remembers the request so model saves can attribute themselves to its user.

    The request (not the user) is stored because DRF authenticates inside the
    view, after middleware has run; it writes the result back onto this
    request, so reading `request.user` at save time sees API-key and JWT users.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        token = _current_request.set(request)
        try:
            return self.get_response(request)
        finally:
            _current_request.reset(token)


def current_user():
    user = getattr(_current_request.get(), 'user', None)
    # An API key without a linked user authenticates as an unsaved virtual
    # user, which has no row to point at.
    if user is None or not user.is_authenticated or user.pk is None:
        return None
    return user


def current_user_id():
    user = current_user()
    return user.pk if user else None


def project_models():
    """Concrete models defined in this codebase (not Django or third-party apps)."""
    from django.apps import apps

    for model in apps.get_models():
        if 'site-packages' in apps.get_app_config(model._meta.app_label).path:
            continue
        if model._meta.auto_created:
            continue
        yield model


def redact(value):
    return '[hidden]'


def stamp_created(objs):
    """bulk_create() skips save(), so the creator has to be set by hand."""
    user_id = current_user_id()
    for obj in objs:
        if obj.created_by_id is None:
            obj.created_by_id = user_id
        obj.updated_by_id = user_id
    return objs


def stamp_updated(objs):
    """bulk_update() skips save(); pass AUDIT_UPDATE_FIELDS along with the fields."""
    now, user_id = timezone.now(), current_user_id()
    for obj in objs:
        obj.updated_at = now
        obj.updated_by_id = user_id
    return objs


AUDIT_UPDATE_FIELDS = ['updated_at', 'updated_by']


def audit_update_kwargs():
    """Extra kwargs for QuerySet.update(), which bypasses save()."""
    return {'updated_at': timezone.now(), 'updated_by_id': current_user_id()}


class AuditedModel(models.Model):
    # System bookkeeping fields: a save that touches only these (e.g. a login
    # writing last_login) does not change updated_at / updated_by.
    audit_ignored_fields = frozenset()
    # Secrets: the change history records that they changed, never the value.
    audit_redacted_fields = frozenset()
    # False for add-only log tables, which never change after creation.
    track_change_history = True

    created_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        editable=False,
        related_name='+',
    )
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        editable=False,
        related_name='+',
    )

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        user_id = current_user_id()
        if self._state.adding and self.created_by_id is None:
            self.created_by_id = user_id

        update_fields = kwargs.get('update_fields')
        if update_fields is not None and set(update_fields) <= self.audit_ignored_fields:
            return super().save(*args, **kwargs)

        self.updated_by_id = user_id
        # Without this, auto_now would bump updated_at in memory but a partial
        # save(update_fields=[...]) would never write it.
        if update_fields:
            kwargs['update_fields'] = {*update_fields, 'updated_at', 'updated_by'}

        super().save(*args, **kwargs)
