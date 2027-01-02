# Local Ref Search

自分のPCにある資料・イラスト・写真を、**言葉・似た画像・自分で付けたタグ**で探せるアプリです。Windows 用で、Ubuntu でも動きます。
画像もデータも、PCの外には送りません。

## できること

- **言葉で検索**: 「朝日」「明るい」など、日本語で探せます。
- **似た画像を探す**: 1枚の画像から、見た目の近い画像を探します。
- **タグを育てる**: 数枚にタグを付けると、似た画像を候補に出します。○✕で仕分けるほど、精度が上がります。
- **ボード**: 画像を好きな位置に並べて、資料の一覧を作れます。

## ダウンロード

最新版は **v1.5** です。お使いの OS の zip をダウンロードしてください。

<!-- 表は、行ごとに <tbody> を分けて書く。GitHub が偶数行に付ける色を付けず、全部白にするため。 -->
<table>
<thead><tr><th>OS</th><th>ダウンロード</th></tr></thead>
<tbody><tr><td><b>Windows</b> 10 / 11</td><td><a href="https://github.com/gyokuo1007/local-ref-search/releases/download/v1.5/local-ref-search-v1.5-windows.zip">local-ref-search-v1.5-windows.zip</a></td></tr></tbody>
<tbody><tr><td><b>Ubuntu</b> 24.04</td><td><a href="https://github.com/gyokuo1007/local-ref-search/releases/download/v1.5/local-ref-search-v1.5-ubuntu.zip">local-ref-search-v1.5-ubuntu.zip</a>。使い方は <a href="README-ubuntu.md">README-ubuntu.md</a> へ</td></tr></tbody>
</table>

## 使い方

1. zip を、好きな場所に展開します。
2. **`セットアップ.bat`** をダブルクリックします。初回だけ、約2.7GBをこのフォルダの中にダウンロードします。
3. できた「Local Ref Search」のショートカットで起動します。
4. 「フォルダ管理」で、画像の入ったフォルダを追加します。

初めて実行すると「WindowsによってPCが保護されました」と出ることがあります。個人で作ったアプリで、有料の署名をしていないためです。「**詳細情報**」→「**実行**」で進めます。

## 画面

<table>
<tbody><tr>
<td width="50%" valign="top"><img src="docs/images/01-folder.png" width="100%" alt="フォルダの登録"></td>
<td width="50%" valign="top"><img src="docs/images/02-tag.png" width="100%" alt="画像の拡大表示とタグ付け"></td>
</tr></tbody>
<tbody><tr>
<td valign="top"><b>1. フォルダを登録する</b></td>
<td valign="top"><b>2. 画像にタグを付ける</b></td>
</tr></tbody>
<tbody><tr>
<td width="50%" valign="top"><img src="docs/images/03-suggest.png" width="100%" alt="タグの候補を仕分ける画面"></td>
<td width="50%" valign="top"><img src="docs/images/04-board.png" width="100%" alt="ボード"></td>
</tr></tbody>
<tbody><tr>
<td valign="top"><b>3. 似た画像にまとめてタグ付け</b></td>
<td valign="top"><b>4. ボードに並べる</b></td>
</tr></tbody>
</table>

画面の画像は、[シカゴ美術館](https://www.artic.edu/open-access/open-access-images)と [NASA](https://images.nasa.gov/) のパブリックドメインの作品・写真です。

## 新しいバージョンへの更新

新しい zip を別の場所に展開して、古いフォルダの **`data` フォルダ**をコピーするだけです。タグやボードは、すべてこのフォルダに入っています。

フォルダの移動や、別のPCへの引っ越しなどは、[はじめにお読みください.txt](はじめにお読みください.txt) を見てください。

## 動作環境

- Windows 10 / 11、64ビット
- GPU があれば速くなります。AMD と NVIDIA で動作を確認しています。
- Ubuntu 24.04 でも動きます。Ubuntu では CPU だけで計算するので、画像の取り込みに時間がかかります。

## 使っているAIと、その学習データ

画像を**探す・分類する**ためだけに AI を使います。**画像は生成しません。** AI はこのPCの中だけで動き、あなたの画像がどこかの学習に使われることもありません。

- 検索には、多言語CLIP の M-CLIP を使っています。画像側は、インターネットから自動で集めた約4億組の画像と説明文、**LAION-400M** で学習されています。
- LAION-400M は、ウェブ上の画像を**作者の許可を取らずに**集めたデータセットで、イラストや作品も含まれていると考えられます。許可を得たデータだけで学習した、日本語で使えるモデルは、今のところ見つけられていません。気になる方は、これを踏まえて判断してください。

## ライセンス・謝辞

コードは [MIT ライセンス](LICENSE)です。使っている部品のライセンスは [licenses](licenses) フォルダにあります。しくみの詳細は [仕様書.md](仕様書.md) にあります。

コード・仕様書の作成とデバッグには、Anthropic の Claude Code を使いました。
検索用モデルの [M-CLIP](https://github.com/FreddeFrallan/Multilingual-Clip)、[OpenCLIP](https://github.com/mlfoundations/open_clip)、[immich](https://huggingface.co/immich-app/XLM-Roberta-Large-Vit-B-16Plus)、骨格推定の [MMPose](https://github.com/open-mmlab/mmpose) ほか、多くのプロジェクトに感謝します。
