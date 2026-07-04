import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from beatscout.contacts import extract_contacts
from beatscout.niche import build_niche_model


def test_email_priority_and_dedup():
    c = extract_contacts(["mail prod@beats.com", "again prod@beats.com", "x@example.com"])
    assert c.emails == ["prod@beats.com"]  # dedup + мусорный example отсеян
    assert c.contactability == "email"


def test_platforms_extracted():
    c = extract_contacts(["ig instagram.com/me", "store beatstars.com/me", "tg t.me/me"])
    assert "instagram" in c.platforms and "beatstars" in c.platforms and "telegram" in c.platforms


def test_email_domain_not_treated_as_website():
    c = extract_contacts(["contact me@gmail.com"])
    assert "website" not in c.platforms


def test_social_only_contactability():
    c = extract_contacts(["only ig instagram.com/me"])
    assert c.contactability == "social_only"


def test_no_contacts():
    c = extract_contacts(["just a description with no contacts"])
    assert c.contactability == "none"


def test_niche_needs_enough_channels():
    assert build_niche_model([(300, 5000), (400, 4000)]) is None  # <5


def test_niche_level_ratio():
    nm = build_niche_model([(300, 5000), (1200, 8000), (450, 3000),
                            (900, 6000), (200, 4000), (1500, 10000)])
    assert nm is not None
    # канал с 300 просмотрами на 5000 подписчиков — ниже ожидания
    assert nm.level_ratio(300, 5000) < 1.0
