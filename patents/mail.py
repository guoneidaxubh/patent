"""邮件发送辅助函数。"""
from datetime import date

from django.conf import settings
from django.contrib.auth.models import User
from django.core.mail import send_mail


def get_admin_emails():
    """所有管理员（超级用户）的邮箱列表。"""
    return list(
        User.objects.filter(is_superuser=True)
        .exclude(email='')
        .values_list('email', flat=True)
    )


def _send(subject, body, recipients):
    if not recipients:
        return 0
    sent = 0
    # 逐个收件人发送，避免某个无效邮箱导致整封邮件失败
    for rcpt in recipients:
        try:
            send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [rcpt], fail_silently=False)
            sent += 1
        except Exception:
            # 单个收件人发送失败不阻断其他收件人（站内消息仍然送达）
            continue
    return sent


def send_node_reminder_email(node, sender, message=''):
    """成员对「进行中的节点」发起提醒时，给管理员发邮件。"""
    patent = node.patent
    subject = f'[专利管理系统] 节点提醒：{patent.title} - {node.name}'
    body = (
        f'您好，管理员：\n\n'
        f'{sender.username} 对以下专利的进行中节点发起了提醒：\n\n'
        f'专利名称：{patent.title}\n'
        f'节点名称：{node.name}\n'
        f'节点状态：{node.get_status_display()}\n'
        f'节点日期：{node.date or "（未填写）"}\n'
        f'负责人：{patent.owner.username if patent.owner else "（未指定）"}\n\n'
        f'补充说明：{message or "（无）"}\n\n请及时处理。'
    )
    return _send(subject, body, get_admin_emails())


def send_fee_pay_reminder_email(fee, sender, message=''):
    """成员对「未缴年费」发起提醒时，给管理员发邮件。"""
    patent = fee.patent
    subject = f'[专利管理系统] 年费缴费提醒：{patent.title} 第{fee.year}年'
    body = (
        f'您好，管理员：\n\n'
        f'{sender.username} 提醒您，以下专利年费尚未缴纳：\n\n'
        f'专利名称：{patent.title}\n'
        f'年费年度：第{fee.year}年\n'
        f'金额：{fee.amount} 元\n'
        f'缴费截止日期：{fee.due_date}\n'
        f'负责人：{patent.owner.username if patent.owner else "（未指定）"}\n\n'
        f'补充说明：{message or "（无）"}\n\n请及时缴费。'
    )
    return _send(subject, body, get_admin_emails())


def send_reply_email(reminder, reply):
    """管理员标记「处理完成」后，给发起提醒的成员回邮件。"""
    sender = reminder.sender
    if not sender or not sender.email:
        return 0
    patent = reminder.patent
    subject = f'[专利管理系统] 提醒已处理：{patent.title}'
    body = (
        f'您好，{sender.first_name or sender.username}：\n\n'
        f'管理员已处理您发起的「{reminder.get_reminder_type_display()}」提醒：\n\n'
        f'专利名称：{patent.title}\n'
        f'您发起的提醒：{reminder.message or "（无）"}\n'
        f'处理结果：{reply or "（无）"}\n\n感谢您的跟进。'
    )
    return _send(subject, body, [sender.email])


def send_fee_due_reminder_email(fee):
    """年费距截止日期 1 个月内的临期提醒：发给负责人 + 管理员。"""
    patent = fee.patent
    owner = patent.owner
    days_left = (fee.due_date - date.today()).days
    recipients = set(get_admin_emails())
    if owner and owner.email:
        recipients.add(owner.email)
    if not recipients:
        return 0
    subject = f'[专利管理系统] 年费临期提醒：{patent.title} 第{fee.year}年（{days_left} 天后到期）'
    body = (
        f'您好：\n\n'
        f'以下专利年费将在 {days_left} 天后到期，请提前安排缴费：\n\n'
        f'专利名称：{patent.title}\n'
        f'年费年度：第{fee.year}年\n'
        f'金额：{fee.amount} 元\n'
        f'缴费截止日期：{fee.due_date}\n'
        f'负责人：{owner.username if owner else "（未指定）"}\n\n'
        f'缴费后请管理员在系统中更新年费状态。'
    )
    return _send(subject, body, list(recipients))


def send_node_stale_reminder_email(node):
    """时间节点超过 NODE_STALE_DAYS 天未更新：提醒管理员跟进。"""
    patent = node.patent
    days = getattr(settings, 'NODE_STALE_DAYS', 30)
    subject = f'[专利管理系统] 节点停滞提醒：{patent.title} - {node.name}'
    body = (
        f'您好，管理员：\n\n'
        f'以下时间节点已超过 {days} 天没有更新，请及时跟进：\n\n'
        f'专利名称：{patent.title}\n'
        f'节点名称：{node.name}\n'
        f'节点状态：{node.get_status_display()}\n'
        f'节点日期：{node.date or "（未填写）"}\n'
        f'负责人：{patent.owner.username if patent.owner else "（未指定）"}\n'
        f'最后更新时间：{node.updated_at:%Y-%m-%d %H:%M}\n\n'
        f'请登录系统更新该节点或确认其状态。'
    )
    return _send(subject, body, get_admin_emails())


def send_fee_overdue_reminder_email(fee):
    """年费已逾期：提醒管理员核实缴费并更新年费状态。"""
    patent = fee.patent
    overdue_days = (date.today() - fee.due_date).days
    subject = f'[专利管理系统] 年费已逾期：{patent.title} 第{fee.year}年（已逾期 {overdue_days} 天）'
    body = (
        f'您好，管理员：\n\n'
        f'以下专利年费已超过缴费截止日期，请核实缴费情况并更新年费状态：\n\n'
        f'专利名称：{patent.title}\n'
        f'年费年度：第{fee.year}年\n'
        f'金额：{fee.amount} 元\n'
        f'缴费截止日期：{fee.due_date}\n'
        f'负责人：{patent.owner.username if patent.owner else "（未指定）"}\n\n'
        f'如已缴费，请在系统中标记为已缴。'
    )
    return _send(subject, body, get_admin_emails())
