# -*- mode: python ; coding: utf-8 -*-
"""
تجميع واجهة QML (FluentWinUI3) إلى exe.

يقابل `Sarafa.spec` الخاص بواجهة الودجات، ويختلف عنه في ثلاثة أمور:

1. **ملفات QML تُرفَق كبيانات.** المحرّك يقرأها نصّاً وقت التشغيل، ولا يراها
   تحليل PyInstaller الساكن إطلاقاً — فبدون إرفاقها يُبنى exe يفتح نافذة
   فارغة بلا رسالة خطأ مفهومة.

2. **`qt_app` تبقى مرفقة.** واجهة QML تستدعي `qt_app/printing.py` و
   `excel_export.py` كما هما بدل إعادة كتابتهما، فحذف الحزمة يُفقد الطباعة
   والتصدير معاً.

3. **نمط FluentWinUI3 يُذكر صراحةً** في hiddenimports: يُحمَّل بالاسم وقت
   التشغيل عبر `QQuickStyle.setStyle`، وهو استيراد لا يظهر في أي `import`.

البناء:  pyinstaller Sarafa_qml.spec
"""
import os

from PyInstaller.utils.hooks import collect_all

datas = [
    ('app_icon.ico', '.'),
    ('logo.png', '.'),
    # ملفات الواجهة نفسها: Main.qml والمكوّنات والشاشات وTheme وIcons
    ('qml_app/qml', 'qml_app/qml'),
    # تُستهلك من qt_app للطباعة والتصدير
    ('qt_app/style.qss', 'qt_app'),
    ('qt_app/ui', 'qt_app/ui'),
]

# ختم المكتب اختياري: يُرفَق إن وُجد فقط، وإدراجه غير مشروط يُفشل البناء كلّه
# على الأجهزة التي لا يوجد فيها الملف
if os.path.exists('stamp.png'):
    datas.append(('stamp.png', '.'))

binaries = []

# openpyxl يُستورد داخل دالة كي يظهر سبب واضح بدل انهيار البرنامج لو غاب،
# والاستيراد المؤجَّل لا يراه التحليل الساكن. ونمط QML يُطلب بالاسم لا بـ import.
hiddenimports = [
    'googleapiclient.discovery_cache',
    'openpyxl',
    'PySide6.QtQuick',
    'PySide6.QtQuickControls2',
    'PySide6.QtQml',
    'PySide6.QtPrintSupport',
]

# مكتبات Google للنسخ الاحتياطي السحابي (اختيارية وقت التشغيل)
for package in ('google', 'googleapiclient', 'google_auth_oauthlib'):
    try:
        pkg_datas, pkg_binaries, pkg_hidden = collect_all(package)
    except Exception:
        continue
    datas += pkg_datas
    binaries += pkg_binaries
    hiddenimports += pkg_hidden


a = Analysis(
    ['run_qml.py'],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name='SarafaQml',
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
    name='SarafaQml',
)
