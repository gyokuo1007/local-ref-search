# Creates (or refreshes) the "Local Ref Search" shortcut INSIDE this app folder. The only thing ever written outside is a copy on the
# desktop, and only when the person answers "Yes" to the question at the end (-Desktop yes|no answers it without asking, for tests).
# The launcher (.bat) runs this every time, so the shortcut is repaired automatically if the folder was moved.
# Copy the shortcut to wherever you want it (desktop, taskbar, ...); the copy keeps working as long as the folder stays.
# The app is NOT started here: it starts when the person double-clicks the shortcut. (-Quiet: no message, for tests)
param([switch]$Quiet, [ValidateSet("", "yes", "no")][string]$Desktop = "")
$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot                       # the folder that contains "tools"
$NAME = "Local Ref Search"                                     # the shortcut's name (in this folder, and on the desktop)
$lnk = Join-Path $root "$NAME.lnk"
$old = Join-Path $root "資料検索.lnk"; if (Test-Path $old) { Remove-Item $old -Force }   # the name used before (copies elsewhere are not touched)
if (-not (Test-Path (Join-Path $root "python\pythonw.exe"))) {    # got from GitHub, not set up yet
    if (-not $Quiet) {
        try {
            Add-Type -AssemblyName System.Windows.Forms
            [void][System.Windows.Forms.MessageBox]::Show(
                "まだセットアップされていません。" + [Environment]::NewLine + [Environment]::NewLine +
                "このフォルダの「セットアップ.bat」をダブルクリックしてください（Python と検索用モデルを、このフォルダの中に入れます。約2.7GBのダウンロードです）。",
                "Local Ref Search", "OK", "Warning")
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
$s.Description = "Local Ref Search を起動"
$s.Save()

# the question: also put the shortcut on the desktop? (the desktop may be in OneDrive: ask Windows where it is)
$desk = [Environment]::GetFolderPath("Desktop")
$deskLnk = if ($desk) { Join-Path $desk "$NAME.lnk" } else { "" }
$answer = $Desktop
if (-not $answer -and -not $Quiet -and $deskLnk) {
    try {
        Add-Type -AssemblyName System.Windows.Forms
        $r = [System.Windows.Forms.MessageBox]::Show(
            "このフォルダの中に、「$NAME」のショートカットを作りました。" + [Environment]::NewLine + [Environment]::NewLine +
            "デスクトップにも、ショートカットを置きますか？" + [Environment]::NewLine +
            "（「いいえ」のときは、フォルダの中のショートカットを、使いやすい場所にコピーしてください。）",
            "Local Ref Search", "YesNo", "Question")
        $answer = if ($r -eq [System.Windows.Forms.DialogResult]::Yes) { "yes" } else { "no" }
    } catch { }
}
if ($answer -eq "yes" -and $deskLnk) {
    Copy-Item $lnk $deskLnk -Force          # replaces an old one (for example after the folder was moved)
    if (-not $Quiet -and -not $Desktop) {
        try { [void][System.Windows.Forms.MessageBox]::Show("デスクトップに「$NAME」を置きました。ダブルクリックで起動します。", "Local Ref Search", "OK", "Information") } catch { }
    }
}