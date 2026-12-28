; Copyright 2026 Sven Danil Borodun (EduBotics). All rights reserved.
;
; Proprietary and confidential. Licensed under the EduBotics End-User
; Licence Agreement; see LICENSE at the repository root.
;
; The native app's installer (spec C, C7-01). build.ps1 compiles it twice: for one account, without an administrator
; (EduBotics_Setup_User.exe), and for every account of a PC (EduBotics_Setup_Machine.exe). It gives
;
;   App       the built app, app-<version>\          Launcher   EduBotics.exe
;   Machine   given, or it is the one for an account   Signed     given when signing is on: „edubotics“ is then the tool
;   Output    where the installer goes               HandedOn   the folder of handed_on.iss: names and German
;   Fast      given for a test's: packed badly and quickly
;   InnoSetup the version of the compiler innosetup.pin names            NeedsMB    what the app takes on a disk
;
; What it does, in this order, and why an installation that is cut off anywhere leaves the old version starting:
;
;   1. the new version is unpacked into a folder of its own beside the others. Never into the one that starts, also when it is the
;      same version once more: then it is app-<version>b, and the next time app-<version> again
;   2. the sandbox's folder gets the container's entry (edubotics_sandbox.win_acl), and for a PC the robot's common folder its access
;      list (edubotics_proc.kit_calib)
;   3. the new version tests itself on this PC (edubotics_host.selftest), and where it fails it goes again, and says why
;   4. EduBotics.exe and then current.txt are replaced, each in one step: from here on the new version starts
;   5. every other version goes but the one before, unless something of it runs. The next installation begins with taking that away, so
;      two versions lie on the disk at the most
;
; Nothing of a running app is ever replaced, so nobody has to close it. To go back by hand: write the other folder's name, without
; „app-“, into current.txt.
;
; Exit codes: Inno Setup's own; 7 when it refuses before it begins; 10 when the new version does not work on this PC.

#if DecodeVer(VER, 3) != InnoSetup
  #pragma error "This is Inno Setup " + DecodeVer(VER, 3) + ", and innosetup.pin names " + InnoSetup
#endif
#include HandedOn + "\handed_on.iss"
#define Id "{AC613CC6-06D4-4FAE-8F42-92EF4F5FDE42}"
#define UninstallKey "SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\" + Id + "_is1"
#define PlaceInAProfile "AppData\Local\Programs\EduBotics Station"

[Setup]
AppId={{#Id}
AppName={#APP_NAME}
AppVersion={#APP_VERSION}
AppVerName={#APP_NAME} {#APP_VERSION}
AppPublisher=EduBotics
AppCopyright=© 2025–2026 [Anbieter – wird nach Klärung der Rechtsform ergänzt] (EduBotics)
VersionInfoVersion={#APP_VERSION}
UninstallDisplayName={#APP_NAME}
UninstallDisplayIcon={app}\EduBotics.exe
DefaultDirName={autopf}\EduBotics Station
DisableDirPage=yes
DisableProgramGroupPage=yes
OutputDir={#Output}
#ifdef Machine
OutputBaseFilename=EduBotics_Setup_Machine
PrivilegesRequired=admin
#else
OutputBaseFilename=EduBotics_Setup_User
PrivilegesRequired=lowest
#endif
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
MinVersion=10.0.19041
#ifdef Fast
Compression=zip/1
#else
Compression=lzma2/max
SolidCompression=yes
LZMAUseSeparateProcess=yes
LZMANumBlockThreads=4
#endif
WizardStyle=modern
SetupIconFile={#App}\host\EduBotics.ico
LicenseFile={#App}\licences\LICENSE.txt
SetupLogging=yes
TimeStampsInUTC=yes
; Two setups at once would write into one folder, and each would take the other for a lesson that runs.
SetupMutex=EduBoticsStationSetup,Global\EduBoticsStationSetup
; The app closes through the app, and nobody has to (see above). The Restart Manager would end a lesson.
CloseApplications=no
RestartApplications=no
RestartIfNeededByRun=no
#ifdef Signed
SignTool=edubotics
SignedUninstaller=yes
#endif

[Languages]
Name: "german"; MessagesFile: "compiler:Languages\German.isl"

[Files]
; Not in the uninstaller's list: it would grow by fifteen thousand files with every update. [UninstallDelete] has the folders.
Source: "{#App}\*"; DestDir: "{app}\app-{code:NewName}"; Flags: ignoreversion recursesubdirs uninsneveruninstall
Source: "{#Launcher}"; DestDir: "{app}"; DestName: "EduBotics.new.exe"; Flags: ignoreversion uninsneveruninstall

[Icons]
Name: "{autodesktop}\{#APP_NAME}"; Filename: "{app}\EduBotics.exe"; AppUserModelID: "{#APP_ID}"
Name: "{autoprograms}\{#APP_NAME}"; Filename: "{app}\EduBotics.exe"; AppUserModelID: "{#APP_ID}"
#ifdef Machine
Name: "{autoprograms}\{#APP_NAME} prüfen"; Filename: "{app}\EduBotics.exe"; Parameters: "--pruefen"
#endif

#ifdef Machine
[Registry]
; Only the IT updates an app under Program Files (edubotics_station/policy.py takes it so whatever stands here): this says it to the IT. What
; the IT wrote there itself stays at the uninstall.
Root: HKLM; Subkey: "{#POLICY_KEY}"; ValueType: string; ValueName: "UpdateMode"; ValueData: "managed"; Flags: uninsdeletevalue uninsdeletekeyifempty
#endif

[Run]
Filename: "{app}\EduBotics.exe"; Description: "{#APP_NAME} starten"; Flags: nowait postinstall skipifsilent; Check: ItWorks

[UninstallDelete]
Type: filesandordirs; Name: "{app}\app-*"
Type: files; Name: "{app}\EduBotics*.exe"
Type: files; Name: "{app}\current*.txt"
Type: dirifempty; Name: "{app}"

[Code]
const
  EXIT_DOES_NOT_WORK = 10;
  GENERIC_WRITE = $40000000;
  CREATE_ALWAYS = 2;
  REPLACE_AND_WAIT = $9;                { MOVEFILE_REPLACE_EXISTING, MOVEFILE_WRITE_THROUGH }

var
  Old, NewFolder: String;               { the version that starts and the new one, without „app-“ }
  WasHere, KitWasThere, Works: Boolean;
  Reason: String;

function CreateFile(Name: String; Access, Share, Security, Disposition, Flags: DWORD; Template: THandle): THandle;
  external 'CreateFileW@kernel32.dll stdcall';
{ Integer, not BOOL: Pascal Script lets none of Windows' BOOLs meet a Boolean of its own. }
function WriteFile(Target: THandle; Data: AnsiString; Size: DWORD; var Written: DWORD; Overlapped: DWORD): Integer;
  external 'WriteFile@kernel32.dll stdcall';
function FlushFileBuffers(Target: THandle): Integer;
  external 'FlushFileBuffers@kernel32.dll stdcall';
function CloseHandle(Target: THandle): Integer;
  external 'CloseHandle@kernel32.dll stdcall';
function MoveFileEx(Before, After: String; Flags: DWORD): Integer;
  external 'MoveFileExW@kernel32.dll stdcall';

{ ── what is there ── }

function NewName(Param: String): String;
begin
  Result := NewFolder;
end;

function ItWorks: Boolean;
begin
  Result := Works;
end;

{ False: the line is there, and nobody can read it now. That is another answer than no line: whoever took it for one would delete the
  version that starts. }
function ReadCurrent(var Name: String): Boolean;
var
  Lines: TArrayOfString;
begin
  Name := '';
  Result := not FileExists(ExpandConstant('{app}\current.txt'));
  if Result then
    exit;
  Result := LoadStringsFromFile(ExpandConstant('{app}\current.txt'), Lines);
  if Result and (GetArrayLength(Lines) > 0) then
    Name := Trim(Lines[0]);
end;

{ Windows lets nobody write into a program that runs, in whatever session. }
function Runs(Name: String): Boolean;
var
  Programs: TArrayOfString;
  Number: Integer;
  Stream: TFileStream;
begin
  Result := False;
  Programs := ['python\pythonw.exe', 'python\python.exe', 'python-capture\python.exe'];
  for Number := 0 to GetArrayLength(Programs) - 1 do
    if FileExists(ExpandConstant('{app}\app-') + Name + '\' + Programs[Number]) then
      try
        Stream := TFileStream.Create(ExpandConstant('{app}\app-') + Name + '\' + Programs[Number], fmOpenReadWrite);
        Stream.Free;
      except
        Log(Programs[Number] + ' of ' + Name + ': ' + GetExceptionMessage);
        Result := True;
      end;
end;

{ Every version but the two that are named. }
function Others(Keep, KeepToo: String): TArrayOfString;
var
  Found: TFindRec;
  Name: String;
begin
  SetArrayLength(Result, 0);
  if FindFirst(ExpandConstant('{app}\app-*'), Found) then
    try
      repeat
        Name := Copy(Found.Name, 5, Length(Found.Name));
        if (Found.Attributes and FILE_ATTRIBUTE_DIRECTORY <> 0) and (Name <> Keep) and (Name <> KeepToo) then begin
          SetArrayLength(Result, GetArrayLength(Result) + 1);
          Result[GetArrayLength(Result) - 1] := Name;
        end;
      until not FindNext(Found);
    finally
      FindClose(Found);
    end;
end;

function OneRuns(Names: TArrayOfString): Boolean;
var
  Number: Integer;
begin
  Result := False;
  for Number := 0 to GetArrayLength(Names) - 1 do
    Result := Result or Runs(Names[Number]);
end;

{ But those that run: they go the next time. }
procedure DeleteVersions(Names: TArrayOfString);
var
  Number: Integer;
begin
  for Number := 0 to GetArrayLength(Names) - 1 do
    if not Runs(Names[Number]) then
      DelTree(ExpandConstant('{app}\app-') + Names[Number], True, True, True);
end;

{ ── before anything is written ── }

#ifndef Signed
function SmartAppControlMayStopIt: Boolean;
var
  State: Cardinal;
begin
  Result := RegQueryDWordValue(HKLM64, 'SYSTEM\CurrentControlSet\Control\CI\Policy', 'VerifiedAndReputablePolicyState', State)
    and ((State = 1) or (State = 2));
end;
#endif

#ifdef Machine
{ Where the accounts of this PC have it, a line each. A computer room keeps an account of everybody: a box with all of them would be higher
  than the screen, and its button outside. }
function OfTheAccounts(Name, NotThis: String): String;
var
  Found: TFindRec;
  Profiles, Path: String;
  Number: Integer;
begin
  Result := '';
  Number := 0;
  Profiles := ExtractFileDir(ExpandConstant('{%PUBLIC}'));
  if FindFirst(Profiles + '\*', Found) then
    try
      repeat
        Path := Profiles + '\' + Found.Name + '\' + Name;
        if FileOrDirExists(Path) and (CompareText(Path, NotThis) <> 0) then begin
          Number := Number + 1;
          if Number <= 10 then
            Result := Result + #13#10 + Path;
        end;
      until not FindNext(Found);
    finally
      FindClose(Found);
    end;
  if Number > 10 then
    Result := Result + #13#10 + '{#AND_MORE_DE} ' + IntToStr(Number - 10);
end;

function KitRoot: String;
begin
  Result := ExpandConstant('{commonappdata}\{#DATA_FOLDER}');
end;
#endif

#ifndef Machine
{ „Als Administrator ausführen“ with the IT's password: the IT's account gets it, and the teacher finds no icon. }
function InitializeSetup: Boolean;
begin
  Result := True;
  if IsAdmin and not WizardSilent then
    Result := MsgBox('{#AS_ADMIN_DE}' + #13#10#13#10 + GetUserNameString + #13#10#13#10 + '{#GO_ON_DE}', mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES;
end;
#endif

function PrepareToInstall(var NeedsRestart: Boolean): String;
var
  Name: String;
  Free, Total: Int64;
  Tries: Integer;
begin
  Result := '';
#ifndef Signed
  if SmartAppControlMayStopIt then begin
    Result := '{#SAC_BLOCKS_PILOT_DE}';
    exit;
  end;
#endif
#ifdef Machine
  if OfTheAccounts('{#PlaceInAProfile}\current.txt', '') <> '' then
    if SuppressibleMsgBox('{#FOR_ONE_IS_THERE_DE}', mbConfirmation, MB_YESNO, IDYES) <> IDYES then begin
      Result := '{#APP_NAME} {#NOT_INSTALLED_DE}.';
      exit;
    end;
  KitWasThere := DirExists(KitRoot);
#else
  if RegKeyExists(HKLM64, '{#UninstallKey}') then begin
    Result := '{#FOR_ALL_IS_THERE_DE}';
    exit;
  end;
  if Pos(Lowercase(ExpandConstant('{win}') + '\'), Lowercase(ExpandConstant('{localappdata}'))) = 1 then begin
    Result := '{#NO_PERSON_DE}';        { SYSTEM and Windows' other accounts for services: nobody would ever see the icon }
    exit;
  end;
#endif
  Tries := 0;
  while not ReadCurrent(Old) do begin   { a scanner or a backup has it, for a moment }
    Tries := Tries + 1;
    if Tries > 50 then begin
      Result := '{#IN_USE_DE}';
      exit;
    end;
    Sleep(100);
  end;
  WasHere := (Old <> '') or FileExists(ExpandConstant('{app}\EduBotics.exe'));          { both come only behind a self-test that was passed }
  Name := '{#APP_VERSION}';
  if Old = Name then
    Name := Name + 'b';
  { What an installation left that was cut off, or the version before this one, which a lesson may still run on. }
  if Runs(Name) or not DelTree(ExpandConstant('{app}\app-') + Name, True, True, True) and DirExists(ExpandConstant('{app}\app-') + Name) then
    Result := '{#RUNS_DE}'
  else begin
    if Old <> '' then
      DeleteVersions(Others(Old, Name));
    if GetSpaceOnDisk64(ExtractFileDrive(ExpandConstant('{app}')) + '\', Free, Total) and (Free div 1048576 < {#NeedsMB}) then
      Result := '{#NO_ROOM_DE} {#NeedsMB}. {#FREE_ROOM_DE} ' + IntToStr(Free div 1048576) + '.'
    else
      NewFolder := Name;                { from here on it is ours, and DeinitializeSetup may take it away }
  end;
end;

{ ── after everything is unpacked ── }

procedure Status(Text: String);
begin
  WizardForm.StatusLabel.Caption := Text;
  WizardForm.FilenameLabel.Caption := '';
  WizardForm.ProgressGauge.Style := npbstMarquee;
end;

{ Runs a module of the new version; Last: the last line it wrote, which is the German sentence for whoever installs. }
function RunNew(ModuleAndMore: String; var Last: String): Boolean;
var
  Code, Number: Integer;
  Output: TExecOutput;
begin
  Last := '';
  Code := -1;
  try
    Result := ExecAndCaptureOutput(ExpandConstant('{app}\app-') + NewFolder + '\python\python.exe', '-X utf8 -I -m ' + ModuleAndMore, ExpandConstant('{sys}'),
      SW_SHOWNORMAL, ewWaitUntilTerminated, Code, Output);
  except
    Result := False;
    Log(GetExceptionMessage);
  end;
  for Number := 0 to GetArrayLength(Output.StdOut) - 1 do
    Log(Output.StdOut[Number]);
  for Number := 0 to GetArrayLength(Output.StdErr) - 1 do
    Log(Output.StdErr[Number]);
  Log(ModuleAndMore + ': ' + IntToStr(Code));
  if not Result then begin
    if (Code = 1260) or (Code = 4551) then             { Exec: Windows' error when the program did not start }
      Last := '{#POLICY_BLOCK_DE}'
    else
      Last := '{#NOT_STARTED_DE}';
    exit;
  end;
  Result := Code = 0;
  if GetArrayLength(Output.StdOut) > 0 then
    Last := Output.StdOut[GetArrayLength(Output.StdOut) - 1];
  if not Result and (GetArrayLength(Output.StdErr) > 0) and (Last = '') then
    Last := Output.StdErr[GetArrayLength(Output.StdErr) - 1];
end;

function Moved(Before, After: String): Boolean;
begin
  Result := MoveFileEx(Before, After, REPLACE_AND_WAIT) <> 0;
  if not Result then
    Log(Before + ' does not become ' + After + ': ' + SysErrorMessage(DLLGetLastError));
end;

{ In one step, and on the disk before it counts: after a power cut there is the old line or the new one, never half of one. }
function WriteCurrent(Name: String): Boolean;
var
  Target: THandle;
  Line: AnsiString;
  Written: DWORD;
  Beside: String;
  Tries: Integer;
begin
  Beside := ExpandConstant('{app}\current.new.txt');
  Line := AnsiString(Name) + #13#10;
  Target := CreateFile(Beside, GENERIC_WRITE, 0, 0, CREATE_ALWAYS, 0, 0);
  Result := Target <> THandle(-1);
  if not Result then
    exit;
  Result := WriteFile(Target, Line, Length(Line), Written, 0) <> 0;
  Result := Result and (Written = DWORD(Length(Line))) and (FlushFileBuffers(Target) <> 0);
  CloseHandle(Target);
  for Tries := 1 to 50 do
    if Result and FileExists(Beside) and not Moved(Beside, ExpandConstant('{app}\current.txt')) then
      Sleep(100);
  Result := Result and not FileExists(Beside);
end;

{ A program that runs cannot be replaced, but it can get another name, and goes at the next installation at which it does not run any more. }
function ReplaceLauncher: Boolean;
var
  There, Beside, Aside: String;
  Number: Integer;
begin
  There := ExpandConstant('{app}\EduBotics.exe');
  Beside := ExpandConstant('{app}\EduBotics.new.exe');
  DelTree(ExpandConstant('{app}\EduBotics.old*.exe'), False, True, False);
  Number := 0;
  repeat
    Number := Number + 1;
    Aside := ExpandConstant('{app}\EduBotics.old') + IntToStr(Number) + '.exe';
  until not FileExists(Aside);
  Result := Moved(Beside, There);
  if not Result and Moved(There, Aside) then begin
    Result := Moved(Beside, There);
    if not Result then
      Moved(Aside, There);
  end;
end;

function MakeItTheOne: Boolean;
begin
  Result := False;
  Status('{#PREPARING_DE}');
#ifdef Machine
  if not RunNew('edubotics_proc.kit_calib --apply-installer-acl "' + KitRoot + '\kit"', Reason) then
    exit;
#endif
  RunNew('edubotics_sandbox.win_acl --grant-runtime "' + ExpandConstant('{app}\app-') + NewFolder + '\sandbox"', Reason);     { without it Python and Java do not start: the self-test says so, and the app works }
  Status('{#CHECKING_DE}');
  if not RunNew('edubotics_host.selftest', Reason) then
    exit;
  Reason := '{#NOT_STARTED_DE}';
  if not ReplaceLauncher or not WriteCurrent(NewFolder) then
    exit;
  Result := True;
  DeleteVersions(Others(NewFolder, Old));
end;

procedure CurStepChanged(CurStep: TSetupStep);
begin
  if CurStep = ssPostInstall then
    Works := MakeItTheOne;
end;

procedure CurPageChanged(CurPageID: Integer);
begin
  if (CurPageID = wpFinished) and not Works then begin
    WizardForm.FinishedHeadingLabel.Caption := '{#APP_NAME} {#NOT_INSTALLED_DE}';
    WizardForm.FinishedLabel.Height := ScaleY(220);
    WizardForm.FinishedLabel.Caption := Reason;
    if (Old <> '') and FileExists(ExpandConstant('{app}\EduBotics.exe')) then
      WizardForm.FinishedLabel.Caption := Reason + #13#10#13#10 + '{#OLD_ONE_STAYS_DE}';
  end;
end;

function GetCustomSetupExitCode: Integer;
begin
  Result := 0;
  if not Works then
    Result := EXIT_DOES_NOT_WORK;
end;

{ Whatever ended it, a version that is not the one that starts leaves nothing behind, and the one that starts is never touched. }
procedure DeinitializeSetup;
var
  Code: Integer;
  Now: String;
begin
  if Works or (NewFolder = '') then
    exit;
  if WasHere and (Old <> '') then
    RegWriteStringValue(HKA, '{#UninstallKey}', 'DisplayVersion', Old);
  if not ReadCurrent(Now) or (Now = NewFolder) then
    exit;                               { whatever went wrong: the folder may be the one that starts }
  if not WasHere then begin
    if FileExists(ExpandConstant('{uninstallexe}')) then begin
      Exec(ExpandConstant('{uninstallexe}'), '/VERYSILENT /SUPPRESSMSGBOXES /NORESTART', '', SW_HIDE, ewWaitUntilTerminated, Code);
      for Code := 1 to 300 do           { it goes on in a copy of itself, and its own file is the last to go }
        if FileExists(ExpandConstant('{uninstallexe}')) then
          Sleep(100);
    end;
#ifdef Machine
    if not KitWasThere then
      DelTree(KitRoot, True, True, True);
#endif
  end;
  DelTree(ExpandConstant('{app}\app-') + NewFolder, True, True, True);
  DeleteFile(ExpandConstant('{app}\EduBotics.new.exe'));
  RemoveDir(ExpandConstant('{app}'));
end;

{ ── the end ── }

function InitializeUninstall: Boolean;
begin
  Result := not OneRuns(Others('', ''));
  if not Result then begin
    Log('{#RUNS_DE}');
    if not UninstallSilent then
      MsgBox('{#RUNS_DE}', mbError, MB_OK);
  end;
end;

{ A silent one is a program of the IT (Windows' own QuietUninstallString): nobody is there to ask, a box would hang, and everything stays. }
procedure Ask(Question, Folder: String);
begin
  if UninstallSilent or not DirExists(Folder) then
    exit;
  if MsgBox(Question + #13#10#13#10 + Folder, mbConfirmation, MB_YESNO or MB_DEFBUTTON2) = IDYES then
    if not DelTree(Folder, True, True, True) then
      MsgBox('{#NOT_ALL_DELETED_DE}' + #13#10#13#10 + Folder, mbInformation, MB_OK);
end;

procedure CurUninstallStepChanged(CurUninstallStep: TUninstallStep);
var
  Own, Chosen, Stays: String;
begin
  if (CurUninstallStep <> usPostUninstall) or UninstallSilent then
    exit;
  Own := ExpandConstant('{localappdata}\{#DATA_FOLDER}');
  Stays := '';
  if RegQueryStringValue(HKLM64, '{#POLICY_KEY}', 'DataRoot', Chosen) and (Trim(Chosen) <> '') then
    Stays := #13#10 + Chosen            { where the IT has put the recordings they are the IT's to delete }
  else
    Ask('{#DELETE_DATA_DE}', Own);
#ifdef Machine
  Ask('{#DELETE_KIT_DE}', KitRoot);
  if DirExists(Own) then
    Stays := Stays + #13#10 + Own;
  Stays := Stays + OfTheAccounts('AppData\Local\{#DATA_FOLDER}', Own);
#else
  if (Stays <> '') and DirExists(Own) then
    Stays := Stays + #13#10 + Own;
#endif
  if Stays <> '' then
    MsgBox('{#THESE_STAY_DE}' + #13#10 + Stays, mbInformation, MB_OK);
end;
