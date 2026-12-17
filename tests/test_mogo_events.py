import json
import sys
import unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import mogo_events as m

def entry(name,badge,stamp):
    return {"name":f"{name} ({badge})","startDate":stamp}

def card(name,badge,slug,times,timer=""):
    return f'<div class="ev-card-body"><h3 class="ev-card-name"><a href="/monopoly-go/events/{slug}">{name}</a></h3><span class="ev-type-badge">{badge}</span><span class="ev-time-range">{times}</span>{timer}</div>'

def fixture(entries,cards):
    return ('<html><script type="application/ld+json">'+json.dumps({"@type":"ItemList","itemListElement":entries})+'</script><body>'+''.join(cards)+'</body></html>').encode()

def rewardpage(e,points=15,dice=25,count=2):
    return f'''<html><script type="application/ld+json">{json.dumps({"@type":"Event","url":e["source"],"name":"Monopoly GO "+e["name"],"startDate":e["start"],"endDate":e["end"]})}</script>
    <div class="ep-row"><div class="ep-row-n">1</div><div class="ep-row-reward"><img alt="Racers flags"><span>x60</span></div><div class="ep-row-pts"><strong>5</strong><small>points</small></div></div>
    <div class="ep-row"><div class="ep-row-n">2</div><div class="ep-row-reward"><img alt="Dice"><span>x25</span></div><div class="ep-row-pts"><strong>10</strong><small>points</small></div></div>
    <div class="ep-stat"><span>Milestones</span><strong>{count}</strong></div><div class="ep-stat"><span>Points to finish</span><strong>{points}</strong></div><div class="ep-stat"><span>Dice in rewards</span><strong>{dice}</strong></div></html>'''.encode()

class CalendarTest(unittest.TestCase):
    def setUp(self):
        self.rows=m.calendar(fixture(
            [entry("Electric Wins","Event","2026-12-16T21:00:00Z"),
             entry("High Roller","High Roller","2026-12-31T20:00:00Z"),
             entry("High Roller","High Roller","2026-12-31T08:00:00Z")],
            [card("Electric Wins","Event","electric-wins-dec-16-2026","Dec 16 9:00 PM to Dec 18 5:59 PM"),
             card("High Roller","High Roller","high-roller-dec-31-2026-20-00-utc","8:00 PM to 1:59 AM (Jan 1)","10m timer"),
             card("High Roller","High Roller","high-roller-dec-31-2026-08-00-utc","8:00 AM to 1:59 PM","1h timer")]))
    def test_calendar(self):
        self.assertEqual(len(self.rows),3)
        self.assertEqual(self.rows[2]["end"],"2027-01-01T01:59:00Z")
        self.assertEqual(self.rows[2]["durationMinutes"],10)
        self.assertEqual(self.rows[1]["durationMinutes"],60)
    def test_truncated_ld_and_local_offset(self):
        rows=m.calendar(fixture(
            [entry("Electric Wins","Event","2026-12-16T21:00:00Z")],
            [card("Electric Wins","Event","electric-wins-dec-16-2026","Dec 16 10:00 PM to Dec 18 6:59 PM"),
             card("High Roller","High Roller","high-roller-dec-31-2026-20-00-utc","9:00 PM to 2:59 AM (Jan 1)","10m timer"),
             card("Tycoon Class","Tycoon Class","tycoon-class-jan-1-2027","Jan 1 7:00 PM to Jan 2 6:59 PM")]))
        self.assertEqual(len(rows),3)
        self.assertEqual(rows[1]["end"],"2027-01-01T01:59:00Z")
        self.assertEqual(rows[2]["start"],"2027-01-01T18:00:00Z")
    def test_timezone_mismatch(self):
        with self.assertRaises(ValueError):
            m.end_time("10:00 PM to 5:59 PM",m.utc("2026-12-16T21:00:00Z"))
    def test_rewards(self):
        res=m.detail(rewardpage(self.rows[0]),self.rows[0])
        self.assertTrue(res["complete"])
        self.assertEqual(res["levels"][0]["tokens"],60)
        self.assertEqual(res["levels"][1]["dice"],25)
    def test_incomplete(self):
        for kwargs in ({"count":3},{"points":20},{"dice":30}):
            with self.assertRaises(ValueError): m.detail(rewardpage(self.rows[0],**kwargs),self.rows[0])
    def test_url(self):
        for u in ("https://evil.example/monopoly-go/events/x", "https://mogostickers.com/api/x", "https://mogostickers.com/monopoly-go/events/x?x=1"):
            with self.assertRaises(ValueError): m.safe_url(u)

if __name__=="__main__":
    unittest.main()
