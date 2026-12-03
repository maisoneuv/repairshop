"""
Guardrail: every model in our own apps records who created and last modified
it, and when.

If the coverage test fails for a model you just added, make it inherit
core.audit.AuditedModel (in place of models.Model, or alongside a mixin).
"""
from auditlog.registry import auditlog
from django.contrib.auth.models import AnonymousUser
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase
from django.utils import timezone
from rest_framework.response import Response
from rest_framework.test import APIRequestFactory, force_authenticate
from rest_framework.views import APIView

from core.audit import AUDIT_FIELDS, AuditedModel, AuditUserMiddleware, project_models
from core.models import User
from tenants.models import Tenant


class AuditCoverageTest(SimpleTestCase):
    def test_every_project_model_inherits_audited_model(self):
        missing = sorted(
            m._meta.label for m in project_models() if not issubclass(m, AuditedModel)
        )
        self.assertEqual(missing, [], 'These models must inherit core.audit.AuditedModel')

    def test_every_project_model_has_audit_fields(self):
        missing = sorted(
            f'{m._meta.label}.{name}'
            for m in project_models()
            for name in AUDIT_FIELDS
            if name not in {f.name for f in m._meta.get_fields()}
        )
        self.assertEqual(missing, [])

    def test_ignored_and_redacted_fields_exist(self):
        unknown = sorted(
            f'{m._meta.label}.{name}'
            for m in project_models()
            for name in m.audit_ignored_fields | m.audit_redacted_fields
            if name not in {f.name for f in m._meta.get_fields()}
        )
        self.assertEqual(unknown, [])

    def test_change_history_tracks_every_model_except_add_only_logs(self):
        mismatched = sorted(
            m._meta.label for m in project_models()
            if auditlog.contains(m) != m.track_change_history
        )
        self.assertEqual(mismatched, [])
        untracked = sorted(m._meta.label for m in project_models() if not m.track_change_history)
        self.assertEqual(untracked, [
            'integrations.IntegrationRequestLog',
            'inventory.InventoryTransaction',
            'tasks.Notification',
            'tasks.StageTransition',
        ])


def run_in_request(user, fn):
    request = RequestFactory().post('/')
    request.user = user
    AuditUserMiddleware(lambda req: fn() or HttpResponse())(request)


class AuditStampingTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice = User.objects.create_user(email='alice@example.com', password='x')
        cls.bob = User.objects.create_user(email='bob@example.com', password='x')

    def test_create_and_update_are_attributed_to_request_user(self):
        holder = {}
        run_in_request(self.alice, lambda: holder.update(
            tenant=Tenant.objects.create(name='Shop', subdomain='shop')
        ))
        tenant = holder['tenant']
        tenant.refresh_from_db()
        self.assertEqual(tenant.created_by, self.alice)
        self.assertEqual(tenant.updated_by, self.alice)
        self.assertIsNotNone(tenant.created_at)
        first_update = tenant.updated_at

        def rename():
            tenant.name = 'Shop 2'
            tenant.save()

        run_in_request(self.bob, rename)
        tenant.refresh_from_db()
        self.assertEqual(tenant.created_by, self.alice)
        self.assertEqual(tenant.updated_by, self.bob)
        self.assertGreater(tenant.updated_at, first_update)

    def test_saves_outside_a_request_are_unattributed(self):
        tenant = Tenant.objects.create(name='Shop', subdomain='shop')
        self.assertIsNone(tenant.created_by)
        self.assertIsNone(tenant.updated_by)

    def test_anonymous_request_is_unattributed(self):
        holder = {}
        run_in_request(AnonymousUser(), lambda: holder.update(
            tenant=Tenant.objects.create(name='Shop', subdomain='shop')
        ))
        self.assertIsNone(holder['tenant'].created_by)

    def test_partial_save_still_counts_as_modification(self):
        tenant = Tenant.objects.create(name='Shop', subdomain='shop')
        first_update = tenant.updated_at

        def partial_save():
            tenant.name = 'Edited'
            tenant.save(update_fields=['name'])

        run_in_request(self.bob, partial_save)
        tenant.refresh_from_db()
        self.assertEqual(tenant.updated_by, self.bob)
        self.assertGreater(tenant.updated_at, first_update)

    def test_login_does_not_count_as_modification(self):
        self.alice.refresh_from_db()
        before = (self.alice.updated_at, self.alice.updated_by_id)

        def log_in():
            self.alice.last_login = timezone.now()
            self.alice.save(update_fields=['last_login'])

        run_in_request(self.alice, log_in)
        self.alice.refresh_from_db()
        self.assertEqual((self.alice.updated_at, self.alice.updated_by_id), before)

        def edit_and_log_in():
            self.alice.name = 'Alice'
            self.alice.save(update_fields=['name', 'last_login'])

        run_in_request(self.bob, edit_and_log_in)
        self.alice.refresh_from_db()
        self.assertEqual(self.alice.updated_by, self.bob)

    def test_user_authenticated_by_drf_inside_the_view_is_attributed(self):
        class CreateTenant(APIView):
            def post(self, request):
                Tenant.objects.create(name='Shop', subdomain='shop')
                return Response(status=201)

        request = APIRequestFactory().post('/')
        force_authenticate(request, user=self.alice)
        # Django's AuthenticationMiddleware would have left this anonymous; the
        # real user only appears once DRF authenticates inside the view.
        request.user = AnonymousUser()
        AuditUserMiddleware(CreateTenant.as_view())(request)

        self.assertEqual(Tenant.objects.get(subdomain='shop').created_by, self.alice)
