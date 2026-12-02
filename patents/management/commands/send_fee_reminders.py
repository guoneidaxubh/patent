"""年费续缴提醒命令。

用法（可配合系统 crontab 每天运行）：
    python manage.py send_fee_reminders

逻辑：
    1. 临期提醒：未缴费、距截止日期 FEE_REMIND_DAYS 天以内（还没到期），
       给负责人 + 所有管理员发邮件，并标记 due_reminder_sent 防止重复。
    2. 逾期提醒：未缴费、已过截止日期，给管理员发邮件提醒更新年费状态，
       并标记 overdue_reminder_sent 防止重复。
"""
from datetime import date, timedelta

from django.conf import settings
from django.core.management.base import BaseCommand

from patents.mail import send_fee_due_reminder_email, send_fee_overdue_reminder_email
from patents.models import AnnualFee


class Command(BaseCommand):
    help = '给年费临期（负责人+管理员）与已逾期（管理员）发送续缴提醒邮件'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run', action='store_true',
            help='只打印将要提醒的清单，不真正发邮件',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        today = date.today()
        days = getattr(settings, 'FEE_REMIND_DAYS', 30)
        deadline = today + timedelta(days=days)

        # 1) 临期：今天 < 截止日期 <= 今天 + FEE_REMIND_DAYS 天
        due_fees = AnnualFee.objects.filter(
            paid=False, due_reminder_sent=False,
            due_date__gt=today, due_date__lte=deadline,
        ).select_related('patent', 'patent__owner')

        # 2) 已逾期：截止日期 < 今天
        overdue_fees = AnnualFee.objects.filter(
            paid=False, overdue_reminder_sent=False,
            due_date__lt=today,
        ).select_related('patent', 'patent__owner')

        if not due_fees and not overdue_fees:
            self.stdout.write('当前没有需要提醒的年费。')
            return

        if due_fees:
            self.stdout.write(f'临期提醒 {due_fees.count()} 条（截止 {deadline}）：')
            for fee in due_fees:
                owner = fee.patent.owner
                self.stdout.write(
                    f'  - {fee.patent.title} 第{fee.year}年 截止 {fee.due_date}'
                    f'（{ (fee.due_date - today).days } 天后到期）'
                )
                if not dry_run:
                    send_fee_due_reminder_email(fee)
                    fee.due_reminder_sent = True
                    fee.save(update_fields=['due_reminder_sent'])

        if overdue_fees:
            self.stdout.write(f'逾期提醒 {overdue_fees.count()} 条：')
            for fee in overdue_fees:
                self.stdout.write(
                    f'  - {fee.patent.title} 第{fee.year}年 截止 {fee.due_date}'
                    f'（已逾期 { (today - fee.due_date).days } 天）'
                )
                if not dry_run:
                    send_fee_overdue_reminder_email(fee)
                    fee.overdue_reminder_sent = True
                    fee.save(update_fields=['overdue_reminder_sent'])

        self.stdout.write(self.style.SUCCESS('提醒发送完成。'))
