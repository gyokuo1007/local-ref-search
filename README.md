# 資料検索

自分のPCにある画像(資料・イラスト・写真など)を、**言葉・似た画像・自分で付けたタグ**で探すための、Windows用のローカルアプリです。
画像もデータも、PCの外には出ません(サーバーは `127.0.0.1` だけで待ち受けます)。インターネットなしで動きます。

## できること

- **言葉で検索**: 「海辺」「しっとりした」などの言葉に近い画像を、上から並べます(多言語CLIP。日本語で検索できます)。
- **似た画像を探す**: 1枚の画像から、見た目の近い画像を探します。
- **タグを育てる**: 数枚にタグを付けると、似た画像を候補に出します。○✕で仕分けるほど、精度が上がります(少ない見本からの学習)。ポーズのタグでは、体の骨格(RTMPose)も手がかりにできます。
- **ボード**: 画像を何枚でも、好きな位置に貼れます。移動、拡大縮小、回転、左右反転、トリミングができ、ファイルに保存できます(PureRef のような使い方)。

## 動作環境

- Windows 10 / 11(64ビット)
- GPU は、あれば速くなります(DirectX 12 対応。DirectML を使います)。
- 動作を確認したのは、Windows 11 / AMD Radeon RX 9070 XT の1台だけです。NVIDIA、Intel、GPUのないPCでは、まだ確認していません。

## このリポジトリに入っていないもの

容量が大きいものと、個人のデータは入れていません。

| もの | 理由 | 入手方法 |
|---|---|---|
| `python\`(Python本体とライブラリ) | 約240MB | 下の「動かし方」 |
| `models\clip\`(検索用モデル) | 約2.6GB。重みのライセンスが明記されていない | 下の「動かし方」 |
| `illust.db` `roots.json` `thumbs\` `ボード\` | 使う人のデータ | アプリが作ります |

骨格推定のモデル(`models\pose\rtmpose_t.onnx`、約13MB、Apache-2.0)は、入っています。

## 動かし方(ソースから)

PowerShell で、このフォルダの中で実行します。Windowsには何もインストールせず、すべてこのフォルダの中に置きます。

1. **Python**: python.org から `python-3.14.10-amd64.zip`(インストーラーではない、展開するだけの版)を入手し、`python\` に展開します。
   <https://www.python.org/ftp/python/3.14.10/>
2. **ライブラリ**:
   ```powershell
   python\python.exe -m ensurepip
   python\python.exe -m pip install --target python\Lib\site-packages -r requirements.txt
   ```
3. **検索用モデル**: [immich-app/XLM-Roberta-Large-Vit-B-16Plus](https://huggingface.co/immich-app/XLM-Roberta-Large-Vit-B-16Plus) から、`config.json`、`textual\` 以下、`visual\model.onnx`、`visual\preprocess_cfg.json` を、`models\clip\` に置きます(`*.rknn` は不要)。
   ```powershell
   python\python.exe -c "from huggingface_hub import snapshot_download; snapshot_download('immich-app/XLM-Roberta-Large-Vit-B-16Plus', local_dir='models/clip', allow_patterns=['config.json','textual/*','visual/model.onnx','visual/preprocess_cfg.json'])"
   ```
4. **起動**: `資料検索を起動.bat` をダブルクリックすると、フォルダの中に「資料検索」ショートカットができます。それをダブルクリックすると、起動します。
5. 「フォルダ管理」で、画像の入ったフォルダを追加します。

使い方の詳細は [はじめにお読みください.txt](はじめにお読みください.txt) に、しくみ(ファイル構成、データの形、API、画面、配布版の作り方)は [仕様書.md](仕様書.md) にあります。

## しくみ(概要)

- サーバー: Python(FastAPI / uvicorn)、SQLite、ONNX Runtime(DirectML)
- 画面: 素の HTML / CSS / JavaScript(ビルド工程なし、外部ライブラリなし)。Edge(または Chrome)のアプリモードで、専用のウィンドウとして開きます。
- 検索: 多言語CLIP(M-CLIP XLM-Roberta-Large-Vit-B-16Plus の ONNX 版)
- 骨格: RTMPose-t(MMPose)

## ライセンス

このアプリのコードは、[MIT ライセンス](LICENSE)です。

同梱・使用している部品のライセンスは、[licenses](licenses) フォルダにまとめてあります。
検索用モデルの学習済みの重みには、入手元にライセンスの記載がありません。詳しくは [licenses/モデルについて.txt](licenses/モデルについて.txt) を見てください。
