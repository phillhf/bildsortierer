; Bildsortierer – grafisches Setup und Deinstallation (Inno Setup 6)
; Bauen: installer\build.ps1   (baut erst dist\Bildsortierer mit PyInstaller, dann dieses Setup)
;
; Ohne Administratorrechte. Einstellungen liegen unter %LOCALAPPDATA%\Bildsortierer.
; Stilles Setup:  Bildsortierer-Setup-x.y.z.exe /VERYSILENT [/DIR="D:\Bildsortierer"] [/TASKS="desktopicon"]
;   [/RESTARTAPP=1 (danach wieder starten, so ruft es die Update-Funktion auf)]

#ifndef AppVersion
  #define AppVersion "0.0.0"
#endif
#define Guid "2D56647B-BC15-44A3-A6BD-5684DBA47EA7"

[Setup]
AppId={{{#Guid}}
AppName=Bildsortierer
AppVersion={#AppVersion}
AppVerName=Bildsortierer {#AppVersion}
AppPublisher=phillhf
AppPublisherURL=https://github.com/phillhf/bildsortierer
AppSupportURL=https://github.com/phillhf/bildsortierer/issues
AppUpdatesURL=https://github.com/phillhf/bildsortierer/releases
VersionInfoVersion={#AppVersion}
VersionInfoDescription=Bildsortierer Setup
DefaultDirName=C:\Tools\Bildsortierer
AppendDefaultDirName=no
DirExistsWarning=auto
UsePreviousAppDir=yes
UsePreviousTasks=yes
DisableProgramGroupPage=yes
DisableWelcomePage=no
PrivilegesRequired=lowest
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist
OutputBaseFilename=Bildsortierer-Setup-{#AppVersion}
SetupIconFile=app.ico
WizardStyle=modern
UninstallDisplayName=Bildsortierer
UninstallDisplayIcon={app}\Bildsortierer.exe
Compression=lzma2/max
SolidCompression=yes
CloseApplications=yes
RestartApplications=no
ShowLanguageDialog=auto

[Languages]
Name: "de"; MessagesFile: "compiler:Languages\German.isl"
Name: "en"; MessagesFile: "compiler:Default.isl"

[CustomMessages]
de.Welcome=Dieses Setup installiert Bildsortierer {#AppVersion}.%n%nBildsortierer durchsucht einen Ordner, erkennt bei Bildern und Videos am Inhalt, was Vorschau und was Original ist, und setzt ein Präfix vor den Dateinamen.%n%nEs werden keine Administratorrechte benötigt.
en.Welcome=This setup installs Bildsortierer {#AppVersion}.%n%nBildsortierer searches a folder, tells previews from originals by their content, for pictures and videos, and puts a prefix in front of the file name. The program itself is in German.%n%nNo administrator rights are required.
de.WelcomeUpdate=Bildsortierer %1 ist bereits installiert in%n%2%n%nDas Setup spielt Version {#AppVersion} ein. Deine Einstellungen bleiben erhalten.
en.WelcomeUpdate=Bildsortierer %1 is already installed in%n%2%n%nThis setup installs version {#AppVersion}. Your settings are kept.
de.BadDir=Bitte einen Unterordner auf einer lokalen Festplatte wählen, z. B. C:\Tools\Bildsortierer.
en.BadDir=Please choose a subfolder on a local drive, e.g. C:\Tools\Bildsortierer.
de.DesktopIcon=Verknüpfung auf dem Desktop anlegen
en.DesktopIcon=Create a desktop shortcut
de.Uninstall=Bildsortierer deinstallieren
en.Uninstall=Uninstall Bildsortierer
de.LaunchNow=Bildsortierer jetzt starten
en.LaunchNow=Start Bildsortierer now
de.DeleteData=Sollen auch die Einstellungen (zuletzt benutzter Ordner und Präfixe) gelöscht werden?%n%nOrdner: %1%n%nDeine Bilder und Videos und die Umbenennungs-Protokolle in den Bilderordnern werden in keinem Fall angefasst.
en.DeleteData=Should the settings (last folder and prefixes) be deleted as well?%n%nFolder: %1%n%nYour pictures and videos and the rename logs in the picture folders are never touched.

[Tasks]
Name: "desktopicon"; Description: "{cm:DesktopIcon}"

[InstallDelete]
; Ein Update ersetzt die komplette Python-Laufzeit – alte Dateien nicht liegen lassen
Type: filesandordirs; Name: "{app}\_internal"

[Files]
Source: "..\dist\Bildsortierer\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{autoprograms}\Bildsortierer\Bildsortierer"; Filename: "{app}\Bildsortierer.exe"; WorkingDir: "{app}"
Name: "{autoprograms}\Bildsortierer\{cm:Uninstall}"; Filename: "{uninstallexe}"
Name: "{autodesktop}\Bildsortierer"; Filename: "{app}\Bildsortierer.exe"; WorkingDir: "{app}"; Tasks: desktopicon

[Run]
Filename: "{app}\Bildsortierer.exe"; WorkingDir: "{app}"; Description: "{cm:LaunchNow}"; Flags: postinstall nowait skipifsilent
Filename: "{app}\Bildsortierer.exe"; WorkingDir: "{app}"; Flags: nowait; Check: RestartAfterUpdate

[UninstallDelete]
Type: dirifempty; Name: "{app}"

[Code]
var
  OldVersion, OldDir: String;
  DeleteData: Boolean;

function InitializeSetup(): Boolean;
var
  Key: String;
begin
  Key := 'Software\Microsoft\Windows\CurrentVersion\Uninstall\{' + '{#Guid}' + '}_is1';
  RegQueryStringValue(HKCU, Key, 'DisplayVersion', OldVersion);
  RegQueryStringValue(HKCU, Key, 'InstallLocation', OldDir);
  Result := True;
end;

function RestartAfterUpdate(): Boolean;
begin
  Result := WizardSilent() and (ExpandConstant('{param:RESTARTAPP|0}') = '1');
end;

function PrepareToInstall(var NeedsRestart: Boolean): String;
begin
  // Beim Update aus dem Programm heraus: ihm Zeit lassen, sich zu beenden
  if RestartAfterUpdate() then Sleep(2000);
  Result := '';
end;

procedure InitializeWizard;
begin
  if OldVersion <> '' then
    WizardForm.WelcomeLabel2.Caption := FmtMessage(CustomMessage('WelcomeUpdate'), [OldVersion, RemoveBackslashUnlessRoot(OldDir)])
  else
    WizardForm.WelcomeLabel2.Caption := CustomMessage('Welcome');
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  // Bei einem Update bleibt der Ordner
  Result := (PageID = wpSelectDir) and (OldVersion <> '');
end;

function NextButtonClick(CurPageID: Integer): Boolean;
var
  D: String;
begin
  Result := True;
  if CurPageID = wpSelectDir then
  begin
    D := WizardForm.DirEdit.Text;
    if (Copy(D, 1, 2) = '\\') or (Length(D) <= 3) then
    begin
      MsgBox(CustomMessage('BadDir'), mbError, MB_OK);
      Result := False;
    end;
  end;
end;

function InitializeUninstall(): Boolean;
begin
  Result := True;
  DeleteData := False;
  if not UninstallSilent() then
    DeleteData := MsgBox(FmtMessage(CustomMessage('DeleteData'), [ExpandConstant('{localappdata}\Bildsortierer')]),
      mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
begin
  if (CurUninstallStep = usPostUninstall) and DeleteData then
  begin
    DeleteFile(ExpandConstant('{localappdata}\Bildsortierer\einstellungen.json'));
    RemoveDir(ExpandConstant('{localappdata}\Bildsortierer'));
  end;
end;
