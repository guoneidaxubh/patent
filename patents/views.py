"""视图：登录、总览、专利、时间节点、年费、用户管理、提醒、改密。"""
import functools
from datetime import date, timedelta
from urllib.parse import quote, urlencode

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout, update_session_auth_hash
from django.contrib.auth.decorators import login_required
from django.contrib.auth.models import User
from django.core.paginator import Paginator
from django.db.models import Max, Q
from django.db.models.functions import Coalesce, TruncDate
from django.http import HttpResponse, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone

from .forms import (
    AnnualFeeForm, NodeForm, PasswordChangeForm, PatentForm, ProfileForm,
    ResetPasswordForm, UserCreateForm,
)
from .excel import (
    build_fee_workbook, build_patent_workbook, parse_patent_workbook, workbook_bytes,
)
from .mail import send_fee_pay_reminder_email, send_node_reminder_email, send_reply_email
from .models import AnnualFee, Notification, Operation, Patent, PatentNode, Reminder


def notify_admins(title, message, link='', reminder=None):
    """给所有管理员（超级用户）各创建一条站内消息。"""
    for admin in User.objects.filter(is_superuser=True):
        Notification.objects.create(
            recipient=admin, title=title, message=message, link=link, reminder=reminder,
        )


def admin_required(view_func):
    """仅管理员（超级用户）可访问的视图装饰器。"""
    @functools.wraps(view_func)
    def wrapper(request, *args, **kwargs):
        if request.user.is_authenticated and request.user.is_superuser:
            return view_func(request, *args, **kwargs)
        messages.error(request, '无权限：该操作仅管理员可用')
        return redirect('dashboard')
    return wrapper


# ============ 认证 ============
def login_view(request):
    if request.user.is_authenticated:
        return redirect('dashboard')
    if request.method == 'POST':
        username = request.POST.get('username', '').strip()
        password = request.POST.get('password', '')
        user = authenticate(request, username=username, password=password)
        if user is not None:
            login(request, user)
            return redirect('dashboard')
        messages.error(request, '用户名或密码错误')
    return render(request, 'patents/login.html')


def logout_view(request):
    logout(request)
    return redirect('login')


# ============ 修改密码 ============
@login_required
def password_change(request):
    if request.method == 'POST':
        form = PasswordChangeForm(request.POST)
        if form.is_valid() and request.user.check_password(form.cleaned_data['old_password']):
            request.user.set_password(form.cleaned_data['new_password1'])
            request.user.save()
            update_session_auth_hash(request, request.user)  # 改密后保持登录
            messages.success(request, '密码已修改')
            return redirect('dashboard')
        if form.is_valid():
            messages.error(request, '当前密码不正确')
    else:
        form = PasswordChangeForm()
    return render(request, 'patents/password_change.html', {'form': form})


# ============ 个人信息 ============
@login_required
def profile(request):
    user = request.user
    if request.method == 'POST':
        form = ProfileForm(request.POST)
        if form.is_valid():
            user.first_name = form.cleaned_data['first_name']
            user.email = form.cleaned_data['email']
            user.save()
            p = user.profile
            p.phone = form.cleaned_data['phone']
            p.department = form.cleaned_data['department']
            p.save()
            messages.success(request, '个人信息已更新')
            return redirect('profile')
    else:
        form = ProfileForm(initial={
            'first_name': user.first_name,
            'email': user.email,
            'phone': user.profile.phone,
            'department': user.profile.department,
        })
    return render(request, 'patents/profile.html', {'form': form})


# ============ 总览 ============
@login_required
def dashboard(request):
    today = date.today()
    remind_days = settings.FEE_REMIND_DAYS
    upcoming_until = today + timedelta(days=remind_days)

    if request.user.is_superuser:
        # 管理员：看全局
        fees = AnnualFee.objects.filter(paid=False).select_related('patent', 'patent__owner')
        ctx = {
            'is_admin': True,
            'patent_count': Patent.objects.count(),
            'member_count': User.objects.count(),
            'year_due_count': fees.filter(due_date__year=today.year).count(),
            'upcoming_count': fees.filter(due_date__gte=today, due_date__lte=upcoming_until).count(),
            'upcoming_fees': fees.filter(due_date__lte=upcoming_until).order_by('due_date')[:10],
            'recent_patents': Patent.objects.order_by('-created_at')[:5],
        }
    else:
        # 成员：只看个人
        own = Q(patent__owner=request.user)
        fees = AnnualFee.objects.filter(paid=False).filter(own).select_related('patent', 'patent__owner')
        ctx = {
            'is_admin': False,
            'patent_count': Patent.objects.filter(owner=request.user).count(),
            'year_due_count': fees.filter(due_date__year=today.year).count(),
            'upcoming_count': fees.filter(due_date__gte=today, due_date__lte=upcoming_until).count(),
            'upcoming_fees': fees.filter(due_date__lte=upcoming_until).order_by('due_date')[:10],
        }
    ctx['remind_days'] = remind_days
    notifications = request.user.notifications.select_related('reminder__patent').all()
    ctx['notifications'] = Paginator(notifications, 8).get_page(request.GET.get('page'))
    ctx['unread_count'] = request.user.notifications.filter(is_read=False).count()
    return render(request, 'patents/dashboard.html', ctx)


# ============ 专利 ============
def _visible_patents(request):
    """当前用户可见的专利查询集（含负责人搜索与排序），列表与详情上下翻页共用。"""
    q = request.GET.get('q', '').strip()
    patents = Patent.objects.select_related('owner').annotate(
        last_node_date=Max('nodes__date')
    ).annotate(
        sort_date=Coalesce('last_node_date', TruncDate('updated_at'))
    )
    if not request.user.is_superuser:
        # 成员只能看到负责人是自己的专利
        patents = patents.filter(owner=request.user)
    if q:
        patents = patents.filter(
            Q(title__icontains=q) | Q(application_number__icontains=q)
            | Q(owner__first_name__icontains=q) | Q(owner__username__icontains=q)
        )
    # 排序：负责人/当前状态按相同名字聚集，更新时间可升降序；默认按主键
    sortable = {
        'owner': ('owner__first_name', 'owner__username'),
        'status': ('status',),
        'updated_at': ('sort_date', 'updated_at'),
    }
    sort = request.GET.get('sort', '')
    field = sort.lstrip('-')
    if field in sortable:
        prefix = '-' if sort.startswith('-') else ''
        patents = patents.order_by(*[prefix + k for k in sortable[field]])
    else:
        patents = patents.order_by('pk')
    return patents


@login_required
def patent_list(request):
    q = request.GET.get('q', '').strip()
    sort = request.GET.get('sort', '')
    patents = _visible_patents(request)

    paginator = Paginator(patents, 15)
    page_obj = paginator.get_page(request.GET.get('page'))

    def _sort_url(field):
        # 点击表头：未排序→升序，升序→降序，降序→升序
        target = field if sort == '-' + field else ('-' + field if sort == field else field)
        params = {'sort': target}
        if q:
            params['q'] = q
        return '?' + urlencode(params)

    params = {}
    if q:
        params['q'] = q
    if sort:
        params['sort'] = sort
    qs = '&' + urlencode(params) if params else ''
    detail_qs = '?' + urlencode(params) if params else ''

    return render(request, 'patents/patent_list.html', {
        'patents': page_obj, 'q': q, 'qs': qs, 'detail_qs': detail_qs, 'sort': sort,
        'sort_owner': _sort_url('owner'),
        'sort_status': _sort_url('status'),
        'sort_updated': _sort_url('updated_at'),
    })


@login_required
def authorized_list(request):
    """授权专利列表：当前状态含「授权」字样的专利。"""
    patents = Patent.objects.select_related('owner').filter(status__icontains='授权')
    if not request.user.is_superuser:
        patents = patents.filter(owner=request.user)

    sort = request.GET.get('sort', '')
    if sort in ('owner', '-owner'):
        prefix = '-' if sort.startswith('-') else ''
        patents = patents.order_by(prefix + 'owner__first_name', prefix + 'owner__username')
    else:
        patents = patents.order_by('-updated_at')

    page_obj = Paginator(patents, 20).get_page(request.GET.get('page'))

    target = 'owner' if sort == '-owner' else ('-owner' if sort == 'owner' else 'owner')
    owner_sort_url = '?' + urlencode({'sort': target})
    sort_qs = '&sort=' + sort if sort else ''

    return render(request, 'patents/authorized_list.html', {
        'patents': page_obj,
        'sort': sort,
        'owner_sort_url': owner_sort_url,
        'sort_qs': sort_qs,
    })


@login_required
def patent_detail(request, pk):
    patent = get_object_or_404(Patent.objects.select_related('owner'), pk=pk)
    if not request.user.is_superuser and patent.owner != request.user:
        messages.error(request, '无权限查看该专利')
        return redirect('patent_list')

    # 上一个 / 下一个专利：沿用列表的搜索与排序上下文
    ids = list(_visible_patents(request).values_list('pk', flat=True))
    try:
        idx = ids.index(patent.pk)
    except ValueError:
        idx = -1
    prev_patent = Patent.objects.get(pk=ids[idx - 1]) if idx > 0 else None
    next_patent = Patent.objects.get(pk=ids[idx + 1]) if 0 <= idx < len(ids) - 1 else None

    params = {}
    q = request.GET.get('q', '').strip()
    sort = request.GET.get('sort', '')
    if q:
        params['q'] = q
    if sort:
        params['sort'] = sort
    nav_qs = '?' + urlencode(params) if params else ''

    reminders = patent.reminders.select_related('sender', 'node', 'fee').all()
    reminders_page = Paginator(reminders, 6).get_page(request.GET.get('page'))
    ctx = {
        'patent': patent,
        'nodes': patent.nodes.all(),
        'fees': patent.annual_fees.all(),
        'reminders': reminders_page,
        'is_admin': request.user.is_superuser,
        'prev_patent': prev_patent,
        'next_patent': next_patent,
        'nav_qs': nav_qs,
    }
    return render(request, 'patents/patent_detail.html', ctx)


@admin_required
@login_required
def patent_create(request):
    if request.method == 'POST':
        form = PatentForm(request.POST)
        if form.is_valid():
            # 查重：申请号或专利名称已存在则阻止重复录入
            title = (form.cleaned_data.get('title') or '').strip()
            app_num = (form.cleaned_data.get('application_number') or '').strip()
            duplicate = None
            if app_num:
                duplicate = Patent.objects.filter(application_number__iexact=app_num).first()
            if duplicate is None and title:
                duplicate = Patent.objects.filter(title__iexact=title).first()
            if duplicate is not None:
                form.add_error(
                    None,
                    f'查重未通过：已存在专利「{duplicate.title}」'
                    f'（申请号：{duplicate.application_number or "未填写"}），请勿重复录入。',
                )
            else:
                patent = form.save(commit=False)
                if not patent.owner:
                    patent.owner = request.user
                patent.save()
                Operation.objects.create(
                    operator=request.user, action='create_patent',
                    description=f'新增专利「{patent.title}」',
                    undo_data={'patent_id': patent.pk},
                )
                messages.success(request, f'专利「{patent.title}」已新增')
                return redirect('patent_detail', pk=patent.pk)
    else:
        form = PatentForm(initial={'owner': request.user})
    return render(request, 'patents/patent_form.html', {'form': form, 'is_create': True})


@admin_required
@login_required
def patent_edit(request, pk):
    patent = get_object_or_404(Patent, pk=pk)
    if request.method == 'POST':
        form = PatentForm(request.POST, instance=patent)
        if form.is_valid():
            form.save()
            messages.success(request, '已保存修改')
            return redirect('patent_detail', pk=patent.pk)
    else:
        form = PatentForm(instance=patent)
    return render(request, 'patents/patent_form.html', {'form': form, 'is_create': False, 'patent': patent})


@admin_required
@login_required
def patent_delete(request, pk):
    patent = get_object_or_404(Patent, pk=pk)
    if request.method == 'POST':
        title = patent.title
        snapshot = _snapshot_patent(patent)
        patent.delete()
        Operation.objects.create(
            operator=request.user, action='delete_patent',
            description=f'删除专利「{title}」',
            undo_data=snapshot,
        )
        messages.success(request, f'专利「{title}」已删除')
        return redirect('patent_list')
    return render(request, 'patents/patent_confirm_delete.html', {'patent': patent})


# ============ Excel 导出 / 导入（仅管理员） ============
def _excel_response(wb, filename):
    """把工作簿打包成带中文文件名的下载响应。"""
    resp = HttpResponse(
        workbook_bytes(wb),
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    resp['Content-Disposition'] = "attachment; filename*=UTF-8''" + quote(filename)
    return resp


@admin_required
@login_required
def patent_export(request):
    """导出全部专利列表。"""
    patents = Patent.objects.select_related('owner').all()
    return _excel_response(build_patent_workbook(patents), '专利列表.xlsx')


@admin_required
@login_required
def authorized_export(request):
    """导出授权专利列表。"""
    patents = Patent.objects.select_related('owner').filter(status__icontains='授权')
    return _excel_response(build_patent_workbook(patents), '授权专利.xlsx')


@admin_required
@login_required
def fee_export(request):
    """导出全部专利年费列表。"""
    fees = AnnualFee.objects.select_related('patent', 'patent__owner').all()
    return _excel_response(build_fee_workbook(fees), '专利年费.xlsx')


@admin_required
@login_required
def patent_import_template(request):
    """下载录入模板（与导出的专利列表表头一致，空数据）。"""
    return _excel_response(build_patent_workbook([]), '专利录入模板.xlsx')


@admin_required
@login_required
def patent_import(request):
    """按导出的 Excel 格式批量录入专利。"""
    if request.method != 'POST':
        return redirect('patent_create')
    upload = request.FILES.get('file')
    if not upload:
        messages.error(request, '请选择要上传的 Excel 文件')
        return redirect('patent_create')
    if not upload.name.lower().endswith(('.xlsx', '.xlsm')):
        messages.error(request, '仅支持 .xlsx 格式的 Excel 文件')
        return redirect('patent_create')

    records, errors = parse_patent_workbook(upload)
    if not records:
        for e in errors:
            messages.error(request, e)
        if not errors:
            messages.error(request, '未解析到任何可导入的数据')
        return redirect('patent_create')

    created_ids = []
    skipped_dup = 0
    for rec in records:
        title = rec['title']
        app_num = rec.get('application_number', '')
        # 查重规则与「新增专利」保持一致
        dup = None
        if app_num:
            dup = Patent.objects.filter(application_number__iexact=app_num).first()
        if dup is None:
            dup = Patent.objects.filter(title__iexact=title).first()
        if dup is not None:
            skipped_dup += 1
            continue

        owner = None
        owner_name = rec.get('owner_name', '')
        if owner_name:
            owner = (
                User.objects.filter(first_name=owner_name).first()
                or User.objects.filter(username=owner_name).first()
            )
        patent = Patent.objects.create(
            title=title,
            patent_type=rec.get('patent_type', ''),
            application_number=app_num,
            patent_number=rec.get('patent_number', ''),
            applicant=rec.get('applicant', ''),
            inventor=rec.get('inventor', ''),
            agency=rec.get('agency', ''),
            status=rec.get('status', ''),
            owner=owner,
            note=rec.get('note', ''),
        )
        created_ids.append(patent.pk)

    if created_ids:
        Operation.objects.create(
            operator=request.user, action='import_patents',
            description=f'Excel 导入专利 {len(created_ids)} 条（跳过重复 {skipped_dup} 条）',
            undo_data={'patent_ids': created_ids},
        )
    messages.success(
        request,
        f'导入完成：新增 {len(created_ids)} 条，跳过重复 {skipped_dup} 条',
    )
    for e in errors:
        messages.warning(request, e)
    return redirect('patent_list')


# ============ 时间节点（仅管理员可编辑） ============
@admin_required
@login_required
def node_add(request, pk):
    patent = get_object_or_404(Patent, pk=pk)
    if request.method == 'POST':
        form = NodeForm(request.POST)
        if form.is_valid():
            node = form.save(commit=False)
            node.patent = patent
            node.save()
            messages.success(request, f'已添加节点「{node.name}」')
            return redirect('patent_detail', pk=patent.pk)
    else:
        form = NodeForm()
    return render(request, 'patents/node_form.html', {'form': form, 'patent': patent})


@admin_required
@login_required
def node_edit(request, pk):
    node = get_object_or_404(PatentNode, pk=pk)
    if request.method == 'POST':
        form = NodeForm(request.POST, instance=node)
        if form.is_valid():
            node = form.save(commit=False)
            node.stale_reminder_sent = False  # 节点有更新则重置停滞提醒
            node.save()
            messages.success(request, '节点已更新')
            return redirect('patent_detail', pk=node.patent.pk)
    else:
        form = NodeForm(instance=node)
    return render(request, 'patents/node_form.html', {'form': form, 'patent': node.patent, 'node': node})


# ============ 年费（管理员可编辑，成员仅查看自己的） ============
@login_required
def fee_list(request):
    today = date.today()
    fees = AnnualFee.objects.select_related('patent', 'patent__owner').all()
    if not request.user.is_superuser:
        # 成员只能看到负责人为自己的专利年费
        fees = fees.filter(patent__owner=request.user)
    sort = request.GET.get('sort', '')
    if sort in ('due_date', '-due_date'):
        fees = fees.order_by(sort)

    paid_fees = Paginator(fees.filter(paid=True), 10).get_page(request.GET.get('page'))
    unpaid_upcoming_page = Paginator(
        fees.filter(paid=False, due_date__gte=today), 10
    ).get_page(request.GET.get('upcoming_page'))

    # 截止日期排序链接；分页时保留排序参数
    target = 'due_date' if sort == '-due_date' else ('-due_date' if sort == 'due_date' else 'due_date')
    due_sort_url = '?' + urlencode({'sort': target})
    sort_qs = '&sort=' + sort if sort else ''

    ctx = {
        'fees': fees,
        'unpaid_overdue': fees.filter(paid=False, due_date__lt=today),
        'unpaid_upcoming': unpaid_upcoming_page,
        'paid_fees': paid_fees,
        'is_admin': request.user.is_superuser,
        'sort': sort,
        'due_sort_url': due_sort_url,
        'sort_qs': sort_qs,
    }
    return render(request, 'patents/fee_list.html', ctx)


def _fee_filter_page(request, fees, title):
    """渲染一个按条件过滤的年费列表页（每页 10 行）。"""
    fees = fees.select_related('patent', 'patent__owner')
    if not request.user.is_superuser:
        fees = fees.filter(patent__owner=request.user)
    page_obj = Paginator(fees, 10).get_page(request.GET.get('page'))
    return render(request, 'patents/fee_filter_list.html', {
        'fees': page_obj,
        'title': title,
        'is_admin': request.user.is_superuser,
    })


@login_required
def year_due_fees(request):
    """今年待缴年费：未缴且截止日期在今年。"""
    today = date.today()
    fees = AnnualFee.objects.filter(paid=False, due_date__year=today.year).order_by('due_date')
    return _fee_filter_page(request, fees, '今年待缴年费')


@login_required
def upcoming_fees(request):
    """临期年费：未缴且距截止日期 FEE_REMIND_DAYS 天以内。"""
    today = date.today()
    days = getattr(settings, 'FEE_REMIND_DAYS', 30)
    deadline = today + timedelta(days=days)
    fees = AnnualFee.objects.filter(
        paid=False, due_date__gte=today, due_date__lte=deadline,
    ).order_by('due_date')
    return _fee_filter_page(request, fees, f'临期年费（{days} 天内）')


@admin_required
@login_required
def fee_add(request, pk):
    patent = get_object_or_404(Patent, pk=pk)
    if request.method == 'POST':
        form = AnnualFeeForm(request.POST)
        if form.is_valid():
            fee = form.save(commit=False)
            fee.patent = patent
            fee.save()
            Operation.objects.create(
                operator=request.user, action='create_fee',
                description=f'新增「{patent.title}」第{fee.year}年年费',
                undo_data={'fee_id': fee.pk},
            )
            messages.success(request, f'已添加第{fee.year}年年费')
            return redirect('patent_detail', pk=patent.pk)
    else:
        form = AnnualFeeForm()
    return render(request, 'patents/fee_form.html', {'form': form, 'patent': patent})


@admin_required
@login_required
def fee_edit(request, pk):
    """编辑年费记录（仅管理员）。"""
    fee = get_object_or_404(AnnualFee.objects.select_related('patent'), pk=pk)
    if request.method == 'POST':
        form = AnnualFeeForm(request.POST, instance=fee)
        if form.is_valid():
            fee = form.save()
            messages.success(request, f'已保存「{fee.patent.title}」第{fee.year}年年费修改')
            return redirect(request.META.get('HTTP_REFERER', 'fee_list'))
    else:
        form = AnnualFeeForm(instance=fee)
    return render(request, 'patents/fee_form.html', {'form': form, 'patent': fee.patent, 'fee': fee})


@admin_required
@login_required
def fee_mark_paid(request, pk):
    """更新年费状态为已缴（仅管理员），记录缴费日期与缴费人。"""
    fee = get_object_or_404(AnnualFee.objects.select_related('patent'), pk=pk)
    if request.method == 'POST':
        paid_date_str = request.POST.get('paid_date', '').strip()
        try:
            paid_date = date.fromisoformat(paid_date_str) if paid_date_str else date.today()
        except ValueError:
            paid_date = date.today()
        payer = request.POST.get('payer', '').strip()
        fee.paid = True
        fee.paid_date = paid_date
        fee.payer = payer
        fee.save()
        Operation.objects.create(
            operator=request.user, action='mark_fee_paid',
            description=f'标记「{fee.patent.title}」第{fee.year}年年费为已缴',
            undo_data={'fee_id': fee.pk},
        )
        messages.success(request, f'已更新「{fee.patent.title}」第{fee.year}年年费为已缴')
    return redirect(request.META.get('HTTP_REFERER', 'fee_list'))


@admin_required
@login_required
def fee_delete(request, pk):
    """删除单条年费记录（仅管理员）。"""
    fee = get_object_or_404(AnnualFee.objects.select_related('patent'), pk=pk)
    if request.method == 'POST':
        title = fee.patent.title
        year = fee.year
        snapshot = _snapshot_fee(fee)
        fee.delete()
        Operation.objects.create(
            operator=request.user, action='delete_fee',
            description=f'删除「{title}」第{year}年年费',
            undo_data=snapshot,
        )
        messages.success(request, f'已删除「{title}」第{year}年年费')
    return redirect(request.META.get('HTTP_REFERER', 'fee_list'))


# ============ 提醒（成员对节点/年费发起，通知管理员） ============
@login_required
def node_remind(request, pk):
    node = get_object_or_404(PatentNode.objects.select_related('patent'), pk=pk)
    if request.method == 'POST':
        message = request.POST.get('message', '').strip()
        reminder = Reminder.objects.create(
            patent=node.patent, reminder_type='node', node=node,
            sender=request.user, message=message,
        )
        link = reverse('patent_detail', args=[node.patent.pk])
        detail = f'：{message}' if message else ''
        notify_admins(
            '节点提醒',
            f'{request.user.username} 对「{node.patent.title}」的节点「{node.name}」发起提醒{detail}',
            link=link, reminder=reminder,
        )
        send_node_reminder_email(node, request.user, message)
        messages.success(request, '节点提醒已发送给管理员')
    return redirect('patent_detail', pk=node.patent.pk)


@login_required
def fee_remind(request, pk):
    fee = get_object_or_404(AnnualFee.objects.select_related('patent'), pk=pk)
    if request.method == 'POST':
        message = request.POST.get('message', '').strip()
        reminder = Reminder.objects.create(
            patent=fee.patent, reminder_type='fee', fee=fee,
            sender=request.user, message=message,
        )
        link = reverse('patent_detail', args=[fee.patent.pk])
        detail = f'：{message}' if message else ''
        notify_admins(
            '年费缴费提醒',
            f'{request.user.username} 对「{fee.patent.title}」第{fee.year}年年费发起提醒{detail}',
            link=link, reminder=reminder,
        )
        send_fee_pay_reminder_email(fee, request.user, message)
        messages.success(request, '年费缴费提醒已发送给管理员')
    return redirect('patent_detail', pk=fee.patent.pk)


@admin_required
@login_required
def reminder_done(request, pk):
    """管理员标记提醒「处理完成」，回执给发起成员（站内消息 + 邮箱）。"""
    reminder = get_object_or_404(Reminder.objects.select_related('patent', 'sender'), pk=pk)
    if request.method == 'POST':
        reply = request.POST.get('reply', '').strip()
        reminder.status = 'done'
        reminder.reply = reply
        reminder.replied_at = timezone.now()
        reminder.save()
        reminder.notifications.update(is_read=True)  # 管理员处理时，把相关消息标为已读
        if reminder.sender:
            link = reverse('patent_detail', args=[reminder.patent.pk])
            result = f'处理结果：{reply}' if reply else ''
            Notification.objects.create(
                recipient=reminder.sender,
                title='提醒已处理',
                message=f'管理员已处理您对「{reminder.patent.title}」发起的{reminder.get_reminder_type_display()}。{result}'.strip(),
                link=link, reminder=reminder,
            )
            send_reply_email(reminder, reply)
        messages.success(request, '已回复成员「处理完成」')
    return redirect(request.META.get('HTTP_REFERER', 'dashboard'))


@login_required
def notification_read(request, pk):
    """查看单条消息时标记为已读。AJAX 请求返回 JSON（页面内即时更新），否则跳转。"""
    n = get_object_or_404(Notification, pk=pk, recipient=request.user)
    n.is_read = True
    n.save()
    if request.method == 'POST' and request.headers.get('x-requested-with') == 'XMLHttpRequest':
        return JsonResponse({'ok': True})
    return redirect(n.link or 'dashboard')


@login_required
def notifications_read(request):
    """把当前用户的所有站内消息标记为已读。"""
    if request.method == 'POST':
        request.user.notifications.filter(is_read=False).update(is_read=True)
    return redirect('dashboard')


# ============ 用户管理（仅管理员） ============
@admin_required
@login_required
def user_list(request):
    users = User.objects.select_related('profile').all()
    return render(request, 'patents/user_list.html', {'users': users})


@admin_required
@login_required
def user_create(request):
    if request.method == 'POST':
        form = UserCreateForm(request.POST)
        if form.is_valid():
            user = form.save()
            messages.success(request, f'账号「{user.username}」已创建')
            return redirect('user_list')
    else:
        form = UserCreateForm()
    return render(request, 'patents/user_form.html', {'form': form})


@admin_required
@login_required
def user_reset_password(request, pk):
    target = get_object_or_404(User, pk=pk)
    if request.method == 'POST':
        form = ResetPasswordForm(request.POST)
        if form.is_valid():
            target.set_password(form.cleaned_data['new_password1'])
            target.save()
            messages.success(request, f'已重置「{target.username}」的密码')
            return redirect('user_list')
    else:
        form = ResetPasswordForm()
    return render(request, 'patents/user_reset_password.html', {'form': form, 'target': target})


@admin_required
@login_required
def user_delete(request, pk):
    """删除账号（仅管理员；不能删除当前登录账号）。专利负责人会置空，专利数据保留。"""
    target = get_object_or_404(User, pk=pk)
    if request.method == 'POST':
        if target == request.user:
            messages.error(request, '不能删除当前登录的账号')
        else:
            username = target.username
            snapshot = _snapshot_user(target)
            target.delete()
            Operation.objects.create(
                operator=request.user, action='delete_user',
                description=f'删除账号「{username}」',
                undo_data=snapshot,
            )
            messages.success(request, f'账号「{username}」已删除')
    return redirect('user_list')


# ============ 操作记录 / 撤回上一步 ============
def _parse_date(v):
    return date.fromisoformat(v) if v else None


def _snapshot_patent(patent):
    """删除专利前，把专利及其节点、年费快照下来，供撤回恢复。"""
    return {
        'title': patent.title,
        'patent_type': patent.patent_type,
        'application_number': patent.application_number,
        'patent_number': patent.patent_number,
        'applicant': patent.applicant,
        'inventor': patent.inventor,
        'agency': patent.agency,
        'status': patent.status,
        'owner_id': patent.owner_id,
        'note': patent.note,
        'nodes': [
            {
                'name': nd.name,
                'date': nd.date.isoformat() if nd.date else None,
                'status': nd.status,
                'note': nd.note,
                'order': nd.order,
            }
            for nd in patent.nodes.all()
        ],
        'fees': [
            {
                'year': f.year,
                'amount': str(f.amount),
                'due_date': f.due_date.isoformat(),
                'paid': f.paid,
                'paid_date': f.paid_date.isoformat() if f.paid_date else None,
                'due_reminder_sent': f.due_reminder_sent,
                'overdue_reminder_sent': f.overdue_reminder_sent,
            }
            for f in patent.annual_fees.all()
        ],
    }


def _snapshot_fee(fee):
    """删除年费前快照，供撤回恢复。"""
    return {
        'patent_id': fee.patent_id,
        'year': fee.year,
        'amount': str(fee.amount),
        'due_date': fee.due_date.isoformat(),
        'paid': fee.paid,
        'paid_date': fee.paid_date.isoformat() if fee.paid_date else None,
        'due_reminder_sent': fee.due_reminder_sent,
        'overdue_reminder_sent': fee.overdue_reminder_sent,
    }


def _snapshot_user(user):
    """删除账号前快照，供撤回恢复。"""
    return {
        'username': user.username,
        'email': user.email,
        'first_name': user.first_name,
        'is_superuser': user.is_superuser,
        'is_staff': user.is_staff,
        'password': user.password,
        'phone': user.profile.phone,
        'department': user.profile.department,
    }


def _undo_operation(op):
    """按操作类型撤回上一步操作。"""
    d = op.undo_data or {}
    if op.action == 'mark_fee_paid':
        fee = AnnualFee.objects.get(pk=d['fee_id'])
        fee.paid = False
        fee.paid_date = None
        fee.payer = ''
        fee.save(update_fields=['paid', 'paid_date', 'payer'])
    elif op.action == 'create_fee':
        AnnualFee.objects.filter(pk=d['fee_id']).delete()
    elif op.action == 'delete_fee':
        AnnualFee.objects.create(
            patent_id=d['patent_id'], year=d['year'], amount=d['amount'],
            due_date=_parse_date(d['due_date']), paid=d.get('paid', False),
            paid_date=_parse_date(d.get('paid_date')),
            due_reminder_sent=d.get('due_reminder_sent', False),
            overdue_reminder_sent=d.get('overdue_reminder_sent', False),
        )
    elif op.action == 'create_patent':
        Patent.objects.filter(pk=d['patent_id']).delete()
    elif op.action == 'import_patents':
        Patent.objects.filter(pk__in=d.get('patent_ids', [])).delete()
    elif op.action == 'delete_patent':
        patent = Patent.objects.create(
            title=d['title'], patent_type=d.get('patent_type', ''),
            application_number=d.get('application_number', ''),
            patent_number=d.get('patent_number', ''),
            applicant=d.get('applicant', ''), inventor=d.get('inventor', ''),
            agency=d.get('agency', ''), status=d.get('status', ''),
            owner_id=d.get('owner_id'), note=d.get('note', ''),
        )
        for nd in d.get('nodes', []):
            PatentNode.objects.create(
                patent=patent, name=nd['name'], date=_parse_date(nd.get('date')),
                status=nd.get('status', 'pending'), note=nd.get('note', ''),
                order=nd.get('order', 0),
            )
        for fd in d.get('fees', []):
            AnnualFee.objects.create(
                patent=patent, year=fd['year'], amount=fd['amount'],
                due_date=_parse_date(fd['due_date']), paid=fd.get('paid', False),
                paid_date=_parse_date(fd.get('paid_date')),
                due_reminder_sent=fd.get('due_reminder_sent', False),
                overdue_reminder_sent=fd.get('overdue_reminder_sent', False),
            )
    elif op.action == 'delete_user':
        u = User(
            username=d['username'], email=d.get('email', ''),
            first_name=d.get('first_name', ''),
            is_superuser=d.get('is_superuser', False),
            is_staff=d.get('is_staff', False),
            password=d.get('password', ''),
        )
        u.save()
        u.profile.phone = d.get('phone', '')
        u.profile.department = d.get('department', '')
        u.profile.save()


@admin_required
@login_required
def operation_list(request):
    # 只保留近一周的操作记录，超过一周的自动清理
    cutoff = timezone.now() - timedelta(days=7)
    Operation.objects.filter(created_at__lt=cutoff).delete()
    ops = Operation.objects.select_related('operator').all()
    page_obj = Paginator(ops, 10).get_page(request.GET.get('page'))
    return render(request, 'patents/operation_list.html', {'operations': page_obj})


@admin_required
@login_required
def operation_undo(request, pk):
    op = get_object_or_404(Operation, pk=pk)
    if request.method == 'POST':
        try:
            _undo_operation(op)
            messages.success(request, f'已撤回上一步操作：{op.description}')
            op.delete()
        except Exception as e:
            messages.error(request, f'撤回失败：{e}')
    return redirect('operation_list')
