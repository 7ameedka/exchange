; سكربت Inno Setup لإنشاء برنامج تثبيت احترافي لبرنامج الصرافة
; للاستخدام: افتح هذا الملف ببرنامج Inno Setup Compiler المجاني (بعد تشغيل build_exe.bat أولاً)
; ثم اضغط Build > Compile لإنشاء ملف Setup.exe جاهز للتوزيع
; تحميل Inno Setup من: https://jrsoftware.org/isdl.php

#define MyAppName "الصرافة"
; 2.0 = واجهة PySide6 الجديدة (1.x كانت واجهة Tkinter)
; 2.2 = تبويب الإعدادات، اسم المكتب، حركة اليوم، تصدير Excel، سقف التاريخ
#define MyAppVersion "2.2"
#define MyAppPublisher "الصرافة"
#define MyAppExeName "Sarafa.exe"

[Setup]
AppId={{8F3C1A2E-4B5D-4E6F-9A1B-A1B2C3D4E5F6}}
AppName={#MyAppName}
AppVersion={#MyAppVersion}
AppPublisher={#MyAppPublisher}
DefaultDirName={autopf}\{#MyAppName}
DefaultGroupName={#MyAppName}
DisableProgramGroupPage=yes
; ينتج ملف التثبيت النهائي باسم واضح في مجلد installer_output
OutputDir=installer_output
OutputBaseFilename=تثبيت الصرافة
Compression=lzma
SolidCompression=yes
; واجهة التثبيت بالعربية
ShowLanguageDialog=no
WizardStyle=modern
; لا حاجة لصلاحيات المدير الكاملة، يكفي تثبيت لمستخدم واحد لتفادي طلب كلمة مرور المدير
PrivilegesRequired=lowest
ArchitecturesInstallIn64BitMode=x64compatible
; أيقونة ملف التثبيت (Setup.exe) نفسه
SetupIconFile=app_icon.ico

[Languages]
Name: "arabic"; MessagesFile: "compiler:Languages\Arabic.isl"

[Tasks]
Name: "desktopicon"; Description: "إنشاء اختصار على سطح المكتب"; GroupDescription: "اختصارات إضافية:"

[Files]
; ينسخ كل محتويات مجلد dist\Sarafa الناتج من PyInstaller، بما فيه مجلد
; _internal الذي يحوي مكتبات Qt وملفات الواجهة (style.qss و ui\*.ui).
; recursesubdirs ضرورية هنا: بدونها يُنسخ الـ exe وحده ولا يعمل البرنامج.
Source: "dist\Sarafa\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"
Name: "{group}\إلغاء تثبيت {#MyAppName}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\{#MyAppName}"; Filename: "{app}\{#MyAppExeName}"; Tasks: desktopicon

[Run]
Filename: "{app}\{#MyAppExeName}"; Description: "تشغيل {#MyAppName} الآن"; Flags: nowait postinstall skipifsilent

[UninstallDelete]
; لا شيء هنا عمداً. منذ الإصدار 2.1 تُحفظ بيانات المستخدم (قاعدة البيانات
; والنسخ الاحتياطية وملفات اعتماد Google) في:
;     %LOCALAPPDATA%\SarafaApp
; أي خارج مجلد التثبيت تماماً، فلا يمسّها إلغاء التثبيت ولا إعادته، وتظهر
; البيانات تلقائياً بعد أي إعادة تثبيت دون استعادة نسخة احتياطية.
;
; النسخ الأقدم كانت تحفظ قاعدة البيانات بجانب الـ exe؛ يرحّلها البرنامج
; تلقائياً عند أول تشغيل - نسخاً لا نقلاً، فيبقى الملف القديم كاحتياط.
