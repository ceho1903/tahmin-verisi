# -*- coding: utf-8 -*-
"""ESPN veri toplayici - GitHub Actions icinde calisir.

ESPN'in halka acik futbol uclarindan takim istatistiklerini toplar ve
veri/espn.json dosyasina yazar. Boylece veri, engelli bir hattan degil
GitHub sunucularindan cekilir.

Calistirma: python veri_topla.py
Cikti:      veri/espn.json
"""
import json, os, time, unicodedata, urllib.error, urllib.parse, urllib.request
from difflib import SequenceMatcher

ESPN = "https://site.api.espn.com/apis/site/v2/sports/soccer/"

# iddaa lig adi -> ESPN lig kodu
LIGLER = [
    ("Türkiye Süper Lig", "tur.1"),
    ("İngiltere Premier Lig", "eng.1"),
    ("Almanya Bundesliga", "ger.1"),
    ("İtalya Serie A", "ita.1"),
    ("Fransa Ligue 1", "fra.1"),
    ("İspanya LaLiga", "esp.1"),
]

MAC_SAYISI = 10          # takim basina kac gecmis mac toplansin
OZET_SAYISI = 4          # kac macin ozeti (gol dakikasi, kadro) cekilsin
KOK = os.path.dirname(os.path.abspath(__file__))
CIKTI = os.path.join(KOK, "veri", "espn.json")


def turkce(s):
    return (s or "").lower().replace("ı", "i").replace("İ", "i").replace("ş", "s").replace("ğ", "g") \
        .replace("ü", "u").replace("ö", "o").replace("ç", "c")


def sade(ad):
    s = turkce(ad).replace("ø", "o").replace("ß", "ss")
    s = "".join(c for c in unicodedata.normalize("NFKD", s) if not unicodedata.combining(c))
    return " ".join(s.split())


def benzer(a, b):
    a, b = sade(a), sade(b)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    r = SequenceMatcher(None, a, b).ratio()
    if a in b or b in a:
        r = max(r, 0.85)
    return r


def indir(url, deneme=3):
    bas = {"User-Agent": "Mozilla/5.0 (iddaa-lab-veri; kisisel kullanim)", "Accept": "application/json"}
    son = None
    for i in range(deneme):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=bas), timeout=30) as r:
                return json.loads(r.read().decode("utf-8", "replace"))
        except (urllib.error.HTTPError, urllib.error.URLError, OSError, ValueError) as x:
            son = x
            time.sleep(2 * (i + 1))
    print("   ! alinamadi: %s (%s)" % (url, son))
    return {}


def espn(yol):
    return indir(ESPN + yol)


def takimlar(kod):
    j = espn("%s/teams" % kod)
    out = {}
    for t in (((j.get("sports") or [{}])[0].get("leagues") or [{}])[0].get("teams") or []):
        takim = t.get("team") or {}
        if takim.get("displayName"):
            out[takim["displayName"]] = takim.get("id")
    return out


def istatistik(y):
    return {x.get("name"): (x.get("displayValue") or x.get("value")) for x in (y.get("statistics") or [])}


def sayi(ist, ad):
    try:
        return float(str(ist.get(ad)).replace("%", "").strip())
    except (TypeError, ValueError):
        return None


def mac_donustur(e):
    for c in e.get("competitions") or []:
        durum = (c.get("status") or {}).get("type") or {}
        takimlar = {}
        for y in c.get("competitors") or []:
            t = y.get("team") or {}
            takimlar[y.get("homeAway")] = {
                "ad": t.get("displayName") or "", "skor": y.get("score"),
                "form": y.get("form"), "ist": istatistik(y)}
        return {"id": e.get("id"), "tarih": c.get("date") or e.get("date"),
                "bitti": bool(durum.get("completed")),
                "ev": takimlar.get("home", {}), "dep": takimlar.get("away", {})}
    return None


def maclar(kod, kimlik):
    j = espn("%s/teams/%s/schedule" % (kod, kimlik))
    out = []
    for e in j.get("events") or []:
        m = mac_donustur(e)
        if m:
            out.append(m)
    return out


def ozet(kod, mac_kimlik):
    j = espn("%s/summary?event=%s" % (kod, mac_kimlik))
    goller, kadro = [], {}
    for o in (j.get("keyEvents") or []):
        if (o.get("type") or {}).get("text") != "Goal" or o.get("ownGoal"):
            continue
        goller.append({"takim": ((o.get("team") or {}).get("displayName") or ""),
                       "dakika": int(((o.get("clock") or {}).get("value") or 0) / 60)})
    for r in (j.get("rosters") or []):
        ad = ((r.get("team") or {}).get("displayName")) or ""
        kadro[ad] = [((p.get("athlete") or {}).get("displayName") or "")
                     for p in (r.get("roster") or []) if p.get("starter")]
    return {"goller": goller, "kadro": kadro}


def main():
    sonuc = {"olusturma": int(time.time()), "kaynak": "ESPN site API", "ligler": {}}
    for lig_adi, kod in LIGLER:
        print("== %s (%s)" % (lig_adi, kod))
        tk = takimlar(kod)
        if not tk:
            print("   ! takim listesi gelmedi, atlaniyor")
            continue
        kayit = {}
        for ad, kimlik in tk.items():
            ms = [m for m in maclar(kod, kimlik) if m.get("bitti")]
            if not ms:
                continue
            ms = ms[:MAC_SAYISI]
            # Son maclarin ozeti: gol dakikasi ve ilk 11
            for m in ms[:OZET_SAYISI]:
                if m.get("id"):
                    z = ozet(kod, m["id"])
                    m["goller"] = z["goller"]
                    m["ilk11"] = z["kadro"]
            kayit[ad] = {"id": kimlik, "maclar": ms}
            print("   %-28s %d maç" % (ad[:28], len(ms)))
        sonuc["ligler"][lig_adi] = kayit

    os.makedirs(os.path.dirname(CIKTI), exist_ok=True)
    with open(CIKTI, "w", encoding="utf-8") as f:
        json.dump(sonuc, f, ensure_ascii=False)
    boyut = os.path.getsize(CIKTI) / 1024.0
    print("\nYazildi: %s (%.1f KB)" % (CIKTI, boyut))
    toplam = sum(len(v) for v in sonuc["ligler"].values())
    print("Toplam takim: %d" % toplam)


if __name__ == "__main__":
    main()
