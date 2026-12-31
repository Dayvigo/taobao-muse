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

## 取得範囲

公式が用意したキーワード別ページの初期表示分を読み取ります。通常の全文検索とは範囲が異なり、複合語で redirect が返る場合があります。--contains は取得済みタイトルに対する部分一致で、複数指定すると全条件を適用します。簡体字と繁体字は区別します。

--details は絞り込み後の先頭から0〜20件を商品IDで照合します。詳細取得が失敗したら以降の照合は停止します。市場区分は詳細で確認できた taobao と tmall を分け、未確認は unknown とします。display_cny は公式の人民元表示額です。detail 内の価格と一覧が違う場合、単一価格同士なら price_match が false になります。送料、割引条件、在庫、最終購入額は保証できません。

アクセス確認や転送先には進みません。応答形式や地域、通信環境により利用できない場合があります。検索回数の無制限は保証されません。実行例と判断基準は [SKILL.md](taobao/SKILL.md) を参照してください。

リポジトリ直下で python3 -B -m unittest discover -s tests を実行するとオフラインで検証できます。
