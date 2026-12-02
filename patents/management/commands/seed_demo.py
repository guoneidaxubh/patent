"""生成演示数据：管理员账号、示例成员与若干专利。

用法：
    python manage.py seed_demo

默认创建：
    管理员  admin / admin123456
    成员    zhangsan / zs12345678
"""
from datetime import date, timedelta

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand

from patents.models import Patent, PatentNode, AnnualFee


class Command(BaseCommand):
    help = '生成演示数据（管理员、成员、示例专利、时间节点与年费）'

    def handle(self, *args, **options):
        today = date.today()

        admin, _ = User.objects.get_or_create(
            username='admin',
            defaults={'email': 'admin@example.com', 'first_name': '管理员'},
        )
        admin.is_superuser = True
        admin.is_staff = True
        admin.email = admin.email or 'admin@example.com'
        admin.set_password('admin123456')
        admin.save()

        member, _ = User.objects.get_or_create(
            username='zhangsan',
            defaults={'email': 'zhangsan@example.com', 'first_name': '张三'},
        )
        member.email = member.email or 'zhangsan@example.com'
        member.set_password('zs12345678')
        member.save()
        member.profile.phone = '13800000000'
        member.profile.department = '网络系统安全研究中心'
        member.profile.save()

        if Patent.objects.exists():
            self.stdout.write('已存在专利数据，跳过示例专利生成。')
        else:
            patent = Patent.objects.create(
                title='一种基于网络流量分析的入侵检测方法',
                patent_type='发明专利',
                application_number='CN202310123456.7',
                applicant='网络系统安全研究中心',
                inventor='张三',
                agency='XX专利代理事务所',
                status='审查中',
                owner=member,
            )
            for order, (name, dt, status) in enumerate([
                ('提交申请', today - timedelta(days=300), 'done'),
                ('受理通知', today - timedelta(days=270), 'done'),
                ('初审合格', today - timedelta(days=200), 'done'),
                ('公开', today - timedelta(days=120), 'done'),
                ('实质审查', today - timedelta(days=30), 'in_progress'),
                ('授权', None, 'pending'),
            ], start=1):
                PatentNode.objects.create(
                    patent=patent, name=name, date=dt, status=status, order=order,
                )
            for year, days_off in [(1, -180), (2, 15), (3, 425)]:
                AnnualFee.objects.create(
                    patent=patent, year=year, amount=90 * year,
                    due_date=today + timedelta(days=days_off),
                    paid=(year == 1),
                    paid_date=(today - timedelta(days=180)) if year == 1 else None,
                )
            self.stdout.write(self.style.SUCCESS('已生成 1 条示例专利。'))

        self.stdout.write(self.style.SUCCESS(
            '演示数据就绪：管理员 admin/admin123456，成员 zhangsan/zs12345678'
        ))
