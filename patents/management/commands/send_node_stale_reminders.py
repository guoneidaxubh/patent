"""时间节点停滞提醒命令。

用法（可配合系统 crontab 每天运行）：
    python manage.py send_node_stale_reminders

逻辑：
    对「尚未完成」且超过 NODE_STALE_DAYS 天没有更新的时间节点，
    给所有管理员发邮件提醒，并标记 stale_reminder_sent 防止重复。
    节点一旦被编辑（更新时间刷新），提醒标记会被重置，下次停滞时再次提醒。
"""
from datetime import timedelta

from django.conf import settings
from django.core.management.base import BaseCommand
from django.utils import timezone

from patents.mail import send_node_stale_reminder_email
from patents.models import PatentNode


class Command(BaseCommand):
    help = '给超过 NODE_STALE_DAYS 天未更新且尚未完成的节点发送邮件提醒管理员'

    def add_arguments(self, parser):
        parser.add_argument(
            '--dry-run', action='store_true',
            help='只打印将要提醒的清单，不真正发邮件',
        )

    def handle(self, *args, **options):
        dry_run = options['dry_run']
        days = getattr(settings, 'NODE_STALE_DAYS', 30)
        cutoff = timezone.now() - timedelta(days=days)

        nodes = (
            PatentNode.objects.filter(
                stale_reminder_sent=False,
                updated_at__lt=cutoff,
            )
            .exclude(status='done')
            .select_related('patent', 'patent__owner')
            .order_by('updated_at')
        )

        if not nodes.exists():
            self.stdout.write('当前没有需要提醒的停滞节点。')
            return

        self.stdout.write(f'停滞节点提醒 {nodes.count()} 条（超过 {days} 天未更新）：')
        for node in nodes:
            self.stdout.write(
                f'  - {node.patent.title} - {node.name}'
                f'（最后更新 {node.updated_at:%Y-%m-%d}）'
            )
            if not dry_run:
                send_node_stale_reminder_email(node)
                node.stale_reminder_sent = True
                node.save(update_fields=['stale_reminder_sent'])

        self.stdout.write(self.style.SUCCESS('提醒发送完成。'))
