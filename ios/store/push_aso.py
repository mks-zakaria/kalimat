#!/usr/bin/env python3
"""Pushes the search fields from listing.json to the version being prepared (never the live one):
name, subtitle and keywords for every locale, creating en-GB (indexed next to Arabic in every
Arab storefront) and fr-FR (also indexed in Egypt, Morocco, Algeria, Tunisia, Lebanon) when missing. Idempotent. Does not touch the version string or submit.

    python3 store/push_aso.py
"""
import json, os, sys
sys.path.insert(0, os.path.dirname(__file__))
from asc_api import api

APP = "6835100780"
L = json.load(open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "listing.json"), encoding="utf-8"))
LOCALES = [k for k, v in L.items() if isinstance(v, dict) and "keywords" in v]
WHATS_NEW_EN = "Now on iPad too. Gameplay is unchanged: 250 crosswords and word searches, and an IQ score that updates after every puzzle."

def call(method, path, body=None):
    st, j = api(method, path, body)
    if st >= 300:
        sys.exit(f"FAIL {method} {path} {st} {json.dumps(j, ensure_ascii=False)[:600]}")
    print("ok  ", method, path.split("?")[0]); return j

DRAFT = ("PREPARE_FOR_SUBMISSION", "DEVELOPER_REJECTED", "REJECTED")
info = next(d["id"] for d in call("GET", f"/v1/apps/{APP}/appInfos")["data"] if d["attributes"].get("state") in DRAFT)
version = next(d["id"] for d in call("GET", f"/v1/apps/{APP}/appStoreVersions")["data"] if d["attributes"]["appStoreState"] in DRAFT)

def locs(path): return {d["attributes"]["locale"]: d for d in call("GET", path)["data"]}

have = locs(f"/v1/appInfos/{info}/appInfoLocalizations")
for locale in LOCALES:
    attrs = {"name": L[locale]["name"], "subtitle": L[locale]["subtitle"], "privacyPolicyUrl": L["urls"]["privacy"]}
    if locale in have:
        call("PATCH", f"/v1/appInfoLocalizations/{have[locale]['id']}", {"data": {"type": "appInfoLocalizations", "id": have[locale]["id"], "attributes": attrs}})
    else:
        call("POST", "/v1/appInfoLocalizations", {"data": {"type": "appInfoLocalizations", "attributes": {"locale": locale, **attrs},
            "relationships": {"appInfo": {"data": {"type": "appInfos", "id": info}}}}})

have = locs(f"/v1/appStoreVersions/{version}/appStoreVersionLocalizations")   # re-fetch: en-GB was auto-created
en_new = (have.get("en-US", {}).get("attributes", {}).get("whatsNew")) or WHATS_NEW_EN
for locale in LOCALES:
    d = L[locale]
    attrs = {"keywords": d["keywords"]}
    if locale not in ("ar-SA", "en-US"):          # the two original locales keep their reviewed texts
        attrs.update(description=d["description"], promotionalText=d["promotionalText"],
                     whatsNew=d.get("whatsNew") or en_new,
                     supportUrl=L["urls"]["support"], marketingUrl=L["urls"]["marketing"])
    if locale in have:
        call("PATCH", f"/v1/appStoreVersionLocalizations/{have[locale]['id']}", {"data": {"type": "appStoreVersionLocalizations", "id": have[locale]["id"], "attributes": attrs}})
    else:
        call("POST", "/v1/appStoreVersionLocalizations", {"data": {"type": "appStoreVersionLocalizations", "attributes": {"locale": locale, **attrs},
            "relationships": {"appStoreVersion": {"data": {"type": "appStoreVersions", "id": version}}}}})
print("done: draft version only; nothing submitted")
