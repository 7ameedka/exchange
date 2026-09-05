# -*- coding: utf-8 -*-
"""
طبقة قاعدة البيانات لبرنامج إدارة الصرافة
تستخدم SQLite - قاعدة بيانات محلية حقيقية، ملف واحد اسمه sarafa.db
"""

import sqlite3
import os
import shutil
import sys
import json
import hashlib
import secrets
import base64
from datetime import datetime
from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

from name_search import search_tokens, tokens_match


APP_FOLDER_NAME = "SarafaApp"

# الملفات التي تخصّ المستخدم وتنتقل معه من نسخة تثبيت إلى أخرى
_USER_FILES = ("sarafa.db", "sarafa.db.enc", "credentials.json", "token.json")


def _install_dir():
    """المجلد الذي يعمل منه البرنامج: بجانب الـ exe، أو بجانب المصدر أثناء التطوير"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(sys.executable)
    return os.path.dirname(os.path.abspath(__file__))


def user_data_dir():
    """مجلد بيانات المستخدم: قاعدة البيانات والنسخ الاحتياطية وملفات Google.

    في النسخة المُجمّعة يقع **خارج مجلد التثبيت** داخل
    `%LOCALAPPDATA%\\SarafaApp`، فيبقى كما هو عند إلغاء تثبيت البرنامج أو
    إعادة تثبيته أو تثبيته في مجلد آخر. حفظ قاعدة البيانات داخل مجلد التثبيت
    (كما كان سابقاً) يعني ضياعها مع أي إعادة تثبيت.

    أثناء التطوير تبقى بجانب ملفات المصدر، حتى لا تنفصل بيانات الاختبار عن
    المشروع ولا يتغيّر سلوك التشغيل من المصدر."""
    if not getattr(sys, "frozen", False):
        return _install_dir()

    root = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    path = os.path.join(root, APP_FOLDER_NAME)
    os.makedirs(path, exist_ok=True)
    return path


def _migrate_legacy_data(data_dir):
    """ينقل بيانات النسخ القديمة التي كانت تحفظ بجانب الـ exe.

    يُنسخ الملف فقط إذا لم يكن موجوداً في الوجهة، فالعملية آمنة وقابلة للتكرار
    ولا تطمس بيانات أحدث. والنسخ (لا النقل) يُبقي الملف القديم كنسخة احتياطية."""
    legacy = _install_dir()
    if os.path.abspath(legacy) == os.path.abspath(data_dir):
        return []

    moved = []
    try:
        for name in _USER_FILES:
            source = os.path.join(legacy, name)
            target = os.path.join(data_dir, name)
            if os.path.exists(source) and not os.path.exists(target):
                shutil.copy2(source, target)
                moved.append(name)

        legacy_backups = os.path.join(legacy, "backups")
        target_backups = os.path.join(data_dir, "backups")
        if os.path.isdir(legacy_backups) and not os.path.isdir(target_backups):
            shutil.copytree(legacy_backups, target_backups)
            moved.append("backups")
    except OSError:
        # تعذّر النسخ (صلاحيات مثلاً) لا يمنع تشغيل البرنامج ببيانات جديدة
        pass
    return moved


DATA_DIR = user_data_dir()
MIGRATED_FILES = _migrate_legacy_data(DATA_DIR)

# اسم قديم أبقيناه لأن main.py (نسخة Tkinter) يستورده
_base_dir = user_data_dir

DB_FILE = os.path.join(DATA_DIR, "sarafa.db")
ENC_FILE = DB_FILE + ".enc"
_SALT_LEN = 16


def now_str():
    """التاريخ والوقت الحاليين معاً - يستخدم كقيمة افتراضية لكل العمليات"""
    return datetime.now().strftime("%Y-%m-%d %H:%M")


def _hash_password(password, salt=None):
    """PBKDF2-HMAC-SHA256 مع ملح عشوائي خاص بكل مستخدم - لا تُخزَّن كلمة السر
    نفسها أبداً، فقط بصمتها المُشفَّرة (200,000 دورة، معيار موصى به حالياً)"""
    if salt is None:
        salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), bytes.fromhex(salt), 200_000)
    return digest.hex(), salt


def _verify_password(password, salt, expected_hash):
    computed, _ = _hash_password(password, salt)
    return secrets.compare_digest(computed, expected_hash)


# =====================================================================
# تشفير كامل لملف قاعدة البيانات (عند فتحه): تُقرأ كل بياناته إلى الذاكرة عبر
# sqlite3.Connection.deserialize بعد فك تشفيره، وتُعاد كتابته مشفَّراً على
# القرص تلقائياً بعد كل عملية حفظ (commit) عبر _CommitHookConnection أدناه.
# الملف على القرص: أول 16 بايت = ملح عشوائي (غير سري) لاشتقاق مفتاح التشفير
# من كلمة سر التشفير، والباقي = محتوى مشفَّر بـ Fernet (AES معتمَد التوثيق)
# =====================================================================
class WrongEncryptionPassword(Exception):
    """كلمة سر التشفير المُدخلة غير صحيحة - لا يمكن فك تشفير الملف بها"""
    pass


def _derive_fernet_key(password, salt_bytes):
    kdf = PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt_bytes, iterations=200_000)
    return base64.urlsafe_b64encode(kdf.derive(password.encode("utf-8")))


def is_encrypted_db_present(enc_path=ENC_FILE):
    return os.path.exists(enc_path)


def _write_encrypted_file(enc_path, salt_bytes, plaintext_bytes, fernet_key):
    token = Fernet(fernet_key).encrypt(plaintext_bytes)
    tmp_path = enc_path + ".tmp"
    with open(tmp_path, "wb") as fh:
        fh.write(salt_bytes)
        fh.write(token)
    os.replace(tmp_path, enc_path)  # كتابة ذرية تمنع تلف الملف عند انقطاع الكهرباء أثناء الكتابة


def create_encrypted_database(password, enc_path=ENC_FILE, migrate_from_path=None):
    """يُستخدم مرة واحدة فقط عند تفعيل التشفير لأول مرة: ينشئ ملفاً مشفَّراً
    جديداً بكلمة سر التشفير المُعطاة. إن وُجد ملف قاعدة بيانات قديم غير مشفَّر
    (migrate_from_path) يُنقل محتواه الفعلي بالكامل داخل الملف المشفَّر الجديد
    (الملف القديم لا يُحذف - يبقى كنسخة احتياطية آمنة يديرها المستدعي)"""
    salt_bytes = secrets.token_bytes(_SALT_LEN)
    fernet_key = _derive_fernet_key(password, salt_bytes)

    if migrate_from_path and os.path.exists(migrate_from_path):
        with open(migrate_from_path, "rb") as fh:
            plaintext_bytes = fh.read()
    else:
        tmp_conn = sqlite3.connect(":memory:")
        plaintext_bytes = tmp_conn.serialize()
        tmp_conn.close()

    _write_encrypted_file(enc_path, salt_bytes, plaintext_bytes, fernet_key)
    return Database(dek_key=fernet_key, salt_bytes=salt_bytes, enc_path=enc_path, initial_bytes=plaintext_bytes)


def open_encrypted_database(password, enc_path=ENC_FILE):
    """يفتح ملف قاعدة البيانات المشفَّر بكلمة سر التشفير المُعطاة. يرفع
    WrongEncryptionPassword إن كانت كلمة السر خاطئة (فشل التحقق الداخلي
    لـ Fernet وليس مقارنة بصمة مخزَّنة، فالفشل بحد ذاته دليل صحة كلمة السر)"""
    with open(enc_path, "rb") as fh:
        blob = fh.read()
    salt_bytes, token = blob[:_SALT_LEN], blob[_SALT_LEN:]
    fernet_key = _derive_fernet_key(password, salt_bytes)
    try:
        plaintext_bytes = Fernet(fernet_key).decrypt(token)
    except InvalidToken:
        raise WrongEncryptionPassword("كلمة سر التشفير غير صحيحة")
    return Database(dek_key=fernet_key, salt_bytes=salt_bytes, enc_path=enc_path, initial_bytes=plaintext_bytes)


class _CommitHookConnection:
    """يغلّف sqlite3.Connection ليُنفّذ دالة إضافية (إعادة تشفير الملف وحفظه
    على القرص) عند كل commit() - يُمرِّر كل شيء آخر مباشرة للاتصال الحقيقي
    دون أي تغيير، فتعمل كل استخدامات self.conn الحالية بلا أي تعديل"""

    def __init__(self, real_conn, on_commit):
        object.__setattr__(self, "_real", real_conn)
        object.__setattr__(self, "_on_commit", on_commit)

    def commit(self):
        self._real.commit()
        self._on_commit()

    def __getattr__(self, name):
        return getattr(self._real, name)


_CURRENCY_ORDER = ["IQD", "USD", "EUR", "TRY", "AED", "GBP"]


def order_currency_map(d):
    """يرتب قاموس {عملة: مبلغ} بترتيب ثابت وموحّد (دينار عراقي، دولار، ثم باقي
    العملات أبجدياً) بدل الاعتماد على ترتيب استرجاعها العشوائي من قاعدة
    البيانات - يضمن ظهور نفس الترتيب دائماً في كل شاشة بالبرنامج، بحيث لا يبدو
    وكأن هناك اختلافاً بين شاشتين تعرضان نفس الأرقام بترتيب مختلف فقط"""
    def sort_key(cur):
        try:
            return (0, _CURRENCY_ORDER.index(cur))
        except ValueError:
            return (1, cur)
    return {k: d[k] for k in sorted(d.keys(), key=sort_key)}


class Database:
    def __init__(self, db_path=DB_FILE, dek_key=None, salt_bytes=None, enc_path=None, initial_bytes=None):
        """وضعان: عادي (dek_key=None) يفتح ملف SQLite مباشرة كما كان دائماً -
        يُستخدم فقط داخلياً بواسطة create_encrypted_database/open_encrypted_database
        أعلاه في الوضع الطبيعي للبرنامج؛ أو مشفَّر (dek_key معطى) حيث تُحمَّل
        البيانات بالكامل إلى الذاكرة بعد فك تشفيرها، وتُعاد كتابتها مشفَّرة
        تلقائياً على القرص عند كل commit() عبر _CommitHookConnection"""
        self.dek_key = dek_key
        self.salt_bytes = salt_bytes
        self.enc_path = enc_path
        self.db_path = enc_path or db_path

        if dek_key is not None:
            raw_conn = sqlite3.connect(":memory:")
            raw_conn.row_factory = sqlite3.Row
            if initial_bytes is not None:
                raw_conn.deserialize(initial_bytes)
            self.conn = _CommitHookConnection(raw_conn, self._flush_encrypted)
        else:
            raw_conn = sqlite3.connect(db_path)
            raw_conn.row_factory = sqlite3.Row
            self.conn = raw_conn

        self.conn.execute("PRAGMA foreign_keys = ON")
        self._create_tables()
        if dek_key is not None:
            # يضمن أن الملف المشفَّر على القرص يعكس فوراً أي جداول/أعمدة جديدة
            # أضافها الترحيل التلقائي أعلاه عند فتح نسخة قديمة من قاعدة البيانات
            self._flush_encrypted()

    def _flush_encrypted(self):
        """يُعاد تشفير كامل قاعدة البيانات الحالية (من الذاكرة) وكتابتها على
        القرص - يُستدعى تلقائياً بعد كل commit() في الوضع المشفَّر فقط"""
        if self.dek_key is None or not self.enc_path:
            return
        data = self.conn._real.serialize()
        _write_encrypted_file(self.enc_path, self.salt_bytes, data, self.dek_key)

    def replace_all_data(self, file_bytes):
        """يستبدل محتوى قاعدة البيانات بالكامل من بايتات ملف SQLite خام (تُستخدم
        عند استعادة نسخة احتياطية). يتعرّف تلقائياً هل الملف المُستعاد نسخة
        قديمة غير مشفَّرة (فيشفّرها بمفتاح الجلسة الحالية قبل حفظها كي لا يبقى
        الملف "مشفَّراً" اسمياً فقط بينما محتواه نص صريح) أو نسخة مشفَّرة مسبقاً
        بنفس الصيغة (فينسخها مباشرة)، وكذلك يعمل بشكل طبيعي في الوضع غير
        المشفَّر أصلاً. يُغلق الاتصال الحالي بعدها - يجب إعادة تشغيل البرنامج"""
        is_plaintext = file_bytes[:16] == b"SQLite format 3\x00"
        target_path = self.enc_path if self.dek_key is not None else self.db_path

        # الإغلاق يسبق تبديل الملف لا يتبعه: ويندوز يرفض استبدال ملف ما زال
        # مفتوحاً، فكان os.replace يفشل بـ Access denied في الوضع غير المشفَّر
        # وتُجهض الاستعادة كلها. الوضع المشفَّر لم يكن يُظهر العيب لأنه يكتب
        # ملف .enc مباشرة بلا إعادة تسمية.
        try:
            real_conn = getattr(self.conn, "_real", self.conn)
            real_conn.close()
        except Exception:
            pass

        if self.dek_key is not None and is_plaintext:
            _write_encrypted_file(self.enc_path, self.salt_bytes, file_bytes, self.dek_key)
        else:
            tmp_path = target_path + ".tmp"
            with open(tmp_path, "wb") as fh:
                fh.write(file_bytes)
            os.replace(tmp_path, target_path)

    # ---------------------------------------------------------------
    # إنشاء الجداول والترحيل الآمن للنسخ القديمة
    # ---------------------------------------------------------------
    def _create_tables(self):
        c = self.conn.cursor()

        c.execute("""
        CREATE TABLE IF NOT EXISTS persons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT,
            notes TEXT,
            created_at TEXT
        )
        """)

        # الديون: لنا (الشخص مدين لنا) / علينا (نحن مدينون له)
        c.execute("""
        CREATE TABLE IF NOT EXISTS debts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id INTEGER NOT NULL,
            direction TEXT NOT NULL,        -- 'لنا' or 'علينا'
            currency TEXT NOT NULL,
            amount REAL NOT NULL,
            paid_amount REAL NOT NULL DEFAULT 0,
            description TEXT,
            date TEXT,                      -- يشمل التاريخ والوقت: YYYY-MM-DD HH:MM
            FOREIGN KEY(person_id) REFERENCES persons(id) ON DELETE CASCADE
        )
        """)

        # الأمانات: يمكن أن تحتوي على عملة أساسية وعملة ثانية اختيارية (وديعة مزدوجة العملة)
        c.execute("""
        CREATE TABLE IF NOT EXISTS amanat (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id INTEGER NOT NULL,
            currency TEXT NOT NULL,
            amount REAL NOT NULL,
            description TEXT,
            date TEXT,
            status TEXT NOT NULL DEFAULT 'نشطة',   -- نشطة / مسحوبة جزئياً / مسحوبة بالكامل
            return_date TEXT,
            FOREIGN KEY(person_id) REFERENCES persons(id) ON DELETE CASCADE
        )
        """)

        # سجل استرجاعات الأمانات: كل عملية استرجاع (جزئية أو كلية) تُسجل كسطر منفصل بوصفه وعملته الخاصة
        c.execute("""
        CREATE TABLE IF NOT EXISTS amanat_returns (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            amanah_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            description TEXT,
            date TEXT,
            FOREIGN KEY(amanah_id) REFERENCES amanat(id) ON DELETE CASCADE
        )
        """)

        # سجل دفعات تسديد الديون: كل دفعة تسديد (جزئية أو كلية) تُسجل كسطر منفصل
        # بوصفها الخاص، بنفس فكرة سجل سحوبات الأمانات - يتيح حذف/تصحيح دفعة معينة
        c.execute("""
        CREATE TABLE IF NOT EXISTS debt_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            debt_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            description TEXT,
            date TEXT,
            FOREIGN KEY(debt_id) REFERENCES debts(id) ON DELETE CASCADE
        )
        """)

        # الحوالات اليومية
        c.execute("""
        CREATE TABLE IF NOT EXISTS transfers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id INTEGER,               -- يمكن أن تكون NULL لزبون عابر
            type TEXT NOT NULL,             -- صادرة / واردة
            currency TEXT NOT NULL,
            amount REAL NOT NULL,
            commission REAL NOT NULL DEFAULT 0,
            destination TEXT,
            date TEXT,
            status TEXT NOT NULL DEFAULT 'مكتملة',  -- مكتملة / قيد التنفيذ
            notes TEXT,
            FOREIGN KEY(person_id) REFERENCES persons(id) ON DELETE CASCADE
        )
        """)

        # دفعات التسديد الجزئي لحوالة بالأجل: كل دفعة بعمولتها الخاصة، محسوبة
        # حسب تاريخ تلك الدفعة بالذات على مبلغها هي فقط (وليس كامل مبلغ الحوالة
        # الأصلي) - تسمح بتسديد حوالة على أكثر من دفعة، والعمولة النهائية
        # للحوالة = مجموع عمولات كل الدفعات المسجَّلة هنا
        c.execute("""
        CREATE TABLE IF NOT EXISTS transfer_payments (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            transfer_id INTEGER NOT NULL,
            amount REAL NOT NULL,
            commission REAL NOT NULL DEFAULT 0,
            description TEXT,
            date TEXT,
            FOREIGN KEY(transfer_id) REFERENCES transfers(id) ON DELETE CASCADE
        )
        """)

        # عمليات بيع وشراء العملات الورقية
        c.execute("""
        CREATE TABLE IF NOT EXISTS currency_ops (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id INTEGER,              -- يمكن ان تكون NULL لزبون عابر
            operation TEXT NOT NULL,        -- بيع / شراء
            currency TEXT NOT NULL,
            amount REAL NOT NULL,           -- كمية العملة الاجنبية
            rate REAL NOT NULL,             -- السعر الذي تم به التعامل
            cost_rate REAL,                 -- سعر التكلفة/المرجعي (اختياري لحساب الربح)
            total_iqd REAL NOT NULL,        -- amount * rate
            profit REAL NOT NULL DEFAULT 0,
            date TEXT,
            notes TEXT,
            FOREIGN KEY(person_id) REFERENCES persons(id) ON DELETE SET NULL
        )
        """)

        # لوحة أسعار العملات (تُدار يدوياً وتُعرض كبطاقات في لوحة التحكم)
        c.execute("""
        CREATE TABLE IF NOT EXISTS currency_rates (
            currency TEXT PRIMARY KEY,
            buy_rate REAL,
            sell_rate REAL,
            updated_at TEXT
        )
        """)

        # إعدادات عامة للبرنامج (مثل الطابعة المفضلة) - جدول مفتاح/قيمة بسيط
        c.execute("""
        CREATE TABLE IF NOT EXISTS app_settings (
            key TEXT PRIMARY KEY,
            value TEXT
        )
        """)

        # حسابات مستخدمي البرنامج - كل مستخدم بكلمة سر خاصة (مشفَّرة بـ PBKDF2،
        # لا تُخزَّن كلمة السر نفسها أبداً). كلمة السر الرئيسية للمدير (للطوارئ
        # عند نسيان كل كلمات السر) تُخزَّن منفصلة في app_settings وليس هنا
        c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            username TEXT NOT NULL UNIQUE,
            password_hash TEXT NOT NULL,
            salt TEXT NOT NULL,
            role TEXT NOT NULL DEFAULT 'user',
            is_active INTEGER NOT NULL DEFAULT 1,
            created_at TEXT
        )
        """)

        # نظام مستقل تماماً لبيع وشراء السيارات: قائمة أشخاص خاصة به (بمعزل عن
        # جدول persons الأساسي)، وسجل عمليات سحب/إيداع مالية لكل شخص، بنفس
        # فكرة الرصيد الجاري في نظام الأشخاص العام لكن منفصل بالكامل عنه
        c.execute("""
        CREATE TABLE IF NOT EXISTS car_persons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            phone TEXT,
            notes TEXT,
            created_at TEXT
        )
        """)
        c.execute("""
        CREATE TABLE IF NOT EXISTS car_operations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            car_person_id INTEGER NOT NULL,
            type TEXT NOT NULL,           -- سحب / إيداع
            currency TEXT NOT NULL,
            amount REAL NOT NULL,
            car_info TEXT,                -- وصف السيارة (نوع/موديل/رقم) - اختياري
            description TEXT,
            date TEXT,
            FOREIGN KEY(car_person_id) REFERENCES car_persons(id) ON DELETE CASCADE
        )
        """)

        # التوسعة: تتبّع كل سيارة كسجل مستقل تحت الشخص (بدلاً من سحب/إيداع عام) -
        # يمكن أن يكون للشخص أكثر من سيارة، ولكل سيارة حالتها وثمن شرائها الكلي
        # وحصتنا الممولة، وثمن بيعها ونسبة/مبلغ ربحنا المتفق عليه عند البيع
        c.execute("""
        CREATE TABLE IF NOT EXISTS cars (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            car_person_id INTEGER NOT NULL,
            car_info TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'قيد الشراء',
            currency TEXT NOT NULL DEFAULT 'USD',
            total_purchase_price REAL,
            sale_price REAL,
            profit_share_percent REAL,
            profit_share_amount REAL,
            purchase_date TEXT,
            sale_date TEXT,
            notes TEXT,
            created_at TEXT,
            FOREIGN KEY(car_person_id) REFERENCES car_persons(id) ON DELETE CASCADE
        )
        """)
        # حركات مالية لكل سيارة: تمويل_شراء (دفعنا لشراء السيارة) / تمويل_إصلاح
        # (دفعنا لتكاليف إصلاح إضافية) / إرجاع (الشخص أعاد لنا مبلغاً بعد البيع)
        c.execute("""
        CREATE TABLE IF NOT EXISTS car_transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            car_id INTEGER NOT NULL,
            type TEXT NOT NULL,
            amount REAL NOT NULL,
            currency TEXT NOT NULL,
            date TEXT,
            note TEXT,
            FOREIGN KEY(car_id) REFERENCES cars(id) ON DELETE CASCADE
        )
        """)

        # النظام المبسّط الجديد: سجل عمليات "قبض/دفع" مستقل لكل شخص - كل عملية
        # تُسجَّل وحدها بدون أي توزيع على ديون أو أمانات محددة؛ الرصيد (لنا/علينا)
        # هو ببساطة المجموع الجبري لكل هذه العمليات (دفع = +، قبض = -)
        c.execute("""
        CREATE TABLE IF NOT EXISTS person_operations (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id INTEGER,             -- NULL = حركة خزينة عامة (غير مرتبطة بشخص)
            type TEXT NOT NULL,           -- قبض / سحب
            currency TEXT NOT NULL,
            amount REAL NOT NULL,
            description TEXT,
            date TEXT,
            linked_transfer_id INTEGER,   -- إن نشأت تلقائياً من تسوية حوالة بالأجل
            category TEXT,                -- بند المصروف/الإيراد (للحركات العامة فقط)
            FOREIGN KEY(person_id) REFERENCES persons(id) ON DELETE CASCADE
        )
        """)

        # كشوفات حساب الأشخاص: نقطة تصفية/فحص تُسجِّل الرصيد اللحظي (لنا/علينا)
        # في تاريخ معين، لتمييز العمليات اللاحقة عن السابقة لها بسهولة
        c.execute("""
        CREATE TABLE IF NOT EXISTS account_statements (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            person_id INTEGER NOT NULL,
            date TEXT,
            balance_snapshot TEXT,   -- JSON: {"to_us": {...}, "on_us": {...}, "net": {...}}
            notes TEXT,
            FOREIGN KEY(person_id) REFERENCES persons(id) ON DELETE CASCADE
        )
        """)

        # ------------------- ترحيلات آمنة للنسخ القديمة -------------------

        # ترحيل: السماح بحوالات "زبون عابر" (بدون شخص محدد) للقواعد القديمة التي
        # كانت تفرض وجود شخص إلزامياً على كل حوالة - SQLite لا يدعم إزالة قيد
        # NOT NULL مباشرة، فنعيد بناء الجدول بنفس بنيته الحالية الكاملة (بكل
        # الأعمدة المُرحَّلة سابقاً) فقط مع تخفيف هذا القيد تحديداً
        c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='transfers'")
        row = c.fetchone()
        if row and "person_id INTEGER NOT NULL" in row["sql"]:
            old_sql = row["sql"]
            new_sql = old_sql.replace("person_id INTEGER NOT NULL", "person_id INTEGER", 1)
            new_sql = new_sql.replace("CREATE TABLE transfers", "CREATE TABLE transfers_new", 1)
            c.execute("PRAGMA table_info(transfers)")
            old_cols = ", ".join(col["name"] for col in c.fetchall())
            c.execute(new_sql)
            c.execute(f"INSERT INTO transfers_new ({old_cols}) SELECT {old_cols} FROM transfers")
            c.execute("DROP TABLE transfers")
            c.execute("ALTER TABLE transfers_new RENAME TO transfers")
            self.conn.commit()

        # ترحيل: السماح بعمليات خزينة عامة (بدون شخص محدد) في person_operations
        # لمن استخدم إصدارات سابقة كانت تفرض شخصاً إلزامياً على كل عملية
        c.execute("SELECT sql FROM sqlite_master WHERE type='table' AND name='person_operations'")
        row = c.fetchone()
        if row and "person_id INTEGER NOT NULL" in row["sql"]:
            old_sql = row["sql"]
            new_sql = old_sql.replace("person_id INTEGER NOT NULL", "person_id INTEGER", 1)
            new_sql = new_sql.replace("CREATE TABLE person_operations", "CREATE TABLE person_operations_new", 1)
            c.execute("PRAGMA table_info(person_operations)")
            old_cols = ", ".join(col["name"] for col in c.fetchall())
            c.execute(new_sql)
            c.execute(f"INSERT INTO person_operations_new ({old_cols}) SELECT {old_cols} FROM person_operations")
            c.execute("DROP TABLE person_operations")
            c.execute("ALTER TABLE person_operations_new RENAME TO person_operations")
            self.conn.commit()

        def try_add_column(table, coldef):
            try:
                c.execute(f"ALTER TABLE {table} ADD COLUMN {coldef}")
                return True
            except sqlite3.OperationalError:
                return False

        # نظام الاسترجاع الجزئي (نسخة سابقة)
        added_returned = try_add_column("amanat", "returned_amount REAL NOT NULL DEFAULT 0")
        if added_returned:
            c.execute("UPDATE amanat SET returned_amount = amount, status = 'مسحوبة بالكامل' WHERE status = 'مسترجعة'")

        # دعم العملة الثانية للأمانة (وديعة مزدوجة العملة)
        try_add_column("amanat", "currency2 TEXT")
        try_add_column("amanat", "amount2 REAL NOT NULL DEFAULT 0")
        try_add_column("amanat", "returned_amount2 REAL NOT NULL DEFAULT 0")

        # دعم اختيار عملة كل عملية استرجاع على حدة
        try_add_column("amanat_returns", "currency TEXT")

        # ربط عملية السيارة بسيارة بعينها، وتصنيفها (شراء/إصلاح/إرجاع/أخرى).
        #
        # قبلهما كانت العملية تُسجَّل على *الشخص* فقط، ويُكتب وصف السيارة نصاً
        # حرّاً في `car_info` - فلا يعرف البرنامج أي سيارة تخصّها ولا يستطيع
        # حساب رصيد سيارة واحدة. وكان إلى جانبها دفتر ثانٍ (`car_transactions`)
        # مرتبط بالسيارة بمفردات مختلفة تماماً (تمويل_شراء/تمويل_إصلاح/إرجاع)،
        # لا يُوصَل إليه إلا بعد ثلاث نقرات داخل ملف الشخص. دفتران متوازيان
        # لنفس المال هما سبب إرباك القسم كله.
        #
        # القاعدة بعد اليوم: العملية إمّا لسيارة (car_id مضبوط) وإمّا للشخص
        # (car_id فارغ) - لا الاثنين معاً، وإلا حُسب المبلغ مرتين في الرصيد.
        try_add_column("car_operations", "car_id INTEGER")
        try_add_column("car_operations", "category TEXT")

        # دعم تاريخ السداد المتوقع للديون (لتنبيه المستخدم بالديون المتأخرة)
        try_add_column("debts", "due_date TEXT")

        self.conn.commit()

        # ترحيل: أي أمانة لها مبلغ مسترجع من نظام سابق بدون سجل تفصيلي، نضيف لها سطراً تاريخياً واحداً
        c.execute("""
            SELECT id, currency, returned_amount, return_date FROM amanat
            WHERE returned_amount > 0
            AND id NOT IN (SELECT DISTINCT amanah_id FROM amanat_returns)
        """)
        for r in c.fetchall():
            c.execute(
                "INSERT INTO amanat_returns (amanah_id, amount, description, date, currency) VALUES (?,?,?,?,?)",
                (r["id"], r["returned_amount"], "استرجاع سابق (مرحّل تلقائياً من نظام سابق)",
                 r["return_date"] or now_str(), r["currency"]),
            )

        # ترحيل: أي سطر استرجاع قديم بدون عملة محددة، نعطيه عملة الأمانة الأصلية (الشريحة الأولى)
        c.execute("""
            UPDATE amanat_returns
            SET currency = (SELECT currency FROM amanat WHERE amanat.id = amanat_returns.amanah_id)
            WHERE currency IS NULL
        """)

        # ترحيل: توحيد مصطلح "مسترجعة" القديم إلى "مسحوبة" الجديد في الحالات المخزنة سابقاً
        c.execute("UPDATE amanat SET status = 'مسحوبة بالكامل' WHERE status = 'مسترجعة بالكامل'")
        c.execute("UPDATE amanat SET status = 'مسحوبة جزئياً' WHERE status = 'مسترجعة جزئياً'")

        # ترحيل: أي دين له مبلغ مسدد من نظام سابق بدون سجل تفصيلي، نضيف له سطراً تاريخياً واحداً
        c.execute("""
            SELECT id, paid_amount, date FROM debts
            WHERE paid_amount > 0
            AND id NOT IN (SELECT DISTINCT debt_id FROM debt_payments)
        """)
        for r in c.fetchall():
            c.execute(
                "INSERT INTO debt_payments (debt_id, amount, description, date) VALUES (?,?,?,?)",
                (r["id"], r["paid_amount"], "تسديد سابق (مرحّل تلقائياً من نظام سابق)", r["date"] or now_str()),
            )

        # دعم حقل المستفيد في الحوالات
        try_add_column("transfers", "beneficiary TEXT")

        # دعم الحوالات "بالأجل" مع عمولة تتغير تلقائياً حسب مدة التسديد
        try_add_column("transfers", "is_credit INTEGER NOT NULL DEFAULT 0")
        try_add_column("transfers", "commission_rate_normal REAL")   # لكل مليون، إن سُددت خلال مهلة السماح
        try_add_column("transfers", "commission_rate_late REAL")     # لكل مليون، إن تجاوزت مهلة السماح
        try_add_column("transfers", "grace_days INTEGER")            # مهلة السماح بالأيام (افتراضي 3)
        try_add_column("transfers", "settled_date TEXT")             # تاريخ التسديد الفعلي، فارغ إن لم تُسدد بعد
        try_add_column("transfers", "linked_debt_id INTEGER")         # (قديم، لم يعد يُستخدم للربط الفعلي)
        try_add_column("transfers", "linked_operation_id INTEGER")    # عملية القبض/الدفع المرتبطة بهذه الحوالة بالأجل
        try_add_column("transfers", "settlement_operation_id INTEGER")  # عملية التسديد التلقائية عند التسوية
        try_add_column("person_operations", "category TEXT")  # بند المصروف/الإيراد (للحركات العامة فقط)
        # يربط دفعة الحوالة بسطر القبض/الدفع المرئي الذي أنشأته تحديداً، حتى
        # يُحذف سجل الدفعة تلقائياً معه إن حُذف ذلك السطر من سجل عمليات الشخص
        # (بدل أن يبقى "متبقي الحوالة" ثابتاً كأن شيئاً لم يُحذف)
        try_add_column("transfer_payments", "person_operation_id INTEGER")

        # ترحيل: توحيد مصطلح "دفع" القديم إلى "سحب" الجديد في أي عمليات سابقة
        # (تعديل تسمية فقط، لا يغيّر أي مبلغ أو حساب)
        c.execute("UPDATE person_operations SET type='سحب' WHERE type='دفع'")

        # اتفاقية عمولة افتراضية لكل شخص (تُستخدم كقالب جاهز عند تسجيل حوالة بالأجل له)
        try_add_column("persons", "default_commission_rate REAL")
        try_add_column("persons", "default_commission_rate_late REAL")
        try_add_column("persons", "default_grace_days INTEGER")

        self.conn.commit()
    # ---------------------------------------------------------------
    def add_person(self, name, phone="", notes=""):
        c = self.conn.cursor()
        c.execute(
            "INSERT INTO persons (name, phone, notes, created_at) VALUES (?,?,?,?)",
            (name.strip(), phone.strip(), notes.strip(), now_str()),
        )
        self.conn.commit()
        return c.lastrowid

    def update_person(self, person_id, name, phone, notes):
        self.conn.execute(
            "UPDATE persons SET name=?, phone=?, notes=? WHERE id=?",
            (name.strip(), phone.strip(), notes.strip(), person_id),
        )
        self.conn.commit()

    def delete_person(self, person_id):
        self.conn.execute("DELETE FROM persons WHERE id=?", (person_id,))
        self.conn.commit()

    def find_person_by_name(self, name):
        """يبحث عن شخص بنفس الاسم بالضبط (بتجاهل المسافات الزائدة وحالة الأحرف)
        لمنع إضافة نفس الشخص مرتين بالخطأ"""
        c = self.conn.cursor()
        c.execute("SELECT * FROM persons WHERE LOWER(TRIM(name)) = LOWER(TRIM(?))", (name,))
        return c.fetchone()

    def get_persons(self, search=""):
        """البحث بالمقاطع لا بالسلسلة المتصلة: «سال محم كاظ» يجد «سالم محمد كاظم».

        التصفية في بايثون لا في SQL لأن `LIKE` لا يعرف تطبيع الهمزات ولا
        الفجوات بين المقاطع. الجدول بحدود مئتي صف، فقراءته كاملاً أرخص بكثير
        من أن يعجز الموظف عن إيجاد زبون أمامه."""
        c = self.conn.cursor()
        c.execute("SELECT * FROM persons ORDER BY name")
        rows = c.fetchall()
        tokens = search_tokens(search)
        if not tokens:
            return rows
        return [r for r in rows if tokens_match(tokens, (r["name"], r["phone"]))]

    def get_person(self, person_id):
        c = self.conn.cursor()
        c.execute("SELECT * FROM persons WHERE id=?", (person_id,))
        return c.fetchone()

    # ---------------------------------------------------------------
    # الديون
    # ---------------------------------------------------------------
    def add_debt(self, person_id, direction, currency, amount, description, date, due_date=None):
        c = self.conn.cursor()
        c.execute(
            "INSERT INTO debts (person_id, direction, currency, amount, description, date, due_date) VALUES (?,?,?,?,?,?,?)",
            (person_id, direction, currency, amount, description, date, due_date),
        )
        self.conn.commit()
        return c.lastrowid

    def update_debt(self, debt_id, direction, currency, amount, description, date, due_date=None):
        """تعديل بيانات دين موجود. يرفض إذا كان المبلغ الجديد أقل من المبلغ المسدد سابقاً."""
        c = self.conn.cursor()
        c.execute("SELECT paid_amount FROM debts WHERE id=?", (debt_id,))
        row = c.fetchone()
        if row and amount < row["paid_amount"]:
            raise ValueError(f"لا يمكن أن يكون المبلغ أقل من المبلغ المسدد سابقاً ({row['paid_amount']:,.0f})")
        c.execute(
            "UPDATE debts SET direction=?, currency=?, amount=?, description=?, date=?, due_date=? WHERE id=?",
            (direction, currency, amount, description, date, due_date, debt_id),
        )
        self.conn.commit()

    def pay_debt(self, debt_id, paid_amount, description="", date=None):
        """تسجيل دفعة تسديد (جزئية أو كلية) كسطر مستقل بوصفها الخاص في سجل debt_payments،
        مع تحديث المبلغ الإجمالي المسدد على الدين."""
        date = date or now_str()
        c = self.conn.cursor()
        c.execute("SELECT paid_amount FROM debts WHERE id=?", (debt_id,))
        row = c.fetchone()
        if not row:
            return
        c.execute(
            "INSERT INTO debt_payments (debt_id, amount, description, date) VALUES (?,?,?,?)",
            (debt_id, paid_amount, description, date),
        )
        new_paid = row["paid_amount"] + paid_amount
        c.execute("UPDATE debts SET paid_amount=? WHERE id=?", (new_paid, debt_id))
        self.conn.commit()
        self._resync_linked_transfer_commission(debt_id)

    def get_debt_payments(self, debt_id):
        """يرجع سجل كل دفعات التسديد الفردية لدين معين، كل دفعة بوصفها الخاص"""
        c = self.conn.cursor()
        c.execute("SELECT * FROM debt_payments WHERE debt_id=? ORDER BY date DESC, id DESC", (debt_id,))
        return c.fetchall()

    def delete_debt_payment(self, payment_id):
        """حذف دفعة تسديد معينة وإعادة حساب المبلغ المسدد الإجمالي تلقائياً (تراجع كامل عن تلك الدفعة)"""
        c = self.conn.cursor()
        c.execute("SELECT debt_id FROM debt_payments WHERE id=?", (payment_id,))
        row = c.fetchone()
        if not row:
            return
        debt_id = row["debt_id"]
        c.execute("DELETE FROM debt_payments WHERE id=?", (payment_id,))
        c.execute("SELECT SUM(amount) as total FROM debt_payments WHERE debt_id=?", (debt_id,))
        total_paid = c.fetchone()["total"] or 0
        c.execute("UPDATE debts SET paid_amount=? WHERE id=?", (total_paid, debt_id))
        self.conn.commit()
        self._resync_linked_transfer_commission(debt_id)

    def _resync_linked_transfer_commission(self, debt_id):
        """إن كان هذا الدين مرتبطاً بحوالة بالأجل، نعيد حساب عمولتها المُقسَّمة
        فوراً بعد أي دفعة جديدة أو حذف دفعة على هذا الدين تحديداً"""
        c = self.conn.cursor()
        c.execute("SELECT id FROM transfers WHERE linked_debt_id=?", (debt_id,))
        row = c.fetchone()
        if row:
            self.recalc_transfer_commission(row["id"])

    def delete_debt(self, debt_id):
        self.conn.execute("DELETE FROM debts WHERE id=?", (debt_id,))
        self.conn.commit()

    def update_debt_person(self, debt_id, new_person_id):
        """تغيير الشخص المرتبط بدين موجود دون حذفه وإعادة إدخاله"""
        self.conn.execute("UPDATE debts SET person_id=? WHERE id=?", (new_person_id, debt_id))
        self.conn.commit()

    def get_debt(self, debt_id):
        c = self.conn.cursor()
        c.execute("""SELECT d.*, p.name as person_name FROM debts d
                     JOIN persons p ON p.id = d.person_id WHERE d.id=?""", (debt_id,))
        return c.fetchone()

    def get_active_debts_for_currency(self, person_id, direction, currency):
        """يرجع كل الديون غير المسددة بالكامل لشخص معين، باتجاه وعملة محددين،
        الأقدم أولاً، مع المبلغ المتبقي على كل واحد منها"""
        c = self.conn.cursor()
        c.execute("""SELECT * FROM debts WHERE person_id=? AND direction=? AND currency=?
                     AND (amount - paid_amount) > 0 ORDER BY date ASC, id ASC""",
                  (person_id, direction, currency))
        return [{"debt_id": r["id"], "remaining": r["amount"] - r["paid_amount"], "date": r["date"]}
                for r in c.fetchall()]

    def pay_debts_combined(self, person_id, direction, currency, total_amount, description="", date=None):
        """تسديد مبلغ إجمالي واحد بعملة واتجاه معينين، يُوزَّع تلقائياً على كل
        ديون الشخص غير المسددة بنفس العملة والاتجاه (الأقدم أولاً) بدل تسديد كل
        دين يدوياً على حدة. يرجع (allocations, remaining_unfulfilled) بنفس فكرة
        withdraw_amanah_combined"""
        date = date or now_str()
        candidates = self.get_active_debts_for_currency(person_id, direction, currency)
        remaining = total_amount
        allocations = []
        for item in candidates:
            if remaining <= 0:
                break
            take = min(item["remaining"], remaining)
            if take <= 0:
                continue
            self.pay_debt(item["debt_id"], take, description, date)
            allocations.append({"debt_id": item["debt_id"], "amount": take})
            remaining -= take
        return allocations, remaining

    def get_debts(self, person_id=None):
        c = self.conn.cursor()
        if person_id:
            c.execute("""SELECT d.*, p.name as person_name FROM debts d
                         JOIN persons p ON p.id = d.person_id
                         WHERE d.person_id=? ORDER BY d.date DESC""", (person_id,))
        else:
            c.execute("""SELECT d.*, p.name as person_name FROM debts d
                         JOIN persons p ON p.id = d.person_id
                         ORDER BY d.date DESC""")
        return c.fetchall()

    def get_overdue_debts(self):
        """يرجع كل الديون التي تجاوزت تاريخ سدادها المتوقع ولا تزال قائمة (لم تُسدد بالكامل)"""
        today_str = datetime.now().strftime("%Y-%m-%d")
        c = self.conn.cursor()
        c.execute("""SELECT d.*, p.name as person_name, p.phone as person_phone FROM debts d
                     JOIN persons p ON p.id = d.person_id
                     WHERE d.due_date IS NOT NULL AND d.due_date != ''
                     AND substr(d.due_date, 1, 10) < ?
                     AND (d.amount - d.paid_amount) > 0
                     ORDER BY d.due_date ASC""", (today_str,))
        return c.fetchall()

    def totals_debts(self, date_from=None, date_to=None):
        query = "SELECT direction, currency, SUM(amount - paid_amount) as total FROM debts"
        conditions, params = [], []
        if date_from:
            conditions.append("date >= ?")
            params.append(date_from)
        if date_to:
            conditions.append("date <= ?")
            params.append(date_to)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " GROUP BY direction, currency"
        c = self.conn.cursor()
        c.execute(query, params)
        return c.fetchall()

    def totals_person_operations(self, date_from=None, date_to=None):
        """إجمالي عمليات القبض/الدفع لكل الأشخاص مجتمعين ضمن فترة زمنية،
        محسوبة كصافي (لنا/علينا) لكل عملة - تحل محل إجماليات الديون/الأمانات
        القديمة في التقارير العامة بعد التحوّل للنظام المبسط.
        مهم: يُحسب صافي كل شخص على حدة أولاً ثم يُجمع لنا/علينا كل على حدة عبر
        كل الأشخاص - وليس تجميع كل المبالغ الخام معاً قبل الفصل، لأن ذلك يُصفّر
        (أو يُقلّل) الإجمالي الظاهر بشكل خاطئ إذا كان لدى شخص ما مبلغ مستحق لنا
        وشخص آخر مبلغ مستحق عليه في نفس العملة (مبلغان منفصلان لشخصين مختلفين
        لا يجوز تصفيتهما ضد بعضهما)"""
        query = "SELECT person_id, type, currency, SUM(amount) as total FROM person_operations"
        conditions, params = [], []
        if date_from:
            conditions.append("date >= ?")
            params.append(date_from)
        if date_to:
            conditions.append("date <= ?")
            params.append(date_to)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " GROUP BY person_id, type, currency"
        c = self.conn.cursor()
        c.execute(query, params)
        per_person = {}
        for r in c.fetchall():
            pid = r["person_id"]
            per_person.setdefault(pid, {})
            sign = 1 if r["type"] == "سحب" else -1
            per_person[pid][r["currency"]] = per_person[pid].get(r["currency"], 0) + sign * r["total"]

        to_us, on_us = {}, {}
        for net in per_person.values():
            for cur, amt in net.items():
                if amt > 0.0001:
                    to_us[cur] = to_us.get(cur, 0) + amt
                elif amt < -0.0001:
                    on_us[cur] = on_us.get(cur, 0) - amt
        net_total = {cur: to_us.get(cur, 0) - on_us.get(cur, 0) for cur in set(to_us) | set(on_us)}
        return {"to_us": order_currency_map(to_us), "on_us": order_currency_map(on_us),
                "net": order_currency_map(net_total)}

    # ---------------------------------------------------------------
    # الأمانات (تدعم عملة ثانية اختيارية ضمن نفس السجل)
    # ---------------------------------------------------------------
    def add_amanah(self, person_id, currency, amount, description, date,
                    currency2=None, amount2=0):
        c = self.conn.cursor()
        c.execute(
            """INSERT INTO amanat (person_id, currency, amount, description, date, status,
                                    currency2, amount2, returned_amount2)
               VALUES (?,?,?,?,?,'نشطة',?,?,0)""",
            (person_id, currency, amount, description, date, currency2, amount2 or 0),
        )
        self.conn.commit()
        return c.lastrowid

    def update_amanah(self, amanah_id, currency, amount, description, date, currency2=None, amount2=0):
        """تعديل بيانات أمانة موجودة. يرفض تقليل مبلغ أي شريحة عن ما سُحب منها فعلاً،
        ويرفض تغيير عملة شريحة إذا كان قد سُحب منها مبلغ بالفعل."""
        c = self.conn.cursor()
        c.execute("SELECT * FROM amanat WHERE id=?", (amanah_id,))
        row = c.fetchone()
        if not row:
            return
        if amount < row["returned_amount"]:
            raise ValueError(f"لا يمكن أن يكون المبلغ الأول أقل من المبلغ المسحوب سابقاً ({row['returned_amount']:,.0f})")
        if currency != row["currency"] and row["returned_amount"] > 0:
            raise ValueError("لا يمكن تغيير العملة الأولى لوجود عمليات سحب مسجلة عليها")
        if row["returned_amount2"] and row["returned_amount2"] > 0:
            if not currency2 or currency2 != row["currency2"]:
                raise ValueError("لا يمكن تغيير أو إزالة العملة الثانية لوجود عمليات سحب مسجلة عليها")
            if amount2 < row["returned_amount2"]:
                raise ValueError(f"لا يمكن أن يكون المبلغ الثاني أقل من المبلغ المسحوب سابقاً ({row['returned_amount2']:,.0f})")

        c.execute(
            """UPDATE amanat SET currency=?, amount=?, description=?, date=?, currency2=?, amount2=?
               WHERE id=?""",
            (currency, amount, description, date, currency2, amount2 or 0, amanah_id),
        )

        # إعادة حساب الحالة بعد التعديل
        total_original = amount + (amount2 or 0)
        total_returned = row["returned_amount"] + (row["returned_amount2"] or 0)
        if total_original > 0 and total_returned >= total_original:
            status = "مسحوبة بالكامل"
        elif total_returned > 0:
            status = "مسحوبة جزئياً"
        else:
            status = "نشطة"
        c.execute("UPDATE amanat SET status=? WHERE id=?", (status, amanah_id))
        self.conn.commit()

    def return_amanah(self, amanah_id, currency, amount, description="", date=None):
        """تسجيل عملية استرجاع (جزئية أو كلية) بعملة محددة، كسطر مستقل بوصفه الخاص.
        currency يجب أن تطابق عملة الشريحة الأولى أو الثانية للأمانة."""
        date = date or now_str()
        c = self.conn.cursor()
        c.execute("SELECT * FROM amanat WHERE id=?", (amanah_id,))
        row = c.fetchone()
        if not row:
            return

        if currency == row["currency"]:
            remaining = row["amount"] - row["returned_amount"]
            field_returned = "returned_amount"
        elif row["currency2"] and currency == row["currency2"]:
            remaining = row["amount2"] - row["returned_amount2"]
            field_returned = "returned_amount2"
        else:
            return  # عملة غير مرتبطة بهذه الأمانة

        if amount > remaining:
            amount = remaining
        if amount <= 0:
            return

        c.execute(
            "INSERT INTO amanat_returns (amanah_id, amount, description, date, currency) VALUES (?,?,?,?,?)",
            (amanah_id, amount, description, date, currency),
        )

        new_val = (row[field_returned] or 0) + amount
        c.execute(f"UPDATE amanat SET {field_returned}=? WHERE id=?", (new_val, amanah_id))

        # إعادة حساب الحالة العامة بجمع كل الشرائح
        c.execute("SELECT * FROM amanat WHERE id=?", (amanah_id,))
        row2 = c.fetchone()
        total_original = row2["amount"] + (row2["amount2"] or 0)
        total_returned = (row2["returned_amount"] or 0) + (row2["returned_amount2"] or 0)
        if total_original > 0 and total_returned >= total_original:
            status = "مسحوبة بالكامل"
        elif total_returned > 0:
            status = "مسحوبة جزئياً"
        else:
            status = "نشطة"
        c.execute("UPDATE amanat SET status=?, return_date=? WHERE id=?", (status, date, amanah_id))
        self.conn.commit()

    def get_currencies_with_active_amanat(self, person_id):
        """يرجع كل العملات التي للشخص فيها رصيد أمانة نشط قابل للسحب حالياً"""
        c = self.conn.cursor()
        c.execute("""SELECT * FROM amanat WHERE person_id=? AND status != 'مسحوبة بالكامل'""", (person_id,))
        currencies = set()
        for a in c.fetchall():
            if a["amount"] - a["returned_amount"] > 0:
                currencies.add(a["currency"])
            if a["currency2"] and (a["amount2"] or 0) - (a["returned_amount2"] or 0) > 0:
                currencies.add(a["currency2"])
        return sorted(currencies)

    def get_currency_directions_with_active_debts(self, person_id):
        """يرجع كل تركيبات (الاتجاه، العملة) التي للشخص فيها دين غير مسدد بالكامل حالياً"""
        c = self.conn.cursor()
        c.execute("""SELECT DISTINCT direction, currency FROM debts
                     WHERE person_id=? AND (amount - paid_amount) > 0""", (person_id,))
        return [(r["direction"], r["currency"]) for r in c.fetchall()]

    def get_active_amanat_for_currency(self, person_id, currency):
        """يرجع كل الأمانات النشطة (غير المسحوبة بالكامل) لشخص معين وفيها رصيد
        متاح بعملة محددة (في أي من الشريحتين)، الأقدم أولاً، مع رصيدها المتاح"""
        c = self.conn.cursor()
        c.execute("""SELECT * FROM amanat WHERE person_id=? AND status != 'مسحوبة بالكامل'
                     ORDER BY date ASC, id ASC""", (person_id,))
        result = []
        for a in c.fetchall():
            if a["currency"] == currency:
                avail = a["amount"] - a["returned_amount"]
                if avail > 0:
                    result.append({"amanah_id": a["id"], "available": avail, "date": a["date"]})
            if a["currency2"] and a["currency2"] == currency:
                avail2 = (a["amount2"] or 0) - (a["returned_amount2"] or 0)
                if avail2 > 0:
                    result.append({"amanah_id": a["id"], "available": avail2, "date": a["date"]})
        return result

    # ---------------------------------------------------------------
    # النظام المبسّط الجديد: سجل عمليات "قبض / دفع" مستقل لكل شخص. كل عملية
    # تُسجَّل وحدها بدون أي توزيع على ديون أو أمانات محددة. الرصيد (لنا/علينا)
    # هو ببساطة المجموع الجبري لكل العمليات: دفع نزيد به رصيد "لنا" (أعطيناه
    # فصار مديناً لنا)، وقبض ننقص به رصيد "لنا" (استلمنا منه فقلّ ما يدين به)
    # ---------------------------------------------------------------
    def add_person_operation(self, person_id, op_type, currency, amount, description="", date=None,
                              linked_transfer_id=None, category=None):
        date = date or now_str()
        c = self.conn.cursor()
        c.execute(
            """INSERT INTO person_operations (person_id, type, currency, amount, description, date,
                                               linked_transfer_id, category) VALUES (?,?,?,?,?,?,?,?)""",
            (person_id, op_type, currency, amount, description, date, linked_transfer_id, category),
        )
        self.conn.commit()
        return c.lastrowid

    # ---------------------------------------------------------------
    # حركات الخزينة العامة: صرف/قبض لا يرتبط بشخص معين (إيجارات، صيانة،
    # فواتير، رواتب...) - تُسجَّل بنفس آلية عمليات الأشخاص (person_id=NULL)
    # فتدخل تلقائياً ضمن حسابات الخزنة والتقارير دون أي كود إضافي
    # ---------------------------------------------------------------
    DEFAULT_EXPENSE_CATEGORIES = ["إيجارات", "صيانة", "فواتير كهرباء", "رواتب", "شحن ونقل", "قرطاسية", "أخرى"]
    DEFAULT_INCOME_CATEGORIES = ["إيراد إضافي", "أرباح متنوعة", "أخرى"]

    def add_general_treasury_entry(self, op_type, currency, amount, category, description="", date=None):
        """صرف أو قبض عام على الخزينة، غير مرتبط بأي شخص (person_id=NULL)"""
        return self.add_person_operation(None, op_type, currency, amount, description, date,
                                          category=category)

    def get_treasury_ledger(self, currency, date_from=None, date_to=None):
        """يرجع كل حركات الخزينة (عمليات عامة + عمليات مرتبطة بأشخاص) بعملة
        واحدة، مرتبة زمنياً من الأقدم للأحدث، مع اسم الشخص إن وُجد - تُستخدم
        لبناء الميزان الجاري (الرصيد المتراكم) في تبويب الخزنة"""
        conditions, params = ["po.currency=?"], [currency]
        if date_from:
            conditions.append("po.date >= ?")
            params.append(date_from)
        if date_to:
            conditions.append("po.date <= ?")
            params.append(date_to)
        where = "WHERE " + " AND ".join(conditions)
        c = self.conn.cursor()
        c.execute(f"""SELECT po.*, p.name as person_name FROM person_operations po
                      LEFT JOIN persons p ON p.id = po.person_id
                      {where} ORDER BY po.date ASC, po.id ASC""", params)
        return c.fetchall()

    def get_general_treasury_entries(self, date_from=None, date_to=None):
        conditions, params = ["person_id IS NULL"], []
        if date_from:
            conditions.append("date >= ?")
            params.append(date_from)
        if date_to:
            conditions.append("date <= ?")
            params.append(date_to)
        where = "WHERE " + " AND ".join(conditions)
        c = self.conn.cursor()
        c.execute(f"SELECT * FROM person_operations {where} ORDER BY date ASC, id ASC", params)
        return c.fetchall()

    def get_operations_between(self, date_from=None, date_to=None):
        """عمليات القبض والسحب ضمن مدى تواريخ، مع اسم الشخص إن وُجد.

        الأحدث أولاً عكس بقية الدوال هنا: هذه للمراجعة السريعة أثناء الدوام،
        فآخر عملية سُجِّلت هي أول ما يريد المستخدم رؤيته، لا أقدمها.

        `date_from` و `date_to` تواريخ بصيغة 'YYYY-MM-DD'؛ يُوسَّع الأخير إلى
        '23:59' كي يشمل يومه كاملاً. و'23:59' لا '23:59:59' لأن `date` نصّ
        بصيغة 'YYYY-MM-DD HH:MM' بلا ثوانٍ (مفحوص: كل السجلات بطول 16 حرفاً)
        والمقارنة نصية، فأي لاحقة أطول تبقى أكبر من قيمة الحقل."""
        conditions, params = [], []
        if date_from:
            conditions.append("po.date >= ?")
            params.append(date_from[:10])
        if date_to:
            conditions.append("po.date <= ?")
            params.append(f"{date_to[:10]} 23:59")
        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""
        c = self.conn.cursor()
        c.execute(f"""SELECT po.*, p.name as person_name FROM person_operations po
                      LEFT JOIN persons p ON p.id = po.person_id
                      {where}
                      ORDER BY po.date DESC, po.id DESC""", params)
        return c.fetchall()

    def totals_operations_between(self, date_from=None, date_to=None):
        """مجموع القبض ومجموع السحب لكل عملة ضمن المدى.

        مجموعان خامان منفصلان بلا أي تصفية بينهما: هذا عرض لحركة لا لرصيد،
        فطرح أحدهما من الآخر يخفي حجم الحركة الفعلي."""
        received, withdrawn = {}, {}
        for row in self.get_operations_between(date_from, date_to):
            bucket = received if row["type"] == "قبض" else withdrawn
            bucket[row["currency"]] = bucket.get(row["currency"], 0) + (row["amount"] or 0)
        return order_currency_map(received), order_currency_map(withdrawn)

    def get_operations_of_day(self, day=None):
        """عمليات يوم واحد (اليوم افتراضياً) - حالة خاصة من `get_operations_between`"""
        day = (day or datetime.now().strftime("%Y-%m-%d"))[:10]
        return self.get_operations_between(day, day)

    def totals_operations_of_day(self, day=None):
        day = (day or datetime.now().strftime("%Y-%m-%d"))[:10]
        return self.totals_operations_between(day, day)

    def get_person_operations(self, person_id):
        c = self.conn.cursor()
        c.execute("""SELECT * FROM person_operations WHERE person_id=?
                     ORDER BY date ASC, id ASC""", (person_id,))
        return c.fetchall()

    def get_person_operation(self, op_id):
        c = self.conn.cursor()
        c.execute("SELECT * FROM person_operations WHERE id=?", (op_id,))
        return c.fetchone()

    def update_person_operation(self, op_id, op_type, currency, amount, description="", date=None):
        """يعدّل عملية في سجل الشخص، ويعكس التعديل على الحوالة إن كانت مرتبطة بها.

        كانت هذه الدالة تُحدِّث سطر `person_operations` وحده لا غير. ورصيد
        الشخص لا يُحسب من الأسطر المرتبطة بحوالة إطلاقاً - `get_person_combined_balance`
        يستثنيها (`linked_transfer_id IS NULL`) ثم يحسب مساهمة الحوالة من
        `transfers` و `transfer_payments` مباشرة. فكان تعديل مبلغ سطر دفعة
        يغيّر كشف الحساب المعروض ولا يحرّك الرصيد أبداً: ورقة الزبون تقول
        رقماً والبرنامج يحتسب رقماً آخر، بلا أي رسالة.

        `delete_person_operation` كانت تعالج هذا الارتباط بالكامل منذ البداية؛
        مسار التعديل وحده لم يُعطَ نفس المعاملة. الآن يُحدَّث سجل الدفعة معه،
        وتُعاد حالة السداد والعمولة إلى ما يوافق المبلغ الجديد.

        ترفع `ValueError` برسالة عربية واضحة في الحالات التي لا يصح فيها
        التعديل من هنا، فتعرضها الواجهة كما هي."""
        c = self.conn.cursor()
        c.execute("SELECT * FROM person_operations WHERE id=?", (op_id,))
        row = c.fetchone()
        if row is None:
            raise ValueError("العملية غير موجودة")
        date = date or now_str()
        transfer_id = row["linked_transfer_id"]

        def write_operation():
            self.conn.execute(
                "UPDATE person_operations SET type=?, currency=?, amount=?, description=?, date=? WHERE id=?",
                (op_type, currency, amount, description, date, op_id))

        # عملية عادية: لا شيء آخر يعتمد عليها
        if not transfer_id:
            with self.conn:
                write_operation()
            return

        t = self.get_transfer(transfer_id)
        if t is None:
            # ارتباط معلَّق بحوالة حُذفت - يُعامَل كعملية عادية بدل رفض التعديل
            with self.conn:
                write_operation()
            return

        # سطر «الحوالة المعلَّقة» نفسه ليس عملية مستقلة: `_sync_transfer_operation`
        # يعيد كتابته من مبلغ الحوالة عند أي تحديث، فتعديله هنا يُمحى لاحقاً
        if t["linked_operation_id"] == op_id:
            raise ValueError(
                "هذا السطر هو الحوالة بالأجل نفسها، ومبلغه يتبع مبلغ الحوالة.\n\n"
                "لتغييره عدّل الحوالة من شاشة «الحوالات».")

        c.execute("SELECT * FROM transfer_payments WHERE person_operation_id=?", (op_id,))
        payment = c.fetchone()
        if payment is None:
            with self.conn:
                write_operation()
            return

        # --- سطر دفعة: يجب أن يبقى متسقاً مع حوالته ---
        if currency != t["currency"]:
            # الرمز الخام لا اسم العملة المعروض: هذه الطبقة لا تعرف شيئاً عن
            # الواجهة، و`currency_symbol` تعيش في `qt_app/formatting.py`
            raise ValueError(
                f"عملة الدفعة يجب أن تبقى {t['currency']} كعملة الحوالة.")
        if op_type != row["type"]:
            raise ValueError(
                "لا يمكن تغيير نوع سطر دفعة الحوالة (قبض/سحب).\n\n"
                "احذفه وسجّل الدفعة من جديد إن كان النوع خاطئاً.")

        paid_without_this = self.get_transfer_paid_amount(transfer_id) - (payment["amount"] or 0)
        max_allowed = t["amount"] - paid_without_this
        if amount > max_allowed + 0.0001:
            raise ValueError(
                f"المبلغ ({amount:,.0f}) أكبر من المتبقي على الحوالة ({max_allowed:,.0f}).")

        # العمولة تُعاد من مبلغ الدفعة الجديد وتاريخها الجديد - نفس حساب
        # `apply_transfer_payment` تماماً، وإلا بقيت عمولة المبلغ القديم
        commission = self.calc_transfer_installment_commission(transfer_id, amount, date)
        new_paid = paid_without_this + amount
        fully_paid = new_paid >= (t["amount"] - 0.0001)

        # الكتابات الأربع في معاملة واحدة: نصفها المكتوب وحده يترك الحوالة
        # ورصيد الشخص في حالة متناقضة لا يكتشفها أحد
        with self.conn:
            write_operation()
            self.conn.execute(
                "UPDATE transfer_payments SET amount=?, commission=?, description=?, date=? WHERE id=?",
                (amount, commission, description, date, payment["id"]))
            if fully_paid:
                self.conn.execute(
                    "UPDATE transfers SET settled_date=COALESCE(settled_date, ?) WHERE id=?",
                    (date, transfer_id))
            else:
                # نقص المبلغ يعيد فتح حوالة كانت مُقفلة، وإلا بقيت «مُسددة»
                # وهي ناقصة، واختفى المتبقي من رصيد الشخص
                self.conn.execute("UPDATE transfers SET settled_date=NULL WHERE id=?", (transfer_id,))

        self._sync_transfer_operation(transfer_id)
        if fully_paid:
            self.conn.execute("UPDATE transfers SET commission=? WHERE id=?",
                              (self.get_transfer_paid_commission(transfer_id), transfer_id))
            self.conn.commit()
        else:
            self.recalc_transfer_commission(transfer_id)

    def delete_person_operation(self, op_id):
        """يحذف عملية من سجل عمليات الشخص. إن كانت هذه العملية مرتبطة بحوالة
        بالأجل، يُصلح الحوالة تلقائياً حسب نوع العملية المحذوفة:
        - سطر دفعة جزئية (أنشأته apply_transfer_payment): يُحذف سجل الدفعة
          المقابل من transfer_payments معه أيضاً، وإلا يبقى "المتبقي على
          الحوالة" كما هو رغم حذف الدفعة من السجل الظاهر للمستخدم
        - سطر "الحوالة المعلَّقة" نفسه: يُصفَّر ربطها بالحوالة (linked_operation_id)
          كي يُعاد إنشاؤه تلقائياً بشكل سليم عند أي تحديث لاحق، بدل أن تبقى
          الحوالة بلا أي سطر ظاهر في حساب الشخص"""
        c = self.conn.cursor()
        c.execute("SELECT linked_transfer_id FROM person_operations WHERE id=?", (op_id,))
        row = c.fetchone()
        if row and row["linked_transfer_id"]:
            transfer_id = row["linked_transfer_id"]
            c.execute("DELETE FROM transfer_payments WHERE person_operation_id=?", (op_id,))
            c.execute("SELECT linked_operation_id FROM transfers WHERE id=?", (transfer_id,))
            t = c.fetchone()
            if t and t["linked_operation_id"] == op_id:
                self.conn.execute("UPDATE transfers SET linked_operation_id=NULL WHERE id=?", (transfer_id,))
            self.conn.commit()
            self.conn.execute("DELETE FROM person_operations WHERE id=?", (op_id,))
            self.conn.commit()
            self._sync_transfer_operation(transfer_id)
            self.recalc_transfer_commission(transfer_id)
        else:
            self.conn.execute("DELETE FROM person_operations WHERE id=?", (op_id,))
            self.conn.commit()

    def get_person_operations_balance(self, person_id):
        """يحسب الرصيد النهائي (لنا/علينا) لشخص من سجل عملياته فقط: المجموع
        الجبري لكل عملياته لكل عملة (دفع = +، قبض = -)"""
        c = self.conn.cursor()
        c.execute("""SELECT type, currency, SUM(amount) as total FROM person_operations
                     WHERE person_id=? GROUP BY type, currency""", (person_id,))
        net = {}
        for r in c.fetchall():
            sign = 1 if r["type"] == "سحب" else -1
            net[r["currency"]] = net.get(r["currency"], 0) + sign * r["total"]

        to_us = {cur: amt for cur, amt in net.items() if amt > 0}
        on_us = {cur: -amt for cur, amt in net.items() if amt < 0}
        return {
            "to_us": order_currency_map(to_us),
            "on_us": order_currency_map(on_us),
            "net": order_currency_map(net),
        }

    def get_person_open_commission(self, person_id):
        """عمولة الحوالات بالأجل غير المسدَّدة لشخص، لكل عملة.

        هذه بالضبط الفجوة بين رقمين يراهما المستخدم في الشاشة نفسها:

        * **الرصيد النقدي** في جدول العمليات = مجموع ما دخل وخرج نقداً فعلاً.
          العمولة لا سطر لها هناك لأنها لم تُقبض نقداً بعد.
        * **المستحق الفعلي** في البطاقات = `get_person_combined_balance`، وهو
          يضيف العمولة لأنه يجيب: لو صُفّي الحساب الآن، كم يدفع؟

        والفرق بينهما يساوي هذه الدالة تماماً: مساهمة كل حوالة في الرصيد هي
        (المتبقي + العمولة)، وأسطرها في السجل تعطي المتبقي وحده، فيبقى
        الفارق = العمولة. الحوالات المسدَّدة مساهمتها صفر فلا تدخل.

        العمولة الحيّة تُقدَّر بسعر اليوم: السعر يقفز من العادي إلى المتأخر
        مرة واحدة عند تجاوز مهلة السماح ثم يثبت - فالرقم ليس متقلّباً يومياً،
        لكنه «حتى تاريخه» ويجب أن يُعرض مقروناً بالتاريخ."""
        result = {}
        c = self.conn.cursor()
        for t in c.execute("""SELECT * FROM transfers
                              WHERE person_id=? AND is_credit=1 AND settled_date IS NULL""",
                           (person_id,)):
            remaining = self.get_transfer_remaining(t["id"])
            commission = self.get_transfer_paid_commission(t["id"])
            if remaining > 0.0001:
                commission += self.calc_transfer_installment_commission(t["id"], remaining)
            if abs(commission) > 0.0001:
                code = t["currency"]
                result[code] = result.get(code, 0) + commission
        return order_currency_map(result)

    def get_person_combined_balance(self, person_id):
        """الرصيد الفعلي الكامل لشخص: صافي كل عملياته *غير* المرتبطة بأي حوالة
        بالأجل (عمليات القبض/السحب العادية) + مساهمة كل حوالة بالأجل له
        محسوبة *مباشرة* من جدول الحوالات ودفعاتها (وليس من مجموع سجل
        العمليات): المتبقي الفعلي + تقدير حي للعمولة عليه بسعر اليوم، أو صفر
        إن كانت مُسددة بالكامل. هذا يجعل العمولة "مربوطة" بصافي حسابه فوراً
        من أول لحظة (حتى قبل أي دفعة فعلية)، ويبقى الرقم صحيحاً ونظيفاً دائماً
        بصرف النظر عن عدد أسطر الدفعات المسجَّلة فعلياً في سجل عملياته.
        هذا رصيد *عرض* فقط، لا يُنشئ أو يُعدِّل أي سطر في سجل العمليات"""
        c = self.conn.cursor()
        c.execute("""SELECT type, currency, SUM(amount) as total FROM person_operations
                     WHERE person_id=? AND linked_transfer_id IS NULL
                     GROUP BY type, currency""", (person_id,))
        net = {}
        for r in c.fetchall():
            sign = 1 if r["type"] == "سحب" else -1
            net[r["currency"]] = net.get(r["currency"], 0) + sign * r["total"]

        c.execute("SELECT * FROM transfers WHERE person_id=? AND is_credit=1", (person_id,))
        for t in c.fetchall():
            if t["settled_date"]:
                continue  # مُسددة بالكامل: لا مساهمة متبقية (صُفِّيت تماماً)
            remaining = self.get_transfer_remaining(t["id"])
            paid_commission = self.get_transfer_paid_commission(t["id"])
            live_commission = self.calc_transfer_installment_commission(t["id"], remaining) if remaining > 0.0001 else 0
            # المتبقي غير المسدَّد + العمولة المُقفلة فعلياً على الدفعات السابقة
            # (كانت مفقودة سابقاً!) + تقدير حي للعمولة على الجزء المتبقي فقط
            contribution = remaining + paid_commission + live_commission
            if contribution <= 0.0001:
                continue
            sign = 1 if t["type"] == "صادرة" else -1
            net[t["currency"]] = net.get(t["currency"], 0) + sign * contribution

        to_us = {cur: amt for cur, amt in net.items() if amt > 0.0001}
        on_us = {cur: -amt for cur, amt in net.items() if amt < -0.0001}
        return {
            "to_us": order_currency_map(to_us),
            "on_us": order_currency_map(on_us),
            "net": order_currency_map(net),
        }

    def get_persons_amounts_due_to_us(self, date_from=None, date_to=None, only_clean=False):
        """يرجع قائمة كل الأشخاص الذين لديهم مبلغ مستحق لنا (>0) بأي عملة،
        محسوباً من صافي عملياتهم ضمن الفترة المحددة (أو كل الفترة إن لم تُحدَّد).
        تُستخدم كتقرير/تذكير بديل عن ميزة "الديون المتأخرة" القديمة، مع دعم
        التصفية حسب التاريخ والطباعة"""
        conditions, params = [], []
        if date_from:
            conditions.append("date >= ?")
            params.append(date_from)
        if date_to:
            conditions.append("date <= ?")
            params.append(date_to)
        where = ("WHERE " + " AND ".join(conditions)) if conditions else ""

        c = self.conn.cursor()
        c.execute(f"""SELECT person_id, type, currency, SUM(amount) as total FROM person_operations
                      {where} GROUP BY person_id, type, currency""", params)
        raw = {}
        for r in c.fetchall():
            pid = r["person_id"]
            raw.setdefault(pid, {})
            sign = 1 if r["type"] == "سحب" else -1
            raw[pid][r["currency"]] = raw[pid].get(r["currency"], 0) + sign * r["total"]

        c.execute("SELECT id, name, phone FROM persons")
        persons_map = {p["id"]: p for p in c.fetchall()}

        result = []
        for pid, net in raw.items():
            to_us = order_currency_map({cur: amt for cur, amt in net.items() if amt > 0.0001})
            on_us = order_currency_map({cur: -amt for cur, amt in net.items() if amt < -0.0001})
            # `only_clean`: من له علينا مبلغ بأي عملة يُستبعد كلياً، ولو كان
            # مستحقاً لنا بعملة أخرى. الفرق جوهري في تقرير تحصيل: من عليه
            # 100 دولار ولنا عليه 500 ألف دينار ليس مديناً صافياً - مطالبته
            # تفتح حساباً لا تغلقه. العملتان لا تُصفَّى إحداهما بالأخرى هنا
            # (ولا في أي مكان بالبرنامج)، فالاستبعاد لا التصفية هو الصحيح
            if only_clean and on_us:
                continue
            if to_us and pid in persons_map:
                p = persons_map[pid]
                result.append({"person_id": pid, "person_name": p["name"],
                                "person_phone": p["phone"] or "", "to_us": to_us,
                                "on_us": on_us})
        result.sort(key=lambda r: r["person_name"] or "")
        return result

    # =================================================================
    # نظام بيع وشراء السيارات - مستقل بالكامل عن نظام الأشخاص العام
    # =================================================================
    def add_car_person(self, name, phone="", notes=""):
        c = self.conn.cursor()
        c.execute("INSERT INTO car_persons (name, phone, notes, created_at) VALUES (?,?,?,?)",
                   (name, phone, notes, now_str()))
        self.conn.commit()
        return c.lastrowid

    def update_car_person(self, person_id, name, phone="", notes=""):
        self.conn.execute("UPDATE car_persons SET name=?, phone=?, notes=? WHERE id=?",
                            (name, phone, notes, person_id))
        self.conn.commit()

    def delete_car_person(self, person_id):
        self.conn.execute("DELETE FROM car_persons WHERE id=?", (person_id,))
        self.conn.commit()

    def get_car_persons(self, search=""):
        c = self.conn.cursor()
        c.execute("SELECT * FROM car_persons ORDER BY name")
        rows = c.fetchall()
        tokens = search_tokens(search)
        if not tokens:
            return rows
        return [r for r in rows if tokens_match(tokens, (r["name"], r["phone"]))]

    def get_car_person(self, person_id):
        c = self.conn.cursor()
        c.execute("SELECT * FROM car_persons WHERE id=?", (person_id,))
        return c.fetchone()

    def add_car_operation(self, car_person_id, op_type, currency, amount, car_info="",
                            description="", date=None, car_id=None, category=""):
        date = date or now_str()
        c = self.conn.cursor()
        c.execute("""INSERT INTO car_operations (car_person_id, type, currency, amount, car_info,
                     description, date, car_id, category) VALUES (?,?,?,?,?,?,?,?,?)""",
                   (car_person_id, op_type, currency, amount, car_info, description, date,
                    car_id, category))
        self.conn.commit()
        return c.lastrowid

    def update_car_operation(self, op_id, op_type, currency, amount, car_info="",
                               description="", date=None, car_id=None, category=""):
        self.conn.execute("""UPDATE car_operations SET type=?, currency=?, amount=?, car_info=?,
                              description=?, date=?, car_id=?, category=? WHERE id=?""",
                            (op_type, currency, amount, car_info, description, date or now_str(),
                             car_id, category, op_id))
        self.conn.commit()

    def delete_car_operation(self, op_id):
        self.conn.execute("DELETE FROM car_operations WHERE id=?", (op_id,))
        self.conn.commit()

    def get_car_operations(self, car_person_id):
        """عمليات الشخص **غير** المرتبطة بسيارة.

        المرتبطة بسيارة تُعرض في كشف تلك السيارة ويحسبها `get_car_financials`،
        فلو ظهرت هنا أيضاً لحُسبت مرتين في رصيد الشخص المجمّع."""
        c = self.conn.cursor()
        c.execute("""SELECT * FROM car_operations WHERE car_person_id=? AND car_id IS NULL
                     ORDER BY date ASC, id ASC""", (car_person_id,))
        return c.fetchall()

    def get_car_operation(self, op_id):
        c = self.conn.cursor()
        c.execute("SELECT * FROM car_operations WHERE id=?", (op_id,))
        return c.fetchone()

    def get_car_person_balance(self, car_person_id):
        """صافي الرصيد الجاري لشخص السيارات: سحب (دفعنا له) يزيد ما يدين لنا،
        إيداع (دفع لنا) يُنقصه - بنفس منطق سحب/قبض في النظام العام تماماً"""
        c = self.conn.cursor()
        # `car_id IS NULL` هنا وفي الدالة التالية: العمليات المرتبطة بسيارة
        # يحسبها رصيد السيارة نفسه - انظر شرح `get_car_operations`
        c.execute("""SELECT type, currency, SUM(amount) as total FROM car_operations
                     WHERE car_person_id=? AND car_id IS NULL GROUP BY type, currency""",
                  (car_person_id,))
        net = {}
        for r in c.fetchall():
            sign = 1 if r["type"] == "سحب" else -1
            net[r["currency"]] = net.get(r["currency"], 0) + sign * r["total"]
        to_us = {cur: amt for cur, amt in net.items() if amt > 0}
        on_us = {cur: -amt for cur, amt in net.items() if amt < 0}
        return {"to_us": order_currency_map(to_us), "on_us": order_currency_map(on_us),
                "net": order_currency_map(net)}

    def get_all_car_persons_balances(self):
        """نفس فكرة get_all_persons_operations_balances لكن لأشخاص السيارات"""
        c = self.conn.cursor()
        c.execute("""SELECT car_person_id, type, currency, SUM(amount) as total FROM car_operations
                     WHERE car_id IS NULL GROUP BY car_person_id, type, currency""")
        raw = {}
        for r in c.fetchall():
            pid = r["car_person_id"]
            raw.setdefault(pid, {})
            sign = 1 if r["type"] == "سحب" else -1
            raw[pid][r["currency"]] = raw[pid].get(r["currency"], 0) + sign * r["total"]
        result = {}
        for pid, net in raw.items():
            to_us = {cur: amt for cur, amt in net.items() if amt > 0}
            on_us = {cur: -amt for cur, amt in net.items() if amt < 0}
            result[pid] = {"to_us": order_currency_map(to_us), "on_us": order_currency_map(on_us)}
        return result

    # -------- سجل السيارات لكل شخص (سيارة كسجل مستقل بحالتها) --------

    def add_car(self, car_person_id, car_info, currency="USD", total_purchase_price=None,
                purchase_date=None, status="قيد الشراء", notes=""):
        c = self.conn.cursor()
        c.execute("""INSERT INTO cars (car_person_id, car_info, status, currency, total_purchase_price,
                     purchase_date, notes, created_at) VALUES (?,?,?,?,?,?,?,?)""",
                   (car_person_id, car_info, status, currency, total_purchase_price,
                    purchase_date or now_str(), notes, now_str()))
        self.conn.commit()
        return c.lastrowid

    def update_car(self, car_id, car_info, status, currency, total_purchase_price=None,
                    sale_price=None, profit_share_percent=None, profit_share_amount=None,
                    purchase_date=None, sale_date=None, notes=""):
        self.conn.execute("""UPDATE cars SET car_info=?, status=?, currency=?, total_purchase_price=?,
                              sale_price=?, profit_share_percent=?, profit_share_amount=?,
                              purchase_date=?, sale_date=?, notes=? WHERE id=?""",
                           (car_info, status, currency, total_purchase_price, sale_price,
                            profit_share_percent, profit_share_amount, purchase_date, sale_date,
                            notes, car_id))
        self.conn.commit()

    def delete_car(self, car_id):
        self.conn.execute("DELETE FROM cars WHERE id=?", (car_id,))
        self.conn.commit()

    def get_cars(self, car_person_id):
        c = self.conn.cursor()
        c.execute("SELECT * FROM cars WHERE car_person_id=? ORDER BY id ASC", (car_person_id,))
        return c.fetchall()

    def get_car(self, car_id):
        c = self.conn.cursor()
        c.execute("SELECT * FROM cars WHERE id=?", (car_id,))
        return c.fetchone()

    def add_car_transaction(self, car_id, tx_type, amount, currency, date=None, note=""):
        date = date or now_str()
        c = self.conn.cursor()
        c.execute("""INSERT INTO car_transactions (car_id, type, amount, currency, date, note)
                     VALUES (?,?,?,?,?,?)""", (car_id, tx_type, amount, currency, date, note))
        self.conn.commit()
        return c.lastrowid

    def update_car_transaction(self, tx_id, tx_type, amount, currency, date=None, note=""):
        self.conn.execute("""UPDATE car_transactions SET type=?, amount=?, currency=?, date=?, note=?
                              WHERE id=?""", (tx_type, amount, currency, date or now_str(), note, tx_id))
        self.conn.commit()

    def delete_car_transaction(self, tx_id):
        self.conn.execute("DELETE FROM car_transactions WHERE id=?", (tx_id,))
        self.conn.commit()

    def get_car_transactions(self, car_id):
        c = self.conn.cursor()
        c.execute("""SELECT * FROM car_transactions WHERE car_id=?
                     ORDER BY date ASC, id ASC""", (car_id,))
        return c.fetchall()

    def get_car_transaction(self, tx_id):
        c = self.conn.cursor()
        c.execute("SELECT * FROM car_transactions WHERE id=?", (tx_id,))
        return c.fetchone()

    # ترجمة مفردات الدفتر القديم (car_transactions) إلى مفردات الواجهة
    # الموحَّدة. الحركات القديمة لا تُعاد كتابتها في قاعدة البيانات إطلاقاً -
    # سجلّاتك المالية تبقى كما هي بأنواعها ومبالغها وتواريخها، والترجمة للعرض
    # والحساب فقط، فلا خطر من تحويل خاطئ لبيانات مضى تسجيلها
    LEGACY_CAR_TX = {
        "تمويل_شراء":  ("سحب", "شراء"),
        "تمويل_إصلاح": ("سحب", "إصلاح"),
        "إرجاع":       ("إيداع", "إرجاع"),
    }

    def get_car_ledger(self, car_id):
        """كل عمليات سيارة واحدة من مصدريها، مدمجة ومرتَّبة زمنياً.

        المصدران: `car_transactions` (الدفتر القديم المرتبط بالسيارة) و
        `car_operations` التي ضُبط لها `car_id` (الدفتر الجديد). المستخدم يرى
        كشفاً واحداً لا اثنين، لكن كل سطر يحمل `source` كي تعرف الواجهة أي
        جدول تعدّل أو تحذف منه.

        كل سطر: {source, id, date, type (سحب/إيداع), category, currency,
        amount, note}."""
        rows = []
        c = self.conn.cursor()

        for r in c.execute("SELECT * FROM car_transactions WHERE car_id=?", (car_id,)):
            op_type, category = self.LEGACY_CAR_TX.get(r["type"], ("سحب", r["type"]))
            rows.append({"source": "tx", "id": r["id"], "date": r["date"], "type": op_type,
                         "category": category, "currency": r["currency"],
                         "amount": r["amount"] or 0, "note": r["note"] or ""})

        for r in c.execute("SELECT * FROM car_operations WHERE car_id=?", (car_id,)):
            note = " — ".join(x for x in (r["description"], r["car_info"]) if x)
            rows.append({"source": "op", "id": r["id"], "date": r["date"], "type": r["type"],
                         "category": r["category"] or "", "currency": r["currency"],
                         "amount": r["amount"] or 0, "note": note})

        rows.sort(key=lambda x: (x["date"] or "", x["id"]))
        return rows

    def get_cars_overview(self, search="", status=None):
        """كل السيارات مع اسم مالكها ورصيدها - لعرضها في شاشة واحدة.

        السيارة هي وحدة العمل في هذا القسم لا الشخص، فالشاشة الرئيسية تسردها
        هي لا أصحابها: الشخص الواحد قد يملك ست سيارات، وكان رصيده المجمّع
        يخفي أي سيارة منها هي سبب الرقم."""
        query = """SELECT c.*, p.name AS owner_name, p.phone AS owner_phone
                   FROM cars c LEFT JOIN car_persons p ON p.id = c.car_person_id"""
        params = []
        if status:
            query += " WHERE c.status = ?"
            params.append(status)
        query += " ORDER BY c.id DESC"

        # البحث بالمقاطع خارج SQL (انظر get_persons)، ويسبق حساب الأرصدة:
        # `get_car_financials` يقرأ كشف كل سيارة، فحسابه لسيارات مستبعدة هدر
        tokens = search_tokens(search)
        result = []
        for car in self.conn.execute(query, params):
            if not tokens_match(tokens, (car["car_info"], car["owner_name"])):
                continue
            row = dict(car)
            row["financials"] = self.get_car_financials(car["id"])
            result.append(row)
        return result

    def get_car_financials(self, car_id):
        """يحسب لسيارة واحدة: إجمالي ما موّلناه (شراء + إصلاح)، إجمالي ما أُعيد
        إلينا، صافي الربح وحصتنا منه إن بيعت، والمبلغ المتبقي لنا/عليه"""
        car = self.get_car(car_id)
        cur = car["currency"]
        funded, returned = {}, {}
        repair_in_car_currency = 0.0

        # يُقرأ من الكشف الموحَّد لا من `car_transactions` وحده: بعد ربط
        # العمليات بالسيارة صار للسيارة مصدران، وقراءة أحدهما تُسقط نصف
        # حركتها من الرصيد بلا أي إشارة
        for row in self.get_car_ledger(car_id):
            if row["type"] == "سحب":
                funded[row["currency"]] = funded.get(row["currency"], 0) + row["amount"]
                if row["category"] == "إصلاح" and row["currency"] == cur:
                    repair_in_car_currency += row["amount"]
            else:
                returned[row["currency"]] = returned.get(row["currency"], 0) + row["amount"]

        net_profit = None
        our_profit_share = 0.0
        if car["sale_price"] is not None and car["total_purchase_price"] is not None:
            net_profit = car["sale_price"] - car["total_purchase_price"] - repair_in_car_currency
            if car["profit_share_percent"]:
                our_profit_share = net_profit * (car["profit_share_percent"] / 100.0)
            elif car["profit_share_amount"]:
                our_profit_share = car["profit_share_amount"]

        expected = dict(funded)
        if our_profit_share:
            expected[cur] = expected.get(cur, 0) + our_profit_share

        all_currencies = set(expected) | set(returned)
        net = {}
        for c2 in all_currencies:
            net[c2] = expected.get(c2, 0) - returned.get(c2, 0)
        to_us = {c2: amt for c2, amt in net.items() if amt > 0.0001}
        on_us = {c2: -amt for c2, amt in net.items() if amt < -0.0001}

        return {
            "funded_total": order_currency_map(funded),
            "returned_total": order_currency_map(returned),
            "repair_total_car_currency": repair_in_car_currency,
            "net_profit": net_profit,
            "our_profit_share": our_profit_share,
            "expected_return": order_currency_map(expected),
            "balance": {"to_us": order_currency_map(to_us), "on_us": order_currency_map(on_us),
                        "net": order_currency_map(net)},
        }

    def get_car_person_combined_balance(self, car_person_id):
        """يجمع رصيد دفتر السحب/الإيداع العام (القديم) مع أرصدة كل سيارات
        الشخص (الجديدة)، ليعطي صورة واحدة كاملة لما له/عليه"""
        net = dict(self.get_car_person_balance(car_person_id)["net"])
        for car in self.get_cars(car_person_id):
            car_net = self.get_car_financials(car["id"])["balance"]["net"]
            for cur, amt in car_net.items():
                net[cur] = net.get(cur, 0) + amt
        to_us = {cur: amt for cur, amt in net.items() if amt > 0.0001}
        on_us = {cur: -amt for cur, amt in net.items() if amt < -0.0001}
        return {"to_us": order_currency_map(to_us), "on_us": order_currency_map(on_us),
                "net": order_currency_map(net)}

    def get_all_car_persons_combined_balances(self):
        """نفس get_car_person_combined_balance لكل الأشخاص دفعة واحدة، لعرضها
        في قائمة أشخاص السيارات"""
        result = {}
        for p in self.get_car_persons():
            result[p["id"]] = self.get_car_person_combined_balance(p["id"])
        return result

    def totals_all_car_persons(self, date_from=None, date_to=None):
        """إجمالي حساب نظام السيارات بالكامل (كل الأشخاص مجتمعين): الدفتر
        العام القديم (سحب/إيداع) + حركات السيارات الجديدة (تمويل شراء/إصلاح/
        إرجاع) + حصتنا من الربح للسيارات المباعة ضمن الفترة - لاستخدامها في
        التقرير المالي الشامل، الذي كان يتجاهل نظام السيارات بالكامل سابقاً.
        مهم: نحسب صافي كل شخص على حدة أولاً (car_person_id) ثم نجمع لنا/علينا
        كل على حدة عبر كل الأشخاص - لا نُصفّي مستحقات شخص ضد مستحقات شخص آخر"""

        def build_where(alias=""):
            prefix = f"{alias}." if alias else ""
            conditions, params = [], []
            if date_from:
                conditions.append(f"{prefix}date >= ?")
                params.append(date_from)
            if date_to:
                conditions.append(f"{prefix}date <= ?")
                params.append(date_to)
            where = (" WHERE " + " AND ".join(conditions)) if conditions else ""
            return where, params

        c = self.conn.cursor()
        per_person = {}

        where1, params1 = build_where()
        c.execute(f"SELECT car_person_id, type, currency, SUM(amount) as total FROM car_operations{where1} "
                  f"GROUP BY car_person_id, type, currency", params1)
        for r in c.fetchall():
            pid = r["car_person_id"]
            per_person.setdefault(pid, {})
            sign = 1 if r["type"] == "سحب" else -1
            per_person[pid][r["currency"]] = per_person[pid].get(r["currency"], 0) + sign * r["total"]

        where2, params2 = build_where("ct")
        c.execute(f"""SELECT c2.car_person_id as car_person_id, ct.type as type, ct.currency as currency,
                      SUM(ct.amount) as total FROM car_transactions ct
                      JOIN cars c2 ON c2.id = ct.car_id{where2}
                      GROUP BY c2.car_person_id, ct.type, ct.currency""", params2)
        for r in c.fetchall():
            pid = r["car_person_id"]
            per_person.setdefault(pid, {})
            sign = -1 if r["type"] == "إرجاع" else 1
            per_person[pid][r["currency"]] = per_person[pid].get(r["currency"], 0) + sign * r["total"]

        c.execute("SELECT * FROM cars WHERE sale_price IS NOT NULL AND total_purchase_price IS NOT NULL")
        for car in c.fetchall():
            if date_from and (not car["sale_date"] or car["sale_date"] < date_from):
                continue
            if date_to and (not car["sale_date"] or car["sale_date"] > date_to):
                continue
            c2 = self.conn.cursor()
            c2.execute("""SELECT SUM(amount) as total FROM car_transactions
                          WHERE car_id=? AND type='تمويل_إصلاح' AND currency=?""",
                       (car["id"], car["currency"]))
            repair = c2.fetchone()["total"] or 0
            net_profit = car["sale_price"] - car["total_purchase_price"] - repair
            our_share = 0.0
            if car["profit_share_percent"]:
                our_share = net_profit * (car["profit_share_percent"] / 100.0)
            elif car["profit_share_amount"]:
                our_share = car["profit_share_amount"]
            if our_share:
                pid = car["car_person_id"]
                per_person.setdefault(pid, {})
                per_person[pid][car["currency"]] = per_person[pid].get(car["currency"], 0) + our_share

        to_us, on_us = {}, {}
        for net in per_person.values():
            for cur, amt in net.items():
                if amt > 0.0001:
                    to_us[cur] = to_us.get(cur, 0) + amt
                elif amt < -0.0001:
                    on_us[cur] = on_us.get(cur, 0) - amt
        net_total = {cur: to_us.get(cur, 0) - on_us.get(cur, 0) for cur in set(to_us) | set(on_us)}
        return {"to_us": order_currency_map(to_us), "on_us": order_currency_map(on_us),
                "net": order_currency_map(net_total)}

    def get_all_persons_operations_balances(self):
        """نفس فكرة get_person_operations_balance لكن لكل الأشخاص دفعة واحدة
        بكفاءة (استعلام واحد)، لعرضها في قائمة الأشخاص"""
        c = self.conn.cursor()
        c.execute("""SELECT person_id, type, currency, SUM(amount) as total FROM person_operations
                     GROUP BY person_id, type, currency""")
        raw = {}
        for r in c.fetchall():
            pid = r["person_id"]
            raw.setdefault(pid, {})
            sign = 1 if r["type"] == "سحب" else -1
            raw[pid][r["currency"]] = raw[pid].get(r["currency"], 0) + sign * r["total"]

        result = {}
        for pid, net in raw.items():
            to_us = {cur: amt for cur, amt in net.items() if amt > 0}
            on_us = {cur: -amt for cur, amt in net.items() if amt < 0}
            result[pid] = {"to_us": order_currency_map(to_us), "on_us": order_currency_map(on_us)}
        return result

    def get_all_persons_combined_balances(self):
        """نفس فكرة get_person_combined_balance لكن لكل الأشخاص دفعة واحدة
        بكفاءة، لعرضها في قائمة الأشخاص - يضمن تطابق الرقم المعروض هناك مع ما
        يظهر في ملف الشخص نفسه دائماً (شاملاً تقدير عمولة أي حوالة بالأجل
        نشطة له، وليس صافي سجل عملياته فقط)"""
        c = self.conn.cursor()
        c.execute("""SELECT person_id, type, currency, SUM(amount) as total FROM person_operations
                     WHERE linked_transfer_id IS NULL GROUP BY person_id, type, currency""")
        net = {}
        for r in c.fetchall():
            pid = r["person_id"]
            net.setdefault(pid, {})
            sign = 1 if r["type"] == "سحب" else -1
            net[pid][r["currency"]] = net[pid].get(r["currency"], 0) + sign * r["total"]

        c.execute("SELECT * FROM transfers WHERE is_credit=1 AND person_id IS NOT NULL")
        for t in c.fetchall():
            if t["settled_date"]:
                continue
            remaining = self.get_transfer_remaining(t["id"])
            paid_commission = self.get_transfer_paid_commission(t["id"])
            live_commission = self.calc_transfer_installment_commission(t["id"], remaining) if remaining > 0.0001 else 0
            contribution = remaining + paid_commission + live_commission
            if contribution <= 0.0001:
                continue
            sign = 1 if t["type"] == "صادرة" else -1
            pid = t["person_id"]
            net.setdefault(pid, {})
            net[pid][t["currency"]] = net[pid].get(t["currency"], 0) + sign * contribution

        result = {}
        for pid, curmap in net.items():
            to_us = {cur: amt for cur, amt in curmap.items() if amt > 0.0001}
            on_us = {cur: -amt for cur, amt in curmap.items() if amt < -0.0001}
            result[pid] = {"to_us": order_currency_map(to_us), "on_us": order_currency_map(on_us)}
        return result

    def totals_all_persons_combined(self):
        """إجمالي الرصيد الفعلي الكامل (لنا/علينا) لكل الأشخاص مجتمعين، بنفس
        منطق get_all_persons_combined_balances (يشمل مساهمة الحوالات بالأجل
        المفتوحة التي لم يُسجَّل لها أي عملية قبض/سحب بعد) - كان التقرير المالي
        الشامل يستخدم بدلاً منه totals_person_operations التي تتجاهل هذه
        الحوالات المفتوحة تماماً، فتظهر مبالغ "لنا" ناقصة لبعض الأشخاص.
        مهم: نجمع "لنا" و"علينا" كل على حدة عبر كل الأشخاص - لا نُصفّي (net)
        مستحقات شخص ضد مستحقات شخص آخر، فذلك يُخفي المبلغين معاً خطأً إذا
        تصادف تساويهما (أو تقاربهما) بنفس العملة"""
        to_us, on_us = {}, {}
        for b in self.get_all_persons_combined_balances().values():
            for cur, amt in b["to_us"].items():
                to_us[cur] = to_us.get(cur, 0) + amt
            for cur, amt in b["on_us"].items():
                on_us[cur] = on_us.get(cur, 0) + amt
        net = {cur: to_us.get(cur, 0) - on_us.get(cur, 0) for cur in set(to_us) | set(on_us)}
        return {"to_us": order_currency_map(to_us), "on_us": order_currency_map(on_us),
                "net": order_currency_map(net)}

    def receive_from_person(self, person_id, currency, amount, description="", date=None):
        """قبض مبلغ من شخص: عملية مستقلة واحدة تُخفِّض رصيد "لنا" عليه (أو
        تزيد رصيد "علينا" له إن لم يكن عليه شيء) - بدون أي توزيع على سجلات أخرى"""
        return self.add_person_operation(person_id, "قبض", currency, amount, description, date)

    def disburse_to_person(self, person_id, currency, amount, description="", date=None):
        """دفع مبلغ لشخص: عملية مستقلة واحدة تزيد رصيد "لنا" عليه (أو تُخفِّض
        رصيد "علينا" له) - بدون أي توزيع على سجلات أخرى"""
        return self.add_person_operation(person_id, "سحب", currency, amount, description, date)

    def migrate_debts_amanat_to_operations(self):
        """ترحيل لمرة واحدة فقط: يحوّل الرصيد الصافي الحالي (ديون + أمانات
        مجتمعة) لكل شخص إلى عملية "قبض/دفع" واحدة تمثّل رصيداً افتتاحياً في
        السجل الجديد، دون المساس بالبيانات القديمة نفسها (تبقى محفوظة كما هي).

        معالجة خاصة للحوالات بالأجل التي كانت مرتبطة بدين عبر الآلية القديمة
        (linked_debt_id): تُستثنى تلك الديون من الجمع العام، ويُرحَّل **رصيدها
        المتبقي الفعلي فقط** (بعد خصم أي دفعات سابقة سُجِّلت عليها فعلاً عبر
        debt_payments قبل هذا التحديث)، ثم "تُجمَّد" الحوالة (is_credit=0) لمنع
        أي إعادة حساب تلقائي لاحق قد يُنشئ عملية مكررة بكامل المبلغ متجاهلاً ما
        سبق تحصيله - وهذا بالضبط ما كان يسبب ظهور مبالغ مضاعفة دون خصم الدفعات"""
        if self.get_setting("migrated_to_operations_v1") == "1":
            return 0
        c = self.conn.cursor()

        # أولاً: الحوالات بالأجل المرتبطة بدين قديم (عبر linked_debt_id) - نرحّل
        # رصيدها المتبقي الفعلي فقط، ونستثني ديونها من الجمع العام أدناه
        excluded_debt_ids = set()
        c.execute("SELECT * FROM transfers WHERE linked_debt_id IS NOT NULL")
        for t in c.fetchall():
            excluded_debt_ids.add(t["linked_debt_id"])
            c.execute("SELECT amount, paid_amount, direction, currency FROM debts WHERE id=?",
                      (t["linked_debt_id"],))
            old_debt = c.fetchone()
            if old_debt and t["person_id"]:
                remaining = old_debt["amount"] - old_debt["paid_amount"]
                if remaining > 0.0001:
                    op_type = "سحب" if old_debt["direction"] == "لنا" else "قبض"
                    self.add_person_operation(
                        t["person_id"], op_type, old_debt["currency"], remaining,
                        f"رصيد متبقٍ من حوالة بالأجل #{t['id']} (مرحّل من النظام السابق، "
                        f"بعد خصم الدفعات السابقة)", now_str())
            # نُجمّد الحوالة لمنع أي إعادة حساب تلقائي لاحق يُنشئ عملية مكررة بكامل
            # المبلغ (كان هذا سبب ظهور المبلغ مضاعفاً دون خصم الدفعات السابقة)
            self.conn.execute(
                "UPDATE transfers SET is_credit=0, linked_debt_id=NULL WHERE id=?", (t["id"],))
        self.conn.commit()

        # ثانياً: باقي الديون والأمانات العادية (نستثني الديون المرتبطة بحوالات أعلاه)
        c.execute("SELECT id FROM persons")
        person_ids = [r["id"] for r in c.fetchall()]
        count = 0
        for pid in person_ids:
            to_us, on_us = {}, {}
            for d in self.get_debts(pid):
                if d["id"] in excluded_debt_ids:
                    continue
                remaining = d["amount"] - d["paid_amount"]
                target = to_us if d["direction"] == "لنا" else on_us
                target[d["currency"]] = target.get(d["currency"], 0) + remaining

            for a in self.get_amanat(pid):
                if a["status"] == "مسحوبة بالكامل":
                    continue
                rem1 = a["amount"] - a["returned_amount"]
                if rem1 > 0:
                    on_us[a["currency"]] = on_us.get(a["currency"], 0) + rem1
                if a["currency2"]:
                    rem2 = (a["amount2"] or 0) - (a["returned_amount2"] or 0)
                    if rem2 > 0:
                        on_us[a["currency2"]] = on_us.get(a["currency2"], 0) + rem2

            for cur in set(to_us) | set(on_us):
                net = to_us.get(cur, 0) - on_us.get(cur, 0)
                if abs(net) < 0.0001:
                    continue
                if net > 0:
                    self.add_person_operation(pid, "سحب", cur, net,
                                               "رصيد افتتاحي مرحّل تلقائياً من النظام السابق (ديون وأمانات)")
                else:
                    self.add_person_operation(pid, "قبض", cur, abs(net),
                                               "رصيد افتتاحي مرحّل تلقائياً من النظام السابق (ديون وأمانات)")
                count += 1
        self.set_setting("migrated_to_operations_v1", "1")
        self.conn.commit()
        return count

    def migrate_fix_pending_transfer_amounts_v2(self):
        """ترحيل لمرة واحدة: يُصحِّح مبلغ العملية "المعلَّقة" لأي حوالة بالأجل
        غير مسددة أُنشئت بنسخة أقدم من البرنامج كانت تُضيف العمولة المقدَّرة
        لمبلغ الحوالة الأصلي في نفس السطر المعلَّق (فيظهر مثلاً 20,200,000
        بدل 20,000,000 لحوالة عمولتها المقدَّرة 200,000) - بعد التحديث الأخير
        أصبح هذا السطر يجب أن يبقى ثابتاً بمبلغ الحوالة الأصلي فقط دائماً،
        والعمولة تُحسب وتُضاف بشكل منفصل تماماً عند كل دفعة فعلية. يُصحِّح
        فقط الحوالات التي لم تُسجَّل عليها أي دفعة جزئية بعد عبر النظام
        الجديد (transfer_payments فارغ لها) تفادياً لأي تعارض مع دفعات
        حقيقية مسجَّلة بالفعل"""
        if self.get_setting("migrated_pending_transfer_amounts_v2") == "1":
            return 0
        c = self.conn.cursor()
        c.execute("""SELECT id FROM transfers WHERE is_credit=1 AND settled_date IS NULL
                     AND linked_operation_id IS NOT NULL""")
        candidates = c.fetchall()
        fixed = 0
        for t in candidates:
            c2 = self.conn.cursor()
            c2.execute("SELECT COUNT(*) as n FROM transfer_payments WHERE transfer_id=?", (t["id"],))
            if c2.fetchone()["n"] > 0:
                continue
            self._sync_transfer_operation(t["id"])
            fixed += 1
        self.set_setting("migrated_pending_transfer_amounts_v2", "1")
        return fixed

    def get_all_persons_balances(self):
        """يحسب الرصيد الكلي المدمج (ديون + أمانات) لكل شخص دفعة واحدة بكفاءة
        (استعلامان فقط بغض النظر عن عدد الأشخاص)، لعرضه في قائمة الأشخاص.
        يرجع {person_id: {"to_us": {عملة: مبلغ}, "on_us": {عملة: مبلغ}}}"""
        c = self.conn.cursor()
        result = {}

        c.execute("""SELECT person_id, direction, currency, SUM(amount - paid_amount) as total
                     FROM debts WHERE (amount - paid_amount) > 0
                     GROUP BY person_id, direction, currency""")
        for r in c.fetchall():
            pid = r["person_id"]
            result.setdefault(pid, {"to_us": {}, "on_us": {}})
            key = "to_us" if r["direction"] == "لنا" else "on_us"
            result[pid][key][r["currency"]] = result[pid][key].get(r["currency"], 0) + r["total"]

        c.execute("""SELECT person_id, currency, amount, returned_amount,
                     currency2, amount2, returned_amount2, status FROM amanat""")
        for a in c.fetchall():
            if a["status"] == "مسحوبة بالكامل":
                continue
            pid = a["person_id"]
            result.setdefault(pid, {"to_us": {}, "on_us": {}})
            rem1 = a["amount"] - a["returned_amount"]
            if rem1 > 0:
                result[pid]["on_us"][a["currency"]] = result[pid]["on_us"].get(a["currency"], 0) + rem1
            if a["currency2"]:
                rem2 = (a["amount2"] or 0) - (a["returned_amount2"] or 0)
                if rem2 > 0:
                    result[pid]["on_us"][a["currency2"]] = result[pid]["on_us"].get(a["currency2"], 0) + rem2

        for pid in result:
            result[pid]["to_us"] = order_currency_map(result[pid]["to_us"])
            result[pid]["on_us"] = order_currency_map(result[pid]["on_us"])

        return result

    def withdraw_amanah_combined(self, person_id, currency, total_amount, description="", date=None):
        """سحب مبلغ إجمالي واحد بعملة معينة، يُوزَّع تلقائياً على كل أمانات
        الشخص النشطة بنفس العملة (الأقدم أولاً) بدل سحب كل واحدة يدوياً على حدة.
        يرجع (allocations, remaining_unfulfilled): allocations قائمة
        [{"amanah_id":.., "amount":..}] توضح من أين أُخذ كل جزء، وremaining
        هو الجزء الذي تعذّر توفيره إن كان الرصيد الإجمالي المتاح أقل من المطلوب"""
        date = date or now_str()
        candidates = self.get_active_amanat_for_currency(person_id, currency)
        remaining = total_amount
        allocations = []
        for item in candidates:
            if remaining <= 0:
                break
            take = min(item["available"], remaining)
            if take <= 0:
                continue
            self.return_amanah(item["amanah_id"], currency, take, description, date)
            allocations.append({"amanah_id": item["amanah_id"], "amount": take})
            remaining -= take
        return allocations, remaining

    def get_amanah_returns(self, amanah_id):
        """يرجع سجل كل عمليات الاسترجاع الفردية لأمانة معينة، كل عملية بوصفها وعملتها الخاصة"""
        c = self.conn.cursor()
        c.execute("SELECT * FROM amanat_returns WHERE amanah_id=? ORDER BY date DESC, id DESC", (amanah_id,))
        return c.fetchall()

    def get_person_amanah_returns(self, person_id):
        """يرجع كل عمليات استرجاع كل أمانات شخص معين، بتفاصيلها الكاملة (مفيد لملف الشخص الشامل)"""
        c = self.conn.cursor()
        c.execute("""
            SELECT ar.*, a.description as amanah_description, a.date as amanah_date
            FROM amanat_returns ar
            JOIN amanat a ON a.id = ar.amanah_id
            WHERE a.person_id = ?
            ORDER BY ar.date DESC, ar.id DESC
        """, (person_id,))
        return c.fetchall()

    def delete_amanah_return(self, return_id):
        """حذف عملية استرجاع معينة وإعادة حساب المبلغ المسترجع والحالة تلقائياً لتلك الشريحة"""
        c = self.conn.cursor()
        c.execute("SELECT amanah_id, currency FROM amanat_returns WHERE id=?", (return_id,))
        row = c.fetchone()
        if not row:
            return
        amanah_id, currency = row["amanah_id"], row["currency"]
        c.execute("DELETE FROM amanat_returns WHERE id=?", (return_id,))

        c.execute("SELECT * FROM amanat WHERE id=?", (amanah_id,))
        a = c.fetchone()
        c.execute("SELECT SUM(amount) as total FROM amanat_returns WHERE amanah_id=? AND currency=?",
                  (amanah_id, currency))
        total_for_currency = c.fetchone()["total"] or 0

        if currency == a["currency"]:
            c.execute("UPDATE amanat SET returned_amount=? WHERE id=?", (total_for_currency, amanah_id))
        elif a["currency2"] and currency == a["currency2"]:
            c.execute("UPDATE amanat SET returned_amount2=? WHERE id=?", (total_for_currency, amanah_id))

        c.execute("SELECT * FROM amanat WHERE id=?", (amanah_id,))
        a2 = c.fetchone()
        total_original = a2["amount"] + (a2["amount2"] or 0)
        total_returned = (a2["returned_amount"] or 0) + (a2["returned_amount2"] or 0)
        if total_original > 0 and total_returned >= total_original:
            status = "مسحوبة بالكامل"
        elif total_returned > 0:
            status = "مسحوبة جزئياً"
        else:
            status = "نشطة"
        c.execute("UPDATE amanat SET status=? WHERE id=?", (status, amanah_id))
        self.conn.commit()

    def get_amanah(self, amanah_id):
        c = self.conn.cursor()
        c.execute("""SELECT a.*, p.name as person_name, p.phone as person_phone FROM amanat a
                     JOIN persons p ON p.id = a.person_id WHERE a.id=?""", (amanah_id,))
        return c.fetchone()

    def delete_amanah(self, amanah_id):
        self.conn.execute("DELETE FROM amanat WHERE id=?", (amanah_id,))
        self.conn.commit()

    def update_amanah_person(self, amanah_id, new_person_id):
        """تغيير الشخص المرتبط بأمانة موجودة دون حذفها وإعادة إدخالها"""
        self.conn.execute("UPDATE amanat SET person_id=? WHERE id=?", (new_person_id, amanah_id))
        self.conn.commit()

    def get_amanat(self, person_id=None):
        c = self.conn.cursor()
        if person_id:
            c.execute("""SELECT a.*, p.name as person_name FROM amanat a
                         JOIN persons p ON p.id = a.person_id
                         WHERE a.person_id=? ORDER BY a.date DESC""", (person_id,))
        else:
            c.execute("""SELECT a.*, p.name as person_name FROM amanat a
                         JOIN persons p ON p.id = a.person_id
                         ORDER BY a.date DESC""")
        return c.fetchall()

    def totals_amanat(self, date_from=None, date_to=None):
        """إجمالي الأمانات النشطة لكل عملة، مع جمع الشريحتين الأولى والثانية معاً"""
        conditions, params = ["status != 'مسحوبة بالكامل'"], []
        if date_from:
            conditions.append("date >= ?")
            params.append(date_from)
        if date_to:
            conditions.append("date <= ?")
            params.append(date_to)
        where = " AND ".join(conditions)
        c = self.conn.cursor()
        result = {}

        c.execute(f"SELECT currency, SUM(amount - returned_amount) as total FROM amanat WHERE {where} GROUP BY currency", params)
        for r in c.fetchall():
            if r["total"]:
                result[r["currency"]] = result.get(r["currency"], 0) + r["total"]

        c.execute(
            f"SELECT currency2 as currency, SUM(amount2 - returned_amount2) as total FROM amanat "
            f"WHERE currency2 IS NOT NULL AND {where} GROUP BY currency2", params)
        for r in c.fetchall():
            if r["total"]:
                result[r["currency"]] = result.get(r["currency"], 0) + r["total"]

        return [{"currency": k, "total": v} for k, v in result.items()]

    # ---------------------------------------------------------------
    # الحوالات
    # ---------------------------------------------------------------
    def add_transfer(self, person_id, ttype, currency, amount, commission, destination, date, notes,
                      beneficiary="", is_credit=0, commission_rate_normal=None,
                      commission_rate_late=None, grace_days=None):
        c = self.conn.cursor()
        c.execute(
            """INSERT INTO transfers (person_id, type, currency, amount, commission, destination, date, status,
                                       notes, beneficiary, is_credit, commission_rate_normal,
                                       commission_rate_late, grace_days)
               VALUES (?,?,?,?,?,?,?,'مكتملة',?,?,?,?,?,?)""",
            (person_id, ttype, currency, amount, commission, destination, date, notes, beneficiary,
             1 if is_credit else 0, commission_rate_normal, commission_rate_late, grace_days),
        )
        self.conn.commit()
        tid = c.lastrowid
        if is_credit:
            self._sync_transfer_operation(tid)
            self.recalc_transfer_commission(tid)
        return tid

    def update_transfer(self, transfer_id, ttype, currency, amount, commission, destination, date, notes,
                         beneficiary="", is_credit=0, commission_rate_normal=None,
                         commission_rate_late=None, grace_days=None):
        paid_so_far = self.get_transfer_paid_amount(transfer_id)
        if paid_so_far > 0 and amount < paid_so_far:
            raise ValueError(f"لا يمكن أن يكون مبلغ الحوالة أقل من المبلغ المسدَّد عليها فعلياً ({paid_so_far:,.0f})")
        c = self.conn.cursor()
        c.execute("SELECT linked_operation_id, settlement_operation_id FROM transfers WHERE id=?", (transfer_id,))
        old = c.fetchone()
        c.execute(
            """UPDATE transfers SET type=?, currency=?, amount=?, commission=?, destination=?,
               date=?, notes=?, beneficiary=?, is_credit=?, commission_rate_normal=?,
               commission_rate_late=?, grace_days=? WHERE id=?""",
            (ttype, currency, amount, commission, destination, date, notes, beneficiary,
             1 if is_credit else 0, commission_rate_normal, commission_rate_late, grace_days, transfer_id),
        )
        self.conn.commit()
        if is_credit:
            self._sync_transfer_operation(transfer_id)
            self.recalc_transfer_commission(transfer_id)
        elif old and (old["linked_operation_id"] or old["settlement_operation_id"]):
            # أُلغي خيار "بالأجل" لهذه الحوالة: نحذف عمليتي القبض/الدفع المرتبطتين تلقائياً
            if old["linked_operation_id"]:
                c.execute("DELETE FROM person_operations WHERE id=?", (old["linked_operation_id"],))
            if old["settlement_operation_id"]:
                c.execute("DELETE FROM person_operations WHERE id=?", (old["settlement_operation_id"],))
            c.execute("UPDATE transfers SET linked_operation_id=NULL, settlement_operation_id=NULL WHERE id=?",
                      (transfer_id,))
            self.conn.commit()

    def set_transfer_status(self, transfer_id, status):
        self.conn.execute("UPDATE transfers SET status=? WHERE id=?", (status, transfer_id))
        self.conn.commit()

    # ---------------------------------------------------------------
    # الحوالات "بالأجل": عمولة كل دفعة تُحسب حسب تاريخها على مبلغها هي فقط
    # (وليس كامل مبلغ الحوالة الأصلي)، فتسمح بتسديد حوالة على أكثر من دفعة
    # جزئية. عملية القبض/الدفع "المعلَّقة" المرتبطة تلقائياً في سجل عمليات
    # الشخص تعكس دائماً (المبلغ المتبقي + العمولة المقدَّرة عليه) حتى تُسدَّد
    # بالكامل، لحظتها تُحذف هذه العملية المعلَّقة نهائياً (استُبدلت بسجل
    # الدفعات المُقفلة في transfer_payments)
    # ---------------------------------------------------------------
    def get_transfer_paid_amount(self, transfer_id):
        c = self.conn.cursor()
        c.execute("SELECT COALESCE(SUM(amount),0) as total FROM transfer_payments WHERE transfer_id=?",
                  (transfer_id,))
        return c.fetchone()["total"]

    def get_transfer_paid_commission(self, transfer_id):
        c = self.conn.cursor()
        c.execute("SELECT COALESCE(SUM(commission),0) as total FROM transfer_payments WHERE transfer_id=?",
                  (transfer_id,))
        return c.fetchone()["total"]

    def get_transfer_remaining(self, transfer_id):
        t = self.get_transfer(transfer_id)
        if not t:
            return 0.0
        return max(0.0, t["amount"] - self.get_transfer_paid_amount(transfer_id))

    def get_transfer_payments(self, transfer_id):
        """سجل كل دفعات التسديد الجزئي لحوالة معيّنة، كل دفعة بعمولتها الخاصة"""
        c = self.conn.cursor()
        c.execute("SELECT * FROM transfer_payments WHERE transfer_id=? ORDER BY date DESC, id DESC",
                  (transfer_id,))
        return c.fetchall()

    def get_person_open_transfers_for_receipt(self, person_id):
        """حوالات بالأجل "صادرة" لشخص معيّن (أي أنه صار مديناً لنا، ونحصّل منه
        عبر "قبض من شخص") ولا يزال عليها مبلغ متبقٍّ - تُستخدم في قائمة
        اختيار الحوالة عند تسجيل عملية قبض من الشخص"""
        c = self.conn.cursor()
        c.execute("""SELECT * FROM transfers WHERE person_id=? AND is_credit=1
                     AND settled_date IS NULL AND type='صادرة' ORDER BY date ASC""", (person_id,))
        result = []
        for t in c.fetchall():
            remaining = self.get_transfer_remaining(t["id"])
            if remaining > 0.0001:
                result.append({"transfer": t, "remaining": remaining})
        return result

    def calc_transfer_installment_commission(self, transfer_id, principal_amount, payment_date=None):
        """يحسب العمولة المطبَّقة على دفعة معيّنة من حوالة بالأجل حسب عدد
        الأيام المنقضية من تاريخ الحوالة حتى تاريخ *هذه الدفعة بالذات* على
        *مبلغ هذه الدفعة فقط* - هذا ما يحقق مبدأ "العمولة على المتبقي فقط" لكل
        دفعة، بدل تطبيق سعر واحد على كامل مبلغ الحوالة الأصلي دفعة واحدة"""
        t = self.get_transfer(transfer_id)
        if not t:
            return 0.0
        rate_normal = t["commission_rate_normal"] or 0
        rate_late = t["commission_rate_late"] or 0
        grace_days = t["grace_days"] if t["grace_days"] is not None else 3
        try:
            transfer_date = datetime.strptime((t["date"] or "")[:10], "%Y-%m-%d").date()
        except Exception:
            return 0.0
        payment_date = payment_date or now_str()
        try:
            pay_date = datetime.strptime(payment_date[:10], "%Y-%m-%d").date()
        except Exception:
            pay_date = datetime.now().date()
        days_elapsed = (pay_date - transfer_date).days
        rate = rate_late if days_elapsed > grace_days else rate_normal
        return principal_amount * rate / 1_000_000

    def apply_transfer_payment(self, transfer_id, principal_amount, description="", date=None):
        """يسجّل دفعة جزئية أو كاملة على حوالة بالأجل: يحسب عمولة هذه الدفعة
        تحديداً حسب تاريخها على مبلغها فقط، ويحفظها في سجل دفعات الحوالة
        (للتقارير وتقدير الرصيد فقط). سطر "قبض" الذي يُنشأ في سجل عمليات
        الشخص يعكس *فقط المبلغ الذي استُلم فعلاً نقداً* (المبلغ الأساسي) -
        بلا أي إضافة للعمولة، لأن "قبض" يعني نقداً استُلم بالفعل، والعمولة لم
        تُستلَم كنقد بنفس اللحظة. سطر "الحوالة المعلَّقة" يبقى ثابتاً على
        المبلغ الأصلي دائماً، فيتوازن تماماً مع مجموع كل الدفعات الأساسية
        عند اكتمال السداد (صفر بالضبط). "الرصيد الحالي" المعروض في كل شاشات
        البرنامج (get_person_combined_balance) يُحسب مباشرة من جدول الحوالات
        ودفعاتها (المتبقي + تقدير العمولة الحي) - مستقل تماماً عن هذا السطر"""
        date = date or now_str()
        t = self.get_transfer(transfer_id)
        if not t or not t["is_credit"] or not t["person_id"]:
            raise ValueError("حوالة غير صالحة لتسجيل دفعة عليها")
        if t["settled_date"]:
            raise ValueError("هذه الحوالة مُسددة بالكامل بالفعل")
        if principal_amount is None or principal_amount <= 0:
            raise ValueError("المبلغ يجب أن يكون أكبر من صفر")
        remaining = self.get_transfer_remaining(transfer_id)
        if principal_amount > remaining + 0.0001:
            raise ValueError(f"المبلغ المُدخل ({principal_amount:,.0f}) أكبر من المتبقي على الحوالة ({remaining:,.0f})")

        commission = self.calc_transfer_installment_commission(transfer_id, principal_amount, date)
        c = self.conn.cursor()
        c.execute(
            "INSERT INTO transfer_payments (transfer_id, amount, commission, description, date) VALUES (?,?,?,?,?)",
            (transfer_id, principal_amount, commission, description, date),
        )
        payment_id = c.lastrowid
        self.conn.commit()

        # سطر واحد فقط: قبض (أو سحب للاتجاه المعاكس) بالمبلغ الأساسي المُستلَم
        # فعلاً - بدون أي إضافة للعمولة (لم تُستلَم نقداً بنفس اللحظة). يُربَط
        # سجل الدفعة بهذا السطر تحديداً (person_operation_id) حتى يُحذف معه
        # تلقائياً إن حُذف من سجل عمليات الشخص لاحقاً، فلا يبقى "متبقي الحوالة"
        # ثابتاً كأن شيئاً لم يُحذف
        pay_op_type = "قبض" if t["type"] == "صادرة" else "سحب"
        desc = description or f"دفعة على حوالة بالأجل #{transfer_id}"
        op_id = self.add_person_operation(t["person_id"], pay_op_type, t["currency"], principal_amount,
                                           desc, date, linked_transfer_id=transfer_id)
        self.conn.execute("UPDATE transfer_payments SET person_operation_id=? WHERE id=?", (op_id, payment_id))
        self.conn.commit()

        new_remaining = remaining - principal_amount
        if new_remaining <= 0.0001:
            final_commission = self.get_transfer_paid_commission(transfer_id)
            self.conn.execute("UPDATE transfers SET settled_date=?, commission=? WHERE id=?",
                               (date, final_commission, transfer_id))
            self.conn.commit()
        else:
            self.recalc_transfer_commission(transfer_id)
        return commission

    def _sync_transfer_operation(self, transfer_id):
        """ينشئ أو يحدّث عملية القبض/الدفع "المعلَّقة" المرتبطة تلقائياً بحوالة
        بالأجل غير المسددة بعد، بمبلغ الحوالة *الأصلي الثابت فقط* (بدون أي
        عمولة - العمولة تُحسب وتُجمع بشكل منفصل تماماً عبر سجل الدفعات ولا
        تدخل هذا السطر إطلاقاً): حوالة صادرة = عملية "سحب" (الشخص صار مديناً
        لنا)، حوالة واردة = عملية "قبض" (نحن مدينون له). هذا السطر لا يتغيّر
        بتاريخ الدفعات الجزئية - يبقى ثابتاً على المبلغ الأصلي حتى يُحذف نهائياً
        عند اكتمال السداد بالكامل (توازنه حينها مجموع أسطر الدفعات المنفصلة)"""
        c = self.conn.cursor()
        c.execute("SELECT * FROM transfers WHERE id=?", (transfer_id,))
        t = c.fetchone()
        if not t or not t["is_credit"] or not t["person_id"] or t["settled_date"]:
            return  # حوالات الزبون العابر لا يمكن أن تكون بالأجل، والحوالات المُسددة لا عملية معلَّقة لها
        total = t["amount"]
        op_type = "سحب" if t["type"] == "صادرة" else "قبض"
        desc = f"حوالة بالأجل #{transfer_id}" + (f" - {t['destination']}" if t["destination"] else "")

        existing = None
        if t["linked_operation_id"]:
            c.execute("SELECT * FROM person_operations WHERE id=?", (t["linked_operation_id"],))
            existing = c.fetchone()

        if existing:
            c.execute("UPDATE person_operations SET type=?, currency=?, amount=?, description=? WHERE id=?",
                      (op_type, t["currency"], total, desc, existing["id"]))
            self.conn.commit()
        else:
            op_id = self.add_person_operation(t["person_id"], op_type, t["currency"], total, desc, t["date"],
                                               linked_transfer_id=transfer_id)
            c.execute("UPDATE transfers SET linked_operation_id=? WHERE id=?", (op_id, transfer_id))
            self.conn.commit()

    def recalc_transfer_commission(self, transfer_id):
        """يُحدِّث تقدير عمولة حوالة بالأجل غير مسددة (للعرض في التقارير وقائمة
        الحوالات المتأخرة فقط) = عمولات الدفعات المُقفلة فعلياً + تقدير حي على
        الجزء المتبقي حسب تاريخ اليوم. لا تمس هذه الدالة إطلاقاً سطر "الحوالة
        المعلَّقة" في سجل عمليات الشخص، الذي يبقى ثابتاً دوماً على المبلغ
        الأصلي (يُسدَّد عبر أسطر قبض/دفع منفصلة تُضاف تحته، لا بتعديله هو)"""
        t = self.get_transfer(transfer_id)
        if not t or not t["is_credit"] or t["settled_date"]:
            return
        remaining = self.get_transfer_remaining(transfer_id)
        paid_commission = self.get_transfer_paid_commission(transfer_id)
        if remaining <= 0.0001:
            estimated_total_commission = paid_commission
        else:
            estimated_total_commission = paid_commission + self.calc_transfer_installment_commission(
                transfer_id, remaining)

        self.conn.execute("UPDATE transfers SET commission=? WHERE id=?", (estimated_total_commission, transfer_id))
        self.conn.commit()

    def recalc_all_credit_commissions(self):
        """يعيد حساب عمولات كل الحوالات بالأجل غير المسددة بعد (تُستدعى دورياً لتحديث الأرقام)"""
        c = self.conn.cursor()
        c.execute("SELECT id FROM transfers WHERE is_credit=1 AND settled_date IS NULL")
        for r in c.fetchall():
            self.recalc_transfer_commission(r["id"])

    def settle_transfer(self, transfer_id, settled_date=None):
        """يُسدِّد كامل المتبقي من حوالة بالأجل دفعة أخيرة واحدة (زر "تسديد
        بالأجل" - للحالات البسيطة التي لا تحتاج دفعات جزئية متعددة). يستخدم
        داخلياً نفس آلية الدفعات الجزئية (apply_transfer_payment) فتُحسب
        عمولة هذا التسديد حسب تاريخه بالذات على المبلغ المتبقي فعلياً، مضافة
        لعمولات أي دفعات جزئية سابقة على نفس الحوالة إن وُجدت"""
        settled_date = settled_date or now_str()
        remaining = self.get_transfer_remaining(transfer_id)
        if remaining > 0.0001:
            self.apply_transfer_payment(transfer_id, remaining, "تسديد كامل للمتبقي", settled_date)
        else:
            self.conn.execute("UPDATE transfers SET settled_date=? WHERE id=?", (settled_date, transfer_id))
            self.conn.commit()

    def unsettle_transfer(self, transfer_id):
        """للتراجع عن آخر دفعة سُجِّلت على حوالة بالخطأ (سواء كانت التسديد
        النهائي الذي أقفلها أو دفعة جزئية عادية) - تحذف سجل تلك الدفعة وسطر
        القبض/الدفع المرئي الواحد الذي أنشأته، وتُصحِّح سطر "الحوالة المعلَّقة"
        تلقائياً (يعود لمبلغه الأصلي فقط بدل المبلغ + العمولة النهائية، إن
        كانت الحوالة قد اكتمل تسديدها وأُقفلت)"""
        c = self.conn.cursor()
        c.execute("SELECT id FROM transfer_payments WHERE transfer_id=? ORDER BY id DESC LIMIT 1", (transfer_id,))
        last_payment = c.fetchone()
        if last_payment:
            self.conn.execute("DELETE FROM transfer_payments WHERE id=?", (last_payment["id"],))
            self.conn.commit()
            t = self.get_transfer(transfer_id)
            pending_id = t["linked_operation_id"]
            c.execute("SELECT id FROM person_operations WHERE linked_transfer_id=? ORDER BY id DESC",
                      (transfer_id,))
            candidates = [r["id"] for r in c.fetchall() if r["id"] != pending_id]
            if candidates:
                self.conn.execute("DELETE FROM person_operations WHERE id=?", (candidates[0],))
            self.conn.commit()
        self.conn.execute("UPDATE transfers SET settled_date=NULL WHERE id=?", (transfer_id,))
        self.conn.commit()
        # يُعيد سطر "الحوالة المعلَّقة" لمبلغه الأصلي فقط (بلا عمولة) تلقائياً -
        # هذا يُصحِّح التثبيت الذي حدث عند الإقفال إن كانت الحوالة مُسددة سابقاً
        self._sync_transfer_operation(transfer_id)
        self.recalc_transfer_commission(transfer_id)

    def get_overdue_credit_transfers(self):
        """حوالات بالأجل لم تُسدد بعد وتجاوزت مهلة السماح المتفق عليها"""
        c = self.conn.cursor()
        c.execute("""SELECT t.*, p.name as person_name, p.phone as person_phone FROM transfers t
                     JOIN persons p ON p.id = t.person_id
                     WHERE t.is_credit=1 AND t.settled_date IS NULL
                     ORDER BY t.date ASC""")
        today_date = datetime.now().date()
        result = []
        for t in c.fetchall():
            try:
                transfer_date = datetime.strptime((t["date"] or "")[:10], "%Y-%m-%d").date()
            except Exception:
                continue
            grace = t["grace_days"] if t["grace_days"] is not None else 3
            if (today_date - transfer_date).days > grace:
                result.append(t)
        return result

    def set_person_transfer_agreement(self, person_id, rate_normal, rate_late, grace_days):
        """يحفظ اتفاقية عمولة الحوالات الخاصة بشخص معين، لتُستخدم كقالب افتراضي لاحقاً"""
        self.conn.execute(
            """UPDATE persons SET default_commission_rate=?, default_commission_rate_late=?,
               default_grace_days=? WHERE id=?""",
            (rate_normal, rate_late, grace_days, person_id),
        )
        self.conn.commit()

    def get_person_transfer_agreement(self, person_id):
        c = self.conn.cursor()
        c.execute("""SELECT default_commission_rate, default_commission_rate_late, default_grace_days
                     FROM persons WHERE id=?""", (person_id,))
        return c.fetchone()

    def delete_transfer(self, transfer_id):
        self.conn.execute("DELETE FROM transfers WHERE id=?", (transfer_id,))
        # يحذف سطر الحوالة المعلَّقة وكل أسطر الدفعات الجزئية المرتبطة بها معاً
        # (transfer_payments تُحذف تلقائياً عبر ON DELETE CASCADE أعلاه)
        self.conn.execute("DELETE FROM person_operations WHERE linked_transfer_id=?", (transfer_id,))
        self.conn.commit()

    def get_transfer(self, transfer_id):
        c = self.conn.cursor()
        c.execute("""SELECT t.*, p.name as person_name FROM transfers t
                     LEFT JOIN persons p ON p.id = t.person_id WHERE t.id=?""", (transfer_id,))
        return c.fetchone()

    def get_transfers(self, person_id=None):
        c = self.conn.cursor()
        if person_id:
            c.execute("""SELECT t.*, p.name as person_name FROM transfers t
                         LEFT JOIN persons p ON p.id = t.person_id
                         WHERE t.person_id=? ORDER BY t.date DESC""", (person_id,))
        else:
            c.execute("""SELECT t.*, p.name as person_name FROM transfers t
                         LEFT JOIN persons p ON p.id = t.person_id
                         ORDER BY t.date DESC""")
        return c.fetchall()

    def totals_transfers(self, date_from=None, date_to=None):
        query = "SELECT type, currency, SUM(amount) as total, SUM(commission) as total_commission FROM transfers"
        conditions, params = [], []
        if date_from:
            conditions.append("date >= ?")
            params.append(date_from)
        if date_to:
            conditions.append("date <= ?")
            params.append(date_to)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " GROUP BY type, currency"
        c = self.conn.cursor()
        c.execute(query, params)
        return c.fetchall()

    # ---------------------------------------------------------------
    # عمليات بيع وشراء العملات
    # ---------------------------------------------------------------
    def add_currency_op(self, person_id, operation, currency, amount, rate, cost_rate, date, notes):
        total_iqd = amount * rate
        profit = 0.0
        if cost_rate:
            if operation == "بيع":
                profit = (rate - cost_rate) * amount
            else:  # شراء
                profit = (cost_rate - rate) * amount
        c = self.conn.cursor()
        c.execute(
            """INSERT INTO currency_ops
               (person_id, operation, currency, amount, rate, cost_rate, total_iqd, profit, date, notes)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (person_id, operation, currency, amount, rate, cost_rate, total_iqd, profit, date, notes),
        )
        self.conn.commit()
        return c.lastrowid

    def update_currency_op(self, op_id, operation, currency, amount, rate, cost_rate, date, notes):
        """تعديل عملية بيع/شراء موجودة، مع إعادة حساب الإجمالي والربح تلقائياً"""
        total_iqd = amount * rate
        profit = 0.0
        if cost_rate:
            if operation == "بيع":
                profit = (rate - cost_rate) * amount
            else:
                profit = (cost_rate - rate) * amount
        self.conn.execute(
            """UPDATE currency_ops SET operation=?, currency=?, amount=?, rate=?, cost_rate=?,
               total_iqd=?, profit=?, date=?, notes=? WHERE id=?""",
            (operation, currency, amount, rate, cost_rate, total_iqd, profit, date, notes, op_id),
        )
        self.conn.commit()

    def delete_currency_op(self, op_id):
        self.conn.execute("DELETE FROM currency_ops WHERE id=?", (op_id,))
        self.conn.commit()

    def get_currency_op(self, op_id):
        c = self.conn.cursor()
        c.execute("""SELECT co.*, p.name as person_name FROM currency_ops co
                     LEFT JOIN persons p ON p.id = co.person_id WHERE co.id=?""", (op_id,))
        return c.fetchone()

    def get_currency_ops(self, person_id=None):
        c = self.conn.cursor()
        if person_id:
            c.execute("""SELECT co.*, p.name as person_name FROM currency_ops co
                         LEFT JOIN persons p ON p.id = co.person_id
                         WHERE co.person_id=? ORDER BY co.date DESC""", (person_id,))
        else:
            c.execute("""SELECT co.*, p.name as person_name FROM currency_ops co
                         LEFT JOIN persons p ON p.id = co.person_id
                         ORDER BY co.date DESC""")
        return c.fetchall()

    def totals_currency_ops(self, date_from=None, date_to=None):
        query = """SELECT currency, operation, SUM(amount) as total_amount,
                   SUM(total_iqd) as total_iqd, SUM(profit) as total_profit FROM currency_ops"""
        conditions, params = [], []
        if date_from:
            conditions.append("date >= ?")
            params.append(date_from)
        if date_to:
            conditions.append("date <= ?")
            params.append(date_to)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        query += " GROUP BY currency, operation"
        c = self.conn.cursor()
        c.execute(query, params)
        return c.fetchall()

    def total_profit(self, date_from=None, date_to=None):
        query = "SELECT SUM(profit) as p FROM currency_ops"
        conditions, params = [], []
        if date_from:
            conditions.append("date >= ?")
            params.append(date_from)
        if date_to:
            conditions.append("date <= ?")
            params.append(date_to)
        if conditions:
            query += " WHERE " + " AND ".join(conditions)
        c = self.conn.cursor()
        c.execute(query, params)
        row = c.fetchone()
        return row["p"] or 0.0

    # ---------------------------------------------------------------
    # ملف الشخص الشامل
    # ---------------------------------------------------------------
    # ---------------------------------------------------------------
    # تقرير الخزنة: كل الأموال الداخلة والخارجة من كل مصادر البرنامج
    # (تحصيل/دفع ديون، إيداع/سحب أمانات، حوالات واردة/صادرة، بيع/شراء عملات)
    # مجمّعة حسب النوع والعملة، ضمن فترة زمنية اختيارية
    # ---------------------------------------------------------------
    def treasury_report(self, date_from=None, date_to=None):
        def date_clause(field):
            cond, params = [], []
            if date_from:
                cond.append(f"{field} >= ?")
                params.append(date_from)
            if date_to:
                cond.append(f"{field} <= ?")
                params.append(date_to)
            return cond, params

        c = self.conn.cursor()
        result = {
            "operations_in": {},         # عمليات "قبض" (أموال داخلة من الأشخاص)
            "operations_out": {},        # عمليات "سحب" (أموال خارجة للأشخاص)
            "transfers_in": {},          # حوالات واردة (أموال داخلة)
            "transfers_out": {},         # حوالات صادرة (أموال خارجة)
            "transfers_commission": {},  # عمولات الحوالات (أموال داخلة - أرباح)
            "sell_iqd_in": {},           # عمليات بيع: دينار داخل
            "sell_fx_out": {},           # عمليات بيع: عملة أجنبية خارجة
            "buy_iqd_out": {},           # عمليات شراء: دينار خارج
            "buy_fx_in": {},             # عمليات شراء: عملة أجنبية داخلة
        }

        # عمليات القبض والدفع (سجل الأشخاص المبسّط الجديد)
        cond, params = date_clause("date")
        where = ("WHERE " + " AND ".join(cond)) if cond else ""
        c.execute(f"""SELECT type, currency, SUM(amount) as total FROM person_operations
                      {where} GROUP BY type, currency""", params)
        for r in c.fetchall():
            target = result["operations_in"] if r["type"] == "قبض" else result["operations_out"]
            target[r["currency"]] = target.get(r["currency"], 0) + (r["total"] or 0)

        # الحوالات (واردة/صادرة) + العمولات
        cond, params = date_clause("date")
        where = ("WHERE " + " AND ".join(cond)) if cond else ""
        c.execute(f"""SELECT type, currency, SUM(amount) as total, SUM(commission) as total_commission
                      FROM transfers {where} GROUP BY type, currency""", params)
        for r in c.fetchall():
            target = result["transfers_in"] if r["type"] == "واردة" else result["transfers_out"]
            target[r["currency"]] = target.get(r["currency"], 0) + (r["total"] or 0)
            if r["total_commission"]:
                result["transfers_commission"][r["currency"]] = (
                    result["transfers_commission"].get(r["currency"], 0) + r["total_commission"])

        # عمليات بيع وشراء العملات
        cond, params = date_clause("date")
        where = ("WHERE " + " AND ".join(cond)) if cond else ""
        c.execute(f"""SELECT operation, currency, SUM(amount) as total_fx, SUM(total_iqd) as total_iqd
                      FROM currency_ops {where} GROUP BY operation, currency""", params)
        for r in c.fetchall():
            if r["operation"] == "بيع":
                result["sell_iqd_in"]["IQD"] = result["sell_iqd_in"].get("IQD", 0) + (r["total_iqd"] or 0)
                result["sell_fx_out"][r["currency"]] = result["sell_fx_out"].get(r["currency"], 0) + (r["total_fx"] or 0)
            else:
                result["buy_iqd_out"]["IQD"] = result["buy_iqd_out"].get("IQD", 0) + (r["total_iqd"] or 0)
                result["buy_fx_in"][r["currency"]] = result["buy_fx_in"].get(r["currency"], 0) + (r["total_fx"] or 0)

        # صافي الحركة لكل عملة: كل مصادر الدخول مجموعة، مطروحاً منها كل مصادر الخروج
        net = {}

        def add_to_net(d, sign):
            for cur, amt in d.items():
                net[cur] = net.get(cur, 0) + sign * amt

        add_to_net(result["operations_in"], 1)
        add_to_net(result["operations_out"], -1)
        add_to_net(result["transfers_in"], 1)
        add_to_net(result["transfers_out"], -1)
        add_to_net(result["sell_iqd_in"], 1)
        add_to_net(result["sell_fx_out"], -1)
        add_to_net(result["buy_iqd_out"], -1)
        add_to_net(result["buy_fx_in"], 1)
        result["net"] = net

        for key in result:
            if isinstance(result[key], dict):
                result[key] = order_currency_map(result[key])

        return result

    # ---------------------------------------------------------------
    # كشوفات حساب الأشخاص: نقطة تصفية/فحص تُسجِّل الرصيد اللحظي وتُميِّز
    # العمليات اللاحقة لها عن السابقة
    # ---------------------------------------------------------------
    def add_account_statement(self, person_id, date=None, notes=""):
        """يسجّل كشف حساب جديد بالرصيد اللحظي الحالي (لنا/علينا/الصافي) من
        سجل العمليات، ليُستخدم لاحقاً كنقطة فاصلة تُميِّز ما حدث بعده عمّا كان قبله"""
        date = date or now_str()
        balance = self.get_person_operations_balance(person_id)
        snapshot = {
            "to_us": balance["to_us"],
            "on_us": balance["on_us"],
            "net": balance["net"],
        }
        c = self.conn.cursor()
        c.execute(
            "INSERT INTO account_statements (person_id, date, balance_snapshot, notes) VALUES (?,?,?,?)",
            (person_id, date, json.dumps(snapshot, ensure_ascii=False), notes),
        )
        self.conn.commit()
        return c.lastrowid

    def get_account_statements(self, person_id):
        """يرجع كل كشوفات الحساب لشخص معين، الأحدث أولاً"""
        c = self.conn.cursor()
        c.execute("SELECT * FROM account_statements WHERE person_id=? ORDER BY date DESC, id DESC", (person_id,))
        rows = []
        for r in c.fetchall():
            d = dict(r)
            try:
                d["balance_snapshot"] = json.loads(d["balance_snapshot"] or "{}")
            except Exception:
                d["balance_snapshot"] = {"to_us": {}, "on_us": {}, "net": {}}
            rows.append(d)
        return rows

    def get_last_account_statement(self, person_id):
        """يرجع آخر كشف حساب لشخص معين، أو None إن لم يُسحب له أي كشف بعد"""
        statements = self.get_account_statements(person_id)
        return statements[0] if statements else None

    def delete_account_statement(self, statement_id):
        self.conn.execute("DELETE FROM account_statements WHERE id=?", (statement_id,))
        self.conn.commit()

    def person_summary(self, person_id):
        """يرجع ملخص كامل لشخص: ديونه، اماناته، حوالاته، عمليات صرفه - مع فصل المبالغ حسب كل عملة"""
        debts = self.get_debts(person_id)
        amanat = self.get_amanat(person_id)
        transfers = self.get_transfers(person_id)
        ops = self.get_currency_ops(person_id)

        debt_to_us_by_currency = {}
        debt_on_us_by_currency = {}
        for d in debts:
            remaining = d["amount"] - d["paid_amount"]
            target = debt_to_us_by_currency if d["direction"] == "لنا" else debt_on_us_by_currency
            target[d["currency"]] = target.get(d["currency"], 0) + remaining

        active_amanat_by_currency = {}
        for a in amanat:
            if a["status"] == "مسحوبة بالكامل":
                continue
            rem1 = a["amount"] - a["returned_amount"]
            if rem1 > 0:
                active_amanat_by_currency[a["currency"]] = active_amanat_by_currency.get(a["currency"], 0) + rem1
            if a["currency2"]:
                rem2 = (a["amount2"] or 0) - (a["returned_amount2"] or 0)
                if rem2 > 0:
                    active_amanat_by_currency[a["currency2"]] = active_amanat_by_currency.get(a["currency2"], 0) + rem2

        # المجموع النهائي المدمج لكل عملة: الديون + الأمانات معاً بدل حساب كل واحد
        # منفصل يدوياً - الأمانة تعني أننا نحتفظ بمال يخص الشخص، فهي "علينا" دائماً
        combined_to_us_by_currency = dict(debt_to_us_by_currency)
        combined_on_us_by_currency = dict(debt_on_us_by_currency)
        for cur, amt in active_amanat_by_currency.items():
            combined_on_us_by_currency[cur] = combined_on_us_by_currency.get(cur, 0) + amt

        # الصافي النهائي لكل عملة (موجب = صافي مستحق لنا، سالب = صافي مستحق عليه)
        net_by_currency = {}
        for cur in set(combined_to_us_by_currency) | set(combined_on_us_by_currency):
            net_by_currency[cur] = combined_to_us_by_currency.get(cur, 0) - combined_on_us_by_currency.get(cur, 0)

        return {
            "debts": debts,
            "amanat": amanat,
            "transfers": transfers,
            "ops": ops,
            "amanah_returns": self.get_person_amanah_returns(person_id),
            "debt_to_us_by_currency": order_currency_map(debt_to_us_by_currency),
            "debt_on_us_by_currency": order_currency_map(debt_on_us_by_currency),
            "active_amanat_by_currency": order_currency_map(active_amanat_by_currency),
            "combined_to_us_by_currency": order_currency_map(combined_to_us_by_currency),
            "combined_on_us_by_currency": order_currency_map(combined_on_us_by_currency),
            "net_by_currency": order_currency_map(net_by_currency),
        }

    def close(self):
        self.conn.close()

    # ---------------------------------------------------------------
    # لوحة أسعار العملات
    # ---------------------------------------------------------------
    def set_rate(self, currency, buy_rate, sell_rate):
        self.conn.execute(
            """INSERT INTO currency_rates (currency, buy_rate, sell_rate, updated_at)
               VALUES (?,?,?,?)
               ON CONFLICT(currency) DO UPDATE SET buy_rate=excluded.buy_rate,
               sell_rate=excluded.sell_rate, updated_at=excluded.updated_at""",
            (currency, buy_rate, sell_rate, now_str()),
        )
        self.conn.commit()

    def get_rates(self):
        c = self.conn.cursor()
        c.execute("SELECT * FROM currency_rates ORDER BY currency")
        return c.fetchall()

    def delete_rate(self, currency):
        self.conn.execute("DELETE FROM currency_rates WHERE currency=?", (currency,))
        self.conn.commit()

    # ---------------------------------------------------------------
    # إعدادات عامة للبرنامج
    # ---------------------------------------------------------------
    def get_setting(self, key, default=None):
        c = self.conn.cursor()
        c.execute("SELECT value FROM app_settings WHERE key=?", (key,))
        row = c.fetchone()
        return row["value"] if row else default

    def set_setting(self, key, value):
        self.conn.execute(
            "INSERT INTO app_settings (key, value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        self.conn.commit()

    # ---------------------------------------------------------------
    # حسابات المستخدمين وتسجيل الدخول
    # ---------------------------------------------------------------
    def create_user(self, username, password, role="user"):
        username = (username or "").strip()
        if not username:
            raise ValueError("اسم المستخدم مطلوب")
        if not password:
            raise ValueError("كلمة السر مطلوبة")
        pw_hash, salt = _hash_password(password)
        c = self.conn.cursor()
        c.execute(
            "INSERT INTO users (username, password_hash, salt, role, is_active, created_at) "
            "VALUES (?,?,?,?,1,?)",
            (username, pw_hash, salt, role, now_str()),
        )
        self.conn.commit()
        return c.lastrowid

    def get_users(self):
        c = self.conn.cursor()
        c.execute("SELECT id, username, role, is_active, created_at FROM users ORDER BY id")
        return c.fetchall()

    def get_user(self, user_id):
        c = self.conn.cursor()
        c.execute("SELECT id, username, role, is_active, created_at FROM users WHERE id=?", (user_id,))
        return c.fetchone()

    def has_any_user(self):
        c = self.conn.cursor()
        c.execute("SELECT COUNT(*) as n FROM users")
        return c.fetchone()["n"] > 0

    def count_active_admins(self):
        c = self.conn.cursor()
        c.execute("SELECT COUNT(*) as n FROM users WHERE role='admin' AND is_active=1")
        return c.fetchone()["n"]

    def verify_user(self, username, password):
        """يتحقق من اسم المستخدم وكلمة السر، ويعيد بيانات المستخدم عند النجاح
        (أو None إن كانت خاطئة أو كان الحساب معطَّلاً)"""
        c = self.conn.cursor()
        c.execute("SELECT * FROM users WHERE username=?", ((username or "").strip(),))
        row = c.fetchone()
        if not row or not row["is_active"]:
            return None
        if _verify_password(password, row["salt"], row["password_hash"]):
            return row
        return None

    def update_user_password(self, user_id, new_password):
        if not new_password:
            raise ValueError("كلمة السر مطلوبة")
        pw_hash, salt = _hash_password(new_password)
        self.conn.execute("UPDATE users SET password_hash=?, salt=? WHERE id=?", (pw_hash, salt, user_id))
        self.conn.commit()

    def update_user_role(self, user_id, role):
        self.conn.execute("UPDATE users SET role=? WHERE id=?", (role, user_id))
        self.conn.commit()

    def set_user_active(self, user_id, active):
        self.conn.execute("UPDATE users SET is_active=? WHERE id=?", (1 if active else 0, user_id))
        self.conn.commit()

    def delete_user(self, user_id):
        self.conn.execute("DELETE FROM users WHERE id=?", (user_id,))
        self.conn.commit()

    # ---------------------------------------------------------------
    # كلمة السر الرئيسية للمدير: باب طوارئ عام لا يرتبط بمستخدم محدد، يُستخدم
    # فقط إذا نُسيت كل كلمات سر المستخدمين العاديين - تُخزَّن في app_settings
    # وليس في جدول users حتى لا تظهر ضمن قائمة المستخدمين العاديين
    # ---------------------------------------------------------------
    def set_master_password(self, password):
        if not password:
            raise ValueError("كلمة السر مطلوبة")
        pw_hash, salt = _hash_password(password)
        self.set_setting("master_pw_hash", pw_hash)
        self.set_setting("master_pw_salt", salt)

    def has_master_password(self):
        return bool(self.get_setting("master_pw_hash"))

    def verify_master_password(self, password):
        pw_hash = self.get_setting("master_pw_hash")
        salt = self.get_setting("master_pw_salt")
        if not pw_hash or not salt:
            return False
        return _verify_password(password, salt, pw_hash)
