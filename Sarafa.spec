# -*- mode: python ; coding: utf-8 -*-
"""
تجميع برنامج الصرافة - واجهة PySide6.

نقطة الدخول هي run_qt.py. ملفات الواجهة (style.qss و ui/*.ui) تُرفَق كملفات
بيانات، لأن PyInstaller يحزم ملفات .py داخل أرشيف ولا يُبقيها ملفات فعلية على
القرص - فيقرأها البرنامج عبر qt_app/paths.py من مجلد الاستخراج.

لتجميع نسخة Tkinter القديمة بدلاً من هذه:  pyinstaller Sarafa_tk.spec
"""
import os

from PyInstaller.utils.hooks import collect_all

datas = [
    ('app_icon.ico', '.'),
    ('logo.png', '.'),
    ('qt_app/style.qss', 'qt_app'),
    ('qt_app/ui', 'qt_app/ui'),
]

# ختم المكتب اختياري: يُرفَق إن وُجد فقط، وإدراجه غير مشروط يُفشل البناء كلّه
# على الأجهزة التي لا يوجد فيها الملف
if os.path.exists('stamp.png'):
    datas.append(('stamp.png', '.'))
binaries = []
# openpyxl يُستورد داخل دالة (`qt_app/excel_export.py`) كي يظهر سبب واضح بدل
# انهيار البرنامج لو غاب، لكن الاستيراد المؤجَّل لا يراه تحليل PyInstaller
# الساكن - فبدون ذكره هنا يُبنى exe بلا المكتبة ويفشل التصدير عند المستخدم
hiddenimports = ['googleapiclient.discovery_cache', 'openpyxl']

# مكتبات Google للنسخ الاحتياطي السحابي (اختيارية وقت التشغيل)
for package in ('googleapiclient', 'google_auth_oauthlib', 'google_auth_httplib2'):
    pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden


def strip_unused_discovery_docs(toc):
    """googleapiclient يرفق وثيقة تعريف لكل واجهة Google موجودة (~586 ملفاً،
    نحو 100 ميغابايت) بينما البرنامج لا يستخدم إلا Google Drive v3.

    تُطبَّق هذه التصفية على a.datas بعد Analysis وليس على قائمة datas قبلها،
    لأن PyInstaller يملك خطّافاً (hook) خاصاً بـ googleapiclient يضيف هذه
    الوثائق بنفسه، فأي تصفية سابقة للتحليل يتجاوزها الخطّاف ولا تُجدي."""
    kept = []
    for entry in toc:
        destination = entry[0].replace('\\', '/')
        if 'discovery_cache/documents/' in destination:
            if not os.path.basename(destination).startswith('drive.v3'):
                continue
        kept.append(entry)
    return kept

# وحدات Qt غير المستخدمة تُستبعد لتقليص الحجم بشكل ملموس.
# تحذير: QtPrintSupport مطلوبة لمعاينة الطباعة - لا تُضفها هنا أبداً.
excludes = [
    'tkinter', 'customtkinter',
    'PySide6.QtQml', 'PySide6.QtQuick', 'PySide6.QtQuick3D', 'PySide6.QtQuickWidgets',
    'PySide6.QtWebEngineCore', 'PySide6.QtWebEngineWidgets', 'PySide6.QtWebChannel',
    'PySide6.QtMultimedia', 'PySide6.QtMultimediaWidgets',
    'PySide6.Qt3DCore', 'PySide6.Qt3DRender', 'PySide6.Qt3DInput', 'PySide6.Qt3DAnimation',
    'PySide6.QtCharts', 'PySide6.QtDataVisualization', 'PySide6.QtBluetooth',
    'PySide6.QtNfc', 'PySide6.QtPositioning', 'PySide6.QtSensors',
    'PySide6.QtSerialPort', 'PySide6.QtTest', 'PySide6.QtDesigner',
    'matplotlib', 'numpy', 'pandas', 'PIL', 'scipy',
]

a = Analysis(
    ['run_qt.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=excludes,
    noarchive=False,
    optimize=0,
)
a.datas = strip_unused_discovery_docs(a.datas)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='Sarafa',
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=['app_icon.ico'],
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    upx_exclude=[],
    name='Sarafa',
)
