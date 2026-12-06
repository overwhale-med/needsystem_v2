from django.urls import path
from . import views

urlpatterns = [
    path('', views.sales_dashboard, name='sales_dashboard'),
    # Dashboard สำหรับทีม Support ฝ่ายขาย
    path('graphic/', views.graphic_dashboard, name='graphic_dashboard'),
    path('blueprint/', views.blueprint_dashboard, name='sales_blueprint_legacy'),
    path('hub/', views.sales_hub, name='sales_hub'),
    path('convert-quote/<int:qt_id>/', views.convert_quote_to_invoice, name='convert_quote_to_invoice'),

    path('pos/', views.pos_home, name='pos_home'),
    path('pos/checkout/', views.pos_checkout, name='pos_checkout'),
    path('pos/print/<str:order_code>/', views.pos_print_slip, name='pos_print_slip'),

    path('quotation/', views.quotation_list, name='quotation_list'),
    path('quotation/create/', views.quotation_create, name='quotation_create'),
    path('quotation/edit/<int:qt_id>/', views.quotation_edit, name='quotation_edit'),
    path('quotation/request-blueprint/<int:qt_id>/', views.request_quotation_blueprint, name='request_quotation_blueprint'),
    path('quotation/<int:qt_id>/price-chat/', views.qt_price_chat_messages_api, name='qt_price_chat_messages_api'),
    path('quotation/<int:qt_id>/price-chat/send/', views.qt_price_chat_send_api, name='qt_price_chat_send_api'),
    path('quotation/delete-item/<int:item_id>/', views.delete_item, name='delete_item'),
    path('quotation/print/<int:qt_id>/', views.quotation_print, name='quotation_print'),
    path('quotation/approve/<int:qt_id>/', views.quotation_approve, name='quotation_approve'),
    path('quotation/cancel/<int:qt_id>/', views.quotation_cancel, name='quotation_cancel'),
    path('quotation/clone/<int:qt_id>/', views.quotation_clone, name='quotation_clone'),
    path('quotation/create-job/<int:qt_id>/', views.create_job_order, name='create_job_order'),
    path('quotation/sign/<str:token>/', views.customer_sign_quotation, name='customer_sign_quotation'),

    path('deposit/', views.deposit_list, name='deposit_list'),
    path('deposit/record/<int:qt_id>/', views.record_deposit, name='record_deposit'),
    path('deposit/verify/<int:qt_id>/', views.verify_deposit, name='verify_deposit'),
    path('deposit/print/<int:qt_id>/', views.deposit_print, name='deposit_print'),

    # 🌟 [NEW] URL สำหรับหน้าเซ็นสัญญามัดจำ 🌟
    path('deposit/sign/<str:token>/', views.customer_sign_deposit, name='customer_sign_deposit'),

    path('invoice/', views.invoice_list, name='invoice_list'),
    path('invoice/print/<int:inv_id>/', views.invoice_print, name='invoice_print'),
    path('invoice/record-payment/<int:inv_id>/', views.record_invoice_payment, name='record_invoice_payment'),
    path('invoice/delete-payment/<int:pay_id>/', views.delete_invoice_payment, name='delete_invoice_payment'),
    path('confirm-payment/<str:doc_type>/<int:doc_id>/', views.confirm_payment, name='confirm_payment'),

    path('api/customer-search/', views.api_search_customer, name='api_search_customer'),
    path('api/customer-create/', views.api_create_customer, name='api_create_customer'),
    path('export/excel/', views.export_sales_excel, name='export_sales_excel'),
    path('api/dashboard-data/', views.api_dashboard_data, name='api_dashboard_data'),
    path('timeline/', views.sales_timeline, name='sales_timeline'),

    path('crm/', views.crm_board, name='crm_board'),
    path('crm/create/', views.crm_lead_create, name='crm_lead_create'),
    path('crm/update/<int:lead_id>/', views.crm_lead_update, name='crm_lead_update'),

    path('crm/appointments/', views.appointment_board, name='appointment_board_global'),
    path('crm/appointments/create-modal/', views.appointment_create_modal, name='appointment_create_modal'),
    path('crm/appointments/update/<int:apt_id>/', views.appointment_update, name='appointment_update'),
    path('quotation/<int:qt_id>/print-deposit/', views.print_deposit_contract, name='print_deposit_contract'),
    path('commissions/', views.commission_board, name='commission_board'),
    path('commissions/history/', views.commission_history_list, name='commission_history_list'),
    path('commissions/my-history/', views.commission_history_personal, name='commission_history_personal'),
    path('commissions/claim/<str:claim_type>/', views.commission_create_claim, name='commission_create_claim'),
    path('commissions/pay/<int:claim_id>/', views.knockdown_commission_pay, name='knockdown_commission_pay'),
    path('commissions/allocate/<int:claim_id>/', views.commission_allocate, name='commission_allocate'),
    path('commissions/print/<int:claim_id>/', views.print_commission_claim, name='print_commission_claim'),
    path('commissions/allocate/pay/<int:alloc_id>/', views.supervisor_pay_allocation, name='supervisor_pay_allocation'),
    path('commissions/allocate/delete/<int:alloc_id>/', views.supervisor_delete_allocation, name='supervisor_delete_allocation'),
    path('master-job-report/', views.master_job_report, name='master_job_report'),
    path('expense-cart/', views.expense_cart_view, name='expense_cart_view'),
    path('expense-cart/submit/', views.submit_expense_cart, name='submit_expense_cart'),
    # ==========================================
    # 🌟 [NEW] ระบบแจ้งซ่อมและบริการ (After-Sales) 🌟
    # ==========================================
    path('service-tickets/', views.service_ticket_list, name='service_ticket_list'),
    path('service-tickets/create/', views.service_ticket_create, name='service_ticket_create'),
    path('service-tickets/<int:ticket_id>/update/', views.service_ticket_update, name='service_ticket_update'),
]