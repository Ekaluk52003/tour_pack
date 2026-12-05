from datetime import date, timedelta

from django.contrib.auth.models import User
from django.test import TestCase

from .models import (City, Hotel, Service, ServicePrice, ServiceType, TourDay, TourDayService,
                     TourPackageQuote, TourPackType)


class SuggestTourQuoteTest(TestCase):
    """/suggest-tour-quote/ copies whole blocks of days from past quotes that share the route."""

    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser('tester', password='x')  # suggest is superuser-only
        cls.pack = TourPackType.objects.create(name='Standard')
        cls.cities = {n: City.objects.create(name=n) for n in ('Aaa', 'Bbb', 'Ccc', 'Ddd')}
        cls.hotels = {n: Hotel.objects.create(name=f'Hotel {n}', city=c) for n, c in cls.cities.items()}
        cls.tour_type = ServiceType.objects.create(name='Tour')
        cls.transfer_type = ServiceType.objects.create(name='Transfer')
        cls.ref = 1000

    def service(self, name, city, transfer=False):
        sv, created = Service.objects.get_or_create(
            name=name, service_type=self.transfer_type if transfer else self.tour_type)
        if created:
            sv.cities.add(self.cities[city])
            ServicePrice.objects.create(service=sv, tour_pack_type=self.pack, price=100)
        return sv

    def quote(self, stops):
        """stops = [(city, nights, hotel_city, [[service per night], ...])]; returns package_reference."""
        SuggestTourQuoteTest.ref += 1
        q = TourPackageQuote.objects.create(name='q', customer_name='c', package_reference=str(self.ref))
        day = date(2026, 1, 1)
        for city, nights, hotel, per_night in stops:
            for n in range(nights):
                td = TourDay.objects.create(tour_package=q, date=day, city=self.cities[city], hotel=self.hotels[hotel])
                for sv in (per_night[n] if n < len(per_night) else []):
                    TourDayService.objects.create(tour_day=td, service=sv, price_at_booking=100)
                day += timedelta(days=1)
        return q.package_reference

    def suggest(self, route):
        self.client.force_login(self.user)
        r = self.client.get('/suggest-tour-quote/', {'route': route, 'tour_pack_type': self.pack.id})
        self.assertEqual(r.status_code, 200)
        return r.json()['days']

    def test_whole_route_copied_from_one_quote_most_common_pattern_wins(self):
        tour_a, tour_b = self.service('Tour A', 'Bbb'), self.service('Tour B', 'Bbb')
        common = lambda t: [('Aaa', 2, 'Aaa', []), ('Bbb', 2, 'Bbb', [[t], []])]
        self.quote(common(tour_a))
        newest_common = self.quote(common(tour_a))   # same pattern twice
        self.quote(common(tour_b))                   # newer, but a rarer pattern
        days = self.suggest('Aaa:2,Bbb:2')
        self.assertEqual(len(days), 4)
        self.assertEqual({d['source_ref'] for d in days}, {newest_common})
        self.assertEqual([s['name'] for s in days[2]['services']], ['Tour A'])
        self.assertEqual((days[0]['same'], days[0]['matches']), (2, 3))

    def test_next_leg_fills_only_new_stop_and_never_changes_previous(self):
        first = self.quote([('Aaa', 2, 'Aaa', []), ('Bbb', 2, 'Bbb', [])])
        second = self.quote([('Bbb', 2, 'Ddd', []), ('Ccc', 2, 'Ccc', [])])  # its Bbb uses another hotel
        days = self.suggest('Aaa:2,Bbb:2,Ccc:2')
        self.assertEqual([d['source_ref'] for d in days], [first] * 4 + [second] * 2)
        self.assertEqual({d['hotel_name'] for d in days[2:4]}, {'Hotel Bbb'})

    def test_different_nights_stretch_with_hotel_only_day_before_last_and_trim(self):
        tour = self.service('Tour A', 'Aaa')
        dep = self.service('Dep', 'Aaa', transfer=True)
        self.quote([('Aaa', 3, 'Aaa', [[tour], [tour], [dep]]), ('Bbb', 2, 'Bbb', [])])
        days = self.suggest('Aaa:4,Bbb:2')
        self.assertEqual([[s['name'] for s in d['services']] for d in days[:4]], [['Tour A'], ['Tour A'], [], ['Dep']])
        self.assertEqual([d['mode'] for d in days], ['exact', 'exact', 'approx', 'exact', 'exact', 'exact'])
        days = self.suggest('Aaa:2,Bbb:2')  # trim: first and last day kept
        self.assertEqual([[s['name'] for s in d['services']] for d in days[:2]], [['Tour A'], ['Dep']])
        self.assertEqual([d['mode'] for d in days[:2]], ['exact', 'approx'])

    def test_no_route_match_is_left_for_user(self):
        self.quote([('Aaa', 2, 'Aaa', []), ('Bbb', 2, 'Bbb', [])])
        for route in ('Bbb:2,Aaa:2', 'Ccc:2,Ddd:2'):  # order differs / unknown pair
            days = self.suggest(route)
            self.assertTrue(all(d['mode'] == 'none' and d['manual'] and not d['services'] for d in days), route)

    def test_transfer_not_copied_when_next_leg_is_not_in_the_past_quote(self):
        transfer = self.service('Transfer to Ccc', 'Bbb', transfer=True)
        tour = self.service('Tour', 'Bbb')
        self.quote([('Aaa', 2, 'Aaa', []), ('Bbb', 2, 'Bbb', [[], [transfer, tour]])])  # Bbb's last night
        days = self.suggest('Aaa:2,Bbb:2,Ccc:2')
        self.assertEqual([s['name'] for s in days[3]['services']], ['Tour'])  # tour kept, transfer dropped
        self.assertIn('departure transfer not copied', days[3]['reason'])
        self.assertEqual(days[4]['mode'], 'none')  # Ccc has no match

    def test_arrival_transfer_kept_when_route_matches(self):
        transfer = self.service('Airport transfer', 'Aaa', transfer=True)
        self.quote([('Aaa', 2, 'Aaa', [[transfer]]), ('Bbb', 1, 'Bbb', [])])
        days = self.suggest('Aaa:2,Bbb:1')
        self.assertEqual([s['name'] for s in days[0]['services']], ['Airport transfer'])
        self.assertEqual(days[0]['reason'], '')

    def test_bad_route_is_rejected(self):
        self.client.force_login(self.user)
        r = self.client.get('/suggest-tour-quote/', {'route': 'Nowhere:2', 'tour_pack_type': self.pack.id})
        self.assertEqual(r.status_code, 400)


class CancelInvoiceTest(TestCase):
    """Cancelling an invoice cancels its pending supplier payments, but keeps paid ones."""

    def test_cancel_cancels_pending_expenses(self):
        import json
        from django.urls import reverse
        from .models import Invoice, SupplierExpense
        self.client.force_login(User.objects.create_superuser('admin', password='x'))
        q = TourPackageQuote.objects.create(name='q', customer_name='c', package_reference='CXL1')
        inv = Invoice.objects.create(tour_package=q)
        expenses = [{'supplier_name': 'S', 'description': 'd', 'amount': '10', 'status': s} for s in ('Pending', 'Paid')]
        self.client.post(reverse('edit_invoice', args=[inv.id]), {
            'status': 'Cancelled', 'issue_date': '2026-01-01', 'invoice_items_json': '[]', 'supplier_expenses_json': json.dumps(expenses)})
        self.assertEqual(sorted(SupplierExpense.objects.filter(invoice=inv).values_list('status', flat=True)),
                         ['Cancelled', 'Paid'])


class PendingPaymentListTest(TestCase):
    def setUp(self):
        from .models import Invoice, SupplierExpense
        self.client.force_login(User.objects.create_superuser('admin', password='x'))
        inv = Invoice.objects.create(tour_package=TourPackageQuote.objects.create(name='q', customer_name='c', package_reference='PPL1'))
        for i in range(21):
            SupplierExpense.objects.create(invoice=inv, supplier_name='A & B', description='d', amount=10)
        SupplierExpense.objects.create(invoice=inv, supplier_name='A & B', description='d', amount=99, status='Cancelled')
        self.paid = SupplierExpense.objects.create(invoice=inv, supplier_name='A & B', description='d', amount=5, status='Paid')

    def test_defaults_to_pending_and_totals_skip_cancelled(self):
        r = self.client.get('/pending-payments/')
        self.assertEqual(r.context['expense_count'], 21)
        r = self.client.get('/pending-payments/', {'status': 'all'})
        self.assertEqual((r.context['expense_count'], r.context['total_amount'], r.context['pending_amount']), (23, 215, 210))

    def test_bad_date_ignored_and_filters_encoded_for_paging(self):
        r = self.client.get('/pending-payments/', {'supplier': 'A & B', 'due_date_from': 'junk', 'page': 2})
        self.assertEqual(r.status_code, 200)
        self.assertIn('supplier=A+%26+B', r.context['extra_params'])
        self.assertNotIn('page=', r.context['extra_params'])

    def test_mark_paid_rejects_offsite_next(self):
        from django.urls import reverse
        url = reverse('update_supplier_expense_status', args=[self.paid.id])
        r = self.client.post(url, {'status': 'Paid', 'next': 'https://evil.example/'})
        self.assertNotIn('evil', r['Location'])
        r = self.client.post(url, {'status': 'Paid', 'next': '/pending-payments/?page=2'})
        self.assertEqual(r['Location'], '/pending-payments/?page=2')


class SupplierPaymentOverviewTest(TestCase):
    def test_slash_in_supplier_name_and_cancelled_excluded(self):
        from django.urls import reverse
        from .models import Invoice, SupplierExpense
        self.client.force_login(User.objects.create_superuser('admin', password='x'))
        inv = Invoice.objects.create(tour_package=TourPackageQuote.objects.create(name='q', customer_name='c', package_reference='SPO1'))
        SupplierExpense.objects.create(invoice=inv, supplier_name='SO/ Bangkok', description='d', amount=10)
        SupplierExpense.objects.create(invoice=inv, supplier_name='SO/ Bangkok', description='d', amount=99, status='Cancelled')
        r = self.client.get(reverse('supplier_payment_overview'))
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.context['grand_total'], 10)
        r = self.client.get(reverse('supplier_payment_detail', args=['SO/ Bangkok']), {'status': 'all'})
        self.assertEqual((r.status_code, r.context['total']), (200, 10))


class InvoiceDeleteTest(TestCase):
    """Only Draft invoices with no paid supplier payments can be deleted; the rest must be cancelled."""

    def test_delete_rules(self):
        from django.urls import reverse
        from .models import Invoice, SupplierExpense
        self.client.force_login(User.objects.create_superuser('admin', password='x'))
        q = TourPackageQuote.objects.create(name='q', customer_name='c', package_reference='9001', tour_pack_type=TourPackType.objects.create(name='Std'))
        draft = Invoice.objects.create(tour_package=q, status='Draft')
        SupplierExpense.objects.create(invoice=draft, supplier_name='S', description='d', amount=10)
        sent = Invoice.objects.create(tour_package=q, status='Sent')
        paid_draft = Invoice.objects.create(tour_package=q, status='Draft')
        SupplierExpense.objects.create(invoice=paid_draft, supplier_name='S', description='d', amount=10, status='Paid')

        self.assertContains(self.client.get(reverse('invoice_detail', args=[draft.id])), 'Delete Invoice')
        self.assertNotContains(self.client.get(reverse('invoice_detail', args=[sent.id])), 'Delete Invoice')

        for inv in (sent, paid_draft):
            self.client.post(reverse('invoice_delete', args=[inv.id]))
            self.assertTrue(Invoice.objects.filter(id=inv.id).exists())
        self.client.get(reverse('invoice_delete', args=[draft.id]))  # GET never deletes
        self.assertTrue(Invoice.objects.filter(id=draft.id).exists())

        r = self.client.post(reverse('invoice_delete', args=[draft.id]))
        self.assertRedirects(r, reverse('invoice_list'))
        self.assertFalse(Invoice.objects.filter(id=draft.id).exists())
        self.assertFalse(SupplierExpense.objects.filter(invoice_id=draft.id).exists())


class QuoteDetailInvoiceLinksTest(TestCase):
    def test_invoice_links_only_for_superuser_or_owner(self):
        from django.urls import reverse
        from .models import Invoice
        staff = User.objects.create_user('staff')
        q = TourPackageQuote.objects.create(name='q', customer_name='c', package_reference='9002',
                                            tour_pack_type=TourPackType.objects.create(name='Std'),
                                            prepare_by_user=staff)
        inv = Invoice.objects.create(tour_package=q)
        url, link = reverse('tour_package_detail', args=['9002']), reverse('invoice_detail', args=[inv.id])
        self.client.force_login(staff)
        self.assertNotContains(self.client.get(url), link)
        self.client.force_login(User.objects.create_superuser('admin', password='x'))
        self.assertContains(self.client.get(url), link)


class TourPackagesInvoiceColumnTest(TestCase):
    def test_invoice_column_only_for_superuser_or_owner(self):
        from django.contrib.auth.models import Group
        from .models import Invoice
        staff = User.objects.create_user('staff')
        q = TourPackageQuote.objects.create(name='q', customer_name='c', package_reference='9003', prepare_by_user=staff)
        inv = Invoice.objects.create(tour_package=q)
        self.client.force_login(staff)
        self.assertNotContains(self.client.get('/'), inv.invoice_number)
        staff.groups.add(Group.objects.create(name='owner'))
        self.assertContains(self.client.get('/'), inv.invoice_number)


class QuoteAnalysisTest(TestCase):
    def test_rates_by_alternative_hotels(self):
        self.client.force_login(User.objects.create_superuser('admin', password='x'))
        TourPackageQuote.objects.create(name='a', customer_name='HAS_Tibo', connection_ref='123', alternative_hotels=[{'name': 'H1'}])
        TourPackageQuote.objects.create(name='b', customer_name='HAS_Tibo', connection_ref=' ')
        r = self.client.get('/quote-analysis/', {'date_from': 'junk'})
        self.assertEqual((r.context['total'], r.context['won'], r.context['rate']), (2, 1, 50.0))
        alt = {t: rows for t, _, rows in r.context['sections']}['Alternative hotels offered']
        self.assertEqual([(x['key'], x['rate']) for x in alt], [('With alternative hotels', 100.0), ('No alternative hotels', 0.0)])

    def test_only_superuser_or_owner(self):
        from django.contrib.auth.models import Group
        user = User.objects.create_user('assist', password='x')
        user.groups.add(Group.objects.create(name='assistance'))
        self.client.force_login(user)
        self.assertEqual(self.client.get('/quote-analysis/').status_code, 403)
        user.groups.add(Group.objects.create(name='owner'))
        self.assertEqual(self.client.get('/quote-analysis/').status_code, 200)


class QuoteAccessTest(TestCase):
    """All see every quote; only the preparer (not owner group) or a superuser edits; email + invoices are owner/superuser only."""

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import Group
        cls.mine_user = User.objects.create_user('mine', password='x')
        cls.other = User.objects.create_user('other', password='x')
        cls.owner = User.objects.create_user('boss', password='x')
        cls.owner.groups.add(Group.objects.create(name='owner'))
        cls.admin = User.objects.create_superuser('admin', password='x')
        pack = TourPackType.objects.create(name='Std')
        cls.mine = TourPackageQuote.objects.create(name='MineQ', customer_name='c', package_reference='7001',
                                                   tour_pack_type=pack, prepare_by_user=cls.mine_user)
        cls.theirs = TourPackageQuote.objects.create(name='TheirsQ', customer_name='c', package_reference='7002',
                                                     tour_pack_type=pack, prepare_by_user=cls.other)

    def get(self, user, url):
        self.client.force_login(user)
        return self.client.get(url)

    def test_everyone_can_view_all_quotes(self):
        for u in (self.mine_user, self.owner, self.admin):
            r = self.get(u, '/')
            self.assertContains(r, 'MineQ')
            self.assertContains(r, 'TheirsQ')
            self.assertEqual(self.get(u, f'/{self.theirs.package_reference}/').status_code, 200)

    def test_staff_edits_only_own_quote(self):
        self.assertEqual(self.get(self.mine_user, f'/{self.mine.package_reference}/edit/').status_code, 200)
        r = self.get(self.mine_user, f'/{self.theirs.package_reference}/edit/')
        self.assertEqual(r.status_code, 302)
        r = self.client.post(f'/save-tour-package/{self.theirs.package_reference}/', data='{}', content_type='application/json')
        self.assertEqual(r.status_code, 403)

    def test_superuser_edits_any_quote(self):
        self.assertEqual(self.get(self.admin, f'/{self.theirs.package_reference}/edit/').status_code, 200)

    def test_owner_edits_only_hotel_cost_section_of_any_quote(self):
        import json
        self.client.force_login(self.owner)
        ref = self.theirs.package_reference
        self.assertEqual(self.client.get(f'/{ref}/edit/').status_code, 200)
        payload = {'hotelCosts': [{'hotel': 'H', 'price': 5, 'room': 1, 'nights': 1}], 'name': 'HACKED', 'remark_of_hotels': 'note'}
        r = self.client.post(f'/save-tour-package/{ref}/', data=json.dumps(payload), content_type='application/json')
        self.assertEqual(r.status_code, 200, r.content)
        self.theirs.refresh_from_db()
        self.assertEqual(self.theirs.hotel_costs[0]['price'], 5)
        self.assertEqual(self.theirs.remark_of_hotels, 'note')
        self.assertEqual(self.theirs.name, 'TheirsQ')  # basic fields stay locked
        r = self.client.post('/save-tour-package/', data='{}', content_type='application/json')
        self.assertEqual(r.status_code, 403)  # owner cannot submit a new quote

    def test_edit_buttons_shown_only_to_those_who_can_edit(self):
        edit = f'/{self.theirs.package_reference}/edit/'
        self.assertNotContains(self.get(self.mine_user, '/'), edit)
        self.assertContains(self.get(self.owner, f'/{self.theirs.package_reference}/'), edit)
        self.assertContains(self.get(self.admin, '/'), edit)

    def test_email_only_owner_or_superuser(self):
        url = f'/tour-package/{self.mine.id}/send-email/'
        self.client.force_login(self.mine_user)
        self.assertEqual(self.client.post(url).status_code, 403)
        self.assertNotContains(self.client.get(f'/{self.mine.package_reference}/'), 'email-form')
        self.client.force_login(self.owner)
        self.assertNotEqual(self.client.post(url).status_code, 403)
        self.assertContains(self.client.get(f'/{self.mine.package_reference}/'), 'email-form')

    def test_invoice_actions_hidden_and_blocked_for_staff(self):
        create = f'/invoices/{self.mine.package_reference}/create/'
        self.client.force_login(self.mine_user)
        self.assertNotContains(self.client.get(f'/{self.mine.package_reference}/'), create)
        for url in (create, '/invoices/', '/invoices/service-search/?q=a&tour_pack_type=1'):
            self.assertEqual(self.client.get(url).status_code, 403, url)
        self.client.force_login(self.owner)
        self.assertContains(self.client.get(f'/{self.mine.package_reference}/'), create)
