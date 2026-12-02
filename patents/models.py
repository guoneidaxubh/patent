"""数据模型：用户资料、专利、时间节点、年费、提醒。"""
from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver


class Profile(models.Model):
    """用户扩展资料（挂在 Django 自带 User 上）。"""
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='profile', verbose_name='用户')
    phone = models.CharField('电话', max_length=20, blank=True)
    department = models.CharField('部门/课题组', max_length=100, blank=True)

    def __str__(self):
        return self.user.username


@receiver(post_save, sender=User)
def ensure_profile(sender, instance, created, **kwargs):
    """用户创建时自动补一个 Profile。"""
    Profile.objects.get_or_create(user=instance)


class Patent(models.Model):
    """专利基本信息。"""

    title = models.CharField('专利名称', max_length=200)
    patent_type = models.CharField('专利类型', max_length=50, help_text='可自由填写，例如：发明专利')
    application_number = models.CharField('申请号', max_length=100, blank=True)
    patent_number = models.CharField('专利号/授权号', max_length=100, blank=True)
    applicant = models.CharField('申请人', max_length=200, blank=True)
    inventor = models.CharField('发明人', max_length=200, blank=True)
    agency = models.CharField('代理机构', max_length=200, blank=True)
    status = models.CharField('当前状态', max_length=50, help_text='可自由填写，例如：审查中 / 已授权')
    owner = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name='patents', verbose_name='负责人'
    )
    note = models.TextField('备注', blank=True)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)
    updated_at = models.DateTimeField('更新时间', auto_now=True)

    class Meta:
        verbose_name = '专利'
        verbose_name_plural = '专利'
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class PatentNode(models.Model):
    """专利的时间节点（持续的时间线）。"""
    NODE_STATUS = [
        ('pending', '未开始'),
        ('in_progress', '进行中'),
        ('done', '已完成'),
    ]

    patent = models.ForeignKey(
        Patent, on_delete=models.CASCADE, related_name='nodes', verbose_name='所属专利'
    )
    name = models.CharField('节点名称', max_length=100, help_text='例如：申请、受理、初审、公开、实审、授权、年费')
    date = models.DateField('节点日期', null=True, blank=True)
    status = models.CharField('节点状态', max_length=20, choices=NODE_STATUS, default='pending')
    note = models.TextField('备注', blank=True)
    order = models.PositiveIntegerField('排序', default=0, help_text='数字越小越靠前')
    updated_at = models.DateTimeField('更新时间', auto_now=True)
    stale_reminder_sent = models.BooleanField('停滞提醒已发', default=False)

    class Meta:
        verbose_name = '时间节点'
        verbose_name_plural = '时间节点'
        ordering = ['order', 'date', 'id']

    def __str__(self):
        return f'{self.patent.title} - {self.name}'


class AnnualFee(models.Model):
    """专利年费（用于续缴提醒与状态更新）。"""
    patent = models.ForeignKey(
        Patent, on_delete=models.CASCADE, related_name='annual_fees', verbose_name='所属专利'
    )
    year = models.PositiveIntegerField('第几年', help_text='例如 1 表示第 1 年年费')
    amount = models.DecimalField('金额（元）', max_digits=10, decimal_places=2, default=0)
    due_date = models.DateField('缴费截止日期')
    paid = models.BooleanField('是否已缴', default=False)
    paid_date = models.DateField('缴费日期', null=True, blank=True)
    payer = models.CharField('缴费人', max_length=50, blank=True)
    due_reminder_sent = models.BooleanField('临期提醒已发', default=False)
    overdue_reminder_sent = models.BooleanField('逾期提醒已发', default=False)
    created_at = models.DateTimeField('创建时间', auto_now_add=True)

    class Meta:
        verbose_name = '年费'
        verbose_name_plural = '年费'
        ordering = ['year']

    def __str__(self):
        return f'{self.patent.title} 第{self.year}年年费'

    @property
    def is_overdue(self):
        from datetime import date
        return (not self.paid) and self.due_date < date.today()


class Reminder(models.Model):
    """提醒：成员针对「进行中的节点」或「未缴年费」发起，邮件通知管理员。"""
    TYPE_CHOICES = [
        ('node', '节点提醒'),
        ('fee', '提醒缴费'),
    ]

    patent = models.ForeignKey(
        Patent, on_delete=models.CASCADE, related_name='reminders', verbose_name='相关专利'
    )
    reminder_type = models.CharField('提醒类型', max_length=10, choices=TYPE_CHOICES, default='node')
    node = models.ForeignKey(
        PatentNode, on_delete=models.CASCADE, null=True, blank=True,
        related_name='reminders', verbose_name='相关节点'
    )
    fee = models.ForeignKey(
        AnnualFee, on_delete=models.CASCADE, null=True, blank=True,
        related_name='reminders', verbose_name='相关年费'
    )
    sender = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name='sent_reminders', verbose_name='发起人'
    )
    message = models.TextField('提醒内容', blank=True)
    status = models.CharField('状态', max_length=10, choices=[('pending', '待处理'), ('done', '已处理')], default='pending')
    reply = models.TextField('处理回复', blank=True)
    replied_at = models.DateTimeField('处理时间', null=True, blank=True)
    created_at = models.DateTimeField('发起时间', auto_now_add=True)

    class Meta:
        verbose_name = '提醒'
        verbose_name_plural = '提醒'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.get_reminder_type_display()} - {self.patent.title}'


class Notification(models.Model):
    """站内消息：管理员收到的提醒、成员收到的处理回复。"""
    recipient = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='notifications', verbose_name='接收人'
    )
    title = models.CharField('标题', max_length=200)
    message = models.TextField('内容', blank=True)
    reminder = models.ForeignKey(
        Reminder, on_delete=models.CASCADE, null=True, blank=True,
        related_name='notifications', verbose_name='关联提醒'
    )
    link = models.CharField('跳转链接', max_length=255, blank=True)
    is_read = models.BooleanField('已读', default=False)
    created_at = models.DateTimeField('时间', auto_now_add=True)

    class Meta:
        verbose_name = '站内消息'
        verbose_name_plural = '站内消息'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.recipient.username} - {self.title}'


class Operation(models.Model):
    """管理员操作记录，用于「撤回上一步操作」。"""
    ACTION_CHOICES = [
        ('mark_fee_paid', '标记年费已缴'),
        ('create_patent', '新增专利'),
        ('delete_patent', '删除专利'),
        ('create_fee', '新增年费'),
        ('delete_fee', '删除年费'),
        ('delete_user', '删除账号'),
        ('import_patents', 'Excel 导入专利'),
    ]

    operator = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, related_name='operations', verbose_name='操作人'
    )
    action = models.CharField('操作类型', max_length=30, choices=ACTION_CHOICES)
    description = models.CharField('操作说明', max_length=300)
    undo_data = models.JSONField('撤回数据', default=dict, blank=True)
    created_at = models.DateTimeField('操作时间', auto_now_add=True)

    class Meta:
        verbose_name = '操作记录'
        verbose_name_plural = '操作记录'
        ordering = ['-created_at']

    def __str__(self):
        return f'{self.operator} - {self.get_action_display()}'
