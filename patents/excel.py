"""Excel 导出/导入工具（基于 openpyxl）。

导出与导入共用同一套表头，保证「导出 → 修改 → 再导入」的格式一致。
"""
from io import BytesIO

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Font
from openpyxl.utils import get_column_letter


# 专利列表导出的标准列：(表头, 字段名)。导入也按此表头解析。
PATENT_COLUMNS = [
    ('专利名称', 'title'),
    ('专利类型', 'patent_type'),
    ('申请号', 'application_number'),
    ('专利号', 'patent_number'),
    ('申请人', 'applicant'),
    ('发明人', 'inventor'),
    ('代理机构', 'agency'),
    ('当前状态', 'status'),
    ('负责人', 'owner'),
    ('备注', 'note'),
    ('创建时间', 'created_at'),
    ('更新时间', 'updated_at'),
]

# 年费导出列。
FEE_COLUMNS = [
    ('专利名称', 'patent_title'),
    ('申请号', 'application_number'),
    ('第几年', 'year'),
    ('金额（元）', 'amount'),
    ('缴费截止日期', 'due_date'),
    ('是否已缴', 'paid'),
    ('缴费日期', 'paid_date'),
    ('负责人', 'owner'),
]


def _display_name(user):
    if user is None:
        return ''
    return user.first_name or user.username or ''


def _fmt_dt(dt):
    return dt.strftime('%Y-%m-%d %H:%M:%S') if dt else ''


def _style_header(ws):
    """表头加粗、灰色底，便于识别。"""
    head_font = Font(bold=True)
    for cell in ws[1]:
        cell.font = head_font


def patent_rows(patents):
    """把专利对象序列化成导出用行数据。"""
    rows = []
    for p in patents:
        rows.append([
            p.title,
            p.patent_type,
            p.application_number,
            p.patent_number,
            p.applicant,
            p.inventor,
            p.agency,
            p.status,
            _display_name(p.owner),
            p.note,
            _fmt_dt(p.created_at),
            _fmt_dt(p.updated_at),
        ])
    return rows


def fee_rows(fees):
    """把年费对象序列化成导出用行数据。"""
    rows = []
    for f in fees:
        rows.append([
            f.patent.title,
            f.patent.application_number,
            f.year,
            float(f.amount),
            f.due_date.strftime('%Y-%m-%d') if f.due_date else '',
            '是' if f.paid else '否',
            f.paid_date.strftime('%Y-%m-%d') if f.paid_date else '',
            _display_name(f.patent.owner),
        ])
    return rows


def build_patent_workbook(patents):
    """生成专利列表工作簿（含表头）。"""
    wb = Workbook()
    ws = wb.active
    ws.title = '专利列表'
    ws.append([h for h, _ in PATENT_COLUMNS])
    for row in patent_rows(patents):
        ws.append(row)
    _style_header(ws)
    _auto_width(ws, len(PATENT_COLUMNS))
    return wb


def build_fee_workbook(fees):
    """生成年费工作簿（含表头）。"""
    wb = Workbook()
    ws = wb.active
    ws.title = '专利年费'
    ws.append([h for h, _ in FEE_COLUMNS])
    for row in fee_rows(fees):
        ws.append(row)
    _style_header(ws)
    _auto_width(ws, len(FEE_COLUMNS))
    return wb


def _auto_width(ws, ncols):
    """根据内容粗略设置列宽，让中文表头不挤在一起。"""
    for i in range(1, ncols + 1):
        letter = get_column_letter(i)
        max_len = 0
        for row in ws.iter_rows(min_col=i, max_col=i):
            for cell in row:
                v = cell.value
                if v is None:
                    continue
                # 中文字符按 2 个宽度计
                width = sum(2 if ord(ch) > 127 else 1 for ch in str(v))
                max_len = max(max_len, width)
        ws.column_dimensions[letter].width = min(max(max_len + 2, 10), 40)


def workbook_bytes(wb):
    """把工作簿转成二进制字节（用于 HTTP 下载）。"""
    bio = BytesIO()
    wb.save(bio)
    return bio.getvalue()


def parse_patent_workbook(file_obj):
    """解析专利 Excel，返回 (records, errors)。

    records 每项是一个字段字典；errors 是解析过程中的提示列表。
    第一行必须是表头（与 PATENT_COLUMNS 一致，可按任意顺序）。
    """
    wb = load_workbook(file_obj, read_only=True, data_only=True)
    ws = wb.active
    rows_iter = ws.iter_rows(values_only=True)
    try:
        header = next(rows_iter)
    except StopIteration:
        return [], ['文件为空，请使用导出的 Excel 格式']

    # 表头名称 → 列索引
    col_map = {}
    for idx, h in enumerate(header):
        if h is None:
            continue
        name = str(h).strip()
        for header_name, field in PATENT_COLUMNS:
            if name == header_name:
                col_map[field] = idx
                break

    if 'title' not in col_map:
        return [], ['缺少「专利名称」列，请使用导出的 Excel 格式']

    records = []
    errors = []
    for r_idx, row in enumerate(rows_iter, start=2):
        if row is None:
            continue
        if all(c is None or str(c).strip() == '' for c in row):
            continue

        def get(field):
            idx = col_map.get(field)
            if idx is None or idx >= len(row):
                return ''
            v = row[idx]
            return '' if v is None else str(v).strip()

        title = get('title')
        if not title:
            errors.append(f'第 {r_idx} 行：专利名称为空，已跳过')
            continue

        records.append({
            'title': title,
            'patent_type': get('patent_type'),
            'application_number': get('application_number'),
            'patent_number': get('patent_number'),
            'applicant': get('applicant'),
            'inventor': get('inventor'),
            'agency': get('agency'),
            'status': get('status'),
            'owner_name': get('owner'),
            'note': get('note'),
        })

    return records, errors
