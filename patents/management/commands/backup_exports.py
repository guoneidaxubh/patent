"""每周备份导出命令：把专利列表、授权专利、专利年费导出为带日期的 Excel。

用法：
    python manage.py backup_exports

默认输出到 settings.BASE_DIR / '备份' 目录，文件名为「列表名_日期.xlsx」。
"""
from datetime import date
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand

from patents.excel import build_fee_workbook, build_patent_workbook
from patents.models import AnnualFee, Patent


class Command(BaseCommand):
    help = '把专利列表 / 授权专利 / 专利年费导出为带日期的 Excel 备份文件'

    def handle(self, *args, **options):
        out_dir = Path(settings.BASE_DIR) / '备份'
        out_dir.mkdir(parents=True, exist_ok=True)

        today = date.today().isoformat()

        all_patents = Patent.objects.select_related('owner').all()
        self._save(build_patent_workbook(all_patents), out_dir / f'专利列表_{today}.xlsx')

        authorized = Patent.objects.select_related('owner').filter(status__icontains='授权')
        self._save(build_patent_workbook(authorized), out_dir / f'授权专利_{today}.xlsx')

        fees = AnnualFee.objects.select_related('patent', 'patent__owner').all()
        self._save(build_fee_workbook(fees), out_dir / f'专利年费_{today}.xlsx')

        self.stdout.write(self.style.SUCCESS(f'备份完成，输出目录：{out_dir}'))

    def _save(self, wb, path):
        wb.save(path)
        self.stdout.write(f'  + {path.name}')
