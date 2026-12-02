"""表单定义。"""
from django import forms
from django.contrib.auth.models import User
from .models import Patent, PatentNode, AnnualFee


class DateInput(forms.DateInput):
    input_type = 'date'

    def __init__(self, attrs=None, format=None):
        # HTML5 <input type="date"> 只接受 YYYY-MM-DD，强制用该格式渲染；
        # 否则本地化格式（如 2027/01/06）会导致编辑时日期显示为空
        super().__init__(attrs=attrs, format='%Y-%m-%d')


class PatentForm(forms.ModelForm):
    # 专利类型、当前状态改为自由输入（不再从下拉框选择）
    patent_type = forms.CharField(label='专利类型', max_length=50,
                                  widget=forms.TextInput(attrs={'placeholder': '例如：发明专利'}))
    status = forms.CharField(label='当前状态', max_length=50,
                             widget=forms.TextInput(attrs={'placeholder': '例如：已申请 / 审查中 / 已授权'}))

    class Meta:
        model = Patent
        fields = [
            'title', 'patent_type', 'application_number', 'patent_number',
            'applicant', 'inventor', 'agency', 'status', 'owner', 'note',
        ]
        widgets = {
            'note': forms.Textarea(attrs={'rows': 3}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')


class NodeForm(forms.ModelForm):
    class Meta:
        model = PatentNode
        fields = ['name', 'date', 'status', 'note', 'order']
        widgets = {
            'date': DateInput(),
            'note': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')


class AnnualFeeForm(forms.ModelForm):
    class Meta:
        model = AnnualFee
        fields = ['year', 'amount', 'due_date']
        widgets = {'due_date': DateInput()}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs.setdefault('class', 'form-control')


class PasswordChangeForm(forms.Form):
    """成员/管理员修改自己的密码。"""
    old_password = forms.CharField(label='当前密码', widget=forms.PasswordInput(attrs={'class': 'form-control'}))
    new_password1 = forms.CharField(label='新密码', min_length=8, widget=forms.PasswordInput(attrs={'class': 'form-control'}))
    new_password2 = forms.CharField(label='确认新密码', widget=forms.PasswordInput(attrs={'class': 'form-control'}))

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('new_password1')
        p2 = cleaned.get('new_password2')
        if p1 and p2 and p1 != p2:
            self.add_error('new_password2', '两次输入的新密码不一致')
        return cleaned


class ResetPasswordForm(forms.Form):
    """管理员重置某个成员的密码。"""
    new_password1 = forms.CharField(label='新密码', min_length=8, widget=forms.PasswordInput(attrs={'class': 'form-control'}))
    new_password2 = forms.CharField(label='确认新密码', widget=forms.PasswordInput(attrs={'class': 'form-control'}))

    def clean(self):
        cleaned = super().clean()
        p1 = cleaned.get('new_password1')
        p2 = cleaned.get('new_password2')
        if p1 and p2 and p1 != p2:
            self.add_error('new_password2', '两次输入的新密码不一致')
        return cleaned


class ProfileForm(forms.Form):
    """编辑个人信息（含邮箱）。"""
    first_name = forms.CharField(label='姓名', max_length=150, required=False,
                                 widget=forms.TextInput(attrs={'class': 'form-control'}))
    email = forms.EmailField(label='邮箱', required=False,
                             widget=forms.EmailInput(attrs={'class': 'form-control'}))
    phone = forms.CharField(label='电话', max_length=20, required=False,
                            widget=forms.TextInput(attrs={'class': 'form-control'}))
    department = forms.CharField(label='部门/课题组', max_length=100, required=False,
                                 widget=forms.TextInput(attrs={'class': 'form-control'}))


class UserCreateForm(forms.ModelForm):
    """管理员新建成员账号。"""
    password = forms.CharField(label='密码', widget=forms.PasswordInput(attrs={'class': 'form-control'}))
    phone = forms.CharField(label='电话', max_length=20, required=False,
                            widget=forms.TextInput(attrs={'class': 'form-control'}))
    department = forms.CharField(label='部门/课题组', max_length=100, required=False,
                                 widget=forms.TextInput(attrs={'class': 'form-control'}))

    class Meta:
        model = User
        fields = ['username', 'email', 'first_name']
        widgets = {
            'username': forms.TextInput(attrs={'class': 'form-control'}),
            'email': forms.EmailInput(attrs={'class': 'form-control'}),
            'first_name': forms.TextInput(attrs={'class': 'form-control'}),
        }
        labels = {
            'username': '用户名',
            'email': '邮箱',
            'first_name': '姓名',
        }

    def save(self, commit=True):
        user = super().save(commit=False)
        user.set_password(self.cleaned_data['password'])
        if commit:
            user.save()
            profile = user.profile
            profile.phone = self.cleaned_data.get('phone', '')
            profile.department = self.cleaned_data.get('department', '')
            profile.save()
        return user
