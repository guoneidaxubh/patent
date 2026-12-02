"""自定义模板过滤器。"""
from django import template

register = template.Library()


@register.filter
def display_name(user):
    """安全地显示用户名：None 返回空字符串，否则 first_name 优先、回退 username。"""
    if user is None:
        return ''
    return user.first_name or user.username or ''


@register.filter
def status_badge(status):
    """按专利状态返回对应的徽章颜色类（已授权为绿色，与其它状态区分）。"""
    s = (status or '').strip()
    if not s:
        return 'bg-light text-dark'
    if '授权' in s:
        return 'bg-success'
    if any(k in s for k in ('驳回', '失效', '放弃', '撤回', '终止')):
        return 'bg-secondary'
    if '审查' in s or '实审' in s:
        return 'bg-warning text-dark'
    return 'bg-primary'
