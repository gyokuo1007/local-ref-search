#!/usr/bin/env bash
# Ubuntu 版のセットアップ（Windows の「セットアップ.bat」/ tools/setup.ps1 に対応）。
# 必要なものを、このフォルダの中にだけ入れます（venv とモデル。システムには何も入れません）。
# システムパッケージ（python3-venv・python3-tk・GTK/WebKit）だけが apt で必要です: なければ案内します。
# 何度実行しても、すでにあるものは飛ばして、足りないものだけ進めます。
set -u

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
VENV="$ROOT/python/venv"
PY="$VENV/bin/python"
WORK="$ROOT/tools/_setup"
CLIP="$ROOT/models/clip"

MODEL_REPO="immich-app/XLM-Roberta-Large-Vit-B-16Plus"
MODEL_REV="f8857d09bd30188c40214543d2181f732e64eab4"
NEED_GB=4

SAY()  { echo "$@"; }
STEP() { echo; echo "== $1 =="; }
FAIL() { echo; echo "エラー: $1" >&2; echo "もう一度 setup.sh を実行すると、続きから始まります。"; exit 1; }

# ---- 0. システムパッケージ（apt でないと入らないもの） ----
MISSING=()
[ -x "$PY" ] || python3 -c "import venv, ensurepip" 2>/dev/null || MISSING+=("python3-venv")   # only to make the venv: not needed once it is there. python3-venv follows the PC's own python3 (3.12 on 24.04, newer on 26.04)
[ -e /usr/lib/x86_64-linux-gnu/girepository-1.0/WebKit2-4.1.typelib ] || MISSING+=("gir1.2-webkit2-4.1")
python3 -c "import gi" 2>/dev/null || MISSING+=("python3-gi")
# python3-tk（フォルダ選択ダイアログ）は任意: 無くても zenity / kdialog で選ぶ
OPTS=()
python3 -c "import tkinter" 2>/dev/null || { command -v zenity >/dev/null 2>&1 || command -v kdialog >/dev/null 2>&1; } || OPTS+=("python3-tk")
[ ${#OPTS[@]} -gt 0 ] && MISSING+=("${OPTS[@]}")   # ダイアログ手段が何も無いときだけ apt を促す
if [ ${#MISSING[@]} -gt 0 ]; then
    STEP "0/4 システムパッケージ（apt が必要です）"
    SAY "このアプリが Ubuntu で使う部品が、この PC にありません: ${MISSING[*]}"
    SAY "ターミナルで、次を実行してください（パスワードを聞かれます）:"
    SAY "    sudo apt install ${MISSING[*]}"
    SAY ""
    if sudo -n true 2>/dev/null; then
        SAY "（この PC では sudo にパスワードがいらないので、このまま入れます）"
        sudo -n apt-get install -y "${MISSING[@]}" || FAIL "apt で入れられませんでした。"
    else
        FAIL "上のコマンドを実行してから、もう一度 setup.sh を実行してください。"
    fi
fi

# ---- 空き容量 ----
FREE_GB=$(df -BG --output=avail "$ROOT" | tail -1 | tr -dc '0-9')
if [ "${FREE_GB:-0}" -lt "$NEED_GB" ]; then
    FAIL "空き容量が足りません（${FREE_GB} GB）。${NEED_GB} GB 以上、空けてください。"
fi

# ---- 起動の準備（run.sh + アプリ一覧への登録だけ。Linux はデスクトップにアイコンを置かない慣習） ----
make_shortcuts() {
    cat > "$ROOT/run.sh" <<EOF
#!/usr/bin/env bash
cd "\$(dirname "\$0")"
exec "$PY" run.pyw "\$@"
EOF
    chmod +x "$ROOT/run.sh"
    mkdir -p "$HOME/.local/share/applications"
    cat > "$HOME/.local/share/applications/local-ref-search.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Local Ref Search
Comment=手元の画像を言葉・似た画像・タグで探す（ローカルだけ）
Exec="$ROOT/run.sh"
Icon=$ROOT/icon.png
Terminal=false
Categories=Graphics;Utility;
EOF
    command -v update-desktop-database >/dev/null 2>&1 && update-desktop-database "$HOME/.local/share/applications" 2>/dev/null
    SAY ""
    SAY "起動は「./run.sh」、またはアプリ一覧の \"Local Ref Search\" です。"
    SAY "デスクトップにアイコンは作りません（Linux の慣習）。アプリ一覧におきたければ、"
    SAY "$HOME/.local/share/applications/local-ref-search.desktop をピン留めしてください。"
}

test_model() {
    [ -f "$CLIP/config.json" ] && [ -f "$CLIP/visual/model.onnx" ] &&
    [ -f "$CLIP/textual/model.onnx" ] && [ -f "$CLIP/textual/tokenizer.json" ]
}
LIB_CHECK="import onnxruntime, numpy, PIL, fastapi, uvicorn, tokenizers, pydantic, huggingface_hub; import importlib.util as u; assert u.find_spec('webview')"
test_libs() { [ -x "$PY" ] && "$PY" -I -c "$LIB_CHECK" >/dev/null 2>&1; }
# 「選ぶ」ボタンのフォルダ選択: tkinter が無ければ zenity / kdialog を使う（apt が無くても動く）
test_picker() { "$PY" -I -c "import tkinter" >/dev/null 2>&1 || command -v zenity >/dev/null 2>&1 || command -v kdialog >/dev/null 2>&1; }

# ---- すべて揃っている（通常のケース）: shortcut だけ ----
if test_model && test_libs; then
    make_shortcuts
    SAY ""
    SAY "起動は「./run.sh」、またはアプリ一覧の \"Local Ref Search\" です。"
    exit 0
fi

SAY "初回のセットアップを始めます。"
SAY "場所: $ROOT"
mkdir -p "$WORK"

# ---- 1. Python 環境（venv をこのフォルダの中に） ----
STEP "1/4 Python 環境（この PC の python3 を使います）"
if [ -x "$PY" ]; then
    SAY "入っています。飛ばします。"
else
    # --system-site-packages: システム側の PyGObject(gi)/WebKit2GTK(窓に必要)と共有する。ライブラリ本体は venv 側のものを使う。
    python3 -m venv --system-site-packages "$VENV" || FAIL "venv を作れませんでした。python3-venv を入れてからもう一度。"
    SAY "完了（$VENV）。"
fi

# ---- 2. ライブラリ ----
STEP "2/4 ライブラリ"
if test_libs; then
    SAY "入っています。飛ばします。"
else
    SAY "ダウンロードして入れています（数百MB。数分かかります）…"
    "$PY" -m pip install --no-cache-dir --upgrade pip >/dev/null 2>&1
    "$PY" -m pip install --no-cache-dir --no-warn-script-location --only-binary=:all: -r "$ROOT/requirements-ubuntu.txt" \
        || FAIL "ライブラリを入れられませんでした。インターネットの接続を確かめてください。"
    # アプリの窓（pywebview）。requirements-ubuntu.txt に bottle、小さい proxy_tools は vendor/ に入っています。
    "$PY" -m pip install --no-cache-dir --no-warn-script-location --only-binary=:all: --no-deps "pywebview==6.2.1" \
        || FAIL "pywebview を入れられませんでした。"
    SAY "完了。"
fi

# ---- 3. 検索用モデル ----
STEP "3/4 検索用モデル（多言語 CLIP）"
if test_model; then
    SAY "入っています。飛ばします。"
else
    SAY "Hugging Face からダウンロードしています…"
    export HF_HOME="$WORK/hf" HF_HUB_DISABLE_TELEMETRY=1 HF_HUB_DISABLE_SYMLINKS_WARNING=1
    "$PY" -I -c "import sys; from huggingface_hub import snapshot_download as d; d(sys.argv[1], revision=sys.argv[2], local_dir=sys.argv[3], allow_patterns=['config.json', 'textual/*', 'visual/model.onnx', 'visual/preprocess_cfg.json'], ignore_patterns=['*.rknn'])" \
        "$MODEL_REPO" "$MODEL_REV" "$CLIP" \
        || FAIL "モデルをダウンロードできませんでした。インターネットの接続を確かめてください。"
    rm -rf "$CLIP/.cache"
    SAY "完了。"
fi

# ---- done ----
rm -rf "$WORK"
make_shortcuts
STEP "セットアップが終わりました"
SAY "起動は「./run.sh」、またはアプリ一覧の \"Local Ref Search\" です。"
