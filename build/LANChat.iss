#define AppName "局域网聊天室"
#ifndef AppVersion
#define AppVersion GetEnv("LAN_CHAT_VERSION")
#endif
#define AppPublisher "LAN Chat"
#define AppExeName "LANChat.exe"

[Setup]
AppId={{594DD76E-5DC5-4E65-BFC7-937FF5DC67AF}
AppName={#AppName}
AppVersion={#AppVersion}
AppPublisher={#AppPublisher}
DefaultDirName={localappdata}\Programs\LANChat
DefaultGroupName={#AppName}
DisableProgramGroupPage=yes
OutputDir=..\dist
OutputBaseFilename=LANChat-{#AppVersion}-Setup-x64
SetupIconFile=..\assets\app-icon.ico
ArchitecturesInstallIn64BitMode=x64
PrivilegesRequired=lowest
UninstallDisplayIcon={app}\{#AppExeName}
Compression=lzma2
SolidCompression=yes
WizardStyle=modern

[Files]
Source: "..\dist\LANChat.exe"; DestDir: "{app}"; Flags: ignoreversion

[Icons]
Name: "{autoprograms}\{#AppName}"; Filename: "{app}\{#AppExeName}"
Name: "{autodesktop}\{#AppName}"; Filename: "{app}\{#AppExeName}"; Tasks: desktopicon

[Tasks]
Name: "desktopicon"; Description: "创建桌面快捷方式"; Flags: unchecked

