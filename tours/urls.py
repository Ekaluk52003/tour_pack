from django.urls import path, include
from django.conf import settings
from django.views.generic import TemplateView
from django.contrib.auth.decorators import login_required, user_passes_test
from . import views

urlpatterns = [
    # put save-tour-package as it may match to tour_package_detail or other route
    path('save-tour-package/', views.save_tour_package, name='save_tour_package'),
    path('save-tour-package/<int:package_reference>/', views.save_tour_package, name='update_tour_package'),
    path('create/', views.tour_package_quote, name='tour_package_quote'),
    path('<int:package_reference>/', views.tour_package_detail, name='tour_package_detail'),
    path('<int:package_reference>/edit/', views.tour_package_edit, name='tour_package_edit'),
    path('get-city-services/<int:city_id>/', views.get_city_services, name='get_city_services'),
    path('tour-package/<int:pk>/pdf/', views.tour_package_pdf, name='tour_package_pdf'),
    path('tour-package/<int:pk>/pdf-no-cost/', views.tour_package_pdf_no_cost, name='tour_package_pdf_no_cost'),
    path('', views.tour_packages, name='tour_packages'),
    path('get-predefined-tour-quote/<int:quote_id>/', views.get_predefined_tour_quote, name='get_predefined_tour_quote'),
    path('route-suggest-guide/', user_passes_test(lambda u: u.is_superuser)(TemplateView.as_view(template_name='tour_quote/route_suggest_guide.html')), name='route_suggest_guide'),
    path('quote-analysis/', views.quote_analysis, name='quote_analysis'),
    path('impersonate/', views.impersonate_users, name='impersonate_users'),
    path('impersonate/<int:user_id>/', views.impersonate_start, name='impersonate_start'),
    path('impersonate/stop/', views.impersonate_stop, name='impersonate_stop'),
    path('suggest-tour-quote/', views.suggest_tour_quote, name='suggest_tour_quote'),
    path('tour-package/<int:pk>/send-email/', views.send_tour_package_email, name='send_tour_package_email'),
    path('tour-package/<str:package_reference>/duplicate/', views.duplicate_tour_package, name='duplicate_tour_package'),
    path('services/price-form/', views.service_price_form, name='service_price_form'),

    path('service-price-edit/', views.service_price_edit, name='service_price_edit'),
    path('get-service-prices/<int:service_id>/', views.get_service_prices, name='get_service_prices'),
    path('save-service-prices/', views.save_service_prices, name='save_service_prices'),
    path('service-list/', views.service_list, name='service_list'),
    
    path('tour-package/<int:pk>/export-json/', views.export_tour_package_json, name='export_tour_package_json'),
    path('tour-package/import-json/', views.import_tour_package_json, name='import_tour_package_json'),
    path('tour-package/<int:pk>/export-excel/', views.export_tourday_excel, name='export_tourday_excel'),

    # Invoice URLs
    path('invoices/service-search/', views.invoice_service_search, name='invoice_service_search'),
    path('invoices/', views.invoice_list, name='invoice_list'),
    path('invoices/<str:package_reference>/create/', views.create_invoice, name='create_invoice'),
    path('invoices/<int:invoice_id>/', views.invoice_detail, name='invoice_detail'),
    path('invoices/<int:invoice_id>/edit/', views.edit_invoice, name='edit_invoice'),
    path('invoices/<int:invoice_id>/delete/', views.invoice_delete, name='invoice_delete'),
    path('invoices/export-service-expense-template/<int:tour_pack_type_id>/', views.export_service_expense_template, name='export_service_expense_template'),
    path('invoices/<int:invoice_id>/pdf/', views.invoice_pdf, name='invoice_pdf'),
    path('invoices/<int:invoice_id>/payment-list/', views.payment_list_view, name='payment_list_view'),
    path('supplier-payments/', views.supplier_payment_overview, name='supplier_payment_overview'),
    path('supplier-payments/<path:supplier_name>/', views.supplier_payment_detail, name='supplier_payment_detail'),
    path('pending-payments/', views.pending_payment_list, name='pending_payment_list'),
    path('supplier-expenses/<int:expense_id>/update-status/', views.update_supplier_expense_status, name='update_supplier_expense_status'),

    # Supplier management
    path('suppliers/', views.supplier_list, name='supplier_list'),
    path('suppliers/create/', views.supplier_create, name='supplier_create'),
    path('suppliers/<int:supplier_id>/edit/', views.supplier_edit, name='supplier_edit'),
    path('suppliers/<int:supplier_id>/delete/', views.supplier_delete, name='supplier_delete'),
]

