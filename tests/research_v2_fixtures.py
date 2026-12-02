"""Offline fixtures for Research v2 tests: ScrapeCreators-shaped Ad Library JSON, pasted Ad Library cards, results
tables (creator-dashboard-like and ads-manager-like). Generic advertiser names only."""
import datetime, time

NOW = time.time()
DAY = 86400


def ad(aid, page, days, copies, collation=None, video=True, body="", active=True, page_id="111", plats=None,
       dur=None):
    snap = {"page_name": page, "body": {"text": body}, "display_format": "VIDEO" if video else "IMAGE",
            "link_url": f"https://shop.example.com/products/{aid}", "cta_text": "Shop Now", "title": f"Title {aid}",
            "cards": [], "videos": [{"video_hd_url": f"https://video.example.com/{aid}.mp4",
                                     "video_sd_url": f"https://video.example.com/{aid}-sd.mp4",
                                     "video_preview_image_url": f"https://img.example.com/{aid}_n.jpg"}] if video else [],
            "images": [] if video else [{"original_image_url": f"https://img.example.com/{aid}.jpg"}]}
    a = {"ad_archive_id": aid, "collation_id": collation or f"c{aid}", "collation_count": copies, "page_name": page,
         "page_id": page_id, "start_date": int(NOW - days * DAY), "end_date": int(NOW + DAY), "is_active": active,
         "publisher_platform": plats or ["FACEBOOK", "INSTAGRAM"], "snapshot": snap}
    if dur:
        a["duration_s"] = dur
    return a


COMPANY_PAGE_1 = {"success": True, "credits_charged": 1, "cursor": "CUR2", "results": [
    ad("1001", "Generic Jewelry Co", 120, 1, body="She opened the box and could not speak. Made for the ones you miss."),
    ad("1002", "Generic Jewelry Co", 8, 12, body="New: a quiet gift she reads with her fingertips."),
    ad("1003", "Generic Jewelry Co", 40, 4, collation="cSHARED"),
    ad("1004", "Generic Jewelry Co", 30, 4, collation="cSHARED"),   # same creative as 1003: collapsed
]}
COMPANY_PAGE_2 = {"success": True, "credits_charged": 1, "cursor": None, "results": [
    ad("1005", "Generic Jewelry Co", 3, 1, video=False),
    ad("1001", "Generic Jewelry Co", 120, 1),   # duplicate id across pages: dropped
]}
SEARCH_PAGE = {"success": True, "credits_charged": 1, "searchResults": [
    ad("2001", "Other Gift Shop", 200, 30, page_id="222",
       body="My mother in law laughed at my gift at dinner. Then she read what it said and went quiet for a long time."),
    ad("2002", "Third Store", 2, 9, page_id="333", dur=75),
    ad("2003", "Other Gift Shop", 15, 1, page_id="222"),
], "cursor": None}

TODAY = datetime.date.today()
STARTED = (TODAY - datetime.timedelta(days=50)).strftime("%b %d, %Y")
STARTED_NEW = (TODAY - datetime.timedelta(days=6)).strftime("%b %d, %Y")
PASTED_CARDS = f"""Library ID: 3001
Advertiser: Example Necklace Brand
Started running on {STARTED}
12 ads use this creative and text
https://www.facebook.com/ads/library/?id=3001
Her sister said it was cheap. The family went silent when she opened it.

https://www.facebook.com/ads/library/?id=3002
Page: Another Example Store
Started running on {STARTED_NEW}
8 ads use this creative and text
video 82 s

https://www.tiktok.com/@someone/video/7400000000000000001 45 days 3 copies
"""

CREATOR_TABLE = ("Video\tViews\tGMV\tOrders\tEst. commission\tPosted\n"
                 "The Toast at Dinner\t120,000\t$1,240.50\t31\t$186.07\t2026-11-02\n"
                 "Grandma's Last Letter\t45.5K\t$310.00\t8\t$46.50\t2026-11-05\n"
                 "Quiet gift v2\t9,800\t$0\t0\t$0\t2026-11-08\n"
                 "The Toast at Dinner\t30,000\t$400.00\t10\t$60.00\t2026-11-09\n"
                 "Total\t205,300\t$1,950.50\t49\t$292.57\t\n")

ADS_MANAGER_CSV = ("Ad name,Reporting starts,Amount spent (USD),Impressions,Link clicks,CTR (link click-through rate),"
                   "Purchases,Purchases conversion value,Purchase ROAS (return on ad spend)\n"
                   "the-toast hook A,2026-11-01,100.00,20000,400,2.00%,8,320.00,3.20\n"
                   "the-toast hook A,2026-11-02,50.00,10000,150,1.50%,2,80.00,1.60\n"
                   "inheritance letter,2026-11-01,80.00,16000,160,1.00%,1,40.00,0.50\n"
                   "\"calm, private message\",2026-11-01,60.00,12000,240,2.00%,3,150.00,2.50\n")
