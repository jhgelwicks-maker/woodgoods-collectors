"""Offline checks for Crawl Organizer (collectors/organizers/): extractors, page finding, event rows, organizer record,
the vendor-contact rule and matching. A small fake organizer site with made-up .test contacts; no network."""
import datetime as dt
import json

from collectors.organizers import extract as X
from collectors.organizers import crawl as C
from collectors.organizers import registry as R
from collectors.organizers import match as M

TODAY = dt.date(2026, 10, 22)

HOME = """<html><body><nav><a href="/tournaments/">Tournaments</a> <a href="/contact-us/">Contact</a>
<a href="/become-a-vendor/">Vendors</a> <a href="https://www.facebook.com/x">fb</a>
<a href="https://www.tourneymachine.com/Public/Results/Tournament.aspx?IDTournament=h1">Brackets</a></nav>
<footer>info@laxevents.test | (410) 555-0134</footer></body></html>"""
LIST = """<html><body><h1>Boys Tournaments</h1>
<div class="card"><h3>Boys Fall Brawl</h3><p>Saturday, November 7th - 8th, 2026</p><p>Classes: 2030 2031</p>
<p>Bell Branch Park 1301 Bell Branch Way Crofton, MD 21114</p><a href="/event/fall-brawl/">View Details</a></div>
<div class="card"><h3>Girls Winter Sixes</h3><p>Dec 12, 2026</p><p>Capped at 48 teams. U12 U14</p>
<a href="/event/winter-sixes/">Register</a></div>
<div class="card"><h3>Summer Skills Camp</h3><p>July 6, 2027</p></div>
<div class="card"><h3>Spring Opener 2026</h3><p>March 2, 2026</p></div>
</body></html>"""
DETAIL = """<html><body><h1>Boys Fall Brawl</h1><p>November 7 - 8, 2026</p><p>Games 8:00 AM to 5:30 PM both days.</p>
<p>Location: Bell Branch Park</p></body></html>"""
SIXES = """<html><body><h1>Girls Winter Sixes</h1><p>December 12, 2026</p>
<p>Held at Centercourt Club, 185 Amboy Rd, Morganville, NJ 07751</p></body></html>"""
CONTACT = """<html><body><p>Questions? <a href="mailto:director@laxevents.test">Email us</a> or call 410.555.0199</p></body></html>"""
VENDOR = """<html><body><h2>Become a Vendor</h2><p>Vendor Coordinator: Jordan Smith, vendors@laxevents.test, (410) 555-0177.
Booths are 10x10.</p></body></html>"""
PAGES = {"https://laxevents.test/": HOME, "https://laxevents.test/tournaments/": LIST,
         "https://laxevents.test/event/fall-brawl/": DETAIL, "https://laxevents.test/event/winter-sixes/": SIXES,
         "https://laxevents.test/contact-us/": CONTACT, "https://laxevents.test/become-a-vendor/": VENDOR}


class FakeFetch:
    pages = 0
    def get(self, url):
        self.pages += 1
        return PAGES.get(url)


ORG = {"slug": "test-lax", "name": "Test Lacrosse Events", "canon": "test lacrosse", "website": "https://laxevents.test/",
       "scraper": None, "qualifies_vendor": True}


def test_dates_handle_weekdays_ordinals_ranges_and_october():
    assert X.find_dates("Saturday, November 7th - 8th, 2026", TODAY) == [(dt.date(2026, 11, 7), dt.date(2026, 11, 8))]
    assert X.find_dates("October 10 - 11, 2026", TODAY)[0] == (dt.date(2026, 10, 10), dt.date(2026, 10, 11))
    assert X.find_dates("Dec 30, 2026 - Jan 2, 2027", TODAY)[0] == (dt.date(2026, 12, 30), dt.date(2027, 1, 2))
    assert X.find_dates("March 14 - 15", TODAY)[0][0] == dt.date(2027, 3, 14)        # no year: next occurrence


def test_address_city_venue_ages_gender_teams_times():
    text = "Classes: 2028 2029 2030 2031 Capelli Sport Complex 1659 Wayside Rd Tinton Falls, NJ 07712 View Details"
    addr = X.find_addresses(text)[0]
    assert addr == "1659 Wayside Rd Tinton Falls, NJ 07712"                           # not "2031 Capelli ..."
    assert X.venue_before(text, addr) == "Capelli Sport Complex"
    assert X.find_city_states("Bryant University Providence, RI; College Park, MD") == ["Providence, RI", "College Park, MD"]
    assert X.ages_gender("Girls Prelim October 24, 2026 Classes: 2030 2031", 2026) == ("2030–2031", 2030, 2031, "girls")
    assert X.find_team_count("Capped at 48 teams") == 48 and X.find_team_count("Team cap: 64") == 64
    assert X.find_times("Games 8:00 AM to 5:30 PM") == ("8:00 AM", "5:30 PM")


def test_contacts_and_vendor_contact():
    assert X.find_emails(CONTACT) == ["director@laxevents.test"]
    assert X.find_phones("call 410.555.0199") == ["(410) 555-0199"]
    vc = X.vendor_contact("Vendor Coordinator: Jordan Smith, vendors@laxevents.test, (410) 555-0177. Booths are 10x10.")
    assert vc == {"name": "Jordan Smith", "email": "vendors@laxevents.test", "phone": "(410) 555-0177"}


def test_discover_classifies_links_and_records_platforms():
    found = C.discover(HOME, "https://laxevents.test/")
    assert found["events"] == ["https://laxevents.test/tournaments/"]
    assert found["contact"] == ["https://laxevents.test/contact-us/"]
    assert found["vendor"] == ["https://laxevents.test/become-a-vendor/"]
    assert len(found["platforms"]) == 1 and "tourneymachine" in found["platforms"][0]


def test_crawl_organizer_end_to_end():
    res = C.crawl_organizer(ORG, fetch=FakeFetch(), today=TODAY)
    evs = {e["name"]: e for e in res["events"]}
    assert set(evs) == {"Boys Fall Brawl", "Girls Winter Sixes"}                       # camp and past event dropped
    brawl, sixes = evs["Boys Fall Brawl"], evs["Girls Winter Sixes"]
    assert (brawl["start"], brawl["end"]) == (dt.date(2026, 11, 7), dt.date(2026, 11, 8))
    assert brawl["address"] == "1301 Bell Branch Way Crofton, MD 21114" and brawl["venue_name"] == "Bell Branch Park"
    assert brawl["city_states"][0] == "Crofton, MD" and brawl["gender"] == "boys" and brawl["grad_year_min"] == 2030
    assert (brawl["start_time"], brawl["end_time"]) == ("8:00 AM", "5:30 PM")
    assert sixes["team_count"] == 48 and sixes["gender"] == "girls" and sixes["city_states"][0] == "Morganville, NJ"
    rec = res["organizer"]
    assert rec["main_email"] == "director@laxevents.test" or rec["main_email"] == "info@laxevents.test"
    assert rec["main_phone"] == "(410) 555-0134" and rec["vendor_page"].endswith("/become-a-vendor/")
    assert rec["vendor_contact"]["name"] == "Jordan Smith"


def test_vendor_contact_only_for_qualifying_organizers():
    res = C.crawl_organizer({**ORG, "qualifies_vendor": False}, fetch=FakeFetch(), today=TODAY)
    assert res["organizer"]["vendor_page"] and not any(res["organizer"]["vendor_contact"].values())


def test_event_rows_have_venues_and_no_contacts():
    res = C.crawl_organizer(ORG, fetch=FakeFetch(), today=TODAY)
    rows = [C.to_row(ORG, e) for e in res["events"]]
    brawl = next(r for r in rows if r["name"] == "Boys Fall Brawl")
    assert brawl["source"] == "org-test-lax" and brawl["venues"][0]["address"].startswith("1301 Bell Branch Way")
    assert "@laxevents.test" not in json.dumps(rows, default=str)                          # no emails in event rows


def test_registry_vendor_rule_uses_precedent_not_registrations(tmp_path):
    lines = [{"sport": "lacrosse", "source": "tourneymachine", "organizer_name": "Late Fill Lax", "team_count": 5,
              "expected_teams": 180, "state": "MD", "start_date": "2026-11-07"},
             {"sport": "lacrosse", "source": "tourneymachine", "organizer_name": "Tiny Lax", "team_count": 6, "state": "MD", "start_date": "2026-11-07"},
             {"sport": "lacrosse", "source": "tourneymachine", "organizer_name": "Hogan's", "team_count": 30, "state": "MD", "start_date": "2026-11-07"}]
    (tmp_path / "event_candidates.jsonl").write_text("".join(json.dumps(l) + "\n" for l in lines))
    orgs = {o["name"]: o for o in R.build(str(tmp_path), seed={})}
    assert orgs["Late Fill Lax"]["qualifies_vendor"] is True          # 5 registered today, 180 expected
    assert orgs["Tiny Lax"]["qualifies_vendor"] is False
    assert "Hogan's" not in orgs and orgs["Hogan's Lacrosse"]["events"] == 1   # merged into the known organizer


def test_match_marks_duplicates_and_confirms_placeholders(tmp_path):
    app = [{"source": "tourneymachine", "dedupe_key": "tourneymachine:h9", "sport": "lacrosse", "name": "2026 Fall Brawl",
            "organizer_name": "Test Lacrosse Events", "start_date": "2026-11-07", "state": "MD", "status": "open"},
           {"source": "recurrence", "dedupe_key": "recurrence:x:2026", "sport": "lacrosse", "name": "2025 Winter Sixes",
            "start_date": "2026-12-12", "state": "NJ", "status": "expected", "raw": {"gender": "girls"}}]
    (tmp_path / "event_candidates.jsonl").write_text("".join(json.dumps(l) + "\n" for l in app))
    res = C.crawl_organizer(ORG, fetch=FakeFetch(), today=TODAY)
    rows = [C.to_row(ORG, e) for e in res["events"]]
    results, summary = M.match_events(rows, str(tmp_path), today=TODAY)
    by = {r["name"]: r for r in results}
    assert by["Boys Fall Brawl"]["duplicate_of"] == "tourneymachine:h9"                 # already in the app
    assert by["Girls Winter Sixes"]["placeholder"]["dedupe_key"] == "recurrence:x:2026"
    assert summary["already_in_app"] == 1 and summary["new"] == 1


# ---- PrimeTime-style pages: same event on the homepage and a listing page, "&" and "/" dates, label rows ----
PT_HOME = """<html><body><a href="/events/">Events</a>
<div class="ev"><h3>Colonial Clash Nov. 14th / 15th, 2026</h3><p>Amherst, MA</p></div>
<div class="ev"><h3>Lone Star Cup Dec. 5th &amp; 6th, 2026</h3><p>Dates Arlington, TX</p></div>
<div class="ev"><h4>Attending College Coaches</h4><p>July 3, 2027</p></div>
<div class="ev"><h4>Location:</h4><p>July 7, 2027 Bryant University, Smithfield, RI</p></div>
</body></html>"""
PT_EVENTS = """<html><body>
<div class="ev"><h3>Colonial Clash</h3><p>November 14, 2026</p><p>UMass Amherst, 300 Massachusetts Ave, Amherst, MA 01003</p>
<a href="/colonial-clash/">Details</a></div></body></html>"""
PT_PAGES = {"https://pt.test/": PT_HOME, "https://pt.test/events/": PT_EVENTS, "https://pt.test/colonial-clash/": "<h1>Colonial Clash</h1>"}


class PTFetch:
    pages = 0
    def get(self, url):
        self.pages += 1
        return PT_PAGES.get(url)


def test_multi_day_dates_with_ampersand_slash_and_and():
    assert X.find_dates("Nov. 14th / 15th, 2026", TODAY)[0] == (dt.date(2026, 11, 14), dt.date(2026, 11, 15))
    assert X.find_dates("Dec. 5th & 6th, 2026", TODAY)[0] == (dt.date(2026, 12, 5), dt.date(2026, 12, 6))
    assert X.find_dates("June 26th and 27th, 2027", TODAY)[0] == (dt.date(2027, 6, 26), dt.date(2027, 6, 27))


def test_city_drops_label_words():
    assert X.find_city_states("Dates Arlington, TX; Where: Naples, FL") == ["Arlington, TX", "Naples, FL"]


def test_names_lose_their_dates_and_label_rows_are_dropped():
    assert C.clean_name("Laxtoberfest Oct. 25th, 2026") == "Laxtoberfest"
    assert C.JUNK_NAME.search(C.clean_name("Location:")) and C.JUNK_NAME.search("Attending College Coaches")


def test_same_event_on_two_pages_merges_into_one_with_the_full_dates():
    res = C.crawl_organizer({**ORG, "website": "https://pt.test/", "qualifies_vendor": False}, fetch=PTFetch(), today=TODAY)
    names = [e["name"] for e in res["events"]]
    assert sorted(names) == ["Colonial Clash", "Lone Star Cup"]                        # no duplicate, no label rows
    clash = next(e for e in res["events"] if e["name"] == "Colonial Clash")
    assert (clash["start"], clash["end"]) == (dt.date(2026, 11, 14), dt.date(2026, 11, 15))   # homepage "14th / 15th" kept
    assert clash["address"] == "300 Massachusetts Ave, Amherst, MA 01003"                     # listing page's address merged in
    star = next(e for e in res["events"] if e["name"] == "Lone Star Cup")
    assert star["city_states"][0] == "Arlington, TX" and star["end"] == dt.date(2026, 12, 6)


def test_two_same_day_events_side_by_side_stay_two_events():
    html = """<html><body><div class="grid">
    <div><div><h3><a href="/lax/">Laxtoberfest</a></h3></div><div><span>Oct. 25th, 2026</span></div></div>
    <div><div><h3><a href="/fc/">Fall Classic (Girls)</a></h3></div><div><span>Oct. 25th, 2026</span></div></div>
    </div></body></html>"""
    assert sorted(b["name"] for b in C.event_blocks(html, "https://pt.test/", TODAY)) == ["Fall Classic (Girls)", "Laxtoberfest"]


# ---- JavaScript-built lists: empty shell over plain HTTP, events only after rendering; start-here links ----
SHELL = "<html><body><nav><a href='/page/about'>About</a></nav><div id='programs'></div></body></html>"
JS_LIST = """<html><body><div id='programs'>
<div class="card"><h3><a href="https://register.jsorg.test/register.aspx?EventID=1">2026 Boys Fall Grand Prix</a></h3>
<p>Oct 24 - 25, 2026</p><p>Droplight Grand Park Sports Campus, Westfield, IN</p></div>
<div class="card"><h3><a href="https://register.jsorg.test/register.aspx?EventID=2">Constitution Box Cup</a></h3>
<p>Dec 19 - 20, 2026</p><p>Oakwood Sports Center, Glastonbury, CT</p></div></div></body></html>"""


class JSFetch:
    render = True
    def __init__(self): self.pages, self.rendered_urls = 0, []
    def get(self, url):
        self.pages += 1
        return SHELL if url.startswith("https://www.jsorg.test/") else None
    def rendered(self, url):
        self.rendered_urls.append(url)
        return JS_LIST if url == "https://www.jsorg.test/page/all-events" else None


def test_javascript_list_is_rendered_from_the_start_page():
    org = {**ORG, "slug": "jsorg", "website": "https://www.jsorg.test/", "qualifies_vendor": False,
           "start_pages": ["https://www.jsorg.test/page/all-events"]}
    f = JSFetch()
    res = C.crawl_organizer(org, fetch=f, today=TODAY)
    names = sorted(e["name"] for e in res["events"])
    assert names == ["Boys Fall Grand Prix", "Constitution Box Cup"]
    assert "https://www.jsorg.test/page/all-events" in f.rendered_urls
    cup = next(e for e in res["events"] if e["name"] == "Constitution Box Cup")
    assert (cup["start"], cup["end"]) == (dt.date(2026, 12, 19), dt.date(2026, 12, 20)) and cup["city_states"][0] == "Glastonbury, CT"


def test_no_rendering_when_the_fetcher_cannot_render():
    org = {**ORG, "slug": "jsorg", "website": "https://www.jsorg.test/", "qualifies_vendor": False,
           "start_pages": ["https://www.jsorg.test/page/all-events"]}
    f = JSFetch(); f.render = False
    assert C.crawl_organizer(org, fetch=f, today=TODAY)["events"] == [] and f.rendered_urls == []


def test_uppercase_month_names_parse():
    assert X.find_dates("MAY 9 - 10, 2027", TODAY)[0] == (dt.date(2027, 5, 9), dt.date(2027, 5, 10))


def test_button_text_is_never_the_name_and_caps_are_tidied():
    html = """<html><body><div class="card"><div><span>NJ FALL CLASSIC</span>
    <p>OCTOBER 31 - NOVEMBER 1, 2026 | METUCHEN, NJ</p><p>BOYS 2036-2028</p>
    <a href="/play/nj-fall-classic"><span class="fl-button-text">Find Out More</span></a></div></div>
    <div class="card"><div><span>ZION SUMMIT CLASSIC</span><p>NOVEMBER 6 - 7, 2026 | ST. GEORGE, UT</p>
    <a href="/play/zion"><span>Find Our More</span></a></div></div></body></html>"""
    bl = C.event_blocks(html, "https://pll.test/play/tournaments", TODAY)
    assert sorted(b["name"] for b in bl) == ["NJ Fall Classic", "Zion Summit Classic"]
    assert X.find_city_states("ST. GEORGE, UT | METUCHEN, NJ") == ["St. George, UT", "Metuchen, NJ"]


def test_list_pages_rank_before_single_event_pages():
    home = """<a href="/events/autumn-drop/">Autumn Drop</a> <a href="/events/norcal-ascent/">NorCal Ascent</a>
    <a href="/trilogy-events-for-teams/?_season=Fall">Fall</a> <a href="/trilogy-events-for-teams/">Team Events</a>"""
    assert C.discover(home, "https://tri.test/")["events"][0] == "https://tri.test/trilogy-events-for-teams/"


# ---- Hogan-style cards: the name is only in the logo; "Learn More" leads to the event page that names it ----
HOGAN_HOME = """<html><body><h2>Upcoming Events</h2><div class="row">
<div class="col"><img src="https://cdn.test/uploads/116/Event%20Logos/Fall%20Brawl/FB_Primary_FC.png">
<h4>NOVEMBER 8, 2026</h4><p>Annapolis, MD</p><a href="https://register.hogan.test/page/fallbrawl">Learn More</a></div>
<div class="col"><img src="https://cdn.test/uploads/116/Event%20Logos/Spring%20Thaw/ST_Primary_FC.png">
<h4>March 7, 2027</h4><p>Edgewood, MD</p><a href="https://register.hogan.test/page/spring-thaw">LEARN MORE</a></div>
</div><p>Melt the ice and prep your squad for the upcoming season with Spring Thaw on March 20, 2027 at the dome.</p></body></html>"""
HOGAN_PAGES = {"https://www.hogan.test/": HOGAN_HOME,
               "https://register.hogan.test/page/fallbrawl": "<html><head><title>Fall Brawl | Hoganlax</title></head><body><h1>Fall Brawl 2026</h1></body></html>",
               "https://register.hogan.test/page/spring-thaw": "<html><body><h1>Spring Thaw Lacrosse Tournament</h1></body></html>"}


class HoganFetch:
    pages = 0
    def get(self, url):
        self.pages += 1
        return HOGAN_PAGES.get(url)


def test_logo_only_cards_get_names_from_their_event_pages():
    org = {**ORG, "slug": "hogan", "website": "https://www.hogan.test/", "qualifies_vendor": False}
    res = C.crawl_organizer(org, fetch=HoganFetch(), today=TODAY)
    got = sorted((e["name"], str(e["start"]), e["city_states"][0]) for e in res["events"])
    assert got == [("Fall Brawl", "2026-11-08", "Annapolis, MD"), ("Spring Thaw Lacrosse Tournament", "2027-03-07", "Edgewood, MD")]


def test_name_from_card_uses_the_logo_folder():
    from bs4 import BeautifulSoup
    el = BeautifulSoup(HOGAN_HOME, "lxml").find("div", class_="col")
    assert C.name_from_card(el) == "Fall Brawl"


def test_ml8_double_dash_dates_city_tags_and_heading_rows():
    assert X.find_dates("FUTURE PHENOMS FLORIDA January 9 - - January 10 2027", TODAY)[0] == (dt.date(2027, 1, 9), dt.date(2027, 1, 10))
    assert X.find_city_states("Bel Air, MD, Lacrosse Tournament Edgewood, MD") == ["Bel Air, MD", "Edgewood, MD"]
    assert C.HEADING_NAME.match("Events") and C.HEADING_NAME.match("Upcoming Events")
    assert not C.HEADING_NAME.match("Tournament of Champions")


def test_webflow_split_dates_and_hidden_copies_are_read_as_one_date():
    html = """<div class="card"><a href="/events/backstage-pass"><h3>Backstage Pass</h3><div class="event-date-block">
    <div class="event-date w-condition-invisible">June</div><div class="event-date">June</div><div class="event-date">21</div>
    <div class="event-date w-condition-invisible">&amp;</div><div class="event-date"></div><div class="event-date">2027</div></div></a></div>
    <div class="card"><a href="/events/d3"><h3>ML8 D3 Showcase</h3><div><div>December</div><div>5</div><div>&amp;</div><div>2026</div></div></a></div>"""
    evs = {e["name"]: (e["start"], e["end"]) for e in C.event_blocks(html, "https://ml8.test/events", TODAY)}
    assert evs == {"Backstage Pass": (dt.date(2027, 6, 21), dt.date(2027, 6, 21)),
                   "ML8 D3 Showcase": (dt.date(2026, 12, 5), dt.date(2026, 12, 5))}     # not Dec 5-20


def test_deadlines_on_an_event_page_are_not_events():
    html = """<div><h1>Texas Draw</h1><p>June 5-6, 2027 | Beacon Park, Melissa, TX</p></div>
    <div><h4>Balances Due</h4><p>Saturday, May 1, 2027</p></div><div><h4>Submit schedule requests by</h4><p>May 15, 2027</p></div>
    <div><h4>Player Waivers Complete</h4><p>May 28, 2027</p></div>"""
    assert [e["name"] for e in C.event_blocks(html, "https://victory.test/event/texas-draw/", TODAY)] == ["Texas Draw"]


NLF_FALL = """<html><body><div class="ev"><h3>NLF Fall Invitational</h3><p>November 16, 2025</p>
<a href="/events/fall-events/nlf-fall-invitational/">Details</a></div></body></html>"""
NLF_WINTER = """<html><body><h1>Winter Events</h1><a href="/events/winter-events/nlf-futures/">NLF Futures at IMG Academy</a></body></html>"""
NLF_PAGES = {"https://nlf.test/": "<html><body><a href='/events/fall-events/'>Fall Events</a></body></html>",
             "https://nlf.test/events/fall-events/": NLF_FALL, "https://nlf.test/events/winter-events/": NLF_WINTER,
             "https://nlf.test/events/fall-events/nlf-fall-invitational/": "<h1>NLF Fall Invitational</h1><p>November 22, 2026</p>",
             "https://nlf.test/events/winter-events/nlf-futures/": "<h1>NLF Futures at IMG Academy</h1><p>January 16 - 18, 2027</p>"}


class NLFFetch:
    pages, render = 0, False
    def get(self, url):
        self.pages += 1
        return NLF_PAGES.get(url)


def test_stale_listings_and_pages_below_a_listing_are_read_as_event_pages():
    org = {"slug": "nlf-test", "name": "NLF Test", "website": "https://nlf.test/", "scraper": None,
           "start_pages": ["https://nlf.test/events/fall-events/", "https://nlf.test/events/winter-events/"]}
    res = C.crawl_organizer(org, fetch=NLFFetch(), today=TODAY)
    assert {(e["name"], e["start"]) for e in res["events"]} == {("NLF Fall Invitational", dt.date(2026, 11, 22)),
                                                                ("NLF Futures at IMG Academy", dt.date(2027, 1, 16))}
    assert C.child_pages(NLF_WINTER, "https://nlf.test/events/winter-events/") == ["https://nlf.test/events/winter-events/nlf-futures/"]


def test_comma_glued_year_parses():
    assert X.find_dates("May 30 - 31,2026", dt.date(2026, 1, 1)) == [(dt.date(2026, 5, 30), dt.date(2026, 5, 31))]


def test_found_site_names_are_cleaned():
    assert C.clean_name("Laxgiving Shootout (") == "Laxgiving Shootout"
    assert C.clean_name("Lehigh Laxfest.") == "Lehigh Laxfest"
    assert C.clean_name("northeast regional CHAMPIONSHIP") == "Northeast Regional Championship"
    assert C.JUNK_NAME.search("Sharer.Php") and C.JUNK_NAME.search("Dynamic | Fast-paced | High-rep")
    assert C.strip_org("Deep Creek Lacrosse Tournament — Maryland Lacrosse League", "Maryland Lacrosse League") == "Deep Creek Lacrosse Tournament"
    assert C.strip_org("101 Lacrosse Events", "101 Lacrosse") is None
    assert C.name_from_url("https://101lax.com/programs/tournaments/gold-rush/") == "Gold Rush"


def test_copies_and_division_lines_merge_into_one_event():
    d = dt.date(2026, 11, 21)
    ev = lambda name, page, start=d, **k: {"name": name, "start": start, "end": start, "page": page, "org": "Pinnacle Lacrosse Championships", **k}
    out = C.merge_events([ev("PLC Fall Championships", "https://p.test/fall/"),
                          ev("Fall Pinnacle Lacrosse Championships", "https://p.test/fall/", venue_name="North Collier Regional Park"),
                          ev("Youth Fall Invitational", "https://n.test/a/"), ev("Fall High School Invitational", "https://n.test/b/")])
    assert sorted(e["name"] for e in out) == ["Fall High School Invitational", "Fall Pinnacle Lacrosse Championships", "Youth Fall Invitational"]
    nc = lambda name, page: {"name": name, "start": d, "end": d, "page": page, "org": "CEM Events (NC LaxFest)"}
    assert [e["name"] for e in C.merge_events([nc("Boys Session", "https://www.cem.test/boys.html"),
                                               nc("NC LaxFest Session 2: BOYS", "https://cem.test/nc-boys.html")])] == ["NC LaxFest Session 2: BOYS"]
    league = "https://t.test/indoor-league-at-turf-city/"
    lines = [ev(f"{g} Boys Games as early as 7am Saturdays", league, dt.date(2026, 12, 5)) for g in ("3rd Grade", "4th Grade", "5th/6th Grade")]
    lines.append(ev("Varsity Boys Division Games as early as 7am Sundays", league, dt.date(2026, 12, 6)))
    out = C.merge_events(lines)
    assert [(e["name"], e["start"], e["end"]) for e in out] == [("Indoor League At Turf City", dt.date(2026, 12, 5), dt.date(2026, 12, 6))]


def test_short_date_takes_the_year_of_the_full_date_beside_it():
    assert X.find_dates("Dec 14 The Cincinnati Lacrosse Academy Sunday, December 14, 2025", dt.date(2026, 10, 29))[0][0] == dt.date(2025, 12, 14)


def test_town_drops_menu_words_and_sentence_ends():
    assert X.find_city_states("SOLUTIONS CAMPS CONTACT Philadelphia, PA") == ["Philadelphia, PA"]
    assert X.find_city_states("Complex. Naples, FL") == ["Naples, FL"]
    assert X.find_city_states("XL Sports World Hatfield, PA") == ["Hatfield, PA"]


def test_office_town_conflicting_dates_and_cross_organizer_twins_are_not_sent():
    home = "Upcoming: Lehigh Laxfest June 12-13th, 2027. Ath-Ed & Jersey Thunder Lacrosse PO Box 905 Sparta, NJ, 07871"
    offices = C.office_contexts(home)
    assert list(offices) == ["Sparta, NJ"]
    ev = {"text": "Lehigh Laxfest. June 12-13th, 2027 ... PO Box 905 Sparta, NJ, 07871", "city_states": ["Sparta, NJ"]}
    C.drop_office_town(ev, offices)
    assert ev["city_states"] == []
    assert list(C.office_contexts("NEXT EVENT Fall Championships November 21 and 22, 2026 Naples, FL Info")) == []

    f = lambda name, start: {"name": name, "start": start, "org": "Fusion Events"}
    kept, dropped = C.drop_conflicts([f("Founders Cup", dt.date(2027, 1, 9)), f("Founders Cup- Box Lacrosse", dt.date(2027, 1, 30)),
                                      f("Frosty Five", dt.date(2026, 12, 6)), f("Frosty Five", dt.date(2027, 1, 10))])
    assert [e["name"] for e in dropped] == ["Founders Cup", "Founders Cup- Box Lacrosse"] and len(kept) == 2

    row = lambda src, org, name, **k: {"source": src, "organizer_name": org, "name": name, "start_date": "2027-01-23",
                                       "end_date": "2027-01-24", "city_states": [], **k}
    kept, dropped = C.cross_org_duplicates([row("org-us-box", "US Box Lacrosse Championship", "Northeast Regional Championship",
                                                city_states=["Hatfield, PA"], age_groups="2027-2036"),
                                            row("org-fusion", "Fusion Events", "USBOXLA- Northeast Regional"),
                                            row("org-other", "Other", "Southeast Regional Championship")])
    assert [r["source"] for r in dropped] == ["org-fusion"] and len(kept) == 2


def test_only_matched_events_and_plain_tournaments_are_sent():
    row = lambda org, name, start="2026-11-14", end=None, **k: {"source": f"org-{C.slugify(org)}", "organizer_name": org, "name": name,
                                                                "start_date": start, "end_date": end or start, "city_states": [], **k}
    rows = [row("Pinnacle Lacrosse Championships", "Fall Pinnacle Lacrosse Championships", "2026-11-21"),
            row("Team 91 New Jersey", "Apex Fall Championships"),
            row("Top Threat Tournaments", "divisions and pricing"),
            row("True Lacrosse", "True Kalamazoo Boys Winter Skills Lab", "2027-01-13", "2027-02-25"),
            row("Midwest Lax Events", "Spring Lacrosse Invitational", "2027-05-01"),
            row("US Box Lacrosse Association", "Western Regional Championship", "2027-02-05"),
            row("Cali*Lax ALL-STARS", "The USBOXLA Western Regional", "2027-02-14", raw={"organizer_website": "https://calilax.usboxla.com/"}),
            row("North American Lacrosse", "Youth Fall Invitational"), row("North American Lacrosse", "Fall High School Invitational")]
    statuses = {("Pinnacle Lacrosse Championships", "Fall Pinnacle Lacrosse Championships", "2026-11-21"): "CONFIRMED",
                ("Cali*Lax ALL-STARS", "The USBOXLA Western Regional", "2027-02-14"): "CONFIRMED",
                ("North American Lacrosse", "Youth Fall Invitational", "2026-11-14"): "REVIEW"}
    send, held = C.select_for_send(rows, statuses)
    assert sorted(r["name"] for r in send) == ["Fall High School Invitational", "Fall Pinnacle Lacrosse Championships",
                                               "Spring Lacrosse Invitational", "The USBOXLA Western Regional", "Youth Fall Invitational"]
    assert C.clean_venue("Finals will be 2/8 Soccer Dome") is None
    assert C.clean_venue("Kirigan Cellars 11550 Watsonville Rd, Gilroy, CA") == "Kirigan Cellars"


def test_saved_rows_are_read_back_with_dates_and_normalize(tmp_path):
    from collectors import common
    f = tmp_path / "events.jsonl"
    f.write_text(json.dumps({"source": "org-cem", "source_event_id": "nc-laxfest", "name": "NC LaxFest Session 2: BOYS",
                             "sport": "lacrosse", "organizer_name": "CEM Events (NC LaxFest)", "start_date": "2026-11-07",
                             "end_date": "2026-11-08", "city_states": ["Apex, NC"]}) + "\n")
    rows = C.load_rows(f)
    assert rows[0]["start_date"] == dt.date(2026, 11, 7)
    assert common.normalize(dict(rows[0]))["days"] == 2
    send, held = C.select_for_send(rows, {("CEM Events (NC LaxFest)", "NC LaxFest Session 2: BOYS", "2026-11-07"): "REVIEW"})
    assert [r["name"] for r in send] == ["NC LaxFest Session 2: BOYS"] and held == []


# Top Threat Tournaments (2026-12-01): a React list of cards with number dates ('12/4/2026'), one event page per card,
# 'Overview' / 'divisions and pricing' blocks on an old season page, and look-alike names on one weekend
TT_SHELL = """<html><body><div id="events" class="ttl-builder-module"><!-- Rendered via React --></div></body></html>"""
def _tt_card(name, date, town, slug):
    return (f'<div class="event-wrap"><div class="event"><div class="event-details"><img class="event-logo" src="/logo.png">'
            f'<div class="event-title"><h3>{name}</h3><p>{date}</p><p>{town}</p></div></div><div class="event-links">'
            f'<a href="https://www.tt.test/event/{slug}/" class="btn">View</a>'
            f'<a href="https://tt.teamsportsinfo.test/{slug}" class="btn">REGISTER NOW!</a></div></div></div>')
TT_LIST = ("<html><body><div class='events-list'>"
           + _tt_card("South Star Showcase", "12/4/2026", "Milton, GA", "south-star-showcase")
           + _tt_card("Taste of the Midwest", "12/5/2026", "Stillwater, MN", "taste-of-the-midwest")
           + _tt_card("Merry Laxmas North Pole", "12/06/2026", "Hillsborough, NJ", "merry-laxmas-north-pole")
           + _tt_card("Taste of the Midwest - Southern Exposure", "12/12/2026", "Stillwater, MN", "taste-of-the-midwest-southern-exposure")
           + _tt_card("Morgan's Jam", "06/26/2027 - 06/27/2027", "Basking Ridge, NJ", "morgans-jam")
           + _tt_card("Morgan's Southern Jam", "06/26/2027 - 06/27/2027", "Apopka, FL", "morgans-southern-jam")
           + "</div></body></html>")
TT_SEASON = """<html><body><h1>Fall</h1>
<div><h3>Overview</h3><p>Sunday, December 6, 2026 at Iron Peak Sports, Hillsborough, NJ. Girls lacrosse tournament.</p></div>
<div><h3>divisions and pricing</h3><p>December 4, 2026: High School $95</p></div>
<div><h3>Youth (2034/2035)</h3><p>September 30, 2027 deadline</p></div></body></html>"""
def _tt_page(name, date):
    return (f"<html><body><h1>{name}</h1><p>{date}</p><p>Girls lacrosse tournament for club teams.</p>"
            "<p>Teams: Florida Chaos, Jersey Express</p><p>Questions: office in Morris Plains, NJ</p></body></html>")
TT_PAGES = {f"https://www.tt.test/event/{s}/": _tt_page(n, d) for n, d, s in (
    ("South Star Showcase", "December 4, 2026", "south-star-showcase"), ("Taste of the Midwest", "December 5, 2026", "taste-of-the-midwest"),
    ("Merry Laxmas North Pole", "December 6, 2026", "merry-laxmas-north-pole"),
    ("Taste of the Midwest - Southern Exposure", "December 12, 2026", "taste-of-the-midwest-southern-exposure"),
    ("Morgan's Jam", "June 26 - 27, 2027", "morgans-jam"), ("Morgan's Southern Jam", "June 26 - 27, 2027", "morgans-southern-jam"))}
TT_PAGES["https://www.tt.test/event-season/fall/"] = TT_SEASON


class TTFetch:
    render = True
    def __init__(self): self.pages = 0
    def get(self, url):
        self.pages += 1
        return TT_SHELL if url == "https://www.tt.test/" else TT_PAGES.get(url)
    def rendered(self, url):
        return TT_LIST if url == "https://www.tt.test/" else None


def test_number_date_cards_from_a_javascript_list_are_events():
    blocks = C.event_blocks(TT_LIST, "https://www.tt.test/", dt.date(2026, 12, 1))
    got = {(b["name"], b["start"], b["end"]) for b in blocks}
    assert ("South Star Showcase", dt.date(2026, 12, 4), dt.date(2026, 12, 4)) in got
    assert ("Morgan's Jam", dt.date(2027, 6, 26), dt.date(2027, 6, 27)) in got and len(blocks) == 6
    assert next(b for b in blocks if b["name"] == "South Star Showcase")["detail"] == "https://www.tt.test/event/south-star-showcase/"
    # numbers inside a sentence, scores and '1/2 price' are never dates
    assert C.event_blocks("<div><h3>Fall Brawl</h3><p>Won 12/4 and paid 1/2 price on our 2026 trip to see 3/10/2026 results</p></div>",
                          "https://x.test/", dt.date(2026, 12, 1)) == []


def test_an_organizer_site_with_many_events_never_names_one_after_the_organizer():
    org = {**ORG, "slug": "top-threat-tournaments", "name": "Top Threat Tournaments", "website": "https://www.tt.test/",
           "qualifies_vendor": False, "start_pages": ["https://www.tt.test/event-season/fall/"]}
    res = C.crawl_organizer(org, fetch=TTFetch(), today=dt.date(2026, 12, 1), max_details=40)
    names = sorted(e["name"] for e in res["events"])
    assert "Top Threat Tournaments" not in names and "Overview" not in names
    assert not any(C.label_only(n) for n in names)                    # 'divisions and pricing', 'Youth (2034/2035)'
    # look-alike names with their own event pages stay two events, and neither is dropped as a date conflict
    assert {"Taste of the Midwest", "Taste of the Midwest - Southern Exposure", "Morgan's Jam", "Morgan's Southern Jam"} <= set(names)
    # the listing's town only: team names and the office on the event page are not towns of the event
    jam = next(e for e in res["events"] if e["name"] == "Morgan's Southern Jam")
    assert jam["city_states"] == ["Apopka, FL"]


def test_the_event_name_read_into_a_town_is_dropped():
    ev = {"name": "South Star Showcase", "start": dt.date(2026, 12, 4), "text": "South Star Showcase Milton, GA",
          "city_states": ["Milton, GA"]}
    assert C.fields_from_text(ev)["city_states"] == ["Milton, GA"]


def test_a_proper_event_list_is_trusted_for_new_events():
    # Top Threat's names rarely say 'tournament' ('Merry Laxmas North Pole'); each card has its own event page, so they go
    org = {**ORG, "slug": "top-threat-tournaments", "name": "Top Threat Tournaments", "website": "https://www.tt.test/",
           "qualifies_vendor": False}
    res = C.crawl_organizer(org, fetch=TTFetch(), today=dt.date(2026, 12, 1), max_details=40)
    rows = {r["name"]: r for r in (C.to_row(org, e) for e in res["events"])}
    assert rows["Merry Laxmas North Pole"]["raw"]["event_list"] is True
    assert C.good_new_event(rows["Merry Laxmas North Pole"]) is None and C.good_new_event(rows["Taste of the Midwest"]) is None
    # a club calendar: dated items without a page of their own (or under 3 of them) are not a proper event list
    cal = ("<html><body>" + "".join(f"<div><h3>{n}</h3><p>{d}, 2027</p><p>Towson, MD</p><a href='/register/'>Register</a></div>"
           for n, d in (("Spring Kickoff", "March 6"), ("Team Pictures", "March 13"), ("Parent Night", "March 20"))) + "</body></html>")
    blocks = C.event_blocks(cal, "https://club.test/calendar/", dt.date(2026, 12, 1))
    C.mark_event_list(blocks, "https://club.test/calendar/", "https://club.test/")
    assert len(blocks) == 3 and not any(b.get("event_list") for b in blocks)
    two = [{"start": dt.date(2027, 3, 6), "detail": f"https://club.test/events/{n}/"} for n in ("a", "b")]
    C.mark_event_list(two, "https://club.test/events/", "https://club.test/")
    assert not any(b.get("event_list") for b in two)
    # trusted names still pass the other checks: a league or a camp is held, and an event needs a town
    pole = rows["Merry Laxmas North Pole"]
    assert C.good_new_event({**pole, "name": "Winter League"}) and C.good_new_event({**pole, "city_states": []})


def test_the_sites_own_list_beats_an_old_page_it_no_longer_links_to():
    # Fusion (2026-12-01): its list says Founders Cup Jan 30 - Feb 1; an old, unlinked page found by web search says Jan 9
    home = """<html><body><a href="/event-list">Events</a><div class="card"><h3>Founders Cup- Box Lacrosse</h3>
    <p>Jan 30, 2027 - Feb 01, 2027</p><a href="/event-details-1/founders-cup-box-lacrosse">RSVP</a></div>
    <footer>FUSION EVENTS CONTACT Philadelphia, PA info@fusion.test</footer></body></html>"""
    pages = {"https://www.fusion.test/": home,
             "https://www.fusion.test/event-details-1/founders-cup": "<html><body><h1>Founders Cup</h1><p>Jan 09, 2027</p>"
             "<p>Box lacrosse tournament. XL Sports World, Hatfield, PA</p></body></html>",
             "https://www.fusion.test/event-details-1/founders-cup-box-lacrosse": "<html><body><h1>Founders Cup- Box Lacrosse</h1>"
             "<p>Jan 30, 2027</p><p>Box lacrosse tournament</p><p>Body Zone Sports and Wellness Complex, 3103 Paper Mill Rd, "
             "Reading, PA 19610</p><footer>CONTACT Philadelphia, PA info@fusion.test</footer></body></html>"}
    class F:
        pages = 0
        def get(self, url): return pages.get(url)
    org = {**ORG, "slug": "fusion-events", "name": "Fusion Events", "website": "https://www.fusion.test/", "qualifies_vendor": False,
           "start_pages": ["https://www.fusion.test/event-details-1/founders-cup"]}
    res = C.crawl_organizer(org, fetch=F(), today=dt.date(2026, 12, 1))
    assert [(e["name"], e["start"]) for e in res["events"]] == [("Founders Cup- Box Lacrosse", dt.date(2027, 1, 30))]
    # the office in the footer (a town beside the contact email) is not the event's town
    assert res["events"][0]["city_states"] == ["Reading, PA"]
    assert "Philadelphia, PA" in C.office_contexts(C._text(C.BeautifulSoup(home, "lxml")))


def test_sites_ending_in_x_dot_com_keep_their_own_links():
    # 'achievelax.com' ends in 'x.com': all its links were skipped as Twitter links, so its tournaments page was never found
    home = '<a href="https://www.achievelax.com/tournaments/">Tournaments</a> <a href="https://x.com/achievelax">X</a>'
    assert [u for u, _ in C.links(home, "https://achievelax.com/")] == ["https://www.achievelax.com/tournaments/"]
    assert C.discover(home, "https://achievelax.com/")["events"] == ["https://www.achievelax.com/tournaments/"]


def test_a_sixes_menu_item_is_not_a_date_and_a_wrong_weekday_loses_a_conflict():
    # Achieve Lax (2026-12-01): 'September 6s' in every page's menu was read as September 6; its list says
    # 'Monday, January 19, 2027' (a Tuesday) for All Elite while the event page says January 18, the Monday
    assert X.find_dates("Tournaments: September 6s | Winter Sixes", dt.date(2026, 12, 1)) == []
    listed = {"name": "All Elite", "start": dt.date(2027, 1, 19), "text": "All Elite Monday, January 19, 2027 Forekicks Marlboro",
              "org": "Achieve Lax", "page": "https://achievelax.test/tournaments/"}
    page = {"name": "All Elite Lacrosse 2027 Tournament", "start": dt.date(2027, 1, 18), "text": "Monday, January 18, 2027",
            "org": "Achieve Lax", "page": "https://achievelax.test/tournaments/all-elite/"}
    kept, dropped = C.drop_conflicts([listed, page])
    assert kept == [page] and dropped == [listed]


def test_one_event_shown_on_two_pages_still_merges():
    # US Box lists 'Midwest Regional' on its event list and 'Midwest Regional Championship' on its how-to-qualify page,
    # each linking somewhere else: one event, unlike two cards of one list (Top Threat's look-alikes)
    d = dt.date(2027, 1, 16)
    a = {"name": "Midwest Regional", "start": d, "end": d, "org": "US Box", "page": "https://usbox.test/events/",
         "detail": "https://usbox.test/events/midwest-qualifier/", "lists": {"https://usbox.test/events/"}}
    b = {"name": "Midwest Regional Championship", "start": d, "end": d, "org": "US Box", "page": "https://usbox.test/rules/how-to-qualify/",
         "detail": "https://usbox.test/rules/midwest/", "lists": {"https://usbox.test/rules/how-to-qualify/"}}
    assert [e["name"] for e in C.merge_events([a, b])] == ["Midwest Regional Championship"]
    same_list = [{**a, "lists": {"https://usbox.test/events/"}}, {**b, "lists": {"https://usbox.test/events/"}}]
    assert len(C.merge_events(same_list)) == 2


def test_a_start_date_line_is_not_an_event():
    # House of Sports' league page: 'Start 12/5/26' became an event called 'Start' and hid the page's own event
    html = "<html><body><h1>Boys Lacrosse Winter League</h1><p>Dec 5 - Feb 27</p><ul><li>Start 12/5/26</li><li>End 2/27/27</li></ul></body></html>"
    assert C.event_blocks(html, "https://hos.test/page/show/1-boys-lax-winter-league", dt.date(2026, 12, 1)) == [] or \
        all(not C.label_only(b["name"]) for b in C.event_blocks(html, "https://hos.test/page/show/1-boys-lax-winter-league", dt.date(2026, 12, 1)))
    assert C.label_only("Start") and C.label_only("End") and not C.label_only("Ends of the Earth Cup")


def test_grad_years_are_not_the_event_year_and_a_footer_office_is_not_the_event_address():
    # True Lacrosse (2026-12-01): 'December 5th 2027-2036' is Dec 5 this year for grad years 2027-2036; every event page's
    # footer 'Contact Us 131 Eisenhower Ln N Lombard, IL, USA (630) 519-4680' put Lombard, IL on its Virginia events
    assert X.find_dates("True MD Boys Laxmas Sixes December 5th 2027-2036 Sparks, MD", dt.date(2026, 12, 1)) == [(dt.date(2026, 12, 5),) * 2]
    footer = "Contact Us 131 Eisenhower Ln N Lombard, IL, USA (630) 519-4680"
    offices = C.office_contexts(f"True Lacrosse home {footer}")
    assert "Lombard, IL" in offices
    ev = {"name": "True VA Girls Tiny Trues Winter Sessions", "start": dt.date(2026, 12, 6), "text": "Saturdays at Alexandria, VA",
          "detail_text": f"Click Here to Register for Alexandria {footer}"}
    C.fields_from_text(ev)
    C.drop_office_town(ev, offices)
    assert ev["city_states"] == ["Alexandria, VA"] and not ev.get("address")


def test_one_event_sites_times_and_age_cutoffs():
    # Battle in the Ville (2026-12-01): its one event carries the organizer's name and has no page name to fall back on
    org = {**ORG, "slug": "battle-in-the-ville", "name": "Battle In The Ville", "website": "https://bitv.test/", "qualifies_vendor": False}
    home = ("<html><body><div><h2>Battle in the Ville</h2><p>February 25-28, 2027</p>"
            "<p>High school girls' lacrosse tournament in Collierville, TN</p></div></body></html>")
    class F:
        pages = 0
        def get(self, url): return home if url == "https://bitv.test/" else None
    res = C.crawl_organizer(org, fetch=F(), today=dt.date(2026, 12, 1))
    assert [(e["name"], e["start"]) for e in res["events"]] == [("Battle In The Ville", dt.date(2027, 2, 25))]
    # a time range is not a name (Lacrosse World Series' '10:00am – 3:00pm'), and 'Qualifiers' says tournament
    assert C.label_only("10:00am – 3:00pm") and C.label_only("9:00 a.m. to Noon") and not C.label_only("Midnight Madness")
    assert C.NEW_NAME.search("Qualifiers South")
    # an age cutoff is not an event date (Roots Box's divisions)
    divs = "<div><h3>Divisions</h3><p>2029/2030 – DOB 2012, 2011, and 2010 born after June 1</p></div>"
    assert C.event_blocks(divs, "https://roots.test/showdown", dt.date(2026, 12, 1)) == []


def test_pages_under_a_tournaments_menu_are_read_and_a_date_badge_is_not_a_title():
    # Lax OC (Wix): event pages only in the 'Tournaments' drop-down, names without event words ('Tribz CA')
    home = """<html><body><nav><ul><li><a href="/">Home</a></li><li><p>Tournaments</p><ul>
    <li><a href="/airstation-shootout">AirStation Shootout</a></li><li><a href="/tribz-ca">Tribz CA</a></li>
    <li><a href="/the-creators-cup">The Creator's Cup</a></li><li><a href="/spring-clinic">Spring Clinic</a></li></ul></li></ul></nav></body></html>"""
    assert C.menu_event_pages(home, "https://laxoc.test/") == [
        "https://laxoc.test/airstation-shootout", "https://laxoc.test/tribz-ca", "https://laxoc.test/the-creators-cup"]
    pages = {"https://laxoc.test/": home,
             "https://laxoc.test/tribz-ca": "<html><body><h1>Tribz CA</h1><p>Tribz CA Tournament July 10 - 11, 2027 OC Great Park Irvine, CA</p></body></html>"}
    class F:
        pages = 0
        def get(self, url): return pages.get(url)
    org = {**ORG, "slug": "lax-oc-events", "name": "Lax OC Events", "website": "https://laxoc.test/", "qualifies_vendor": False}
    res = C.crawl_organizer(org, fetch=F(), today=dt.date(2026, 12, 1))
    row = C.to_row(org, next(e for e in res["events"] if e["name"] == "Tribz CA"))
    assert row["start_date"] == dt.date(2027, 7, 10) and C.good_new_event(row) is None      # a menu of 3 event pages is trusted
    # Lacrosse Eventures: a date badge heading above each card's title does not split the card
    card = """<div class="card"><h5><span>June 12th-13th, 2027</span></h5><h2>Florida Summer Challenge Tournament</h2>
    <ul><li><p>Girls &amp; Boys</p></li><li><p>Divisions: U8-High School</p></li><li><p>Parkland, FL</p></li>
    <li><p>June 12th-13th, 2027</p></li></ul><a href="/event-1/">Learn More</a></div>"""
    blocks = C.event_blocks(f"<html><body>{card}{card.replace('Florida Summer Challenge', 'Statement Lacrosse').replace('June 12th-13th, 2027', 'December 12th-13th, 2026').replace('/event-1/', '/event-2/')}</body></html>",
                            "https://eventures.test/", dt.date(2026, 12, 1))
    assert sorted(b["name"] for b in blocks) == ["Florida Summer Challenge Tournament", "Statement Lacrosse Tournament"]


def test_slogans_age_rules_and_town_only_names():
    # Sand Storm's slogan, US Box's age rule and IWLCA's town-first block (2026-12-01)
    S = C.SENTENCE_NAME
    assert S.search("More Than a Tournament. It’s a Festival!") and not S.search("St. Louis Classic") and not S.search("Lax Bash!")
    rule = "<div><h3>Division Age rule</h3><p>U11 Players cannot turn 11 prior to June 1</p></div>"
    assert C.event_blocks(rule, "https://usbox.test/tournaments/", dt.date(2026, 12, 1)) == []
    assert C.label_only("prior to") and C.name_from_url("https://reg.test/5016935-2027-iwlca-southeast-cup") == "2027 Iwlca Southeast Cup"
    page = "<html><head><title>IWLCA Southeast Cup | IWLCA</title></head><body><h1>IWLCA Southeast Cup</h1><div><h3>Rock Hill, SC</h3><p>June 12 - 13, 2027</p></div></body></html>"
    class F:
        pages = 0
        def get(self, url): return page if url == "https://iwlca.test/tournaments/iwlca-southeast-cup/" else "<html></html>"
    org = {**ORG, "slug": "iwlca", "name": "IWLCA Recruiting Series", "website": "https://iwlca.test/", "qualifies_vendor": False,
           "start_pages": ["https://iwlca.test/tournaments/iwlca-southeast-cup/"]}
    names = [e["name"] for e in C.crawl_organizer(org, fetch=F(), today=dt.date(2026, 12, 1))["events"]]
    assert names == ["IWLCA Southeast Cup"]


def test_an_events_venue_page_gives_its_address_and_a_town_is_not_a_venue():
    # Top Threat (2026-12-02): the event page says only 'Milton, GA'; its own Venue page has the park and address
    ev_url = "https://tt.test/event/merry-laxmas-7v7-south-pole-ga/"
    pages = {ev_url: '<html><body><h1>Merry Laxmas South Pole</h1><p>Milton, GA</p><p>12/5/2026 - 12/6/2026</p>'
                     '<a href="/event/merry-laxmas-7v7-south-pole-ga/venue-10/">Venue</a><a href="/locations/">Locations</a></body></html>',
             ev_url + "venue-10/": "<html><body><h2>Venue</h2><p>Bell Memorial Park</p><p>15245 Bell Park Dr, Milton, GA 30004</p></body></html>"}
    class F:
        def get(self, url): return pages.get(url)
    ev = {"name": "Merry Laxmas South Pole", "page": ev_url, "venue_name": "Milton, GA", "city_states": ["Milton, GA"]}
    C.venue_page(ev, F(), "https://tt.test/")
    assert ev["address"] == "15245 Bell Park Dr, Milton, GA 30004" and ev["venue_name"] == "Bell Memorial Park"
    assert ev["city_states"] == ["Milton, GA"]
    assert C.clean_venue("Milton, GA") is None and C.clean_venue("Milton, GA, Milton, GA") is None and C.clean_venue("Bell Memorial Park")
    assert C.tidy_towns(["Hillsborough Township, NJ", "Hillsborough, NJ"]) == ["Hillsborough, NJ"]


def test_a_real_name_beats_a_label_like_name_when_copies_merge():
    # Lacrosse Eventures (2026-12-02): a title-less card's details line vs the event's own name, same date
    d = dt.date(2027, 6, 12)
    bad = {"name": "Girls & Boys Divisions: U8-High School Parkland, Florida", "start": d, "end": d + dt.timedelta(days=1),
           "org": "Lacrosse Eventures", "page": "https://ev.test/events/", "detail": "https://ev.test/event-1/"}
    good = {"name": "Florida Summer Challenge Tournament", "start": d, "end": d + dt.timedelta(days=1),
            "org": "Lacrosse Eventures", "page": "https://ev.test/event-1/"}
    assert [e["name"] for e in C.merge_events([bad, good])] == ["Florida Summer Challenge Tournament"]
