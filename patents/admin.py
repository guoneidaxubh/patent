"""Django 自带后台注册。"""
from django.contrib import admin
from .models import Profile, Patent, PatentNode, AnnualFee, Reminder, Notification


class PatentNodeInline(admin.TabularInline):
    model = PatentNode
    extra = 0


class AnnualFeeInline(admin.TabularInline):
    model = AnnualFee
    extra = 0


@admin.register(Patent)
class PatentAdmin(admin.ModelAdmin):
    list_display = ('title', 'patent_type', 'status', 'owner', 'application_number', 'updated_at')
    list_filter = ('patent_type', 'status')
    search_fields = ('title', 'application_number', 'patent_number')
    inlines = [PatentNodeInline, AnnualFeeInline]


@admin.register(PatentNode)
class PatentNodeAdmin(admin.ModelAdmin):
    list_display = ('patent', 'name', 'date', 'status', 'order')
    list_filter = ('status',)


@admin.register(AnnualFee)
class AnnualFeeAdmin(admin.ModelAdmin):
    list_display = ('patent', 'year', 'amount', 'due_date', 'paid', 'paid_date')
    list_filter = ('paid',)


@admin.register(Reminder)
class ReminderAdmin(admin.ModelAdmin):
    list_display = ('patent', 'reminder_type', 'sender', 'status', 'created_at')
    list_filter = ('reminder_type', 'status')


@admin.register(Notification)
class NotificationAdmin(admin.ModelAdmin):
    list_display = ('recipient', 'title', 'is_read', 'created_at')
    list_filter = ('is_read',)


@admin.register(Profile)
class ProfileAdmin(admin.ModelAdmin):
    list_display = ('user', 'phone', 'department')
