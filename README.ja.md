# geometric-ir（日本語の概要）

産業CAD（STEP / OCCT XDE）、シーン記述（OpenUSD）、幾何・工学検証ツールの間で、**要素の対応関係・推論結果・変換来歴（近似や欠落）**を保持する軽量な中間表現（IR）です。

正式な文書は英語です。詳細は [README.md](README.md) を参照してください。

## 現状（v0.1.3、実験的リリース）
- スコープ定義、データモデル仕様、検証報告の最小契約仕様、およびアーキテクチャ決定記録（ADR 0001〜0009）を策定済みです。
- 純Pythonのデータモデル、厳密なJSON読み書き、スキーマ検証（JSON Schemaも公開）と、コア専用（ネイティブ依存なし）／アダプタ（OCCT・OpenUSD）の2つの pixi 環境を用意しました。OCCTアダプタ（STEP → `.ir.json`）と改版間の部品出現照合も実装済みで、cad-to-usd-bridge の合成改版ペア9組で判断がすべて一致することを確認しています。さらに、IRだけから面の関係（平行・垂直・同一平面・同軸）を推論する独立解析器と、命題を数値検査して証拠の種類付きの検証報告を出す実験的な検査器を実装しました。cad-to-usd-bridge は geometric-ir 経由で STEP を読み込み、部品を照合します。USD を書き出すたびにその IR を隣に保存し、USD の各プリムと各三角形に IR の ID を記録するので、IR 上の検査結果を USD のどの部分に当たるかまでたどれます（`cad2usd locate`、[bridge の ADR 0010](https://github.com/moha358/cad-to-usd-bridge/blob/main/docs/adr/0010-link-usd-to-geometric-ir.md)）。アセンブリが直接持つソリッドは部品として読み込みます（[ADR 0009](docs/adr/0009-assembly-level-solids-as-parts.md)、`schema_version` 0.2）。main ブランチ（未リリース）では、円筒面の一周角と軸方向の範囲を記録し（`schema_version` 0.3）、一周する内向き円筒面を穴の候補として推定します。部品をまたぐ同軸の一覧は `geometric-ir bores` で出せます（[ADR 0010](docs/adr/0010-cylindrical-bore-candidates.md)）。その他の特徴候補や区間演算・SMT・形式証明のバックエンドは未実装です（[ROADMAP.md](ROADMAP.md)、[既知の制約](docs/known-limitations.md)）。

## 設計方針
1. **既存規格を置き換えない**: STEP AP242、OCCT XDE、OpenUSD の代替ではなく、変換や解析をまたいで来歴と対応を追跡するための補助層に徹します。
2. **情報の由来の分離**: CADから直接読み取った観測事実（`observed`）、許容誤差付きで推定した特徴・幾何関係（`inferred`）、外部から与えた要求・命題（`asserted`）を混同しません（[ADR 0003](docs/adr/0003-epistemic-separation-and-mesh-boundary.md)）。
3. **純Pythonコアとアダプタ分離**: IRの読み書き・スキーマ検証・改版差分照合・検証報告契約は `OCP` や `usd-core` なしで動作する純Pythonとし、ネイティブ依存はオプショナルなアダプタに閉じ込めます（[ADR 0001](docs/adr/0001-core-dependency-boundary-and-distribution.md)）。
4. **実利用からの抽出**: [cad-to-usd-bridge](https://github.com/moha358/cad-to-usd-bridge) の再取込・改版照合基盤と、独立した幾何・位相解析の双方が同じIRを利用し、誤継承ゼロの評価指標を損なわないことを検証条件とします（[ADR 0004](docs/adr/0004-staged-integration-with-cad-to-usd-bridge.md)）。

## ライセンス
Apache-2.0（[LICENSE](LICENSE), [NOTICE](NOTICE)）。
