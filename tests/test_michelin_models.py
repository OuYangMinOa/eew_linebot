from datetime import date

from eew_linebot.michelin.models import Notice, Outcome, Venue, parse_result


def outcome(tool_results, name: str) -> Outcome:
    result = parse_result(tool_results[name]["text"], tool_results[name]["is_error"])
    assert isinstance(result, Outcome), result
    return result


def test_fortnight(tool_results):
    out = outcome(tool_results, "fortnight")
    assert out.party == 2
    assert out.covered[0] == date(2026, 11, 29) and len(out.covered) == 14
    assert out.with_slots == 25 and len(out.venues) == 20
    assert out.hours_ago == 1 and out.checked_at.strftime("%Y-%m-%d %H:%M") == "2026-11-29 11:02"

    mipon = out.venues[0]
    assert (mipon.name, mipon.stars, mipon.area) == ("米香", 1, "台北市中山區")
    assert mipon.booking.startswith("https://www.tablecheck.com/")
    assert mipon.map_link == "https://ouyang.app/michelin?r=mipon"
    # 網站一天最多列 12 個、一家最多列 7 天：多的只給總數和日期
    monday = mipon.days[date(2026, 11, 30)]
    assert len(monday.times) == 12 and monday.total == 16
    assert monday.times[:2] == ("11:30", "11:45")
    assert len(mipon.days) == 7 and len(mipon.open_days) == 14
    assert mipon.first == (date(2026, 11, 29), "13:00")


def test_new_slots(tool_results):
    out = outcome(tool_results, "fortnight")
    yage = next(v for v in out.venues if v.name == "雅閣")
    assert yage.new == frozenset({(date(2026, 12, 1), "12:00")})
    assert yage.fresh(date(2026, 12, 1)) == {"12:00"}
    assert yage.fresh(date(2026, 12, 2)) == set()
    assert out.new_count == 1


def test_restaurant_reasons(tool_results):
    palais = outcome(tool_results, "le_palais").venues[0]
    assert palais.stars == 3 and palais.first is None
    assert palais.unavailable[date(2026, 12, 1)] == "額滿"
    assert palais.unavailable[date(2026, 11, 30)] == "公休"
    # 分機撥不進去
    assert palais.tel() == "tel:0221819950"


def test_notices(tool_results):
    party = parse_result(tool_results["party_error"]["text"], True)
    assert isinstance(party, Notice) and party.kind == "party"
    assert party.parties == (2, 4, 6) and "3 位" in party.text

    out_of_range = parse_result(tool_results["range_error"]["text"], True)
    assert out_of_range.kind == "range"
    assert out_of_range.covered == (date(2026, 11, 29), date(2026, 12, 12))
    assert "11/29（日）～12/12（六）" in out_of_range.text

    no_match = parse_result(tool_results["no_match"]["text"], False)
    assert no_match.kind == "no_match" and "鼎泰豐" in no_match.text
    # 寫給 AI 的話不給人看
    assert "michelin_search" not in no_match.text

    assert parse_result("查太多次了：每分鐘最多 30 次，等一下再試", True).kind == "rate"
    assert parse_result("最新一次的空位資料查的日子都過了，家裡電腦上的爬蟲可能沒在跑", True).kind == "stale"
    generic = parse_result("party 要是人數，例如 2；可以改查最接近的人數", True)
    assert generic.kind == "error" and generic.text == "party 要是人數，例如 2"


def test_unsafe_links_are_dropped():
    result = parse_result(
        '{"party": 2, "days_covered": "2026-11-29", "dates": "2026-11-29", "restaurants": ['
        '{"name": "X", "booking": "javascript:alert(1)", "map_link": "https://ouyang.app/michelin?r=x"}]}',
        False,
    )
    venue = result.venues[0]
    assert venue.booking == "" and venue.link == ""
    assert venue.map_link.startswith("https://")


def test_only_exact_name(tool_results):
    out = outcome(tool_results, "sushi")
    assert len(out.venues) == 3
    assert out.only("壽司") is out
    assert [v.name for v in out.only("明壽司").venues] == ["明壽司"]
    assert [v.name for v in Outcome(2, (), (), "", (Venue("A"), Venue("A Cut"))).only("a").venues] == ["A"]
