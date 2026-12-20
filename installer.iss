[Setup]
AppName=HLS Sniffer GUI
AppVersion=0.3.0
DefaultDirName={autopf}\HLS Sniffer GUI
DefaultGroupName=HLS Sniffer GUI
OutputDir=D:\code\installer_output
OutputBaseFilename=HLS_Sniffer_Setup
Compression=lzma2
SolidCompression=yes
PrivilegesRequired=lowest

[Files]
Source: "D:\code\release_pack\video_downloader_gui.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "D:\code\release_pack\hls_native_host.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "D:\code\release_pack\yt-dlp.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "D:\code\release_pack\ffmpeg.exe"; DestDir: "{app}"; Flags: ignoreversion
Source: "D:\code\release_pack\extension\*"; DestDir: "{app}\extension"; Flags: ignoreversion recursesubdirs createallsubdirs

[Icons]
Name: "{group}\HLS Sniffer GUI"; Filename: "{app}\video_downloader_gui.exe"
Name: "{autodesktop}\HLS Sniffer GUI"; Filename: "{app}\video_downloader_gui.exe"

[Registry]
Root: HKCU; Subkey: "Software\Google\Chrome\NativeMessagingHosts\com.example.hls_launcher"; ValueType: string; ValueName: ""; ValueData: "{app}\com.example.hls_launcher.json"; Flags: uninsdeletekey

[Run]
Filename: "powershell.exe"; Parameters: "-NoProfile -ExecutionPolicy Bypass -Command ""$p = ('{app}\hls_native_host.exe').Replace('\','\\'); $json = '{{ ""name"": ""com.example.hls_launcher"", ""description"": ""HLS Launcher"", ""path"": ""' + $p + '"", ""type"": ""stdio"", ""allowed_origins"": [""chrome-extension://YOUR_EXTENSION_ID/""] }}'; Set-Content -Path '{app}\com.example.hls_launcher.json' -Value $json -Encoding UTF8"""; Flags: runhidden
