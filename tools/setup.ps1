# Sets up this app folder after getting it from GitHub: Python (the official python.org build), the libraries, and the search model.
# Everything goes INSIDE this folder; nothing is installed in Windows (no registry, no AppData, no PATH).
# Started by "セットアップ.bat" every time: when everything is already there it only makes the shortcut (no window text);
# otherwise it sets up what is missing first. Safe to run again: whatever is already there is skipped.
# Keep this file UTF-8 WITH a BOM, so Windows PowerShell 5.1 reads the Japanese correctly.
param([switch]$Quiet)                               # -Quiet: no message box at the end (for tests)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"            # Windows PowerShell 5.1 downloads very slowly while it draws a progress bar
[Net.ServicePointManager]::SecurityProtocol = [Net.SecurityProtocolType]::Tls12

# ---- what is used (fixed, so every setup gets exactly the same parts) ----
$PY_VERSION = "3.14.10"
$PY_URL     = "https://www.python.org/ftp/python/3.14.10/python-3.14.10-amd64.zip"   # the full build, not the installer
$PY_SHA256  = "CC28026A650970CC1570BB127312F1F9634EB67ABFE157AE6CA1ACBBC627D091"
$MODEL_REPO = "immich-app/XLM-Roberta-Large-Vit-B-16Plus"
$MODEL_REV  = "f8857d09bd30188c40214543d2181f732e64eab4"                              # the model's version on Hugging Face
$MODEL_FILES = @("config.json", "textual/*", "visual/model.onnx", "visual/preprocess_cfg.json")
$NEED_GB    = 4                                     # free space needed (Python, libraries, model, and the downloads while setting up)

$root  = Split-Path -Parent $PSScriptRoot           # the folder that contains "tools"
$py    = Join-Path $root "python"
$pyexe = Join-Path $py "python.exe"
$work  = Join-Path $root "tools\_setup"             # downloads while setting up; removed at the end
$clip  = Join-Path $root "models\clip"

function Say($t)  { Write-Host $t }
function Step($t) { Write-Host ""; Write-Host "== $t ==" -ForegroundColor Cyan }
function Fail($t) { Write-Host ""; Write-Host "エラー: $t" -ForegroundColor Red; Write-Host "もう一度「セットアップ.bat」を実行すると、続きから始まります。"; exit 1 }
function Run-Py {                                   # progress bars go to stderr: that is not an error (only the exit code counts)
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"
    & $pyexe -I @args; $code = $LASTEXITCODE
    $ErrorActionPreference = $old
    if ($code -ne 0) { throw "python exited with $code" }
}
function Test-Py {                                  # true when the command works; its output is hidden
    $old = $ErrorActionPreference; $ErrorActionPreference = "Continue"     # (5.1 turns redirected stderr into errors)
    & $pyexe -I @args *> $null; $ok = ($LASTEXITCODE -eq 0)
    $ErrorActionPreference = $old; return $ok
}

# ---- the shortcut in this folder, then (asked here, in this window) a copy on the desktop ----
function Make-Shortcuts {
    & (Join-Path $PSScriptRoot "make_shortcut.ps1") -Desktop no         # only the one in this folder (no message boxes)
    if ($LASTEXITCODE) { exit $LASTEXITCODE }
    $name = "Local Ref Search"
    Say ""
    Say "このフォルダの中に「$name」のショートカットを作りました。"
    $ans = "n"
    if (-not $Quiet) {
        do { $a = ("" + (Read-Host "デスクトップにショートカットをコピーしますか？ (Y/N)")).Trim().ToLower() } until ($a -in "y", "yes", "n", "no")
        $ans = $a.Substring(0, 1)
    }
    $desk = [Environment]::GetFolderPath("Desktop")      # (may be inside OneDrive: ask Windows where it is)
    if ($ans -eq "y" -and $desk) {
        Copy-Item (Join-Path $root "$name.lnk") (Join-Path $desk "$name.lnk") -Force         # replaces an old one (e.g. after the folder was moved)
        Say "デスクトップにコピーしました。"
    } elseif (-not $Quiet) {
        Say "コピーしませんでした。フォルダの中のショートカットを、使いやすい場所にコピーして使えます。"
    }
}
function Close-Window { if (-not $Quiet) { Say ""; [void](Read-Host "Enter キーを押すと、この画面を閉じます") } }

# ---- the "downloaded from the internet" mark ----
# Windows marks every file taken out of a downloaded zip. Then the app's .NET parts (used by the window) may refuse to
# load, and Windows may warn at each start. Only the app's own files are unmarked: the "data" folder (the person's own
# pictures and files) is left as it is.
Get-ChildItem $root -Force | Where-Object { $_.Name -ne "data" } | ForEach-Object {
    if ($_.PSIsContainer) { Get-ChildItem $_.FullName -Recurse -File -Force -ErrorAction SilentlyContinue } else { $_ }
} | Unblock-File -ErrorAction SilentlyContinue

# ---- everything already there (the usual case): only the shortcut ----
$LIB_CHECK = "import onnxruntime, numpy, PIL, fastapi, uvicorn, tokenizers, pydantic, huggingface_hub, tkinter, pythonnet, clr_loader, bottle; import importlib.util as u; assert u.find_spec('webview')"
function Test-Model { (Test-Path (Join-Path $clip "config.json")) -and (Test-Path (Join-Path $clip "visual\model.onnx")) -and
                      (Test-Path (Join-Path $clip "textual\model.onnx")) -and (Test-Path (Join-Path $clip "textual\tokenizer.json")) }
if ((Test-Path $pyexe) -and (Test-Path (Join-Path $py "pythonw.exe")) -and (Test-Path (Join-Path $py "msvcp140.dll")) -and (Test-Model) -and (Test-Py -c $LIB_CHECK)) {
    Make-Shortcuts
    Say "「Local Ref Search」をダブルクリックすると、起動します。"
    Close-Window
    exit 0
}

Say "初回のセットアップを始めます（足りない部品をこのフォルダに入れます）。"
Say "場所: $root"
Say "（すべてこのフォルダの中にダウンロードします。）"

# ---- free space ----
$drive = Get-PSDrive -Name ($root.Substring(0, 1))
if ($drive.Free / 1GB -lt $NEED_GB) { Fail ("空き容量が足りません（{0:N1} GB）。{1} GB 以上、空けてください。" -f ($drive.Free / 1GB), $NEED_GB) }
New-Item -ItemType Directory -Force $work | Out-Null

# ---- 1. Python ----
Step "1/4 Python $PY_VERSION（python.org の公式版）"
if (Test-Path $pyexe) {
    Say "入っています。飛ばします。"
} else {
    $zip = Join-Path $work "python.zip"
    Say "ダウンロードしています（約30MB）…"
    try { Invoke-WebRequest $PY_URL -OutFile $zip -UseBasicParsing } catch { Fail "Python をダウンロードできませんでした。インターネットの接続を確かめてください。($($_.Exception.Message))" }
    if ((Get-FileHash $zip -Algorithm SHA256).Hash -ne $PY_SHA256) { Remove-Item $zip -Force; Fail "ダウンロードした Python が、予定のものと違います（SHA-256 が一致しません）。" }
    Say "展開しています…"
    Expand-Archive $zip -DestinationPath $py -Force
    foreach ($f in "python.exe", "pythonw.exe", "python314.dll") {          # the official build is signed by the Python Software Foundation
        $sig = Get-AuthenticodeSignature (Join-Path $py $f)
        if ($sig.Status -ne "Valid" -or $sig.SignerCertificate.Subject -notmatch "Python Software Foundation") {
            Remove-Item $py -Recurse -Force; Fail "$f の署名を確認できませんでした。"
        }
    }
    foreach ($x in "Doc", "__install__.json") { Remove-Item (Join-Path $py $x) -Recurse -Force -ErrorAction SilentlyContinue }
    Remove-Item $zip -Force
    Say "完了（署名を確認しました: Python Software Foundation）。"
}

# ---- 2. libraries ----
Step "2/4 ライブラリ"
if (Test-Py -c $LIB_CHECK) {
    Say "入っています。飛ばします。"
} else {
    $env:PIP_CONFIG_FILE = "nul"                    # ignore any pip settings of this PC
    $env:PIP_DISABLE_PIP_VERSION_CHECK = "1"
    if (-not (Test-Py -m pip --version)) { Say "pip を用意しています…"; Run-Py -m ensurepip }
    Say "ダウンロードして入れています（ダウンロード約60MB、入れると約240MB。数分かかります）…"
    try {
        # Every library at a fixed version, checked against the SHA-256 in requirements.txt (pip refuses any that differs).
        # The list is complete (--no-deps), the app window (pywebview) included; the one part pywebview needs that has no
        # ready-made package (proxy_tools, one small file) is kept in this app's "vendor" folder, so nothing is built here.
        Run-Py -m pip install --no-cache-dir --no-warn-script-location --only-binary=:all: --no-deps --require-hashes -r (Join-Path $root "requirements.txt")
    } catch { Fail "ライブラリを入れられませんでした。インターネットの接続を確かめてください（または、ダウンロードしたものが予定のものと違いました）。" }
    # pip and the small launchers it makes (Scripts\*.exe, unsigned) are not needed to run the app
    Remove-Item (Join-Path $py "Scripts") -Recurse -Force -ErrorAction SilentlyContinue
    Get-ChildItem (Join-Path $py "Lib\site-packages") -Directory | Where-Object { $_.Name -match '^pip($|-)' } | Remove-Item -Recurse -Force
    Say "完了。"
}

# ---- 3. C++ runtime ----
Step "3/4 C++ ランタイム"
$capi = Join-Path $py "Lib\site-packages\onnxruntime\capi"
$sys32 = Join-Path $env:SystemRoot "System32"
foreach ($f in "msvcp140.dll", "msvcp140_1.dll") {         # onnxruntime needs these; some new PCs do not have them, so the app keeps its own copy
    $src = Join-Path $sys32 $f
    if (-not (Test-Path $src)) { Say "（$f が、この PC にありません。動かないときは、Microsoft の「Visual C++ 再頒布可能パッケージ（x64）」を入れてください。）"; continue }
    foreach ($dst in $py, $capi) { if (-not (Test-Path (Join-Path $dst $f))) { Copy-Item $src $dst } }
}
Say "完了。"

# ---- 4. search model ----
Step "4/4 検索用モデル（多言語 CLIP）"
if (Test-Model) {
    Say "入っています。飛ばします。"
} else {
    Say "Hugging Face からダウンロードしています（約2.6GB。回線によって、数分〜数十分かかります）…"
    $env:HF_HOME = Join-Path $work "hf"             # keep Hugging Face's cache inside this folder (not in the user profile)
    $env:HF_HUB_DISABLE_TELEMETRY = "1"
    $env:HF_HUB_DISABLE_SYMLINKS_WARNING = "1"
    $code = "import sys; from huggingface_hub import snapshot_download as d; d(sys.argv[1], revision=sys.argv[2], local_dir=sys.argv[3], allow_patterns=sys.argv[4:], ignore_patterns=['*.rknn'])"   # *.rknn: for other chips, not used
    try { Run-Py -c $code $MODEL_REPO $MODEL_REV $clip @MODEL_FILES } catch { Fail "モデルをダウンロードできませんでした。インターネットの接続を確かめてください。" }
    Remove-Item (Join-Path $clip ".cache") -Recurse -Force -ErrorAction SilentlyContinue
    Say "完了。"
}

# ---- done ----
Remove-Item $work -Recurse -Force -ErrorAction SilentlyContinue
Make-Shortcuts
Step "セットアップが終わりました"
Say "「Local Ref Search」をダブルクリックすると、起動します。"
Close-Window
