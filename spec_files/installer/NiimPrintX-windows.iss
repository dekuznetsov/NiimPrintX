; Inno Setup script for the Windows build.
; Expects the PyInstaller output in release\NiimPrintX-App and release\NiimPrintX-Cli
; (see .github/workflows/_build-windows.yaml). Build with:
;   ISCC.exe /DAppVersion=0.1.0 spec_files\installer\NiimPrintX-windows.iss
; Installs per user (no administrator rights) into %LOCALAPPDATA%\Programs\NiimPrintX.

#ifndef AppVersion
  #define AppVersion "0.1.0"
#endif
#define Root "..\.."

[Setup]
AppId={{151B4C88-3627-491A-8D95-89956C8C5AF5}
AppName=NiimPrintX
AppVersion={#AppVersion}
AppPublisher=NiimPrintX
AppPublisherURL=https://github.com/labbots/NiimPrintX
DefaultDirName={autopf}\NiimPrintX
DefaultGroupName=NiimPrintX
DisableProgramGroupPage=yes
PrivilegesRequired=lowest
PrivilegesRequiredOverridesAllowed=dialog
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir={#Root}\release
OutputBaseFilename=NiimPrintX-{#AppVersion}-Windows-X64-Setup
SetupIconFile={#Root}\NiimPrintX\ui\assets\icon.ico
UninstallDisplayIcon={app}\NiimPrintX.exe
LicenseFile={#Root}\LICENSE
Compression=lzma2/max
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes

[Tasks]
Name: "desktopicon"; Description: "{cm:CreateDesktopIcon}"; GroupDescription: "{cm:AdditionalIcons}"; Flags: unchecked

[Files]
; GUI at the top level, the CLI in its own folder: both carry an _internal folder
Source: "{#Root}\release\NiimPrintX-App\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "{#Root}\release\NiimPrintX-Cli\*"; DestDir: "{app}\cli"; Flags: ignoreversion recursesubdirs createallsubdirs

[InstallDelete]
; drop files of a previous version that this one no longer ships
Type: filesandordirs; Name: "{app}\_internal"
Type: filesandordirs; Name: "{app}\cli\_internal"

[Icons]
Name: "{group}\NiimPrintX"; Filename: "{app}\NiimPrintX.exe"
Name: "{group}\{cm:UninstallProgram,NiimPrintX}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\NiimPrintX"; Filename: "{app}\NiimPrintX.exe"; Tasks: desktopicon

[Run]
Filename: "{app}\NiimPrintX.exe"; Description: "{cm:LaunchProgram,NiimPrintX}"; Flags: nowait postinstall skipifsilent
