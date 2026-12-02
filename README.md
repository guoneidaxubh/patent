# 网络系统安全研究中心 —— 专利管理系统

基于 Django 的专利管理系统，用于研究中心内部的专利信息记录、时间节点跟踪、年费续缴提醒，以及成员之间的协同提醒。

## 功能

1. **账号管理（管理员）**
   - 管理员（超级用户）可新增成员账号，成员登录后即可查看专利、新增专利。
   - 成员可在专利详情页发起「提醒缴费」或「催代理」，系统自动发邮件给所有管理员。

2. **专利信息与持续时间线**
   - 录入专利名称、类型、申请号、专利号、申请人、发明人、代理机构、当前状态、负责人、备注。
   - 每条专利维护一组**时间节点**（申请、受理、初审、公开、实审、授权、年费……），每个节点有日期与状态（未开始/进行中/已完成），时间线可持续追加。

3. **年费续缴提醒**
   - 为每件专利登记各年度年费（年度、金额、截止日期）。
   - 快到缴费时间时，通过管理命令 `send_fee_reminders` 自动发邮件提醒负责人与管理员。
   - 缴了年费后可在系统内一键「标记已缴」，年费状态随之更新。

## 技术栈

- Python 3.8+
- Django 4.2（SQLite 数据库，开发环境零配置）
- Bootstrap 5（前端界面）

## 快速开始

```bash
cd /home/hcy/专利管理系统

# 1. 创建虚拟环境并安装依赖
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# 2. 初始化数据库
python manage.py migrate

# 3. 生成演示数据（可选，含管理员与示例成员、示例专利）
python manage.py seed_demo
#   默认账号：
#     管理员  admin / admin123456
#     成员    zhangsan / zs12345678

# 4. 启动开发服务器
python manage.py runserver 0.0.0.0:8000
```

浏览器访问 http://127.0.0.1:8000/ 登录即可使用。

如果不使用演示数据，也可手动创建管理员：

```bash
python manage.py createsuperuser
```

## 年费续缴提醒（定时任务）

开发环境使用 **控制台邮件后端**（邮件内容打印在 `runserver` 终端里，不真正外发）。手动触发：

```bash
# 预览将提醒的清单，不发邮件
python manage.py send_fee_reminders --dry-run

# 真正发送提醒（控制台打印邮件内容）
python manage.py send_fee_reminders
```

生产环境让系统每天自动跑一次，可在服务器 crontab 中添加：

```cron
0 9 * * * cd /home/hcy/专利管理系统 && .venv/bin/python manage.py send_fee_reminders
```

`FEE_REMIND_DAYS`（默认 30）在 `config/settings.py` 中配置，表示距截止日期多少天内开始提醒。

## 配置真实邮件（SMTP）

编辑 `config/settings.py`，把 `EMAIL_BACKEND` 从控制台后端替换为 SMTP：

```python
EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
EMAIL_HOST = 'smtp.example.com'
EMAIL_PORT = 465
EMAIL_USE_SSL = True
EMAIL_HOST_USER = 'you@example.com'
EMAIL_HOST_PASSWORD = '你的授权码'
DEFAULT_FROM_EMAIL = '专利管理系统 <you@example.com>'
```

管理员邮箱取自超级用户账号的 `email` 字段，请确保管理员账号填写了有效邮箱。

## 项目结构

```
专利管理系统/
├── manage.py
├── requirements.txt
├── config/               # 项目配置
│   ├── settings.py
│   ├── urls.py
│   ├── wsgi.py
│   └── asgi.py
├── patents/              # 业务应用
│   ├── models.py         # Profile / Patent / PatentNode / AnnualFee / Reminder
│   ├── views.py          # 登录、仪表盘、专利、节点、年费、用户、提醒
│   ├── forms.py
│   ├── urls.py
│   ├── admin.py
│   ├── mail.py           # 邮件发送辅助
│   └── management/commands/
│       ├── seed_demo.py          # 生成演示数据
│       └── send_fee_reminders.py # 年费提醒命令
└── templates/patents/    # 前端页面
```

## 权限说明

| 操作 | 管理员 | 成员 |
| --- | --- | --- |
| 查看专利（列表/详情） | ✅ | ✅ |
| 新增专利 | ✅ | ❌ |
| 编辑专利、添加/编辑节点、年费 | ✅ | ❌ |
| 标记年费已缴 | ✅ | ❌ |
| 删除专利 | ✅ | ❌ |
| 年费管理 | ✅ | ❌ |
| 用户管理（新增账号 / 重置密码） | ✅ | ❌ |
| 修改自己的密码 | ✅ | ✅ |
| 查看/编辑个人信息（含邮箱） | ✅ | ✅ |
| 对「进行中的节点」发起提醒 | ✅ | ✅ |
| 对「未缴年费」发起提醒缴费 | ✅ | ✅ |
| 处理提醒并回复成员「处理完成」 | ✅ | ❌ |

**仪表盘差异：**

- 管理员看到全局数据：专利总数、成员总数、今年待缴年费、临期年费。
- 成员只看到个人数据：个人专利总数、今年待缴年费（个人负责的）、临期年费（个人负责的）。

**提醒机制：** 成员在专利详情页对「进行中的时间节点」或「未缴年费」点击「提醒管理员」，系统会**同时**发站内消息到管理员仪表盘、发邮件到所有管理员（超级用户）的邮箱。管理员在仪表盘或专利详情页点「处理完成」，系统会回站内消息到成员的仪表盘、发邮件到成员的邮箱，形成闭环。管理员/成员邮箱均取自各自账号的 `email` 字段，可在「个人信息」页维护。

> 站内消息不依赖邮件配置，浏览器里立刻可见；邮件外发需要按下方「配置真实邮件」配好 SMTP，并把账号邮箱填成真实邮箱。
