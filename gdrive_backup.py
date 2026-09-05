# -*- coding: utf-8 -*-
"""
وحدة النسخ الاحتياطي التلقائي ورفعه إلى Google Drive
======================================================
تتطلب ملف "credentials.json" (بيانات اعتماد OAuth من Google Cloud Console) بجانب
البرنامج. راجع ملف GOOGLE_DRIVE_SETUP.md لخطوات الحصول عليه بالتفصيل.

عند أول ربط، يفتح البرنامج متصفحاً لتسجيل الدخول والموافقة، ثم يحفظ رمزاً محلياً
(token.json) لإعادة الاستخدام تلقائياً دون الحاجة لتسجيل الدخول مرة أخرى.

الصلاحية المطلوبة محدودة عمداً لأقصى درجة خصوصية ممكنة (drive.file): يستطيع
البرنامج فقط الوصول للملفات التي أنشأها هو نفسه على Drive، ولا يمكنه أبداً رؤية
أو لمس أي ملف آخر موجود مسبقاً في حساب المستخدم.
"""
import os
import glob
import datetime

SCOPES = ["https://www.googleapis.com/auth/drive.file"]
# الاسم القديم يبقى رغم تغيير اسم البرنامج إلى «الصرافة» عن قصد: تغييره ينشئ
# مجلداً جديداً في Google Drive ويترك كل النسخ السابقة في المجلد القديم بلا
# ارتباط بالبرنامج. غيّره فقط مع نقل محتوى المجلد يدوياً.
BACKUP_FOLDER_NAME = "نسخ احتياطية - منفذ الصرافة"


class GDriveNotConfigured(Exception):
    """يُرفع عند عدم وجود ملف credentials.json بعد"""
    pass


class GDriveAuthRequired(Exception):
    """يُرفع عند الحاجة لتسجيل دخول جديد (لا يوجد رمز صالح محفوظ)"""
    pass


def _paths(base_dir):
    return (
        os.path.join(base_dir, "credentials.json"),
        os.path.join(base_dir, "token.json"),
    )


def is_configured(base_dir):
    """هل يوجد ملف credentials.json (الخطوة الأولى المطلوبة من المستخدم)؟"""
    creds_path, _ = _paths(base_dir)
    return os.path.exists(creds_path)


def is_linked(base_dir):
    """هل تم الربط فعلياً مع حساب Google (يوجد رمز محفوظ صالح)؟"""
    _, token_path = _paths(base_dir)
    return os.path.exists(token_path)


def get_credentials(base_dir, interactive=False):
    """يرجع بيانات اعتماد صالحة. إن كان الرمز منتهياً يُجدَّد تلقائياً بصمت.
    إن لم يوجد رمز أصلاً، لا يفتح متصفحاً إلا إذا interactive=True (تُستخدم
    فقط عند ضغط المستخدم على زر الربط يدوياً، وليس في التحديث التلقائي الصامت)."""
    from google.oauth2.credentials import Credentials
    from google.auth.transport.requests import Request
    from google_auth_oauthlib.flow import InstalledAppFlow

    creds_path, token_path = _paths(base_dir)
    if not os.path.exists(creds_path):
        raise GDriveNotConfigured("ملف credentials.json غير موجود")

    creds = None
    if os.path.exists(token_path):
        try:
            creds = Credentials.from_authorized_user_file(token_path, SCOPES)
        except Exception:
            creds = None

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            with open(token_path, "w", encoding="utf-8") as f:
                f.write(creds.to_json())
            return creds
        except Exception:
            creds = None

    if not interactive:
        raise GDriveAuthRequired("يلزم تسجيل الدخول لحساب Google أولاً")

    flow = InstalledAppFlow.from_client_secrets_file(creds_path, SCOPES)
    creds = flow.run_local_server(port=0)
    with open(token_path, "w", encoding="utf-8") as f:
        f.write(creds.to_json())
    return creds


def link_account(base_dir):
    """يبدأ تدفّق تسجيل الدخول التفاعلي (يفتح متصفحاً) - يُستدعى فقط من زر
    "ربط حساب Google Drive" الذي يضغطه المستخدم يدوياً"""
    return get_credentials(base_dir, interactive=True)


def unlink_account(base_dir):
    """يحذف الرمز المحفوظ محلياً فقط (لا يلغي الصلاحية من حساب Google - يمكن
    للمستخدم إلغاءها كاملة من صفحة أذونات حسابه على Google إن أراد)"""
    _, token_path = _paths(base_dir)
    if os.path.exists(token_path):
        os.remove(token_path)


def _get_or_create_backup_folder(service):
    q = (f"name='{BACKUP_FOLDER_NAME}' and mimeType='application/vnd.google-apps.folder' "
         "and trashed=false")
    results = service.files().list(q=q, spaces="drive", fields="files(id, name)").execute()
    files = results.get("files", [])
    if files:
        return files[0]["id"]
    metadata = {"name": BACKUP_FOLDER_NAME, "mimeType": "application/vnd.google-apps.folder"}
    folder = service.files().create(body=metadata, fields="id").execute()
    return folder["id"]


def upload_backup(base_dir, file_path, keep_last=30):
    """يرفع ملف نسخة احتياطية إلى مجلد مخصص داخل Google Drive، ويحذف تلقائياً
    أقدم النسخ إن تجاوز عددها keep_last (تنظيف تلقائي لمنع تراكم غير محدود)"""
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload

    creds = get_credentials(base_dir, interactive=False)
    service = build("drive", "v3", credentials=creds)
    folder_id = _get_or_create_backup_folder(service)

    file_metadata = {"name": os.path.basename(file_path), "parents": [folder_id]}
    media = MediaFileUpload(file_path, mimetype="application/x-sqlite3", resumable=True)
    uploaded = service.files().create(body=file_metadata, media_body=media, fields="id").execute()

    # تنظيف: حذف أقدم النسخ إن تجاوز العدد الحد المسموح
    q = f"'{folder_id}' in parents and trashed=false"
    results = service.files().list(
        q=q, spaces="drive", fields="files(id, name, createdTime)",
        orderBy="createdTime desc", pageSize=1000).execute()
    files = results.get("files", [])
    for old in files[keep_last:]:
        try:
            service.files().delete(fileId=old["id"]).execute()
        except Exception:
            pass

    return uploaded.get("id")


def local_backup_and_upload(db_path, backups_dir, base_dir, keep_last_local=30, keep_last_drive=30):
    """ينشئ نسخة احتياطية محلية من قاعدة البيانات، ثم يحاول رفعها إلى
    Google Drive إن كان الحساب مرتبطاً. يُرجع (local_path, drive_uploaded: bool, error: str|None)"""
    import shutil

    os.makedirs(backups_dir, exist_ok=True)
    ts = datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    local_path = os.path.join(backups_dir, f"sarafa_backup_{ts}.db")
    shutil.copy2(db_path, local_path)

    # تنظيف النسخ المحلية القديمة
    all_backups = sorted(glob.glob(os.path.join(backups_dir, "sarafa_backup_*.db")), reverse=True)
    for old in all_backups[keep_last_local:]:
        try:
            os.remove(old)
        except Exception:
            pass

    drive_uploaded = False
    error = None
    if is_linked(base_dir):
        try:
            upload_backup(base_dir, local_path, keep_last=keep_last_drive)
            drive_uploaded = True
        except Exception as e:
            error = str(e)

    return local_path, drive_uploaded, error
