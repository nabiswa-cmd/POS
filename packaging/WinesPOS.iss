; Inno Setup 6 script. Build with packaging\build.ps1 (it runs PyInstaller first, which fills dist\WinesPOS).
#define AppName "Wines & Spirits POS"
#ifndef AppVersion
  #define AppVersion "1.0.0"
#endif
#define AppIconName "winespos-" + AppVersion + ".ico"

[Setup]
AppId={{B6D3A8F0-5C2E-4B1A-9E57-3F1D2A7C4E90}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppName}
DefaultDirName={autopf}\WinesPOS
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
PrivilegesRequired=admin
ArchitecturesAllowed=x64compatible
ArchitecturesInstallIn64BitMode=x64compatible
OutputDir=..\dist\installer
OutputBaseFilename=WinesPOS-Setup-{#AppVersion}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern
CloseApplications=yes
UninstallDisplayName={#AppName}
; The logo: installer file, setup wizard pictures, and the icon shown in Settings > Apps.
SetupIconFile=winespos.ico
UninstallDisplayIcon={app}\{#AppIconName}
WizardImageFile=wizard_large.bmp
WizardSmallImageFile=wizard_small.bmp

[Files]
Source: "..\dist\WinesPOS\*"; DestDir: "{app}"; Flags: ignoreversion recursesubdirs createallsubdirs
Source: "winespos.ico"; DestDir: "{app}"; DestName: "{#AppIconName}"; Flags: ignoreversion
Source: "post_install.ps1"; DestDir: "{app}\scripts"; Flags: ignoreversion
Source: "pre_uninstall.ps1"; DestDir: "{app}\scripts"; Flags: ignoreversion
Source: "verify_install.ps1"; DestDir: "{app}\scripts"; Flags: ignoreversion
Source: "prereqs\*"; DestDir: "{app}\prereqs"; Flags: ignoreversion skipifsourcedoesntexist

[Icons]
; All roles get all three shortcuts; server-side permissions decide which screens each user can access.
Name: "{commondesktop}\POS (Cashier)"; Filename: "{app}\WinesPOS.exe"; Parameters: "pos"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppIconName}"
Name: "{commondesktop}\Manager"; Filename: "{app}\WinesPOS.exe"; Parameters: "manager"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppIconName}"
Name: "{commondesktop}\Stock Receiving"; Filename: "{app}\WinesPOS.exe"; Parameters: "receiving"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppIconName}"
Name: "{group}\POS (Cashier)"; Filename: "{app}\WinesPOS.exe"; Parameters: "pos"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppIconName}"
Name: "{group}\Manager"; Filename: "{app}\WinesPOS.exe"; Parameters: "manager"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppIconName}"
Name: "{group}\Stock Receiving"; Filename: "{app}\WinesPOS.exe"; Parameters: "receiving"; WorkingDir: "{app}"; IconFilename: "{app}\{#AppIconName}"

[UninstallRun]
; Removes the server and backup tasks. The shop's data in C:\ProgramData\WinesPOS is deliberately left alone.
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -File ""{app}\scripts\pre_uninstall.ps1"""; Flags: runhidden; RunOnceId: "RemoveWinesPOSTasks"

[Code]
var
  RolePage: TInputOptionWizardPage;
  ShopPage: TInputQueryWizardPage;
  AccountPage: TInputQueryWizardPage;
  TillPage: TInputQueryWizardPage;
  PrinterPage: TInputQueryWizardPage;
  DevicePage: TWizardPage;
  PrinterTypeCombo: TNewComboBox;
  PrinterNameCombo: TNewComboBox;
  ScannerModeCombo: TNewComboBox;
  SyncPage: TInputQueryWizardPage;

procedure AddCombo(AParent: TWinControl; ACaption: String; ATop: Integer; var ACombo: TNewComboBox);
var
  LabelControl: TNewStaticText;
begin
  LabelControl := TNewStaticText.Create(WizardForm);
  LabelControl.Parent := AParent;
  LabelControl.Left := 0;
  LabelControl.Top := ScaleY(ATop);
  LabelControl.Width := AParent.ClientWidth;
  LabelControl.Caption := ACaption;

  ACombo := TNewComboBox.Create(WizardForm);
  ACombo.Parent := AParent;
  ACombo.Left := 0;
  ACombo.Top := ScaleY(ATop + 20);
  ACombo.Width := AParent.ClientWidth;
  ACombo.Height := ScaleY(25);
  ACombo.Style := csDropDownList;
end;

procedure LoadPrinterNames;
var
  PrinterFile, PowerShell, Arguments: String;
  Code, I: Integer;
  Names: TArrayOfString;
begin
  PrinterFile := ExpandConstant('{tmp}\winespos-printers.txt');
  DeleteFile(PrinterFile);
  PowerShell := ExpandConstant('{sys}\WindowsPowerShell\v1.0\powershell.exe');
  Arguments := '-NoProfile -Command "$p=Get-Printer -ErrorAction SilentlyContinue; ' +
    'if (!$p) {$p=Get-CimInstance Win32_Printer -ErrorAction SilentlyContinue}; ' +
    '$p | ForEach-Object {$_.Name} | Set-Content -LiteralPath ''' + PrinterFile + ''' -Encoding UTF8"';
  if Exec(PowerShell, Arguments, '', SW_HIDE, ewWaitUntilTerminated, Code) and (Code = 0) and LoadStringsFromFile(PrinterFile, Names) then
  begin
    for I := 0 to GetArrayLength(Names) - 1 do
      if Trim(Names[I]) <> '' then
        PrinterNameCombo.Items.Add(Trim(Names[I]));
  end;
  DeleteFile(PrinterFile);
end;

function SelectedPrinterType: String;
begin
  case PrinterTypeCombo.ItemIndex of
    1: Result := 'LABEL';
    2: Result := 'OFFICE';
  else
    Result := 'RECEIPT';
  end;
end;

function SelectedScannerMode: String;
begin
  case ScannerModeCombo.ItemIndex of
    1: Result := 'USB_ONLY';
    2: Result := 'CAMERA_ONLY';
    3: Result := 'NONE';
  else
    Result := 'USB_CAMERA';
  end;
end;

function SelectedPrinterName: String;
begin
  if PrinterNameCombo.ItemIndex >= 0 then
    Result := PrinterNameCombo.Items[PrinterNameCombo.ItemIndex]
  else
    Result := '';
end;

function IsServer: Boolean;
begin
  Result := RolePage.SelectedValueIndex = 0;
end;

procedure InitializeWizard;
begin
  RolePage := CreateInputOptionPage(wpSelectDir, 'What is this PC?', 'Choose the job of this computer',
    'Every shop has ONE server PC. A second till, if you have one, is a Till PC.', True, False);
  RolePage.Add('Shop server PC (holds the data; also used as Till 1)');
  RolePage.Add('Till PC (connects to the server PC over the shop network)');
  RolePage.SelectedValueIndex := 0;

  ShopPage := CreateInputQueryPage(RolePage.ID, 'Shop details', 'Server PC',
    'Leave the network address empty if the shop has only one till.');
  ShopPage.Add('Shop name:', False);
  ShopPage.Add('Manager login name (for example: owner):', False);
  ShopPage.Add('This PC''s address on the shop network (only if a second till will connect), for example 192.168.1.10:', False);

  AccountPage := CreateInputQueryPage(ShopPage.ID, 'Manager password', 'Server PC',
    'The manager password is not stored anywhere readable. Write it down and keep it safe.');
  AccountPage.Add('Manager password (at least 10 characters):', True);
  AccountPage.Add('Type it again:', True);
  AccountPage.Add('PostgreSQL "postgres" password (leave empty if setup should install PostgreSQL itself):', True);

  TillPage := CreateInputQueryPage(RolePage.ID, 'Server address', 'Till PC',
    'Type the shop server address: http://192.168.1.10:8000 locally, or https://pos.yourdomain.com online.');
  TillPage.Add('Server address:', False);
  TillPage.Values[0] := 'http://';

  PrinterPage := CreateInputQueryPage(TillPage.ID, 'Pair this till (optional)', 'Till PC',
    'For online printing, first generate a one-time pairing code in Manager > Printers & scanners. Leave blank to pair later.');
  PrinterPage.Add('One-time pairing code:', True);

  DevicePage := CreateCustomPage(PrinterPage.ID, 'Connected devices',
    'Choose the local printer and scanner mode. USB barcode scanners act as keyboard devices and are not listed as Windows printers.');
  AddCombo(DevicePage.Surface, 'Printer type:', 8, PrinterTypeCombo);
  PrinterTypeCombo.Items.Add('Receipt printer');
  PrinterTypeCombo.Items.Add('Label printer');
  PrinterTypeCombo.Items.Add('Office printer');
  PrinterTypeCombo.ItemIndex := 0;

  AddCombo(DevicePage.Surface, 'Installed Windows printer queue (optional):', 76, PrinterNameCombo);
  LoadPrinterNames;

  AddCombo(DevicePage.Surface, 'Barcode scanner:', 144, ScannerModeCombo);
  ScannerModeCombo.Items.Add('USB scanner and camera');
  ScannerModeCombo.Items.Add('USB scanner only');
  ScannerModeCombo.Items.Add('Camera scanner only');
  ScannerModeCombo.Items.Add('No scanner');
  ScannerModeCombo.ItemIndex := 0;

  SyncPage := CreateInputQueryPage(AccountPage.ID, 'Online server (optional)', 'Server PC',
    'Leave both empty for a fresh shop. If filled, the online backup replaces the active local shop data after validation. ' +
    'A pre-restore backup is made and the previous database and media are retained.');
  SyncPage.Add('Online server address, for example https://pos.devs.surf:', False);
  SyncPage.Add('Sync token (the same long text as on the online server):', True);
end;

function ShouldSkipPage(PageID: Integer): Boolean;
begin
  Result := False;
  if (PageID = ShopPage.ID) or (PageID = AccountPage.ID) then
    Result := not IsServer;
  if PageID = SyncPage.ID then
    Result := not IsServer;
  if PageID = TillPage.ID then
    Result := IsServer;
  if PageID = PrinterPage.ID then
    Result := IsServer;
  if PageID = DevicePage.ID then
    Result := IsServer;
end;

function HasQuote(S: String): Boolean;
begin
  Result := Pos('"', S) > 0;
end;

procedure PrepareSecretsFile(var SecretsPath: String);
var
  SecretsDir: String;
  Code: Integer;
begin
  SecretsDir := ExpandConstant('{commonappdata}\WinesPOS\config');
  if not ForceDirectories(SecretsDir) then
  begin
    MsgBox('Could not create the protected settings folder under ProgramData.', mbError, MB_OK);
    Abort;
  end;
  if (not Exec(ExpandConstant('{sys}\icacls.exe'), '"' + SecretsDir + '" /reset', '', SW_HIDE, ewWaitUntilTerminated, Code)) or (Code <> 0) then
  begin
    MsgBox('Could not prepare protected installer settings permissions.', mbError, MB_OK);
    Abort;
  end;
  if (not Exec(ExpandConstant('{sys}\icacls.exe'), '"' + SecretsDir + '" /inheritance:r', '', SW_HIDE, ewWaitUntilTerminated, Code)) or (Code <> 0) then
  begin
    MsgBox('Could not disable inherited installer settings permissions.', mbError, MB_OK);
    Abort;
  end;
  if (not Exec(ExpandConstant('{sys}\icacls.exe'),
      '"' + SecretsDir + '" /grant:r "*S-1-5-32-544:(OI)(CI)F" "*S-1-5-18:(OI)(CI)F"', '',
      SW_HIDE, ewWaitUntilTerminated, Code)) or (Code <> 0) then
  begin
    MsgBox('Could not restrict installer settings to Administrators and SYSTEM.', mbError, MB_OK);
    Abort;
  end;
  SecretsPath := SecretsDir + '\install-secrets.txt';
end;

function NextButtonClick(CurPageID: Integer): Boolean;
begin
  Result := True;
  if CurPageID = ShopPage.ID then
  begin
    if (Trim(ShopPage.Values[0]) = '') or (Trim(ShopPage.Values[1]) = '') then
    begin
      MsgBox('Please enter the shop name and the manager login name.', mbError, MB_OK);
      Result := False;
    end
    else if HasQuote(ShopPage.Values[0]) or HasQuote(ShopPage.Values[1]) or HasQuote(ShopPage.Values[2]) then
    begin
      MsgBox('Please do not use the " character.', mbError, MB_OK);
      Result := False;
    end;
  end;
  if CurPageID = AccountPage.ID then
  begin
    if Length(AccountPage.Values[0]) < 10 then
    begin
      MsgBox('The manager password must be at least 10 characters.', mbError, MB_OK);
      Result := False;
    end
    else if AccountPage.Values[0] <> AccountPage.Values[1] then
    begin
      MsgBox('The two passwords are not the same.', mbError, MB_OK);
      Result := False;
    end;
  end;
  if CurPageID = SyncPage.ID then
  begin
    if (Trim(SyncPage.Values[0]) <> '') or (Trim(SyncPage.Values[1]) <> '') then
    begin
      if (Pos('http', Trim(SyncPage.Values[0])) <> 1) or (Length(Trim(SyncPage.Values[1])) < 16) or
         HasQuote(SyncPage.Values[0]) or HasQuote(SyncPage.Values[1]) then
      begin
        MsgBox('Type the full online address (https://...) and the sync token, or leave both empty.', mbError, MB_OK);
        Result := False;
      end;
      if Result then
      begin
        if MsgBox('The online backup will replace the active local shop data. A pre-restore backup will be saved and ' +
                  'the previous database and media retained. Continue with the replacement?',
                  mbConfirmation, MB_YESNO) <> IDYES then
          Result := False;
      end;
    end;
  end;
  if CurPageID = TillPage.ID then
  begin
    if ((Pos('http://', Lowercase(TillPage.Values[0])) <> 1) and
        (Pos('https://', Lowercase(TillPage.Values[0])) <> 1)) or
       (Length(TillPage.Values[0]) < 12) or HasQuote(TillPage.Values[0]) then
    begin
      MsgBox('Type a full http:// or https:// address, for example http://192.168.1.10:8000 or https://pos.yourdomain.com',
             mbError, MB_OK);
      Result := False;
    end;
  end;
  if CurPageID = PrinterPage.ID then
  begin
    if Trim(PrinterPage.Values[0]) <> '' then
    begin
      if Pos('https://', Lowercase(Trim(TillPage.Values[0]))) <> 1 then
      begin
        MsgBox('The receipt-agent host requires the VPS https:// address.', mbError, MB_OK);
        Result := False;
      end
      else if Length(Trim(PrinterPage.Values[0])) <> 12 then
      begin
        MsgBox('The pairing code must be 12 characters. Generate a new code in Manager > Printers & scanners.', mbError, MB_OK);
        Result := False;
      end;
    end;
  end;
  if CurPageID = DevicePage.ID then
  begin
    if (Trim(PrinterPage.Values[0]) = '') and
       ((SelectedPrinterName <> '') or (PrinterTypeCombo.ItemIndex <> 0) or (ScannerModeCombo.ItemIndex <> 0)) then
    begin
      MsgBox('Enter a one-time pairing code to save these device settings to the online POS, or restore the default selections.', mbError, MB_OK);
      Result := False;
    end;
  end;
end;

procedure CurStepChanged(CurStep: TSetupStep);
var
  Args, SecretsPath: String;
  Code: Integer;
begin
  if CurStep <> ssPostInstall then
    exit;
  WizardForm.StatusLabel.Caption := 'Setting up the shop. This can take several minutes...';
  PrepareSecretsFile(SecretsPath);
  Args := '-NoProfile -ExecutionPolicy Bypass -File "' + ExpandConstant('{app}\scripts\post_install.ps1') +
          '" -AppDir "' + ExpandConstant('{app}') + '"';
  if IsServer then
  begin
    SaveStringToFile(SecretsPath, AccountPage.Values[0] + #13#10 + AccountPage.Values[2] + #13#10 + Trim(SyncPage.Values[1]) + #13#10, False);
    Args := Args + ' -Role server -ShopName "' + Trim(ShopPage.Values[0]) + '" -ManagerUser "' + Trim(ShopPage.Values[1]) +
            '" -SecretsFile "' + SecretsPath + '"';
    if Trim(ShopPage.Values[2]) <> '' then
      Args := Args + ' -LanHost "' + Trim(ShopPage.Values[2]) + '"';
    if Trim(SyncPage.Values[0]) <> '' then
      Args := Args + ' -SyncUrl "' + Trim(SyncPage.Values[0]) + '"';
  end
  else
  begin
    SaveStringToFile(SecretsPath, Trim(PrinterPage.Values[0]) + #13#10 + SelectedPrinterType + #13#10 +
      SelectedPrinterName + #13#10 + SelectedScannerMode + #13#10, False);
    Args := Args + ' -Role till -ServerUrl "' + Trim(TillPage.Values[0]) + '" -SecretsFile "' + SecretsPath + '"';
  end;
  if (not Exec('powershell.exe', Args, '', SW_HIDE, ewWaitUntilTerminated, Code)) or (Code <> 0) then
  begin
    MsgBox('The program was copied, but this PC could not be set up.' + #13#10 +
           'Details: C:\ProgramData\WinesPOS\logs\install.log' + #13#10 +
           'Setup will stop. Fix the problem, then run this installer again. Existing shop data is not deleted.', mbError, MB_OK);
    DeleteFile(SecretsPath);
    Abort;
  end;
  DeleteFile(SecretsPath);
end;
