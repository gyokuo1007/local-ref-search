# Local Ref Search

自分のPCにある資料・イラスト・写真などの画像を、**言葉・似た画像・自分で付けたタグ**で探すための、Windows用のローカルアプリです。Ubuntu でも動きます。
画像もデータも、PCの外には送りません。アプリは、PCの中で小さなWebサーバーを動かして、その画面を専用のウィンドウで表示しています。このWebサーバーには、このPCの中からしかつながらず、ほかのPCやスマホ、インターネットからは入れません。
インターネットを使うのは、初回のセットアップと、ウェブページの画像をボードにドラッグ&ドロップしたときだけです。ドロップしたときは、その画像を元のサイトへ取りに行きます。

## できること

- **言葉で検索**: 「明るい」「朝日」などの言葉に近い画像を、上から並べます。多言語CLIPを使うので、日本語で検索できます。
- **似た画像を探す**: 1枚の画像から、見た目の近い画像を探します。
- **タグを育てる**: 数枚にタグを付けると、似た画像を候補に出します。○✕で仕分けるほど、精度が上がります。ポーズのタグでは、体の骨格も手がかりにできます。
- **ボード**: 画像を何枚でも、好きな位置に貼れます。移動、拡大縮小、回転、左右反転、トリミングができ、ファイルに保存できます。右ドラッグでまとめて選んでグループ化したり、文字カードでメモを書き込んだり、ブラウザから画像をドラッグ&ドロップで貼ったりもできます。

## ダウンロード

最新版は **v1.4** です。お使いの OS の zip をダウンロードしてください。

<!-- 表は、行ごとに <tbody> を分けて書く。GitHub が偶数行に付ける色を付けず、全部白にするため。 -->
<table>
<thead><tr><th>OS</th><th>ダウンロード</th><th>使い方</th></tr></thead>
<tbody><tr><td><b>Windows</b> 10 / 11</td><td><a href="https://github.com/gyokuo1007/local-ref-search/releases/download/v1.4/local-ref-search-v1.4-windows.zip">local-ref-search-v1.4-windows.zip</a> 約15MB</td><td>展開して <code>セットアップ.bat</code> をダブルクリック。<a href="#動かし方">動かし方</a>を見てください</td></tr></tbody>
<tbody><tr><td><b>Ubuntu</b> 24.04</td><td><a href="https://github.com/gyokuo1007/local-ref-search/releases/download/v1.4/local-ref-search-v1.4-ubuntu.zip">local-ref-search-v1.4-ubuntu.zip</a> 約15MB</td><td>展開して <code>./setup.sh</code> → <code>./run.sh</code>。<a href="README-ubuntu.md">README-ubuntu.md</a> を見てください</td></tr></tbody>
</table>

どちらも、初回のセットアップで、約2.6GBの検索用モデルなどを、アプリのフォルダの中にダウンロードします。
ほかの版や、変更点は [Releases](https://github.com/gyokuo1007/local-ref-search/releases) にあります。

## 画面

<table>
<tbody><tr>
<td width="50%" valign="top"><img src="docs/images/01-folder.png" width="100%" alt="フォルダの登録"></td>
<td width="50%" valign="top"><img src="docs/images/02-tag.png" width="100%" alt="画像の拡大表示とタグ付け"></td>
</tr></tbody>
<tbody><tr>
<td valign="top"><b>1. フォルダを登録する</b><br>資料の入ったフォルダを選んで「追加して取り込む」を押すと、画像を読み込みます。</td>
<td valign="top"><b>2. 画像にタグを付ける</b><br>画像を開いて、タグを入力して Enter。似た画像を探したり、ボードに貼ったりもできます。</td>
</tr></tbody>
<tbody><tr>
<td width="50%" valign="top"><img src="docs/images/03-suggest.png" width="100%" alt="タグの候補を仕分ける画面"></td>
<td width="50%" valign="top"><img src="docs/images/04-board.png" width="100%" alt="ボード"></td>
</tr></tbody>
<tbody><tr>
<td valign="top"><b>3. 似た画像にまとめてタグ付け</b><br>タグ一覧で右クリック、または画像の画面でタグをクリックすると、似た画像が候補に並びます。○✕で仕分けると、まとめてタグが付きます。仕分けるほど、精度が上がります。</td>
<td valign="top"><b>4. ボードに並べる</b><br>画像を自由に並べて、資料の一覧を作れます。上のボタンで、検索とボードを切り替えます。</td>
</tr></tbody>
</table>

画面の画像は、[シカゴ美術館](https://www.artic.edu/open-access/open-access-images)と [NASA](https://images.nasa.gov/) のパブリックドメインの作品・写真を使っています。

## 動作環境

- Windows 10 / 11、64ビット
- GPU があれば速くなります。DirectX 12 対応の GPU で、DirectML を使います。
- 動作を確認したのは、Windows 11 / AMD Radeon RX 9070 XT の1台だけです。NVIDIA、Intel、GPUのないPCでは、まだ確認していません。
- Ubuntu 24.04 の64ビット版でも動きます。Ubuntu では GPU を使わず、CPU だけで計算するので、画像の取り込みは Windows より時間がかかります。必要なものと手順は [README-ubuntu.md](README-ubuntu.md) を見てください。

## このリポジトリに入っていないもの

容量が大きいものと、個人のデータは入れていません。

<table>
<thead><tr><th></th><th>中身</th><th>入れていない理由</th><th>入手方法</th></tr></thead>
<tbody><tr><td><code>python\</code></td><td>Python本体とライブラリ</td><td>容量が大きいため。約240MB</td><td><code>セットアップ.bat</code> が入れます</td></tr></tbody>
<tbody><tr><td><code>models\clip\</code></td><td>検索用モデル</td><td>容量が大きいため。約2.6GB。また、モデルの重みの配布条件が、入手元に書かれていないため</td><td><code>セットアップ.bat</code> が入れます</td></tr></tbody>
<tbody><tr><td><code>data\</code></td><td>画像の一覧・タグ・ボードなど</td><td>使う人ごとのデータのため</td><td>アプリが作ります</td></tr></tbody>
</table>

骨格推定のモデル `models\pose\rtmpose_t.onnx` は入っています。約13MBで、ライセンスは Apache-2.0 です。

## 動かし方

1. 上の [ダウンロード](#ダウンロード)か、右側の **Releases** から、最新の `local-ref-search-v*-windows.zip` をダウンロードして、好きな場所に展開します。約15MBで、アプリの本体だけが入っています。
   ソースから使うときは、緑の **Code** ボタン → **Download ZIP**、または `git clone` でも、同じ手順で動きます。
2. **`セットアップ.bat`** をダブルクリックします。初回は、足りないものを**このフォルダの中に**入れます。ダウンロードは合計約2.7GBで、ほとんどが検索用モデルです。Windows には何もインストールしません。
   - Python 3.14.10: python.org の公式版、約30MB。ダウンロードしたファイルの SHA-256 と、Python Software Foundation の署名を確かめます。
   - ライブラリ: 約60MB。`requirements.txt` のバージョンと SHA-256 に、一つずつ一致するものだけを入れます。
   - 検索用モデル: [immich-app/XLM-Roberta-Large-Vit-B-16Plus](https://huggingface.co/immich-app/XLM-Roberta-Large-Vit-B-16Plus)。バージョンを固定しています。

   途中で止まっても、もう一度実行すれば、続きから始まります。終わると、フォルダの中に「Local Ref Search」のショートカットができます。最後に、**デスクトップにもコピーするか**を Y/N で聞かれます。2回目からは、ショートカットを作り直すだけです。
3. そのショートカットを、ダブルクリックで起動します。デスクトップに置かなかったときは、好きな場所にコピーして使ってください。
4. 「フォルダ管理」で、画像の入ったフォルダを追加します。

### 初回の警告について

`セットアップ.bat` を初めて実行すると、「WindowsによってPCが保護されました」と出ることがあります。Microsoft Defender SmartScreen の画面です。「**詳細情報**」→「**実行**」を選ぶと進めます。

- これは、インターネットから入手した、**発行元の署名がないファイル**を初めて実行するときに出る、Windows の標準の警告です。ウイルスが見つかったという意味ではありませんが、ファイルが安全だと確かめたという意味でもありません。
- `セットアップ.bat` と `tools\` のスクリプトは個人で作ったもので、有料のコード署名をしていないため、この警告が出ます。中身はテキストファイルなので、メモ帳で開いて、何をするか確かめられます。
- アプリの本体を動かす Python の `python.exe` と `pythonw.exe` は、python.org の公式版で、Python Software Foundation の署名があります。
- 実行すると、zip から出したアプリのファイルに Windows が付ける「インターネットから入手した」印を外します。付いたままだと、アプリのウィンドウの部品が読み込めないことがあるためです。あなたの画像やデータが入った `data` フォルダには手を付けません。
- zip は、このリポジトリの **Releases** からだけ入手してください。心配なときは、中身を確かめてから、実行するかどうかを決めてください。

手作業でセットアップしたいときは、`tools\setup.ps1` を見てください。手順と、使うファイルの URL・バージョンが書いてあります。

## 新しいバージョンへの更新・フォルダの移動

使う人のデータは、すべてアプリのフォルダの中の **`data` フォルダ**にあります。引き継ぐとき・バックアップを取るときは、このフォルダをコピーするだけです。

<table>
<thead><tr><th><code>data\</code> の中</th><th>中身</th></tr></thead>
<tbody><tr><td><code>illust.db</code></td><td>画像の一覧・特徴・タグ</td></tr></tbody>
<tbody><tr><td><code>roots.json</code></td><td>登録した画像フォルダの場所</td></tr></tbody>
<tbody><tr><td><code>thumbs\</code></td><td>サムネイル</td></tr></tbody>
<tbody><tr><td><code>board_state.json</code></td><td>ボードの今の中身</td></tr></tbody>
<tbody><tr><td><code>images\</code></td><td>ボードにドラッグ&amp;ドロップした画像</td></tr></tbody>
<tbody><tr><td><code>palette.json</code></td><td>文字カードの色のプリセット</td></tr></tbody>
<tbody><tr><td><code>ボード\</code></td><td>保存したボード。<code>*.board.json</code></td></tr></tbody>
<tbody><tr><td><code>webview\</code></td><td>ダークモードなどの、ウィンドウの設定</td></tr></tbody>
<tbody><tr><td><code>server.log</code></td><td>動作の記録。起動のたびに作り直します</td></tr></tbody>
</table>

### 新しいバージョンに更新する・データを引き継ぐ
1. アプリを終了します。ウィンドウを閉じて、10秒ほど待ちます。データは起動したときに読み込まれるので、**起動中にコピーしないでください**。
2. 新しいバージョンの zip を、古いフォルダとは**別の場所**に展開します。
3. 古いフォルダの **`data` フォルダ**を、新しいフォルダにコピーします。
   - 約2.6GBの検索用モデル `models\clip\` も一緒にコピーすると、ダウンロードし直さずに済みます。
   - **v1.2 以前から更新するとき**は、`data` フォルダがありません。古いフォルダにある `illust.db` `roots.json` `thumbs` `board_state.json` `palette.json` `images` `ボード` `webview` のうち、あるものだけを、新しいフォルダの**直下**にコピーしてください。`data` の中ではなく、`セットアップ.bat` と同じ場所です。最初に起動したとき、自動で `data` フォルダに移します。登録した場所・タグ・ボードも、そのまま使えます。
4. 新しいフォルダの `セットアップ.bat` をダブルクリックします。ショートカットが作り直されます。デスクトップのものも、Y で新しくなります。
5. 起動して、画像・タグ・ボードが残っていることを確かめたら、古いフォルダを削除します。

v1.0 より前に配った、ボードの中身をブラウザに保存していた古いバージョンから更新したときは、新しいバージョンを**最初に開いたとき**、自動でフォルダの中の `board_state.json` に移します。古いバージョンのフォルダが複数あるときは、ボードを引き継ぎたいほうを、最初に開いてください。

### アプリのフォルダを動かす・名前を変える
フォルダごと動かしてから、新しい場所で `セットアップ.bat` をダブルクリックします。データはフォルダと一緒に動くので、ほかに作業はいりません。動かす前のショートカットは、古い場所を指したままなので、作り直したものを使ってください。

### 画像のフォルダを別のドライブや別のPCに動かす
登録した画像のフォルダの場所は、`D:\資料` のようなフルパスで覚えています。画像のフォルダを動かしたときは、「フォルダ管理」で、そのフォルダの「**場所を変更…**」を押し、新しい場所を選びます。

- 付けたタグ、✕の印、推定タグ、画像の特徴、サムネイル、ボードの画像を、そのまま引き継ぎます。特徴の計算し直しもありません。
- 新しいフォルダの中は、サブフォルダとファイル名を、前と同じ階層にしてください。
- 「登録解除」してから追加し直すと、タグは引き継がれません。場所が変わっただけなら、「場所を変更…」を使ってください。

### 別のPCに引っ越す
1. アプリのフォルダごとコピーして、`セットアップ.bat` をダブルクリックします。
2. 画像のフォルダも、新しいPCにコピーします。
3. ドライブ名やユーザー名が違うなどで、画像のフォルダの場所が前と違うときは、「フォルダ管理」で、それぞれの「**場所を変更…**」から、新しい場所を選びます。場所が前と同じなら、そのまま使えます。

使い方の詳細は [はじめにお読みください.txt](はじめにお読みください.txt) にあります。ファイル構成、データの形、API、画面、配布版の作り方などのしくみは [仕様書.md](仕様書.md) にあります。

## しくみの概要

- サーバー: Python、FastAPI / uvicorn、SQLite、ONNX Runtime + DirectML
- 画面: 素の HTML / CSS / JavaScript。ビルド工程も外部ライブラリもありません。Windows に入っている WebView2 を使って、[pywebview](https://pywebview.flowrl.com/) の専用ウィンドウで開きます。使えないときは、Edge か Chrome のアプリモードで開きます。
- 検索: 多言語CLIP。M-CLIP XLM-Roberta-Large-Vit-B-16Plus の ONNX 版
- 骨格: MMPose の RTMPose-t

## 使っているAIモデルと、その学習データ

このアプリは、画像を**探す・分類する**ために、AIのモデルを使います。**画像を生成することはありません。**
モデルはこのPCの中だけで動きます。あなたの画像が外に送られたり、どこかのモデルの学習に使われたりすることはありません。

<table>
<thead><tr><th>モデル</th><th>このアプリでの使い道</th><th>学習に使われたデータ</th></tr></thead>
<tbody><tr><td>検索用モデル: M-CLIP XLM-Roberta-Large-Vit-B-16Plus</td><td>言葉での検索、似た画像、タグの学習</td><td>画像側: OpenCLIP の ViT-B-16plus-240。インターネットから自動で集めた、約4億組の画像と説明文の <b>LAION-400M</b> で学習されています。<br>文章側: CC3M・CC12M・SBU から取った約700万件の画像の説明文を、48言語に機械翻訳したもの</td></tr></tbody>
<tbody><tr><td>骨格推定: RTMPose-t</td><td>ポーズのタグの学習。使うかどうかは選べます</td><td>COCO など、人の姿勢に印を付けた公開データセット。主に写真</td></tr></tbody>
</table>

**正直にお伝えしておくこと**
- LAION-400M は、ウェブ上の画像を、**作者の許可を取らずに**集めたデータセットです。イラストや作品も含まれていると考えられ、AIの学習データとして議論があるものです。画像生成AIの学習にも、同じ系統のデータが使われています。
- 許可を得たデータだけで学習し、同じように日本語で使えるモデルは、今のところ見つけられていません。実用的なものが出てきたら、差し替えを検討します。
- 学習データが気になる方は、これを踏まえて、使うかどうかを判断してください。

## 謝辞

コード・仕様書の作成とデバッグには、Anthropic の Claude Code を使いました。
Developed with the help of Claude Code by Anthropic.

次のプロジェクト・公開データに感謝します。

- 検索用モデル: [M-CLIP](https://github.com/FreddeFrallan/Multilingual-Clip)、[OpenCLIP](https://github.com/mlfoundations/open_clip)、ONNX 版を公開している [immich](https://huggingface.co/immich-app/XLM-Roberta-Large-Vit-B-16Plus)
- 骨格推定: [MMPose](https://github.com/open-mmlab/mmpose) の RTMPose
- 実行環境: [Python](https://www.python.org/)、[ONNX Runtime](https://onnxruntime.ai/)、[FastAPI](https://fastapi.tiangolo.com/)、[pywebview](https://github.com/r0x0r/pywebview) ほか、[licenses](licenses) フォルダにあるライブラリ
- 画面の画像: パブリックドメインの、[シカゴ美術館](https://www.artic.edu/open-access/open-access-images)と [NASA](https://images.nasa.gov/) の作品・写真

## ライセンス

このアプリのコードは、[MIT ライセンス](LICENSE)です。

同梱・使用している部品のライセンスは、[licenses](licenses) フォルダにまとめてあります。
検索用モデルの重みには、入手元に配布条件が書かれていません。詳しくは [licenses/モデルについて.txt](licenses/モデルについて.txt) を見てください。
