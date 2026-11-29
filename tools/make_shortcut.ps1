# Creates (or refreshes) the "資料検索" shortcut INSIDE this app folder. Nothing is written anywhere else.
# The launcher (.bat) runs this every time, so the shortcut is repaired automatically if the folder was moved.
# Copy the shortcut to wherever you want it (desktop, taskbar, ...); the copy keeps working as long as the folder stays.
# The app is NOT started here: it starts when the person double-clicks the shortcut. (-Quiet: no message, for tests)
param([switch]$Quiet)
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot                       # the folder that contains "tools"
$lnk = Join-Path $root "資料検索.lnk"
if (-not (Test-Path (Join-Path $root "python\pythonw.exe"))) {    # got from GitHub, not set up yet
    if (-not $Quiet) {
        try {
            Add-Type -AssemblyName System.Windows.Forms
            [void][System.Windows.Forms.MessageBox]::Show(
                "まだセットアップされていません。" + [Environment]::NewLine + [Environment]::NewLine +
                "先に、このフォルダの「セットアップ.bat」をダブルクリックしてください（Python と検索用モデルを、このフォルダの中に入れます。約3GBのダウンロードです）。",
                "資料検索", "OK", "Warning")
        } catch { }
    }
    exit 1
}
$ws = New-Object -ComObject WScript.Shell
$s = $ws.CreateShortcut($lnk)
$s.TargetPath = Join-Path $root "python\pythonw.exe"           # no console window
$s.Arguments = '-I -X utf8 "' + (Join-Path $root "run.pyw") + '"'
$s.WorkingDirectory = $root
$s.IconLocation = (Join-Path $root "icon.ico") + ",0"
$s.Description = "資料検索を起動"
$s.Save()

if (-not $Quiet) {
    try {
        Add-Type -AssemblyName System.Windows.Forms
        [void][System.Windows.Forms.MessageBox]::Show(
            "このフォルダの中に、「資料検索」のショートカットを作りました。" + [Environment]::NewLine + [Environment]::NewLine +
            "次の手順:" + [Environment]::NewLine +
            "1. そのショートカットを、デスクトップなど、使いやすい場所にコピーします。" + [Environment]::NewLine +
            "2. ショートカットをダブルクリックすると、起動します。" + [Environment]::NewLine + [Environment]::NewLine +
            "（このソフトは、フォルダの外には、何も作りません。）",
            "資料検索", "OK", "Information")
    } catch { }
}
