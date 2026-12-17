from src.storeFetcher import StoreFetcher

HTML = """
<a class="search_result_row" href="https://store.steampowered.com/app/10/G/" data-ds-appid="10" data-ds-itemkey="App_10">
  <span class="title">Cheap Game</span><div class="discount_final_price">0,49€</div></a>
<a class="search_result_row" href="https://store.steampowered.com/app/11/F/" data-ds-appid="11" data-ds-itemkey="App_11">
  <span class="title">Free Game</span><div class="discount_final_price">Free</div></a>
<a class="search_result_row" href="https://store.steampowered.com/sub/99/" data-ds-packageid="99" data-ds-appid="1,2,3" data-ds-itemkey="Sub_99">
  <span class="title">Pack</span><div class="discount_final_price">1 299,00€</div></a>
<a class="search_result_row" href="x" data-ds-appid="5" data-ds-itemkey="Weird_5">
  <span class="title">Unknown</span><div class="discount_final_price">1,00€</div></a>
"""


def test_parse_rows_filters_and_types():
    rows = StoreFetcher._parse_rows(HTML)
    assert [(r["kind"], r["id"]) for r in rows] == [("App", "10"), ("Sub", "99")]
    assert rows[0]["price"] == 0.49
    assert rows[1]["app_ids"] == [1, 2, 3]
    assert rows[1]["price"] == 1299.0
