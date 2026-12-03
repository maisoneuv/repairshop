import types

from auditlog.models import LogEntry
from auditlog.registry import auditlog
from django.contrib import admin
from django.contrib.admin.utils import unquote
from django.contrib.admin.views.main import PAGE_VAR
from django.core.exceptions import PermissionDenied
from django.db.models.signals import pre_save
from django.http import Http404
from django.template.response import TemplateResponse
from django.utils.text import capfirst

from core.audit import AUDIT_FIELDS, current_user, project_models

HISTORY_PER_PAGE = 20


def register_models():
    for model in project_models():
        if not model.track_change_history:
            continue
        auditlog.register(
            model,
            exclude_fields=[*AUDIT_FIELDS, *model.audit_ignored_fields],
            mask_fields=list(model.audit_redacted_fields),
            mask_callable='core.audit.redact',
        )


def attribute_to_request_user(sender, instance, **kwargs):
    if instance.actor_id is not None:
        return
    user = current_user()
    if user is not None:
        instance.actor_id = user.pk
        instance.actor_email = user.email


def change_history_view(self, request, object_id, extra_context=None):
    obj = self.get_object(request, unquote(object_id))
    if obj is None:
        raise Http404
    if not self.has_view_permission(request, obj):
        raise PermissionDenied

    entries = LogEntry.objects.get_for_object(obj).select_related('actor').order_by('-timestamp')
    paginator = self.get_paginator(request, entries, HISTORY_PER_PAGE)
    page_obj = paginator.get_page(request.GET.get(PAGE_VAR, 1))

    context = {
        **self.admin_site.each_context(request),
        'title': f'Change history: {obj}',
        'module_name': str(capfirst(self.model._meta.verbose_name_plural)),
        'page_range': paginator.get_elided_page_range(page_obj.number),
        'page_var': PAGE_VAR,
        'pagination_required': paginator.count > HISTORY_PER_PAGE,
        'object': obj,
        'opts': self.model._meta,
        'log_entries': page_obj,
        **(extra_context or {}),
    }
    return TemplateResponse(request, 'auditlog/object_history.html', context)


def use_change_history_in_admin():
    """Point every tracked model's admin "History" button at the change log.

    Django's own history page only lists edits made through the admin, so it
    is empty for anything changed via the app or API.
    """
    for model, model_admin in admin.site._registry.items():
        if auditlog.contains(model):
            model_admin.history_view = types.MethodType(change_history_view, model_admin)


def install():
    register_models()
    pre_save.connect(attribute_to_request_user, sender=LogEntry, dispatch_uid='audit_log_entry_actor')
    use_change_history_in_admin()
