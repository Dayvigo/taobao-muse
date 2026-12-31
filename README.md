# Taobao for Muse

[淘宝海外公式](https://world.taobao.com/) の公開商品一覧と商品詳細を JSON で取得します。Python 3.10 以上と curl を使用します。ログイン、ブラウザ、API キー、外部商品カタログは不要です。

## Muse に導入する

[配布 ZIP](https://raw.githubusercontent.com/Dayvigo/taobao-muse/main/taobao.zip) を展開し、taobao フォルダを ~/workspace/custom-skills/ に置きます。旧統合版を併用する場合はスキルの重複起動に注意してください。[Muse 用の導入依頼文](Muse-install.txt) も利用できます。

~~~sh
cd ~/workspace/custom-skills/taobao
python3 -B scripts/search.py "机械键盘" --details 3
python3 -B scripts/search.py "小米手环" --contains NFC --details 3
# 一覧の url の値を指定
python3 -B scripts/search.py --detail "URL"
~~~

## 同一型番・指定仕様の参考相場

~~~sh
python3 -B scripts/search.py "罗技m170" --model "罗技M170" --spec "无线鼠标" --quote
python3 -B scripts/search.py "小米手环10 NFC" --quote
python3 -B scripts/search.py "小米手环" --model "小米手环10Pro" --spec NFC --quote --market taobao
python3 -B scripts/search.py "机械键盘" --all-details
~~~

- --model に数字を含む型番、--spec に仕様を指定します。複数の --spec はすべて必須です。小米手环の世代・Pro・NFC や「罗技M170 无线鼠标」形式は自動分解できます。一般の商品では明示指定を推奨します。
- --quote は絞り込み後の最大20件を1秒以上の間隔で詳細照合します。--details N で件数を絞れます。通常検索では既定0件、--all-details で全候補を最大20件確認します。詳細取得に失敗すると以降の照合を停止します。
- 型番や仕様の不一致、既知の付属品や混在表記は excluded に記録します。商品IDと店舗表示名で重複を除き、一覧と詳細のID・単一価格が一致した市場確認済みの商品を各店先頭1件まで採用します。市場別の件数は market_counts に出ます。--market taobao または --market tmall で集計を限定できます。既定は両市場です。
- flags の possible_placeholder は99,999元以上、9,999・8,888・6,666・0.01元を念のため除外する判定です。正規の高額品も除外される場合があります。price_mismatch では display_cny と detail.display_cny の両方を残します。
- 3店舗以上で quote.status が ok となり、中央値・最小値・最大値・平均値を人民元で返します。最高値が最安値の3倍以上なら wide_spread が true になります。条件不足は target_incomplete、件数不足は insufficient_samples とし、相場値を返しません。
- タイトルの一致を使った推定です。表記ゆれ、付属品、複数モデルを完全には識別できません。指定していない色や容量、選択後のSKU価格、送料、在庫、成約額は未確認です。samples の公式リンクを確認してください。

## 検索範囲

淘宝海外公式が用意したキーワード別一覧の初期表示分を使います。複合語で転送された場合、対応する一般名や先頭語で1回だけ取り直してタイトルを絞り込みます。fallback_from に元の結果を残します。--base で代替語を指定でき、--exact で再検索を止められます。--contains は一部の簡繁字体を統一した部分一致です。no_local_match は取得範囲内の不一致です。

アクセス確認や転送先には進みません。応答形式や地域、通信環境により利用できない場合があります。検索回数の無制限は保証されません。実行例と判断基準は [SKILL.md](taobao/SKILL.md) を参照してください。

リポジトリ直下で python3 -B -m unittest discover -s tests を実行するとオフラインで検証できます。
