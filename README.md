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

## 事前登録なしで取扱店を探す

~~~sh
python3 -B scripts/search.py "小米手环9 NFC" --discover --fresh
python3 -B scripts/search.py "罗技m170" --model "罗技M170" --spec "无线鼠标" --discover --fresh
~~~

--discover は相場計算と店舗探索を有効にする。既定は6店舗。--fresh は既存の店舗IDを一切読み書きしない。prior_shop_count が0であることを確認する。商品名から型番と仕様を抽出し、一般商品では --model と --spec を明示する。--extra で別名を追加できる。型番や仕様が曖昧なときは確認を優先する。

公式ページの公開属性一覧から仕様に合う検索条件を選び、pvids を付けて商品を探す。sort、priceRange、ブラウザ、APIキーは使わない。--no-filters、--regional との併用は不可。sources の property_name、parameters_match、new_ids を確認する。属性の指定が無視され同じページが続けば、その検索語の残りの属性を省く。属性は発見の手掛かりに限り、仕様は個々の商品で確認する。指定型番・仕様の一致候補がある店を優先し、別世代や複数仕様を扱う店も探索する。

複数仕様で価格が取れない場合は同じ商品の公式中国語ページ（www.taobao.com/list/item/）と英語ページ（world.taobao.com/lang/en-us/item/）も調べる。商品IDと店舗IDを照合し、SKU名と人民元の価格が確認できたものだけを検討する。sku_checks の alternate_pages に結果を残す。レビューや現地通貨の換算価格はSKU価格として使わない。認証要求やアクセス検証で停止する。

### 参考値と通常の相場を分ける

一覧と詳細で価格が違った商品は price_mismatch のまま通常の quote から除く。--discover で採用不足の場合に限り、価格差のある候補があれば、世界向け・中国本土向け・英語版の公式詳細を照合する。商品ID、店舗ID、市場、単一価格が3ページとも一致した商品を各店1件だけ採る。価格付きSKUの選択が必要なものは含めない。

detail_reference.status が reference_only なら、通常の相場は算出不可と明記し、補足として「公式詳細3表示で一致した参考額」と店舗数・中央値・一覧との価格差を示す。同一商品の3表示は1店舗分であり、独立した3店舗ではない。異なる3店舗未満なら参考中央値も算出しない。タイトルで照合した仕様の表示額であり、SKU選択後の支払額は未確認。price_checks に照合したURLを記録する。

## カテゴリ別に店舗IDを保存する

~~~sh
python3 -B scripts/search.py "小米手环9 NFC" --discover --category smart-bands
python3 -B scripts/search.py "罗技m170" --model "罗技M170" --spec "无线鼠标" --discover --category mice
~~~

継続調査では --fresh を外し、商品カテゴリごとに固定した --category 名を使う。保存先は ~/workspace/taobao-shops/shops-カテゴリ名.json。--book-dir でフォルダを変更できる。初回は空の状態から始め、以降は同じカテゴリの店舗IDだけを引き継ぐ。--shop-book を直接指定する従来の方法も利用可能。価格と商品情報は保存せず、調査ごとに公式から取得する。集計対象外の店舗と取扱実績のある店舗を混同しない。

## 店舗IDを使った再訪とSKUの確認

~~~sh
python3 -B scripts/search.py "小米手环10 NFC" --shops 15 --shop-pages 2 --shop-book ~/workspace/band-shop-ids.json --also-model "小米手环9" --quote --extra "小米手环11" --extra "小米手环10正品"
~~~

--shop-book は省略可能。指定した専用JSONに店舗IDだけを保存し、以前一致した店舗（matched）、未確認店舗（pending）、新しく見つけた店舗、訪問済み店舗（visited）の順に調べる。新規店舗は指定型番やNFCに言及した店舗を優先する。ファイルがなければ空から開始する。IDリストは商品系列ごとに分け、過去の価格・商品情報・日時・ログイン情報は保管しない。結果JSONは別ファイルに出力し、IDファイルをリダイレクト先にしない。毎回公式の現行ページを取り直す。配布ZIPにユーザーの店舗履歴は含めない。

--shop-pages は1〜8で既定1。2以上では店舗だけに page を指定する。並び替えと価格帯の指定は行わない。公式の pageNo が一致し新しい商品IDを確認できた場合だけ追加する。page_not_confirmed が出たら以降のページ送りは中止する。総ページ数の表示だけでは2ページ目を取得できたと扱わない。

店舗で条件に合う商品を見つけたら次の店へ進む前に詳細を照合する。アクセス検証・認証要求があれば以降の通信は停止し、既に確認できた結果に partial を付ける。3店舗未満では相場を出さない。訪問上限やページ送りの失敗も明記する。

仕様不明・複数仕様の候補は機種ごとに最大5件を詳細確認する（詳細照合の上限内）。sku_checks を確認する。構造化されたSKU名・ID・人民元価格が明示され、型番と仕様が一意に一致し、一覧・詳細の単一価格とも一致するときだけ集計に含める。レビューの skuInfo や代表価格から選択後の価格を推定しない。実測した複数仕様ページではSKU別価格を確認できなかった。SKU情報がない商品ではタイトルと表示価格による参考相場と明記する。

## 商品詳細と店舗一覧から探す

~~~sh
python3 -B scripts/search.py "小米手环10 NFC" --shops 12 --also-model "小米手环9" --quote --extra "小米手环11" --extra "小米手环10正品"
~~~

--shops N は型番を指定し、1〜24店舗を上限に公開ページを探索します。--no-filters が自動で有効になります。--window、--exact、検索一覧の --pages 2 以上とは併用できません。一般の商品には --model と --spec を指定します。小米手環では別世代の本体を売る店舗も探し、価格は指定した機種・仕様で判定します。

1. 公式一覧から関連する商品の店舗IDを抽出します。先頭2店舗とID未確認の候補は商品詳細も開き、店舗IDと、公開されていれば構造化された関連商品欄を確認します。詳細ページに関連記事だけがある場合は商品に数えません。
2. 公式の店舗ページ /dianpu/ の店舗IDを照合し、既定では初期表示の一覧を1回だけ読みます。店舗で見つけた商品から他の店舗へ再帰的に移動しません。初期表示に全商品が含まれるとは限りません。
3. 商品IDを統合後、型番・仕様に一致する候補を機種ごとに最大20件まで詳細照合します。店舗IDと店舗表示名の重複を除きます。--also-model は小米手環専用で、同じ仕様の別世代を共通の取得結果から集計します。結果は quote と comparison.quote に分かれます。

shop_visits の via は店舗の発見経路です。shop_rows は店舗一覧の延べ件数、shop_new_ids はそこから増えたID数、related_new_ids は詳細ページの関連商品欄から増えたID数です。collection_stop や detail_stop は停止理由を示します。アクセス検証を検出した場合は後続の通信を中止します。部分取得では quote.partial が true になります。認証情報は使用しません。

## 地域別の公開一覧を横断する

~~~sh
python3 -B scripts/search.py "小米手环10 NFC" --quote --regional --no-filters
python3 -B scripts/search.py "小米手环9 NFC" --quote --regional --no-filters
~~~

--regional は拡張検索を有効にし、淘宝公式ページの alternate リンクにある12地域（my、sg、vn、mo、jp、au、kr、th、nz、ca、ph、kh）の world.taobao.com サブドメインと通常版を対象にします。起点は検索語ごとに変え、同じ商品の並びが繰り返されたら残りの地域へのリクエストを省きます。地域ごとの品ぞろえが異なる保証はありません。検索語は対応する簡体字・繁体字の両方を試します。変換は商品名に多い文字の小辞書で、辞書外の別名は --extra で追加できます。

--no-filters は一覧の並び替え・価格帯・ページ指定を送らず、キーワードを含む公開パスだけで取得します。--window や --pages 2 以上との併用はできません。どの地域からでも商品IDで統合し、詳細は world.taobao.com で照合します。比較には Yuan の価格欄を使い、現地通貨の換算額は使いません。

- region_counts は地域ごとのリクエスト数、読み込んだ延べ商品数、初出ID数を示します。初出ID数は検索順に依存します。
- sources の parameters_match は要求した並び順・価格帯・ページ番号と応答メタデータの一致を示します。実際の効果は new_ids と same_order_as（同じID列を初めて返した配列位置）で確認します。parameter_mismatches に不一致の数が出ます。
- 並び替え、価格帯、同じ検索語の地域巡回を別々に扱います。既出の同じID列を2回続けて受け取るとその組の残りを省き、skipped_repeats に記録します。別の語の検索は続けます。早期停止で未確認地域が残る場合があります。
- 地域別検索は一覧最大48要求、詳細最大20件です。公式ページに地域差や転送があるため、3店舗未満なら参考相場を算出しません。

## 旧型番の拡張検索

~~~sh
python3 -B scripts/search.py "小米手环10 NFC" --quote --expand --pages 2 --window 200-300 --window 300-400 --window 250-350 --window 350-450
~~~

--expand は元の語、型番、空白を除いた語、型番と仕様を結合した語、小米手環の場合は一般名や「版」付きの語を自動生成し、価格昇順・降順と信用順も試します。--extra で別表記を最大5つ追加できます。型番の判定条件は変えません。候補は商品IDで統合し、複数の一覧で異なる価格なら listing_price_conflict として集計から外します。

--window は候補発見用に指定する価格帯です。最大5つ指定でき、各帯で売上順・価格昇順・降順を要求します。公式ページが帯外の価格を返す場合もあります。指定帯による偏りが生じるので必ず検索条件を添えてください。価格で集計対象を切り捨てる機能ではありません。

--pages は1〜5、既定1。2ページ目以降は公式の応答内の pageNo が一致した場合だけ採用します。検証時は2を指定しても1が返ったため、page_not_confirmed と記録して以降のページ送りを中止しました。並び替えと別キーワードの処理は続きます。--extra、--window、--pages 2 以上は拡張検索を有効にします。--exact との併用はできません。

通常の拡張検索の一覧は最大32リクエスト、詳細は最大20件です。sources の requested_sort と sort、requested_page と page_no で実際の応答を確認できます。accepted は重複を含む読み込み数、new_ids は新規ID数、duplicates は統合した重複数、unfiltered_count は統合後の候補数です。source_indexes は sources の0始まりの位置です。collection_stop または detail_stop があれば部分結果です。

## 中央値と外れ値

quote.reference_cny に全採用店舗の中央値を返します。5店舗以上なら四分位数を端点込みの線形補間で求め、四分位範囲の1.5倍を第1四分位より下、第3四分位より上に加えた区間の外にある価格を outlier_analysis.ids に記録します。元の価格と統計を残し、除外後も3店舗以上なら without_outliers に比較用の中央値・平均・範囲を載せます。極端な値でも誤掲載とは断定できません。

## 検索範囲

淘宝海外公式が用意したキーワード別一覧の初期表示分を使います。複合語で転送された場合、対応する一般名や先頭語で1回だけ取り直してタイトルを絞り込みます。fallback_from に元の結果を残します。--base で代替語を指定でき、--exact で再検索を止められます。--contains は一部の簡繁字体を統一した部分一致です。no_local_match は取得範囲内の不一致です。

アクセス確認や転送先には進みません。応答形式や地域、通信環境により利用できない場合があります。検索回数の無制限は保証されません。実行例と判断基準は [SKILL.md](taobao/SKILL.md) を参照してください。

リポジトリ直下で python3 -B -m unittest discover -s tests を実行するとオフラインで検証できます。
