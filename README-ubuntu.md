# Local Ref Search — Ubuntu 版

Windows 用のアプリ(本体の README は [README.md](README.md))を Ubuntu で動かすための改造です。
コードは MIT ライセンスなので、そのまま改造・配布できます。

## Ubuntu で動かすのに必要なもの

- Ubuntu 24.04 系(x86_64)。動作確認: Ubuntu 24.04.5 LTS
- Python は、Ubuntu に入っているものを使います。24.04 なら 3.12 です。Windows 版のように Python 本体をダウンロードはしません。
- GPU はなくても動きます(この改造では ONNX Runtime の **CPU 版**を使います。NVIDIA GPU がある PC では
  `onnxruntime-gpu` に差し替えると速くなります。`common.py` の `ort_providers()` が自動的に GPU を選びに行きます)
- 空き容量: モデルのダウンロード分 約4GB

apt で必要なシステムパッケージ(セットアップが検出して案内します):

```
sudo apt install python3-venv
```

- `python3-venv` … アプリ専用の Python 環境を作るため。Ubuntu の Python のバージョンに合ったものが入ります
- `python3-tk` … 「フォルダを選ぶ」ダイアログのため(**任意**)。無くても GNOME の `zenity` / KDE の `kdialog` で選べます
- 窓(pywebview)には `python3-gi` と `gir1.2-webkit2-4.1` も必要ですが、Ubuntu のデスクトップ版なら
  すでに入っていることが多いです(この PC でも入っていました)

## 動かし方

```bash
cd local-ref-search-ubuntu
./setup.sh     # 初回だけ(venv・ライブラリ・検索モデル約2.6GBをこのフォルダに入れます)
./run.sh       # 起動(窓が出ないときはブラウザで http://127.0.0.1:8000 を開きます)
```

`setup.sh` は Windows の「セットアップ.bat」に対応します。途中で止まっても、もう一度実行すれば続きから。
アプリのデータは Windows 版と同じく `data/` フォルダに入ります。

## 改造した内容(Windows 版との違い)

| 箇所 | Windows | この改造 |
| --- | --- | --- |
| `requirements-ubuntu.txt`(新設) | `onnxruntime-directml`、`pythonnet`/`clr_loader`(WebView2 専用) | `onnxruntime`(CPU 版)。Windows 専用の部品なし |
| `common.py` の `ort_providers()`(新設) | ONNX の実行先を DirectML 固定 | 使える実行先(DirectML / CUDA / CPU)を自動選択 |
| `app.py` `embed.py` `pose.py` | `providers=["DmlExecutionProvider", ...]` 直書き | `ort_providers()` を使うように変更 |
| `app.py` の「フォルダで表示」 | `explorer /select` | `xdg-open`(ファイルマネージャーでフォルダを開く) |
| `app.py` の「選ぶ」ボタン | tkinter のダイアログ | tkinter が無い PC では `zenity` / `kdialog`(デスクトップ標準の選択画面)へ自動フォールバック |
| `app.py` のサーバー再起動 | `creationflags=DETACHED_PROCESS...`(Linux ではエラー) | Windows なら `creationflags`、Linux なら `start_new_session` |
| `run.pyw`(書き換え) | WebView2(`gui="edgechromium"`)・winreg・pythonw・`CREATE_NO_WINDOW` | Windows では従来どおり、Linux では pywebview の既定バックエンド(GTK/WebKit)。窓が使えないときは Chrome/Chromium の `--app`、それも無ければ既定のブラウザ |
| `setup.sh` `run.sh`(新設) | `セットアップ.bat` + `tools/setup.ps1`(PowerShell) | bash 版。venv + pip + Hugging Face モデル(バージョン固定は同じ) |
| ショートカット | `.lnk` + デスクトップ | `~/.local/share/applications/local-ref-search.desktop`(アプリ一覧に入る)のみ。デスクトップにアイコンは置かない(Linux の慣習) |

Windows 向けのファイル(`セットアップ.bat`、`tools/setup.ps1`、`requirements.txt`)はそのまま残してあるので、
このフォルダは Windows でも Ubuntu でも動きます。

## 未確認・注意点

- サーバー・モデル・検索は Ubuntu でも動くことを確認済みですが、**窓(pywebview の GTK バックエンド)は
  デスクトップの環境(Wayland/X11)によって調子が変わることがあります**。窓が出ないときはブラウザで開きます
  (Chromium をいれると `--app` のアプリ風窓になります)。
- ボードの表示: Wayland では WebKitGTK が拡大したキャンバスを GPU テクスチャに保持するため、拡大縮小やドラッグのあとに
  画像に帯のような残像が出ることがあります。`run.pyw` は Linux では `WEBKIT_DISABLE_COMPOSITING_MODE=1`
  (合成を使わない描画)を自動で設定します。速度的な影響はほぼありません。
- GPU アクセラレーション: Intel/AMD の内蔵・独立グラフィックスでは DirectML が使えないため CPU 動作です。
  画像数千枚なら検索は実用速度です(埋め込みの計算が最も遅くなります)。
- 「フォルダで表示」は、Linux のファイルマネージャーには「このファイルを強調表示」機能がないため、
  フォルダを開くだけになります。
