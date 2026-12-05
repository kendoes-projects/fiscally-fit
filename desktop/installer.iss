; Inno Setup script for the Windows installer.  Built by .github/workflows/desktop.yml.
#define AppVersion GetEnv("FF_VERSION")
#if AppVersion == ""
  #define AppVersion "1.0.0"
#endif

[Setup]
AppId={{6B1E2E4C-7F3A-4B7D-9C2E-FA15CA11F17E}
AppName=Fiscally Fit
AppVersion={#AppVersion}
AppPublisher=Fiscally Fit
AppPublisherURL=https://github.com/kendoes-projects/fiscally-fit
DefaultDirName={localappdata}\Programs\Fiscally Fit
DefaultGroupName=Fiscally Fit
PrivilegesRequired=lowest
OutputDir=..\dist
OutputBaseFilename=FiscallyFit-Setup-{#AppVersion}
SetupIconFile=icon.ico
UninstallDisplayIcon={app}\Fiscally Fit.exe
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
LicenseFile=..\LICENSE

[Tasks]
Name: "desktopicon"; Description: "Create a desktop shortcut"; GroupDescription: "Shortcuts:"
Name: "startup"; Description: "Start Fiscally Fit when I sign in to Windows (keeps bank syncs running)"; GroupDescription: "Shortcuts:"; Flags: unchecked

[Files]
Source: "..\dist\Fiscally Fit\*"; DestDir: "{app}"; Flags: recursesubdirs ignoreversion

[Icons]
Name: "{group}\Fiscally Fit"; Filename: "{app}\Fiscally Fit.exe"
Name: "{group}\Uninstall Fiscally Fit"; Filename: "{uninstallexe}"
Name: "{userdesktop}\Fiscally Fit"; Filename: "{app}\Fiscally Fit.exe"; Tasks: desktopicon
Name: "{userstartup}\Fiscally Fit"; Filename: "{app}\Fiscally Fit.exe"; Parameters: "--no-browser"; Tasks: startup

[Run]
Filename: "{app}\Fiscally Fit.exe"; Description: "Open Fiscally Fit now"; Flags: nowait postinstall skipifsilent

; Your data (%LOCALAPPDATA%\Fiscally Fit) and backups (Documents\Fiscally Fit) are kept when you uninstall.
