from auditlog.models import LogEntry
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from core.models import User
from core.tests.test_audit import run_in_request
from tenants.models import Tenant


class ChangeHistoryTest(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.alice = User.objects.create_user(email='alice@example.com', password='x')
        cls.tenant = Tenant.objects.create(name='Shop', subdomain='shop')

    def updates(self, obj):
        return LogEntry.objects.get_for_object(obj).filter(action=LogEntry.Action.UPDATE)

    def test_edit_records_field_change_and_user(self):
        def rename():
            self.tenant.name = 'Renamed'
            self.tenant.save()

        run_in_request(self.alice, rename)

        entry = self.updates(self.tenant).get()
        self.assertEqual(entry.actor, self.alice)
        self.assertEqual(entry.changes_dict, {'name': ['Shop', 'Renamed']})

    def test_login_creates_no_history_entry(self):
        def log_in():
            self.alice.last_login = timezone.now()
            self.alice.save(update_fields=['last_login'])

        run_in_request(self.alice, log_in)
        self.assertFalse(self.updates(self.alice).exists())

    def test_secret_change_is_recorded_without_its_value(self):
        def change_password():
            self.alice.set_password('new-password')
            self.alice.save()

        run_in_request(self.alice, change_password)

        entry = self.updates(self.alice).get()
        self.assertEqual(entry.changes_dict['password'], ['[hidden]', '[hidden]'])

    def test_admin_history_page_shows_change_history(self):
        admin_user = User.objects.create_superuser(email='admin@example.com', password='x')

        def rename():
            self.tenant.name = 'Renamed'
            self.tenant.save()

        run_in_request(self.alice, rename)
        self.client.force_login(admin_user)

        response = self.client.get(reverse('admin:tenants_tenant_history', args=[self.tenant.pk]))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'Renamed')
        self.assertContains(response, 'alice@example.com')
