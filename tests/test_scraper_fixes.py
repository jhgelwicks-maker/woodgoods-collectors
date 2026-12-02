"""Offline checks for this week's organizer-scraper fixes (adapters/). No network.

NXT / Aloha: event IDs come from the site's own /api/program list, so events added after the hand-typed IDs are not
missed; an event page that won't parse is built from the feed. Adrenaline: the year is worked out from today instead
of a fixed 2026/27 table, event pages are matched to index cards by shared words, and the cards behind 'Load More'
are fetched. APEX / MLT / Victory / Buku read every listing page (girls, showcases, regions), not just one."""
import datetime as dt

from bs4 import BeautifulSoup

from adapters.leagueapps import LeagueAppsCollector, NXTCollector
from adapters.misc_sites import AdrenalineCollector, VictoryCollector, TrilogyCollector, PrimeTimeCollector, ML8Collector, HoganCollector, place_from_text
from adapters.misc_sites import venue_from_page, merge_page_place, best_link
from adapters.static_sites import ApexCollector, MLTCollector, BukuCollector


def fake_pages(c, monkeypatch, pages):
    """Serve canned HTML by URL instead of fetching."""
    monkeypatch.setattr(c, "get", lambda url, **k: pages.get(url, "<html></html>"))
    monkeypatch.setattr(c, "soup", lambda url, **k: BeautifulSoup(pages.get(url, "<html></html>"), "lxml"))


class FakeResp:
    status_code = 200
    def __init__(self, data): self._d = data
    def json(self): return self._d


FUTURE = (dt.date.today() + dt.timedelta(days=30)).isoformat()
PAST = (dt.date.today() - dt.timedelta(days=30)).isoformat()
FEED = {"programs": [
    {"id": 1, "typeName": "Tournament", "listName": "2026 Fall Grand Prix", "start": f"{FUTURE}T04:00:00", "end": f"{FUTURE}T04:00:00",
     "city": "Westfield", "state": "Indiana", "locationName": "Droplight Grand Park Sports Campus", "genders": [True], "dateString": "x"},
    {"id": 2, "typeName": "Showcase", "listName": "Girls Winter Showcase", "start": f"{FUTURE}T05:00:00", "end": f"{FUTURE}T05:00:00",
     "locationName": "Multiple Locations", "genders": [False]},
    {"id": 3, "typeName": "Club Team", "listName": "NXT Boys Club", "start": f"{FUTURE}T05:00:00", "end": f"{FUTURE}T05:00:00"},
    {"id": 4, "typeName": "Tournament", "listName": "Old Event", "start": f"{PAST}T05:00:00", "end": f"{PAST}T05:00:00"},
]}


class FeedSite(LeagueAppsCollector):
    slug, organizer, host = "testsite", "Test", "https://register.test"
    feed_site, feed_affiliations, known_ids = "https://www.test", [7], [99]


def test_feed_ids_keep_upcoming_tournaments_and_showcases_only(monkeypatch):
    c = FeedSite(use_cache=False)
    monkeypatch.setattr(c.session, "get", lambda url, **k: FakeResp(FEED))
    assert c.feed_ids() == [1, 2]                                   # club team and past event left out


def test_unparseable_event_pages_are_built_from_the_feed(monkeypatch):
    c = FeedSite(use_cache=False)
    monkeypatch.setattr(c.session, "get", lambda url, **k: FakeResp(FEED))
    def broken(eid): raise IndexError("list index out of range")
    monkeypatch.setattr(c, "parse_event", broken)
    evs = {e.name: e for e in c.collect()}
    assert set(evs) == {"Fall Grand Prix", "Girls Winter Showcase"} and c.errors == ["testsite#99: list index out of range"]
    gp = evs["Fall Grand Prix"]
    assert (gp.city, gp.state, gp.venue, gp.gender) == ("Westfield", "IN", "Droplight Grand Park Sports Campus", "boys")
    assert evs["Girls Winter Showcase"].venue is None and evs["Girls Winter Showcase"].gender == "girls"


def test_feed_failure_falls_back_to_known_ids(monkeypatch):
    c = FeedSite(use_cache=False)
    def down(url, **k): raise ConnectionError("feed down")
    monkeypatch.setattr(c.session, "get", down)
    assert c.feed_ids() == [] and "feed down" in c.errors[0]


def test_nxt_reads_gender_per_event():
    assert NXTCollector.default_gender == "unknown" and NXTCollector.feed_affiliations == [127, 284]


def test_adrenaline_year_follows_today_not_a_fixed_season():
    c = AdrenalineCollector(use_cache=False)
    today = dt.date.today()
    nxt = today + dt.timedelta(days=20)
    assert c.season_year(nxt.strftime("%b"), nxt.day) == nxt.year
    old = today - dt.timedelta(days=90)
    assert c.season_year(old.strftime("%b"), old.day) == old.year + 1   # months long past -> next season


def test_adrenaline_matches_event_pages_by_shared_words():
    c = AdrenalineCollector(use_cache=False)
    pages = {"thefinalsayfall": "https://www.adrln.com/events/the-final-say-fall/",
             "goldcup": "https://www.adrln.com/events/gold-cup/"}
    assert c.page_by_words("Final Say: Fall High School Lacrosse", pages) == "https://www.adrln.com/events/the-final-say-fall/"
    assert c.page_by_words("Gold Rush Invitational", pages) is None              # one word in common is not enough


def test_adrenaline_reads_cards_behind_load_more(monkeypatch):
    c = AdrenalineCollector(use_cache=False)
    first = '<div class="event-item" data-post-id="1"></div><button class="load-more-btn" data-page="1" data-max-pages="5">'
    pages = {1: '<div class="event-item" data-post-id="2">Nov</div>', 2: ""}
    sent = []
    class R:
        status_code = 200
        def __init__(self, t): self.text = t
    def post(url, data, **k):
        sent.append(data["page"]); return R(pages[data["page"]])
    monkeypatch.setattr(c.session, "post", post)
    monkeypatch.setattr("adapters.misc_sites.time.sleep", lambda s: None)
    assert 'data-post-id="2"' in c.more_cards(first) and sent == [1, 2]   # stops at the first empty page
    assert c.more_cards("<div>no button</div>") == ""


def test_apex_reads_girls_pages_stops_at_past_events_and_drops_streets(monkeypatch):
    c = ApexCollector(use_cache=False)
    html = ("<h3>Girls Fall Prelim</h3><p>October 24 & 25, 2026</p><p>Conshohocken Rd Conshohocken, PA</p>"
            "<h2>Past Events</h2><h3>Girls Old Event</h3><p>June 1, 2026</p>")
    fake_pages(c, monkeypatch, {"https://apexlacrosseevents.com/girls-tournaments/": html})
    evs = c.collect()
    assert [(e.name, e.gender, e.city, e.state) for e in evs] == [("Girls Fall Prelim", "girls", "Conshohocken", "PA")]


def test_mlt_reads_every_listing_once(monkeypatch):
    c = MLTCollector(use_cache=False)
    card = lambda n, slug: (f'<div class="rb-event-card"><a href="https://mlt.test/event/{slug}/"></a><div class="rb-event-title">{n}</div>'
                            '<div class="rb-event-details"><div class="rb-detail-item">Nov 13, 2026</div>'
                            '<div class="rb-detail-item">Aurora Sports Park, CO</div><div class="rb-detail-item">Boys</div></div></div>')
    fake_pages(c, monkeypatch, {c.URL: card("Fall Brawl", "fall-brawl"),
                                c.URL + "showcase/": card("Rocky Mountain Showcase", "rms") + card("Fall Brawl", "fall-brawl")})
    assert [e.name for e in c.collect()] == ["Fall Brawl", "Rocky Mountain Showcase"]


def test_victory_reads_boys_girls_showcases_and_marks_shared_events_coed(monkeypatch):
    c = VictoryCollector(use_cache=False)
    row = lambda d, n, city: f"<p>{d}</p><p>{n}</p><p>{city}</p><p>View Event</p>"
    fake_pages(c, monkeypatch, {
        c.URL + "boys/": row("October 31 & November 1, 2026", "Cowboy Cup", "Plano, TX") + row("June 5-6, 2027", "Texas Draw", "Melissa, TX"),
        c.URL + "girls/": row("October 31 & November 1, 2026", "Cowboy Cup", "Plano, TX"),
        c.URL + "showcases/": row("Friday, June 18, 2027", "Beast of The East Showcase", "West Chester, PA")})
    evs = {e.name: e for e in c.collect()}
    assert evs["Cowboy Cup"].gender == "coed" and evs["Texas Draw"].gender == "boys"
    assert evs["Beast of The East Showcase"].start_date == dt.date(2027, 6, 18) and evs["Beast of The East Showcase"].event_type == "showcase"


def test_trilogy_reads_menu_links_ending_in_gender(monkeypatch):
    c = TrilogyCollector(use_cache=False)
    fake_pages(c, monkeypatch, {c.URL: '<a href="https://trilogylacrosse.com/events/future-aces-philly/">Future Aces Philly JUL 26 - 29, 2027 | PA | BOYS</a>'
                                       '<a href="https://trilogylacrosse.com/events/gwil/">Girls Winter Indoor League JAN 4 - FEB 22, 2027 | NJ</a>'})
    evs = {e.name: e for e in c.collect()}
    assert (evs["Future Aces Philly"].end_date, evs["Future Aces Philly"].gender) == (dt.date(2027, 7, 29), "boys")
    assert evs["Girls Winter Indoor League"].gender == "girls"


def test_buku_reads_the_showcases_page_too(monkeypatch):
    c = BukuCollector(use_cache=False)
    fake_pages(c, monkeypatch, {c.URL: "<p>June 12, 2027</p><p>Battle of the Bay</p><p>San Francisco, CA</p>",
                                "https://www.buku.events/showcases": "<p>November 6, 2026</p><p>Boys Vegas</p><p>Showcase</p><p>Las Vegas, NV</p>"})
    evs = {e.name: e for e in c.collect()}
    assert set(evs) == {"Battle of the Bay", "Boys Vegas Showcase"} and evs["Boys Vegas Showcase"].source_url.endswith("/showcases")


def test_primetime_reads_en_dash_ranges():
    assert PrimeTimeCollector.DATE_LINE.match("July 22nd \u2013 25th, 2027")


def test_ml8_reads_each_events_place_from_its_page_not_the_footer(monkeypatch):
    c = ML8Collector(use_cache=False)
    card = lambda slug, n, d: (f'<a class="card-container" href="/events/{slug}"><h3>{n}</h3><div>{d}</div></a>')
    fake_pages(c, monkeypatch, {
        c.URL: card("sweetlax", "SWEETLAX SUMMER CHALLENGE", "<div>June</div><div>19</div><div>&amp;</div><div>20</div><div>2027</div>")
               + card("backstage-pass", "Backstage Pass", "<div>June</div><div>21</div><div>2027</div>"),
        "https://www.ml8events.com/events/sweetlax": '<div class="event-date is-not-capitalized w-condition-invisible">Old Field - Miami, FL</div>'
            '<div class="event-date is-not-capitalized">DE Turf - Frederica, DE</div><footer>Miami, FL 33101</footer>',
        "https://www.ml8events.com/events/backstage-pass": '<div class="event-date is-not-capitalized">TBD, Maryland</div>'})
    evs = {e.name: e for e in c.collect()}
    sw = evs["Sweetlax Summer Challenge"]
    assert (sw.venue, sw.city, sw.state, sw.end_date) == ("DE Turf", "Frederica", "DE", dt.date(2027, 6, 20))
    assert sw.source_url == "https://www.ml8events.com/events/sweetlax"
    assert (evs["Backstage Pass"].city, evs["Backstage Pass"].state) == (None, "MD")


def test_place_from_text_reads_venue_and_town():
    assert place_from_text("Iron Peak Sports & Events Hillsborough, NJ NOTRE DAME High School Lawrenceville, NJ") == \
        ("Iron Peak Sports & Events", "Hillsborough", "NJ")
    assert place_from_text("Round Rock Multipurpose Complex 2001 N. Kenney Fort Blvd Round Rock, TX 78665") == \
        ("Round Rock Multipurpose Complex", "Round Rock", "TX")
    assert place_from_text("JUNE 12-13, 2027 Hershey, Pennsylvania All Teams")[1:] == ("Hershey", "PA")


def test_trilogy_reads_venue_and_town_from_the_event_page(monkeypatch):
    c = TrilogyCollector(use_cache=False)
    fake_pages(c, monkeypatch, {
        c.URL: '<a href="https://trilogylacrosse.com/events/east-coast-cup/">EAST COAST CUP JUN 19 - 20, 2027 | NJ</a>',
        "https://trilogylacrosse.com/events/east-coast-cup/": "<h2>Locations</h2><p>Mercer County Park/College West Windsor, NJ</p>"
                                                               "<p>2nd Location TBD</p><h2>Divisions</h2>"})
    e = c.collect()[0]
    assert (e.venue, e.city, e.state) == ("Mercer County Park/College", "West Windsor", "NJ")


def test_hogan_place_comes_from_the_location_block_not_page_words(monkeypatch):
    c = HoganCollector(use_cache=False)
    fake_pages(c, monkeypatch, {
        c.INDEX: '<a href="/page/fallbrawl">Fall Brawl</a>',
        "https://www.hoganlax.com/page/fallbrawl": "<h1>Fall Brawl</h1><p>Round Robin Format Register DETAILS Dates, Times, Location "
                                                   "November 8, 2026 Annapolis, MD First game 8:00</p>"})
    e = c.collect()[0]
    assert (e.venue, e.city, e.state) == (None, "Annapolis", "MD")


def test_mlt_reads_a_past_date_on_its_upcoming_list_as_next_year_with_a_note(monkeypatch):
    c = MLTCollector(use_cache=False)
    past = dt.date.today() - dt.timedelta(days=200)
    raw = f"{past:%B} {past.day}, {past.year}"
    card = (f'<div class="rb-event-card"><a href="https://mlt.test/event/box/"></a><div class="rb-event-title">Carolina Box Championship</div>'
            f'<div class="rb-event-details"><div class="rb-detail-item">{raw}</div><div class="rb-detail-item">NetSports Complex, Cary NC</div>'
            '<div class="rb-detail-item">Boys</div></div></div>')
    fake_pages(c, monkeypatch, {c.URL: card})
    e = c.collect()[0]
    assert e.start_date.year == past.year + 1 and (e.start_date.month, e.start_date.day) == (past.month, past.day)
    assert "mistyped" in e.date_note and raw in e.date_note
    assert MLTCollector._year_typo(dt.date.today(), None, "x")[2] is None                 # upcoming dates untouched
    old = dt.date.today() - dt.timedelta(days=500)
    assert MLTCollector._year_typo(old, old, "x") == (old, old, None)                      # still past a year on: left alone


def test_multi_venue_events_become_one_row_per_site(monkeypatch):
    from collectors.woodgoods_lacrosse import expand_sites, to_common, split_venues
    from core.model import Event
    ev = Event(organizer="MLT", name="Lax Fest", start_date=dt.date(2027, 6, 19), end_date=dt.date(2027, 6, 20),
               venue="Farmingdale State College & Destination KP", state="NY")
    rows = [to_common(x, "mlt") for x in expand_sites(ev)]
    assert [(r["name"], r["venue_name"]) for r in rows] == [("Lax Fest – Site 1", "Farmingdale State College"),
                                                            ("Lax Fest – Site 2", "Destination KP")]
    assert len({r["source_event_id"] for r in rows}) == 2 and "site" not in rows[0]["source_event_id"]   # stable ids
    assert rows[1]["venues"] == [{"venue_name": "Destination KP", "address": None, "city": None, "state": "NY"}]   # one venue per site row
    assert split_venues("Iron Peak Sports & Events") == ["Iron Peak Sports & Events"]
    assert split_venues("SUSA Orlin & Cohen Sports Complex & Destination KP") == ["SUSA Orlin & Cohen Sports Complex", "Destination KP"]
    assert split_venues("DE and PA") == ["DE and PA"]
    assert split_venues("North Myrtle Beach Park and Sports Complex") == ["North Myrtle Beach Park and Sports Complex"]
    one = Event(organizer="MLT", name="Spring Jam", start_date=dt.date(2027, 5, 8), venue="Stony Brook South P Lot", state="NY")
    assert expand_sites(one) == [one]


def test_trilogy_keeps_every_location(monkeypatch):
    c = TrilogyCollector(use_cache=False)
    fake_pages(c, monkeypatch, {
        c.URL: '<a href="https://trilogylacrosse.com/events/radar/">RADAR INVITATIONAL JUN 19 - 20, 2027 | NJ</a>',
        "https://trilogylacrosse.com/events/radar/": "<h2>Location</h2><p>Iron Peak Sports & Events Hillsborough, NJ</p>"
                                                     "<p>NOTRE DAME High School Lawrenceville, NJ</p><h2>Divisions</h2>"})
    e = c.collect()[0]
    assert [x[:3] for x in e.sites] == [("Iron Peak Sports & Events", "Hillsborough", "NJ"), ("NOTRE DAME High School", "Lawrenceville", "NJ")]


def test_primetime_town_lists_become_sites():
    assert PrimeTimeCollector.towns("Northborough / Fitchburg, MA & Smithfield, RI") == \
        [(None, "Northborough", "MA"), (None, "Fitchburg", "MA"), (None, "Smithfield", "RI")]
    assert PrimeTimeCollector.towns("Amherst, Northborough, & Bellingham, MA") == \
        [(None, "Amherst", "MA"), (None, "Northborough", "MA"), (None, "Bellingham", "MA")]
    assert PrimeTimeCollector.towns("Smithfield, RI") == []


def test_apex_reads_the_location_box_even_after_many_class_badges(monkeypatch):
    c = ApexCollector(use_cache=False)
    badges = "".join(f'<span class="badge">{y}</span>' for y in (2030, 2029, 2028, 2027))
    html = ('<h3>Boys Apex Summer Invitational High School</h3><div class="dates"><img/><div><span class="event-date">July 11 & 12, 2027'
            f'</span><div class="event-classes"><span>Classes: {badges}</span></div></div></div>'
            '<div class="location"><img/><ul class="location-info"><li>University of Delaware</li><li>631 S College Ave</li>'
            '<li>Newark, DE 19716</li></ul></div>')
    fake_pages(c, monkeypatch, {"https://apexlacrosseevents.com/boys-tournaments/": html})
    e = c.collect()[0]
    assert (e.venue, e.city, e.state) == ("University of Delaware", "Newark", "DE")


def test_place_from_text_keeps_lowercase_venues_and_drops_greater_area():
    assert place_from_text("nCino Sports Parks 205 Sutton Steam Plant Rd Wilmington, NC  28401") == \
        ("nCino Sports Parks", "Wilmington", "NC")
    assert place_from_text("Greater Tinton Falls Area Tinton Falls, NJ") == (None, "Tinton Falls", "NJ")


def test_event_page_venues_and_the_safety_rule():
    assert venue_from_page("Texas Draw June 5-6, 2027 | Beacon Park, Melissa, TX| Boys Register") == ("Beacon Park", "Melissa", "TX")
    assert venue_from_page("Venue & Location Santa Barbara Polo Club 3300 Via Real, Carpinteria, CA 93013 Map linked here") == \
        ("Santa Barbara Polo Club", "Carpinteria", "CA")
    assert venue_from_page("Where: Farmingdale State College, 2350 NY-110, Farmingdale, N.Y. 11735, Golf Fields") == \
        ("Farmingdale State College", "Farmingdale", "NY")
    # the listing's town wins; a venue from another town (a party on the event page) is dropped; page text is not a venue
    assert merge_page_place("Frederica", "DE", ("The Treehouse Lounge", "Rehoboth Beach", "DE")) == (None, "Frederica", "DE")
    assert merge_page_place("Huntington Station", "NY", ("Breezy Park", "Rogues Path Huntington Station", "NY")) == \
        ("Breezy Park", "Huntington Station", "NY")
    assert merge_page_place("Melissa", "TX", ("Event Links Hotels Sponsors", "Melissa", "TX")) == (None, "Melissa", "TX")
    assert merge_page_place(None, None, ("IMG Academy", "Bradenton", "FL")) == ("IMG Academy", "Bradenton", "FL")
    assert best_link("Lake Tahoe Summit", ["https://pllplay.com/tournaments/lake-tahoe-summit-classic/",
                                           "https://pllplay.com/tournaments/jamtown/"]).endswith("lake-tahoe-summit-classic/")


def test_town_without_a_comma_and_venue_without_a_town(monkeypatch):
    assert place_from_text("Towson University Towson MD") == ("Towson University", "Towson", "MD")
    c = TrilogyCollector(use_cache=False)
    fake_pages(c, monkeypatch, {
        c.URL: '<a href="https://trilogylacrosse.com/events/fae/">Future Aces East JUL 12 - 15, 2027 | MD | BOYS</a>'
               '<a href="https://trilogylacrosse.com/events/ad/">Autumn Drop OCT 25, 2026 | NJ</a>',
        "https://trilogylacrosse.com/events/fae/": "<h3>Locations</h3><p>Towson University</p><p>TOWSON MD</p><h3>Divisions</h3>",
        "https://trilogylacrosse.com/events/ad/": "<h3>Location</h3><p>Iron Peak Sports & Events</p><p>2032, 2034, 2035/36</p><h3>Divisions</h3>"})
    evs = {e.name: e for e in c.collect()}
    assert (evs["Future Aces East"].venue, evs["Future Aces East"].city, evs["Future Aces East"].state) == ("Towson University", "Towson", "MD")
    assert (evs["Autumn Drop"].venue, evs["Autumn Drop"].city, evs["Autumn Drop"].state) == ("Iron Peak Sports & Events", None, "NJ")


def test_every_site_keeps_its_venue_even_in_the_same_town(monkeypatch):
    from collectors.woodgoods_lacrosse import expand_sites
    c = TrilogyCollector(use_cache=False)
    fake_pages(c, monkeypatch, {
        c.URL: '<a href="https://trilogylacrosse.com/events/oss/">Ocean State Showdown JUL 10 - 11, 2027 | RI</a>'
               '<a href="https://trilogylacrosse.com/events/sbt/">Spring Break Tournament MAR 14 - 15, 2027 | FL</a>',
        "https://trilogylacrosse.com/events/oss/": "<h3>Locations</h3><p>Brown University / Moses Brown School</p><p>Providence, RI</p>"
            "<p>East Providence HS / PCD Complex</p><p>Providence, RI</p><p>Bishop Hendricken High School</p><p>Warwick, RI</p>"
            "<p>JWU Harborside Campus</p><p>Cranston, RI</p><h3>Divisions</h3>",
        "https://trilogylacrosse.com/events/sbt/": "<h3>Locations</h3><p>Paradise Coast Sports Complex</p><p>Naples, FL</p><h3>Eligibility</h3>"})
    evs = {e.name: e for e in c.collect()}
    sites = [(s.venue, s.city) for s in expand_sites(evs["Ocean State Showdown"])]
    assert sites == [("Brown University", "Providence"), ("Moses Brown School", "Providence"), ("East Providence HS", "Providence"),
                     ("PCD Complex", "Providence"), ("Bishop Hendricken High School", "Warwick"), ("JWU Harborside Campus", "Cranston")]
    sb = evs["Spring Break Tournament"]
    assert (sb.venue, sb.city, sb.state) == ("Paradise Coast Sports Complex", "Naples", "FL")


def test_best_link_keeps_boys_and_girls_apart():
    links = ["https://primetimelacrosse.com/event/primetime-fall-classic-girls/", "https://primetimelacrosse.com/event/primetime-fall-classic/",
             "https://primetimelacrosse.com/event/bulldog-brawl-girls/", "https://primetimelacrosse.com/event/bulldog-brawl/"]
    assert best_link("Fall Classic (Boys)", links).endswith("/primetime-fall-classic/")
    assert best_link("Fall Classic (Girls)", links).endswith("/primetime-fall-classic-girls/")
    assert best_link("Bulldog Brawl", links).endswith("/bulldog-brawl/")
    assert best_link("Girls Bulldog Brawl", links).endswith("/bulldog-brawl-girls/")


def test_sites_with_their_own_division_notes_and_primetime_site_lines(monkeypatch):
    from collectors.woodgoods_lacrosse import expand_sites
    c = TrilogyCollector(use_cache=False)
    fake_pages(c, monkeypatch, {
        c.URL: '<a href="https://trilogylacrosse.com/events/ad/">Autumn Drop OCT 25, 2026 | NJ</a>',
        "https://trilogylacrosse.com/events/ad/": "<h3>Locations</h3><p>Iron Peak Sports & Events</p><p>2032, 2034, 2035/36 Divisions</p>"
            "<p>Hillsborough Township, NJ</p><p>Pingry School - Basking Ridge</p><p>2031, 2033 Divisions</p><p>Basking Ridge, NJ</p>"
            "<h3>Divisions</h3><p>Girls Youth: 2031 - 2035/36</p>"})
    ad = c.collect()[0]
    assert [(s.venue, s.city) for s in expand_sites(ad)] == [("Iron Peak Sports & Events", "Hillsborough Township"),
                                                            ("Pingry School - Basking Ridge", "Basking Ridge")]
    text = ("Event Overview Date Oct 31st / Nov 1st Location Bryant University, Smithfield, RI (27, 28 & 29) Location NEBC, "
            "Northborough, MA (29, 30) Location Game On, Fitchburg, MA (Youth) Divisions 2027 - 2036")
    assert PrimeTimeCollector.page_sites(text) == [("Bryant University", "Smithfield", "RI"), ("NEBC", "Northborough", "MA"),
                                                   ("Game On", "Fitchburg", "MA")]
    mid = ("Location 2027-2030 | UMass Amherst Location 2031-2036 | Northborough / Bellingham / Wellesley, MA Divisions ... "
           "Location: UMass Amherst, Amherst, MA (2027-2030) Location: Northborough / Bellingham / Wellesley, MA (2031-2036)")
    assert PrimeTimeCollector.page_sites(mid) == [(None, "Northborough", "MA"), (None, "Bellingham", "MA"), (None, "Wellesley", "MA"),
                                                  ("UMass Amherst", "Amherst", "MA")]


def test_primetime_directions_block_is_not_another_site_and_day_notes_are_dropped(monkeypatch):
    t = ("Event Overview Oct. 25th, 2026 DATE Location Rogers Field, Devens, MA Divisions Boys ... Location & Directions "
         "Rogers Field 1 Jackson Rd, Devens, MA 01434")
    assert PrimeTimeCollector.page_sites(t) == [("Rogers Field", "Devens", "MA")]
    c = TrilogyCollector(use_cache=False)
    fake_pages(c, monkeypatch, {
        c.URL: '<a href="https://trilogylacrosse.com/events/vdc/">Veterans Day Classic Nov 14 + 15, 2026 | NJ</a>',
        "https://trilogylacrosse.com/events/vdc/": "<h3>Locations</h3><p>Mercer County Park &amp; Community College</p><p>SAT: 2032 + 2034</p>"
            "<p>SUN: 2027</p><p>West Windsor, NJ</p><p>Bucks Mill Park</p><p>SAT ONLY: 2035 &amp; 2036 / 37 (10v10 &amp; 7v7)</p>"
            "<p>Colts Neck, NJ</p><h3>Divisions</h3>"})
    assert [x[:3] for x in c.collect()[0].sites] == [("Mercer County Park & Community College", "West Windsor", "NJ"), ("Bucks Mill Park", "Colts Neck", "NJ")]


def test_primetime_directions_sections_are_the_site_list():
    t = ("Event Overview Date June 19th & 20th, 2027 Location URI & Cross Point Park Divisions 2031 - 2036 ... Location & Directions "
         "University of RI 45 Upper College Rd, Kingston, Ri 02881 Brawlin At The Beach Location & Directions Cross Point Park 34 Camp "
         "Thomas Wy., North Kingstown, RI 02852 Media Center")
    assert PrimeTimeCollector.page_sites(t) == [("University of RI", "Kingston", "RI"), ("Cross Point Park", "North Kingstown", "RI")]
    b = ("Event Overview June 12th & 13th, 2027 DATE Baltimore, MD Location Divisions 2028 - 2035 Location: Baltimore, MD ... "
         "Location & Directions Calvert Hall 8102 Lasalle Rd, Towson, MD 21286 Elevate")
    assert PrimeTimeCollector.page_sites(b) == [("Calvert Hall", "Towson", "MD")]


def test_directions_without_a_street_number_fall_back_to_the_overview():
    t = ("Event Overview Oct. 25th, 2026 DATE Location Rogers Field, Devens, MA Divisions Boys ... Location & Directions "
         "Rogers Field, Devens, MA 01434 Laxtoberfest Media Center Stay updated and relive it, Boston, MA")
    assert PrimeTimeCollector.page_sites(t) == [("Rogers Field", "Devens", "MA")]


def test_street_addresses_go_with_their_venue_not_a_hotel():
    from adapters.misc_sites import pick_address
    page = ("Location DE Turf Sports Complex 4000 Bay Road Frederica, DE 19946 Fees ... Hotels Hampton Inn 1568 N DuPont Hwy, "
            "Dover, DE 19901 Courtyard 655 N DuPont Hwy, Frederica, DE 19946")
    assert pick_address(page, "Frederica", "DE", "DE Turf Sports Complex") == "4000 Bay Road Frederica, DE 19946"
    assert pick_address(page, "Frederica", "DE") is None                      # two addresses in town, no venue to tell them apart
    assert pick_address("Venue & Location Santa Barbara Polo Club 3300 Via Real, Carpinteria, CA 93013", "Carpinteria", "CA",
                        "Santa Barbara Polo Club") == "3300 Via Real, Carpinteria, CA 93013"
    from collectors.woodgoods_lacrosse import to_common
    from core.model import Event
    row = to_common(Event(organizer="Victory", name="Gold Cup", start_date=dt.date(2026, 11, 7), venue="DE Turf Sports Complex",
                          city="Frederica", state="DE", address="4000 Bay Road Frederica, DE 19946"), "victory")
    assert row["raw"]["address"] == "4000 Bay Road Frederica, DE 19946"


def test_lowercase_state_and_address_in_another_town():
    from adapters.misc_sites import pick_address
    t = ("Location & Directions University of RI 45 Upper College Rd, Kingston, Ri 02881 Brawlin At The Beach Location & Directions "
         "Cross Point Park 34 Camp Thomas Wy., North Kingstown, RI 02852")
    assert pick_address(t, "Kingston", "RI", "University of RI") == "45 Upper College Rd, Kingston, RI 02881"
    assert pick_address(t, "North Kingstown", "RI", "Cross Point Park") == "34 Camp Thomas Wy., North Kingstown, RI 02852"


def test_address_found_after_a_later_mention_of_the_venue():
    from adapters.misc_sites import pick_address
    t = ("Gold Cup returns to DE Turf Sports Complex for another great weekend of lacrosse with teams from across the country, "
         "college coaches, vendors and more fun than ever before at the best facility on the east coast, see you there soon. "
         "Date & Time November 7 - 8, 2026 Location DE Turf Sports Complex 4000 Bay Road Frederica, DE 19946 Fees")
    assert pick_address(t, "Frederica", "DE", "DE Turf Sports Complex") == "4000 Bay Road Frederica, DE 19946"


def test_leagueapps_locations_section_lists_every_site():
    t = ("LOCATIONS Session I: Saturday, November 14th Cedar Lane Park: 1100 Cedar Ln, Bel Air, MD 21015 Calvert Regional Park: "
         "304 Brick Meeting House Road, North East MD Session II: Sunday, November 15th Cedar Lane Park: 1100 Cedar Ln, Bel Air, "
         "MD 21015 Calvert Regional Park: 304 Brick Meeting House Road, North East MD COST")
    sites = LeagueAppsCollector.location_sites(t)
    assert [(v, c, st) for v, c, st, _ in sites] == [("Cedar Lane Park", "Bel Air", "MD"), ("Calvert Regional Park", "North East", "MD")]
    t2 = ("LOCATIONS: North Worcester Sports Complex 9906 Buckingham Ln, Berlin, MD 21811 MAYS (Mid Atlantic Youth Sportsplex) "
          "6605 Morris Road Pittsville, MD 21850 Northside Park 200 125th St, Ocean City, MD 21842 SCHEDULE 2027")
    assert [v for v, *_ in LeagueAppsCollector.location_sites(t2)] == ["North Worcester Sports Complex",
                                                                      "MAYS (Mid Atlantic Youth Sportsplex)", "Northside Park"]


def test_venue_sections_list_every_site():
    from adapters.misc_sites import section_sites
    hogan = ("TEAM LIST LOCATIONS & DIRECTIONS Maryland Soccerplex 2028 & 2029 Divisions 18031 Central Park Circle, Boyds, MD 20841 "
             "Liberty Sports Park 2030 Division 220 Prince George's Boulevard Upper Marlboro, MD 20774 Annapolis High School 2032 "
             "Division 2028 - 2031 Semi Final Games 2700 Riva Road, Annapolis, MD 21401 Schedule COMING SOON! Hotels")
    assert [(v, c) for v, c, _, _ in section_sites(hogan)] == [("Maryland Soccerplex", "Boyds"), ("Liberty Sports Park", "Upper Marlboro"),
                                                                ("Annapolis High School", "Annapolis")]
    victory = ("04 Maps & Locations Westtown School- FIELD MAP 975 Westtown Rd, West Chester, PA 19382 West Chester University - "
               "FIELD MAP 855 S New Street, West Chester, PA 19383 05 Event Headquarters")
    assert [v for v, *_ in section_sites(victory)] == ["Westtown School", "West Chester University"]
    pll = ("Field Location(s) NORTH ELBA ATHLETIC FIELDS (1-7 + HQ) LACROSSE FIELDS WAY, LAKE PLACID, NY 12946 SARANAC LAKE HIGH "
           "SCHOOL (12) 79 CANARAS AVE, SARANAC LAKE, NY 12983 HORSE SHOW GROUNDS (8-11) 5514 CASCADE ROAD, LAKE PLACID, NY 12946 "
           "Tourney Quick Links")
    assert [c for _, c, _, _ in section_sites(pll)][-2:] == ["Saranac Lake", "Lake Placid"]


def test_section_sites_dedupe_spellings_and_drop_leftover_labels():
    from adapters.misc_sites import section_sites, addr_key
    assert addr_key("1100 Cedar Lane, Bel Air, MD") == addr_key("1100 Cedar Ln, Bel Air, MD 21015")
    t = ("MAP & DIRECTIONS Maryland State Fairgrounds 2200 York Rd, Lutherville-Timonium, MD 21093. FAIRGROUNDS SITE MAP Copperplex "
         "2007 Cedar Dr. Edgewood, MD 21040 COPPERPLEX SITE MAP EVENT DETAILS")
    assert [v for v, *_ in section_sites(t)] == ["Maryland State Fairgrounds", "Copperplex"]
    t2 = ("Facility Information MERCER COUNTY PARK/MERCER COUNTY COMMUNITY COLLEGE The park and college fields are next to each "
          "other but have different parking areas. Mercer County Park: 1638 Old Trenton Rd, West Windsor Township NJ, 08550 Mercer County Community "
          "College 1200 Old Trenton Rd. West Windsor, NJ 08550 2ND LOCATION TBD Event Resources")
    assert [v for v, *_ in section_sites(t2)] == ["Mercer County Park", "Mercer County Community College"]


def test_a_venue_is_never_sent_as_the_town():
    from collectors.woodgoods_lacrosse import to_common
    from collectors.common import normalize
    from core.model import Event
    mlt = normalize(to_common(Event(organizer="MLT", name="Spring Jam", start_date=dt.date(2027, 5, 8),
                                    venue="Farmingdale State College", state="NY"), "mlt"))
    assert (mlt["venue_name"], mlt["city"], mlt["state"], mlt["city_states"]) == ("Farmingdale State College", None, "NY", [])
    cary = to_common(Event(organizer="MLT", name="Carolina Box", start_date=dt.date(2027, 2, 6), venue="NetSports Complex, Cary",
                           state="NC"), "mlt")
    assert (cary["venue_name"], cary["city"], cary["city_states"]) == ("NetSports Complex", "Cary", ["Cary, NC"])
    assert cary["source_event_id"].endswith("netsports-complex-cary")          # id as before the split: no new row
    nebc = to_common(Event(organizer="PrimeTime", name="Fall Classic", start_date=dt.date(2026, 10, 31), venue="NEBC",
                           city="Northborough", state="MA"), "primetime")
    assert (nebc["venue_name"], nebc["city"]) == ("NEBC", "Northborough")


def test_alliance_venues_and_state_from_home_page_and_location_list():
    from adapters.leagueapps import AllianceCollector
    from core.model import Event
    home = ("The LEague Lacrosse EVENTs 2026 FALL INVITATIONAL NOVEMBER 21st-22nd, 2026 Saturday November 21 st , 2026 Kirkwood "
            "Sports, DE- 2028 & 2029 MSI, PA- 2030 Sandhill Fields, DE- 2031, 2032, 2033, 2034 & 2035 Sunday November 22 nd , 2026 "
            "Kirkwood Sports, DE- 2028 & 2029 MSI, PA- 2030 Sandhill Fields, DE- 2031,2032,2033,2034 & 2035 APPLY")
    ev = Event(organizer="Alliance", name="The League - Fall Invitational", start_date=dt.date(2026, 11, 21))
    sites, grads = AllianceCollector.home_sites(home, ev)
    assert sites == [("Kirkwood Sports", None, "DE", None), ("MSI", None, "PA", None), ("Sandhill Fields", None, "DE", None)]
    assert (min(grads), max(grads)) == (2028, 2035)
    page = ("Date : July 9th-11th, 2027 Cost : Youth (2030) - $4195 Location : Friday-Sunday: Maryland Soccerplex 2030AA & A, "
            "2031AA & A, 2032AA & A, 2033AA & A Troy Park & Blandair Park 2034 AA & A 2035 AA & A & 2036 Payment: A $1000 deposit")
    assert AllianceCollector.location_venues(page) == ["Maryland Soccerplex", "Troy Park", "Blandair Park"]


def test_a_missing_state_comes_from_the_same_venues_other_events():
    from collectors.woodgoods_lacrosse import fill_places
    from core.model import Event
    evs = [Event(organizer="MLT", name="Spring Jam", start_date=dt.date(2027, 5, 8), venue="Farmingdale State College", state="NY"),
           Event(organizer="MLT", name="Summer Faceoff", start_date=dt.date(2027, 6, 5), venue="Farmingdale State College"),
           Event(organizer="MLT", name="Odd One", start_date=dt.date(2027, 6, 5), venue="Somewhere Park")]
    fill_places(evs)
    assert evs[1].state == "NY" and evs[2].state is None


def test_event_ages_ignore_the_events_own_year():
    from collectors.common import event_ages
    nov = dt.date(2026, 11, 7)
    assert event_ages("2031 (8); 2032 (6); 2033 (6)", None, "2026 Liberty Rising Autumn Challenge", nov)[1:3] == (2031, 2033)
    assert event_ages("2029s (18)", None, "Apex Sophomore Select 2026", nov)[1:3] == (2029, 2029)
    assert event_ages(None, None, "2026 Fall Court Classic", nov)[1:3] == (None, None)       # just the event's year
    assert event_ages(None, None, "Boys 2027 - 2036 Fall Brawl", nov)[1:3] == (2027, 2036)
    assert event_ages("2026 (3); 2029 (5)", None, "Winter League", nov)[1:3] == (2029, 2029)    # 2026 grads have left


def test_venue_names_printed_before_an_address():
    # organizer event pages (2026-12-02): the venue sits before the street address in several shapes
    from collectors.organizers import extract as X
    vb = X.venue_before
    assert vb("Date & Time June 12 - 13, 2027 Location Galway Downs 38801 Los Corralitos Rd Temecula, CA 92592",
              "38801 Los Corralitos Rd Temecula, CA 92592") == "Galway Downs"
    assert vb("05 Maps & Locations Elgin Sports Park, Chicago, IL - FIELD MAP 709 Sports Way, Elgin, IL 60123",
              "709 Sports Way, Elgin, IL 60123") == "Elgin Sports Park"
    assert vb("2027 VAIL FIELD ASSIGNMENTS COMING SOON Ford Fields Ford Fields: 700 South Frontage Road E Vail, CO 81657",
              "700 South Frontage Road E Vail, CO 81657") == "Ford Fields"
    assert vb("PrimeTime Shootout Location & Directions UMass Amherst, Amherst, Massachusetts 300 Massachusetts Ave, Amherst MA 01003",
              "300 Massachusetts Ave, Amherst MA 01003") == "UMass Amherst"
    assert vb("Dates: June 5-6, 2027 Location: 337 E Mt Gallant Rd, Rock Hill, SC 29730", "337 E Mt Gallant Rd, Rock Hill, SC 29730") is None
    assert vb("Capelli Sport Complex 1659 Wayside Rd, Tinton Falls, NJ", "1659 Wayside Rd, Tinton Falls, NJ") == "Capelli Sport Complex"


def test_a_scraper_event_gets_its_venue_from_its_own_page_but_never_the_office():
    from adapters import details as Dt
    page = "Platinum Cup June 5-6, 2027 DE Turf Sports Complex 4000 Bay Road Frederica, DE 19963 Hotels: 56 Baltimore Avenue, Rehoboth Beach, DE"
    assert Dt.page_venue(page, "DE") == ("DE Turf Sports Complex", "4000 Bay Road Frederica, DE 19963", "Frederica", "DE")
    office = "ML8 Events 200 Biscayne Boulevard Way, Unit 3204 Miami, FL 33131"
    assert Dt.page_venue("The Spotlight October 16, 2027 Venue TBA " + office, None, office) is None
    assert Dt.page_venue("Summer Cup 975 Westtown Rd, West Chester, PA 19382", "MD") is None      # another state: not this event's


def test_a_facility_named_just_before_the_town():
    from collectors.organizers import extract as X
    assert X.venue_before_town("Tribz CA Tournament July 10 - 11, 2027 OC Great Park Irvine, CA", "Irvine, CA") == "OC Great Park"
    assert X.venue_before_town("Boys Summer Slam Westtown School West Chester, PA", "West Chester, PA") == "Westtown School"
    assert X.venue_before_town("Register now for our event in Irvine, CA", "Irvine, CA") is None
    assert X.venue_before_town("Hotels near the Park Irvine, CA", "Irvine, CA") is None
