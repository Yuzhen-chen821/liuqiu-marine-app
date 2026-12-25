# 資料來源與座標採用紀錄

查核／取得日期：2026-12-24。GeoJSON 幾何座標一律為 `[經度, 緯度]`。

| 項目 | 查得資料／座標 | 採用情況與理由 | 來源 |
|---|---|---|---|
| 花瓶岩 | 海洋保育署珊瑚監測報告：22.355079N, 120.381718E | 採用報告測點座標；大鵬灣管理處景點頁提供位置與地景描述，但搜尋結果未提供數值座標。測點可能不等同遊憩入口，需留意。 | [海洋保育署報告](https://www.oca.gov.tw/filedownload?file=research%2F202401261156590.pdf&filedisplay=%E3%80%8C111-112%E5%B9%B4%E7%8F%8A%E7%91%9A%E7%9B%A3%E6%B8%AC%E8%AA%BF%E6%9F%A5%E8%A8%88%E7%95%AB%E3%80%8D%E6%88%90%E6%9E%9C%E5%A0%B1%E5%91%8A.pdf&flag=doc)、[大鵬灣管理處](https://www.dbnsa.gov.tw/zh-tw/attraction/AttractionPage?a=222) |
| 美人洞 | 大鵬灣管理處：120.37318E, 22.35379N；海洋保育署珊瑚監測點：120.370940E, 22.352746N | GeoJSON 採管理處景點頁座標，因該頁直接對應遊憩景點；另列監測點差異，兩者約相距 0.28 km，可能代表不同測點／入口。 | [大鵬灣管理處](https://www.dbnsa.gov.tw/zh-tw/attraction/AttractionPage?a=186)、[海洋保育署報告](https://www.oca.gov.tw/filedownload?file=research%2F202401261156590.pdf&filedisplay=%E3%80%8C111-112%E5%B9%B4%E7%8F%8A%E7%91%9A%E7%9B%A3%E6%B8%AC%E8%AA%BF%E6%9F%A5%E8%A8%88%E7%95%AB%E3%80%8D%E6%88%90%E6%9E%9C%E5%A0%B1%E5%91%8A.pdf&flag=doc) |
| 厚石裙礁 | 海洋保育署珊瑚監測報告：22.325626N, 120.366081E | 採該地名測點；官方管理處描述其為東南沿海一帶地形，測點代表性仍需確認。 | [海洋保育署報告](https://www.oca.gov.tw/filedownload?file=research%2F202401261156590.pdf&filedisplay=%E3%80%8C111-112%E5%B9%B4%E7%8F%8A%E7%91%9A%E7%9B%A3%E6%B8%AC%E8%AA%BF%E6%9F%A5%E8%A8%88%E7%95%AB%E3%80%8D%E6%88%90%E6%9E%9C%E5%A0%B1%E5%91%8A.pdf&flag=doc)、[大鵬灣管理處行程說明](https://www.dbnsa.gov.tw/zh-tw/experience/JourneyPage?a=344) |
| 小琉球浮標 46714D | 120.377770E, 22.316940N；站表位置為大福漁港外海南南東方約 2 公里、水深約 100 公尺 | 官方中央氣象署站表與提供的參考座標一致，採用官方站表值。 | [中央氣象署海象觀測站資料](https://oceanapi.cwa.gov.tw/restapi/v2/static/station/station_info.html) |
| 蛤板灣 | 管理處資料確認海灘位於西部蛤板至烏鬼洞一帶；未核實到可直接採用的景點點座標 | 不放入 GeoJSON，待官方數值座標或可核對的政府圖資。 | [大鵬灣管理處](https://www.dbnsa.gov.tw/Attraction/AttractionPage?a=231) |
| 中澳沙灘 | 管理處資料確認位於琉球嶼東北側；海洋保育署監測報告列中澳沙灘 22.352N, 120.387E | 監測座標僅三位小數且屬監測站點；尚未確認與遊憩沙灘定位點相同，暫不納入。 | [海洋保育署報告](https://www.oca.gov.tw/filedownload?file=research%2F202503121409200.pdf&filedisplay=112-113OCA_ClosureReprot_compressed.pdf&flag=doc)、[大鵬灣管理處](https://www.dbnsa.gov.tw/attraction/AttractionPage?a=254) |
| 杉福漁港 | 政府旅遊內容及官方圖資可確認港口位於小琉球西側／西北側；目前未查得可核對的港區點座標 | 不從地圖目測或第三方來源推算座標，待確認。 | [交通部觀光署多媒體資料](https://media.taiwan.net.tw/en-us/portal/travel/details/attraction_a15010400h_000487) |
| 大福漁港 | 大鵬灣管理處確認港口位於大福村東岸；目前未查得可核對的港區點座標 | 不使用未核實的點位，待確認。 | [大鵬灣管理處](https://www.dbnsa.gov.tw/zh-tw/attraction/AttractionPage?a=251) |

## 座標差異說明

- 美人洞：管理處遊憩景點座標與海洋保育署珊瑚監測座標約相差 0.28 公里。採管理處景點頁座標，並保留差異供後續核對。
- 花瓶岩與厚石裙礁採海洋保育署報告的調查測點。調查點可能代表珊瑚監測位置，不一定是遊客入口或整個地景的中心。
- 中澳沙灘亦有海洋保育署監測位置，但精度及點位用途不足以確認為遊憩定位點，因此未納入。

## 待確認項目

蛤板灣、中澳沙灘、杉福漁港、大福漁港尚缺足以確認為遊憩點／港區代表位置的官方數值座標。花瓶岩及厚石裙礁目前採用的是監測測點，需確認其作為景點代表點是否合適。故目前 GeoJSON 不含全部八個指定景點。
