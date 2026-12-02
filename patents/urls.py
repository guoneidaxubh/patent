"""专利管理系统路由。"""
from django.urls import path

from . import views

urlpatterns = [
    # 认证
    path('login/', views.login_view, name='login'),
    path('logout/', views.logout_view, name='logout'),
    path('password/', views.password_change, name='password_change'),
    path('profile/', views.profile, name='profile'),

    # 总览
    path('', views.dashboard, name='dashboard'),

    # 专利
    path('patents/', views.patent_list, name='patent_list'),
    path('patents/authorized/', views.authorized_list, name='authorized_list'),
    path('patents/new/', views.patent_create, name='patent_create'),
    path('patents/<int:pk>/', views.patent_detail, name='patent_detail'),
    path('patents/<int:pk>/edit/', views.patent_edit, name='patent_edit'),
    path('patents/<int:pk>/delete/', views.patent_delete, name='patent_delete'),

    # 专利 Excel 导出 / 导入（仅管理员）
    path('patents/export/', views.patent_export, name='patent_export'),
    path('patents/authorized/export/', views.authorized_export, name='authorized_export'),
    path('patents/import/', views.patent_import, name='patent_import'),
    path('patents/import-template/', views.patent_import_template, name='patent_import_template'),
    path('fees/export/', views.fee_export, name='fee_export'),
    path('fees/year-due/', views.year_due_fees, name='year_due_fees'),
    path('fees/upcoming/', views.upcoming_fees, name='upcoming_fees'),

    # 时间节点
    path('patents/<int:pk>/nodes/add/', views.node_add, name='node_add'),
    path('nodes/<int:pk>/edit/', views.node_edit, name='node_edit'),

    # 年费
    path('fees/', views.fee_list, name='fee_list'),
    path('patents/<int:pk>/fees/add/', views.fee_add, name='fee_add'),
    path('fees/<int:pk>/paid/', views.fee_mark_paid, name='fee_mark_paid'),
    path('fees/<int:pk>/edit/', views.fee_edit, name='fee_edit'),
    path('fees/<int:pk>/delete/', views.fee_delete, name='fee_delete'),

    # 提醒（成员对进行中的节点 / 未缴年费发起，通知管理员）
    path('nodes/<int:pk>/remind/', views.node_remind, name='node_remind'),
    path('fees/<int:pk>/remind/', views.fee_remind, name='fee_remind'),
    path('reminders/<int:pk>/done/', views.reminder_done, name='reminder_done'),
    path('notifications/read/', views.notifications_read, name='notifications_read'),
    path('notifications/<int:pk>/read/', views.notification_read, name='notification_read'),

    # 用户管理（仅管理员）
    path('users/', views.user_list, name='user_list'),
    path('users/new/', views.user_create, name='user_create'),
    path('users/<int:pk>/reset-password/', views.user_reset_password, name='user_reset_password'),
    path('users/<int:pk>/delete/', views.user_delete, name='user_delete'),

    # 操作记录 / 撤回上一步
    path('operations/', views.operation_list, name='operation_list'),
    path('operations/<int:pk>/undo/', views.operation_undo, name='operation_undo'),
]
