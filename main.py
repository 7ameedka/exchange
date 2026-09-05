# -*- coding: utf-8 -*-
"""
برنامج إدارة الصرافة - الواجهة الرئيسية (نسخة Tkinter القديمة)
تشغيل البرنامج: python main.py
"""

import tkinter as tk
from tkinter import ttk, messagebox, simpledialog, filedialog
from tkinter import font as tkfont
from datetime import datetime, timedelta
import calendar as cal_module
import webbrowser
import tempfile
import shutil
import subprocess
import sys
import os

import customtkinter as ctk

try:
    import gdrive_backup
except ImportError:
    gdrive_backup = None

try:
    import google.auth  # noqa: F401  - فحص توفر مكتبات Google الفعلية فقط
    import googleapiclient.discovery  # noqa: F401
    GDRIVE_AVAILABLE = gdrive_backup is not None
except ImportError:
    GDRIVE_AVAILABLE = False

from database import (Database, now_str, _base_dir, order_currency_map, DB_FILE,
                       is_encrypted_db_present, create_encrypted_database,
                       open_encrypted_database, WrongEncryptionPassword)

OFFICE_NAME = "الصرافة"
DEVELOPER_NAME = "حميد كاظم العبيدي"

# يُفضَّل خط Cairo أو IBM Plex Sans Arabic إن كانا مثبّتين على الجهاز (خطوط Google
# Fonts مجانية)، وإلا يرجع النظام تلقائياً لأقرب خط عربي متوفر بدون أي خطأ.
FONT_NAME = "Cairo"
FONT_FALLBACK = "Tahoma"
FONT = (FONT_NAME, 14)
FONT_SMALL = (FONT_NAME, 12)
FONT_BOLD = (FONT_NAME, 15, "bold")
FONT_TITLE = (FONT_NAME, 21, "bold")
FONT_SIDEBAR = (FONT_NAME, 14)

RADIUS = 10  # نصف قطر الزوايا الدائرية الموحّد لكل البطاقات والأزرار (8-12px)

# ---------------------------------------------------------------------
# نظام الثيمات: فاتح (Light) وداكن (Dark) بأسلوب Material Design 3
# التبديل بينهما يحدّث القيم أدناه فورياً (انظر apply_theme) ثم يُعاد بناء الواجهة
# ---------------------------------------------------------------------
LIGHT_THEME = dict(
    BG="#f6f7fb", CARD_BG="#ffffff", BORDER="#e3e6ef",
    TEXT_DARK="#1c1b1f", TEXT_MUTED="#6b7280",
    PRIMARY="#4f46e5", PRIMARY_DARK="#4338ca", PRIMARY_LIGHT="#eef2ff",
    GREEN="#16a34a", GREEN_DARK="#15803d", GREEN_LIGHT="#f0fdf4",
    RED="#dc2626", RED_DARK="#b91c1c", RED_LIGHT="#fef2f2",
    AMBER="#d97706", AMBER_DARK="#b45309", AMBER_LIGHT="#fffbeb",
    SIDEBAR_BG="#1c1b2e", SIDEBAR_TEXT="#c9c6d8", SIDEBAR_ACTIVE="#4f46e5", SIDEBAR_HOVER="#2a2844",
    TOPBAR_BG="#ffffff", ROW_ALT="#f8f9fc", HOVER_ROW="#e9ecf5",
)

DARK_THEME = dict(
    BG="#121218", CARD_BG="#1e1e28", BORDER="#33333f",
    TEXT_DARK="#e7e6ec", TEXT_MUTED="#a3a2ad",
    PRIMARY="#8280ff", PRIMARY_DARK="#6a68d8", PRIMARY_LIGHT="#2a2a52",
    GREEN="#4ade80", GREEN_DARK="#22c55e", GREEN_LIGHT="#0f2a1a",
    RED="#f87171", RED_DARK="#ef4444", RED_LIGHT="#3a1a1a",
    AMBER="#fbbf24", AMBER_DARK="#f59e0b", AMBER_LIGHT="#3a2e10",
    SIDEBAR_BG="#0c0c14", SIDEBAR_TEXT="#a3a2ad", SIDEBAR_ACTIVE="#8280ff", SIDEBAR_HOVER="#1c1c28",
    TOPBAR_BG="#1e1e28", ROW_ALT="#1a1a24", HOVER_ROW="#26263a",
)

CURRENT_THEME = "light"


def apply_theme(name):
    """يحدّث كل ثوابت الألوان على مستوى الوحدة (module) فوراً حسب الثيم المختار"""
    global CURRENT_THEME
    palette = DARK_THEME if name == "dark" else LIGHT_THEME
    for k, v in palette.items():
        globals()[k] = v
    CURRENT_THEME = name
    try:
        ctk.set_appearance_mode("dark" if name == "dark" else "light")
    except Exception:
        pass


apply_theme("light")

MONTH_NAMES_AR = ["", "يناير", "فبراير", "مارس", "ابريل", "مايو", "يونيو",
                  "يوليو", "اغسطس", "سبتمبر", "اكتوبر", "نوفمبر", "ديسمبر"]
DAY_NAMES_AR = ["اثنين", "ثلاثاء", "اربعاء", "خميس", "جمعة", "سبت", "احد"]

CURRENCY_ALL_CODES = ["IQD", "USD", "EUR", "TRY", "AED", "GBP"]
CURRENCY_SYMBOLS = {"USD": "دولار $", "IQD": "دينار عراقي"}


def resource_path(filename):
    """يحدد المسار الصحيح لملف مرفق (مثل الأيقونة) سواء كان البرنامج يعمل كسكربت
    بايثون عادي أو كملف exe مُجمّع عبر PyInstaller"""
    if getattr(sys, "frozen", False):
        base = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    else:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, filename)


def today():
    return datetime.now().strftime("%Y-%m-%d")


def fmt(n):
    """تنسيق الأرقام بفاصلة الآلاف وبدون منازل عشرية"""
    try:
        return f"{n:,.0f}"
    except Exception:
        return str(n)


def currency_symbol(code):
    """يحول رمز العملة المخزّن (USD/IQD/...) إلى العلامة المعروضة للمستخدم"""
    if not code:
        return ""
    return CURRENCY_SYMBOLS.get(code, code)


def fmt_currency_map(m):
    """يعرض قاموس {عملة: مبلغ} كنص واحد، كل عملة على حدة، مثال: 500 دولار $   |   300,000 دينار عراقي.
    يتجاهل أي عملة رصيدها صفر تماماً (لا فائدة من عرضها، وتُربك القراءة عند دمجها
    مع رصيد فعلي بعملة أخرى في نفس السطر)"""
    filtered = {k: v for k, v in m.items() if abs(v) > 0.0001} if m else {}
    if not filtered:
        return "لا يوجد"
    return "   |   ".join(f"{fmt(v)} {currency_symbol(k)}" for k, v in filtered.items())


# =====================================================================
# أداة الطباعة العامة: تنشئ صفحة HTML منسقة بالعربي وتفتحها في المتصفح
# الافتراضي، ومنها يمكن الطباعة الفعلية (Ctrl+P) أو الحفظ كملف PDF.
# =====================================================================
def build_print_html(title, sections, subtitle=""):
    html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<title>{title}</title>
<style>
  body {{ font-family: Tahoma, Arial, sans-serif; padding: 24px; color:#222; }}
  h1 {{ text-align:center; color:#1a5276; margin-bottom:4px; }}
  .subtitle {{ text-align:center; color:#444; font-size:16px; margin-bottom:2px; }}
  .meta {{ text-align:center; color:#777; margin-bottom:20px; font-size:13px; }}
  h2 {{ color:#1a5276; border-bottom:2px solid #1a5276; padding-bottom:4px; margin-top:28px; }}
  table {{ width:100%; border-collapse: collapse; margin-top:10px; }}
  th, td {{ border:1px solid #999; padding:6px 8px; text-align:center; font-size:13px; }}
  th {{ background:#1a5276; color:white; }}
  tr:nth-child(even) {{ background:#f4f6f8; }}
  .print-btn {{ display:block; margin:0 auto 24px; padding:10px 28px; font-size:15px;
                background:#1a5276; color:white; border:none; border-radius:6px; cursor:pointer; }}
  @media print {{ .print-btn {{ display:none; }} }}
</style>
<script>
  // يفتح مربع اختيار الطابعة تلقائياً بعد تحميل الصفحة مباشرة
  window.addEventListener('load', function() {{ setTimeout(function() {{ window.print(); }}, 350); }});
</script>
</head>
<body>
<button class="print-btn" onclick="window.print()">طباعة / حفظ PDF (اختيار الطابعة)</button>
<h1>{OFFICE_NAME}</h1>
<div class="subtitle">{title}</div>
{f'<div class="subtitle">{subtitle}</div>' if subtitle else ''}
<div class="meta">تاريخ الطباعة: {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>
"""
    for sec_title, headers, rows in sections:
        if not rows:
            continue  # لا تُظهر القسم أصلاً إذا لم توجد بيانات فيه
        html += f"<h2>{sec_title}</h2><table><tr>"
        for h in headers:
            html += f"<th>{h}</th>"
        html += "</tr>"
        for row in rows:
            html += "<tr>" + "".join(
                f"<td>{str(v).replace(chr(10), '<br>') if v is not None else ''}</td>" for v in row
            ) + "</tr>"
        html += "</table>"
    html += "</body></html>"
    return html


def open_print_preview(title, sections, subtitle=""):
    html = build_print_html(title, sections, subtitle)
    fd, path = tempfile.mkstemp(suffix=".html", prefix="sarafa_print_")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(html)
    webbrowser.open("file://" + path)


def treeview_to_section(tree, section_title):
    """يحول محتوى Treeview الحالي (بعد أي بحث/فلترة) إلى قسم جاهز للطباعة"""
    cols = tree["columns"]
    headers = [tree.heading(c)["text"] for c in cols]
    rows = [tree.item(iid)["values"] for iid in tree.get_children()]
    return (section_title, headers, rows)


# =====================================================================
# طباعة وصل استلام أمانة - تصميم مختصر بحجم وصل وليس تقريراً
# =====================================================================
def build_receipt_html(title, fields, receipt_no, footer_note=""):
    html = f"""<!DOCTYPE html>
<html lang="ar" dir="rtl">
<head>
<meta charset="UTF-8">
<title>{title}</title>
<style>
  body {{ font-family: Tahoma, Arial, sans-serif; padding: 30px; background:#eee; }}
  .receipt {{ max-width: 480px; margin: 0 auto; background:white; border: 2px solid #1a5276;
              border-radius: 10px; padding: 26px; }}
  h1 {{ text-align:center; color:#1a5276; margin-bottom:2px; }}
  h2 {{ text-align:center; color:#1a5276; margin-top:4px; }}
  .receipt-no {{ text-align:center; color:#777; margin-bottom:20px; font-size:13px; }}
  table {{ width:100%; border-collapse: collapse; }}
  td {{ padding:8px 4px; font-size:15px; border-bottom:1px dashed #ccc; }}
  td.label {{ color:#555; width:45%; }}
  td.value {{ font-weight:bold; text-align:left; }}
  .signatures {{ display:flex; justify-content:space-between; margin-top:55px; }}
  .sig {{ text-align:center; width:45%; border-top:1px solid #333; padding-top:6px; font-size:13px; color:#555; }}
  .footer-note {{ text-align:center; color:#999; font-size:12px; margin-top:22px; }}
  .print-btn {{ display:block; margin:0 auto 20px; padding:10px 28px; font-size:15px;
                background:#1a5276; color:white; border:none; border-radius:6px; cursor:pointer; }}
  @media print {{ .print-btn {{ display:none; }} body {{ background:white; }} .receipt {{ border: none; }} }}
</style>
<script>
  window.addEventListener('load', function() {{ setTimeout(function() {{ window.print(); }}, 350); }});
</script>
</head>
<body>
<button class="print-btn" onclick="window.print()">طباعة (اختيار الطابعة)</button>
<div class="receipt">
<h1>{OFFICE_NAME}</h1>
<h2>{title}</h2>
<div class="receipt-no">رقم الوصل: {receipt_no}   -   تاريخ الطباعة: {datetime.now().strftime('%Y-%m-%d %H:%M')}</div>
<table>
"""
    for label, value in fields:
        html += f"<tr><td class='label'>{label}</td><td class='value'>{value}</td></tr>"
    html += """</table>
<div class="signatures">
<div class="sig">توقيع المودع</div>
<div class="sig">توقيع المكتب</div>
</div>
"""
    if footer_note:
        html += f'<div class="footer-note">{footer_note}</div>'
    html += "</div></body></html>"
    return html


def open_receipt_preview(title, fields, receipt_no, footer_note=""):
    html = build_receipt_html(title, fields, receipt_no, footer_note)
    fd, path = tempfile.mkstemp(suffix=".html", prefix="sarafa_receipt_")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(html)
    webbrowser.open("file://" + path)


# =====================================================================
# دوال طباعة وصولات لكل أنواع العمليات في البرنامج (ديون، تسديد، حوالات،
# عمليات صرف، سحب أمانات) - كلها تستخدم نفس تصميم الوصل المستخدم مسبقاً للأمانات
# =====================================================================
def print_operation_receipt(op_row, person_name):
    fields = [
        ("اسم الشخص", person_name or "زبون عابر"),
        ("نوع العملية", op_row["type"]),
        ("المبلغ", f"{fmt(op_row['amount'])} {currency_symbol(op_row['currency'])}"),
        ("الوصف", op_row["description"] or "-"),
        ("التاريخ والوقت", op_row["date"] or "-"),
    ]
    open_receipt_preview(f"وصل {op_row['type']}", fields, receipt_no=op_row["id"],
                          footer_note="هذا الوصل يوثّق تفاصيل العملية المذكورة أعلاه")


def print_debt_receipt(debt_row):
    """وصل يوثّق حالة دين معين (عند الإضافة أو في أي وقت لاحق)"""
    remaining = debt_row["amount"] - debt_row["paid_amount"]
    fields = [
        ("اسم الشخص", debt_row["person_name"]),
        ("الاتجاه", "الشخص مدين لنا" if debt_row["direction"] == "لنا" else "نحن مدينون له"),
        ("المبلغ الكلي", f"{fmt(debt_row['amount'])} {currency_symbol(debt_row['currency'])}"),
        ("المسدد حتى الآن", f"{fmt(debt_row['paid_amount'])} {currency_symbol(debt_row['currency'])}"),
        ("المتبقي", f"{fmt(remaining)} {currency_symbol(debt_row['currency'])}"),
        ("الوصف", debt_row["description"] or "-"),
        ("التاريخ", debt_row["date"] or "-"),
    ]
    if debt_row["due_date"]:
        fields.append(("تاريخ السداد المتوقع", debt_row["due_date"]))
    open_receipt_preview("وصل دين", fields, receipt_no=debt_row["id"],
                          footer_note="هذا الوصل يوثّق تفاصيل الدين المذكور أعلاه")


def print_payment_receipt(debt_row, paid_now, date):
    """وصل تسديد دفعة - يُطبع لحظة الدفع لأن كل دفعة لا تُسجَّل كسطر مستقل"""
    remaining = debt_row["amount"] - debt_row["paid_amount"]
    fields = [
        ("اسم الشخص", debt_row["person_name"]),
        ("المبلغ المدفوع الآن", f"{fmt(paid_now)} {currency_symbol(debt_row['currency'])}"),
        ("إجمالي الدين", f"{fmt(debt_row['amount'])} {currency_symbol(debt_row['currency'])}"),
        ("إجمالي المسدد حتى الآن", f"{fmt(debt_row['paid_amount'])} {currency_symbol(debt_row['currency'])}"),
        ("المتبقي بعد هذه الدفعة", f"{fmt(remaining)} {currency_symbol(debt_row['currency'])}"),
        ("تاريخ الدفعة", date),
    ]
    open_receipt_preview("وصل تسديد دفعة", fields, receipt_no=debt_row["id"],
                          footer_note="هذا الوصل يثبت استلام الدفعة المذكورة أعلاه")


def print_account_statement(person_name, statement):
    snap = statement["balance_snapshot"]
    fields = [
        ("اسم الشخص", person_name),
        ("تاريخ الكشف", statement["date"] or "-"),
        ("الإجمالي الكلي المستحق لنا", fmt_currency_map(snap.get("to_us", {}))),
        ("الإجمالي الكلي المستحق له", fmt_currency_map(snap.get("on_us", {}))),
        ("الصافي النهائي (لنا - علينا)", fmt_currency_map(snap.get("net", {}))),
    ]
    if statement.get("notes"):
        fields.append(("ملاحظات", statement["notes"]))
    open_receipt_preview("كشف حساب", fields, receipt_no=statement["id"],
                          footer_note="هذا كشف حساب رسمي يوثّق صافي الحساب حتى التاريخ المذكور أعلاه. "
                                      "أي عمليات تجري بعد هذا التاريخ تُعتبر جديدة ولاحقة لهذا الكشف.")


def print_transfer_receipt(t_row):
    fields = [
        ("اسم الشخص", t_row["person_name"] or "زبون عابر"),
        ("نوع الحوالة", t_row["type"]),
        ("المبلغ", f"{fmt(t_row['amount'])} {currency_symbol(t_row['currency'])}"),
        ("العمولة", f"{fmt(t_row['commission'])} {currency_symbol(t_row['currency'])}"),
        ("الجهة/الوجهة", t_row["destination"] or "-"),
        ("المستفيد", t_row["beneficiary"] or "-"),
        ("الحالة", t_row["status"]),
        ("التاريخ", t_row["date"] or "-"),
    ]
    open_receipt_preview("وصل حوالة", fields, receipt_no=t_row["id"],
                          footer_note="هذا الوصل يوثّق تفاصيل الحوالة المذكورة أعلاه")


def print_currency_op_receipt(op_row):
    fields = [
        ("اسم الشخص", op_row["person_name"] or "زبون عابر"),
        ("العملية", op_row["operation"]),
        ("العملة", currency_symbol(op_row["currency"])),
        ("الكمية", fmt(op_row["amount"])),
        ("السعر", fmt(op_row["rate"])),
        ("الإجمالي", f"{fmt(op_row['total_iqd'])} {currency_symbol('IQD')}"),
        ("التاريخ", op_row["date"] or "-"),
    ]
    open_receipt_preview("وصل عملية صرف", fields, receipt_no=op_row["id"],
                          footer_note="هذا الوصل يوثّق تفاصيل عملية الصرف المذكورة أعلاه")


def print_withdrawal_receipt(amanah_row, currency, amount, description, date):
    """وصل سحب من أمانة - يُطبع لحظة السحب لأن كل عملية سحب لها وصف ومبلغ خاص بها"""
    fields = [
        ("اسم الشخص", amanah_row["person_name"]),
        ("العملة المسحوبة", currency_symbol(currency)),
        ("المبلغ المسحوب", fmt(amount)),
        ("وصف عملية السحب", description or "-"),
        ("تاريخ السحب", date),
    ]
    open_receipt_preview("وصل سحب من أمانة", fields, receipt_no=amanah_row["id"],
                          footer_note="هذا الوصل يثبت تسليم المبلغ المذكور أعلاه من الأمانة")


# =====================================================================
# اكتشاف طابعات النظام وضبط الطابعة الافتراضية (تعمل على ويندوز بأوامر
# النظام المدمجة بدون أي مكتبات خارجية؛ تُتجاهل بأمان على أنظمة أخرى)
# =====================================================================
def list_system_printers():
    """يرجع أسماء الطابعات المثبتة على الجهاز، أو قائمة فارغة إن تعذر الاكتشاف"""
    if sys.platform != "win32":
        return []
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-CimInstance -ClassName Win32_Printer | Select-Object -ExpandProperty Name"],
            capture_output=True, text=True, timeout=8,
            creationflags=subprocess.CREATE_NO_WINDOW if hasattr(subprocess, "CREATE_NO_WINDOW") else 0,
        )
        names = [line.strip() for line in result.stdout.splitlines() if line.strip()]
        if names:
            return names
    except Exception:
        pass
    # محاولة احتياطية بأمر wmic القديم إن فشلت PowerShell
    try:
        result = subprocess.run(["wmic", "printer", "get", "name"], capture_output=True, text=True, timeout=8)
        names = [line.strip() for line in result.stdout.splitlines() if line.strip() and line.strip() != "Name"]
        return names
    except Exception:
        return []


def set_default_printer(name):
    """يحاول ضبط الطابعة المحددة كطابعة افتراضية في نظام ويندوز (تجاهل آمن إن فشل)"""
    if sys.platform != "win32" or not name:
        return False
    try:
        subprocess.run(
            ["rundll32", "printui.dll,PrintUIEntry", "/y", "/n", name],
            capture_output=True, timeout=8,
        )
        return True
    except Exception:
        return False


# =====================================================================
# زر بزوايا دائرية حقيقية (CTkButton) - نفس واجهة الاستدعاء القديمة تماماً:
# text=, command=, style="TButton"/"Success.TButton"/"Danger.TButton"/
# "Amber.TButton"/"Secondary.TButton" - لا حاجة لتعديل أي مكان يستدعيها
# =====================================================================
class RoundedButton(ctk.CTkButton):
    _VARIANTS = {
        "TButton": lambda: (PRIMARY, PRIMARY_DARK, "white"),
        "Success.TButton": lambda: (GREEN, GREEN_DARK, "white"),
        "Danger.TButton": lambda: (RED, RED_DARK, "white"),
        "Amber.TButton": lambda: (AMBER, AMBER_DARK, "white"),
        "Secondary.TButton": lambda: (BORDER, PRIMARY_LIGHT, TEXT_DARK),
    }

    def __init__(self, master, text="", command=None, style="TButton", **kwargs):
        fill, hover, fg = self._VARIANTS.get(style, self._VARIANTS["TButton"])()
        kwargs.pop("bg", None)
        kwargs.pop("width", None)
        super().__init__(master, text=text, command=command,
                          fg_color=fill, hover_color=hover, text_color=fg,
                          corner_radius=RADIUS, font=(FONT_NAME, FONT[1]),
                          **kwargs)


# =====================================================================
# بطاقة بزوايا دائرية حقيقية (CTkFrame) لعرض أسعار العملات، الأرصدة، الملخصات
# استخدم .body (وهو tk.Frame عادي) لإضافة أي محتوى داخل البطاقة كما كان سابقاً
# =====================================================================
class RoundedCard(ctk.CTkFrame):
    def __init__(self, master, width=220, height=110, bg=None, **kwargs):
        color = bg or CARD_BG
        super().__init__(master, width=width, height=height, corner_radius=RADIUS,
                          fg_color=color, border_color=BORDER, border_width=1, **kwargs)
        self.pack_propagate(False)
        self.body = tk.Frame(self, bg=color)
        self.body.pack(fill="both", expand=True, padx=2, pady=2)


# =====================================================================
# حقل إدخال نصي: ttk.Entry الأصلي (وليس CTkEntry) - تبيّن أن CTkEntry يرسم
# النص ومؤشر الكتابة بنفسه (Canvas مخصص) وحسابه لموضع المؤشر مع النصوص
# العربية RTL غير دقيق، فتظهر الحروف الجديدة مُدرَجة في غير مكان الكتابة
# الفعلي (تتقدم أو تتأخر) عند الكتابة أو الحذف - مشكلة موثّقة في customtkinter
# نفسها. ttk.Entry الأصلي لا يعاني من هذا لأنه يعتمد فهرسة Tk الداخلية الصحيحة
# لموضع الإدراج. نفس واجهة الاستدعاء القديمة: textvariable=, font=, justify=,
# width= (بالأحرف، كما يتوقعه ttk.Entry أصلاً - بلا أي تحويل لبكسل)
# =====================================================================
class Entry(ttk.Entry):
    def __init__(self, master, width=None, justify=None, font=None, **kwargs):
        if width:
            kwargs["width"] = int(width)
        super().__init__(master, justify=justify or "right", font=font or FONT, **kwargs)


# =====================================================================
# قائمة منسدلة حديثة (CTkComboBox) - متوافقة مع نمط استدعاء ttk.Combobox القديم:
# textvariable= (تُحوَّل داخلياً لـ variable=)، values=, state=, width=, justify=
# مع دعم .current(index) و self["values"]=... لتوافق الكود القديم بدون تعديله
# =====================================================================
class Combobox(ctk.CTkComboBox):
    def __init__(self, master, textvariable=None, values=None, width=None, justify=None,
                 state="normal", font=None, **kwargs):
        px_width = max(80, int(width) * 11) if width else 170
        self._values_list = list(values) if values else []
        super().__init__(master, variable=textvariable, values=self._values_list,
                          width=px_width, justify=justify or "right", font=font or FONT,
                          state=state, corner_radius=RADIUS, fg_color=CARD_BG,
                          text_color=TEXT_DARK, border_color=BORDER,
                          button_color=PRIMARY, button_hover_color=PRIMARY_DARK,
                          dropdown_fg_color=CARD_BG, dropdown_text_color=TEXT_DARK,
                          dropdown_hover_color=PRIMARY_LIGHT, **kwargs)

    def current(self, index=None):
        if index is not None and 0 <= index < len(self._values_list):
            self.set(self._values_list[index])

    def configure(self, **kwargs):
        if "values" in kwargs:
            self._values_list = list(kwargs["values"])
        super().configure(**kwargs)

    def __setitem__(self, key, value):
        if key == "values":
            self._values_list = list(value)
            self.configure(values=self._values_list)
        else:
            self.configure(**{key: value})

    def __getitem__(self, key):
        if key == "values":
            return self._values_list
        return self.cget(key)


# =====================================================================
# مربع تحديد حديث (CTkCheckBox) - نفس واجهة استدعاء ttk.Checkbutton القديمة
# =====================================================================
class Checkbutton(ctk.CTkCheckBox):
    def __init__(self, master, text="", variable=None, **kwargs):
        super().__init__(master, text=text, variable=variable,
                          fg_color=PRIMARY, hover_color=PRIMARY_DARK,
                          text_color=TEXT_DARK, font=FONT, **kwargs)


# =====================================================================
# نافذة داخلية (Modal) تظهر كبطاقة مركزية فوق محتوى نافذة البرنامج نفسها،
# بخلفية معتِّمة تغطي بقية المحتوى، بدل نافذة ويندوز منفصلة خارجية (Chrome-style:
# كل شيء يظهر ضمن نافذة واحدة). توفّر نفس واجهة استخدام tk.Toplevel القديمة تماماً
# (title/geometry/resizable/grab_set/grab_release/destroy/winfo_screenheight)
# حتى تعمل كل نوافذ الحوار الحالية دون الحاجة لإعادة كتابة محتواها الداخلي.
# =====================================================================
OVERLAY_DIM = "#5a5a66"


class ModalDialog(tk.Frame):
    def __init__(self, master, **kwargs):
        self._host = self._find_app(master)
        overlay_parent = getattr(self._host, "tab_container", self._host)

        # طبقة معتِّمة تغطي كامل نافذة البرنامج خلف البطاقة، لمنع التفاعل مع
        # المحتوى الأصلي بصرياً دون الحاجة لـ grab نظامي يحجب التفاعل فعلياً.
        # الضغط عليها (خارج البطاقة) يُغلق النافذة - نفس سلوك "إلغاء" المتوقَّع
        # من أي نافذة حوار قابلة للإغلاق
        self._backdrop = tk.Frame(overlay_parent, bg=OVERLAY_DIM)
        self._backdrop.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._backdrop.bind("<Button-1>", lambda e: self.destroy())

        super().__init__(overlay_parent, bg=BG, highlightbackground=BORDER, highlightthickness=1)
        self.place(relx=0.5, rely=0.5, anchor="center")
        self._title_bar = None
        self._title_label = None

        self._backdrop.tkraise()
        self.tkraise()

    def _find_app(self, widget):
        w = widget
        seen = 0
        while w is not None and seen < 30:
            if isinstance(w, App):
                return w
            w = getattr(w, "master", None)
            seen += 1
        return widget.winfo_toplevel()

    def title(self, text=None):
        """محاكاة tk.Toplevel.title(): يعرض شريط عنوان داخل البطاقة نفسها (مع
        زر "✕" لإغلاق النافذة بدل زر إغلاق النظام الخارجي القديم) بدل شريط
        عنوان نظامي خارجي (لا حاجة لتعديل الاستدعاءات القديمة self.title(...))"""
        if text is None:
            return getattr(self, "_title_text", "")
        self._title_text = text
        if self._title_bar is None:
            self._title_bar = tk.Frame(self, bg=PRIMARY)
            self._title_bar.pack(fill="x", side="top")
            RoundedButton(self._title_bar, text="✕", style="Secondary.TButton",
                          command=self.destroy).pack(side="right", padx=8, pady=6)
            self._title_label = tk.Label(self._title_bar, text=text, font=FONT_BOLD,
                                          bg=PRIMARY, fg="white", pady=8)
            self._title_label.pack(side="right", fill="x", expand=True)
        else:
            self._title_label.config(text=text)

    def geometry(self, spec=None):
        """محاكاة tk.Toplevel.geometry(): تدعم صيغة WxH فقط (بدون +X+Y) لأن
        البطاقة تتمركز تلقائياً داخل نافذة البرنامج. الحجم يُضبط عبر place()
        (وليس configure) حتى يبقى winfo_reqheight() يعكس حجم المحتوى الفعلي
        لاستخدام _finalize_size لاحقاً في ضبط الحجم النهائي تلقائياً"""
        if not spec:
            return
        wh = spec.split("+")[0]
        if "x" not in wh:
            return
        try:
            w, h = int(wh.split("x")[0]), int(wh.split("x")[1])
        except ValueError:
            return
        # لا تتجاوز البطاقة مساحة نافذة البرنامج المتاحة فعلياً (مهماً عند تصغير
        # النافذة لأقل حجم مسموح، حيث قد تكون البطاقات المصمَّمة لعرض كبير أوسع
        # من المساحة الفعلية المتوفرة)
        try:
            master = self.master
            master.update_idletasks()
            max_w = max(300, master.winfo_width() - 40)
            max_h = max(200, master.winfo_height() - 40)
            w, h = min(w, max_w), min(h, max_h)
        except Exception:
            pass
        self.place_configure(width=w, height=h)

    def resizable(self, *args, **kwargs):
        pass  # البطاقة المدمجة غير قابلة للتحجيم اليدوي أصلاً

    def grab_set(self):
        self.tkraise()

    def grab_release(self):
        pass

    def destroy(self):
        try:
            self._backdrop.destroy()
        except Exception:
            pass
        super().destroy()

    def _finalize_size(self, width):
        """يضبط حجم البطاقة النهائي حسب محتواها، بحد أقصى لا يتجاوز الشاشة المتاحة.
        ملاحظة: لا تُستخدم هذه الدالة "إنقاذاً" تلقائياً بلف المحتوى داخل تمرير لاحقاً -
        تبيّن أن ذلك غير موثوق مع الجداول (Treeview) ويُنتج شاشات بيضاء فارغة. أي نافذة
        يُتوقع أن يتجاوز محتواها الشاشات الصغيرة يجب أن تُبنى بحاوية ScrollableFrame
        منذ البداية يدوياً (كما في ProfileWindow)، وليس الاعتماد على هذه الدالة لذلك."""
        self.update_idletasks()
        req_h = self.winfo_reqheight()
        avail_h = self.winfo_screenheight() - 80
        self.geometry(f"{width}x{min(req_h + 24, avail_h)}")




# (مثل تبويب التقارير الذي يحتوي على لوحة أسعار + عدة صفوف بطاقات + جدول تفصيلي)
# =====================================================================
class ScrollableFrame(ttk.Frame):
    def __init__(self, master, **kwargs):
        super().__init__(master, **kwargs)
        self.canvas = tk.Canvas(self, bg=BG, highlightthickness=0)
        self.vscroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview,
                                      style="Modern.Vertical.TScrollbar")
        self.inner = ttk.Frame(self.canvas)

        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.vscroll.set)

        self.canvas.pack(side="left", fill="both", expand=True)
        self.vscroll.pack(side="right", fill="y")

        self.canvas.bind("<Configure>", self._on_canvas_resize)
        self.canvas.bind("<Enter>", self._bind_mousewheel)
        self.canvas.bind("<Leave>", self._unbind_mousewheel)

    def _on_canvas_resize(self, event):
        self.canvas.itemconfig(self._window, width=event.width)

    def _bind_mousewheel(self, event=None):
        self.canvas.bind_all("<MouseWheel>", self._on_mousewheel)
        self.canvas.bind_all("<Button-4>", lambda e: self.canvas.yview_scroll(-2, "units"))
        self.canvas.bind_all("<Button-5>", lambda e: self.canvas.yview_scroll(2, "units"))

    def _unbind_mousewheel(self, event=None):
        self.canvas.unbind_all("<MouseWheel>")
        self.canvas.unbind_all("<Button-4>")
        self.canvas.unbind_all("<Button-5>")

    def _on_mousewheel(self, event):
        self.canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")


class DateTimePicker(ttk.Frame):
    def __init__(self, master, initial=None, show_time=True, **kwargs):
        super().__init__(master, **kwargs)
        self.show_time = show_time
        self._auto_update = initial is None  # يبقى محدَّثاً تلقائياً طالما لم يُحدَّد تاريخ صراحة ولم يتدخل المستخدم
        n = datetime.now()
        y, m, d, hh, mm = n.year, n.month, n.day, n.hour, n.minute
        if initial:
            try:
                if " " in initial:
                    d_part, t_part = initial.split(" ")
                    y, m, d = map(int, d_part.split("-"))
                    hh, mm = map(int, t_part.split(":"))
                else:
                    y, m, d = map(int, initial.split("-"))
            except Exception:
                pass
        self.year, self.month, self.day, self.hour, self.minute = y, m, d, hh, mm

        self.text_var = tk.StringVar()
        self._update_text()

        entry_width = 16 if show_time else 11
        self.entry = Entry(self, textvariable=self.text_var, font=FONT, width=entry_width,
                                justify="center", state="readonly")
        self.entry.pack(side="right")
        RoundedButton(self, text="📅", command=self.open_picker).pack(side="right", padx=(4, 0))

        # يحدّث نفسه كل ثانية ليعكس الوقت الحقيقي طالما لم يختر المستخدم تاريخاً يدوياً
        self._tick_job = None
        self.bind("<Destroy>", self._on_destroy)
        self._schedule_tick()

    def _schedule_tick(self):
        self._tick_job = self.after(1000, self._tick)

    def _tick(self):
        if self._auto_update:
            n = datetime.now()
            self.year, self.month, self.day, self.hour, self.minute = n.year, n.month, n.day, n.hour, n.minute
            self._update_text()
        self._schedule_tick()

    def _on_destroy(self, event=None):
        if event is not None and event.widget is not self:
            return
        if self._tick_job:
            try:
                self.after_cancel(self._tick_job)
            except Exception:
                pass
            self._tick_job = None

    def _update_text(self):
        if self.show_time:
            self.text_var.set(f"{self.year:04d}-{self.month:02d}-{self.day:02d} {self.hour:02d}:{self.minute:02d}")
        else:
            self.text_var.set(f"{self.year:04d}-{self.month:02d}-{self.day:02d}")

    def get(self):
        return self.text_var.get()

    def set_value(self, value):
        if not value:
            return
        try:
            if " " in value:
                d_part, t_part = value.split(" ")
                y, m, d = map(int, d_part.split("-"))
                hh, mm = map(int, t_part.split(":"))
            else:
                y, m, d = map(int, value.split("-"))
                hh, mm = self.hour, self.minute
            self.year, self.month, self.day, self.hour, self.minute = y, m, d, hh, mm
            self._auto_update = False
            self._update_text()
        except Exception:
            pass

    def open_picker(self):
        popup = tk.Toplevel(self)
        popup.title("اختيار التاريخ")
        popup.configure(bg=BG)
        popup.resizable(False, False)
        popup.grab_set()

        state = {"year": self.year, "month": self.month}

        header = ttk.Frame(popup)
        header.pack(pady=8)
        RoundedButton(header, text="◀", command=lambda: change_month(-1)).pack(side="right", padx=4)
        month_label = ttk.Label(header, text="", font=FONT_BOLD, width=16, anchor="center")
        month_label.pack(side="right", padx=4)
        RoundedButton(header, text="▶", command=lambda: change_month(1)).pack(side="right", padx=4)

        year_box_frame = ttk.Frame(popup)
        year_box_frame.pack(pady=(0, 6))
        ttk.Label(year_box_frame, text="السنة:").pack(side="right", padx=4)
        year_var = tk.StringVar(value=str(state["year"]))

        def on_year_change(choice=None):
            state["year"] = int(year_var.get())
            draw_calendar()

        year_box = Combobox(year_box_frame, textvariable=year_var, width=6, state="readonly", font=FONT,
                                 values=[str(y) for y in range(datetime.now().year - 5, datetime.now().year + 6)],
                                 command=on_year_change)
        year_box.pack(side="right", padx=4)

        grid_frame = ttk.Frame(popup)
        grid_frame.pack(padx=10, pady=4)

        def draw_calendar():
            for w in grid_frame.winfo_children():
                w.destroy()
            month_label.config(text=f"{MONTH_NAMES_AR[state['month']]} {state['year']}")
            year_var.set(str(state["year"]))
            for i, dn in enumerate(DAY_NAMES_AR):
                tk.Label(grid_frame, text=dn, font=(FONT_NAME, 11, "bold"), bg=BG, fg="#555", width=5)\
                    .grid(row=0, column=6 - i, padx=1, pady=2)
            month_days = cal_module.monthcalendar(state["year"], state["month"])
            for row_idx, week in enumerate(month_days, start=1):
                for col_idx, day in enumerate(week):
                    if day == 0:
                        continue
                    is_selected = (day == self.day and state["month"] == self.month and state["year"] == self.year)
                    btn = tk.Button(grid_frame, text=str(day), width=4,
                                     bg=PRIMARY if is_selected else "white",
                                     fg="white" if is_selected else "black",
                                     relief="flat", font=FONT,
                                     command=lambda d=day: pick_day(d))
                    btn.grid(row=row_idx, column=6 - col_idx, padx=1, pady=1)

        def change_month(delta):
            m = state["month"] + delta
            y = state["year"]
            if m > 12:
                m = 1
                y += 1
            elif m < 1:
                m = 12
                y -= 1
            state["month"], state["year"] = m, y
            draw_calendar()

        def pick_day(d):
            self.year, self.month, self.day = state["year"], state["month"], d
            self._auto_update = False
            self._update_text()
            if not self.show_time:
                popup.destroy()
            else:
                draw_calendar()

        draw_calendar()

        if self.show_time:
            time_frame = ttk.Frame(popup)
            time_frame.pack(pady=(8, 4))
            ttk.Label(time_frame, text="الوقت:").pack(side="right", padx=4)
            hour_var = tk.StringVar(value=f"{self.hour:02d}")
            minute_var = tk.StringVar(value=f"{self.minute:02d}")
            Combobox(time_frame, textvariable=hour_var, values=[f"{h:02d}" for h in range(24)],
                         width=4, state="readonly", font=FONT).pack(side="right", padx=2)
            ttk.Label(time_frame, text=":").pack(side="right")
            Combobox(time_frame, textvariable=minute_var, values=[f"{m:02d}" for m in range(0, 60, 5)],
                         width=4, state="readonly", font=FONT).pack(side="right", padx=2)

            def confirm():
                self.hour = int(hour_var.get())
                self.minute = int(minute_var.get())
                self._auto_update = False
                self._update_text()
                popup.destroy()

            RoundedButton(popup, text="تم الاختيار", command=confirm).pack(pady=(6, 4))

        def go_today():
            n2 = datetime.now()
            self.year, self.month, self.day = n2.year, n2.month, n2.day
            if self.show_time:
                self.hour, self.minute = n2.hour, n2.minute
            # زر "اليوم" بدون تعديل الوقت يدوياً يبقي الحقل حياً (يستمر بالتحديث التلقائي)
            state["year"], state["month"] = n2.year, n2.month
            draw_calendar()
            self._update_text()
            if not self.show_time:
                popup.destroy()

        RoundedButton(popup, text="اليوم", command=go_today).pack(pady=(0, 10))


# =====================================================================
# منتقي العملة - أزرار ظاهرة يُختار منها بالضغط المباشر (بدل قائمة منسدلة)، كل
# زر يعرض اسم العملة الكامل (دولار $ / دينار عراقي) بينما يُخزَّن الكود الحقيقي
# (USD/IQD) - نفس واجهة الاستخدام القديمة تماماً (get_code/set_code/pack/grid/
# configure(state=)) فلا حاجة لتعديل أي نقطة استدعاء أخرى في البرنامج
# =====================================================================
class CurrencyPicker(tk.Frame):
    def __init__(self, master, default="USD", codes=None, allow_none=False, command=None,
                 width=None, **kwargs):
        kwargs.pop("state", None)
        kwargs.pop("font", None)
        kwargs.pop("justify", None)
        super().__init__(master, bg=BG, **kwargs)
        self.allow_none = allow_none
        self.command = command
        self.codes = list(codes) if codes else list(CURRENCY_ALL_CODES)
        if allow_none:
            self.codes = ["__NONE__"] + self.codes

        self.code_to_label = {
            c: ("بدون عملة ثانية" if c == "__NONE__" else currency_symbol(c)) for c in self.codes
        }

        self._buttons = {}
        self._selected = None
        self._disabled = False
        for c in self.codes:
            btn = RoundedButton(self, text=self.code_to_label[c],
                                 command=lambda code=c: self._on_click(code))
            btn.pack(side="right", padx=(4, 0))
            self._buttons[c] = btn

        default_code = default if default else ("__NONE__" if allow_none else self.codes[0])
        self.set_code(default_code)

    def _on_click(self, code):
        if self._disabled:
            return
        self.set_code(code)
        if self.command:
            self.command(code if code != "__NONE__" else None)

    def _restyle(self):
        for c, btn in self._buttons.items():
            variant = "TButton" if c == self._selected else "Secondary.TButton"
            fill, hover, fg = RoundedButton._VARIANTS[variant]()
            btn.configure(fg_color=fill, hover_color=hover, text_color=fg)

    def get_code(self):
        return None if self._selected == "__NONE__" else self._selected

    def set_code(self, code):
        key = code if code else "__NONE__"
        if key not in self._buttons:
            key = self.codes[0]
        self._selected = key
        self._restyle()

    def set_state(self, state):
        """يفعّل/يعطّل كل أزرار الاختيار دفعة واحدة. عمداً باسم مختلف عن
        configure() القياسية: تبيّن أن استدعاء btn.configure(state=...) من
        داخل تابع اسمه configure على هذه الفئة يصطدم بخطأ داخلي غامض في
        customtkinter (سلسلة new_configure المتكررة تنتهي بـ
        TclError: unknown option "-state"), وتجنّب الاسم يتفادى المشكلة تماماً"""
        self._disabled = (state == "disabled")
        for btn in self._buttons.values():
            btn.configure(state=state)


class PersonPicker(Combobox):
    """قائمة منسدلة قابلة للبحث لاختيار شخص من جدول الأشخاص - اكتب أي جزء من
    الاسم لتصفية القائمة فوراً بدل التمرير يدوياً بحثاً عنه، ثم اختر الشخص
    المطلوب من النتائج الظاهرة"""

    def __init__(self, master, db, allow_none=False, **kwargs):
        self.db = db
        self.allow_none = allow_none
        self.id_map = {}
        self._all_names = []
        super().__init__(master, font=FONT, state="normal", **kwargs)
        self.refresh()
        entry = getattr(self, "_entry", None)
        if entry is not None:
            entry.bind("<KeyRelease>", self._on_key_release)

    def _on_key_release(self, event=None):
        if event is not None and event.keysym in (
                "Up", "Down", "Return", "Escape", "Tab", "ISO_Left_Tab"):
            return
        typed = self.get().strip()
        filtered = self._all_names if not typed else [n for n in self._all_names if typed in n]
        self.configure(values=filtered or self._all_names)
        try:
            if filtered:
                self._open_dropdown_menu()
        except Exception:
            pass

    def refresh(self):
        persons = self.db.get_persons()
        names = []
        self.id_map = {}
        if self.allow_none:
            names.append("(زبون عابر - بدون اسم)")
            self.id_map["(زبون عابر - بدون اسم)"] = None
        for p in persons:
            label = f"{p['name']}  (#{p['id']})"
            names.append(label)
            self.id_map[label] = p["id"]
        self._all_names = names
        self["values"] = names
        if names:
            self.current(0)

    def get_person_id(self):
        val = self.get().strip()
        if val in self.id_map:
            return self.id_map[val]
        # لو كتب المستخدم جزءاً من الاسم دون اختيار صف من القائمة، نحاول إيجاد
        # تطابق فريد واحد بين النتائج المطابقة لما كتبه
        matches = [k for k in self.id_map if val and val in k]
        if len(matches) == 1:
            return self.id_map[matches[0]]
        return None


def enable_copy_paste_everywhere(root):
    """يضيف قائمة نقر يمين (نسخ / لصق / قص / تحديد الكل) تلقائياً لكل حقول الإدخال
    في البرنامج (ttk.Entry وtk.Entry)، دون الحاجة لتعديل كل حقل يدوياً"""
    menu = tk.Menu(root, tearoff=0, font=FONT)

    def show_menu(event):
        widget = event.widget
        menu.delete(0, "end")
        menu.add_command(label="✂ قص", command=lambda: widget.event_generate("<<Cut>>"))
        menu.add_command(label="📋 نسخ", command=lambda: widget.event_generate("<<Copy>>"))
        menu.add_command(label="📥 لصق", command=lambda: widget.event_generate("<<Paste>>"))
        menu.add_separator()
        menu.add_command(label="🔘 تحديد الكل", command=lambda: _select_all(widget))
        try:
            menu.tk_popup(event.x_root, event.y_root)
        finally:
            menu.grab_release()

    def _select_all(widget):
        try:
            widget.select_range(0, "end")
            widget.icursor("end")
        except Exception:
            pass

    # الزر الأيمن للفأرة: Button-3 على أغلب الأنظمة
    root.bind_class("TEntry", "<Button-3>", show_menu)
    root.bind_class("Entry", "<Button-3>", show_menu)


# =====================================================================
# تمييز الصف الذي يمر عليه الفأرة في أي جدول (Treeview) بكل البرنامج - لمسة
# حديثة معتادة في تطبيقات الأعمال الاحترافية. مربوطة على مستوى الصنف (class
# bindtag) مرة واحدة فقط فتعمل تلقائياً على كل جداول البرنامج الحالية والمستقبلية
# دون الحاجة لتعديل كل جدول على حدة
# =====================================================================
def _treeview_ensure_hover_tag(tree):
    if not getattr(tree, "_hover_tag_ready", False):
        tree.tag_configure("hover", background=HOVER_ROW)
        tree._hover_tag_ready = True


def _on_treeview_motion(event):
    tree = event.widget
    if not isinstance(tree, ttk.Treeview):
        return
    row = tree.identify_row(event.y)
    prev = getattr(tree, "_hover_row", None)
    if row == prev:
        return
    _treeview_ensure_hover_tag(tree)
    if prev and tree.exists(prev):
        tags = [t for t in tree.item(prev, "tags") if t != "hover"]
        tree.item(prev, tags=tags)
    if row:
        tags = [t for t in tree.item(row, "tags") if t != "hover"]
        tree.item(row, tags=["hover"] + tags)  # hover أولاً كي يعلو على ألوان الصفوف الأخرى
    tree._hover_row = row


def _on_treeview_leave(event):
    tree = event.widget
    if not isinstance(tree, ttk.Treeview):
        return
    prev = getattr(tree, "_hover_row", None)
    if prev and tree.exists(prev):
        tags = [t for t in tree.item(prev, "tags") if t != "hover"]
        tree.item(prev, tags=tags)
    tree._hover_row = None


def setup_modern_style(root):
    """يهيئ مظهراً حديثاً وموحداً لكل عناصر ttk في البرنامج"""
    root.bind_class("Treeview", "<Motion>", _on_treeview_motion, add="+")
    root.bind_class("Treeview", "<Leave>", _on_treeview_leave, add="+")

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except Exception:
        pass

    style.configure("TFrame", background=BG)
    style.configure("TLabel", font=FONT, background=BG, foreground=TEXT_DARK)
    # إطارات التصفية: بدون حدود صلبة قديمة الطراز - فقط خلفية بطاقة ناعمة وعنوان ملوّن
    style.configure("TLabelframe", background=CARD_BG, bordercolor=BORDER, relief="flat", borderwidth=0)
    style.configure("TLabelframe.Label", background=CARD_BG, font=FONT_BOLD, foreground=PRIMARY)

    # الأزرار: تصميم مسطح Flat حديث مع حالة تفاعل عند التمرير
    style.configure("TButton", font=FONT, padding=(14, 8), relief="flat",
                     background=PRIMARY, foreground="white", borderwidth=0, focusthickness=0)
    style.map("TButton",
              background=[("active", PRIMARY_DARK), ("disabled", "#cbd5e1")],
              foreground=[("disabled", "#94a3b8")])

    style.configure("Success.TButton", background=GREEN, foreground="white")
    style.map("Success.TButton", background=[("active", GREEN_DARK)])

    style.configure("Danger.TButton", background=RED, foreground="white")
    style.map("Danger.TButton", background=[("active", RED_DARK)])

    style.configure("Secondary.TButton", background="#e2e8f0", foreground=TEXT_DARK)
    style.map("Secondary.TButton", background=[("active", "#cbd5e1")])

    style.configure("Amber.TButton", background=AMBER, foreground="white")
    style.map("Amber.TButton", background=[("active", AMBER_DARK)])

    # الجداول: تحديد ناعم بلون فاتح بدل التعبئة الصلبة الحادة، بدون خطوط شبكة قديمة
    style.configure("Treeview", font=FONT, rowheight=40, background=CARD_BG,
                     fieldbackground=CARD_BG, foreground=TEXT_DARK, borderwidth=0, relief="flat")
    style.configure("Treeview.Heading", font=FONT_BOLD, background=BG, foreground=PRIMARY,
                     relief="flat", padding=(10, 12), borderwidth=0)
    style.map("Treeview.Heading", background=[("active", PRIMARY_LIGHT)])
    style.map("Treeview",
              background=[("selected", PRIMARY_LIGHT)],
              foreground=[("selected", PRIMARY_DARK)])
    style.layout("Treeview", [("Treeview.treearea", {"sticky": "nswe"})])  # إزالة الحدود الخارجية القديمة

    # الإدخال
    style.configure("TEntry", padding=6, relief="flat", fieldbackground="white", bordercolor=BORDER)
    style.configure("TCombobox", padding=6, relief="flat", fieldbackground="white")

    # التبويبات الداخلية (نافذة ملف الشخص): شكل كبسولات حديث بدل المستطيلات الحادة
    style.configure("TNotebook", background=BG, borderwidth=0, tabmargins=(4, 6, 4, 0))
    style.configure("TNotebook.Tab", font=FONT_BOLD, padding=(20, 11), background="#e9ecf5",
                     foreground=TEXT_MUTED, borderwidth=0, focuscolor=BG)
    style.map("TNotebook.Tab",
              background=[("selected", PRIMARY)],
              foreground=[("selected", "white")],
              expand=[("selected", (1, 1, 1, 0))])

    # شريط التمرير: نحيف وحديث بدل الأسهم والإطار الرمادي القديم
    style.layout("Modern.Vertical.TScrollbar",
                 [("Vertical.Scrollbar.trough",
                   {"children": [("Vertical.Scrollbar.thumb", {"expand": 1, "sticky": "nswe"})],
                    "sticky": "ns"})])
    style.configure("Modern.Vertical.TScrollbar", background=BORDER, troughcolor=BG,
                     borderwidth=0, relief="flat", arrowsize=0, width=10)
    style.map("Modern.Vertical.TScrollbar", background=[("active", PRIMARY), ("!active", BORDER)])

    style.configure("TCheckbutton", background=BG, font=FONT, foreground=TEXT_DARK)
    style.configure("TSeparator", background=BORDER)

    return style


class Tooltip:
    """تلميح نصي صغير يظهر عند تمرير الفأرة فوق عنصر - يُستخدم مع أزرار الأيقونات
    في الشريط العلوي التي لا تحمل نصاً واضحاً بجانبها (نسخة احتياطي، طابعة...)"""

    def __init__(self, widget, text):
        self.widget = widget
        self.text = text
        self._tip = None
        widget.bind("<Enter>", self._show, add="+")
        widget.bind("<Leave>", self._hide, add="+")

    def _show(self, event=None):
        if self._tip is not None or not self.text:
            return
        x = self.widget.winfo_rootx()
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        self._tip = tk.Toplevel(self.widget)
        self._tip.wm_overrideredirect(True)
        self._tip.wm_geometry(f"+{x}+{y}")
        try:
            self._tip.attributes("-topmost", True)
        except Exception:
            pass
        tk.Label(self._tip, text=self.text, font=FONT_SMALL, bg="#1c1b1f", fg="white",
                 padx=8, pady=4).pack()

    def _hide(self, event=None):
        if self._tip is not None:
            self._tip.destroy()
            self._tip = None


class SidebarButton(tk.Frame):
    """زر تنقل حديث بأيقونة ونص، بتأثير تمرير Hover وشريط تمييز جانبي بارز
    (accent bar) للحالة النشطة بأسلوب التطبيقات الحديثة (VS Code ونحوها)"""

    def __init__(self, master, icon, label, command):
        super().__init__(master, bg=SIDEBAR_BG, cursor="hand2")
        self.command = command
        self.active = False

        self.accent = tk.Frame(self, bg=SIDEBAR_BG, width=4)
        self.accent.pack(side="right", fill="y")

        self.inner = tk.Label(self, text=f"{label}   {icon}", font=FONT_SIDEBAR, bg=SIDEBAR_BG,
                               fg=SIDEBAR_TEXT, anchor="e", padx=20, pady=13)
        self.inner.pack(fill="both", expand=True)

        for widget in (self, self.inner):
            widget.bind("<Button-1>", lambda e: self.command())
            widget.bind("<Enter>", self._on_enter)
            widget.bind("<Leave>", self._on_leave)

    def _on_enter(self, event=None):
        if not self.active:
            self.configure(bg=SIDEBAR_HOVER)
            self.inner.configure(bg=SIDEBAR_HOVER)

    def _on_leave(self, event=None):
        if not self.active:
            self.configure(bg=SIDEBAR_BG)
            self.inner.configure(bg=SIDEBAR_BG)

    def set_active(self, active):
        self.active = active
        bg = SIDEBAR_ACTIVE if active else SIDEBAR_BG
        fg = "white" if active else SIDEBAR_TEXT
        self.configure(bg=bg)
        self.inner.configure(bg=bg, fg=fg, font=(FONT_NAME, FONT_SIDEBAR[1], "bold" if active else "normal"))
        self.accent.configure(bg="white" if active else bg)


# =====================================================================
# شاشتا تفعيل/فتح تشفير قاعدة البيانات - تُعرضان أولاً قبل أي شيء آخر (حتى
# قبل شاشة تسجيل الدخول)، لأن الملف نفسه على القرص يكون مشفَّراً بالكامل ولا
# يمكن حتى قراءة جدول المستخدمين منه قبل فك التشفير بكلمة سر التشفير
# =====================================================================
class EncryptionSetupScreen(tk.Frame):
    """تُعرض مرة واحدة فقط عند تفعيل التشفير لأول مرة (سواء لبرنامج جديد بلا
    بيانات، أو لترحيل بيانات موجودة فعلاً من نسخة أقدم غير مشفَّرة). كلمة سر
    التشفير هذه حسّاسة جداً: لا وجود لأي وسيلة استرجاع بديلة إن نُسيت - بخلاف
    كلمات سر المستخدمين العادية التي لها كلمة سر رئيسية للطوارئ"""

    def __init__(self, master, on_done):
        super().__init__(master, bg=BG)
        self.on_done = on_done
        self._build()

    def _build(self):
        card = tk.Frame(self, bg=CARD_BG, highlightbackground=BORDER, highlightthickness=1)
        card.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(card, text="🔐 تفعيل تشفير البيانات", font=FONT_TITLE, bg=CARD_BG,
                 fg=TEXT_DARK).pack(pady=(28, 4), padx=50)
        tk.Label(card, text="عيّن كلمة سر تشفير قوية - ستُطلب منك في كل مرة تفتح فيها البرنامج.\n"
                             "⚠ إن نسيتها، ستُفقد كل بيانات البرنامج نهائياً ولا توجد أي وسيلة لاسترجاعها.",
                 font=FONT_SMALL, bg=CARD_BG, fg=AMBER_DARK, wraplength=380, justify="center").pack(
            pady=(0, 16), padx=50)

        self.error_label = tk.Label(card, text="", font=FONT_SMALL, bg=CARD_BG, fg=RED,
                                     wraplength=380, justify="center")
        self.error_label.pack(pady=(0, 4), padx=50)

        ttk.Label(card, text="كلمة سر التشفير:", background=CARD_BG).pack(anchor="e", padx=50)
        self.pw_var = tk.StringVar()
        Entry(card, textvariable=self.pw_var, font=FONT, justify="right", width=30, show="•").pack(
            padx=50, pady=(2, 10))

        ttk.Label(card, text="تأكيد كلمة السر:", background=CARD_BG).pack(anchor="e", padx=50)
        self.pw2_var = tk.StringVar()
        pw2_entry = Entry(card, textvariable=self.pw2_var, font=FONT, justify="right", width=30, show="•")
        pw2_entry.pack(padx=50, pady=(2, 16))
        pw2_entry.bind("<Return>", lambda e: self._submit())

        RoundedButton(card, text="✔ تفعيل التشفير والمتابعة", style="Success.TButton",
                      command=self._submit).pack(pady=(0, 28), padx=50, fill="x")

    def _submit(self):
        p1, p2 = self.pw_var.get(), self.pw2_var.get()
        if not p1:
            self.error_label.config(text="الرجاء إدخال كلمة سر التشفير")
            return
        if len(p1) < 6:
            self.error_label.config(text="كلمة السر قصيرة جداً (6 أحرف على الأقل)")
            return
        if p1 != p2:
            self.error_label.config(text="كلمتا السر غير متطابقتين")
            return
        self.on_done(p1)


class EncryptionUnlockScreen(tk.Frame):
    """تُعرض في كل مرة يُفتح فيها البرنامج بعد تفعيل التشفير - تطلب كلمة سر
    التشفير لفك تشفير الملف قبل المتابعة لشاشة تسجيل الدخول الاعتيادية"""

    def __init__(self, master, on_unlock):
        super().__init__(master, bg=BG)
        self.on_unlock = on_unlock
        self._build()

    def _build(self):
        card = tk.Frame(self, bg=CARD_BG, highlightbackground=BORDER, highlightthickness=1)
        card.place(relx=0.5, rely=0.45, anchor="center")

        tk.Label(card, text="🔐", font=(FONT_NAME, 40), bg=CARD_BG).pack(pady=(30, 4), padx=50)
        tk.Label(card, text="البيانات مشفَّرة", font=FONT_TITLE, bg=CARD_BG, fg=TEXT_DARK).pack(padx=50)
        tk.Label(card, text="أدخل كلمة سر التشفير لفتح البرنامج", font=FONT_SMALL,
                 bg=CARD_BG, fg=TEXT_MUTED).pack(pady=(0, 20))

        self.error_label = tk.Label(card, text="", font=FONT_SMALL, bg=CARD_BG, fg=RED,
                                     wraplength=320, justify="center")
        self.error_label.pack(pady=(0, 4), padx=40)

        ttk.Label(card, text="كلمة سر التشفير:", background=CARD_BG).pack(anchor="e", padx=40)
        self.pw_var = tk.StringVar()
        pw_entry = Entry(card, textvariable=self.pw_var, font=FONT, justify="right", width=26, show="•")
        pw_entry.pack(padx=40, pady=(2, 16))
        pw_entry.bind("<Return>", lambda e: self._submit())

        RoundedButton(card, text="🔓 فتح البرنامج", command=self._submit).pack(pady=(0, 28), padx=40, fill="x")

    def _submit(self):
        password = self.pw_var.get()
        if not password:
            self.error_label.config(text="الرجاء إدخال كلمة سر التشفير")
            return
        self.on_unlock(password, self._on_error)

    def _on_error(self):
        self.error_label.config(text="كلمة سر التشفير غير صحيحة")


# =====================================================================
# شاشات تسجيل الدخول وإعداد أول تشغيل - تُعرض ضمن نافذة البرنامج نفسها (وليست
# نوافذ منبثقة) قبل بناء الشريط الجانبي والتبويبات، وتبقى ظاهرة حتى ينجح الدخول
# =====================================================================
class LoginScreen(tk.Frame):
    def __init__(self, master, db, on_success):
        super().__init__(master, bg=BG)
        self.db = db
        self.on_success = on_success
        self._master_mode = False
        self._build()

    def _build(self):
        for w in self.winfo_children():
            w.destroy()

        card = tk.Frame(self, bg=CARD_BG, highlightbackground=BORDER, highlightthickness=1)
        card.place(relx=0.5, rely=0.45, anchor="center")

        tk.Label(card, text="💎", font=(FONT_NAME, 40), bg=CARD_BG).pack(pady=(30, 4), padx=50)
        tk.Label(card, text=OFFICE_NAME, font=FONT_TITLE, bg=CARD_BG, fg=TEXT_DARK).pack(padx=50)
        tk.Label(card, text="نظام إدارة الصرافة", font=FONT_SMALL, bg=CARD_BG, fg=TEXT_MUTED).pack(pady=(0, 20))

        self.error_label = tk.Label(card, text="", font=FONT_SMALL, bg=CARD_BG, fg=RED,
                                     wraplength=320, justify="center")
        self.error_label.pack(pady=(0, 4), padx=40)

        if not self._master_mode:
            ttk.Label(card, text="اسم المستخدم:", background=CARD_BG).pack(anchor="e", padx=40)
            self.username_var = tk.StringVar()
            Entry(card, textvariable=self.username_var, font=FONT, justify="right", width=26).pack(
                padx=40, pady=(2, 10))

            ttk.Label(card, text="كلمة السر:", background=CARD_BG).pack(anchor="e", padx=40)
            self.password_var = tk.StringVar()
            pw_entry = Entry(card, textvariable=self.password_var, font=FONT, justify="right",
                              width=26, show="•")
            pw_entry.pack(padx=40, pady=(2, 16))
            pw_entry.bind("<Return>", lambda e: self._login())

            RoundedButton(card, text="🔓 دخول", command=self._login).pack(pady=(0, 8), padx=40, fill="x")
            RoundedButton(card, text="استخدام كلمة السر الرئيسية للطوارئ", style="Secondary.TButton",
                          command=self._toggle_master_mode).pack(pady=(0, 24), padx=40, fill="x")
        else:
            tk.Label(card, text="🔑 وضع الطوارئ: كلمة السر الرئيسية للمدير", font=FONT_BOLD,
                     bg=CARD_BG, fg=AMBER_DARK, wraplength=320, justify="center").pack(pady=(0, 10), padx=40)
            ttk.Label(card, text="كلمة السر الرئيسية:", background=CARD_BG).pack(anchor="e", padx=40)
            self.master_password_var = tk.StringVar()
            mp_entry = Entry(card, textvariable=self.master_password_var, font=FONT, justify="right",
                              width=26, show="•")
            mp_entry.pack(padx=40, pady=(2, 16))
            mp_entry.bind("<Return>", lambda e: self._master_login())

            RoundedButton(card, text="🔓 دخول كمدير طوارئ", style="Amber.TButton",
                          command=self._master_login).pack(pady=(0, 8), padx=40, fill="x")
            RoundedButton(card, text="◀ رجوع لتسجيل الدخول العادي", style="Secondary.TButton",
                          command=self._toggle_master_mode).pack(pady=(0, 24), padx=40, fill="x")

    def _toggle_master_mode(self):
        self._master_mode = not self._master_mode
        self._build()

    def _login(self):
        username = self.username_var.get().strip()
        password = self.password_var.get()
        if not username or not password:
            self.error_label.config(text="الرجاء إدخال اسم المستخدم وكلمة السر")
            return
        user = self.db.verify_user(username, password)
        if not user:
            self.error_label.config(text="اسم المستخدم أو كلمة السر غير صحيحة، أو الحساب معطَّل")
            return
        self.on_success(dict(user))

    def _master_login(self):
        password = self.master_password_var.get()
        if not password:
            self.error_label.config(text="الرجاء إدخال كلمة السر الرئيسية")
            return
        if not self.db.verify_master_password(password):
            self.error_label.config(text="كلمة السر الرئيسية غير صحيحة")
            return
        self.on_success({"id": None, "username": "مدير طوارئ", "role": "admin", "is_active": 1})


class FirstRunSetupScreen(tk.Frame):
    """تُعرض مرة واحدة فقط عند أول تشغيل للبرنامج (أو بعد الترقية لنسخة تدعم
    حسابات المستخدمين ولا يوجد أي حساب بعد): إنشاء أول حساب مدير + تعيين
    كلمة السر الرئيسية التي تُستخدم فقط عند نسيان كلمات سر كل المستخدمين"""

    def __init__(self, master, db, on_done):
        super().__init__(master, bg=BG)
        self.db = db
        self.on_done = on_done
        self._build()

    def _build(self):
        card = tk.Frame(self, bg=CARD_BG, highlightbackground=BORDER, highlightthickness=1)
        card.place(relx=0.5, rely=0.5, anchor="center")

        tk.Label(card, text="🛠 إعداد البرنامج لأول مرة", font=FONT_TITLE, bg=CARD_BG,
                 fg=TEXT_DARK).pack(pady=(28, 4), padx=50)
        tk.Label(card, text="أنشئ أول حساب مدير، وكلمة سر رئيسية تُستخدم فقط عند نسيان كلمات سر المستخدمين",
                 font=FONT_SMALL, bg=CARD_BG, fg=TEXT_MUTED, wraplength=380, justify="center").pack(
            pady=(0, 16), padx=50)

        self.error_label = tk.Label(card, text="", font=FONT_SMALL, bg=CARD_BG, fg=RED,
                                     wraplength=380, justify="center")
        self.error_label.pack(pady=(0, 4), padx=50)

        def field(label_text, show=None):
            ttk.Label(card, text=label_text, background=CARD_BG).pack(anchor="e", padx=50)
            var = tk.StringVar()
            Entry(card, textvariable=var, font=FONT, justify="right", width=30, show=show).pack(
                padx=50, pady=(2, 10))
            return var

        tk.Label(card, text="حساب المدير الأول", font=FONT_BOLD, bg=CARD_BG,
                 fg=PRIMARY).pack(anchor="e", padx=50, pady=(4, 0))
        self.username_var = field("اسم المستخدم:")
        self.password_var = field("كلمة السر:", show="•")
        self.password2_var = field("تأكيد كلمة السر:", show="•")

        ttk.Separator(card).pack(fill="x", padx=50, pady=10)

        tk.Label(card, text="كلمة السر الرئيسية (للطوارئ فقط)", font=FONT_BOLD, bg=CARD_BG,
                 fg=AMBER_DARK).pack(anchor="e", padx=50)
        self.master_var = field("كلمة السر الرئيسية:", show="•")
        self.master2_var = field("تأكيدها:", show="•")

        RoundedButton(card, text="✔ إنشاء الحساب والبدء", style="Success.TButton",
                      command=self._submit).pack(pady=(10, 28), padx=50, fill="x")

    def _submit(self):
        username = self.username_var.get().strip()
        password = self.password_var.get()
        password2 = self.password2_var.get()
        master_pw = self.master_var.get()
        master_pw2 = self.master2_var.get()

        if not username or not password:
            self.error_label.config(text="الرجاء إدخال اسم المستخدم وكلمة السر")
            return
        if len(password) < 4:
            self.error_label.config(text="كلمة السر قصيرة جداً (4 أحرف على الأقل)")
            return
        if password != password2:
            self.error_label.config(text="كلمتا السر غير متطابقتين")
            return
        if not master_pw:
            self.error_label.config(text="الرجاء إدخال كلمة السر الرئيسية")
            return
        if master_pw != master_pw2:
            self.error_label.config(text="كلمتا السر الرئيسية غير متطابقتين")
            return
        if master_pw == password:
            self.error_label.config(text="يُفضَّل ألا تكون كلمة السر الرئيسية مطابقة لكلمة سر المدير")
            return

        try:
            user_id = self.db.create_user(username, password, role="admin")
        except ValueError as e:
            self.error_label.config(text=str(e))
            return
        except Exception:
            self.error_label.config(text="اسم المستخدم مستخدم مسبقاً، اختر اسماً آخر")
            return
        self.db.set_master_password(master_pw)
        self.on_done(dict(self.db.get_user(user_id)))


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title(f"{OFFICE_NAME} - نظام إدارة الصرافة")
        self.geometry("1280x760")
        self.minsize(1050, 640)
        self.configure(bg=BG)
        self._set_app_icon()
        setup_modern_style(self)
        enable_copy_paste_everywhere(self)

        self.db = Database()
        self.db.migrate_debts_amanat_to_operations()
        self.db.migrate_fix_pending_transfer_amounts_v2()
        self.current_user = None
        self._auth_frame = None
        self._show_auth_screen()

    def _show_auth_screen(self):
        """يعرض شاشة الإعداد الأولى (عند عدم وجود أي مستخدم بعد) أو شاشة تسجيل
        الدخول، ضمن نافذة البرنامج نفسها بدل نافذة منفصلة"""
        if self._auth_frame is not None:
            self._auth_frame.destroy()
        if not self.db.has_any_user():
            self._auth_frame = FirstRunSetupScreen(self, self.db, on_done=self._on_login_success)
        else:
            self._auth_frame = LoginScreen(self, self.db, on_success=self._on_login_success)
        self._auth_frame.pack(fill="both", expand=True)

    def _on_login_success(self, user):
        self.current_user = user
        if self._auth_frame is not None:
            self._auth_frame.destroy()
            self._auth_frame = None

        self._build_layout()
        self.show_tab("dashboard")
        self.after(400, self._check_overdue_on_startup)
        self.after(1500, self._check_auto_backup_on_startup)

    def logout(self):
        if not messagebox.askyesno("تأكيد تسجيل الخروج", "هل تريد تسجيل الخروج؟", icon="question"):
            return
        for child in list(self.winfo_children()):
            child.destroy()
        self.current_user = None
        self._show_auth_screen()

    def report_callback_exception(self, exc, val, tb):
        """يُستدعى تلقائياً من tkinter عند أي خطأ غير متوقَّع داخل أي زر/حدث في
        البرنامج بالكامل. افتراضياً tkinter يطبع الخطأ في نافذة الأوامر فقط
        ويكمل العمل بصمت - لكن نسخة exe النهائية تعمل بدون نافذة أوامر ظاهرة
        (windowed)، فكان أي خطأ يختفي تماماً دون أن يظهر للمستخدم أي شيء رغم
        فشل العملية فعلياً (مثل فشل الحفظ). الآن يظهر دائماً كرسالة خطأ واضحة"""
        import traceback
        details = "".join(traceback.format_exception(exc, val, tb))
        print(details)
        try:
            messagebox.showerror(
                "حدث خطأ غير متوقَّع",
                f"حدث خطأ أثناء تنفيذ العملية ولم تكتمل بنجاح:\n\n{val}\n\n"
                "إن تكرر هذا الخطأ، أبلغ الدعم الفني بنص الرسالة أعلاه.")
        except Exception:
            pass

    def _set_app_icon(self):
        """يضبط أيقونة نافذة البرنامج (شريط العنوان وشريط المهام) إن وُجد ملف الأيقونة"""
        try:
            ico_path = resource_path("app_icon.ico")
            if os.path.exists(ico_path):
                self.iconbitmap(ico_path)
        except Exception:
            pass  # تجاهل بأمان إن تعذر ضبط الأيقونة (مثلاً على أنظمة غير ويندوز)
        self.protocol("WM_DELETE_WINDOW", self.confirm_exit)

    def confirm_exit(self):
        if messagebox.askyesno("تأكيد الخروج", "هل تريد إغلاق البرنامج؟", icon="question"):
            try:
                self.db.close()
            except Exception:
                pass
            self.destroy()

    def _build_layout(self):
        # ---------------- الشريط الجانبي ----------------
        sidebar = tk.Frame(self, bg=SIDEBAR_BG, width=235)
        sidebar.pack(side="right", fill="y")
        sidebar.pack_propagate(False)
        self._sidebar = sidebar

        logo_frame = tk.Frame(sidebar, bg=SIDEBAR_BG)
        logo_frame.pack(fill="x", pady=(28, 18))
        tk.Label(logo_frame, text="💎", font=(FONT_NAME, 32), bg=SIDEBAR_BG, fg="white").pack()
        tk.Label(logo_frame, text=OFFICE_NAME, font=FONT_BOLD, bg=SIDEBAR_BG, fg="white",
                 wraplength=195, justify="center").pack(pady=(8, 2))
        tk.Label(logo_frame, text="نظام إدارة الصرافة", font=FONT_SMALL, bg=SIDEBAR_BG,
                 fg=SIDEBAR_TEXT).pack()

        tk.Frame(sidebar, bg=SIDEBAR_HOVER, height=1).pack(fill="x", pady=(16, 8), padx=18)

        nav_items = [
            ("dashboard", "🏠", "الرئيسية"),
            ("persons", "👥", "الأشخاص"),
            ("transfers", "💸", "الحوالات"),
            ("currency", "💱", "بيع وشراء العملات"),
            ("cars", "🚗", "بيع وشراء السيارات"),
            ("treasury", "🏦", "الخزنة"),
            ("reports", "📊", "التقارير"),
        ]
        self.nav_buttons = {}
        for key, icon, label in nav_items:
            btn = SidebarButton(sidebar, icon, label, command=lambda k=key: self.show_tab(k))
            btn.pack(fill="x", padx=10, pady=2)
            self.nav_buttons[key] = btn

        # تنبيه الحوالات المتأخرة عن التسديد
        self.overdue_transfers_badge = tk.Frame(sidebar, bg="#3a2f1f", cursor="hand2")
        self.overdue_transfers_badge_label = tk.Label(self.overdue_transfers_badge, text="", font=FONT_BOLD,
                                                        bg="#3a2f1f", fg="#fde8ca", wraplength=195,
                                                        justify="center", pady=12)
        self.overdue_transfers_badge_label.pack()
        self.overdue_transfers_badge.bind("<Button-1>", lambda e: self.show_overdue_credit_transfers())
        self.overdue_transfers_badge_label.bind("<Button-1>", lambda e: self.show_overdue_credit_transfers())

        tk.Label(sidebar, text="", bg=SIDEBAR_BG).pack(fill="both", expand=True)  # حشوة سفلية

        # ---------------- منطقة المحتوى ----------------
        content_outer = tk.Frame(self, bg=BG)
        content_outer.pack(side="right", fill="both", expand=True)
        self._content_outer = content_outer

        # ---------------- الشريط العلوي (اسم المستخدم + الإشعارات + الثيم) ----------------
        topbar = tk.Frame(content_outer, bg=TOPBAR_BG, height=58)
        topbar.pack(fill="x")
        topbar.pack_propagate(False)
        tk.Frame(content_outer, bg=BORDER, height=1).pack(fill="x")

        user_frame = tk.Frame(topbar, bg=TOPBAR_BG)
        user_frame.pack(side="right", padx=20)
        tk.Label(user_frame, text="👤", font=(FONT_NAME, 19), bg=TOPBAR_BG, fg=PRIMARY).pack(side="right")
        user_box = tk.Frame(user_frame, bg=TOPBAR_BG)
        user_box.pack(side="right", padx=(0, 8))
        user = self.current_user or {}
        role_text = "مدير" if user.get("role") == "admin" else "مستخدم"
        tk.Label(user_box, text=f"{user.get('username', '')} ({role_text})", font=FONT_BOLD,
                 bg=TOPBAR_BG, fg=TEXT_DARK).pack(anchor="e")
        tk.Label(user_box, text=OFFICE_NAME, font=FONT_SMALL, bg=TOPBAR_BG, fg=TEXT_MUTED).pack(anchor="e")

        tk.Frame(topbar, bg=BORDER, width=1).pack(side="right", fill="y", pady=14, padx=8)

        # تسجيل الخروج
        logout_frame = tk.Frame(topbar, bg=TOPBAR_BG, cursor="hand2")
        logout_frame.pack(side="right", padx=6)
        logout_label = tk.Label(logout_frame, text="🚪", font=(FONT_NAME, 19), bg=TOPBAR_BG, fg=TEXT_DARK)
        logout_label.pack(side="right")
        for w in (logout_frame, logout_label):
            w.bind("<Button-1>", lambda e: self.logout())
        Tooltip(logout_label, "تسجيل الخروج")

        # تغيير كلمة السر الخاصة بي (غير متاح لجلسة مدير الطوارئ التي لا ترتبط بحساب فعلي)
        if user.get("id") is not None:
            pw_frame = tk.Frame(topbar, bg=TOPBAR_BG, cursor="hand2")
            pw_frame.pack(side="right", padx=6)
            pw_label = tk.Label(pw_frame, text="🔑", font=(FONT_NAME, 19), bg=TOPBAR_BG, fg=TEXT_DARK)
            pw_label.pack(side="right")
            for w in (pw_frame, pw_label):
                w.bind("<Button-1>", lambda e: ChangeMyPasswordDialog(self, self.db, user["id"]))
            Tooltip(pw_label, "تغيير كلمة السر")

        # إدارة المستخدمين (للمدير فقط)
        if user.get("role") == "admin":
            users_frame = tk.Frame(topbar, bg=TOPBAR_BG, cursor="hand2")
            users_frame.pack(side="right", padx=6)
            users_label = tk.Label(users_frame, text="👥⚙", font=(FONT_NAME, 17), bg=TOPBAR_BG, fg=TEXT_DARK)
            users_label.pack(side="right")
            for w in (users_frame, users_label):
                w.bind("<Button-1>", lambda e: UserManagementDialog(self, self.db, user))
            Tooltip(users_label, "إدارة المستخدمين")

        # زر تبديل الوضع الفاتح/الداكن
        theme_icon = "🌙" if CURRENT_THEME == "light" else "☀️"
        self.theme_btn = tk.Label(topbar, text=theme_icon, font=(FONT_NAME, 19), bg=TOPBAR_BG,
                                   fg=TEXT_DARK, cursor="hand2")
        self.theme_btn.pack(side="right", padx=10)
        self.theme_btn.bind("<Button-1>", lambda e: self.toggle_theme())
        Tooltip(self.theme_btn, "تبديل الوضع الفاتح/الداكن")

        # جرس الإشعارات (الحوالات المتأخرة)
        bell_frame = tk.Frame(topbar, bg=TOPBAR_BG, cursor="hand2")
        bell_frame.pack(side="right", padx=6)
        self.bell_label = tk.Label(bell_frame, text="🔔", font=(FONT_NAME, 19), bg=TOPBAR_BG, fg=TEXT_DARK)
        self.bell_label.pack(side="right")
        self.bell_badge = tk.Label(bell_frame, text="", font=(FONT_NAME, 10, "bold"), bg=RED, fg="white")
        for w in (bell_frame, self.bell_label):
            w.bind("<Button-1>", lambda e: self.show_overdue_credit_transfers())
        Tooltip(self.bell_label, "الحوالات المتأخرة عن التسديد")

        # النسخ الاحتياطي والاستعادة
        backup_frame = tk.Frame(topbar, bg=TOPBAR_BG, cursor="hand2")
        backup_frame.pack(side="right", padx=6)
        backup_label = tk.Label(backup_frame, text="💾", font=(FONT_NAME, 19), bg=TOPBAR_BG, fg=TEXT_DARK)
        backup_label.pack(side="right")
        for w in (backup_frame, backup_label):
            w.bind("<Button-1>", lambda e: self.backup_database())
        Tooltip(backup_label, "نسخ احتياطي الآن")

        restore_frame = tk.Frame(topbar, bg=TOPBAR_BG, cursor="hand2")
        restore_frame.pack(side="right", padx=6)
        restore_label = tk.Label(restore_frame, text="📂", font=(FONT_NAME, 19), bg=TOPBAR_BG, fg=TEXT_DARK)
        restore_label.pack(side="right")
        for w in (restore_frame, restore_label):
            w.bind("<Button-1>", lambda e: self.restore_database())
        Tooltip(restore_label, "استعادة نسخة احتياطية")

        # النسخ الاحتياطي التلقائي على Google Drive
        gdrive_frame = tk.Frame(topbar, bg=TOPBAR_BG, cursor="hand2")
        gdrive_frame.pack(side="right", padx=6)
        gdrive_label = tk.Label(gdrive_frame, text="☁️", font=(FONT_NAME, 19), bg=TOPBAR_BG, fg=TEXT_DARK)
        gdrive_label.pack(side="right")
        for w in (gdrive_frame, gdrive_label):
            w.bind("<Button-1>", lambda e: self.open_gdrive_settings())
        Tooltip(gdrive_label, "إعدادات Google Drive")

        # اختيار الطابعة الافتراضية
        printer_frame = tk.Frame(topbar, bg=TOPBAR_BG, cursor="hand2")
        printer_frame.pack(side="right", padx=6)
        printer_icon = tk.Label(printer_frame, text="🖨️", font=(FONT_NAME, 19), bg=TOPBAR_BG, fg=TEXT_DARK)
        printer_icon.pack(side="right")
        for w in (printer_frame, printer_icon):
            w.bind("<Button-1>", lambda e: self.choose_printer())
        Tooltip(printer_icon, "اختيار الطابعة الافتراضية")

        # ---------------- التاريخ والساعة الحية ----------------
        self.datetime_label = tk.Label(topbar, text="", font=FONT_SMALL, bg=TOPBAR_BG, fg=TEXT_MUTED)
        self.datetime_label.pack(side="left", padx=20)
        self._tick_datetime_label()

        # ---------------- اسم المطور ----------------
        tk.Label(topbar, text=f"👨‍💻 {DEVELOPER_NAME}", font=FONT_SMALL,
                 bg=TOPBAR_BG, fg=TEXT_MUTED).pack(side="left", padx=(0, 10))

        self.tab_container = tk.Frame(content_outer, bg=BG)
        self.tab_container.pack(fill="both", expand=True)

        self.tabs = {
            "dashboard": DashboardTab(self.tab_container, self),
            "persons": PersonsTab(self.tab_container, self),
            "transfers": TransfersTab(self.tab_container, self),
            "currency": CurrencyTab(self.tab_container, self),
            "cars": CarsTab(self.tab_container, self),
            "treasury": TreasuryTab(self.tab_container, self),
            "reports": ReportsTab(self.tab_container, self),
        }
        for tab in self.tabs.values():
            tab.place(relx=0, rely=0, relwidth=1, relheight=1)

    def show_tab(self, key):
        self._current_tab_key = key
        for k, btn in self.nav_buttons.items():
            btn.set_active(k == key)
        self.tabs[key].tkraise()
        if hasattr(self.tabs[key], "refresh"):
            self.tabs[key].refresh()

    def refresh_all(self):
        self.db.recalc_all_credit_commissions()
        for tab in self.tabs.values():
            if hasattr(tab, "refresh"):
                tab.refresh()
        self.refresh_overdue_badge()

    def refresh_overdue_badge(self):
        transfers_count = len(self.db.get_overdue_credit_transfers())

        if transfers_count > 0:
            self.overdue_transfers_badge_label.config(
                text=f"⏱ يوجد {transfers_count} حوالة متأخرة التسديد\nاضغط للعرض")
            self.overdue_transfers_badge.pack(fill="x", padx=10, pady=(6, 14), side="bottom")
        else:
            self.overdue_transfers_badge.pack_forget()

        if hasattr(self, "bell_badge"):
            if transfers_count > 0:
                self.bell_badge.config(text=str(transfers_count))
                self.bell_badge.place(x=2, y=-2)
            else:
                self.bell_badge.place_forget()

    def toggle_theme(self):
        if getattr(self, "_datetime_job", None):
            try:
                self.after_cancel(self._datetime_job)
            except Exception:
                pass
        apply_theme("dark" if CURRENT_THEME == "light" else "light")
        setup_modern_style(self)
        self.configure(bg=BG)
        self._sidebar.destroy()
        self._content_outer.destroy()
        self._build_layout()
        self.show_tab(self._current_tab_key if hasattr(self, "_current_tab_key") else "persons")
        self.refresh_overdue_badge()

    def _tick_datetime_label(self):
        try:
            self.datetime_label.config(text=f"🕒 {datetime.now().strftime('%Y-%m-%d   %H:%M:%S')}")
        except tk.TclError:
            return  # النافذة أُغلقت أو أُعيد بناؤها - نوقف الجدولة هنا
        self._datetime_job = self.after(1000, self._tick_datetime_label)

    def choose_printer(self):
        PrinterSelectionDialog(self, self.db)

    def show_overdue_debts(self):
        OverdueDebtsWindow(self, self.db)

    def show_overdue_credit_transfers(self):
        OverdueCreditTransfersWindow(self, self.db)

    def backup_database(self):
        dest_dir = filedialog.askdirectory(
            title="اختر مكان حفظ النسخة الاحتياطية (مثل فلاشة USB أو مجلد آخر)")
        if not dest_dir:
            return
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        dest_path = os.path.join(dest_dir, f"sarafa_backup_{timestamp}.db")
        try:
            shutil.copy2(self.db.db_path, dest_path)
            messagebox.showinfo("تم بنجاح", f"تم حفظ النسخة الاحتياطية بنجاح في:\n{dest_path}")
        except Exception as e:
            messagebox.showerror("خطأ", f"تعذر أخذ نسخة احتياطية:\n{e}")

    def restore_database(self):
        src_path = filedialog.askopenfilename(
            title="اختر ملف النسخة الاحتياطية لاستعادتها",
            filetypes=[("قاعدة بيانات", "*.db"), ("كل الملفات", "*.*")])
        if not src_path:
            return
        if not messagebox.askyesno(
                "تأكيد الاستعادة",
                "سيتم استبدال كل البيانات الحالية بمحتوى النسخة الاحتياطية المختارة.\n"
                "هذا الإجراء لا يمكن التراجع عنه. هل أنت متأكد؟"):
            return
        try:
            with open(src_path, "rb") as fh:
                file_bytes = fh.read()
            self.db.replace_all_data(file_bytes)
            messagebox.showinfo(
                "تمت الاستعادة",
                "تمت استعادة النسخة الاحتياطية بنجاح.\nسيتم الآن إغلاق البرنامج - الرجاء إعادة تشغيله.")
            self.destroy()
        except Exception as e:
            messagebox.showerror("خطأ", f"تعذرت استعادة النسخة الاحتياطية:\n{e}")

    def _check_overdue_on_startup(self):
        self.db.recalc_all_credit_commissions()
        self.refresh_overdue_badge()

        transfers_count = len(self.db.get_overdue_credit_transfers())
        if transfers_count > 0:
            if messagebox.askyesno(
                "⏱ تنبيه: حوالات متأخرة عن التسديد",
                f"لديك {transfers_count} حوالة بالأجل تجاوزت مهلة السماح دون تسديد.\nهل تريد عرضها الآن؟"):
                self.show_overdue_credit_transfers()

    def open_gdrive_settings(self):
        GDriveSettingsDialog(self, self.db)

    def _check_auto_backup_on_startup(self):
        """يتحقق إن كان النسخ الاحتياطي التلقائي مفعّلاً وحان وقت نسخة جديدة
        (أكثر من 24 ساعة منذ آخر نسخة)، ويُنفّذها في الخلفية دون تجميد الواجهة"""
        if not GDRIVE_AVAILABLE:
            return
        if self.db.get_setting("auto_backup_enabled") != "1":
            return
        last = self.db.get_setting("last_backup_date")
        if last:
            try:
                last_dt = datetime.strptime(last, "%Y-%m-%d %H:%M:%S")
                if (datetime.now() - last_dt).total_seconds() < 24 * 3600:
                    return
            except Exception:
                pass
        self._run_auto_backup_background()

    def _run_auto_backup_background(self, manual_callback=None):
        import threading

        def worker():
            base_dir = _base_dir()
            backups_dir = os.path.join(base_dir, "backups")
            db_path = self.db.db_path
            try:
                local_path, uploaded, error = gdrive_backup.local_backup_and_upload(
                    db_path, backups_dir, base_dir)
                self.after(0, lambda: self._on_auto_backup_done(local_path, uploaded, error, manual_callback))
            except Exception as e:
                err_msg = str(e)
                self.after(0, lambda: self._on_auto_backup_done(None, False, err_msg, manual_callback))

        threading.Thread(target=worker, daemon=True).start()

    def _on_auto_backup_done(self, local_path, uploaded, error, manual_callback):
        # يعمل على الخيط الرئيسي دائماً (عبر self.after) - آمن للتعامل مع قاعدة البيانات هنا
        if local_path:
            self.db.set_setting("last_backup_date", now_str())
        if manual_callback:
            manual_callback(local_path, uploaded, error)
        elif error:
            print(f"تنبيه: فشل النسخ الاحتياطي التلقائي: {error}")

    def open_person_profile(self, person_id):
        # يُعرض ملف الشخص ضمن نفس نافذة البرنامج (فوق التبويب الحالي) بدل نافذة منبثقة منفصلة،
        # وزر "رجوع" في أعلى الملف يعيد التبويب الذي كان مفتوحاً قبل الدخول للملف
        return_to = getattr(self, "_current_tab_key", "persons")
        if getattr(self, "_profile_frame", None) is not None:
            self._profile_frame.destroy()
        self._profile_frame = ProfileWindow(self.tab_container, self.db, person_id,
                                             app=self, return_to=return_to)
        self._profile_frame.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._profile_frame.tkraise()

    def open_car_person_profile(self, car_person_id):
        # نفس أسلوب open_person_profile تماماً لكن لملف شخص السيارات
        return_to = getattr(self, "_current_tab_key", "cars")
        if getattr(self, "_profile_frame", None) is not None:
            self._profile_frame.destroy()
        self._profile_frame = CarPersonWindow(self.tab_container, self.db, car_person_id,
                                               app=self, return_to=return_to)
        self._profile_frame.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._profile_frame.tkraise()

    def open_car_detail(self, car_id):
        # نفس أسلوب open_car_person_profile لكن لملف سيارة واحدة؛ زر الرجوع
        # يعيد فتح ملف الشخص صاحب السيارة (وليس تبويباً) لذا نمرر معرفه مباشرة
        car = self.db.get_car(car_id)
        if getattr(self, "_profile_frame", None) is not None:
            self._profile_frame.destroy()
        self._profile_frame = CarDetailWindow(self.tab_container, self.db, car_id, app=self,
                                               return_to_car_person=car["car_person_id"])
        self._profile_frame.place(relx=0, rely=0, relwidth=1, relheight=1)
        self._profile_frame.tkraise()


# =====================================================================
# نافذة عرض وطباعة الديون المتأخرة عن السداد
# =====================================================================
# =====================================================================
# نافذة اختيار الطابعة الافتراضية
# =====================================================================
class GDriveSettingsDialog(ModalDialog):
    """إعدادات النسخ الاحتياطي التلقائي ورفعه إلى Google Drive: ربط الحساب،
    تفعيل/تعطيل الجدولة اليومية، ونسخة احتياطية فورية عند الطلب"""

    def __init__(self, master, db):
        super().__init__(master)
        self.db = db
        self.base_dir = _base_dir()
        self.title("☁️ النسخ الاحتياطي التلقائي على Google Drive")
        self.geometry("460x520")
        self.configure(bg=BG)
        self.resizable(False, False)

        self.status_label = tk.Label(self, font=FONT_BOLD, bg=BG, fg=TEXT_DARK,
                                      wraplength=420, justify="center")
        self.status_label.pack(pady=(18, 10), padx=20)

        self.detail_label = tk.Label(self, font=FONT_SMALL, bg=BG, fg=TEXT_MUTED,
                                      wraplength=420, justify="right")
        self.detail_label.pack(pady=(0, 14), padx=20)

        self.action_btn = RoundedButton(self, text="", style="Success.TButton", command=self._on_action)
        self.action_btn.pack(pady=(0, 10))

        self.unlink_btn = RoundedButton(self, text="🔓 إلغاء الربط بهذا الحساب", style="Danger.TButton",
                                         command=self._on_unlink)

        ttk.Separator(self).pack(fill="x", padx=20, pady=14)

        self.auto_var = tk.BooleanVar(value=(db.get_setting("auto_backup_enabled") == "1"))
        Checkbutton(self, variable=self.auto_var, text="تفعيل النسخ الاحتياطي التلقائي اليومي",
                    command=self._save_auto_setting).pack(pady=(0, 6))

        last = db.get_setting("last_backup_date")
        last_text = f"آخر نسخة احتياطية: {last}" if last else "لم تُؤخذ أي نسخة احتياطية بعد"
        self.last_backup_label = tk.Label(self, text=last_text, font=FONT_SMALL, bg=BG, fg=TEXT_MUTED)
        self.last_backup_label.pack(pady=(0, 14))

        self.now_btn = RoundedButton(self, text="💾 نسخ احتياطي الآن (محلياً + رفع تلقائي إن كان مرتبطاً)",
                                      style="TButton", command=self._backup_now)
        self.now_btn.pack(pady=(0, 10))

        self.progress_label = tk.Label(self, text="", font=FONT_SMALL, bg=BG, fg=PRIMARY)
        self.progress_label.pack()

        self._refresh_status()
        self._finalize_size(460)
        self.grab_set()

    def _refresh_status(self):
        if not GDRIVE_AVAILABLE:
            self.status_label.config(text="⚠ مكتبات Google Drive غير مثبتة", fg=RED)
            self.detail_label.config(
                text="ثبّت الحزم المطلوبة أولاً بالأمر:\n"
                     "pip install google-auth google-auth-oauthlib google-api-python-client\n"
                     "ثم أعد تشغيل البرنامج.")
            self.action_btn.pack_forget()
            self.unlink_btn.pack_forget()
            return

        if not gdrive_backup.is_configured(self.base_dir):
            self.status_label.config(text="⚠ لم يتم إعداد الربط مع Google بعد", fg=AMBER)
            self.detail_label.config(
                text="يلزم أولاً وضع ملف \"credentials.json\" بجانب البرنامج (خطوة تُعمل مرة واحدة فقط).\n"
                     "راجع ملف GOOGLE_DRIVE_SETUP.md المرفق مع البرنامج للخطوات التفصيلية الكاملة.")
            self.action_btn.pack_forget()
            self.unlink_btn.pack_forget()
        elif not gdrive_backup.is_linked(self.base_dir):
            self.status_label.config(text="🔗 جاهز للربط - لم يتم تسجيل الدخول بعد", fg=PRIMARY)
            self.detail_label.config(
                text="اضغط الزر أدناه لفتح نافذة تسجيل الدخول إلى حساب Google الخاص بك "
                     "والموافقة على السماح للبرنامج برفع نسخه الاحتياطية فقط (لا يمكنه رؤية أي ملف آخر لديك).")
            self.action_btn.configure(text="🔗 ربط حساب Google Drive الآن")
            self.action_btn.pack(pady=(0, 10))
            self.unlink_btn.pack_forget()
        else:
            self.status_label.config(text="✅ متصل بحساب Google Drive بنجاح", fg=GREEN)
            self.detail_label.config(
                text=f"النسخ الاحتياطية تُرفع تلقائياً إلى مجلد \"{gdrive_backup.BACKUP_FOLDER_NAME}\" "
                     "داخل Google Drive الخاص بحسابك.")
            self.action_btn.pack_forget()
            self.unlink_btn.pack(pady=(0, 10))

    def _on_action(self):
        self.progress_label.config(text="⏳ يُرجى إكمال تسجيل الدخول في المتصفح الذي فُتح...")
        self.action_btn.configure(state="disabled")

        import threading

        def worker():
            try:
                gdrive_backup.link_account(self.base_dir)
                self.after(0, self._on_link_done, None)
            except Exception as e:
                self.after(0, self._on_link_done, str(e))

        threading.Thread(target=worker, daemon=True).start()

    def _on_link_done(self, error):
        self.action_btn.configure(state="normal")
        if error:
            self.progress_label.config(text="")
            messagebox.showerror("تعذّر الربط", f"لم يتم الربط بحساب Google:\n{error}")
        else:
            self.progress_label.config(text="✅ تم الربط بنجاح")
            messagebox.showinfo("تم بنجاح", "تم ربط البرنامج بحساب Google Drive بنجاح.")
        self._refresh_status()

    def _on_unlink(self):
        if messagebox.askyesno("تأكيد", "هل تريد إلغاء ربط حساب Google Drive؟\n"
                                          "لن تُرفع النسخ الاحتياطية تلقائياً بعد الآن حتى تُعيد الربط."):
            gdrive_backup.unlink_account(self.base_dir)
            self._refresh_status()

    def _save_auto_setting(self):
        self.db.set_setting("auto_backup_enabled", "1" if self.auto_var.get() else "0")

    def _backup_now(self):
        self.now_btn.configure(state="disabled")
        self.progress_label.config(text="⏳ جارٍ إنشاء النسخة الاحتياطية...")
        app = self._find_app(self)
        app._run_auto_backup_background(manual_callback=self._on_manual_backup_done)

    def _on_manual_backup_done(self, local_path, uploaded, error):
        self.now_btn.configure(state="normal")
        last = self.db.get_setting("last_backup_date")
        self.last_backup_label.config(text=f"آخر نسخة احتياطية: {last}" if last else "لم تُؤخذ أي نسخة احتياطية بعد")
        if local_path:
            msg = f"تم حفظ نسخة محلية بنجاح:\n{local_path}"
            if uploaded:
                msg += "\n\n✅ وتم رفعها إلى Google Drive بنجاح."
            elif error:
                msg += f"\n\n⚠ لكن تعذّر رفعها إلى Google Drive:\n{error}"
            self.progress_label.config(text="✅ تم بنجاح")
            messagebox.showinfo("تم بنجاح", msg)
        else:
            self.progress_label.config(text="")
            messagebox.showerror("خطأ", f"تعذّر إنشاء النسخة الاحتياطية:\n{error}")


class PrinterSelectionDialog(ModalDialog):
    def __init__(self, master, db):
        super().__init__(master)
        self.db = db
        self.title("🖨️ اختيار الطابعة")
        self.geometry("420x420")
        self.configure(bg=BG)
        self.resizable(False, False)

        tk.Label(self, text="الطابعة الافتراضية", font=FONT_BOLD, bg=BG, fg=PRIMARY).pack(pady=(20, 4))
        current = self.db.get_setting("default_printer", "")
        current_text = f"الحالية: {current}" if current else "لم يتم اختيار طابعة بعد"
        self.current_label = tk.Label(self, text=current_text, font=FONT_SMALL, bg=BG, fg=TEXT_MUTED)
        self.current_label.pack(pady=(0, 14))

        list_frame = ttk.Frame(self)
        list_frame.pack(fill="both", expand=True, padx=20)
        self.listbox = tk.Listbox(list_frame, font=FONT, justify="right", activestyle="dotbox",
                                   bg=CARD_BG, fg=TEXT_DARK, selectbackground=PRIMARY, selectforeground="white")
        self.listbox.pack(fill="both", expand=True)

        self.status_label = tk.Label(self, text="", font=FONT_SMALL, bg=BG, fg=TEXT_MUTED)
        self.status_label.pack(pady=(8, 0))

        ttk.Label(self, text="أو أدخل اسم الطابعة يدوياً إن لم تظهر في القائمة:").pack(
            anchor="e", padx=20, pady=(14, 2))
        self.manual_var = tk.StringVar(value=current)
        Entry(self, textvariable=self.manual_var, font=FONT, justify="right").pack(fill="x", padx=20)

        btns = ttk.Frame(self)
        btns.pack(pady=16)
        RoundedButton(btns, text="🔄 تحديث القائمة", style="Secondary.TButton",
                      command=self.load_printers).pack(side="right", padx=4)
        RoundedButton(btns, text="💾 حفظ الاختيار", style="Success.TButton",
                      command=self.save_choice).pack(side="right", padx=4)

        self.listbox.bind("<<ListboxSelect>>", self._on_select)
        self.load_printers()
        self._finalize_size(420)
        self.grab_set()

    def load_printers(self):
        self.listbox.delete(0, "end")
        self.status_label.config(text="جاري البحث عن الطابعات المتصلة...")
        self.update_idletasks()
        printers = list_system_printers()
        self.listbox.delete(0, "end")
        if printers:
            for p in printers:
                self.listbox.insert("end", p)
            self.status_label.config(text=f"تم العثور على {len(printers)} طابعة")
        else:
            self.status_label.config(
                text="تعذّر اكتشاف الطابعات تلقائياً (طبيعي على غير ويندوز)، أدخل الاسم يدوياً أدناه")

    def _on_select(self, event=None):
        sel = self.listbox.curselection()
        if sel:
            self.manual_var.set(self.listbox.get(sel[0]))

    def save_choice(self):
        name = self.manual_var.get().strip()
        if not name:
            messagebox.showwarning("تنبيه", "الرجاء اختيار طابعة من القائمة أو كتابة اسمها")
            return
        self.db.set_setting("default_printer", name)
        ok = set_default_printer(name)
        if ok:
            messagebox.showinfo("تم الحفظ", f"تم ضبط \"{name}\" كطابعة افتراضية بنجاح.")
        else:
            messagebox.showinfo(
                "تم الحفظ",
                f"تم حفظ \"{name}\" كطابعة مفضلة في البرنامج.\n"
                "لم يتمكن البرنامج من ضبطها تلقائياً كطابعة افتراضية للنظام "
                "(قد يحتاج هذا صلاحيات إضافية) — يمكنك اختيارها يدوياً من مربع الطباعة عند كل عملية طباعة.")
        self.destroy()


class PersonsDueWindow(ModalDialog):
    """نافذة تعرض كل الأشخاص الذين عليهم مستحقات لنا (بالدولار والدينار
    العراقي)، قابلة للتصفية حسب الفترة الزمنية والطباعة - تعوّض ميزة تذكير
    "الديون المتأخرة" القديمة بما يتوافق مع نظام العمليات المبسط الجديد"""

    def __init__(self, master, db):
        super().__init__(master)
        self.db = db
        self._filter_mode = "all"
        self._sort_col = None
        self._sort_reverse = False

        self.title("💰 المستحقات لنا من الأشخاص")
        self.geometry("820x560")
        self.configure(bg=BG)

        header = tk.Label(self, text="💰 الأشخاص الذين عليهم مستحقات لنا حالياً", font=FONT_TITLE,
                           bg=PRIMARY, fg="white", pady=12)
        header.pack(fill="x")

        filter_frame = ttk.LabelFrame(self, text="🗓 تصفية حسب الفترة الزمنية")
        filter_frame.pack(fill="x", padx=12, pady=(10, 0))

        RoundedButton(filter_frame, text="📅 اليوم", style="Secondary.TButton",
                      command=self.show_today).pack(side="right", padx=6, pady=8)
        RoundedButton(filter_frame, text="↺ كل الفترة", style="Secondary.TButton",
                      command=self.show_all).pack(side="right", padx=6)

        ttk.Label(filter_frame, text="إلى تاريخ:").pack(side="right", padx=6)
        self.date_to_picker = DateTimePicker(filter_frame, show_time=False)
        self.date_to_picker.pack(side="right", padx=6)

        ttk.Label(filter_frame, text="من تاريخ:").pack(side="right", padx=6)
        self.date_from_picker = DateTimePicker(filter_frame, show_time=False)
        self.date_from_picker.pack(side="right", padx=6)

        RoundedButton(filter_frame, text="✔ تطبيق الفترة", style="Success.TButton",
                      command=self.show_range).pack(side="right", padx=10)

        top = ttk.Frame(self)
        top.pack(fill="x", padx=12, pady=8)
        RoundedButton(top, text="🖨 طباعة القائمة", style="Secondary.TButton",
                      command=self.print_list).pack(side="left")
        self.period_label = tk.Label(top, text="", font=FONT_BOLD, bg=BG, fg=PRIMARY)
        self.period_label.pack(side="right")

        self.count_label = tk.Label(self, text="", font=FONT_SMALL, bg=BG, fg=TEXT_MUTED)
        self.count_label.pack(anchor="e", padx=14)

        cols = ("person", "phone", "usd", "iqd")
        headers = {"person": "الشخص", "phone": "الهاتف",
                   "usd": "المستحق (دولار)", "iqd": "المستحق (دينار عراقي)"}
        widths = {"person": 200, "phone": 130, "usd": 170, "iqd": 190}
        self.tree = ttk.Treeview(self, columns=cols, show="headings", height=14)
        for c in cols:
            if c in ("person", "usd", "iqd"):
                self.tree.heading(c, text=headers[c], command=lambda col=c: self.sort_by(col))
            else:
                self.tree.heading(c, text=headers[c])
            self.tree.column(c, width=widths[c], anchor="center")
        self.tree["displaycolumns"] = cols[::-1]  # عرض الأعمدة من اليمين لليسار (RTL)
        self.tree.tag_configure("even", background=ROW_ALT)
        self.tree.pack(fill="both", expand=True, padx=12, pady=8)
        self.tree.bind("<Double-1>", lambda e: self._open_selected_profile())

        self.refresh()
        self._finalize_size(820)

    def show_today(self):
        self._filter_mode = "today"
        self.refresh()

    def show_all(self):
        self._filter_mode = "all"
        self.refresh()

    def show_range(self):
        self._filter_mode = "range"
        self.refresh()

    def _current_range(self):
        if self._filter_mode == "today":
            t = today()
            return f"{t} 00:00", f"{t} 23:59:59", f"اليوم ({t})"
        elif self._filter_mode == "range":
            d1 = self.date_from_picker.get() or None
            d2 = self.date_to_picker.get() or None
            d2_inclusive = f"{d2} 23:59:59" if d2 else None
            return d1, d2_inclusive, f"من {d1 or 'البداية'} إلى {d2 or 'اليوم'}"
        else:
            return None, None, "كل الفترة منذ بداية العمل"

    def refresh(self):
        date_from, date_to, period_text = self._current_range()
        self.period_label.config(text=f"📌 الفترة: {period_text}")
        self._data = self.db.get_persons_amounts_due_to_us(date_from, date_to)
        self._populate()

    def _populate(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        rows = list(self._data)
        if self._sort_col == "person":
            rows.sort(key=lambda r: r["person_name"] or "", reverse=self._sort_reverse)
        elif self._sort_col == "usd":
            rows.sort(key=lambda r: r["to_us"].get("USD", 0), reverse=self._sort_reverse)
        elif self._sort_col == "iqd":
            rows.sort(key=lambda r: r["to_us"].get("IQD", 0), reverse=self._sort_reverse)

        for idx, r in enumerate(rows):
            usd_val = r["to_us"].get("USD")
            iqd_val = r["to_us"].get("IQD")
            self.tree.insert("", "end", iid=r["person_id"], tags=("even",) if idx % 2 == 0 else (),
                              values=(r["person_name"], r["person_phone"],
                                      f"{fmt(usd_val)} $" if usd_val else "-",
                                      f"{fmt(iqd_val)} د.ع" if iqd_val else "-"))

        self.count_label.config(text=f"عدد الأشخاص الذين عليهم مستحقات: {len(rows)}")

    def sort_by(self, col):
        if self._sort_col == col:
            self._sort_reverse = not self._sort_reverse
        else:
            self._sort_col = col
            self._sort_reverse = False
        self._populate()

    def _open_selected_profile(self):
        sel = self.tree.selection()
        if not sel:
            return
        app = self._find_app(self)
        app.open_person_profile(int(sel[0]))

    def print_list(self):
        section = treeview_to_section(self.tree, "الأشخاص الذين عليهم مستحقات لنا")
        open_print_preview("المستحقات لنا من الأشخاص", [section], subtitle=self.period_label.cget("text"))


class OverdueCreditTransfersWindow(ModalDialog):
    """حوالات بالأجل تجاوزت مهلة السماح المتفق عليها دون تسديد، مع عمولة التأخير
    المحسوبة تلقائياً، مجمّعة حسب الشخص"""

    def __init__(self, master, db):
        super().__init__(master)
        self.db = db
        self.title("⚠ الحوالات المتأخرة عن التسديد")
        self.geometry("980x520")
        self.configure(bg=BG)

        header = tk.Label(self, text="⚠ حوالات بالأجل تجاوزت مهلة السماح دون تسديد (عمولة التأخير مُطبَّقة تلقائياً)",
                           font=FONT_TITLE, bg=RED, fg="white", pady=12, wraplength=940)
        header.pack(fill="x")

        top = ttk.Frame(self)
        top.pack(fill="x", padx=12, pady=8)
        RoundedButton(top, text="🖨 طباعة القائمة", style="Secondary.TButton", command=self.print_list).pack(side="left")

        cols = ("person", "phone", "count", "details")
        headers = {"person": "الشخص", "phone": "الهاتف",
                   "count": "عدد الحوالات المتأخرة", "details": "تفاصيل الحوالات المتأخرة"}
        widths = {"person": 140, "phone": 110, "count": 120, "details": 560}
        self.tree = ttk.Treeview(self, columns=cols, show="headings", height=10)
        for c in cols:
            self.tree.heading(c, text=headers[c])
            self.tree.column(c, width=widths[c], anchor="e" if c == "details" else "center")
        self.tree["displaycolumns"] = cols[::-1]  # عرض الأعمدة من اليمين لليسار (RTL)
        self.tree.tag_configure("late", background=RED_LIGHT)
        self.tree.pack(fill="both", expand=True, padx=12, pady=8)

        self.refresh()
        self._finalize_size(980)

    def refresh(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        today_date = datetime.now().date()

        grouped = {}
        order = []
        for t in self.db.get_overdue_credit_transfers():
            try:
                tdate = datetime.strptime((t["date"] or "")[:10], "%Y-%m-%d").date()
                days_late = (today_date - tdate).days - (t["grace_days"] if t["grace_days"] is not None else 3)
            except Exception:
                days_late = "-"

            pid = t["person_id"]
            if pid not in grouped:
                grouped[pid] = {"person_name": t["person_name"], "phone": t["person_phone"] or "", "lines": []}
                order.append(pid)

            line = (f"{t['type']}: {fmt(t['amount'])} {currency_symbol(t['currency'])}  "
                    f"-  تاريخ الحوالة {t['date'][:10]}  -  متأخرة {days_late} يوماً عن المهلة  "
                    f"-  عمولة التأخير المطبّقة: {fmt(t['commission'])} {currency_symbol(t['currency'])}")
            if t["destination"]:
                line += f"  -  {t['destination']}"
            grouped[pid]["lines"].append(line)

        line_height = 24
        max_lines = 1
        for pid in order:
            info = grouped[pid]
            details = "\n".join(info["lines"])
            max_lines = max(max_lines, len(info["lines"]))
            self.tree.insert("", "end", tags=("late",), values=(
                info["person_name"], info["phone"], len(info["lines"]), details))

        style = ttk.Style(self)
        style.configure("OverdueTransfers.Treeview", rowheight=line_height * max_lines)
        self.tree.configure(style="OverdueTransfers.Treeview")

    def print_list(self):
        section = treeview_to_section(self.tree, "الحوالات المتأخرة عن التسديد (مجمّعة حسب الشخص)")
        open_print_preview("الحوالات المتأخرة عن التسديد", [section])


class OverdueDebtsWindow(ModalDialog):
    def __init__(self, master, db):
        super().__init__(master)
        self.db = db
        self.title("⚠ الديون المتأخرة عن السداد")
        self.geometry("980x520")
        self.configure(bg=BG)

        header = tk.Label(self, text="⚠ الديون التي تجاوزت موعد السداد المتوقع (مجمّعة حسب الشخص)",
                           font=FONT_TITLE, bg=RED, fg="white", pady=12)
        header.pack(fill="x")

        top = ttk.Frame(self)
        top.pack(fill="x", padx=12, pady=8)
        RoundedButton(top, text="🖨 طباعة القائمة", command=self.print_list).pack(side="left")

        cols = ("person", "phone", "count", "details")
        headers = {"person": "الشخص", "phone": "الهاتف",
                   "count": "عدد الديون المتأخرة", "details": "تفاصيل الديون المتأخرة"}
        widths = {"person": 140, "phone": 110, "count": 110, "details": 560}
        self.tree = ttk.Treeview(self, columns=cols, show="headings", height=10)
        for c in cols:
            self.tree.heading(c, text=headers[c])
            self.tree.column(c, width=widths[c], anchor="e" if c == "details" else "center")
        self.tree["displaycolumns"] = cols[::-1]  # عرض الأعمدة من اليمين لليسار (RTL)
        self.tree.tag_configure("late", background=RED_LIGHT)
        self.tree.pack(fill="both", expand=True, padx=12, pady=8)

        self.refresh()

        self._finalize_size(980)

    def refresh(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        today_date = datetime.now().date()

        # تجميع كل الديون المتأخرة حسب الشخص بدل عرض كل دين في صف منفصل
        grouped = {}
        order = []
        for d in self.db.get_overdue_debts():
            remaining = d["amount"] - d["paid_amount"]
            try:
                due = datetime.strptime(d["due_date"][:10], "%Y-%m-%d").date()
                days_late = (today_date - due).days
            except Exception:
                days_late = "-"

            pid = d["person_id"]
            if pid not in grouped:
                grouped[pid] = {"person_name": d["person_name"], "phone": d["person_phone"] or "", "lines": []}
                order.append(pid)

            direction_txt = "مستحق لنا" if d["direction"] == "لنا" else "مستحق عليه"
            line = (f"{direction_txt}: {fmt(remaining)} {currency_symbol(d['currency'])} "
                    f"(الأصل {fmt(d['amount'])})  -  تاريخ السداد {d['due_date'][:10]}  "
                    f"-  متأخر {days_late} يوم")
            if d["description"]:
                line += f"  -  {d['description']}"
            grouped[pid]["lines"].append(line)

        line_height = 24
        max_lines = 1
        for pid in order:
            info = grouped[pid]
            details = "\n".join(info["lines"])
            max_lines = max(max_lines, len(info["lines"]))
            self.tree.insert("", "end", tags=("late",), values=(
                info["person_name"], info["phone"], len(info["lines"]), details))

        style = ttk.Style(self)
        style.configure("Overdue.Treeview", rowheight=line_height * max_lines)
        self.tree.configure(style="Overdue.Treeview")

    def print_list(self):
        section = treeview_to_section(self.tree, "الديون المتأخرة عن السداد (مجمّعة حسب الشخص)")
        open_print_preview("الديون المتأخرة عن السداد", [section])


# =====================================================================
# لوحة رئيسية (Dashboard): ملخص سريع لأهم أرقام العمل اليومي عند فتح البرنامج
# =====================================================================
class DashboardTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.db = app.db
        self._chart_data = []
        self._build()
        self.refresh()

    def _build(self):
        self.scroll = ScrollableFrame(self)
        self.scroll.pack(fill="both", expand=True, padx=20, pady=20)
        body = self.scroll.inner

        header = tk.Frame(body, bg=BG)
        header.pack(fill="x", pady=(0, 14))
        tk.Label(header, text=f"مرحباً بك في {OFFICE_NAME}", font=FONT_TITLE,
                 bg=BG, fg=TEXT_DARK).pack(anchor="e")
        self.date_label = tk.Label(header, font=FONT_SMALL, bg=BG, fg=TEXT_MUTED)
        self.date_label.pack(anchor="e", pady=(4, 0))

        self.kpi_row1 = ttk.Frame(body)
        self.kpi_row1.pack(fill="x", pady=(0, 10))
        self.kpi_row2 = ttk.Frame(body)
        self.kpi_row2.pack(fill="x", pady=(0, 16))

        chart_frame = ttk.LabelFrame(body, text="📈 أرباح آخر 7 أيام (بيع وشراء العملات - دينار عراقي)")
        chart_frame.pack(fill="x", pady=(0, 16))
        self.chart_canvas = tk.Canvas(chart_frame, height=170, bg=CARD_BG, highlightthickness=0)
        self.chart_canvas.pack(fill="x", padx=10, pady=10)
        self.chart_canvas.bind("<Configure>", lambda e: self._draw_chart())

        alerts_frame = ttk.LabelFrame(body, text="⚠ يحتاج انتباهك")
        alerts_frame.pack(fill="x")
        self.alerts_box = tk.Frame(alerts_frame, bg=BG)
        self.alerts_box.pack(fill="x", padx=10, pady=10)

    def _kpi_card(self, parent, title, value, color):
        card = RoundedCard(parent, width=230, height=100)
        tk.Label(card.body, text=title, font=FONT_BOLD, bg=CARD_BG, fg=TEXT_DARK,
                 wraplength=200, justify="center").pack(pady=(10, 2), padx=10)
        tk.Label(card.body, text=value, font=(FONT_NAME, 17, "bold"), bg=CARD_BG, fg=color,
                 wraplength=200, justify="center").pack(pady=(0, 8), padx=10)
        return card

    def refresh(self):
        self.date_label.config(text=datetime.now().strftime("%A %Y-%m-%d %H:%M"))

        for w in self.kpi_row1.winfo_children():
            w.destroy()
        for w in self.kpi_row2.winfo_children():
            w.destroy()

        today_str = today()
        day_from, day_to = f"{today_str} 00:00", f"{today_str} 23:59:59"

        profit_today = self.db.total_profit(day_from, day_to)
        # totals_person_operations() تُرجع {"to_us":.., "on_us":.., "net":..} - نستخدم "net" فقط هنا
        ops_today = self.db.totals_person_operations(day_from, day_to)["net"]
        n_persons = len(self.db.get_persons())
        overdue_transfers = len(self.db.get_overdue_credit_transfers())
        overdue_debts = len(self.db.get_overdue_debts())
        net_all = self.db.totals_person_operations()["net"]

        self._kpi_card(self.kpi_row1, "أرباح اليوم (بيع/شراء العملات)",
                       f"{fmt(profit_today)} د.ع", GREEN).pack(side="right", padx=8, fill="x", expand=True)
        self._kpi_card(self.kpi_row1, "صافي عمليات اليوم (قبض/سحب)",
                       fmt_currency_map(ops_today) if ops_today else "لا يوجد",
                       PRIMARY).pack(side="right", padx=8, fill="x", expand=True)
        self._kpi_card(self.kpi_row1, "عدد الأشخاص المسجلين",
                       str(n_persons), PRIMARY).pack(side="right", padx=8, fill="x", expand=True)

        self._kpi_card(self.kpi_row2, "حوالات متأخرة عن التسديد", str(overdue_transfers),
                       RED if overdue_transfers else GREEN).pack(side="right", padx=8, fill="x", expand=True)
        self._kpi_card(self.kpi_row2, "ديون متأخرة عن السداد", str(overdue_debts),
                       RED if overdue_debts else GREEN).pack(side="right", padx=8, fill="x", expand=True)
        net_color = GREEN if sum(v for v in net_all.values() if v) >= 0 else RED
        self._kpi_card(self.kpi_row2, "الصافي الكلي لحسابات الأشخاص",
                       fmt_currency_map(net_all) if net_all else "متوازن",
                       net_color).pack(side="right", padx=8, fill="x", expand=True)

        self._chart_data = []
        for i in range(6, -1, -1):
            d = (datetime.now() - timedelta(days=i)).strftime("%Y-%m-%d")
            p = self.db.total_profit(f"{d} 00:00", f"{d} 23:59:59")
            self._chart_data.append((d[5:], p))
        self._draw_chart()

        for w in self.alerts_box.winfo_children():
            w.destroy()
        alerts = []
        if overdue_transfers:
            alerts.append((f"⚠ يوجد {overdue_transfers} حوالة متأخرة عن التسديد",
                            self.app.show_overdue_credit_transfers))
        if overdue_debts:
            alerts.append((f"⚠ يوجد {overdue_debts} دين متأخر عن السداد", None))
        if not alerts:
            tk.Label(self.alerts_box, text="لا يوجد ما يحتاج انتباهاً حالياً ✅",
                     font=FONT, bg=BG, fg=GREEN).pack(anchor="e")
        else:
            for text, cmd in alerts:
                row = tk.Frame(self.alerts_box, bg=BG, cursor="hand2" if cmd else "arrow")
                row.pack(fill="x", pady=3)
                lbl = tk.Label(row, text=text, font=FONT_BOLD, bg=BG, fg=AMBER_DARK, anchor="e")
                lbl.pack(fill="x")
                if cmd:
                    row.bind("<Button-1>", lambda e, c=cmd: c())
                    lbl.bind("<Button-1>", lambda e, c=cmd: c())

    def _draw_chart(self):
        canvas = self.chart_canvas
        canvas.delete("all")
        data = self._chart_data
        if not data:
            return
        w, h = canvas.winfo_width(), canvas.winfo_height()
        if w < 10 or h < 10:
            return
        values = [v for _, v in data]
        max_val = max((abs(v) for v in values), default=0) or 1
        n = len(data)
        bar_area_w = w - 20
        bar_w = bar_area_w / (n * 1.6)
        gap = bar_w * 0.6
        x = 10 + gap / 2
        for label, val in data:
            bar_h = (abs(val) / max_val) * (h - 45)
            y0, y1 = h - 25 - bar_h, h - 25
            color = GREEN if val >= 0 else RED
            canvas.create_rectangle(x, y0, x + bar_w, y1, fill=color, outline="")
            canvas.create_text(x + bar_w / 2, h - 12, text=label, font=FONT_SMALL, fill=TEXT_MUTED)
            canvas.create_text(x + bar_w / 2, y0 - 10, text=fmt(val), font=(FONT_NAME, 9), fill=TEXT_DARK)
            x += bar_w + gap


# =====================================================================
# تبويب الأشخاص
# =====================================================================
class PersonsTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.db = app.db
        self._sort_col = None
        self._sort_reverse = False
        self._build()
        self.refresh()

    def _build(self):
        top = ttk.Frame(self)
        top.pack(fill="x", padx=10, pady=8)

        ttk.Label(top, text="بحث:").pack(side="right", padx=4)
        self.search_var = tk.StringVar()
        search_entry = Entry(top, textvariable=self.search_var, font=FONT, width=25)
        search_entry.pack(side="right", padx=4)
        search_entry.bind("<KeyRelease>", lambda e: self.refresh())

        RoundedButton(top, text="➕ إضافة شخص جديد", style="Success.TButton",
                   command=self.add_person).pack(side="left", padx=4)
        RoundedButton(top, text="✏ تعديل", style="Secondary.TButton",
                   command=self.edit_person).pack(side="left", padx=4)
        RoundedButton(top, text="🗑 حذف", style="Danger.TButton",
                   command=self.delete_person).pack(side="left", padx=4)
        RoundedButton(top, text="📂 فتح الملف الكامل", command=self.open_profile).pack(side="left", padx=4)
        RoundedButton(top, text="🖨 طباعة القائمة", style="Secondary.TButton",
                   command=self.print_list).pack(side="left", padx=4)

        top2 = ttk.Frame(self)
        top2.pack(fill="x", padx=10, pady=(0, 8))
        RoundedButton(top2, text="📥 قبض من المحدد", style="Success.TButton",
                   command=lambda: self._open_receive_disburse("receive")).pack(side="left", padx=4)
        RoundedButton(top2, text="📤 سحب للمحدد", style="Danger.TButton",
                   command=lambda: self._open_receive_disburse("disburse")).pack(side="left", padx=4)
        RoundedButton(top2, text="💰 المستحقات لنا", style="Amber.TButton",
                   command=lambda: PersonsDueWindow(self, self.db)).pack(side="left", padx=4)

        cols = ("id", "name", "phone", "notes", "created", "to_us", "on_us")
        self.tree = ttk.Treeview(self, columns=cols, show="headings", height=20)
        headers = {"id": "الرقم", "name": "الاسم", "phone": "الهاتف", "notes": "ملاحظات",
                   "created": "تاريخ الإضافة", "to_us": "الإجمالي لنا", "on_us": "الإجمالي علينا"}
        widths = {"id": 50, "name": 200, "phone": 120, "notes": 220, "created": 130, "to_us": 160, "on_us": 160}
        for c in cols:
            # الاسم وعمودا الإجمالي قابلة للترتيب بالضغط على رأس العمود؛ الباقي عرض فقط
            if c in ("name", "to_us", "on_us"):
                self.tree.heading(c, text=headers[c], command=lambda col=c: self.sort_by(col))
            else:
                self.tree.heading(c, text=headers[c])
            self.tree.column(c, width=widths[c], anchor="center")
        self.tree["displaycolumns"] = cols[::-1]  # عرض الأعمدة من اليمين لليسار (RTL)
        self.tree.pack(fill="both", expand=True, padx=10, pady=8)
        self.tree.bind("<Double-1>", lambda e: self.open_profile())
        self.tree.tag_configure("even", background=ROW_ALT)

    @staticmethod
    def _sort_value(balances):
        """قيمة رقمية واحدة قابلة للترتيب من قاموس أرصدة متعدد العملات:
        الأولوية للدولار، ثم الدينار، وإلا صفر (لتوفير ترتيب منطقي عملي رغم
        تعدد العملات الممكنة في نفس الخلية)"""
        if not balances:
            return 0
        if "USD" in balances:
            return balances["USD"]
        if "IQD" in balances:
            return balances["IQD"]
        return next(iter(balances.values()), 0)

    def refresh(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        persons = self.db.get_persons(self.search_var.get())
        balances = self.db.get_all_persons_combined_balances()

        rows = []
        for p in persons:
            b = balances.get(p["id"], {"to_us": {}, "on_us": {}})
            rows.append((p, b))

        if self._sort_col == "name":
            rows.sort(key=lambda r: r[0]["name"] or "", reverse=self._sort_reverse)
        elif self._sort_col == "to_us":
            rows.sort(key=lambda r: self._sort_value(r[1]["to_us"]), reverse=self._sort_reverse)
        elif self._sort_col == "on_us":
            rows.sort(key=lambda r: self._sort_value(r[1]["on_us"]), reverse=self._sort_reverse)

        for idx, (p, b) in enumerate(rows):
            self.tree.insert("", "end", iid=p["id"], tags=("even",) if idx % 2 == 0 else (),
                              values=(p["id"], p["name"], p["phone"] or "", p["notes"] or "", p["created_at"] or "",
                                      fmt_currency_map(b["to_us"]), fmt_currency_map(b["on_us"])))

    def sort_by(self, col):
        if self._sort_col == col:
            self._sort_reverse = not self._sort_reverse
        else:
            self._sort_col = col
            self._sort_reverse = False
        self.refresh()

    def get_selected_id(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "الرجاء اختيار شخص من القائمة أولاً")
            return None
        return int(sel[0])

    def add_person(self):
        PersonDialog(self, self.db, on_saved=self.after_change)

    def edit_person(self):
        pid = self.get_selected_id()
        if pid:
            person = self.db.get_person(pid)
            PersonDialog(self, self.db, person=person, on_saved=self.after_change)

    def delete_person(self):
        pid = self.get_selected_id()
        if pid:
            if messagebox.askyesno("تأكيد الحذف",
                                    "سيتم حذف الشخص وكل سجلاته المرتبطة (ديون، أمانات، حوالات، عمليات صرف).\nهل أنت متأكد؟"):
                self.db.delete_person(pid)
                self.after_change()

    def open_profile(self):
        pid = self.get_selected_id()
        if pid:
            self.app.open_person_profile(pid)

    def _open_receive_disburse(self, mode):
        pid = self.get_selected_id()
        if pid is None:
            return
        person = self.db.get_person(pid)
        ReceiveDisburseDialog(self, self.db, pid, person["name"], mode, on_saved=self.after_change)

    def after_change(self):
        self.refresh()
        self.app.refresh_all()

    def print_list(self):
        section = treeview_to_section(self.tree, "قائمة الأشخاص")
        open_print_preview("قائمة الأشخاص", [section])


class PersonDialog(ModalDialog):
    def __init__(self, master, db, person=None, on_saved=None):
        super().__init__(master)
        self.db = db
        self.person = person
        self.on_saved = on_saved
        self.title("تعديل شخص" if person else "إضافة شخص جديد")
        self.geometry("380x260")
        self.configure(bg=BG)
        self.resizable(False, False)

        ttk.Label(self, text="الاسم:").pack(anchor="e", padx=20, pady=(20, 2))
        self.name_var = tk.StringVar(value=person["name"] if person else "")
        Entry(self, textvariable=self.name_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="رقم الهاتف:").pack(anchor="e", padx=20, pady=(10, 2))
        self.phone_var = tk.StringVar(value=person["phone"] if person else "")
        Entry(self, textvariable=self.phone_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="ملاحظات:").pack(anchor="e", padx=20, pady=(10, 2))
        self.notes_var = tk.StringVar(value=person["notes"] if person else "")
        Entry(self, textvariable=self.notes_var, font=FONT, justify="right").pack(fill="x", padx=20)

        RoundedButton(self, text="💾 حفظ", style="Success.TButton", command=self.save).pack(pady=20)
        self._finalize_size(380)
        self.grab_set()

    def save(self):
        name = self.name_var.get().strip()
        if not name:
            messagebox.showerror("خطأ", "الاسم مطلوب")
            return

        existing = self.db.find_person_by_name(name)
        if self.person:
            # عند التعديل: تأكد ألا يتعارض الاسم الجديد مع شخص آخر غير هذا الشخص نفسه
            if existing and existing["id"] != self.person["id"]:
                messagebox.showwarning("الاسم موجود مسبقاً",
                                        f"يوجد شخص آخر مسجل بنفس الاسم \"{existing['name']}\".\n"
                                        "الرجاء اختيار اسم مختلف لتفادي الالتباس بين السجلات.")
                return
            self.db.update_person(self.person["id"], name, self.phone_var.get(), self.notes_var.get())
        else:
            # عند الإضافة: امنع إضافة نفس الاسم مرتين لتفادي الارتباك في العمل
            if existing:
                app = getattr(self.master, "app", None)
                if app and messagebox.askyesno(
                        "الاسم موجود مسبقاً",
                        f"يوجد شخص مسجل مسبقاً بنفس الاسم \"{existing['name']}\".\n"
                        "لتفادي الارتباك، لن تتم إضافته مرة أخرى.\n\n"
                        "هل تريد فتح ملفه الحالي بدلاً من ذلك؟"):
                    self.destroy()
                    app.open_person_profile(existing["id"])
                    return
                else:
                    messagebox.showinfo("لم تتم الإضافة", f"يوجد شخص بنفس الاسم \"{existing['name']}\" مسبقاً.")
                return
            self.db.add_person(name, self.phone_var.get(), self.notes_var.get())

        if self.on_saved:
            self.on_saved()
        self.destroy()


class CarPersonDialog(ModalDialog):
    """إضافة أو تعديل شخص في نظام بيع وشراء السيارات (مستقل تماماً عن نظام
    الأشخاص العام في البرنامج)"""

    def __init__(self, master, db, person=None, on_saved=None):
        super().__init__(master)
        self.db = db
        self.person = person
        self.on_saved = on_saved
        self.title("تعديل شخص (سيارات)" if person else "إضافة شخص جديد (سيارات)")
        self.geometry("380x260")
        self.configure(bg=BG)
        self.resizable(False, False)

        ttk.Label(self, text="الاسم:").pack(anchor="e", padx=20, pady=(20, 2))
        self.name_var = tk.StringVar(value=person["name"] if person else "")
        Entry(self, textvariable=self.name_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="رقم الهاتف:").pack(anchor="e", padx=20, pady=(10, 2))
        self.phone_var = tk.StringVar(value=person["phone"] if person else "")
        Entry(self, textvariable=self.phone_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="ملاحظات:").pack(anchor="e", padx=20, pady=(10, 2))
        self.notes_var = tk.StringVar(value=person["notes"] if person else "")
        Entry(self, textvariable=self.notes_var, font=FONT, justify="right").pack(fill="x", padx=20)

        RoundedButton(self, text="💾 حفظ", style="Success.TButton", command=self.save).pack(pady=20)
        self._finalize_size(380)
        self.grab_set()

    def save(self):
        name = self.name_var.get().strip()
        if not name:
            messagebox.showerror("خطأ", "الاسم مطلوب")
            return
        if self.person:
            self.db.update_car_person(self.person["id"], name, self.phone_var.get(), self.notes_var.get())
        else:
            self.db.add_car_person(name, self.phone_var.get(), self.notes_var.get())
        if self.on_saved:
            self.on_saved()
        self.destroy()


class CarOperationDialog(ModalDialog):
    """سحب أو إيداع مبلغ لشخص في نظام السيارات - عملية مستقلة واحدة، بنفس
    فكرة القبض/السحب في نظام الأشخاص العام، مع حقل اختياري لوصف السيارة"""

    def __init__(self, master, db, car_person_id, person_name, mode, on_saved=None):
        super().__init__(master)
        self.db = db
        self.car_person_id = car_person_id
        self.mode = mode  # "withdraw" = سحب (دفعنا له) / "deposit" = إيداع (دفع لنا)
        self.on_saved = on_saved

        if mode == "withdraw":
            title_text = f"🔴 سحب (دفع لـ) {person_name}"
            btn_text, btn_style = "✔ تنفيذ السحب", "Danger.TButton"
        else:
            title_text = f"🟢 إيداع (قبض من) {person_name}"
            btn_text, btn_style = "✔ تنفيذ الإيداع", "Success.TButton"

        self.title(title_text)
        self.geometry("420x480")
        self.configure(bg=BG)
        self.resizable(False, False)

        ttk.Label(self, text="العملة:").pack(anchor="e", padx=20, pady=(18, 2))
        self.currency_combo = CurrencyPicker(self, default="USD", codes=["USD", "IQD"],
                                              command=self._update_balance_label)
        self.currency_combo.pack(fill="x", padx=20)

        self.balance_label = tk.Label(self, font=FONT_BOLD, bg=BG, fg=PRIMARY, wraplength=380, justify="center")
        self.balance_label.pack(pady=(8, 4))

        ttk.Label(self, text="المبلغ:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount_var = tk.StringVar()
        Entry(self, textvariable=self.amount_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="وصف السيارة (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.car_info_var = tk.StringVar()
        Entry(self, textvariable=self.car_info_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="ملاحظات (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.desc_var = tk.StringVar()
        Entry(self, textvariable=self.desc_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(self)
        self.date_picker.pack(anchor="e", padx=20)

        RoundedButton(self, text=btn_text, style=btn_style, command=self.save).pack(pady=22)

        self._update_balance_label()
        self._finalize_size(420)
        self.grab_set()

    def _update_balance_label(self, choice=None):
        cur = self.currency_combo.get_code()
        balance = self.db.get_car_person_balance(self.car_person_id)
        to_us = balance["to_us"].get(cur, 0)
        on_us = balance["on_us"].get(cur, 0)
        self.balance_label.config(
            text=f"مستحق لنا حالياً: {fmt(to_us)} {currency_symbol(cur)}   |   "
                 f"مستحق له حالياً: {fmt(on_us)} {currency_symbol(cur)}")

    def save(self):
        try:
            amount = float(self.amount_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ صحيح")
            return
        if amount <= 0:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ أكبر من صفر")
            return

        op_type = "سحب" if self.mode == "withdraw" else "إيداع"
        currency = self.currency_combo.get_code()
        self.db.add_car_operation(self.car_person_id, op_type, currency, amount,
                                   self.car_info_var.get(), self.desc_var.get(),
                                   self.date_picker.get() or now_str())
        if self.on_saved:
            self.on_saved()
        self.destroy()


class EditCarOperationDialog(ModalDialog):
    """تعديل عملية سحب/إيداع سيارات موجودة (للتصحيح)"""

    def __init__(self, master, db, op_row, on_saved=None):
        super().__init__(master)
        self.db = db
        self.op_row = op_row
        self.on_saved = on_saved
        self.title(f"✏ تعديل عملية {op_row['type']} #{op_row['id']}")
        self.geometry("420x480")
        self.configure(bg=BG)
        self.resizable(False, False)

        ttk.Label(self, text="النوع:").pack(anchor="e", padx=20, pady=(18, 2))
        self.type_var = tk.StringVar(value=op_row["type"])
        Combobox(self, textvariable=self.type_var, values=["سحب", "إيداع"], state="readonly",
                 font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="العملة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.currency_combo = CurrencyPicker(self, default=op_row["currency"], codes=["USD", "IQD"])
        self.currency_combo.pack(fill="x", padx=20)

        ttk.Label(self, text="المبلغ:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount_var = tk.StringVar(value=str(op_row["amount"]))
        Entry(self, textvariable=self.amount_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="وصف السيارة (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.car_info_var = tk.StringVar(value=op_row["car_info"] or "")
        Entry(self, textvariable=self.car_info_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="ملاحظات (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.desc_var = tk.StringVar(value=op_row["description"] or "")
        Entry(self, textvariable=self.desc_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(self, initial=op_row["date"])
        self.date_picker.pack(anchor="e", padx=20)

        RoundedButton(self, text="💾 حفظ التعديلات", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(420)
        self.grab_set()

    def save(self):
        try:
            amount = float(self.amount_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ صحيح")
            return
        if amount <= 0:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ أكبر من صفر")
            return
        self.db.update_car_operation(self.op_row["id"], self.type_var.get(), self.currency_combo.get_code(),
                                      amount, self.car_info_var.get(), self.desc_var.get(),
                                      self.date_picker.get() or now_str())
        if self.on_saved:
            self.on_saved()
        self.destroy()


CAR_STATUSES = ["قيد الشراء", "قيد الإصلاح", "للبيع", "تم البيع"]
CAR_TX_TYPES = {"purchase": "تمويل_شراء", "repair": "تمويل_إصلاح", "return": "إرجاع"}
CAR_TX_LABELS = {"تمويل_شراء": "تمويل شراء", "تمويل_إصلاح": "تمويل إصلاح", "إرجاع": "إرجاع مبلغ"}


class CarDialog(ModalDialog):
    """إضافة أو تعديل سيارة كسجل مستقل تحت شخص في نظام السيارات: بيانات الشراء
    الكلية، حالة السيارة، وبيانات البيع ونسبة/مبلغ ربحنا المتفق عليه عند البيع"""

    def __init__(self, master, db, car_person_id, person_name, car=None, on_saved=None):
        super().__init__(master)
        self.db = db
        self.car_person_id = car_person_id
        self.car = car
        self.on_saved = on_saved
        self.title(f"✏ تعديل سيارة - {person_name}" if car else f"➕ إضافة سيارة جديدة - {person_name}")
        self.geometry("440x720")
        self.configure(bg=BG)
        self.resizable(False, False)

        self.scroll = ScrollableFrame(self)
        self.scroll.pack(fill="both", expand=True)
        body = self.scroll.inner

        ttk.Label(body, text="وصف السيارة (نوع/موديل/رقم):").pack(anchor="e", padx=20, pady=(18, 2))
        self.info_var = tk.StringVar(value=car["car_info"] if car else "")
        Entry(body, textvariable=self.info_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(body, text="الحالة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.status_var = tk.StringVar(value=car["status"] if car else CAR_STATUSES[0])
        Combobox(body, textvariable=self.status_var, values=CAR_STATUSES, state="readonly",
                 font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(body, text="العملة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.currency_combo = CurrencyPicker(body, default=car["currency"] if car else "USD",
                                              codes=["USD", "IQD"])
        self.currency_combo.pack(fill="x", padx=20)

        ttk.Label(body, text="ثمن الشراء الكلي (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.purchase_price_var = tk.StringVar(
            value=str(car["total_purchase_price"]) if car and car["total_purchase_price"] is not None else "")
        Entry(body, textvariable=self.purchase_price_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(body, text="تاريخ الشراء:").pack(anchor="e", padx=20, pady=(10, 2))
        self.purchase_date_picker = DateTimePicker(body, initial=(car["purchase_date"] if car else None),
                                                     show_time=False)
        self.purchase_date_picker.pack(anchor="e", padx=20)

        ttk.Label(body, text="نسبة ربحنا المتفقة % (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.profit_percent_var = tk.StringVar(
            value=str(car["profit_share_percent"]) if car and car["profit_share_percent"] is not None else "")
        Entry(body, textvariable=self.profit_percent_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(body, text="أو مبلغ ربح ثابت متفق عليه (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.profit_amount_var = tk.StringVar(
            value=str(car["profit_share_amount"]) if car and car["profit_share_amount"] is not None else "")
        Entry(body, textvariable=self.profit_amount_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(body, text="ثمن البيع الفعلي (يُملأ عند البيع):").pack(anchor="e", padx=20, pady=(10, 2))
        self.sale_price_var = tk.StringVar(
            value=str(car["sale_price"]) if car and car["sale_price"] is not None else "")
        Entry(body, textvariable=self.sale_price_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(body, text="تاريخ البيع:").pack(anchor="e", padx=20, pady=(10, 2))
        self.sale_date_picker = DateTimePicker(body, initial=(car["sale_date"] if car and car["sale_date"] else None),
                                                show_time=False)
        self.sale_date_picker.pack(anchor="e", padx=20)

        ttk.Label(body, text="ملاحظات (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.notes_var = tk.StringVar(value=car["notes"] if car and car["notes"] else "")
        Entry(body, textvariable=self.notes_var, font=FONT, justify="right").pack(fill="x", padx=20)

        RoundedButton(body, text="💾 حفظ", style="Success.TButton", command=self.save).pack(pady=20)
        self._finalize_size(440)
        self.grab_set()

    @staticmethod
    def _parse_optional_float(s):
        s = (s or "").strip()
        if not s:
            return None
        return float(s)

    def save(self):
        info = self.info_var.get().strip()
        if not info:
            messagebox.showerror("خطأ", "وصف السيارة مطلوب")
            return
        try:
            total_purchase_price = self._parse_optional_float(self.purchase_price_var.get())
            sale_price = self._parse_optional_float(self.sale_price_var.get())
            profit_percent = self._parse_optional_float(self.profit_percent_var.get())
            profit_amount = self._parse_optional_float(self.profit_amount_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال أرقام صحيحة في حقول المبالغ/النسبة")
            return

        currency = self.currency_combo.get_code()
        status = self.status_var.get()
        purchase_date = self.purchase_date_picker.get() or None
        sale_date = self.sale_date_picker.get() if sale_price is not None else None

        if self.car:
            self.db.update_car(self.car["id"], info, status, currency, total_purchase_price, sale_price,
                                profit_percent, profit_amount, purchase_date, sale_date, self.notes_var.get())
        else:
            car_id = self.db.add_car(self.car_person_id, info, currency, total_purchase_price,
                                      purchase_date, status, self.notes_var.get())
            if sale_price is not None or profit_percent or profit_amount:
                self.db.update_car(car_id, info, status, currency, total_purchase_price, sale_price,
                                    profit_percent, profit_amount, purchase_date, sale_date, self.notes_var.get())
        if self.on_saved:
            self.on_saved()
        self.destroy()


class CarTransactionDialog(ModalDialog):
    """تسجيل حركة مالية على سيارة محددة: تمويل شراء / تمويل إصلاح (دفعنا نحن)
    أو إرجاع مبلغ (الشخص أعاد لنا جزءاً أو كامل المبلغ، عادة بعد البيع)"""

    def __init__(self, master, db, car, mode, on_saved=None):
        super().__init__(master)
        self.db = db
        self.car = car
        self.mode = mode  # "purchase" / "repair" / "return"
        self.on_saved = on_saved

        titles = {"purchase": ("🔴 تمويل شراء السيارة", "Danger.TButton", "✔ تنفيذ التمويل"),
                  "repair": ("🟠 تمويل إصلاح/تعديل", "Amber.TButton", "✔ تنفيذ التمويل"),
                  "return": ("🟢 تسجيل إرجاع مبلغ", "Success.TButton", "✔ تنفيذ الإرجاع")}
        title_text, btn_style, btn_text = titles[mode]
        self.title(f"{title_text} - {car['car_info']}")
        self.geometry("420x420")
        self.configure(bg=BG)
        self.resizable(False, False)

        ttk.Label(self, text="العملة:").pack(anchor="e", padx=20, pady=(18, 2))
        self.currency_combo = CurrencyPicker(self, default=car["currency"], codes=["USD", "IQD"])
        self.currency_combo.pack(fill="x", padx=20)

        ttk.Label(self, text="المبلغ:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount_var = tk.StringVar()
        Entry(self, textvariable=self.amount_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="ملاحظات (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.note_var = tk.StringVar()
        Entry(self, textvariable=self.note_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(self)
        self.date_picker.pack(anchor="e", padx=20)

        RoundedButton(self, text=btn_text, style=btn_style, command=self.save).pack(pady=22)
        self._finalize_size(420)
        self.grab_set()

    def save(self):
        try:
            amount = float(self.amount_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ صحيح")
            return
        if amount <= 0:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ أكبر من صفر")
            return
        tx_type = CAR_TX_TYPES[self.mode]
        self.db.add_car_transaction(self.car["id"], tx_type, amount, self.currency_combo.get_code(),
                                     self.date_picker.get() or now_str(), self.note_var.get())
        if self.on_saved:
            self.on_saved()
        self.destroy()


class EditCarTransactionDialog(ModalDialog):
    """تعديل حركة مالية موجودة على سيارة (للتصحيح)"""

    def __init__(self, master, db, tx_row, on_saved=None):
        super().__init__(master)
        self.db = db
        self.tx_row = tx_row
        self.on_saved = on_saved
        self.title(f"✏ تعديل حركة #{tx_row['id']}")
        self.geometry("420x440")
        self.configure(bg=BG)
        self.resizable(False, False)

        ttk.Label(self, text="النوع:").pack(anchor="e", padx=20, pady=(18, 2))
        self.type_var = tk.StringVar(value=tx_row["type"])
        Combobox(self, textvariable=self.type_var, values=list(CAR_TX_TYPES.values()), state="readonly",
                 font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="العملة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.currency_combo = CurrencyPicker(self, default=tx_row["currency"], codes=["USD", "IQD"])
        self.currency_combo.pack(fill="x", padx=20)

        ttk.Label(self, text="المبلغ:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount_var = tk.StringVar(value=str(tx_row["amount"]))
        Entry(self, textvariable=self.amount_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="ملاحظات (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.note_var = tk.StringVar(value=tx_row["note"] or "")
        Entry(self, textvariable=self.note_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(self, initial=tx_row["date"])
        self.date_picker.pack(anchor="e", padx=20)

        RoundedButton(self, text="💾 حفظ التعديلات", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(420)
        self.grab_set()

    def save(self):
        try:
            amount = float(self.amount_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ صحيح")
            return
        if amount <= 0:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ أكبر من صفر")
            return
        self.db.update_car_transaction(self.tx_row["id"], self.type_var.get(), amount,
                                        self.currency_combo.get_code(), self.date_picker.get() or now_str(),
                                        self.note_var.get())
        if self.on_saved:
            self.on_saved()
        self.destroy()


class CarPersonWindow(tk.Frame):
    """ملف شخص في نظام بيع وشراء السيارات: بطاقات الرصيد، أزرار سحب/إيداع،
    وميزان جارٍ حي (رصيد متراكم بعد كل عملية) بنفس أسلوب ملف الشخص العام.
    يُعرض كإطار مدمج ضمن نافذة البرنامج نفسها (بنفس أسلوب ProfileWindow) مع
    زر "رجوع" بدل نافذة منبثقة منفصلة."""

    def __init__(self, master, db, car_person_id, app=None, return_to=None):
        super().__init__(master, bg=BG)
        self.db = db
        self.car_person_id = car_person_id
        self.app = app or master
        self.return_to = return_to
        self.person = db.get_car_person(car_person_id)
        self.ledger_currency = "USD"
        self._ledger_currency_initialized = False

        self.scroll = ScrollableFrame(self)
        self.scroll.pack(fill="both", expand=True)
        body = self.scroll.inner

        header_bar = tk.Frame(body, bg=PRIMARY)
        header_bar.pack(fill="x")
        RoundedButton(header_bar, text="◀ رجوع", style="Secondary.TButton",
                      command=self.close).pack(side="right", padx=12, pady=8)
        self.header = tk.Label(header_bar, text=f"🚗 {self.person['name']}   |   {self.person['phone'] or ''}",
                                font=FONT_TITLE, bg=PRIMARY, fg="white", pady=10)
        self.header.pack(side="right", fill="x", expand=True)

        self.cards_frame = ttk.Frame(body)
        self.cards_frame.pack(fill="x", padx=15, pady=12)

        cars_section = ttk.LabelFrame(body, text="🚘 سيارات هذا الشخص (سجل مستقل لكل سيارة)")
        cars_section.pack(fill="both", padx=15, pady=(0, 12))

        cars_toolbar = ttk.Frame(cars_section)
        cars_toolbar.pack(fill="x", padx=8, pady=6)
        RoundedButton(cars_toolbar, text="➕ إضافة سيارة", style="Success.TButton",
                      command=self._add_car).pack(side="right", padx=4)
        RoundedButton(cars_toolbar, text="✏ تعديل بيانات السيارة", style="Secondary.TButton",
                      command=self._edit_selected_car).pack(side="right", padx=4)
        RoundedButton(cars_toolbar, text="🗑 حذف السيارة", style="Danger.TButton",
                      command=self._delete_selected_car).pack(side="right", padx=4)
        RoundedButton(cars_toolbar, text="📂 فتح تفاصيل السيارة", command=self._open_selected_car).pack(side="right", padx=4)

        car_cols = ("id", "car_info", "status", "purchase_price", "sale_price", "balance")
        car_headers = {"id": "الرقم", "car_info": "السيارة", "status": "الحالة",
                       "purchase_price": "ثمن الشراء", "sale_price": "ثمن البيع", "balance": "المتبقي"}
        car_widths = {"id": 40, "car_info": 200, "status": 100, "purchase_price": 110,
                      "sale_price": 110, "balance": 160}
        self.cars_tree = ttk.Treeview(cars_section, columns=car_cols, show="headings", height=6)
        for c in car_cols:
            self.cars_tree.heading(c, text=car_headers[c])
            self.cars_tree.column(c, width=car_widths[c], anchor="center")
        self.cars_tree["displaycolumns"] = car_cols[::-1]
        self.cars_tree.tag_configure("even", background=ROW_ALT)
        self.cars_tree.pack(fill="x", padx=8, pady=(0, 8))
        self.cars_tree.bind("<Double-1>", lambda e: self._open_selected_car())

        ops_section = ttk.LabelFrame(body, text="📒 عمليات عامة (سحب/إيداع مباشر بدون سيارة محددة)")
        ops_section.pack(fill="both", padx=15, pady=(0, 12))

        toolbar = ttk.Frame(ops_section)
        toolbar.pack(fill="x", padx=8, pady=(6, 8))
        RoundedButton(toolbar, text="🔴 سحب (دفع له)", style="Danger.TButton",
                      command=lambda: CarOperationDialog(
                          self, self.db, self.car_person_id, self.person["name"], "withdraw",
                          on_saved=self.refresh_data)).pack(side="right", padx=4)
        RoundedButton(toolbar, text="🟢 إيداع (قبض منه)", style="Success.TButton",
                      command=lambda: CarOperationDialog(
                          self, self.db, self.car_person_id, self.person["name"], "deposit",
                          on_saved=self.refresh_data)).pack(side="right", padx=4)
        RoundedButton(toolbar, text="✏ تعديل عملية", style="Secondary.TButton",
                      command=self._edit_selected_operation).pack(side="right", padx=4)
        RoundedButton(toolbar, text="🗑 حذف عملية", style="Danger.TButton",
                      command=self._delete_selected_operation).pack(side="right", padx=4)
        RoundedButton(toolbar, text="🖨 طباعة كشف حساب", style="Amber.TButton",
                      command=self.print_ledger).pack(side="right", padx=4)

        ledger_header = ttk.Frame(ops_section)
        ledger_header.pack(fill="x", padx=15, pady=(4, 0))
        ttk.Label(ledger_header, text="عرض عملة:").pack(side="left", padx=(0, 4))
        self.ledger_currency_picker = CurrencyPicker(ledger_header, default=self.ledger_currency,
                                                       codes=["USD", "IQD"],
                                                       command=self._on_ledger_currency_change)
        self.ledger_currency_picker.pack(side="left", padx=4)

        cols = ("seq", "date", "time", "type", "debit", "credit", "balance", "car_info", "description")
        headers = {"seq": "م", "date": "التاريخ", "time": "الوقت", "type": "الحركة",
                   "debit": "عليه", "credit": "له", "balance": "الرصيد",
                   "car_info": "السيارة", "description": "ملاحظات"}
        widths = {"seq": 40, "date": 95, "time": 70, "type": 60, "debit": 100,
                  "credit": 100, "balance": 130, "car_info": 140, "description": 150}
        tree = ttk.Treeview(ops_section, columns=cols, show="headings", height=10)
        for c in cols:
            tree.heading(c, text=headers[c])
            tree.column(c, width=widths[c], anchor="center")
        tree["displaycolumns"] = cols[::-1]
        tree.tag_configure("even", background=ROW_ALT)
        tree.tag_configure("سحب", background=RED_LIGHT)
        tree.tag_configure("إيداع", background=GREEN_LIGHT)
        tree.pack(fill="both", expand=True, padx=8, pady=(0, 8))
        self.tree = tree

        self.refresh_data()

    def close(self):
        """يغلق ملف الشخص ويعيد عرض التبويب الذي كان مفتوحاً قبله"""
        return_to = self.return_to
        app = self.app
        if app is not None and getattr(app, "_profile_frame", None) is self:
            app._profile_frame = None
        self.destroy()
        if app is not None and return_to:
            app.show_tab(return_to)

    def _on_ledger_currency_change(self, choice=None):
        self.ledger_currency = self.ledger_currency_picker.get_code()
        self._refresh_ledger()

    def refresh_data(self):
        self.balance = self.db.get_car_person_combined_balance(self.car_person_id)
        self.operations = self.db.get_car_operations(self.car_person_id)
        self.cars = self.db.get_cars(self.car_person_id)
        self._refresh_cards()
        self._refresh_cars_list()
        self._refresh_ledger()
        if hasattr(self.app, "refresh_all"):
            self.app.refresh_all()

    def _refresh_cars_list(self):
        for i in self.cars_tree.get_children():
            self.cars_tree.delete(i)
        for idx, car in enumerate(self.cars):
            fin = self.db.get_car_financials(car["id"])
            cur_sym = currency_symbol(car["currency"])
            purchase_price = (f"{fmt(car['total_purchase_price'])} {cur_sym}"
                               if car["total_purchase_price"] is not None else "-")
            sale_price = f"{fmt(car['sale_price'])} {cur_sym}" if car["sale_price"] is not None else "-"
            b = fin["balance"]
            if b["to_us"]:
                balance_text = f"{fmt_currency_map(b['to_us'])} (لنا)"
            elif b["on_us"]:
                balance_text = f"{fmt_currency_map(b['on_us'])} (له)"
            else:
                balance_text = "متوازن"
            self.cars_tree.insert("", "end", iid=car["id"], tags=("even",) if idx % 2 == 0 else (),
                                   values=(car["id"], car["car_info"], car["status"], purchase_price,
                                           sale_price, balance_text))

    def _get_selected_car_id(self):
        sel = self.cars_tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر سيارة من القائمة أولاً")
            return None
        return int(sel[0])

    def _add_car(self):
        CarDialog(self, self.db, self.car_person_id, self.person["name"], on_saved=self.refresh_data)

    def _edit_selected_car(self):
        cid = self._get_selected_car_id()
        if cid is None:
            return
        car = self.db.get_car(cid)
        CarDialog(self, self.db, self.car_person_id, self.person["name"], car=car, on_saved=self.refresh_data)

    def _delete_selected_car(self):
        cid = self._get_selected_car_id()
        if cid is None:
            return
        if messagebox.askyesno("تأكيد", "سيتم حذف السيارة وكل حركاتها المالية المسجَّلة.\nهل أنت متأكد؟"):
            self.db.delete_car(cid)
            self.refresh_data()

    def _open_selected_car(self):
        cid = self._get_selected_car_id()
        if cid is None:
            return
        self.app.open_car_detail(cid)

    def _refresh_cards(self):
        for w in self.cards_frame.winfo_children():
            w.destroy()
        b = self.balance

        def card(title, value, color):
            c = RoundedCard(self.cards_frame, width=270, height=100)
            tk.Label(c.body, text=title, font=FONT_BOLD, bg=CARD_BG, fg=TEXT_DARK,
                     wraplength=240, justify="center").pack(pady=(8, 2), padx=12)
            tk.Label(c.body, text=value, font=(FONT_NAME, 16, "bold"), bg=CARD_BG, fg=color, wraplength=240,
                     justify="center").pack(pady=(0, 8), padx=12)
            c.pack(side="right", padx=8, fill="x", expand=True)

        card("المستحق لنا", fmt_currency_map(b["to_us"]), GREEN)
        card("المستحق له", fmt_currency_map(b["on_us"]), RED)
        net_color = GREEN if sum(v for v in b["net"].values() if v) >= 0 else RED
        card("الصافي", fmt_currency_map(b["net"]) if b["net"] else "متوازن (صفر)", net_color)

    def _refresh_ledger(self):
        if not self._ledger_currency_initialized:
            available = sorted({o["currency"] for o in self.operations})
            if available and self.ledger_currency not in available:
                self.ledger_currency = available[0]
                self.ledger_currency_picker.set_code(self.ledger_currency)
            self._ledger_currency_initialized = True

        for i in self.tree.get_children():
            self.tree.delete(i)
        ops = [o for o in self.operations if o["currency"] == self.ledger_currency]
        running = 0.0
        for idx, op in enumerate(ops, start=1):
            if op["type"] == "إيداع":
                running -= op["amount"]
                debit_cell, credit_cell = "", fmt(op["amount"])
            else:  # سحب
                running += op["amount"]
                debit_cell, credit_cell = fmt(op["amount"]), ""

            if running > 0.0001:
                balance_cell = f"{fmt(running)} (لنا)"
            elif running < -0.0001:
                balance_cell = f"{fmt(-running)} (له)"
            else:
                balance_cell = "0 (متوازن)"

            date_part, _, time_part = (op["date"] or "").partition(" ")
            self.tree.insert("", "end", iid=op["id"], tags=(op["type"],),
                              values=(idx, date_part, time_part, op["type"], debit_cell, credit_cell,
                                      balance_cell, op["car_info"] or "", op["description"] or ""))

    def _get_selected_op_id(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر عملية من القائمة أولاً")
            return None
        return int(sel[0])

    def _edit_selected_operation(self):
        opid = self._get_selected_op_id()
        if opid is None:
            return
        row = self.db.get_car_operation(opid)
        EditCarOperationDialog(self, self.db, row, on_saved=self.refresh_data)

    def _delete_selected_operation(self):
        opid = self._get_selected_op_id()
        if opid is None:
            return
        if messagebox.askyesno("تأكيد", "هل تريد حذف هذه العملية؟"):
            self.db.delete_car_operation(opid)
            self.refresh_data()

    def print_ledger(self):
        available = sorted({o["currency"] for o in self.operations})
        if not available:
            messagebox.showinfo("تنبيه", "لا توجد أي عمليات مسجَّلة لهذا الشخص بعد لإصدار كشف حساب.")
            return
        headers = ["م", "التاريخ", "الوقت", "الحركة", "عليه", "له", "الرصيد", "السيارة", "ملاحظات"]
        sections = []
        for cur in available:
            ops = [o for o in self.operations if o["currency"] == cur]
            rows = []
            running = 0.0
            for idx, op in enumerate(ops, start=1):
                if op["type"] == "إيداع":
                    running -= op["amount"]
                    debit_cell = ""
                    credit_cell = f'<span style="color:#16a34a;font-weight:bold">{fmt(op["amount"])}</span>'
                else:
                    running += op["amount"]
                    debit_cell = f'<span style="color:#dc2626;font-weight:bold">{fmt(op["amount"])}</span>'
                    credit_cell = ""
                if running > 0.0001:
                    balance_cell = f'<span style="color:#16a34a;font-weight:bold">{fmt(running)} (لنا)</span>'
                elif running < -0.0001:
                    balance_cell = f'<span style="color:#dc2626;font-weight:bold">{fmt(-running)} (له)</span>'
                else:
                    balance_cell = '<span style="color:#666">0 (متوازن)</span>'
                date_part, _, time_part = (op["date"] or "").partition(" ")
                rows.append([idx, date_part, time_part, op["type"], debit_cell, credit_cell,
                             balance_cell, op["car_info"] or "-", op["description"] or "-"])
            sections.append((f"كشف حساب بعملة {currency_symbol(cur)}", headers, rows))
        open_print_preview(f"كشف حساب سيارات - {self.person['name']}", sections,
                            subtitle=f"الهاتف: {self.person['phone'] or '-'}")


class CarDetailWindow(tk.Frame):
    """ملف تفصيلي لسيارة واحدة: بطاقات ملخص مالي (تمويل الشراء/الإصلاح/البيع/
    الربح/المتبقي) وسجل حركاتها، بنفس أسلوب CarPersonWindow. يُعرض ضمن نفس
    نافذة البرنامج فوق ملف الشخص، وزر "رجوع" يعيد فتح ملف الشخص صاحب السيارة"""

    def __init__(self, master, db, car_id, app=None, return_to_car_person=None):
        super().__init__(master, bg=BG)
        self.db = db
        self.car_id = car_id
        self.app = app or master
        self.return_to_car_person = return_to_car_person
        self.car = db.get_car(car_id)
        self.person = db.get_car_person(self.car["car_person_id"])

        self.scroll = ScrollableFrame(self)
        self.scroll.pack(fill="both", expand=True)
        body = self.scroll.inner

        header_bar = tk.Frame(body, bg=PRIMARY)
        header_bar.pack(fill="x")
        RoundedButton(header_bar, text="◀ رجوع لملف الشخص", style="Secondary.TButton",
                      command=self.close).pack(side="right", padx=12, pady=8)
        self.header = tk.Label(header_bar, text=f"🚘 {self.car['car_info']}   |   {self.person['name']}",
                                font=FONT_TITLE, bg=PRIMARY, fg="white", pady=10)
        self.header.pack(side="right", fill="x", expand=True)

        self.cards_frame = ttk.Frame(body)
        self.cards_frame.pack(fill="x", padx=15, pady=12)

        toolbar = ttk.Frame(body)
        toolbar.pack(fill="x", padx=15, pady=(0, 8))
        RoundedButton(toolbar, text="🔴 تمويل شراء", style="Danger.TButton",
                      command=lambda: CarTransactionDialog(
                          self, self.db, self.car, "purchase", on_saved=self.refresh_data)).pack(side="right", padx=4)
        RoundedButton(toolbar, text="🟠 تمويل إصلاح", style="Amber.TButton",
                      command=lambda: CarTransactionDialog(
                          self, self.db, self.car, "repair", on_saved=self.refresh_data)).pack(side="right", padx=4)
        RoundedButton(toolbar, text="🟢 تسجيل إرجاع", style="Success.TButton",
                      command=lambda: CarTransactionDialog(
                          self, self.db, self.car, "return", on_saved=self.refresh_data)).pack(side="right", padx=4)
        RoundedButton(toolbar, text="✏ تعديل بيانات السيارة", style="Secondary.TButton",
                      command=self._edit_car).pack(side="right", padx=4)
        RoundedButton(toolbar, text="✏ تعديل حركة", style="Secondary.TButton",
                      command=self._edit_selected_tx).pack(side="right", padx=4)
        RoundedButton(toolbar, text="🗑 حذف حركة", style="Danger.TButton",
                      command=self._delete_selected_tx).pack(side="right", padx=4)
        RoundedButton(toolbar, text="🖨 طباعة", style="Secondary.TButton",
                      command=self.print_ledger).pack(side="right", padx=4)

        cols = ("seq", "date", "time", "type", "amount", "balance", "note")
        headers = {"seq": "م", "date": "التاريخ", "time": "الوقت", "type": "الحركة",
                   "amount": "المبلغ", "balance": "الرصيد", "note": "ملاحظات"}
        widths = {"seq": 40, "date": 95, "time": 70, "type": 110, "amount": 110, "balance": 150, "note": 200}
        tree = ttk.Treeview(body, columns=cols, show="headings", height=15)
        for c in cols:
            tree.heading(c, text=headers[c])
            tree.column(c, width=widths[c], anchor="center")
        tree["displaycolumns"] = cols[::-1]
        tree.tag_configure("even", background=ROW_ALT)
        tree.tag_configure("تمويل_شراء", background=RED_LIGHT)
        tree.tag_configure("تمويل_إصلاح", background="#ffe8cc")
        tree.tag_configure("إرجاع", background=GREEN_LIGHT)
        tree.pack(fill="both", expand=True, padx=15, pady=10)
        self.tree = tree

        self.refresh_data()

    def close(self):
        app = self.app
        if app is not None and getattr(app, "_profile_frame", None) is self:
            app._profile_frame = None
        self.destroy()
        if app is not None and self.return_to_car_person is not None:
            app.open_car_person_profile(self.return_to_car_person)

    def refresh_data(self):
        self.car = self.db.get_car(self.car_id)
        self.financials = self.db.get_car_financials(self.car_id)
        self.transactions = self.db.get_car_transactions(self.car_id)
        self.header.config(text=f"🚘 {self.car['car_info']}   |   {self.person['name']}")
        self._refresh_cards()
        self._refresh_ledger()
        if hasattr(self.app, "refresh_all"):
            self.app.refresh_all()

    def _refresh_cards(self):
        for w in self.cards_frame.winfo_children():
            w.destroy()
        f = self.financials
        cur_sym = currency_symbol(self.car["currency"])

        def card(title, value, color):
            c = RoundedCard(self.cards_frame, width=200, height=100)
            tk.Label(c.body, text=title, font=FONT_BOLD, bg=CARD_BG, fg=TEXT_DARK,
                     wraplength=180, justify="center").pack(pady=(8, 2), padx=10)
            tk.Label(c.body, text=value, font=(FONT_NAME, 13, "bold"), bg=CARD_BG, fg=color, wraplength=180,
                     justify="center").pack(pady=(0, 8), padx=10)
            c.pack(side="right", padx=5, fill="x", expand=True)

        purchase_price = self.car["total_purchase_price"]
        card("ثمن الشراء الكلي", f"{fmt(purchase_price)} {cur_sym}" if purchase_price is not None else "غير محدد",
             TEXT_DARK)
        card("إجمالي ما موّلناه", fmt_currency_map(f["funded_total"]) if f["funded_total"] else "0", RED)
        card("منه إصلاحات", f"{fmt(f['repair_total_car_currency'])} {cur_sym}", TEXT_DARK)
        sale_price = self.car["sale_price"]
        card("ثمن البيع الفعلي", f"{fmt(sale_price)} {cur_sym}" if sale_price is not None else "لم تُباع بعد",
             TEXT_DARK)
        if f["net_profit"] is not None:
            profit_color = GREEN if f["net_profit"] >= 0 else RED
            card("صافي الربح", f"{fmt(f['net_profit'])} {cur_sym}", profit_color)
            card("حصتنا من الربح", f"{fmt(f['our_profit_share'])} {cur_sym}", GREEN)
        card("المسدد إلينا فعلياً", fmt_currency_map(f["returned_total"]) if f["returned_total"] else "0", GREEN)
        b = f["balance"]
        if b["to_us"]:
            remaining_text, net_color = f"{fmt_currency_map(b['to_us'])} (لنا)", GREEN
        elif b["on_us"]:
            remaining_text, net_color = f"{fmt_currency_map(b['on_us'])} (له)", RED
        else:
            remaining_text, net_color = "متوازن (صفر)", TEXT_DARK
        card("المتبقي", remaining_text, net_color)

    def _refresh_ledger(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        cur = self.car["currency"]
        txs = [t for t in self.transactions if t["currency"] == cur]
        running = 0.0
        for idx, tx in enumerate(txs, start=1):
            if tx["type"] == "إرجاع":
                running -= tx["amount"]
            else:
                running += tx["amount"]
            if running > 0.0001:
                balance_cell = f"{fmt(running)} (لنا)"
            elif running < -0.0001:
                balance_cell = f"{fmt(-running)} (له)"
            else:
                balance_cell = "0 (متوازن)"
            date_part, _, time_part = (tx["date"] or "").partition(" ")
            self.tree.insert("", "end", iid=tx["id"], tags=(tx["type"],),
                              values=(idx, date_part, time_part, CAR_TX_LABELS.get(tx["type"], tx["type"]),
                                      fmt(tx["amount"]), balance_cell, tx["note"] or ""))

    def _get_selected_tx_id(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر حركة من القائمة أولاً")
            return None
        return int(sel[0])

    def _edit_car(self):
        CarDialog(self, self.db, self.car["car_person_id"], self.person["name"], car=self.car,
                  on_saved=self.refresh_data)

    def _edit_selected_tx(self):
        txid = self._get_selected_tx_id()
        if txid is None:
            return
        row = self.db.get_car_transaction(txid)
        EditCarTransactionDialog(self, self.db, row, on_saved=self.refresh_data)

    def _delete_selected_tx(self):
        txid = self._get_selected_tx_id()
        if txid is None:
            return
        if messagebox.askyesno("تأكيد", "هل تريد حذف هذه الحركة؟"):
            self.db.delete_car_transaction(txid)
            self.refresh_data()

    def print_ledger(self):
        if not self.transactions:
            messagebox.showinfo("تنبيه", "لا توجد أي حركات مسجَّلة لهذه السيارة بعد لإصدار كشف.")
            return
        headers = ["م", "التاريخ", "الوقت", "الحركة", "المبلغ", "الرصيد", "ملاحظات"]
        available = sorted({t["currency"] for t in self.transactions})
        sections = []
        for cur in available:
            txs = [t for t in self.transactions if t["currency"] == cur]
            rows = []
            running = 0.0
            for idx, tx in enumerate(txs, start=1):
                if tx["type"] == "إرجاع":
                    running -= tx["amount"]
                else:
                    running += tx["amount"]
                if running > 0.0001:
                    balance_cell = f'<span style="color:#16a34a;font-weight:bold">{fmt(running)} (لنا)</span>'
                elif running < -0.0001:
                    balance_cell = f'<span style="color:#dc2626;font-weight:bold">{fmt(-running)} (له)</span>'
                else:
                    balance_cell = '<span style="color:#666">0 (متوازن)</span>'
                date_part, _, time_part = (tx["date"] or "").partition(" ")
                rows.append([idx, date_part, time_part, CAR_TX_LABELS.get(tx["type"], tx["type"]),
                             fmt(tx["amount"]), balance_cell, tx["note"] or "-"])
            sections.append((f"كشف حركات بعملة {currency_symbol(cur)}", headers, rows))
        open_print_preview(f"كشف سيارة - {self.car['car_info']} ({self.person['name']})", sections,
                            subtitle=f"الحالة: {self.car['status']}")


class ChangePersonDialog(ModalDialog):
    """نافذة عامة لتغيير الشخص المرتبط بسجل (دين أو أمانة) دون حذفه وإعادة إدخاله"""

    def __init__(self, master, db, current_label, update_func, record_id, on_saved=None):
        super().__init__(master)
        self.db = db
        self.update_func = update_func
        self.record_id = record_id
        self.on_saved = on_saved
        self.title("تغيير الشخص المرتبط بالسجل")
        self.geometry("400x220")
        self.configure(bg=BG)
        self.resizable(False, False)

        tk.Label(self, text=f"السجل الحالي مرتبط بـ: {current_label}", font=FONT_BOLD,
                 bg=BG, fg=PRIMARY, wraplength=360).pack(pady=(20, 10), padx=20)

        ttk.Label(self, text="اختر الشخص الجديد:").pack(anchor="e", padx=20, pady=(6, 2))
        self.picker = PersonPicker(self, db, width=28)
        self.picker.pack(fill="x", padx=20)

        RoundedButton(self, text="✔ تأكيد النقل إلى الشخص الجديد", style="Success.TButton", command=self.save).pack(pady=20)
        self._finalize_size(400)
        self.grab_set()

    def save(self):
        new_id = self.picker.get_person_id()
        if not new_id:
            messagebox.showerror("خطأ", "الرجاء اختيار شخص")
            return
        self.update_func(self.record_id, new_id)
        if self.on_saved:
            self.on_saved()
        self.destroy()


# =====================================================================
# تبويب الحوالات
# =====================================================================
class CarsTab(ttk.Frame):
    """تبويب مستقل تماماً لتتبع مبالغ بيع وشراء السيارات، بقائمة أشخاص خاصة
    به منفصلة عن نظام الأشخاص العام في البرنامج"""

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.db = app.db
        self._sort_col = None
        self._sort_reverse = False
        self._build()
        self.refresh()

    def _build(self):
        top = ttk.Frame(self)
        top.pack(fill="x", padx=10, pady=8)

        ttk.Label(top, text="بحث:").pack(side="right", padx=4)
        self.search_var = tk.StringVar()
        search_entry = Entry(top, textvariable=self.search_var, font=FONT, width=25)
        search_entry.pack(side="right", padx=4)
        search_entry.bind("<KeyRelease>", lambda e: self.refresh())

        RoundedButton(top, text="➕ إضافة شخص جديد", style="Success.TButton",
                   command=self.add_person).pack(side="left", padx=4)
        RoundedButton(top, text="✏ تعديل", style="Secondary.TButton",
                   command=self.edit_person).pack(side="left", padx=4)
        RoundedButton(top, text="🗑 حذف", style="Danger.TButton",
                   command=self.delete_person).pack(side="left", padx=4)
        RoundedButton(top, text="📂 فتح الملف الكامل", command=self.open_profile).pack(side="left", padx=4)
        RoundedButton(top, text="🖨 طباعة القائمة", style="Secondary.TButton",
                   command=self.print_list).pack(side="left", padx=4)

        top2 = ttk.Frame(self)
        top2.pack(fill="x", padx=10, pady=(0, 8))
        RoundedButton(top2, text="🟢 إيداع من المحدد", style="Success.TButton",
                   command=lambda: self._open_operation_dialog("deposit")).pack(side="left", padx=4)
        RoundedButton(top2, text="🔴 سحب للمحدد", style="Danger.TButton",
                   command=lambda: self._open_operation_dialog("withdraw")).pack(side="left", padx=4)

        note = tk.Label(self, text="🚗 قسم مستقل بالكامل لتتبع مبالغ بيع وشراء السيارات - "
                                    "الأشخاص هنا منفصلون عن قائمة الأشخاص العامة في البرنامج",
                         font=FONT_SMALL, bg=BG, fg=TEXT_MUTED)
        note.pack(anchor="e", padx=14, pady=(0, 4))

        cols = ("id", "name", "phone", "notes", "created", "to_us", "on_us")
        self.tree = ttk.Treeview(self, columns=cols, show="headings", height=20)
        headers = {"id": "الرقم", "name": "الاسم", "phone": "الهاتف", "notes": "ملاحظات",
                   "created": "تاريخ الإضافة", "to_us": "الإجمالي لنا", "on_us": "الإجمالي له"}
        widths = {"id": 50, "name": 200, "phone": 120, "notes": 220, "created": 130, "to_us": 160, "on_us": 160}
        for c in cols:
            if c in ("name", "to_us", "on_us"):
                self.tree.heading(c, text=headers[c], command=lambda col=c: self.sort_by(col))
            else:
                self.tree.heading(c, text=headers[c])
            self.tree.column(c, width=widths[c], anchor="center")
        self.tree["displaycolumns"] = cols[::-1]  # عرض الأعمدة من اليمين لليسار (RTL)
        self.tree.pack(fill="both", expand=True, padx=10, pady=8)
        self.tree.bind("<Double-1>", lambda e: self.open_profile())
        self.tree.tag_configure("even", background=ROW_ALT)

    @staticmethod
    def _sort_value(balances):
        if not balances:
            return 0
        if "USD" in balances:
            return balances["USD"]
        if "IQD" in balances:
            return balances["IQD"]
        return next(iter(balances.values()), 0)

    def refresh(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        persons = self.db.get_car_persons(self.search_var.get())
        balances = self.db.get_all_car_persons_combined_balances()

        rows = []
        for p in persons:
            b = balances.get(p["id"], {"to_us": {}, "on_us": {}})
            rows.append((p, b))

        if self._sort_col == "name":
            rows.sort(key=lambda r: r[0]["name"] or "", reverse=self._sort_reverse)
        elif self._sort_col == "to_us":
            rows.sort(key=lambda r: self._sort_value(r[1]["to_us"]), reverse=self._sort_reverse)
        elif self._sort_col == "on_us":
            rows.sort(key=lambda r: self._sort_value(r[1]["on_us"]), reverse=self._sort_reverse)

        for idx, (p, b) in enumerate(rows):
            self.tree.insert("", "end", iid=p["id"], tags=("even",) if idx % 2 == 0 else (),
                              values=(p["id"], p["name"], p["phone"] or "", p["notes"] or "", p["created_at"] or "",
                                      fmt_currency_map(b["to_us"]), fmt_currency_map(b["on_us"])))

    def sort_by(self, col):
        if self._sort_col == col:
            self._sort_reverse = not self._sort_reverse
        else:
            self._sort_col = col
            self._sort_reverse = False
        self.refresh()

    def get_selected_id(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "الرجاء اختيار شخص من القائمة أولاً")
            return None
        return int(sel[0])

    def add_person(self):
        CarPersonDialog(self, self.db, on_saved=self.after_change)

    def edit_person(self):
        pid = self.get_selected_id()
        if pid:
            person = self.db.get_car_person(pid)
            CarPersonDialog(self, self.db, person=person, on_saved=self.after_change)

    def delete_person(self):
        pid = self.get_selected_id()
        if pid:
            if messagebox.askyesno("تأكيد الحذف",
                                    "سيتم حذف الشخص وكل عملياته المسجَّلة في نظام السيارات.\nهل أنت متأكد؟"):
                self.db.delete_car_person(pid)
                self.after_change()

    def open_profile(self):
        pid = self.get_selected_id()
        if pid:
            self.app.open_car_person_profile(pid)

    def _open_operation_dialog(self, mode):
        pid = self.get_selected_id()
        if pid is None:
            return
        person = self.db.get_car_person(pid)
        CarOperationDialog(self, self.db, pid, person["name"], mode, on_saved=self.after_change)

    def after_change(self):
        self.refresh()
        self.app.refresh_all()

    def print_list(self):
        section = treeview_to_section(self.tree, "قائمة أشخاص السيارات")
        open_print_preview("قائمة أشخاص بيع وشراء السيارات", [section])


class TransfersTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.db = app.db
        self._build()
        self.refresh()

    def _build(self):
        form = ttk.LabelFrame(self, text="إضافة حوالة جديدة")
        form.pack(fill="x", padx=10, pady=8)

        ttk.Label(form, text="الشخص:").grid(row=0, column=6, padx=6, pady=6, sticky="e")
        self.person_picker = PersonPicker(form, self.db, allow_none=True, width=22)
        self.person_picker.grid(row=0, column=5, padx=6, pady=6)

        ttk.Label(form, text="النوع:").grid(row=0, column=4, padx=6, pady=6, sticky="e")
        self.type_var = tk.StringVar(value="صادرة")
        Combobox(form, textvariable=self.type_var, values=["صادرة", "واردة"],
                     state="readonly", width=10, font=FONT).grid(row=0, column=3, padx=6, pady=6)

        ttk.Label(form, text="العملة:").grid(row=0, column=2, padx=6, pady=6, sticky="e")
        self.currency_picker = CurrencyPicker(form, default="USD", codes=["IQD", "USD", "EUR"], width=15)
        self.currency_picker.grid(row=0, column=1, padx=6, pady=6)

        ttk.Label(form, text="المبلغ:").grid(row=0, column=0, padx=6, pady=6, sticky="e")
        self.amount_var = tk.StringVar()
        Entry(form, textvariable=self.amount_var, font=FONT, width=13).grid(row=1, column=0, padx=6, pady=6)

        ttk.Label(form, text="العمولة:").grid(row=1, column=2, padx=6, pady=6, sticky="e")
        self.commission_var = tk.StringVar(value="0")
        Entry(form, textvariable=self.commission_var, font=FONT, width=10).grid(row=1, column=1, padx=6, pady=6)

        ttk.Label(form, text="الجهة/الوجهة:").grid(row=1, column=4, padx=6, pady=6, sticky="e")
        self.dest_var = tk.StringVar()
        Entry(form, textvariable=self.dest_var, font=FONT, width=18).grid(row=1, column=3, padx=6, pady=6)

        ttk.Label(form, text="المستفيد:").grid(row=2, column=4, padx=6, pady=6, sticky="e")
        self.beneficiary_var = tk.StringVar()
        Entry(form, textvariable=self.beneficiary_var, font=FONT, width=18).grid(row=2, column=3, padx=6, pady=6)

        ttk.Label(form, text="التاريخ والوقت:").grid(row=1, column=6, padx=6, pady=6, sticky="e")
        self.date_picker = DateTimePicker(form)
        self.date_picker.grid(row=1, column=5, padx=6, pady=6)

        ttk.Label(form, text="ملاحظات:").grid(row=3, column=6, padx=6, pady=6, sticky="e")
        self.notes_var = tk.StringVar()
        Entry(form, textvariable=self.notes_var, font=FONT, width=40).grid(row=3, column=2, columnspan=4, padx=6, pady=6)

        RoundedButton(form, text="➕ إضافة الحوالة", style="Success.TButton",
                   command=self.add_transfer).grid(row=4, column=0, columnspan=7, pady=10)

        actions = ttk.Frame(self)
        actions.pack(fill="x", padx=10)
        RoundedButton(actions, text="⏳ تعليم كـ (قيد التنفيذ)", style="Amber.TButton",
                   command=lambda: self.set_status("قيد التنفيذ")).pack(side="right", padx=4)
        RoundedButton(actions, text="✔ تعليم كـ (مكتملة)", style="Success.TButton",
                   command=lambda: self.set_status("مكتملة")).pack(side="right", padx=4)
        RoundedButton(actions, text="✏ تعديل", style="Secondary.TButton",
                   command=self.edit_selected).pack(side="right", padx=4)
        RoundedButton(actions, text="🗑 حذف السجل", style="Danger.TButton",
                   command=self.delete_selected).pack(side="right", padx=4)
        RoundedButton(actions, text="🧾 طباعة وصل", style="Secondary.TButton",
                   command=self.print_receipt).pack(side="right", padx=4)
        RoundedButton(actions, text="🖨 طباعة القائمة", style="Secondary.TButton",
                   command=self.print_list).pack(side="right", padx=4)

        actions2 = ttk.Frame(self)
        actions2.pack(fill="x", padx=10, pady=(4, 0))
        RoundedButton(actions2, text="✔ تسديد الحوالة (بالأجل)", style="Success.TButton",
                   command=self.settle_selected).pack(side="right", padx=4)
        RoundedButton(actions2, text="↩ التراجع عن التسديد", style="Secondary.TButton",
                   command=self.unsettle_selected).pack(side="right", padx=4)
        RoundedButton(actions2, text="⚙ اتفاقية عمولة", style="Secondary.TButton",
                   command=self.open_commission_agreement).pack(side="right", padx=4)
        RoundedButton(actions2, text="⏱ الحوالات المتأخرة", style="Amber.TButton",
                   command=self.app.show_overdue_credit_transfers).pack(side="right", padx=4)

        cols = ("id", "person", "type", "currency", "amount", "commission", "credit_status", "dest", "beneficiary", "date", "status", "notes")
        headers = {"id": "#", "person": "الشخص", "type": "النوع", "currency": "العملة",
                   "amount": "المبلغ", "commission": "العمولة", "credit_status": "حالة الأجل", "dest": "الوجهة", "beneficiary": "المستفيد",
                   "date": "التاريخ والوقت", "status": "الحالة", "notes": "ملاحظات"}
        widths = {"id": 40, "person": 120, "type": 65, "currency": 105, "amount": 85,
                  "commission": 65, "credit_status": 110, "dest": 100, "beneficiary": 110, "date": 125, "status": 85, "notes": 130}
        self.tree = ttk.Treeview(self, columns=cols, show="headings", height=12)
        for c in cols:
            self.tree.heading(c, text=headers[c])
            self.tree.column(c, width=widths[c], anchor="center")
        self.tree["displaycolumns"] = cols[::-1]  # عرض الأعمدة من اليمين لليسار (RTL)
        self.tree.tag_configure("even", background=ROW_ALT)
        self.tree.tag_configure("credit_overdue", background=RED_LIGHT)
        self.tree.pack(fill="both", expand=True, padx=10, pady=8)

    def refresh(self):
        self.person_picker.refresh()
        for i in self.tree.get_children():
            self.tree.delete(i)
        overdue_ids = {t["id"] for t in self.db.get_overdue_credit_transfers()}
        for idx, t in enumerate(self.db.get_transfers()):
            if not t["is_credit"]:
                credit_status = "-"
            elif t["settled_date"]:
                credit_status = f"سُددت {t['settled_date'][:10]}"
            elif t["id"] in overdue_ids:
                credit_status = "⚠ متأخرة"
            else:
                credit_status = "بالأجل - ضمن المهلة"
            tag = "credit_overdue" if t["id"] in overdue_ids else ("even" if idx % 2 == 0 else "")
            self.tree.insert("", "end", iid=t["id"], tags=(tag,) if tag else (), values=(
                t["id"], t["person_name"] or "زبون عابر", t["type"], currency_symbol(t["currency"]), fmt(t["amount"]),
                fmt(t["commission"]), credit_status, t["destination"] or "", t["beneficiary"] or "", t["date"] or "",
                t["status"], t["notes"] or ""))

    def add_transfer(self):
        pid = self.person_picker.get_person_id()
        try:
            amount = float(self.amount_var.get())
            commission = float(self.commission_var.get() or 0)
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال أرقام صحيحة")
            return
        self.db.add_transfer(pid, self.type_var.get(), self.currency_picker.get_code(), amount, commission,
                              self.dest_var.get(), self.date_picker.get() or now_str(), self.notes_var.get(),
                              beneficiary=self.beneficiary_var.get())
        self.amount_var.set("")
        self.commission_var.set("0")
        self.beneficiary_var.set("")
        self.dest_var.set("")
        self.notes_var.set("")
        self.refresh()
        self.app.refresh_all()

    def get_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر سجلاً أولاً")
            return None
        return int(sel[0])

    def set_status(self, status):
        tid = self.get_selected()
        if tid is None:
            return
        self.db.set_transfer_status(tid, status)
        self.refresh()

    def settle_selected(self):
        tid = self.get_selected()
        if tid is None:
            return
        row = self.db.get_transfer(tid)
        if not row["is_credit"]:
            messagebox.showinfo("تنبيه", "هذه الحوالة ليست \"بالأجل\"، لا حاجة لتسديدها بهذه الطريقة.")
            return
        if row["settled_date"]:
            messagebox.showinfo("تنبيه", f"هذه الحوالة مُسددة مسبقاً بتاريخ {row['settled_date'][:10]}.")
            return
        if messagebox.askyesno("تأكيد التسديد", "هل تريد تسجيل هذه الحوالة كمُسددة الآن؟\nستُحسب العمولة النهائية تلقائياً حسب عدد أيام السداد."):
            self.db.settle_transfer(tid)
            self.refresh()
            self.app.refresh_all()
            row2 = self.db.get_transfer(tid)
            messagebox.showinfo("تم التسديد", f"تم تسديد الحوالة بنجاح.\nالعمولة النهائية المحسوبة: {fmt(row2['commission'])} {currency_symbol(row2['currency'])}")

    def unsettle_selected(self):
        tid = self.get_selected()
        if tid is None:
            return
        row = self.db.get_transfer(tid)
        if not row["settled_date"]:
            messagebox.showinfo("تنبيه", "هذه الحوالة غير مُسددة أصلاً.")
            return
        if messagebox.askyesno("تأكيد", "هل تريد التراجع عن تسديد هذه الحوالة؟"):
            self.db.unsettle_transfer(tid)
            self.refresh()
            self.app.refresh_all()

    def open_commission_agreement(self):
        tid = self.get_selected()
        if tid is None:
            messagebox.showwarning("تنبيه", "اختر حوالة أولاً لتحديد الشخص المراد ضبط اتفاقيته")
            return
        row = self.db.get_transfer(tid)
        CommissionAgreementDialog(self, self.db, row["person_id"], row["person_name"],
                                   on_saved=lambda: (self.refresh(), self.app.refresh_all()))

    def edit_selected(self):
        tid = self.get_selected()
        if tid is None:
            return
        row = self.db.get_transfer(tid)
        EditTransferDialog(self, self.db, row, on_saved=lambda: (self.refresh(), self.app.refresh_all()))

    def print_receipt(self):
        tid = self.get_selected()
        if tid is None:
            return
        print_transfer_receipt(self.db.get_transfer(tid))

    def delete_selected(self):
        tid = self.get_selected()
        if tid is None:
            return
        if messagebox.askyesno("تأكيد", "هل تريد حذف هذا السجل؟"):
            self.db.delete_transfer(tid)
            self.refresh()
            self.app.refresh_all()

    def print_list(self):
        section = treeview_to_section(self.tree, "قائمة الحوالات")
        open_print_preview("قائمة الحوالات", [section])


# =====================================================================
# تبويب بيع وشراء العملات
# =====================================================================
class CurrencyTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.db = app.db
        self._build()
        self.refresh()

    def _build(self):
        form = ttk.LabelFrame(self, text="عملية بيع / شراء عملة جديدة")
        form.pack(fill="x", padx=10, pady=8)

        ttk.Label(form, text="الشخص:").grid(row=0, column=6, padx=6, pady=6, sticky="e")
        self.person_picker = PersonPicker(form, self.db, allow_none=True, width=22)
        self.person_picker.grid(row=0, column=5, padx=6, pady=6)

        ttk.Label(form, text="العملية:").grid(row=0, column=4, padx=6, pady=6, sticky="e")
        self.op_var = tk.StringVar(value="بيع")
        Combobox(form, textvariable=self.op_var, values=["بيع", "شراء"],
                     state="readonly", width=8, font=FONT).grid(row=0, column=3, padx=6, pady=6)

        ttk.Label(form, text="العملة:").grid(row=0, column=2, padx=6, pady=6, sticky="e")
        self.currency_picker = CurrencyPicker(form, default="USD", codes=["USD", "EUR", "TRY", "AED", "GBP"], width=15)
        self.currency_picker.grid(row=0, column=1, padx=6, pady=6)

        ttk.Label(form, text="الكمية:").grid(row=0, column=0, padx=6, pady=6, sticky="e")
        self.amount_var = tk.StringVar()
        Entry(form, textvariable=self.amount_var, font=FONT, width=12).grid(row=1, column=0, padx=6, pady=6)

        ttk.Label(form, text="سعر التنفيذ:").grid(row=1, column=2, padx=6, pady=6, sticky="e")
        self.rate_var = tk.StringVar()
        Entry(form, textvariable=self.rate_var, font=FONT, width=12).grid(row=1, column=1, padx=6, pady=6)

        ttk.Label(form, text="سعر التكلفة (اختياري لحساب الربح):").grid(row=1, column=4, padx=6, pady=6, sticky="e")
        self.cost_rate_var = tk.StringVar()
        Entry(form, textvariable=self.cost_rate_var, font=FONT, width=12).grid(row=1, column=3, padx=6, pady=6)

        ttk.Label(form, text="التاريخ والوقت:").grid(row=1, column=6, padx=6, pady=6, sticky="e")
        self.date_picker = DateTimePicker(form)
        self.date_picker.grid(row=1, column=5, padx=6, pady=6)

        ttk.Label(form, text="ملاحظات:").grid(row=2, column=6, padx=6, pady=6, sticky="e")
        self.notes_var = tk.StringVar()
        Entry(form, textvariable=self.notes_var, font=FONT, width=40).grid(row=2, column=2, columnspan=4, padx=6, pady=6)

        RoundedButton(form, text="➕ تسجيل العملية", style="Success.TButton",
                   command=self.add_op).grid(row=3, column=0, columnspan=7, pady=10)

        note = ttk.Label(self, text="ملاحظة: عند البيع الربح = (سعر التنفيذ - سعر التكلفة) × الكمية. عند الشراء الربح = (سعر التكلفة - سعر التنفيذ) × الكمية.",
                          foreground="#555")
        note.pack(padx=10, anchor="e")

        actions = ttk.Frame(self)
        actions.pack(fill="x", padx=10)
        RoundedButton(actions, text="✏ تعديل", style="Secondary.TButton",
                   command=self.edit_selected).pack(side="right", padx=4)
        RoundedButton(actions, text="🗑 حذف السجل", style="Danger.TButton",
                   command=self.delete_selected).pack(side="right", padx=4)
        RoundedButton(actions, text="🧾 طباعة وصل", style="Secondary.TButton",
                   command=self.print_receipt).pack(side="right", padx=4)
        RoundedButton(actions, text="🖨 طباعة القائمة", style="Secondary.TButton",
                   command=self.print_list).pack(side="right", padx=4)

        cols = ("id", "person", "op", "currency", "amount", "rate", "total_iqd", "profit", "date", "notes")
        headers = {"id": "#", "person": "الشخص", "op": "العملية", "currency": "العملة",
                   "amount": "الكمية", "rate": "السعر", "total_iqd": "الإجمالي (دينار عراقي)",
                   "profit": "الربح", "date": "التاريخ والوقت", "notes": "ملاحظات"}
        widths = {"id": 40, "person": 130, "op": 55, "currency": 105, "amount": 90,
                  "rate": 80, "total_iqd": 120, "profit": 90, "date": 130, "notes": 130}
        self.tree = ttk.Treeview(self, columns=cols, show="headings", height=12)
        for c in cols:
            self.tree.heading(c, text=headers[c])
            self.tree.column(c, width=widths[c], anchor="center")
        self.tree["displaycolumns"] = cols[::-1]  # عرض الأعمدة من اليمين لليسار (RTL)
        self.tree.tag_configure("even", background=ROW_ALT)
        self.tree.pack(fill="both", expand=True, padx=10, pady=8)

    def refresh(self):
        self.person_picker.refresh()
        for i in self.tree.get_children():
            self.tree.delete(i)
        for idx, op in enumerate(self.db.get_currency_ops()):
            self.tree.insert("", "end", iid=op["id"], tags=("even",) if idx % 2 == 0 else (), values=(
                op["id"], op["person_name"] or "زبون عابر", op["operation"], currency_symbol(op["currency"]),
                fmt(op["amount"]), fmt(op["rate"]), fmt(op["total_iqd"]), fmt(op["profit"]),
                op["date"] or "", op["notes"] or ""))

    def add_op(self):
        pid = self.person_picker.get_person_id()
        try:
            amount = float(self.amount_var.get())
            rate = float(self.rate_var.get())
            cost_rate = float(self.cost_rate_var.get()) if self.cost_rate_var.get().strip() else None
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال أرقام صحيحة للكمية والسعر")
            return
        self.db.add_currency_op(pid, self.op_var.get(), self.currency_picker.get_code(), amount, rate,
                                 cost_rate, self.date_picker.get() or now_str(), self.notes_var.get())
        self.amount_var.set("")
        self.rate_var.set("")
        self.cost_rate_var.set("")
        self.notes_var.set("")
        self.refresh()
        self.app.refresh_all()

    def delete_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر سجلاً أولاً")
            return
        if messagebox.askyesno("تأكيد", "هل تريد حذف هذا السجل؟"):
            self.db.delete_currency_op(int(sel[0]))
            self.refresh()
            self.app.refresh_all()

    def edit_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر سجلاً أولاً")
            return
        row = self.db.get_currency_op(int(sel[0]))
        EditCurrencyOpDialog(self, self.db, row, on_saved=lambda: (self.refresh(), self.app.refresh_all()))

    def print_receipt(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر سجلاً أولاً")
            return
        print_currency_op_receipt(self.db.get_currency_op(int(sel[0])))

    def print_list(self):
        section = treeview_to_section(self.tree, "قائمة عمليات بيع وشراء العملات")
        open_print_preview("قائمة عمليات بيع وشراء العملات", [section])


# =====================================================================
# تبويب التقارير
# =====================================================================
class TreasuryTab(ttk.Frame):
    """تبويب الخزنة: كل الأموال الداخلة والخارجة من كل مصادر البرنامج، مجمّعة
    حسب النوع والعملة، قابلة للتصفية حسب اليوم أو بين تاريخين أو لكل الفترة"""

    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.db = app.db
        self._filter_mode = "all"  # "today" / "range" / "all"
        self._build()
        self.refresh()

    def _build(self):
        top = ttk.Frame(self)
        top.pack(fill="x", padx=20, pady=(15, 0))
        RoundedButton(top, text="🖨 طباعة تقرير الخزنة", style="Secondary.TButton",
                      command=self.print_report).pack(side="left")
        RoundedButton(top, text="💵 حركة خزينة عامة (صرف/قبض)", style="Amber.TButton",
                      command=lambda: GeneralTreasuryEntryDialog(
                          self, self.db, on_saved=self.app.refresh_all)).pack(side="left", padx=(8, 0))

        filter_frame = ttk.LabelFrame(self, text="🗓 تصفية حركة الخزنة حسب الفترة")
        filter_frame.pack(fill="x", padx=20, pady=(12, 0))

        RoundedButton(filter_frame, text="📅 اليوم", style="Secondary.TButton",
                      command=self.show_today).pack(side="right", padx=6, pady=8)
        RoundedButton(filter_frame, text="↺ كل الفترة", style="Secondary.TButton",
                      command=self.show_all).pack(side="right", padx=6)

        ttk.Label(filter_frame, text="إلى تاريخ:").pack(side="right", padx=6)
        self.date_to_picker = DateTimePicker(filter_frame, show_time=False)
        self.date_to_picker.pack(side="right", padx=6)

        ttk.Label(filter_frame, text="من تاريخ:").pack(side="right", padx=6)
        self.date_from_picker = DateTimePicker(filter_frame, show_time=False)
        self.date_from_picker.pack(side="right", padx=6)

        RoundedButton(filter_frame, text="✔ تطبيق الفترة", style="Success.TButton",
                      command=self.show_range).pack(side="right", padx=10)

        self.period_label = ttk.Label(self, text="", font=FONT_BOLD, foreground=PRIMARY)
        self.period_label.pack(anchor="e", padx=22, pady=(8, 0))

        self.scroll = ScrollableFrame(self)
        self.scroll.pack(fill="both", expand=True, padx=20, pady=10)
        self.container = self.scroll.inner
        self._last_data = None

    def show_today(self):
        self._filter_mode = "today"
        self.refresh()

    def show_all(self):
        self._filter_mode = "all"
        self.refresh()

    def show_range(self):
        self._filter_mode = "range"
        self.refresh()

    def _current_range(self):
        if self._filter_mode == "today":
            t = today()
            return f"{t} 00:00", f"{t} 23:59:59", f"اليوم ({t})"
        elif self._filter_mode == "range":
            d1 = self.date_from_picker.get() or None
            d2 = self.date_to_picker.get() or None
            d2_inclusive = f"{d2} 23:59:59" if d2 else None
            return d1, d2_inclusive, f"من {d1 or 'البداية'} إلى {d2 or 'اليوم'}"
        else:
            return None, None, "كل الفترة منذ بداية العمل"

    def _card(self, parent, title, value_map, color):
        card = RoundedCard(parent, width=280, height=110)
        tk.Label(card.body, text=title, font=FONT_BOLD, bg=CARD_BG, fg=TEXT_DARK,
                 wraplength=250, justify="center").pack(pady=(10, 2), padx=12)
        tk.Label(card.body, text=fmt_currency_map(value_map), font=(FONT_NAME, 15, "bold"),
                 bg=CARD_BG, fg=color, wraplength=250, justify="center").pack(pady=(0, 10), padx=12)
        card.pack(side="right", padx=8, pady=6, fill="x", expand=True)

    def refresh(self):
        for w in self.container.winfo_children():
            w.destroy()

        date_from, date_to, period_text = self._current_range()
        self.period_label.config(text=f"📌 الفترة المعروضة: {period_text}")

        data = self.db.treasury_report(date_from, date_to)
        self._last_data = data
        self._last_period_text = period_text

        # ---------------- صافي حركة الخزنة (الملخص الأهم) ----------------
        net_frame = ttk.LabelFrame(self.container, text="💰 صافي حركة الخزنة (داخل - خارج) لهذه الفترة")
        net_frame.pack(fill="x", pady=(0, 14))
        net_color = GREEN if sum(v for v in data["net"].values() if v is not None) >= 0 else RED
        tk.Label(net_frame, text=fmt_currency_map(data["net"]) if data["net"] else "لا توجد حركة في هذه الفترة",
                 font=(FONT_NAME, 20, "bold"), bg=BG, fg=net_color).pack(pady=14)

        # ---------------- الأموال الداخلة ----------------
        in_label = ttk.Label(self.container, text="⬇ الأموال الداخلة (تحصيل)", font=FONT_BOLD, foreground=GREEN)
        in_label.pack(anchor="e", pady=(6, 4))
        in_row = ttk.Frame(self.container)
        in_row.pack(fill="x", pady=(0, 10))
        self._card(in_row, "عمليات قبض من الأشخاص", data["operations_in"], GREEN)
        self._card(in_row, "حوالات واردة", data["transfers_in"], GREEN)
        self._card(in_row, "عمولات الحوالات (أرباح)", data["transfers_commission"], GREEN)

        in_row2 = ttk.Frame(self.container)
        in_row2.pack(fill="x", pady=(0, 14))
        self._card(in_row2, "دينار عراقي داخل (من عمليات البيع)", data["sell_iqd_in"], GREEN)
        self._card(in_row2, "عملة أجنبية داخلة (من عمليات الشراء)", data["buy_fx_in"], GREEN)

        # ---------------- الأموال الخارجة ----------------
        out_label = ttk.Label(self.container, text="⬆ الأموال الخارجة (سحب)", font=FONT_BOLD, foreground=RED)
        out_label.pack(anchor="e", pady=(6, 4))
        out_row = ttk.Frame(self.container)
        out_row.pack(fill="x", pady=(0, 10))
        self._card(out_row, "عمليات سحب للأشخاص", data["operations_out"], RED)
        self._card(out_row, "حوالات صادرة", data["transfers_out"], RED)

        out_row2 = ttk.Frame(self.container)
        out_row2.pack(fill="x", pady=(0, 14))
        self._card(out_row2, "دينار عراقي خارج (من عمليات الشراء)", data["buy_iqd_out"], RED)
        self._card(out_row2, "عملة أجنبية خارجة (من عمليات البيع)", data["sell_fx_out"], RED)

        # ---------------- جدول تفصيلي شامل ----------------
        detail_frame = ttk.LabelFrame(self.container, text="تفاصيل حركة الخزنة الكاملة")
        detail_frame.pack(fill="both", expand=True, pady=(4, 10))
        cols = ("category", "type", "currency", "amount")
        headers = {"category": "البند", "type": "الاتجاه", "currency": "العملة", "amount": "المبلغ"}
        widths = {"category": 260, "type": 90, "currency": 105, "amount": 140}
        tree = ttk.Treeview(detail_frame, columns=cols, show="headings", height=10)
        for c in cols:
            tree.heading(c, text=headers[c])
            tree.column(c, width=widths[c], anchor="center")
        tree["displaycolumns"] = cols[::-1]  # عرض الأعمدة من اليمين لليسار (RTL)
        tree.tag_configure("even", background=ROW_ALT)
        tree.pack(fill="both", expand=True, padx=10, pady=10)
        self._detail_tree = tree

        rows_spec = [
            ("عمليات قبض من الأشخاص", "داخل", data["operations_in"]),
            ("عمليات سحب للأشخاص", "خارج", data["operations_out"]),
            ("حوالات واردة", "داخل", data["transfers_in"]),
            ("حوالات صادرة", "خارج", data["transfers_out"]),
            ("عمولات الحوالات", "داخل", data["transfers_commission"]),
            ("بيع عملات (دينار عراقي)", "داخل", data["sell_iqd_in"]),
            ("بيع عملات (عملة أجنبية)", "خارج", data["sell_fx_out"]),
            ("شراء عملات (دينار عراقي)", "خارج", data["buy_iqd_out"]),
            ("شراء عملات (عملة أجنبية)", "داخل", data["buy_fx_in"]),
        ]
        idx = 0
        for label, direction, cur_map in rows_spec:
            for cur, amt in cur_map.items():
                if not amt:
                    continue
                tree.insert("", "end", tags=("even",) if idx % 2 == 0 else (),
                            values=(label, direction, currency_symbol(cur), fmt(amt)))
                idx += 1

        # ---------------- الميزان الجاري لحركة الخزينة (كل حركة مع رصيدها) ----------------
        ledger_header = ttk.Frame(self.container)
        ledger_header.pack(fill="x", pady=(20, 4))
        ttk.Label(ledger_header, text="📒 الميزان الجاري لحركة الخزينة (رصيد بعد كل حركة)",
                  font=FONT_BOLD, foreground=PRIMARY).pack(side="right")
        ttk.Label(ledger_header, text="عرض عملة:").pack(side="left", padx=(0, 4))
        if not hasattr(self, "ledger_currency"):
            self.ledger_currency = "IQD"
        self.ledger_currency_picker = CurrencyPicker(ledger_header, default=self.ledger_currency,
                                                       codes=["IQD", "USD"],
                                                       command=self._on_ledger_currency_change)
        self.ledger_currency_picker.pack(side="left", padx=4)

        ledger_frame = ttk.Frame(self.container)
        ledger_frame.pack(fill="both", expand=True, pady=(0, 10))
        lcols = ("date", "time", "type", "person", "in_amt", "out_amt", "balance", "note")
        lheaders = {"date": "التاريخ", "time": "الوقت", "type": "الحركة", "person": "الحساب",
                    "in_amt": "وارد", "out_amt": "منصرف", "balance": "الرصيد", "note": "ملاحظات"}
        lwidths = {"date": 95, "time": 70, "type": 60, "person": 140, "in_amt": 110,
                   "out_amt": 110, "balance": 130, "note": 180}
        ltree = ttk.Treeview(ledger_frame, columns=lcols, show="headings", height=10)
        for c in lcols:
            ltree.heading(c, text=lheaders[c])
            ltree.column(c, width=lwidths[c], anchor="center")
        ltree["displaycolumns"] = lcols[::-1]
        ltree.tag_configure("even", background=ROW_ALT)
        ltree.tag_configure("قبض", background=GREEN_LIGHT)
        ltree.tag_configure("سحب", background=RED_LIGHT)
        ltree.pack(fill="both", expand=True, padx=10, pady=10)
        self._ledger_tree = ltree
        self._populate_treasury_ledger(date_from, date_to)

    def _on_ledger_currency_change(self, choice=None):
        self.ledger_currency = self.ledger_currency_picker.get_code()
        date_from, date_to, _ = self._current_range()
        self._populate_treasury_ledger(date_from, date_to)

    def _populate_treasury_ledger(self, date_from, date_to):
        tree = self._ledger_tree
        for i in tree.get_children():
            tree.delete(i)
        rows = self.db.get_treasury_ledger(self.ledger_currency, date_from, date_to)
        running = 0.0
        for row in rows:
            if row["type"] == "قبض":
                running += row["amount"]
                in_cell, out_cell = fmt(row["amount"]), ""
            else:
                running -= row["amount"]
                in_cell, out_cell = "", fmt(row["amount"])
            person_label = row["person_name"] or (row["category"] or "حركة عامة")
            date_part, _, time_part = (row["date"] or "").partition(" ")
            tree.insert("", "end", iid=row["id"], tags=(row["type"],),
                        values=(date_part, time_part, row["type"], person_label,
                                in_cell, out_cell, fmt(running), row["description"] or ""))

    def print_report(self):
        if not self._last_data:
            return
        data = self._last_data
        summary_rows = [["صافي حركة الخزنة", fmt_currency_map(data["net"])]]
        detail_rows = []
        rows_spec = [
            ("عمليات قبض من الأشخاص", "داخل", data["operations_in"]),
            ("عمليات سحب للأشخاص", "خارج", data["operations_out"]),
            ("حوالات واردة", "داخل", data["transfers_in"]),
            ("حوالات صادرة", "خارج", data["transfers_out"]),
            ("عمولات الحوالات", "داخل", data["transfers_commission"]),
            ("بيع عملات (دينار عراقي)", "داخل", data["sell_iqd_in"]),
            ("بيع عملات (عملة أجنبية)", "خارج", data["sell_fx_out"]),
            ("شراء عملات (دينار عراقي)", "خارج", data["buy_iqd_out"]),
            ("شراء عملات (عملة أجنبية)", "داخل", data["buy_fx_in"]),
        ]
        for label, direction, cur_map in rows_spec:
            for cur, amt in cur_map.items():
                if amt:
                    detail_rows.append([label, direction, currency_symbol(cur), fmt(amt)])

        sections = [
            ("الملخص", ["البند", "القيمة"], summary_rows),
            ("تفاصيل حركة الخزنة", ["البند", "الاتجاه", "العملة", "المبلغ"], detail_rows),
        ]
        open_print_preview("تقرير الخزنة", sections, subtitle=self._last_period_text)


class ReportsTab(ttk.Frame):
    def __init__(self, master, app):
        super().__init__(master)
        self.app = app
        self.db = app.db
        self._apply_requested = False
        self._build()
        self.refresh()

    def _build(self):
        top = ttk.Frame(self)
        top.pack(fill="x", padx=20, pady=(15, 0))
        RoundedButton(top, text="🖨 طباعة التقرير الكامل", style="Secondary.TButton", command=self.print_report).pack(side="left")

        filter_frame = ttk.LabelFrame(self, text="تصفية حسب الفترة الزمنية (اختياري)")
        filter_frame.pack(fill="x", padx=20, pady=(12, 0))

        ttk.Label(filter_frame, text="إلى تاريخ:").pack(side="right", padx=6, pady=8)
        self.date_to_picker = DateTimePicker(filter_frame, show_time=False)
        self.date_to_picker.pack(side="right", padx=6)

        ttk.Label(filter_frame, text="من تاريخ:").pack(side="right", padx=6)
        self.date_from_picker = DateTimePicker(filter_frame, show_time=False)
        self.date_from_picker.pack(side="right", padx=6)

        RoundedButton(filter_frame, text="✔ تطبيق التصفية", style="Success.TButton", command=self.apply_filter).pack(side="right", padx=10)
        RoundedButton(filter_frame, text="↺ إظهار كل الفترات", style="Secondary.TButton", command=self.clear_filter).pack(side="right", padx=4)

        # ---------------- لوحة أسعار العملات ----------------
        rates_frame = ttk.LabelFrame(self, text="💱 لوحة أسعار العملات")
        rates_frame.pack(fill="x", padx=20, pady=(12, 0))

        form_row = ttk.Frame(rates_frame)
        form_row.pack(fill="x", padx=10, pady=8)
        ttk.Label(form_row, text="العملة:").pack(side="right", padx=6)
        self.rate_currency_picker = CurrencyPicker(form_row, default="USD", codes=["USD", "EUR", "TRY", "AED", "GBP"], width=15)
        self.rate_currency_picker.pack(side="right", padx=6)
        ttk.Label(form_row, text="سعر الشراء:").pack(side="right", padx=6)
        self.rate_buy_var = tk.StringVar()
        Entry(form_row, textvariable=self.rate_buy_var, font=FONT, width=10).pack(side="right", padx=6)
        ttk.Label(form_row, text="سعر البيع:").pack(side="right", padx=6)
        self.rate_sell_var = tk.StringVar()
        Entry(form_row, textvariable=self.rate_sell_var, font=FONT, width=10).pack(side="right", padx=6)
        RoundedButton(form_row, text="💾 حفظ السعر", style="Success.TButton", command=self.save_rate).pack(side="right", padx=6)

        self.rates_cards_frame = ttk.Frame(rates_frame)
        self.rates_cards_frame.pack(fill="x", padx=10, pady=(0, 12))

        self.scroll = ScrollableFrame(self)
        self.scroll.pack(fill="both", expand=True, padx=20, pady=20)
        self.container = self.scroll.inner
        self._last_data = {}

    def apply_filter(self):
        self._apply_requested = True
        self.refresh()

    def clear_filter(self):
        self._apply_requested = False
        self.refresh()

    def save_rate(self):
        currency = self.rate_currency_picker.get_code()
        try:
            buy = float(self.rate_buy_var.get())
            sell = float(self.rate_sell_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال سعري بيع وشراء صحيحين")
            return
        self.db.set_rate(currency, buy, sell)
        self.rate_buy_var.set("")
        self.rate_sell_var.set("")
        self.refresh_rates_board()

    def refresh_rates_board(self):
        for w in self.rates_cards_frame.winfo_children():
            w.destroy()
        rates = self.db.get_rates()
        if not rates:
            ttk.Label(self.rates_cards_frame, text="لم تُضف أي أسعار بعد.", foreground=TEXT_MUTED).pack(anchor="e")
            return
        for r in rates:
            card = RoundedCard(self.rates_cards_frame, width=190, height=100)
            card.pack(side="right", padx=8, pady=4)
            tk.Label(card.body, text=currency_symbol(r["currency"]), font=(FONT_NAME, 21, "bold"),
                     bg=CARD_BG, fg=PRIMARY).pack(pady=(10, 2))
            tk.Label(card.body, text=f"شراء: {fmt(r['buy_rate'])}", font=FONT_SMALL,
                     bg=CARD_BG, fg=GREEN).pack()
            tk.Label(card.body, text=f"بيع: {fmt(r['sell_rate'])}", font=FONT_SMALL,
                     bg=CARD_BG, fg=RED).pack()

    def _card(self, parent, title, value, color):
        card = RoundedCard(parent, width=250, height=110)
        tk.Label(card.body, text=title, font=FONT_BOLD, bg=CARD_BG, fg=TEXT_DARK,
                 wraplength=220, justify="center").pack(pady=(12, 4), padx=10)
        tk.Label(card.body, text=value, font=(FONT_NAME, 19, "bold"), bg=CARD_BG, fg=color,
                 wraplength=220, justify="center").pack(pady=(0, 10), padx=10)
        return card

    def refresh(self):
        self.refresh_rates_board()
        for w in self.container.winfo_children():
            w.destroy()

        date_from = None
        date_to = None
        date_to_raw = None
        if self._apply_requested:
            date_from = self.date_from_picker.get() or None
            date_to_raw = self.date_to_picker.get() or None
            date_to = f"{date_to_raw} 23:59:59" if date_to_raw else None

        if self._apply_requested:
            # ضمن فترة محددة: حركة العمليات فقط خلال هذه الفترة (لا يشمل الرصيد
            # الحي للحوالات بالأجل المفتوحة، لأنه رصيد لحظي وليس حركة ضمن فترة)
            op_totals = self.db.totals_person_operations(date_from, date_to)
        else:
            # بدون تصفية: الرصيد الفعلي الكامل الحالي، بنفس الرقم الظاهر في
            # قائمة الأشخاص وملف كل شخص (يشمل الحوالات بالأجل المفتوحة)
            op_totals = self.db.totals_all_persons_combined()
        car_totals = self.db.totals_all_car_persons(date_from, date_to)
        profit = self.db.total_profit(date_from, date_to)
        n_persons = len(self.db.get_persons())
        ops_totals = self.db.totals_currency_ops(date_from, date_to)

        combined_to_us = op_totals["to_us"]
        combined_on_us = op_totals["on_us"]
        net_combined = op_totals["net"]

        # نجمع "لنا" من الأشخاص و"لنا" من السيارات كل على حدة (وكذلك "علينا") -
        # لا نُصفّي مستحقات نظام ضد مستحقات نظام آخر قبل الجمع، لأن ذلك قد يُخفي
        # المبلغين معاً خطأً إذا تقاربا أو تساويا بنفس العملة
        grand_to_us = dict(combined_to_us)
        for cur, amt in car_totals["to_us"].items():
            grand_to_us[cur] = grand_to_us.get(cur, 0) + amt
        grand_on_us = dict(combined_on_us)
        for cur, amt in car_totals["on_us"].items():
            grand_on_us[cur] = grand_on_us.get(cur, 0) + amt
        grand_net = {cur: grand_to_us.get(cur, 0) - grand_on_us.get(cur, 0)
                     for cur in set(grand_to_us) | set(grand_on_us)}
        grand_net = order_currency_map(grand_net)

        self._last_data = {
            "n_persons": n_persons, "profit": profit,
            "currency_ops_totals": ops_totals,
            "combined_to_us": combined_to_us, "combined_on_us": combined_on_us, "net_combined": net_combined,
            "car_to_us": car_totals["to_us"], "car_on_us": car_totals["on_us"], "car_net": car_totals["net"],
            "grand_to_us": order_currency_map(grand_to_us), "grand_on_us": order_currency_map(grand_on_us),
            "grand_net": grand_net,
            "date_from": date_from, "date_to": date_to_raw,
        }

        if date_from or date_to_raw:
            period_text = f"الفترة المعروضة: من {date_from or 'البداية'} إلى {date_to_raw or 'اليوم'}"
            ttk.Label(self.container, text=period_text, font=FONT_BOLD, foreground=PRIMARY).pack(anchor="e", pady=(0, 8))

        top = ttk.Frame(self.container)
        top.pack(fill="x", pady=10)

        self._card(top, "عدد الأشخاص المسجلين", str(n_persons), PRIMARY).pack(side="right", padx=10, fill="x", expand=True)
        self._card(top, "إجمالي الأرباح (بيع/شراء العملات) دينار عراقي", fmt(profit), GREEN).pack(side="right", padx=10, fill="x", expand=True)

        combined_title = ("💰 إجمالي حسابات الأشخاص (حركة العمليات ضمن الفترة المحددة فقط)"
                           if self._apply_requested else
                           "💰 إجمالي حسابات الأشخاص (الرصيد الفعلي الحالي - شامل الحوالات بالأجل المفتوحة)")
        combined_label = ttk.Label(self.container, text=combined_title, font=FONT_BOLD, foreground=PRIMARY)
        combined_label.pack(anchor="e", pady=(14, 4))
        combined_row = ttk.Frame(self.container)
        combined_row.pack(fill="x", pady=(0, 10))
        self._card(combined_row, "الإجمالي الكلي لنا",
                   fmt_currency_map(combined_to_us), GREEN).pack(side="right", padx=10, fill="x", expand=True)
        self._card(combined_row, "الإجمالي الكلي علينا",
                   fmt_currency_map(combined_on_us), RED).pack(side="right", padx=10, fill="x", expand=True)
        net_color = GREEN if sum(v for v in net_combined.values() if v) >= 0 else RED
        self._card(combined_row, "الصافي النهائي (لنا - علينا)",
                   fmt_currency_map(net_combined) if net_combined else "لا توجد أرصدة", net_color).pack(
            side="right", padx=10, fill="x", expand=True)

        car_label = ttk.Label(self.container, text="🚘 إجمالي حسابات السيارات (بيع وشراء سيارات)",
                               font=FONT_BOLD, foreground=PRIMARY)
        car_label.pack(anchor="e", pady=(14, 4))
        car_row = ttk.Frame(self.container)
        car_row.pack(fill="x", pady=(0, 10))
        self._card(car_row, "الإجمالي الكلي لنا",
                   fmt_currency_map(car_totals["to_us"]), GREEN).pack(side="right", padx=10, fill="x", expand=True)
        self._card(car_row, "الإجمالي الكلي علينا",
                   fmt_currency_map(car_totals["on_us"]), RED).pack(side="right", padx=10, fill="x", expand=True)
        car_net_color = GREEN if sum(v for v in car_totals["net"].values() if v) >= 0 else RED
        self._card(car_row, "الصافي (لنا - علينا)",
                   fmt_currency_map(car_totals["net"]) if car_totals["net"] else "لا توجد أرصدة",
                   car_net_color).pack(side="right", padx=10, fill="x", expand=True)

        grand_label = ttk.Label(self.container, text="🧮 الإجمالي الشامل لكل الحسابات (أشخاص + سيارات)",
                                 font=FONT_BOLD, foreground=PRIMARY)
        grand_label.pack(anchor="e", pady=(14, 4))
        grand_row = ttk.Frame(self.container)
        grand_row.pack(fill="x", pady=(0, 10))
        self._card(grand_row, "الإجمالي الشامل لنا",
                   fmt_currency_map(self._last_data["grand_to_us"]), GREEN).pack(side="right", padx=10, fill="x", expand=True)
        self._card(grand_row, "الإجمالي الشامل علينا",
                   fmt_currency_map(self._last_data["grand_on_us"]), RED).pack(side="right", padx=10, fill="x", expand=True)
        grand_net_color = GREEN if sum(v for v in self._last_data["grand_net"].values() if v) >= 0 else RED
        self._card(grand_row, "الصافي الشامل (لنا - علينا)",
                   fmt_currency_map(self._last_data["grand_net"]) if self._last_data["grand_net"] else "لا توجد أرصدة",
                   grand_net_color).pack(side="right", padx=10, fill="x", expand=True)

        detail_frame = ttk.LabelFrame(self.container, text="تفاصيل أرباح البيع والشراء حسب العملة")
        detail_frame.pack(fill="both", expand=True, pady=15)
        cols = ("currency", "operation", "total_amount", "total_iqd", "total_profit")
        headers = {"currency": "العملة", "operation": "العملية", "total_amount": "إجمالي الكمية",
                   "total_iqd": "إجمالي دينار عراقي", "total_profit": "إجمالي الربح"}
        tree = ttk.Treeview(detail_frame, columns=cols, show="headings", height=6)
        for c in cols:
            tree.heading(c, text=headers[c])
            tree.column(c, width=150, anchor="center")
        tree["displaycolumns"] = cols[::-1]  # عرض الأعمدة من اليمين لليسار (RTL)
        tree.pack(fill="both", expand=True, padx=10, pady=10)
        for r in ops_totals:
            tree.insert("", "end", values=(currency_symbol(r["currency"]), r["operation"], fmt(r["total_amount"]),
                                            fmt(r["total_iqd"]), fmt(r["total_profit"])))

    def print_report(self):
        d = self._last_data
        if not d:
            return

        summary_rows = [
            ["عدد الأشخاص المسجلين", str(d["n_persons"])],
            ["إجمالي الأرباح (بيع/شراء العملات) دينار عراقي", fmt(d["profit"])],
            ["💰 الإجمالي الكلي لنا", fmt_currency_map(d["combined_to_us"])],
            ["💰 الإجمالي الكلي علينا", fmt_currency_map(d["combined_on_us"])],
            ["💰 الصافي النهائي (لنا - علينا)", fmt_currency_map(d["net_combined"])],
            ["🚘 إجمالي حسابات السيارات - لنا", fmt_currency_map(d["car_to_us"])],
            ["🚘 إجمالي حسابات السيارات - علينا", fmt_currency_map(d["car_on_us"])],
            ["🚘 صافي حسابات السيارات (لنا - علينا)", fmt_currency_map(d["car_net"])],
            ["🧮 الإجمالي الشامل لنا (أشخاص + سيارات)", fmt_currency_map(d["grand_to_us"])],
            ["🧮 الإجمالي الشامل علينا (أشخاص + سيارات)", fmt_currency_map(d["grand_on_us"])],
            ["🧮 الصافي الشامل (لنا - علينا)", fmt_currency_map(d["grand_net"])],
        ]
        detail_headers = ["العملة", "العملية", "إجمالي الكمية", "إجمالي دينار عراقي", "إجمالي الربح"]
        detail_rows = [[currency_symbol(r["currency"]), r["operation"], fmt(r["total_amount"]),
                         fmt(r["total_iqd"]), fmt(r["total_profit"])] for r in d["currency_ops_totals"]]

        sections = [
            ("الملخص العام", ["البند", "القيمة"], summary_rows),
            ("تفاصيل أرباح البيع والشراء حسب العملة", detail_headers, detail_rows),
        ]
        subtitle = ""
        if d.get("date_from") or d.get("date_to"):
            subtitle = f"الفترة: من {d.get('date_from') or 'البداية'} إلى {d.get('date_to') or 'اليوم'}"
        open_print_preview("التقرير المالي الشامل", sections, subtitle=subtitle)


# =====================================================================
# نافذة الملف الشامل للشخص
# =====================================================================
# =====================================================================
# نوافذ إضافة عملية مباشرة لشخص محدد (تُستخدم من داخل ملف الشخص الشامل)
# لا تحتاج اختيار الشخص لأنه معروف مسبقاً من النافذة التي فُتحت منها
# =====================================================================
class AddDebtDialog(ModalDialog):
    def __init__(self, master, db, person_id, person_name, on_saved=None):
        super().__init__(master)
        self.db = db
        self.person_id = person_id
        self.on_saved = on_saved
        self.title(f"إضافة دين جديد - {person_name}")
        self.geometry("380x560")
        self.configure(bg=BG)
        self.resizable(False, False)

        ttk.Label(self, text="الاتجاه:").pack(anchor="e", padx=20, pady=(18, 2))
        self.direction_var = tk.StringVar(value="لنا")
        Combobox(self, textvariable=self.direction_var, values=["لنا", "علينا"],
                     state="readonly", font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="العملة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.currency_picker = CurrencyPicker(self, default="IQD", codes=["IQD", "USD", "EUR"])
        self.currency_picker.pack(anchor="e", padx=20)

        ttk.Label(self, text="المبلغ:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount_var = tk.StringVar()
        Entry(self, textvariable=self.amount_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="الوصف:").pack(anchor="e", padx=20, pady=(10, 2))
        self.desc_var = tk.StringVar()
        Entry(self, textvariable=self.desc_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(self)
        self.date_picker.pack(anchor="e", padx=20)

        ttk.Label(self, text="تاريخ السداد المتوقع (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        due_frame = ttk.Frame(self)
        due_frame.pack(anchor="e", padx=20, fill="x")
        self.due_date_check_var = tk.BooleanVar(value=False)
        Checkbutton(due_frame, variable=self.due_date_check_var, text="تحديد").pack(anchor="e")
        self.due_date_picker = DateTimePicker(due_frame, show_time=False)
        self.due_date_picker.pack(anchor="e", pady=(4, 0))

        RoundedButton(self, text="➕ إضافة الدين", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(380)
        self.grab_set()

    def save(self):
        try:
            amount = float(self.amount_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ صحيح")
            return
        due_date = self.due_date_picker.get() if self.due_date_check_var.get() else None
        self.db.add_debt(self.person_id, self.direction_var.get(), self.currency_picker.get_code(),
                          amount, self.desc_var.get(), self.date_picker.get() or now_str(), due_date=due_date)
        if self.on_saved:
            self.on_saved()
        self.destroy()


class EditDebtDialog(ModalDialog):
    """تعديل دين موجود - معبأة مسبقاً بالقيم الحالية"""

    def __init__(self, master, db, debt_row, on_saved=None):
        super().__init__(master)
        self.db = db
        self.debt_row = debt_row
        self.on_saved = on_saved
        self.title(f"✏ تعديل دين - {debt_row['person_name']}")
        self.geometry("380x560")
        self.configure(bg=BG)
        self.resizable(False, False)

        ttk.Label(self, text="الاتجاه:").pack(anchor="e", padx=20, pady=(18, 2))
        self.direction_var = tk.StringVar(value=debt_row["direction"])
        Combobox(self, textvariable=self.direction_var, values=["لنا", "علينا"],
                     state="readonly", font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="العملة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.currency_picker = CurrencyPicker(self, default=debt_row["currency"], codes=["IQD", "USD", "EUR"])
        self.currency_picker.pack(anchor="e", padx=20)

        ttk.Label(self, text=f"المبلغ (المسدد سابقاً: {fmt(debt_row['paid_amount'])}):").pack(
            anchor="e", padx=20, pady=(10, 2))
        self.amount_var = tk.StringVar(value=str(debt_row["amount"]))
        Entry(self, textvariable=self.amount_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="الوصف:").pack(anchor="e", padx=20, pady=(10, 2))
        self.desc_var = tk.StringVar(value=debt_row["description"] or "")
        Entry(self, textvariable=self.desc_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(self, initial=debt_row["date"])
        self.date_picker.pack(anchor="e", padx=20)

        ttk.Label(self, text="تاريخ السداد المتوقع (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        due_frame = ttk.Frame(self)
        due_frame.pack(anchor="e", padx=20, fill="x")
        self.due_date_check_var = tk.BooleanVar(value=bool(debt_row["due_date"]))
        Checkbutton(due_frame, variable=self.due_date_check_var, text="تحديد").pack(anchor="e")
        self.due_date_picker = DateTimePicker(due_frame, show_time=False, initial=debt_row["due_date"])
        self.due_date_picker.pack(anchor="e", pady=(4, 0))

        RoundedButton(self, text="💾 حفظ التعديلات", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(380)
        self.grab_set()

    def save(self):
        try:
            amount = float(self.amount_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ صحيح")
            return
        due_date = self.due_date_picker.get() if self.due_date_check_var.get() else None
        try:
            self.db.update_debt(self.debt_row["id"], self.direction_var.get(), self.currency_picker.get_code(),
                                 amount, self.desc_var.get(), self.date_picker.get() or now_str(), due_date=due_date)
        except ValueError as e:
            messagebox.showerror("لا يمكن التعديل", str(e))
            return
        if self.on_saved:
            self.on_saved()
        self.destroy()


class AddAmanahDialog(ModalDialog):
    def __init__(self, master, db, person_id, person_name, on_saved=None):
        super().__init__(master)
        self.db = db
        self.person_id = person_id
        self.on_saved = on_saved
        self.title(f"إضافة أمانة جديدة - {person_name}")
        self.geometry("400x600")
        self.configure(bg=BG)
        self.resizable(False, False)

        ttk.Label(self, text="الوصف:").pack(anchor="e", padx=20, pady=(18, 2))
        self.desc_var = tk.StringVar()
        Entry(self, textvariable=self.desc_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="العملة الأولى:").pack(anchor="e", padx=20, pady=(10, 2))
        self.currency1_picker = CurrencyPicker(self, default="USD", codes=["IQD", "USD", "EUR"])
        self.currency1_picker.pack(anchor="e", padx=20)

        ttk.Label(self, text="المبلغ الأول:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount1_var = tk.StringVar()
        Entry(self, textvariable=self.amount1_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="عملة ثانية (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.currency2_picker = CurrencyPicker(self, default=None, codes=["IQD", "USD", "EUR"], allow_none=True)
        self.currency2_picker.pack(anchor="e", padx=20)

        ttk.Label(self, text="المبلغ الثاني:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount2_var = tk.StringVar()
        Entry(self, textvariable=self.amount2_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(self)
        self.date_picker.pack(anchor="e", padx=20)

        RoundedButton(self, text="➕ إضافة الأمانة", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(400)
        self.grab_set()

    def save(self):
        try:
            amount1 = float(self.amount1_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ أول صحيح")
            return
        currency2 = self.currency2_picker.get_code()
        amount2 = 0
        if currency2:
            try:
                amount2 = float(self.amount2_var.get())
            except ValueError:
                messagebox.showerror("خطأ", "الرجاء إدخال المبلغ الثاني بشكل صحيح، أو اختر (بدون عملة ثانية)")
                return
            if currency2 == self.currency1_picker.get_code():
                messagebox.showerror("خطأ", "الرجاء اختيار عملة ثانية مختلفة عن الأولى")
                return
        self.db.add_amanah(self.person_id, self.currency1_picker.get_code(), amount1, self.desc_var.get(),
                            self.date_picker.get() or now_str(), currency2=currency2, amount2=amount2)
        if self.on_saved:
            self.on_saved()
        self.destroy()


class EditAmanahDialog(ModalDialog):
    """تعديل أمانة موجودة - معبأة مسبقاً بالقيم الحالية"""

    def __init__(self, master, db, amanah_row, on_saved=None):
        super().__init__(master)
        self.db = db
        self.amanah_row = amanah_row
        self.on_saved = on_saved
        self.title(f"✏ تعديل أمانة - {amanah_row['person_name']}")
        self.geometry("420x620")
        self.configure(bg=BG)
        self.resizable(False, False)

        ttk.Label(self, text="الوصف:").pack(anchor="e", padx=20, pady=(18, 2))
        self.desc_var = tk.StringVar(value=amanah_row["description"] or "")
        Entry(self, textvariable=self.desc_var, font=FONT, justify="right").pack(fill="x", padx=20)

        r1 = amanah_row["returned_amount"]
        ttk.Label(self, text=f"العملة الأولى (مسحوب منها: {fmt(r1)}):").pack(anchor="e", padx=20, pady=(10, 2))
        self.currency1_picker = CurrencyPicker(self, default=amanah_row["currency"], codes=["IQD", "USD", "EUR"])
        if r1 > 0:
            self.currency1_picker.set_state("disabled")
        self.currency1_picker.pack(anchor="e", padx=20)

        ttk.Label(self, text="المبلغ الأول:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount1_var = tk.StringVar(value=str(amanah_row["amount"]))
        Entry(self, textvariable=self.amount1_var, font=FONT, justify="right").pack(fill="x", padx=20)

        r2 = amanah_row["returned_amount2"] or 0
        ttk.Label(self, text=f"عملة ثانية (اختياري) (مسحوب منها: {fmt(r2)}):").pack(
            anchor="e", padx=20, pady=(10, 2))
        self.currency2_picker = CurrencyPicker(self, default=amanah_row["currency2"], codes=["IQD", "USD", "EUR"],
                                                allow_none=True)
        if r2 > 0:
            self.currency2_picker.set_state("disabled")
        self.currency2_picker.pack(anchor="e", padx=20)

        ttk.Label(self, text="المبلغ الثاني:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount2_var = tk.StringVar(value=str(amanah_row["amount2"] or ""))
        Entry(self, textvariable=self.amount2_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(self, initial=amanah_row["date"])
        self.date_picker.pack(anchor="e", padx=20)

        RoundedButton(self, text="💾 حفظ التعديلات", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(420)
        self.grab_set()

    def save(self):
        try:
            amount1 = float(self.amount1_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ أول صحيح")
            return
        currency2 = self.currency2_picker.get_code()
        amount2 = 0
        if currency2:
            try:
                amount2 = float(self.amount2_var.get())
            except ValueError:
                messagebox.showerror("خطأ", "الرجاء إدخال المبلغ الثاني بشكل صحيح، أو اختر (بدون عملة ثانية)")
                return
            if currency2 == self.currency1_picker.get_code():
                messagebox.showerror("خطأ", "الرجاء اختيار عملة ثانية مختلفة عن الأولى")
                return
        try:
            self.db.update_amanah(self.amanah_row["id"], self.currency1_picker.get_code(), amount1,
                                   self.desc_var.get(), self.date_picker.get() or now_str(),
                                   currency2=currency2, amount2=amount2)
        except ValueError as e:
            messagebox.showerror("لا يمكن التعديل", str(e))
            return
        if self.on_saved:
            self.on_saved()
        self.destroy()


class AccountStatementDialog(ModalDialog):
    """سحب كشف حساب جديد: يسجّل نقطة تصفية/فحص بالرصيد اللحظي الحالي (لنا/
    علينا/الصافي)، لتمييز العمليات اللاحقة لها عن السابقة بسهولة لاحقاً"""

    def __init__(self, master, db, person_id, person_name, on_saved=None):
        super().__init__(master)
        self.db = db
        self.person_id = person_id
        self.person_name = person_name
        self.on_saved = on_saved
        self.title(f"📋 سحب كشف حساب جديد - {person_name}")
        self.geometry("420x420")
        self.configure(bg=BG)
        self.resizable(False, False)

        balance = db.get_person_combined_balance(person_id)
        tk.Label(self, text="الرصيد الحالي الذي سيُسجَّل في هذا الكشف:", font=FONT_BOLD,
                 bg=BG, fg=TEXT_DARK).pack(pady=(18, 8))

        preview = ttk.LabelFrame(self, text="معاينة الرصيد اللحظي")
        preview.pack(fill="x", padx=20, pady=(0, 10))
        tk.Label(preview, text=f"الإجمالي لنا: {fmt_currency_map(balance['to_us'])}",
                 font=FONT, bg=BG, fg=GREEN, justify="right").pack(anchor="e", padx=10, pady=(8, 2))
        tk.Label(preview, text=f"الإجمالي علينا: {fmt_currency_map(balance['on_us'])}",
                 font=FONT, bg=BG, fg=RED, justify="right").pack(anchor="e", padx=10, pady=2)
        net_color = GREEN if sum(v for v in balance["net"].values() if v) >= 0 else RED
        tk.Label(preview, text=f"الصافي: {fmt_currency_map(balance['net'])}",
                 font=FONT_BOLD, bg=BG, fg=net_color, justify="right").pack(anchor="e", padx=10, pady=(2, 8))

        ttk.Label(self, text="تاريخ الكشف:").pack(anchor="e", padx=20, pady=(6, 2))
        self.date_picker = DateTimePicker(self, show_time=False)
        self.date_picker.pack(anchor="e", padx=20)

        ttk.Label(self, text="ملاحظات (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.notes_var = tk.StringVar()
        Entry(self, textvariable=self.notes_var, font=FONT, justify="right").pack(fill="x", padx=20)

        RoundedButton(self, text="✔ تسجيل الكشف وطباعته", style="Success.TButton",
                      command=self.save).pack(pady=20)

        self._finalize_size(420)
        self.grab_set()

    def save(self):
        date = self.date_picker.get() or now_str()
        sid = self.db.add_account_statement(self.person_id, date, self.notes_var.get())
        statement = self.db.get_last_account_statement(self.person_id)
        if self.on_saved:
            self.on_saved()
        print_account_statement(self.person_name, statement)
        self.destroy()


class AccountStatementsHistoryWindow(ModalDialog):
    """سجل كل كشوفات الحساب السابقة لشخص معين، مع إمكانية عرض تفاصيل كل كشف
    أو طباعته مجدداً أو حذفه"""

    def __init__(self, master, db, person_id, person_name):
        super().__init__(master)
        self.db = db
        self.person_id = person_id
        self.person_name = person_name
        self.title(f"📜 سجل كشوفات الحساب - {person_name}")
        self.geometry("620x460")
        self.configure(bg=BG)

        top = ttk.Frame(self)
        top.pack(fill="x", padx=12, pady=8)
        RoundedButton(top, text="🖨 طباعة الكشف المحدد", style="Secondary.TButton",
                      command=self.print_selected).pack(side="right", padx=4)
        RoundedButton(top, text="🗑 حذف الكشف المحدد", style="Danger.TButton",
                      command=self.delete_selected).pack(side="right", padx=4)

        cols = ("id", "date", "to_us", "on_us", "net", "notes")
        headers = {"id": "#", "date": "التاريخ", "to_us": "لنا", "on_us": "علينا",
                   "net": "الصافي", "notes": "ملاحظات"}
        widths = {"id": 40, "date": 100, "to_us": 130, "on_us": 130, "net": 130, "notes": 160}
        self.tree = ttk.Treeview(self, columns=cols, show="headings", height=12)
        for c in cols:
            self.tree.heading(c, text=headers[c])
            self.tree.column(c, width=widths[c], anchor="center")
        self.tree["displaycolumns"] = cols[::-1]
        self.tree.tag_configure("even", background=ROW_ALT)
        self.tree.pack(fill="both", expand=True, padx=12, pady=8)

        self.refresh()
        self._finalize_size(620)

    def refresh(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        for idx, s in enumerate(self.db.get_account_statements(self.person_id)):
            snap = s["balance_snapshot"]
            self.tree.insert("", "end", iid=s["id"], tags=("even",) if idx % 2 == 0 else (), values=(
                s["id"], s["date"] or "", fmt_currency_map(snap.get("to_us", {})),
                fmt_currency_map(snap.get("on_us", {})), fmt_currency_map(snap.get("net", {})),
                s["notes"] or ""))

    def get_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر كشفاً من القائمة أولاً")
            return None
        return int(sel[0])

    def print_selected(self):
        sid = self.get_selected()
        if sid is None:
            return
        statement = next((s for s in self.db.get_account_statements(self.person_id) if s["id"] == sid), None)
        if statement:
            print_account_statement(self.person_name, statement)

    def delete_selected(self):
        sid = self.get_selected()
        if sid is None:
            return
        if messagebox.askyesno("تأكيد", "هل تريد حذف هذا الكشف من السجل؟ (لن يؤثر هذا على أي دين أو أمانة فعلية)"):
            self.db.delete_account_statement(sid)
            self.refresh()


class GeneralTreasuryEntryDialog(ModalDialog):
    """إدخال حركة خزينة عامة (صرف أو قبض) غير مرتبطة بأي شخص - للمصاريف
    والإيرادات العامة كالإيجارات والصيانة والفواتير والرواتب، بنفس أسلوب
    برامج المحاسبة الاحترافية"""

    def __init__(self, master, db, on_saved=None):
        super().__init__(master)
        self.db = db
        self.on_saved = on_saved
        self.op_type_var = tk.StringVar(value="سحب")

        self.title("💵 إدخال حركة خزينة عامة")
        self.geometry("440x560")
        self.configure(bg=BG)
        self.resizable(False, False)

        type_frame = tk.Frame(self, bg=BG)
        type_frame.pack(fill="x", padx=20, pady=(18, 10))
        self.expense_btn = RoundedButton(type_frame, text="🔴 صرف (مصروف)", style="Danger.TButton",
                                          command=lambda: self._set_type("سحب"))
        self.expense_btn.pack(side="right", fill="x", expand=True, padx=(4, 0))
        self.income_btn = RoundedButton(type_frame, text="🟢 قبض (إيراد)", style="Success.TButton",
                                         command=lambda: self._set_type("قبض"))
        self.income_btn.pack(side="right", fill="x", expand=True, padx=(0, 4))

        ttk.Label(self, text="العملة:").pack(anchor="e", padx=20, pady=(4, 2))
        self.currency_combo = CurrencyPicker(self, default="IQD", codes=["IQD", "USD"])
        self.currency_combo.pack(fill="x", padx=20)

        ttk.Label(self, text="المبلغ:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount_var = tk.StringVar()
        Entry(self, textvariable=self.amount_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="البند:").pack(anchor="e", padx=20, pady=(10, 2))
        self.category_var = tk.StringVar()
        self.category_combo = Combobox(self, textvariable=self.category_var, state="normal",
                                        font=FONT, justify="right")
        self.category_combo.pack(fill="x", padx=20)
        self._refresh_categories()

        ttk.Label(self, text="ملاحظات (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.desc_var = tk.StringVar()
        Entry(self, textvariable=self.desc_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(self)
        self.date_picker.pack(anchor="e", padx=20)

        RoundedButton(self, text="💾 حفظ الحركة", style="Success.TButton", command=self.save).pack(pady=22)

        self._set_type("سحب")
        self._finalize_size(440)
        self.grab_set()

    def _set_type(self, t):
        self.op_type_var.set(t)
        self._refresh_categories()

    def _refresh_categories(self):
        cats = (self.db.DEFAULT_EXPENSE_CATEGORIES if self.op_type_var.get() == "سحب"
                else self.db.DEFAULT_INCOME_CATEGORIES)
        self.category_combo.configure(values=cats)
        if self.category_var.get() not in cats:
            self.category_var.set(cats[0])

    def save(self):
        try:
            amount = float(self.amount_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ صحيح")
            return
        if amount <= 0:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ أكبر من صفر")
            return
        category = self.category_var.get().strip() or "أخرى"
        self.db.add_general_treasury_entry(
            self.op_type_var.get(), self.currency_combo.get_code(), amount, category,
            self.desc_var.get(), self.date_picker.get() or now_str())
        messagebox.showinfo("تم بنجاح", f"سُجِّلت حركة {self.op_type_var.get()} بمبلغ "
                             f"{fmt(amount)} {currency_symbol(self.currency_combo.get_code())} بنجاح.")
        if self.on_saved:
            self.on_saved()
        self.destroy()


class ReceiveDisburseDialog(ModalDialog):
    """نافذة موحّدة لعمليتي "قبض" و"سحب" مبلغ من/لشخص - كل عملية تُسجَّل وحدها
    كسطر مستقل في سجل عمليات الشخص، دون أي توزيع على ديون أو أمانات، والرصيد
    (لنا/علينا) هو ببساطة مجموع كل العمليات المسجَّلة"""

    NO_TRANSFER_CHOICE = "— بدون ربط بحوالة —"

    def __init__(self, master, db, person_id, person_name, mode, on_saved=None):
        super().__init__(master)
        self.db = db
        self.person_id = person_id
        self.mode = mode  # "receive" = قبض / "disburse" = سحب
        self.on_saved = on_saved
        self._selected_transfer = None  # عنصر من open_transfers إن اختير المستخدم ربط الدفعة بحوالة بالأجل

        if mode == "receive":
            title_text = f"📥 قبض من {person_name}"
            btn_text, btn_style = "✔ تنفيذ القبض", "Success.TButton"
            self.open_transfers = db.get_person_open_transfers_for_receipt(person_id)
        else:
            title_text = f"📤 سحب لـ {person_name}"
            btn_text, btn_style = "✔ تنفيذ السحب", "Danger.TButton"
            self.open_transfers = []

        self.title(title_text)
        self.geometry("420x420")
        self.configure(bg=BG)
        self.resizable(False, False)

        ttk.Label(self, text="العملة:").pack(anchor="e", padx=20, pady=(18, 2))
        self.currency_combo = CurrencyPicker(self, default="USD", codes=["USD", "IQD"],
                                              command=self._update_balance_label)
        self.currency_combo.pack(fill="x", padx=20)

        self.balance_label = tk.Label(self, font=FONT_BOLD, bg=BG, fg=PRIMARY, wraplength=380, justify="center")
        self.balance_label.pack(pady=(8, 4))

        if self.open_transfers:
            ttk.Label(self, text="ربط بحوالة بالأجل (اختياري - لمعرفة الباقي وإضافة عمولة التأخير):").pack(
                anchor="e", padx=20, pady=(6, 2))
            self._transfer_choices = {self.NO_TRANSFER_CHOICE: None}
            for item in self.open_transfers:
                t = item["transfer"]
                label = (f"حوالة #{t['id']} - {t['destination'] or 'بدون وجهة'} - "
                         f"الباقي: {fmt(item['remaining'])} {currency_symbol(t['currency'])}")
                self._transfer_choices[label] = item
            self.transfer_var = tk.StringVar(value=self.NO_TRANSFER_CHOICE)
            self.transfer_combo = Combobox(self, textvariable=self.transfer_var,
                                            values=list(self._transfer_choices.keys()),
                                            state="readonly", font=FONT_SMALL, justify="right",
                                            command=self._on_transfer_selected)
            self.transfer_combo.pack(fill="x", padx=20)

            self.transfer_info_label = tk.Label(self, font=FONT_SMALL, bg=BG, fg=AMBER_DARK,
                                                 wraplength=380, justify="center")
            self.transfer_info_label.pack(pady=(2, 0))
        else:
            self.transfer_var = None

        ttk.Label(self, text="المبلغ:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount_var = tk.StringVar()
        self.amount_var.trace_add("write", self._on_amount_changed)
        Entry(self, textvariable=self.amount_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="الوصف (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.desc_var = tk.StringVar()
        Entry(self, textvariable=self.desc_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(self)
        self.date_picker.pack(anchor="e", padx=20)
        if self.transfer_var is not None:
            self.date_picker.text_var.trace_add("write", self._on_amount_changed)

        RoundedButton(self, text=btn_text, style=btn_style, command=self.save).pack(pady=22)

        self._update_balance_label()
        self._finalize_size(420)
        self.grab_set()

    def _on_transfer_selected(self, choice=None):
        choice = self.transfer_var.get()
        item = self._transfer_choices.get(choice)
        self._selected_transfer = item
        if item:
            t = item["transfer"]
            self.currency_combo.set_code(t["currency"])
            self.currency_combo.set_state("disabled")
            self.amount_var.set(fmt(item["remaining"]).replace(",", ""))
        else:
            self.currency_combo.set_state("normal")
            self.transfer_info_label.config(text="")
        self._update_balance_label()

    def _on_amount_changed(self, *args):
        if not self._selected_transfer:
            return
        try:
            amount = float(self.amount_var.get())
        except ValueError:
            self.transfer_info_label.config(text="")
            return
        t = self._selected_transfer["transfer"]
        remaining = self._selected_transfer["remaining"]
        date = self.date_picker.get() or now_str()
        commission = self.db.calc_transfer_installment_commission(t["id"], amount, date)
        note = "" if amount <= remaining + 0.0001 else "  ⚠ يتجاوز المتبقي على الحوالة!"
        self.transfer_info_label.config(
            text=f"الباقي على الحوالة: {fmt(remaining)} {currency_symbol(t['currency'])}   |   "
                 f"العمولة المطبَّقة على هذا المبلغ: {fmt(commission)} {currency_symbol(t['currency'])}{note}")

    def _update_balance_label(self, choice=None):
        cur = self.currency_combo.get_code()
        balance = self.db.get_person_combined_balance(self.person_id)
        to_us = balance["to_us"].get(cur, 0)
        on_us = balance["on_us"].get(cur, 0)
        if self.mode == "receive":
            self.balance_label.config(
                text=f"الرصيد الحالي المستحق منه بهذه العملة: {fmt(to_us)} {currency_symbol(cur)}\n"
                     f"(المستحق له حالياً: {fmt(on_us)} {currency_symbol(cur)})")
        else:
            self.balance_label.config(
                text=f"الرصيد الحالي المستحق له بهذه العملة: {fmt(on_us)} {currency_symbol(cur)}\n"
                     f"(المستحق منه حالياً: {fmt(to_us)} {currency_symbol(cur)})")

    def save(self):
        try:
            amount = float(self.amount_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ صحيح")
            return
        if amount <= 0:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ أكبر من صفر")
            return

        currency = self.currency_combo.get_code()
        date = self.date_picker.get() or now_str()
        desc = self.desc_var.get()
        commission_line = ""

        if self._selected_transfer:
            t = self._selected_transfer["transfer"]
            try:
                commission = self.db.apply_transfer_payment(t["id"], amount, desc, date)
            except ValueError as e:
                messagebox.showerror("خطأ", str(e))
                return
            op_id = t["id"]
            op_type_text = "قبض (دفعة على حوالة بالأجل)"
            commission_line = f"\nالعمولة المُضافة على هذه الدفعة: {fmt(commission)} {currency_symbol(currency)}"
        elif self.mode == "receive":
            op_id = self.db.receive_from_person(self.person_id, currency, amount, desc, date)
            op_type_text = "قبض"
        else:
            op_id = self.db.disburse_to_person(self.person_id, currency, amount, desc, date)
            op_type_text = "سحب"

        new_balance = self.db.get_person_combined_balance(self.person_id)
        net = new_balance["net"].get(currency, 0)
        if net > 0:
            balance_line = f"الرصيد الآن: مستحق لنا {fmt(net)} {currency_symbol(currency)}"
        elif net < 0:
            balance_line = f"الرصيد الآن: مستحق عليه {fmt(-net)} {currency_symbol(currency)}"
        else:
            balance_line = "الرصيد الآن: متوازن (صفر)"
        messagebox.showinfo(f"تم تسجيل عملية {op_type_text} بنجاح",
                             f"عملية {op_type_text} رقم #{op_id} بمبلغ {fmt(amount)} {currency_symbol(currency)}"
                             f"{commission_line}\n\n{balance_line}")

        if self.on_saved:
            self.on_saved()
        self.destroy()


class EditPersonOperationDialog(ModalDialog):
    """تعديل عملية قبض/سحب موجودة (لتصحيح خطأ في مبلغ أو تاريخ أو وصف)"""

    def __init__(self, master, db, op_row, on_saved=None):
        super().__init__(master)
        self.db = db
        self.op_row = op_row
        self.on_saved = on_saved
        self.title(f"✏ تعديل عملية {op_row['type']} #{op_row['id']}")
        self.geometry("420x420")
        self.configure(bg=BG)
        self.resizable(False, False)

        ttk.Label(self, text="النوع:").pack(anchor="e", padx=20, pady=(18, 2))
        self.type_var = tk.StringVar(value=op_row["type"])
        Combobox(self, textvariable=self.type_var, values=["قبض", "سحب"], state="readonly",
                 font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="العملة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.currency_combo = CurrencyPicker(self, default=op_row["currency"], codes=["USD", "IQD"])
        self.currency_combo.pack(fill="x", padx=20)

        ttk.Label(self, text="المبلغ:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount_var = tk.StringVar(value=str(op_row["amount"]))
        Entry(self, textvariable=self.amount_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="الوصف (اختياري):").pack(anchor="e", padx=20, pady=(10, 2))
        self.desc_var = tk.StringVar(value=op_row["description"] or "")
        Entry(self, textvariable=self.desc_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(self, initial=op_row["date"])
        self.date_picker.pack(anchor="e", padx=20)

        RoundedButton(self, text="💾 حفظ التعديلات", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(420)
        self.grab_set()

    def save(self):
        try:
            amount = float(self.amount_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ صحيح")
            return
        if amount <= 0:
            messagebox.showerror("خطأ", "الرجاء إدخال مبلغ أكبر من صفر")
            return
        self.db.update_person_operation(self.op_row["id"], self.type_var.get(), self.currency_combo.get_code(),
                                         amount, self.desc_var.get(), self.date_picker.get() or now_str())
        if self.on_saved:
            self.on_saved()
        self.destroy()


class CommissionAgreementDialog(ModalDialog):
    """ضبط اتفاقية عمولة حوالات خاصة لشخص معين (نسبة عادية، نسبة تأخير، مهلة أيام)
    تُستخدم كقالب افتراضي يُملأ تلقائياً عند تسجيل حوالة بالأجل لهذا الشخص"""

    def __init__(self, master, db, person_id, person_name, on_saved=None):
        super().__init__(master)
        self.db = db
        self.person_id = person_id
        self.on_saved = on_saved
        self.title(f"⚙ اتفاقية عمولة الحوالات - {person_name}")
        self.geometry("420x420")
        self.configure(bg=BG)
        self.resizable(False, False)

        agreement = db.get_person_transfer_agreement(person_id)
        rate_normal = (agreement["default_commission_rate"] if agreement else None) or 10000
        rate_late = (agreement["default_commission_rate_late"] if agreement else None) or 15000
        grace_days = (agreement["default_grace_days"] if agreement else None)
        if grace_days is None:
            grace_days = 3

        tk.Label(self, text="تُستخدم هذه الاتفاقية تلقائياً عند تسجيل\nحوالة \"بالأجل\" لهذا الشخص",
                 font=FONT_SMALL, bg=BG, fg=TEXT_MUTED, justify="center").pack(pady=(18, 10))

        ttk.Label(self, text="العمولة لكل مليون خلال مهلة السماح:").pack(anchor="e", padx=20, pady=(6, 2))
        self.rate_normal_var = tk.StringVar(value=str(rate_normal))
        Entry(self, textvariable=self.rate_normal_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="العمولة لكل مليون بعد تجاوز المهلة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.rate_late_var = tk.StringVar(value=str(rate_late))
        Entry(self, textvariable=self.rate_late_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="مهلة السماح بالأيام:").pack(anchor="e", padx=20, pady=(10, 2))
        self.grace_days_var = tk.StringVar(value=str(grace_days))
        Entry(self, textvariable=self.grace_days_var, font=FONT, justify="right").pack(fill="x", padx=20)

        RoundedButton(self, text="💾 حفظ الاتفاقية", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(420)
        self.grab_set()

    def save(self):
        try:
            rate_normal = float(self.rate_normal_var.get())
            rate_late = float(self.rate_late_var.get())
            grace_days = int(self.grace_days_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال أرقام صحيحة")
            return
        self.db.set_person_transfer_agreement(self.person_id, rate_normal, rate_late, grace_days)
        if self.on_saved:
            self.on_saved()
        self.destroy()


class AddTransferDialog(ModalDialog):
    def __init__(self, master, db, person_id, person_name, on_saved=None):
        super().__init__(master)
        self.db = db
        self.person_id = person_id
        self.on_saved = on_saved
        self.title(f"إضافة حوالة جديدة - {person_name}")
        self.geometry("400x640")
        self.configure(bg=BG)
        self.resizable(False, False)

        self.scroll = ScrollableFrame(self)
        self.scroll.pack(fill="both", expand=True)
        body = self.scroll.inner

        ttk.Label(body, text="النوع:").pack(anchor="e", padx=20, pady=(18, 2))
        self.type_var = tk.StringVar(value="صادرة")
        Combobox(body, textvariable=self.type_var, values=["صادرة", "واردة"],
                     state="readonly", font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(body, text="العملة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.currency_picker = CurrencyPicker(body, default="USD", codes=["IQD", "USD", "EUR"])
        self.currency_picker.pack(anchor="e", padx=20)

        ttk.Label(body, text="المبلغ:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount_var = tk.StringVar()
        Entry(body, textvariable=self.amount_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(body, text="العمولة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.commission_var = tk.StringVar(value="0")
        self.commission_entry = Entry(body, textvariable=self.commission_var, font=FONT, justify="right")
        self.commission_entry.pack(fill="x", padx=20)

        self.is_credit_var = tk.BooleanVar(value=False)
        Checkbutton(body, variable=self.is_credit_var, text="حوالة بالأجل (عمولة تلقائية حسب مدة السداد)",
                    command=self._toggle_credit_fields).pack(anchor="e", padx=20, pady=(8, 2))

        agreement = db.get_person_transfer_agreement(person_id)
        default_rate_normal = (agreement["default_commission_rate"] if agreement else None) or 10000
        default_rate_late = (agreement["default_commission_rate_late"] if agreement else None) or 15000
        default_grace = (agreement["default_grace_days"] if agreement else None)
        if default_grace is None:
            default_grace = 3

        self.credit_frame = ttk.LabelFrame(body, text="تفاصيل العمولة بالأجل")
        self.credit_frame.pack(fill="x", padx=20, pady=(4, 2))
        ttk.Label(self.credit_frame, text="العمولة لكل مليون (خلال المهلة):").pack(anchor="e", padx=8, pady=(6, 2))
        self.rate_normal_var = tk.StringVar(value=str(default_rate_normal))
        self.rate_normal_entry = Entry(self.credit_frame, textvariable=self.rate_normal_var, font=FONT, justify="right")
        self.rate_normal_entry.pack(fill="x", padx=8)

        ttk.Label(self.credit_frame, text="العمولة لكل مليون (بعد تجاوز المهلة):").pack(anchor="e", padx=8, pady=(8, 2))
        self.rate_late_var = tk.StringVar(value=str(default_rate_late))
        self.rate_late_entry = Entry(self.credit_frame, textvariable=self.rate_late_var, font=FONT, justify="right")
        self.rate_late_entry.pack(fill="x", padx=8)

        ttk.Label(self.credit_frame, text="مهلة السماح (أيام):").pack(anchor="e", padx=8, pady=(8, 2))
        self.grace_days_var = tk.StringVar(value=str(default_grace))
        self.grace_days_entry = Entry(self.credit_frame, textvariable=self.grace_days_var, font=FONT, justify="right")
        self.grace_days_entry.pack(fill="x", padx=8, pady=(0, 8))

        self._toggle_credit_fields()

        ttk.Label(body, text="الجهة/الوجهة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.dest_var = tk.StringVar()
        Entry(body, textvariable=self.dest_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(body, text="المستفيد:").pack(anchor="e", padx=20, pady=(10, 2))
        self.beneficiary_var = tk.StringVar()
        Entry(body, textvariable=self.beneficiary_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(body, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(body)
        self.date_picker.pack(anchor="e", padx=20)

        ttk.Label(body, text="ملاحظات:").pack(anchor="e", padx=20, pady=(10, 2))
        self.notes_var = tk.StringVar()
        Entry(body, textvariable=self.notes_var, font=FONT, justify="right").pack(fill="x", padx=20)

        RoundedButton(body, text="➕ إضافة الحوالة", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(400)
        self.grab_set()

    def _toggle_credit_fields(self):
        is_credit = self.is_credit_var.get()
        state = "normal" if is_credit else "disabled"
        for w in (self.rate_normal_entry, self.rate_late_entry, self.grace_days_entry):
            try:
                w.configure(state=state)
            except Exception:
                pass
        self.commission_entry.configure(state="disabled" if is_credit else "normal")

    def save(self):
        try:
            amount = float(self.amount_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال أرقام صحيحة")
            return
        is_credit = self.is_credit_var.get()
        rate_normal = rate_late = grace_days = None
        commission = 0
        if is_credit:
            try:
                rate_normal = float(self.rate_normal_var.get())
                rate_late = float(self.rate_late_var.get())
                grace_days = int(self.grace_days_var.get())
            except ValueError:
                messagebox.showerror("خطأ", "الرجاء إدخال أرقام صحيحة لتفاصيل العمولة بالأجل")
                return
        else:
            try:
                commission = float(self.commission_var.get() or 0)
            except ValueError:
                messagebox.showerror("خطأ", "الرجاء إدخال عمولة صحيحة")
                return
        self.db.add_transfer(self.person_id, self.type_var.get(), self.currency_picker.get_code(), amount,
                              commission, self.dest_var.get(), self.date_picker.get() or now_str(),
                              self.notes_var.get(), beneficiary=self.beneficiary_var.get(),
                              is_credit=is_credit, commission_rate_normal=rate_normal,
                              commission_rate_late=rate_late, grace_days=grace_days)
        if self.on_saved:
            self.on_saved()
        self.destroy()


class EditTransferDialog(ModalDialog):
    """تعديل حوالة موجودة - معبأة مسبقاً بالقيم الحالية"""

    def __init__(self, master, db, transfer_row, on_saved=None):
        super().__init__(master)
        self.db = db
        self.transfer_row = transfer_row
        self.on_saved = on_saved
        self.title(f"✏ تعديل حوالة - {transfer_row['person_name'] or 'زبون عابر'}")
        self.geometry("400x640")
        self.configure(bg=BG)
        self.resizable(False, False)

        self.scroll = ScrollableFrame(self)
        self.scroll.pack(fill="both", expand=True)
        body = self.scroll.inner

        ttk.Label(body, text="النوع:").pack(anchor="e", padx=20, pady=(18, 2))
        self.type_var = tk.StringVar(value=transfer_row["type"])
        Combobox(body, textvariable=self.type_var, values=["صادرة", "واردة"],
                     state="readonly", font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(body, text="العملة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.currency_picker = CurrencyPicker(body, default=transfer_row["currency"], codes=["IQD", "USD", "EUR"])
        self.currency_picker.pack(anchor="e", padx=20)

        ttk.Label(body, text="المبلغ:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount_var = tk.StringVar(value=str(transfer_row["amount"]))
        Entry(body, textvariable=self.amount_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(body, text="العمولة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.commission_var = tk.StringVar(value=str(transfer_row["commission"]))
        self.commission_entry = Entry(body, textvariable=self.commission_var, font=FONT, justify="right")
        self.commission_entry.pack(fill="x", padx=20)

        self.is_credit_var = tk.BooleanVar(value=bool(transfer_row["is_credit"]))
        Checkbutton(body, variable=self.is_credit_var, text="حوالة بالأجل (عمولة تلقائية حسب مدة السداد)",
                    command=self._toggle_credit_fields).pack(anchor="e", padx=20, pady=(8, 2))

        default_rate_normal = transfer_row["commission_rate_normal"] or 10000
        default_rate_late = transfer_row["commission_rate_late"] or 15000
        default_grace = transfer_row["grace_days"] if transfer_row["grace_days"] is not None else 3

        self.credit_frame = ttk.LabelFrame(body, text="تفاصيل العمولة بالأجل")
        self.credit_frame.pack(fill="x", padx=20, pady=(4, 2))
        ttk.Label(self.credit_frame, text="العمولة لكل مليون (خلال المهلة):").pack(anchor="e", padx=8, pady=(6, 2))
        self.rate_normal_var = tk.StringVar(value=str(default_rate_normal))
        self.rate_normal_entry = Entry(self.credit_frame, textvariable=self.rate_normal_var, font=FONT, justify="right")
        self.rate_normal_entry.pack(fill="x", padx=8)

        ttk.Label(self.credit_frame, text="العمولة لكل مليون (بعد تجاوز المهلة):").pack(anchor="e", padx=8, pady=(8, 2))
        self.rate_late_var = tk.StringVar(value=str(default_rate_late))
        self.rate_late_entry = Entry(self.credit_frame, textvariable=self.rate_late_var, font=FONT, justify="right")
        self.rate_late_entry.pack(fill="x", padx=8)

        ttk.Label(self.credit_frame, text="مهلة السماح (أيام):").pack(anchor="e", padx=8, pady=(8, 2))
        self.grace_days_var = tk.StringVar(value=str(default_grace))
        self.grace_days_entry = Entry(self.credit_frame, textvariable=self.grace_days_var, font=FONT, justify="right")
        self.grace_days_entry.pack(fill="x", padx=8, pady=(0, 8))

        status_text = ("لم تُسدد بعد" if not transfer_row["settled_date"]
                        else f"سُددت بتاريخ {transfer_row['settled_date'][:10]}")
        tk.Label(self.credit_frame, text=f"الحالة: {status_text}", font=FONT_SMALL,
                 bg=BG, fg=TEXT_MUTED).pack(anchor="e", padx=8, pady=(0, 6))

        self._toggle_credit_fields()

        ttk.Label(body, text="الجهة/الوجهة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.dest_var = tk.StringVar(value=transfer_row["destination"] or "")
        Entry(body, textvariable=self.dest_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(body, text="المستفيد:").pack(anchor="e", padx=20, pady=(10, 2))
        self.beneficiary_var = tk.StringVar(value=transfer_row["beneficiary"] or "")
        Entry(body, textvariable=self.beneficiary_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(body, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(body, initial=transfer_row["date"])
        self.date_picker.pack(anchor="e", padx=20)

        ttk.Label(body, text="ملاحظات:").pack(anchor="e", padx=20, pady=(10, 2))
        self.notes_var = tk.StringVar(value=transfer_row["notes"] or "")
        Entry(body, textvariable=self.notes_var, font=FONT, justify="right").pack(fill="x", padx=20)

        RoundedButton(body, text="💾 حفظ التعديلات", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(400)
        self.grab_set()

    def _toggle_credit_fields(self):
        is_credit = self.is_credit_var.get()
        state = "normal" if is_credit else "disabled"
        for w in (self.rate_normal_entry, self.rate_late_entry, self.grace_days_entry):
            try:
                w.configure(state=state)
            except Exception:
                pass
        self.commission_entry.configure(state="disabled" if is_credit else "normal")

    def save(self):
        try:
            amount = float(self.amount_var.get())
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال أرقام صحيحة")
            return
        is_credit = self.is_credit_var.get()
        rate_normal = rate_late = grace_days = None
        commission = self.transfer_row["commission"]
        if is_credit:
            try:
                rate_normal = float(self.rate_normal_var.get())
                rate_late = float(self.rate_late_var.get())
                grace_days = int(self.grace_days_var.get())
            except ValueError:
                messagebox.showerror("خطأ", "الرجاء إدخال أرقام صحيحة لتفاصيل العمولة بالأجل")
                return
        else:
            try:
                commission = float(self.commission_var.get() or 0)
            except ValueError:
                messagebox.showerror("خطأ", "الرجاء إدخال عمولة صحيحة")
                return
        self.db.update_transfer(self.transfer_row["id"], self.type_var.get(), self.currency_picker.get_code(),
                                 amount, commission, self.dest_var.get(), self.date_picker.get() or now_str(),
                                 self.notes_var.get(), beneficiary=self.beneficiary_var.get(),
                                 is_credit=is_credit, commission_rate_normal=rate_normal,
                                 commission_rate_late=rate_late, grace_days=grace_days)
        if self.on_saved:
            self.on_saved()
        self.destroy()


class AddCurrencyOpDialog(ModalDialog):
    def __init__(self, master, db, person_id, person_name, on_saved=None):
        super().__init__(master)
        self.db = db
        self.person_id = person_id
        self.on_saved = on_saved
        self.title(f"تسجيل عملية صرف - {person_name}")
        self.geometry("400x560")
        self.configure(bg=BG)
        self.resizable(False, False)

        ttk.Label(self, text="العملية:").pack(anchor="e", padx=20, pady=(18, 2))
        self.op_var = tk.StringVar(value="بيع")
        Combobox(self, textvariable=self.op_var, values=["بيع", "شراء"],
                     state="readonly", font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="العملة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.currency_picker = CurrencyPicker(self, default="USD", codes=["USD", "EUR", "TRY", "AED", "GBP"])
        self.currency_picker.pack(anchor="e", padx=20)

        ttk.Label(self, text="الكمية:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount_var = tk.StringVar()
        Entry(self, textvariable=self.amount_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="سعر التنفيذ:").pack(anchor="e", padx=20, pady=(10, 2))
        self.rate_var = tk.StringVar()
        Entry(self, textvariable=self.rate_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="سعر التكلفة (اختياري لحساب الربح):").pack(anchor="e", padx=20, pady=(10, 2))
        self.cost_rate_var = tk.StringVar()
        Entry(self, textvariable=self.cost_rate_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(self)
        self.date_picker.pack(anchor="e", padx=20)

        ttk.Label(self, text="ملاحظات:").pack(anchor="e", padx=20, pady=(10, 2))
        self.notes_var = tk.StringVar()
        Entry(self, textvariable=self.notes_var, font=FONT, justify="right").pack(fill="x", padx=20)

        RoundedButton(self, text="➕ تسجيل العملية", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(400)
        self.grab_set()

    def save(self):
        try:
            amount = float(self.amount_var.get())
            rate = float(self.rate_var.get())
            cost_rate = float(self.cost_rate_var.get()) if self.cost_rate_var.get().strip() else None
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال أرقام صحيحة للكمية والسعر")
            return
        self.db.add_currency_op(self.person_id, self.op_var.get(), self.currency_picker.get_code(), amount,
                                 rate, cost_rate, self.date_picker.get() or now_str(), self.notes_var.get())
        if self.on_saved:
            self.on_saved()
        self.destroy()


class EditCurrencyOpDialog(ModalDialog):
    """تعديل عملية بيع/شراء موجودة - معبأة مسبقاً بالقيم الحالية"""

    def __init__(self, master, db, op_row, on_saved=None):
        super().__init__(master)
        self.db = db
        self.op_row = op_row
        self.on_saved = on_saved
        self.title(f"✏ تعديل عملية صرف - {op_row['person_name'] or 'زبون عابر'}")
        self.geometry("400x560")
        self.configure(bg=BG)
        self.resizable(False, False)

        ttk.Label(self, text="العملية:").pack(anchor="e", padx=20, pady=(18, 2))
        self.op_var = tk.StringVar(value=op_row["operation"])
        Combobox(self, textvariable=self.op_var, values=["بيع", "شراء"],
                     state="readonly", font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="العملة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.currency_picker = CurrencyPicker(self, default=op_row["currency"],
                                               codes=["USD", "EUR", "TRY", "AED", "GBP"])
        self.currency_picker.pack(anchor="e", padx=20)

        ttk.Label(self, text="الكمية:").pack(anchor="e", padx=20, pady=(10, 2))
        self.amount_var = tk.StringVar(value=str(op_row["amount"]))
        Entry(self, textvariable=self.amount_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="سعر التنفيذ:").pack(anchor="e", padx=20, pady=(10, 2))
        self.rate_var = tk.StringVar(value=str(op_row["rate"]))
        Entry(self, textvariable=self.rate_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="سعر التكلفة (اختياري لحساب الربح):").pack(anchor="e", padx=20, pady=(10, 2))
        self.cost_rate_var = tk.StringVar(value=str(op_row["cost_rate"]) if op_row["cost_rate"] else "")
        Entry(self, textvariable=self.cost_rate_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="التاريخ والوقت:").pack(anchor="e", padx=20, pady=(10, 2))
        self.date_picker = DateTimePicker(self, initial=op_row["date"])
        self.date_picker.pack(anchor="e", padx=20)

        ttk.Label(self, text="ملاحظات:").pack(anchor="e", padx=20, pady=(10, 2))
        self.notes_var = tk.StringVar(value=op_row["notes"] or "")
        Entry(self, textvariable=self.notes_var, font=FONT, justify="right").pack(fill="x", padx=20)

        RoundedButton(self, text="💾 حفظ التعديلات", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(400)
        self.grab_set()

    def save(self):
        try:
            amount = float(self.amount_var.get())
            rate = float(self.rate_var.get())
            cost_rate = float(self.cost_rate_var.get()) if self.cost_rate_var.get().strip() else None
        except ValueError:
            messagebox.showerror("خطأ", "الرجاء إدخال أرقام صحيحة للكمية والسعر")
            return
        self.db.update_currency_op(self.op_row["id"], self.op_var.get(), self.currency_picker.get_code(),
                                    amount, rate, cost_rate, self.date_picker.get() or now_str(),
                                    self.notes_var.get())
        if self.on_saved:
            self.on_saved()
        self.destroy()


# =====================================================================
# إدارة المستخدمين (للمدير فقط) وتغيير كلمة السر الخاصة بالمستخدم الحالي
# =====================================================================
class AddUserDialog(ModalDialog):
    def __init__(self, master, db, on_saved=None):
        super().__init__(master)
        self.db = db
        self.on_saved = on_saved
        self.title("➕ إضافة مستخدم جديد")
        self.geometry("360x460")
        self.configure(bg=BG)

        ttk.Label(self, text="اسم المستخدم:").pack(anchor="e", padx=20, pady=(18, 2))
        self.username_var = tk.StringVar()
        Entry(self, textvariable=self.username_var, font=FONT, justify="right").pack(fill="x", padx=20)

        ttk.Label(self, text="كلمة السر:").pack(anchor="e", padx=20, pady=(10, 2))
        self.password_var = tk.StringVar()
        Entry(self, textvariable=self.password_var, font=FONT, justify="right", show="•").pack(fill="x", padx=20)

        ttk.Label(self, text="الصلاحية:").pack(anchor="e", padx=20, pady=(10, 2))
        self.role_var = tk.StringVar(value="مستخدم")
        Combobox(self, textvariable=self.role_var, values=["مستخدم", "مدير"],
                 state="readonly", font=FONT, justify="right").pack(fill="x", padx=20)

        RoundedButton(self, text="💾 إنشاء الحساب", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(360)
        self.grab_set()

    def save(self):
        username = self.username_var.get().strip()
        password = self.password_var.get()
        if not username or not password:
            messagebox.showerror("خطأ", "الرجاء إدخال اسم المستخدم وكلمة السر")
            return
        if len(password) < 4:
            messagebox.showerror("خطأ", "كلمة السر قصيرة جداً (4 أحرف على الأقل)")
            return
        role = "admin" if self.role_var.get() == "مدير" else "user"
        try:
            self.db.create_user(username, password, role=role)
        except ValueError as e:
            messagebox.showerror("خطأ", str(e))
            return
        except Exception:
            messagebox.showerror("خطأ", "اسم المستخدم مستخدم مسبقاً، اختر اسماً آخر")
            return
        if self.on_saved:
            self.on_saved()
        self.destroy()


class ResetPasswordDialog(ModalDialog):
    """تصفير كلمة سر مستخدم آخر (يستخدمها المدير) - لا تتطلب معرفة كلمة السر
    القديمة، بخلاف تغيير كلمة السر الذاتي"""

    def __init__(self, master, db, user_id, on_saved=None):
        super().__init__(master)
        self.db = db
        self.user_id = user_id
        self.on_saved = on_saved
        user = db.get_user(user_id)
        self.title(f"🔑 تصفير كلمة سر - {user['username']}")
        self.geometry("360x300")
        self.configure(bg=BG)

        ttk.Label(self, text="كلمة السر الجديدة:").pack(anchor="e", padx=20, pady=(18, 2))
        self.password_var = tk.StringVar()
        Entry(self, textvariable=self.password_var, font=FONT, justify="right", show="•").pack(fill="x", padx=20)

        ttk.Label(self, text="تأكيد كلمة السر:").pack(anchor="e", padx=20, pady=(10, 2))
        self.password2_var = tk.StringVar()
        Entry(self, textvariable=self.password2_var, font=FONT, justify="right", show="•").pack(fill="x", padx=20)

        RoundedButton(self, text="💾 حفظ", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(360)
        self.grab_set()

    def save(self):
        p1, p2 = self.password_var.get(), self.password2_var.get()
        if not p1:
            messagebox.showerror("خطأ", "الرجاء إدخال كلمة سر جديدة")
            return
        if len(p1) < 4:
            messagebox.showerror("خطأ", "كلمة السر قصيرة جداً (4 أحرف على الأقل)")
            return
        if p1 != p2:
            messagebox.showerror("خطأ", "كلمتا السر غير متطابقتين")
            return
        self.db.update_user_password(self.user_id, p1)
        if self.on_saved:
            self.on_saved()
        messagebox.showinfo("تم", "تم تصفير كلمة السر بنجاح")
        self.destroy()


class ChangeMyPasswordDialog(ModalDialog):
    """تغيير كلمة السر الخاصة بالمستخدم الحالي - يتطلب إدخال كلمة السر الحالية
    أولاً للتأكد من الهوية، بخلاف تصفير كلمة سر مستخدم آخر من قِبل المدير"""

    def __init__(self, master, db, user_id):
        super().__init__(master)
        self.db = db
        self.user_id = user_id
        self.title("🔑 تغيير كلمة السر")
        self.geometry("360x400")
        self.configure(bg=BG)

        ttk.Label(self, text="كلمة السر الحالية:").pack(anchor="e", padx=20, pady=(18, 2))
        self.current_var = tk.StringVar()
        Entry(self, textvariable=self.current_var, font=FONT, justify="right", show="•").pack(fill="x", padx=20)

        ttk.Label(self, text="كلمة السر الجديدة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.new_var = tk.StringVar()
        Entry(self, textvariable=self.new_var, font=FONT, justify="right", show="•").pack(fill="x", padx=20)

        ttk.Label(self, text="تأكيد كلمة السر الجديدة:").pack(anchor="e", padx=20, pady=(10, 2))
        self.new2_var = tk.StringVar()
        Entry(self, textvariable=self.new2_var, font=FONT, justify="right", show="•").pack(fill="x", padx=20)

        RoundedButton(self, text="💾 حفظ", style="Success.TButton", command=self.save).pack(pady=22)
        self._finalize_size(360)
        self.grab_set()

    def save(self):
        user = self.db.get_user(self.user_id)
        if not user or not self.db.verify_user(user["username"], self.current_var.get()):
            messagebox.showerror("خطأ", "كلمة السر الحالية غير صحيحة")
            return
        p1, p2 = self.new_var.get(), self.new2_var.get()
        if not p1:
            messagebox.showerror("خطأ", "الرجاء إدخال كلمة سر جديدة")
            return
        if len(p1) < 4:
            messagebox.showerror("خطأ", "كلمة السر قصيرة جداً (4 أحرف على الأقل)")
            return
        if p1 != p2:
            messagebox.showerror("خطأ", "كلمتا السر غير متطابقتين")
            return
        self.db.update_user_password(self.user_id, p1)
        messagebox.showinfo("تم", "تم تغيير كلمة السر بنجاح")
        self.destroy()


class UserManagementDialog(ModalDialog):
    """إدارة حسابات المستخدمين (للمدير فقط): إضافة مستخدم، تصفير كلمة سر،
    تبديل الصلاحية، تفعيل/تعطيل، حذف حساب - مع حماية آخر مدير نشط من
    التعطيل/الحذف/إزالة الصلاحية كي لا يُقفل الوصول الإداري بالكامل"""

    def __init__(self, master, db, current_user):
        super().__init__(master)
        self.db = db
        self.current_user = current_user
        self.title("👥 إدارة المستخدمين")
        self.geometry("640x540")
        self.configure(bg=BG)

        add_bar = ttk.Frame(self)
        add_bar.pack(fill="x", padx=16, pady=(16, 6))
        RoundedButton(add_bar, text="➕ إضافة مستخدم جديد", style="Success.TButton",
                      command=self._add_user).pack(side="right")

        cols = ("username", "role", "status", "created_at")
        headers = {"username": "اسم المستخدم", "role": "الصلاحية", "status": "الحالة",
                   "created_at": "تاريخ الإنشاء"}
        self.tree = ttk.Treeview(self, columns=cols, show="headings", height=10)
        for c in cols:
            self.tree.heading(c, text=headers[c])
            self.tree.column(c, width=140, anchor="center")
        self.tree["displaycolumns"] = cols[::-1]
        self.tree.tag_configure("even", background=ROW_ALT)
        self.tree.pack(fill="both", expand=True, padx=16, pady=6)

        actions = ttk.Frame(self)
        actions.pack(fill="x", padx=16, pady=(0, 16))
        RoundedButton(actions, text="🔑 تصفير كلمة السر", style="Amber.TButton",
                      command=self._reset_password).pack(side="right", padx=4)
        RoundedButton(actions, text="🛡 تبديل الصلاحية", style="Secondary.TButton",
                      command=self._toggle_role).pack(side="right", padx=4)
        RoundedButton(actions, text="⏸ تفعيل/تعطيل", style="Secondary.TButton",
                      command=self._toggle_active).pack(side="right", padx=4)
        RoundedButton(actions, text="🗑 حذف الحساب", style="Danger.TButton",
                      command=self._delete_user).pack(side="right", padx=4)

        self._refresh()
        self._finalize_size(640)
        self.grab_set()

    def _refresh(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        for idx, u in enumerate(self.db.get_users()):
            status = "مفعَّل" if u["is_active"] else "معطَّل"
            role = "مدير" if u["role"] == "admin" else "مستخدم"
            tag = "even" if idx % 2 == 0 else ""
            self.tree.insert("", "end", iid=u["id"], tags=(tag,) if tag else (),
                              values=(u["username"], role, status, u["created_at"] or ""))

    def _get_selected(self):
        sel = self.tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر مستخدماً من القائمة أولاً")
            return None
        return int(sel[0])

    def _add_user(self):
        AddUserDialog(self, self.db, on_saved=self._refresh)

    def _reset_password(self):
        uid = self._get_selected()
        if uid is None:
            return
        ResetPasswordDialog(self, self.db, uid, on_saved=self._refresh)

    def _toggle_role(self):
        uid = self._get_selected()
        if uid is None:
            return
        user = self.db.get_user(uid)
        if user["role"] == "admin" and self.db.count_active_admins() <= 1:
            messagebox.showerror("خطأ", "لا يمكن إزالة صلاحية آخر مدير نشط في البرنامج")
            return
        self.db.update_user_role(uid, "user" if user["role"] == "admin" else "admin")
        self._refresh()

    def _toggle_active(self):
        uid = self._get_selected()
        if uid is None:
            return
        if uid == self.current_user.get("id"):
            messagebox.showerror("خطأ", "لا يمكنك تعطيل حسابك الخاص أثناء تسجيل دخولك به")
            return
        user = self.db.get_user(uid)
        if user["is_active"] and user["role"] == "admin" and self.db.count_active_admins() <= 1:
            messagebox.showerror("خطأ", "لا يمكن تعطيل آخر مدير نشط في البرنامج")
            return
        self.db.set_user_active(uid, not user["is_active"])
        self._refresh()

    def _delete_user(self):
        uid = self._get_selected()
        if uid is None:
            return
        if uid == self.current_user.get("id"):
            messagebox.showerror("خطأ", "لا يمكنك حذف حسابك الخاص أثناء تسجيل دخولك به")
            return
        user = self.db.get_user(uid)
        if user["role"] == "admin" and self.db.count_active_admins() <= 1:
            messagebox.showerror("خطأ", "لا يمكن حذف آخر مدير نشط في البرنامج")
            return
        if messagebox.askyesno("تأكيد الحذف", f"هل تريد حذف حساب \"{user['username']}\" نهائياً؟"):
            self.db.delete_user(uid)
            self._refresh()


class CreditTransferPaymentsWindow(ModalDialog):
    """يعرض كل الدفعات الجزئية المسجَّلة على حوالة بالأجل معيّنة، بتاريخ
    وعمولة كل دفعة على حدة - يوضّح كيف تراكمت العمولة النهائية للحوالة"""

    def __init__(self, master, db, transfer_id):
        super().__init__(master)
        self.db = db
        t = db.get_transfer(transfer_id)
        self.title(f"📋 دفعات الحوالة #{transfer_id} - {t['person_name'] or 'زبون عابر'}")
        self.geometry("560x480")
        self.configure(bg=BG)

        remaining = db.get_transfer_remaining(transfer_id)
        status = "مسددة بالكامل" if t["settled_date"] else "نشطة"
        info_text = (f"المبلغ الأصلي: {fmt(t['amount'])} {currency_symbol(t['currency'])}   |   "
                     f"المتبقي: {fmt(remaining)} {currency_symbol(t['currency'])}   |   "
                     f"العمولة المتراكمة: {fmt(t['commission'] or 0)} {currency_symbol(t['currency'])}   |   "
                     f"الحالة: {status}")
        tk.Label(self, text=info_text, font=FONT_SMALL, bg=BG, fg=TEXT_MUTED,
                 wraplength=520, justify="center").pack(pady=(16, 10), padx=16)

        cols = ("date", "amount", "commission", "description")
        headers = {"date": "التاريخ", "amount": "المبلغ المدفوع", "commission": "العمولة", "description": "ملاحظات"}
        tree = ttk.Treeview(self, columns=cols, show="headings", height=10)
        for c in cols:
            tree.heading(c, text=headers[c])
            tree.column(c, width=130, anchor="center")
        tree["displaycolumns"] = cols[::-1]
        tree.tag_configure("even", background=ROW_ALT)
        tree.pack(fill="both", expand=True, padx=16, pady=(0, 10))

        payments = db.get_transfer_payments(transfer_id)
        if not payments:
            tk.Label(self, text="لا توجد أي دفعات مسجَّلة على هذه الحوالة بعد.",
                     font=FONT_SMALL, bg=BG, fg=TEXT_MUTED).pack(pady=(0, 12))
        for idx, p in enumerate(payments):
            tag = "even" if idx % 2 == 0 else ""
            tree.insert("", "end", tags=(tag,) if tag else (),
                        values=(p["date"] or "", fmt(p["amount"]), fmt(p["commission"]), p["description"] or ""))

        self._finalize_size(560)
        self.grab_set()


class ProfileWindow(tk.Frame):
    """يُعرض كإطار مدمج ضمن نافذة البرنامج نفسها (بنفس مكان تبويبات القائمة الجانبية)
    بدل نافذة منبثقة منفصلة - زر "رجوع" في الأعلى يعيد المستخدم للتبويب السابق."""

    def __init__(self, master, db, person_id, app=None, return_to=None):
        super().__init__(master, bg=BG)
        self.db = db
        self.person_id = person_id
        self.app = app or master  # نافذة التطبيق الرئيسية (لتحديث بقية التبويبات بعد أي إضافة)
        self.return_to = return_to
        self.person = db.get_person(person_id)

        # حاوية قابلة للتمرير من البداية (بدل الاعتماد على آلية الإنقاذ العامة التي
        # تفشل مع محتوى معقد كهذا يحتوي تبويبات داخلية بجداول - كانت تُظهر شاشة بيضاء فارغة)
        self.scroll = ScrollableFrame(self)
        self.scroll.pack(fill="both", expand=True)
        body = self.scroll.inner

        header_bar = tk.Frame(body, bg=PRIMARY)
        header_bar.pack(fill="x")
        RoundedButton(header_bar, text="◀ رجوع", style="Secondary.TButton",
                      command=self.close).pack(side="right", padx=12, pady=8)
        self.header = tk.Label(header_bar, text=f"{self.person['name']}   |   {self.person['phone'] or ''}",
                                font=FONT_TITLE, bg=PRIMARY, fg="white", pady=10)
        self.header.pack(side="right", fill="x", expand=True)

        self.cards_frame = ttk.Frame(body)
        self.cards_frame.pack(fill="x", padx=15, pady=12)

        print_bar = tk.Frame(body, bg=BG)
        print_bar.pack(fill="x", padx=15, pady=(0, 0))
        RoundedButton(print_bar, text="🖨 طباعة الملف الكامل", style="Secondary.TButton",
                      command=self.print_profile).pack(side="left")
        RoundedButton(print_bar, text="📒 طباعة كشف حساب (دفتر ديون)", style="Amber.TButton",
                      command=self.print_account_ledger).pack(side="left", padx=(6, 0))

        self.nb = ttk.Notebook(body)
        self.nb.pack(fill="both", expand=True, padx=15, pady=10)

        self.tree_refs = {}
        self.ledger_currency = "USD"

        self._build_tab(
            "operations", "العمليات (قبض/سحب)",
            [("seq", "م"), ("date", "التاريخ"), ("time", "الوقت"), ("type", "الحركة"),
             ("debit", "عليه"), ("credit", "له"), ("balance", "الرصيد"), ("description", "ملاحظات")],
            toolbar_builder=self._build_operations_toolbar)

        self._build_tab(
            "transfers", "الحوالات",
            [("type", "النوع"), ("currency", "العملة"), ("amount", "المبلغ"),
             ("commission", "العمولة"), ("destination", "الوجهة"), ("beneficiary", "المستفيد"),
             ("status", "الحالة"), ("date", "التاريخ والوقت")],
            toolbar_builder=self._build_transfers_toolbar)

        self._build_tab(
            "credit_transfers", "الحوالات بالأجل",
            [("date", "تاريخ الحوالة"), ("amount", "المبلغ الأصلي"), ("remaining", "المتبقي"),
             ("commission", "العمولة المتراكمة"), ("status", "الحالة"), ("destination", "الوجهة")],
            toolbar_builder=self._build_credit_transfers_toolbar)

        self._build_tab(
            "ops", "عمليات الصرف",
            [("operation", "العملية"), ("currency", "العملة"), ("amount", "الكمية"),
             ("rate", "السعر"), ("total_iqd", "الإجمالي"), ("profit", "الربح"),
             ("date", "التاريخ والوقت")],
            toolbar_builder=self._build_ops_toolbar)

        self.refresh_data()

    def close(self):
        """يغلق ملف الشخص ويعيد عرض التبويب الذي كان مفتوحاً قبله"""
        return_to = self.return_to
        app = self.app
        if app is not None and getattr(app, "_profile_frame", None) is self:
            app._profile_frame = None
        self.destroy()
        if app is not None and return_to:
            app.show_tab(return_to)

    # -----------------------------------------------------------------
    # بناء تبويب عام: شريط أدوات (اختياري) + جدول
    # -----------------------------------------------------------------

    def _build_tab(self, key, title, columns_def, toolbar_builder=None, note=None):
        frame = ttk.Frame(self.nb)
        self.nb.add(frame, text=title)

        if toolbar_builder:
            toolbar = ttk.Frame(frame)
            toolbar.pack(fill="x", padx=8, pady=(8, 0))
            toolbar_builder(toolbar, key)
        elif note:
            ttk.Label(frame, text=note, foreground=TEXT_MUTED).pack(anchor="e", padx=10, pady=(8, 0))

        cols = [c[0] for c in columns_def]
        tree = ttk.Treeview(frame, columns=cols, show="headings", height=15)
        for k, label in columns_def:
            tree.heading(k, text=label)
            tree.column(k, width=130 if k == "description" else 115, anchor="center")
        tree["displaycolumns"] = cols[::-1]  # عرض الأعمدة من اليمين لليسار (RTL)
        tree.tag_configure("even", background=ROW_ALT)
        tree.tag_configure("after_statement", background=AMBER_LIGHT)
        tree.tag_configure("قبض", background=GREEN_LIGHT)
        tree.tag_configure("سحب", background=RED_LIGHT)
        tree.pack(fill="both", expand=True, padx=8, pady=8)

        self.tree_refs[key] = {"tree": tree, "columns_def": columns_def}

    # -----------------------------------------------------------------
    # تبويب العمليات (قبض/سحب) - النظام المبسط الجديد
    # -----------------------------------------------------------------
    def _build_operations_toolbar(self, toolbar, key):
        RoundedButton(toolbar, text="📥 قبض من الشخص", style="Success.TButton",
                      command=lambda: ReceiveDisburseDialog(
                          self, self.db, self.person_id, self.person["name"], "receive",
                          on_saved=self.refresh_data)).pack(side="right", padx=4)
        RoundedButton(toolbar, text="📤 سحب للشخص", style="Danger.TButton",
                      command=lambda: ReceiveDisburseDialog(
                          self, self.db, self.person_id, self.person["name"], "disburse",
                          on_saved=self.refresh_data)).pack(side="right", padx=4)
        RoundedButton(toolbar, text="✏ تعديل", style="Secondary.TButton",
                      command=self._edit_selected_operation).pack(side="right", padx=4)
        RoundedButton(toolbar, text="🗑 حذف المحدد", style="Danger.TButton",
                      command=lambda: self._delete_selected("operations", self.db.delete_person_operation)
                      ).pack(side="right", padx=4)
        RoundedButton(toolbar, text="🧾 طباعة وصل", style="Secondary.TButton",
                      command=self._print_selected_operation_receipt).pack(side="right", padx=4)

        ttk.Label(toolbar, text="عرض عملة:").pack(side="left", padx=(4, 2))
        self.ledger_currency_picker = CurrencyPicker(toolbar, default=self.ledger_currency,
                                                       codes=["USD", "IQD"], command=self._on_ledger_currency_change)
        self.ledger_currency_picker.pack(side="left", padx=4)

    def _on_ledger_currency_change(self, choice=None):
        self.ledger_currency = self.ledger_currency_picker.get_code()
        self._refresh_tree("operations")

    def _edit_selected_operation(self):
        opid = self._get_selected_id("operations")
        if opid is None:
            return
        row = self.db.get_person_operation(opid)
        EditPersonOperationDialog(self, self.db, row, on_saved=self.refresh_data)

    def _print_selected_operation_receipt(self):
        opid = self._get_selected_id("operations")
        if opid is None:
            return
        print_operation_receipt(self.db.get_person_operation(opid), self.person["name"])

    # -----------------------------------------------------------------
    # تبويب الحوالات
    # -----------------------------------------------------------------
    def _build_transfers_toolbar(self, toolbar, key):
        RoundedButton(toolbar, text="➕ إضافة حوالة جديدة", style="Success.TButton",
                      command=lambda: AddTransferDialog(self, self.db, self.person_id, self.person["name"],
                                                         on_saved=self.refresh_data)).pack(side="right", padx=4)
        RoundedButton(toolbar, text="✔ تعليم كمكتملة", style="Success.TButton",
                      command=lambda: self._set_transfer_status_selected("مكتملة")).pack(side="right", padx=4)
        RoundedButton(toolbar, text="⏳ قيد التنفيذ", style="Amber.TButton",
                      command=lambda: self._set_transfer_status_selected("قيد التنفيذ")).pack(side="right", padx=4)
        RoundedButton(toolbar, text="✏ تعديل", style="Secondary.TButton",
                      command=self._edit_selected_transfer).pack(side="right", padx=4)
        RoundedButton(toolbar, text="🗑 حذف المحدد", style="Danger.TButton",
                      command=lambda: self._delete_selected("transfers", self.db.delete_transfer)).pack(side="right", padx=4)
        RoundedButton(toolbar, text="🧾 طباعة وصل", style="Secondary.TButton",
                      command=self._print_selected_transfer_receipt).pack(side="right", padx=4)
        RoundedButton(toolbar, text="✔ تسديد بالأجل", style="Success.TButton",
                      command=self._settle_selected_transfer).pack(side="right", padx=4)
        RoundedButton(toolbar, text="⚙ اتفاقية عمولة", style="Secondary.TButton",
                      command=self._open_commission_agreement).pack(side="right", padx=4)

    def _settle_selected_transfer(self):
        tid = self._get_selected_id("transfers")
        if tid is None:
            return
        row = self.db.get_transfer(tid)
        if not row["is_credit"]:
            messagebox.showinfo("تنبيه", "هذه الحوالة ليست \"بالأجل\"، لا حاجة لتسديدها بهذه الطريقة.")
            return
        if row["settled_date"]:
            messagebox.showinfo("تنبيه", f"هذه الحوالة مُسددة مسبقاً بتاريخ {row['settled_date'][:10]}.")
            return
        if messagebox.askyesno("تأكيد التسديد", "هل تريد تسجيل هذه الحوالة كمُسددة الآن؟\nستُحسب العمولة النهائية تلقائياً حسب عدد أيام السداد."):
            self.db.settle_transfer(tid)
            self.refresh_data()

    def _open_commission_agreement(self):
        CommissionAgreementDialog(self, self.db, self.person_id, self.person["name"], on_saved=self.refresh_data)

    def _edit_selected_transfer(self):
        tid = self._get_selected_id("transfers")
        if tid is None:
            return
        row = self.db.get_transfer(tid)
        EditTransferDialog(self, self.db, row, on_saved=self.refresh_data)

    def _print_selected_transfer_receipt(self):
        tid = self._get_selected_id("transfers")
        if tid is None:
            return
        print_transfer_receipt(self.db.get_transfer(tid))

    def _set_transfer_status_selected(self, status):
        tid = self._get_selected_id("transfers")
        if tid is None:
            return
        self.db.set_transfer_status(tid, status)
        self.refresh_data()

    # -----------------------------------------------------------------
    # تبويب عمليات بيع/شراء العملات
    # -----------------------------------------------------------------
    def _build_ops_toolbar(self, toolbar, key):
        RoundedButton(toolbar, text="➕ تسجيل عملية بيع/شراء", style="Success.TButton",
                      command=lambda: AddCurrencyOpDialog(self, self.db, self.person_id, self.person["name"],
                                                           on_saved=self.refresh_data)).pack(side="right", padx=4)
        RoundedButton(toolbar, text="✏ تعديل", style="Secondary.TButton",
                      command=self._edit_selected_op).pack(side="right", padx=4)
        RoundedButton(toolbar, text="🗑 حذف المحدد", style="Danger.TButton",
                      command=lambda: self._delete_selected("ops", self.db.delete_currency_op)).pack(side="right", padx=4)
        RoundedButton(toolbar, text="🧾 طباعة وصل", style="Secondary.TButton",
                      command=self._print_selected_op_receipt).pack(side="right", padx=4)

    def _print_selected_op_receipt(self):
        opid = self._get_selected_id("ops")
        if opid is None:
            return
        print_currency_op_receipt(self.db.get_currency_op(opid))

    def _edit_selected_op(self):
        opid = self._get_selected_id("ops")
        if opid is None:
            return
        row = self.db.get_currency_op(opid)
        EditCurrencyOpDialog(self, self.db, row, on_saved=self.refresh_data)

    # -----------------------------------------------------------------
    # تبويب الحوالات بالأجل: كل حوالاته بالأجل (نشطة ومسددة) في مكان واحد،
    # مع المتبقي والعمولة المتراكمة المحسوبين لحظياً لكل حوالة
    # -----------------------------------------------------------------
    def _build_credit_transfers_toolbar(self, toolbar, key):
        RoundedButton(toolbar, text="📋 عرض تفاصيل الدفعات", style="Secondary.TButton",
                      command=self._show_credit_transfer_payments).pack(side="right", padx=4)

    def _refresh_credit_transfers_tree(self, tree):
        credit_transfers = [t for t in self.transfers if t["is_credit"]]
        for idx, t in enumerate(credit_transfers):
            remaining = self.db.get_transfer_remaining(t["id"])
            status = "مسددة" if t["settled_date"] else "نشطة"
            tag = "even" if idx % 2 == 0 else ""
            tree.insert("", "end", iid=t["id"], tags=(tag,) if tag else (),
                        values=(t["date"] or "", fmt(t["amount"]), fmt(remaining),
                                fmt(t["commission"] or 0), status, t["destination"] or ""))

    def _show_credit_transfer_payments(self):
        tid = self._get_selected_id("credit_transfers")
        if tid is None:
            return
        CreditTransferPaymentsWindow(self, self.db, tid)

    # -----------------------------------------------------------------
    # إجراءات الصفوف العامة (مشتركة بين كل التبويبات)
    # -----------------------------------------------------------------
    def _get_selected_id(self, key):
        tree = self.tree_refs[key]["tree"]
        sel = tree.selection()
        if not sel:
            messagebox.showwarning("تنبيه", "اختر سجلاً من القائمة أولاً")
            return None
        return int(sel[0])

    def _delete_selected(self, key, delete_func):
        rid = self._get_selected_id(key)
        if rid is None:
            return
        if messagebox.askyesno("تأكيد", "هل تريد حذف هذا السجل؟"):
            delete_func(rid)
            self.refresh_data()

    # -----------------------------------------------------------------
    # التحديث الشامل: يُستدعى بعد أي إضافة/تعديل/حذف لإعادة قراءة كل البيانات
    # -----------------------------------------------------------------
    def refresh_data(self):
        self.balance = self.db.get_person_combined_balance(self.person_id)
        self.operations = self.db.get_person_operations(self.person_id)
        self.transfers = self.db.get_transfers(self.person_id)
        self.ops = self.db.get_currency_ops(self.person_id)
        self.last_statement = self.db.get_last_account_statement(self.person_id)
        self._refresh_cards()
        for key in self.tree_refs:
            self._refresh_tree(key)
        if hasattr(self.app, "refresh_all"):
            self.app.refresh_all()

    def _refresh_cards(self):
        for w in self.cards_frame.winfo_children():
            w.destroy()
        b = self.balance

        def card(parent, title, value, color):
            c = RoundedCard(parent, width=280, height=110)
            tk.Label(c.body, text=title, font=FONT_BOLD, bg=CARD_BG, fg=TEXT_DARK,
                     wraplength=250, justify="center").pack(pady=(10, 2), padx=14)
            tk.Label(c.body, text=value, font=(FONT_NAME, 18, "bold"), bg=CARD_BG, fg=color, wraplength=250,
                     justify="center").pack(pady=(0, 10), padx=14)
            c.pack(side="right", padx=8, fill="x", expand=True)

        row1 = ttk.Frame(self.cards_frame)
        row1.pack(fill="x")
        card(row1, "الإجمالي المستحق لنا", fmt_currency_map(b["to_us"]), GREEN)
        card(row1, "الإجمالي المستحق له", fmt_currency_map(b["on_us"]), RED)
        net_color = GREEN if sum(v for v in b["net"].values() if v) >= 0 else RED
        card(row1, "الصافي النهائي (لنا - علينا)",
             fmt_currency_map(b["net"]) if b["net"] else "لا يوجد رصيد (متوازن)", net_color)

        actions_row = ttk.Frame(self.cards_frame)
        actions_row.pack(fill="x", pady=(14, 4))
        RoundedButton(actions_row, text="📥 قبض من الشخص", style="Success.TButton",
                      command=lambda: ReceiveDisburseDialog(
                          self, self.db, self.person_id, self.person["name"], "receive",
                          on_saved=self.refresh_data)).pack(side="right", padx=8, fill="x", expand=True)
        RoundedButton(actions_row, text="📤 سحب للشخص", style="Danger.TButton",
                      command=lambda: ReceiveDisburseDialog(
                          self, self.db, self.person_id, self.person["name"], "disburse",
                          on_saved=self.refresh_data)).pack(side="right", padx=8, fill="x", expand=True)

        ttk.Separator(self.cards_frame).pack(fill="x", pady=(14, 8))
        statement_info = ttk.Frame(self.cards_frame)
        statement_info.pack(fill="x")
        if self.last_statement:
            snap = self.last_statement["balance_snapshot"]
            info_text = (f"📋 آخر كشف حساب: {self.last_statement['date']}   |   "
                         f"الصافي وقتها: {fmt_currency_map(snap.get('net', {}))}   |   "
                         f"العمليات أدناه المؤرَّخة بعد هذا التاريخ مُميَّزة بخلفية صفراء (جديدة بعد الكشف)")
        else:
            info_text = "📋 لم يُسحب أي كشف حساب لهذا الشخص بعد"
        tk.Label(statement_info, text=info_text, font=FONT_SMALL, bg=BG, fg=TEXT_MUTED,
                 wraplength=980, justify="right").pack(anchor="e", padx=4)

        statement_actions = ttk.Frame(self.cards_frame)
        statement_actions.pack(fill="x", pady=(6, 0))
        RoundedButton(statement_actions, text="📋 سحب كشف حساب جديد", style="Amber.TButton",
                      command=lambda: AccountStatementDialog(
                          self, self.db, self.person_id, self.person["name"],
                          on_saved=self.refresh_data)).pack(side="right", padx=8)
        RoundedButton(statement_actions, text="📜 سجل الكشوفات السابقة", style="Secondary.TButton",
                      command=lambda: AccountStatementsHistoryWindow(
                          self, self.db, self.person_id, self.person["name"])).pack(side="right", padx=8)

    def _refresh_tree(self, key):
        tree = self.tree_refs[key]["tree"]
        columns_def = self.tree_refs[key]["columns_def"]
        for i in tree.get_children():
            tree.delete(i)
        statement_date = self.last_statement["date"] if self.last_statement else None

        if key == "operations":
            self._refresh_operations_ledger(tree, statement_date)
            return
        elif key == "credit_transfers":
            self._refresh_credit_transfers_tree(tree)
            return
        elif key == "transfers":
            source_rows = self.transfers
        else:
            source_rows = self.ops

        for idx, row in enumerate(source_rows):
            values = []
            for k, _ in columns_def:
                v = row[k]
                if k in ("currency", "currency2"):
                    v = currency_symbol(v) if v else ("-" if k == "currency2" else v)
                elif isinstance(v, float):
                    v = fmt(v)
                elif v is None:
                    v = ""
                values.append(v if v is not None else "")
            is_after_statement = bool(statement_date and (row["date"] or "") > statement_date)
            tag = "after_statement" if is_after_statement else ("even" if idx % 2 == 0 else "")
            tree.insert("", "end", iid=row["id"], tags=(tag,) if tag else (), values=values)

    def _refresh_operations_ledger(self, tree, statement_date):
        """يبني الميزان الجاري لتبويب العمليات مباشرة على الشاشة (رقم تسلسلي،
        تاريخ، وقت، الحركة، عليه، له، الرصيد المتراكم بعد كل عملية، ملاحظات)
        للعملة المختارة حالياً - بنفس منطق نسخة الطباعة تماماً"""
        if not getattr(self, "_ledger_currency_initialized", False):
            available = sorted({o["currency"] for o in self.operations})
            if available and self.ledger_currency not in available:
                self.ledger_currency = available[0]
                if hasattr(self, "ledger_currency_picker"):
                    self.ledger_currency_picker.set_code(self.ledger_currency)
            self._ledger_currency_initialized = True

        ops = [o for o in self.operations if o["currency"] == self.ledger_currency]
        running = 0.0
        for idx, op in enumerate(ops, start=1):
            if op["type"] == "قبض":
                running -= op["amount"]
                debit_cell, credit_cell = "", fmt(op["amount"])
            else:  # سحب
                running += op["amount"]
                debit_cell, credit_cell = fmt(op["amount"]), ""

            if running > 0.0001:
                balance_cell = f"{fmt(running)} (لنا)"
                balance_tag = "قبض"
            elif running < -0.0001:
                balance_cell = f"{fmt(-running)} (له)"
                balance_tag = "سحب"
            else:
                balance_cell = "0 (متوازن)"
                balance_tag = ""

            date_part, _, time_part = (op["date"] or "").partition(" ")
            is_after_statement = bool(statement_date and (op["date"] or "") > statement_date)
            tag = "after_statement" if is_after_statement else balance_tag
            tree.insert("", "end", iid=op["id"], tags=(tag,) if tag else (),
                        values=(idx, date_part, time_part, op["type"], debit_cell, credit_cell,
                                balance_cell, op["description"] or ""))

    def _build_ledger_rows(self, currency):
        """يبني صفوف كشف حساب بتنسيق "الميزان الجاري" لعملة واحدة: كل عملية
        مع الرصيد المتراكم بعدها مباشرة، من الأقدم للأحدث، بالضبط كدفاتر
        الديون التقليدية (رقم تسلسلي، تاريخ، تفاصيل، قبض، سحب، الرصيد)"""
        ops = [o for o in self.operations if o["currency"] == currency]
        rows = []
        running = 0.0
        for idx, op in enumerate(ops, start=1):
            if op["type"] == "قبض":
                running -= op["amount"]
                qabd_cell = f'<span style="color:#16a34a;font-weight:bold">{fmt(op["amount"])}</span>'
                sahb_cell = ""
            else:  # سحب
                running += op["amount"]
                qabd_cell = ""
                sahb_cell = f'<span style="color:#dc2626;font-weight:bold">{fmt(op["amount"])}</span>'

            if running > 0.0001:
                balance_cell = f'<span style="color:#16a34a;font-weight:bold">{fmt(running)} (لنا)</span>'
            elif running < -0.0001:
                balance_cell = f'<span style="color:#dc2626;font-weight:bold">{fmt(-running)} (له)</span>'
            else:
                balance_cell = '<span style="color:#666">0 (متوازن)</span>'

            rows.append([idx, op["date"] or "-", op["description"] or "-", qabd_cell, sahb_cell, balance_cell])
        return rows

    def print_account_ledger(self):
        """يطبع كشف حساب الشخص بتنسيق الميزان الجاري (دفتر ديون تقليدي)،
        قسماً مستقلاً لكل عملة يملك بها عمليات"""
        currencies = []
        for o in self.operations:
            if o["currency"] not in currencies:
                currencies.append(o["currency"])
        currencies = order_currency_map({c: 0 for c in currencies}).keys()

        headers = ["م", "التاريخ", "التفاصيل", "قبض", "سحب", "الرصيد"]
        sections = []
        for cur in currencies:
            rows = self._build_ledger_rows(cur)
            sections.append((f"كشف الحساب بعملة {currency_symbol(cur)}", headers, rows))

        if not sections:
            messagebox.showinfo("تنبيه", "لا توجد أي عمليات مسجَّلة لهذا الشخص بعد لإصدار كشف حساب.")
            return

        open_print_preview(f"كشف حساب - {self.person['name']}", sections,
                            subtitle=f"الهاتف: {self.person['phone'] or '-'}")

    def print_profile(self):
        p = self.person
        b = self.balance
        info_rows = [
            ["💰 الإجمالي المستحق لنا", fmt_currency_map(b["to_us"])],
            ["💰 الإجمالي المستحق له", fmt_currency_map(b["on_us"])],
            ["💰 الصافي النهائي (لنا - علينا)", fmt_currency_map(b["net"])],
        ]
        operations_rows = [[o["type"], currency_symbol(o["currency"]), fmt(o["amount"]),
                             o["description"] or "", o["date"] or ""] for o in self.operations]
        transfers_rows = [[t["type"], currency_symbol(t["currency"]), fmt(t["amount"]), fmt(t["commission"]),
                           t["destination"] or "", t["beneficiary"] or "", t["status"], t["date"] or ""]
                          for t in self.transfers]
        ops_rows = [[o["operation"], currency_symbol(o["currency"]), fmt(o["amount"]), fmt(o["rate"]),
                     fmt(o["total_iqd"]), fmt(o["profit"]), o["date"] or ""] for o in self.ops]

        sections = [
            ("ملخص الرصيد", ["البند", "القيمة"], info_rows),
            ("العمليات (قبض/سحب)", ["النوع", "العملة", "المبلغ", "الوصف", "التاريخ والوقت"], operations_rows),
            ("الحوالات", ["النوع", "العملة", "المبلغ", "العمولة", "الوجهة", "المستفيد", "الحالة", "التاريخ والوقت"], transfers_rows),
            ("عمليات بيع وشراء العملات", ["العملية", "العملة", "الكمية", "السعر", "الإجمالي", "الربح", "التاريخ والوقت"], ops_rows),
        ]
        open_print_preview(f"ملف الشخص - {p['name']}", sections, subtitle=f"الهاتف: {p['phone'] or '-'}")


if __name__ == "__main__":
    app = App()
    app.mainloop()
