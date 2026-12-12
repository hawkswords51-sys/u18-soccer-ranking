"""手動配置用 Google AdSense ディスプレイ広告コンポーネント（共通ヘルパー）。

2026-12-12 新設:
  自動広告の「ページ内フォーマット（バナー広告・関連する検索）」をオフにし、
  対戦表や順位表・見出し直下への割り込みをなくしたうえで、
  レイアウトが崩れない「セクションとセクションの区切り」だけに手動配置するための共通モジュール。

  ⚠️ 注意:
  - <ins class="adsbygoogle"> の属性や push() スクリプトは Google 発行コードをそのまま使用する。
  - CSS の display:none 等で広告を隠すことは AdSense ポリシー違反になるため絶対に行わない。
  - 各ページの <head> にはすでに adsbygoogle.js が読み込まれているため、ここでは重複読込しない。
"""

ADSENSE_CLIENT = "ca-pub-6953440022497606"
DISPLAY_AD_SLOT = "4325605734"


def render_ad_block(
    slot: str = DISPLAY_AD_SLOT,
    label: str = "スポンサーリンク",
    indent: str = "      ",
) -> str:
    """セクション区切り用の手動ディスプレイ広告HTMLを返す。"""
    p = indent
    return (
        f'{p}<aside class="ad-slot-box" aria-label="広告">\n'
        f'{p}  <div class="ad-slot-box__label">{label}</div>\n'
        f'{p}  <ins class="adsbygoogle"\n'
        f'{p}       style="display:block"\n'
        f'{p}       data-ad-client="{ADSENSE_CLIENT}"\n'
        f'{p}       data-ad-slot="{slot}"\n'
        f'{p}       data-ad-format="auto"\n'
        f'{p}       data-full-width-responsive="true"></ins>\n'
        f'{p}  <script>(adsbygoogle = window.adsbygoogle || []).push({{}});</script>\n'
        f'{p}</aside>\n'
    )
