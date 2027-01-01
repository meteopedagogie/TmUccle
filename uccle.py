#!/usr/bin/env python3
"""Température moyenne mensuelle à Uccle : relevés horaires de l'IRM et projection à 10 jours.

Journée = 0 h à 24 h en temps universel (UTC), comme dans la liste publiée par l'IRM.
Usage : python uccle.py [--tout]   (--tout refait aussi les scores, l'archive et l'image)
"""
import calendar
import csv
import datetime as dt
import json
import math
import os
import re
import sys
import time
from zoneinfo import ZoneInfo

import requests

UTC, BXL = dt.timezone.utc, ZoneInfo("Europe/Brussels")
JOUR, HEURE = dt.timedelta(days=1), dt.timedelta(hours=1)
WFS = "https://opendata.meteo.be/service/ows"
LISTE = "https://www.meteo.be/resources/climatology/uccle_month/Uccle_observations.txt"
ENSEMBLE = "https://ensemble-api.open-meteo.com/v1/ensemble"
PREV = "https://api.open-meteo.com/v1/forecast"
ANCIENS = "https://previous-runs-api.open-meteo.com/v1/forecast"
POINT = {"latitude": 50.798, "longitude": 4.359, "timezone": "GMT"}
MODELES = {"ecmwf_aifs025_single": "Européen IA (AIFS)", "ecmwf_ifs": "Européen classique (IFS)",
           "icon_global": "ICON Global"}
ENSEMBLES = {"ecmwf_aifs025_ensemble_mean": "Ensemble IA (AIFS)", "ecmwf_ifs025_ensemble_mean": "Ensemble classique (IFS)"}
GOOGLE = {"google_weathernext2_ensemble_mean": "IA de Google (WeatherNext 2)"}   # ajouté le 31 décembre 2026, après un test de juin à décembre
# IA allemande (AICON), à l'essai depuis le 31 décembre 2026 : à chaque échéance, elle compte dans la prévision tant qu'elle ne la dégrade pas nettement.
# Le programme compare chaque jour l'erreur avec et sans elle, sur les 60 derniers jours connus.
APPRENTI = {"dwd_aicon_global_native": "IA allemande (AICON)"}
TOUS = {**MODELES, **ENSEMBLES, **GOOGLE, **APPRENTI}
MEMOIRE, MINIMUM, SEUIL = 60, 30, 0.02   # jours retenus, jours nécessaires pour juger, dégradation (°C) qui fait sortir AICON
ADMIS = {}                               # {échéance: True ou False}, rempli au démarrage
HORIZON = 10
# Comparaison directe des deux familles européennes
FAMILLES = {"deterministes": ("Déterministes européens", ["ecmwf_ifs", "ecmwf_aifs025_single"]),
            "ensembles": ("Ensembles européens", list(ENSEMBLES))}


def recette_de_base(k):
    """Modèles moyennés à k jours d'échéance, sans AICON."""
    if k <= 5:
        return [*MODELES, *GOOGLE]
    if k <= 7:
        return [*MODELES, *ENSEMBLES, *GOOGLE]
    return [m for m in (*MODELES, *ENSEMBLES, *GOOGLE) if m != "icon_global"]


def recette(k):
    """Modèles moyennés à k jours d'échéance, AICON comprise là où elle est admise."""
    return recette_de_base(k) + (list(APPRENTI) if k <= 7 and ADMIS.get(min(max(k, 1), 6), True) else [])


def juger(lignes):
    """{échéance: (jours, erreur sans AICON, erreur avec, admise)} ; rejoue l'historique pour garder la même décision près du seuil."""
    bilan = {}
    for k in range(1, 7):
        E, admise = sorted((l["jour"], float(l["sans"]), float(l["avec"])) for l in lignes if int(l["echeance"]) == k), True
        for i in range(MINIMUM, len(E) + 1):
            q = E[max(0, i - MEMOIRE):i]
            gain = moyenne([x[1] for x in q]) - moyenne([x[2] for x in q])
            admise = gain >= -SEUIL if admise else gain > 0
        q = E[-MEMOIRE:]
        if q:
            bilan[k] = (len(q), moyenne([x[1] for x in q]), moyenne([x[2] for x in q]), admise)
            ADMIS[k] = admise
    return bilan


def apprendre(P, V, part, echeance_biais, prolonge):
    """Ajoute à donnees/apprentissage.csv l'erreur des derniers jours connus, avec et sans AICON, après correction du biais."""
    lignes = {(l["jour"], int(l["echeance"])): l for l in lire_csv("donnees/apprentissage.csv")}
    for k in range(1, 7):
        base = recette_de_base(k)
        for d in sorted(V)[-8:]:
            if (d.isoformat(), k) in lignes:
                continue
            x = {}
            for m in [*base, *APPRENTI]:
                S, kb = P.get(m, {}).get(k, {}), min(k, echeance_biais)
                B, c = P.get(m, {}).get(kb, {}), 0.0
                if k <= echeance_biais or prolonge:
                    e = [B[j] - V[j] for j in (d - i * JOUR for i in range(k + 1, k + 31)) if j in B and j in V]
                    if len(e) < 15:
                        continue
                    c = part * moyenne(e)
                if d in S:
                    x[m] = S[d] - c
            if len(x) == len(base) + len(APPRENTI):
                lignes[d.isoformat(), k] = {"jour": d.isoformat(), "echeance": k, "sans": round(abs(moyenne([x[m] for m in base]) - V[d]), 2),
                                            "avec": round(abs(moyenne(list(x.values())) - V[d]), 2)}
    ecrire_csv("donnees/apprentissage.csv", ["jour", "echeance", "sans", "avec"], [lignes[c] for c in sorted(lignes)])


def section_apprentissage(nb):
    """Tableau de l'essai d'AICON, pour la page d'accueil."""
    bilan = juger(lire_csv("donnees/apprentissage.csv"))
    if not bilan:
        return []
    L = ["## L'IA allemande (AICON) à l'essai", "",
         f"Erreur de notre prévision sans elle, puis avec elle, sur les {MEMOIRE} derniers jours connus au plus.", "",
         "| Prévision faite | Sans AICON | Avec AICON | Jours | Décision |", "|---|---|---|---|---|"]
    decision = {True: "**utilisée**", False: "écartée pour l'instant"}
    L += [f"| {k} jour{'s' * (k > 1)} avant | {nb(a, 2)} °C | {nb(b, 2)} °C | {n} | {decision[ok]} |"
          for k, (n, a, b, ok) in bilan.items()]
    return L + ["", "La décision est revue chaque jour : à chaque échéance, AICON sort de la prévision si elle la dégrade de plus de 0,02 °C, et y revient dès qu'elle l'améliore.", ""]


# Normales mensuelles 1991-2020 (IRM)
NORMALES = [3.7, 4.2, 7.1, 10.4, 13.9, 16.7, 18.7, 18.4, 15.2, 11.3, 7.2, 4.3]
NORMALE_ANNEE = 11.0   # normale annuelle publiée ; la moyenne des normales mensuelles, arrondies au dixième, donne 10,96
# Écart type des anomalies quotidiennes par mois, et leur persistance d'un jour à l'autre (Uccle, 2005-2026)
SIGMA, PERSISTANCE = [3.91, 3.94, 3.43, 3.58, 3.46, 3.42, 3.16, 2.94, 2.77, 3.10, 3.16, 3.92], 0.81
# Erreur type de la prévision retenue, de 0 à 10 jours, et lien entre les erreurs de deux jours successifs (test avril-décembre 2026)
ERREUR = [0.4, 0.6, 0.7, 0.85, 1.1, 1.4, 1.65, 2.05, 2.6, 3.0, 3.4]
LIENS = [0.7] * 7 + [0.75] * 3
PART_BIAIS, ECHEANCE_BIAIS = 0.5, 5   # on corrige la moitié du biais, jusqu'à 5 jours
TOLERANCE = 0.1                       # écart admis entre notre calcul et l'IRM
# Années les plus chaudes, tracées en fond : 2020 et 2022 pour 2026, puis 2026 seule
REPERES = {2026: [2020, 2022]}
REPERE_SUIVANT = [2026]
MARGE_ANNEE = 0.1                     # projection annuelle : le 15 décembre, ou dès le 1er si elle est précise à ± 0,1 °C
MOIS = "janvier février mars avril mai juin juillet août septembre octobre novembre décembre".split()


# ---------- outils ----------
def nb(x, n=1, signe=False):
    if x is None:
        return "–"
    x = round(x + 0.0, n) + 0.0
    return (f"{x:+.{n}f}" if signe else f"{x:.{n}f}").replace(".", ",").replace("-", "−")


def date_fr(d, annee=False):
    return f"{'1er' if d.day == 1 else d.day} {MOIS[d.month - 1]}" + (f" {d.year}" if annee else "")


def moyenne(v):
    return sum(v) / len(v)


def telecharger(url, params=None):
    for essai in range(3):
        try:
            r = requests.get(url, params=params, timeout=60, headers={"User-Agent": "TmUccle (github.com/meteopedagogie/TmUccle)"})
            r.raise_for_status()
            return r
        except requests.RequestException as e:
            erreur = e
            time.sleep(5 * (essai + 1))
    raise erreur


def lire_csv(chemin):
    if not os.path.exists(chemin):
        return []
    with open(chemin, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def ecrire_csv(chemin, champs, lignes):
    with open(chemin, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, champs, lineterminator="\n")
        w.writeheader()
        w.writerows(lignes)


# ---------- sources ----------
def releves_horaires(debut):
    """Moyennes horaires de l'IRM. L'heure H couvre les 6 valeurs de 10 minutes de (H-1) h 10 à H h."""
    r = telecharger(WFS, {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typenames": "aws:aws_1hour",
                          "outputformat": "application/json",
                          "CQL_FILTER": f"code=6447 AND timestamp>='{debut:%Y-%m-%dT%H:%M:%SZ}'"})
    sortie = {}
    for f in r.json()["features"]:
        p = f["properties"]
        if p["temp_dry_shelter_avg"] is not None:
            sortie[dt.datetime.fromisoformat(p["timestamp"].replace("Z", "+00:00"))] = p["temp_dry_shelter_avg"]
    if not sortie:
        raise ValueError("aucun relevé horaire reçu de l'IRM")
    return sortie


def liste_publiee():
    """Moyennes quotidiennes publiées par l'IRM (60 derniers jours)."""
    sortie = {}
    for m in re.finditer(r"^\s*(\d\d)-(\d\d)-(\d{4})\s+(\S+)\s+(\S+)\s+(\S+)", telecharger(LISTE).text, re.M):
        try:
            sortie[dt.date(int(m[3]), int(m[2]), int(m[1]))] = float(m[6])
        except ValueError:
            pass
    if not sortie:
        raise ValueError("liste quotidienne de l'IRM illisible")
    return sortie


def moyennes_quotidiennes(debut, fin=None):
    """Moyennes quotidiennes de la station automatique d'Uccle (début d'année manquant, années repères)."""
    r = telecharger(WFS, {"service": "WFS", "version": "2.0.0", "request": "GetFeature", "typenames": "aws:aws_1day",
                          "outputformat": "application/json",
                          "CQL_FILTER": f"code=6447 AND timestamp>='{debut:%Y-%m-%d}T00:00:00Z'" +
                          (f" AND timestamp<='{fin:%Y-%m-%d}T00:00:00Z'" if fin else "")})
    P = [f["properties"] for f in r.json()["features"]]
    return {dt.date.fromisoformat(p["timestamp"][:10]): p["temp_avg"] for p in P if p["temp_avg"] is not None}


def previsions():
    """{modèle: {instant UTC: température}}, des 3 derniers jours aux 10 prochains."""
    sortie = {}
    for url, liste in ((PREV, MODELES), (ENSEMBLE, ENSEMBLES), (ENSEMBLE, GOOGLE), (PREV, APPRENTI)):
        try:
            h = telecharger(url, {**POINT, "hourly": "temperature_2m", "models": ",".join(liste),
                                  "past_days": 3, "forecast_days": HORIZON + 1}).json()["hourly"]
        except (requests.RequestException, KeyError, ValueError) as e:
            if liste is MODELES:
                raise
            print("Indisponible :", ", ".join(liste.values()), e)
            continue
        T = [dt.datetime.fromisoformat(t).replace(tzinfo=UTC) for t in h["time"]]
        for m in liste:
            sortie[m] = {t: v for t, v in zip(T, h.get(f"temperature_2m_{m}", h.get("temperature_2m", []))) if v is not None}
    return sortie


def previsions_en_memoire(maintenant):
    """Prévisions renouvelées toutes les 3 heures ; les dernières reçues servent encore si le service refuse, jusqu'à 24 heures."""
    chemin, C, age = "donnees/dernieres_previsions.json", None, None
    if os.path.exists(chemin):
        C = json.load(open(chemin, encoding="utf-8"))
        age = (maintenant - dt.datetime.fromisoformat(C["recues"])) / HEURE
        F = {m: {dt.datetime.fromisoformat(x["debut"]) + HEURE * i: v for i, v in enumerate(x["valeurs"]) if v is not None}
             for m, x in C["modeles"].items()}
        if 0 <= age < 2.8 and len(F) == len(TOUS):
            return F
    try:
        N = previsions()
    except (requests.RequestException, KeyError, ValueError) as e:
        if C and 0 <= age < 24:
            print(f"Prévisions refusées ({type(e).__name__}) : celles d'il y a {age:.0f} h sont réutilisées")
            return F
        raise
    if C and age < 24:
        for m in TOUS:   # un ensemble manquant est repris de la réception précédente
            if m not in N and m in F:
                N[m] = F[m]
    modeles = {}
    for m, T in N.items():
        a, b = min(T), max(T)
        modeles[m] = {"debut": a.isoformat(), "valeurs": [T.get(a + HEURE * i) for i in range(int((b - a) / HEURE) + 1)]}
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump({"recues": maintenant.isoformat(timespec="minutes"), "modeles": modeles}, f)
    return N


def anciennes_previsions():
    """{modèle: {échéance: {jour: moyenne prévue}}} sur les 40 derniers jours."""
    noms = ["temperature_2m"] + [f"temperature_2m_previous_day{k}" for k in range(1, 8)]
    sortie = {}
    for m in TOUS:
        try:
            h = telecharger(ANCIENS, {**POINT, "hourly": ",".join(noms), "models": m, "past_days": 40,
                                      "forecast_days": 1}).json()["hourly"]
        except (requests.RequestException, KeyError, ValueError) as e:
            if m not in GOOGLE and m not in APPRENTI:
                raise
            print("Anciennes prévisions indisponibles :", TOUS[m], e)
            h = {"time": []}
        sortie[m] = {}
        for k, nom in enumerate(noms):
            sortie[m][k] = {}
            for i in range(0, len(h["time"]), 24):
                v = h.get(nom, [])[i:i + 24]
                if len(v) == 24 and None not in v:
                    sortie[m][k][dt.date.fromisoformat(h["time"][i][:10])] = moyenne(v)
    return sortie


# ---------- calculs ----------
def _interpole(noeuds, d):
    a, m = (d.year, d.month) if d.day >= 15 else ((d.year, d.month - 1) if d.month > 1 else (d.year - 1, 12))
    b = dt.date(a + m // 12, m % 12 + 1, 15)
    x = (d - dt.date(a, m, 15)).days / (b - dt.date(a, m, 15)).days
    return noeuds[m - 1] * (1 - x) + noeuds[m % 12] * x


def _noeuds():
    n = list(NORMALES)
    mois = [[dt.date(2027, m, j + 1) for j in range(calendar.monthrange(2027, m)[1])] for m in range(1, 13)]
    for _ in range(40):
        ecarts = [N - moyenne([_interpole(n, d) for d in j]) for N, j in zip(NORMALES, mois)]
        n = [x + e for x, e in zip(n, ecarts)]
    return n


NOEUDS = _noeuds()


def normale(d):
    """Normale du jour, interpolée ; sa moyenne sur un mois redonne la normale du mois."""
    return _interpole(NOEUDS, d)


AJUSTEMENTS = {}


def ecart_annuel(v, d):
    """Écart du jour à la normale, calé pour que le total de l'année soit exactement « moyenne - 11,0 »."""
    if d.year not in AJUSTEMENTS:
        n = 366 if calendar.isleap(d.year) else 365
        AJUSTEMENTS[d.year] = NORMALE_ANNEE - moyenne([normale(dt.date(d.year, 1, 1) + i * JOUR) for i in range(n)])
    return v - normale(d) - AJUSTEMENTS[d.year]


def heures_du_jour(H, d):
    """Les 24 moyennes horaires du jour d : de 1 h UTC à 0 h UTC le lendemain."""
    z = dt.datetime(d.year, d.month, d.day, tzinfo=UTC)
    return [H.get(z + HEURE * (i + 1)) for i in range(24)]


def journalier(H, publie, anciens, aujourdhui):
    """Moyenne quotidienne retenue : notre calcul, contrôlé par la valeur de l'IRM."""
    D = {dt.date.fromisoformat(r["date"]): r for r in anciens}
    for d in sorted({t.date() for t in H} | {(t - HEURE).date() for t in H} | set(publie)):
        if d >= aujourdhui:
            continue
        v = [x for x in heures_du_jour(H, d) if x is not None]
        avant = D.get(d, {})
        calc = round(moyenne(v), 2) if len(v) == 24 else (float(avant["calcul"]) if avant.get("calcul") else None)
        pub = publie.get(d, float(avant["irm"]) if avant.get("irm") else None)
        ecart = round(calc - pub, 2) if None not in (calc, pub) else None
        bon = calc is not None and (ecart is None or abs(ecart) <= TOLERANCE)
        retenu = calc if bon else pub
        if retenu is not None:
            D[d] = {"date": d.isoformat(), "calcul": "" if calc is None else calc, "irm": "" if pub is None else pub,
                    "ecart": "" if ecart is None else ecart, "retenu": retenu}
    return dict(sorted(D.items()))


def calcul_scores(P, V):
    """Biais et erreur moyenne : 30 derniers jours (correction) et par mois (classement)."""
    # De 8 à 10 jours : nos propres prévisions archivées, seules disponibles
    A = {}
    for l in lire_csv("donnees/previsions.csv"):
        d = dt.date.fromisoformat(l["jour"])
        k = (d - dt.date.fromisoformat(l["emission"])).days
        if 8 <= k <= HORIZON:
            A.setdefault((l["modele"], k), {})[d] = float(l["prevision"])
    P = {m: {**P[m], **{k: A.get((m, k), {}) for k in range(8, HORIZON + 1)}} for m in P}

    def moyennes(modeles, k):
        S = [P[m][k] for m in modeles if P[m][k]]
        return {d: moyenne([x[d] for x in S]) for d in set.intersection(*map(set, S))} if S else {}

    ens = {k: moyennes(recette(k), k) for k in range(HORIZON + 1)}   # ICON Global n'a pas d'archive à 7 jours
    familles = {f: {k: moyennes(q, k) for k in range(HORIZON + 1)} for f, (_, q) in FAMILLES.items()}
    fin = max(V)
    biais, mensuel = {}, []
    premier = min(d for m in P for d in P[m][0])
    mois = sorted({(d.year, d.month) for d in V if d >= premier and dt.date(d.year, d.month, 1) >= premier})
    for nom, S in [*P.items(), ("moyenne", ens), *familles.items()]:
        for k in range(HORIZON + 1):
            e = {d: x - V[d] for d, x in S[k].items() if d in V}
            r = [x for d, x in e.items() if d > fin - 30 * JOUR]
            biais.setdefault(nom, []).append(round(moyenne(r), 2) if len(r) >= 20 else 0.0)
            for a, m in mois:
                q = [x for d, x in e.items() if (d.year, d.month) == (a, m)]
                if q:
                    mensuel.append({"mois": f"{a}-{m:02d}", "modele": nom, "echeance": k, "jours": len(q),
                                    "biais": round(moyenne(q), 2), "erreur": round(moyenne([abs(x) for x in q]), 2)})
    return biais, mensuel


def jours_prevus(H, F, biais, aujourdhui):
    """{modèle: {jour: moyenne}} : les heures observées remplacent les heures prévues."""
    sortie = {m: {} for m in F}
    for m, T in F.items():
        for k in range(-3, HORIZON + 1):
            d = aujourdhui + k * JOUR
            z = dt.datetime(d.year, d.month, d.day, tzinfo=UTC)
            c = PART_BIAIS * biais.get(m, [0.0] * 8)[max(k, 0)] if k <= ECHEANCE_BIAIS else 0.0
            v = []
            for i, o in enumerate(heures_du_jour(H, d)):
                p = T.get(z + HEURE * i)
                v.append(o if o is not None else None if p is None else p - c)
            if None not in v:
                sortie[m][d] = moyenne(v)
    return sortie


def projection(V, J, aujourdhui):
    """Projection du mois en cours par modèle, prévision retenue et fourchette à 80 %."""
    n = calendar.monthrange(aujourdhui.year, aujourdhui.month)[1]
    jours = [aujourdhui.replace(day=i + 1) for i in range(n)]
    ens = {}
    for d in sorted({d for m in J for d in J[m]}):
        q = [J[m][d] for m in recette((d - aujourdhui).days) if d in J.get(m, {})]
        if q:
            ens[d] = moyenne(q)
    trous = [d for d in jours if d < aujourdhui and d not in V and d not in ens]

    def valeur(d, S):
        if d < aujourdhui and d in V:
            return V[d]
        return S.get(d, ens.get(d, normale(d)))

    par = {m: moyenne([valeur(d, J[m]) for d in jours]) for m in J}
    centre = moyenne([valeur(d, ens) for d in jours])
    # Incertitude cumulée : erreurs des modèles, puis variabilité naturelle au-delà de 10 jours
    part = 1 - sum(x is not None for x in heures_du_jour(releves, aujourdhui)) / 24
    e, lien = [], []
    for d in jours:
        k = (d - aujourdhui).days
        if k >= 0:
            e.append(ERREUR[k] * (part if k == 0 else 1) if k <= HORIZON else max(SIGMA[d.month - 1], ERREUR[-1]))
            lien.append(LIENS[k] if k < len(LIENS) else PERSISTANCE)
    var = 0.0
    for i in range(len(e)):
        rho = 1.0
        for j in range(i, len(e)):
            var += (1 if i == j else 2) * e[i] * e[j] * rho
            rho *= lien[j]
    marge = 1.28 * math.sqrt(var) / n
    courbe, s = [], 0.0
    for i, d in enumerate(jours):
        s += valeur(d, ens)
        courbe.append(s / (i + 1))
    return {"jours": jours, "ens": ens, "par": par, "centre": centre, "bas": centre - marge, "haut": centre + marge,
            "courbe": courbe, "trous": trous, "fini": False,
            # la moyenne finale du mois n'est annoncée que si les prévisions vont jusqu'au dernier jour
            "visible": (jours[-1] - aujourdhui).days <= HORIZON}


def mois_termine(V, premier):
    """Bilan d'un mois complet, au même format que la projection ; None s'il manque un jour."""
    jours = [premier + i * JOUR for i in range(calendar.monthrange(premier.year, premier.month)[1])]
    if any(d not in V for d in jours):
        return None
    m = moyenne([V[d] for d in jours])
    return {"jours": jours, "ens": {}, "par": {}, "centre": m, "bas": m, "haut": m, "trous": [], "fini": True, "visible": True,
            "courbe": [moyenne([V[d] for d in jours[:i + 1]]) for i in range(len(jours))]}


def bilan_annee(V, R, annee, aujourdhui):
    """Écart à la normale depuis le 1er janvier ; projection seulement en fin d'année."""
    J = [d for d in sorted(V) if d.year == annee and d < aujourdhui]
    fin = dt.date(annee, 12, 31)
    courbe, s = [], 0.0
    for i, d in enumerate(J):
        s += ecart_annuel(V[d], d)
        courbe.append(s / (i + 1))
    mois = {}
    for d in J:
        mois.setdefault(d.month, []).append(V[d] - normale(d))
    # mois terminé : moyenne du mois moins la normale officielle ; mois en cours : jours observés seulement
    par_mois = {}
    for m, e in mois.items():
        fini = len(e) == calendar.monthrange(annee, m)[1]
        par_mois[m] = (moyenne([V[d] for d in J if d.month == m]) - NORMALES[m - 1] if fini else moyenne(e), fini)
    B = {"annee": annee, "jours": J, "courbe": courbe, "mois": par_mois,
         "moyenne": moyenne([V[d] for d in J]) if J else None, "complet": bool(J) and J[-1] == fin and len(J) == fin.timetuple().tm_yday, "projection": None}
    n = fin.timetuple().tm_yday
    if not B["complet"] and R and aujourdhui.year == annee and aujourdhui.month == 12:
        avant = [V[d] for d in J if d.month < 12]
        if len(avant) == n - 31:
            centre, marge = (sum(avant) + 31 * R["centre"]) / n, 31 * (R["haut"] - R["bas"]) / 2 / n
            if aujourdhui.day >= 15 or marge <= MARGE_ANNEE:
                suite, t, k = [], s, len(J)
                for d in R["jours"]:
                    if d >= aujourdhui:
                        k += 1
                        t += ecart_annuel(R["ens"].get(d, normale(d)), d)
                        suite.append((d, t / k))
                B["projection"] = {"centre": centre, "marge": marge, "suite": suite}
                if R["visible"]:
                    par_mois[12] = (R["centre"] - NORMALES[11], False)   # décembre projeté, comme l'année
                    B["decembre_projete"] = True
    return B


releves = {}


# ---------- sorties ----------
def image(V, J, R, aujourdhui, fichier="images/uccle.png"):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager as fm
    from signature import signer
    for p in ("Regular", "Bold"):
        fm.fontManager.addfont(f"polices/Inter-{p}.otf")
    plt.rcParams["font.family"] = "Inter"
    noir, gris, rouge = "#1a1a1a", "#666666", "#e34a1c"
    teintes = {"ecmwf_aifs025_single": "#1b9e77", "ecmwf_ifs": "#2a78d6", "icon_global": "#8a5cd1"}
    J1 = R["jours"][0]
    x = lambda d: (d - J1).days + 1
    fig = plt.figure(figsize=(16, 9), dpi=120, facecolor="white")
    haut, bas = fig.add_axes([.055, .47, .80, .315]), fig.add_axes([.055, .155, .80, .235])
    obs = [d for d in R["jours"] if d in V and d < aujourdhui]
    fin = R["jours"][-1]
    axe = [J1 + i * JOUR for i in range(len(R["jours"]))]
    haut.plot([x(d) for d in axe], [normale(d) for d in axe], color="#999", lw=2, ls=(0, (5, 4)), zorder=2, label="Normale")
    for m, nom in ({} if R["fini"] else MODELES).items():
        q = [d for d in sorted(J[m]) if aujourdhui <= d <= fin]
        debut = [(x(obs[-1]), V[obs[-1]])] if obs else []
        P = debut + [(x(d), J[m][d]) for d in q]
        haut.plot(*zip(*P), color=teintes[m], lw=1.8, zorder=3, marker="o" if len(P) < 3 else None, label=nom)
    q = [d for d in sorted(R["ens"]) if aujourdhui <= d <= fin]
    if q:
        haut.plot(*zip(*(([(x(obs[-1]), V[obs[-1]])] if obs else []) + [(x(d), R["ens"][d]) for d in q])), color=rouge, lw=4,
                  zorder=4, marker="o" if len(q) < 2 else None, label="Projection retenue")
    if obs:
        haut.plot([x(d) for d in obs], [V[d] for d in obs], color=noir, lw=3.2, marker="o", ms=6, zorder=4, label="Observé (IRM)")
    haut.set_title("Température moyenne de chaque jour", loc="left", fontsize=17, fontweight="bold", color=noir, pad=30)
    h, l = haut.get_legend_handles_labels()
    ordre = [l.index(t) for t in ("Observé (IRM)", "Projection retenue", *MODELES.values(), "Normale") if t in l]
    haut.legend([h[i] for i in ordre], [l[i] for i in ordre], loc="lower left", bbox_to_anchor=(-.012, .985), ncol=6,
                frameon=False, fontsize=13.5, handlelength=1.3, columnspacing=1.3)
    i0 = len(obs)
    C = R["courbe"]
    X = list(range(1, len(C) + 1))
    if i0:
        bas.plot(X[:i0], C[:i0], color=noir, lw=3.2, zorder=4)
    norm = NORMALES[J1.month - 1]
    bas.axhline(norm, color="#999", lw=2, ls=(0, (5, 4)), zorder=2)
    bas.set_title("Moyenne du mois, jour après jour", loc="left", fontsize=17, fontweight="bold", color=noir, pad=10)
    if R["visible"] and not R["fini"]:
        p0 = max(i0 - 1, 0)
        marge = (R["haut"] - R["bas"]) / 2
        pas = max(len(X) - 1 - p0, 1)
        M = [marge * math.sqrt((i - p0) / pas) for i in range(p0, len(X))]
        bas.fill_between(X[p0:], [c - q for c, q in zip(C[p0:], M)], [c + q for c, q in zip(C[p0:], M)], color=rouge, alpha=.16, lw=0)
        bas.plot(X[p0:], C[p0:], color=rouge, lw=3.2, zorder=3)
        xf, yf, teinte, detail = X[-1], C[-1], rouge, f"entre {nb(R['bas'])} et {nb(R['haut'])}"
    elif i0:
        xf, yf, teinte, detail = X[i0 - 1], C[i0 - 1], noir, "moyenne du mois" if R["fini"] else "à ce jour"
    else:
        xf, yf = None, norm + 1
    vus = C if R["visible"] else C[:i0]
    bornes = [norm, *vus]
    if max(bornes) - min(bornes) < 2:   # échelle minimale, pour ne pas exagérer de petits écarts
        milieu = (max(bornes) + min(bornes)) / 2
        bas.set_ylim(milieu - 1.2, milieu + 1.2)
    if xf:
        bas.plot(xf, yf, "o", ms=11, color=teinte, mec="white", mew=2, zorder=5, clip_on=False)
        bas.annotate(f"{nb(yf)} °C", (X[-1], yf), xytext=(18, 4), textcoords="offset points", va="center",
                     fontsize=27, fontweight="bold", color=teinte, annotation_clip=False)
        bas.annotate(detail, (X[-1], yf), xytext=(18, -22), textcoords="offset points",
                     va="center", fontsize=14, color=gris, annotation_clip=False)
    y0, y1 = bas.get_ylim()
    ecart = (norm - yf) / (y1 - y0) * .235 * 9 * 72   # en points, pour éviter que les étiquettes se touchent
    decale = -44 - ecart if -44 < ecart <= -8 else 0 if not -8 < ecart < 30 else 32 - ecart
    bas.annotate(f"normale {nb(norm)}", (X[-1], norm), xytext=(18, decale), textcoords="offset points", va="center",
                 fontsize=14, color=gris, annotation_clip=False)
    for a in (haut, bas):
        a.set_xlim(.5, len(X) + .5)
        a.set_xticks([1, 5, 10, 15, 20, 25, len(X)])
        a.grid(axis="y", color="#e6e6e6")
        a.set_axisbelow(True)
        a.tick_params(length=0, labelsize=14, colors="#555", pad=7)
        a.locator_params(axis="y", nbins=5, integer=True)
        a.yaxis.set_major_formatter(lambda v, _: f"{nb(v, 0 if abs(v - round(v)) < 1e-6 else 1)}°")
        if i0 and not R["fini"]:
            a.axvline(i0 + .5, color="#bbb", lw=1.2, zorder=1)
        for s in a.spines.values():
            s.set_visible(False)
    haut.set_xticklabels([])
    fig.text(.03, .935, f"Température moyenne à Uccle : {MOIS[J1.month - 1]} {J1.year}", fontsize=26, fontweight="bold", color=noir)
    if R["fini"]:
        sous = "Bilan du mois complet, comparé à la normale 1991-2020"
    elif obs:
        sous = f"Observations jusqu'au {date_fr(obs[-1], True)}, puis " + ("projection jusqu'à la fin du mois" if R["visible"] else "projection à 10 jours")
    else:
        sous = f"Début du mois : projection à 10 jours, au {date_fr(aujourdhui, True)}"
    fig.text(.03, .892, sous, fontsize=16.5, color=gris)
    fig.text(.97, .06, "Source : IRM" if R["fini"] else "Source : IRM ; prévisions CEPMMT, DWD et Google, via Open-Meteo", ha="right", fontsize=15, fontweight="bold", color=noir)
    signer(fig, .97, .025, "Réalisation : @MeteoPedagogie", ha="right", fontsize=15, fontweight="bold", color=noir)
    fig.savefig(fichier)
    plt.close(fig)


def moyenne_a_ce_jour(V, aujourdhui):
    """(jours observés du mois, leur moyenne, la normale de ces mêmes jours)."""
    d = [q for q in sorted(V) if (q.year, q.month) == (aujourdhui.year, aujourdhui.month) and q < aujourdhui]
    return (d, moyenne([V[q] for q in d]), moyenne([normale(q) for q in d])) if d else ([], None, None)


def image_jours(V, R, aujourdhui):
    """Jour après jour : observé, normale, et les 10 jours qui suivent la dernière valeur observée."""
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager as fm
    from matplotlib import patheffects as contour
    from signature import signer
    for p in ("Regular", "Bold"):
        fm.fontManager.addfont(f"polices/Inter-{p}.otf")
    plt.rcParams["font.family"] = "Inter"
    noir, gris, rouge, bleu, bleu_clair = "#1a1a1a", "#666666", "#e34a1c", "#1f63c4", "#8db4ea"
    dernier = max(d for d in V if d < aujourdhui)
    # toujours depuis le 1er du mois en cours : le mois précédent s'efface dès qu'il est terminé
    debut, fin = aujourdhui.replace(day=1), dernier + 10 * JOUR
    axe = [debut + i * JOUR for i in range((fin - debut).days + 1)]
    x = lambda d: (d - debut).days
    obs, suite = [d for d in axe if d in V and d <= dernier], [d for d in axe if d > dernier and d in R["ens"]]
    fig = plt.figure(figsize=(16, 9), dpi=120, facecolor="white")
    a = fig.add_axes([.055, .17, .80, .555])
    a.plot([x(d) for d in axe], [normale(d) for d in axe], color="#8a8a8a", lw=2.2, ls=(0, (5, 4)), zorder=2, label="Normale 1991-2020")
    lien = obs[-1:]   # la projection part de la dernière valeur du mois, s'il y en a une
    Y = [V[d] for d in lien] + [R["ens"][d] for d in suite]
    XS = [x(d) for d in lien + suite]
    M = [0] * len(lien) + [1.28 * ERREUR[min(max((d - aujourdhui).days, 0), HORIZON)] for d in suite]
    a.fill_between(XS, [y - m for y, m in zip(Y, M)], [y + m for y, m in zip(Y, M)], color=rouge, alpha=.10, lw=0, zorder=1, label="Marge d'erreur")
    a.plot(XS, Y, color=rouge, lw=2.4, marker="o", ms=6, zorder=5, label="Jour projeté")
    if obs:
        a.plot([x(d) for d in obs], [V[d] for d in obs], color=noir, lw=2.4, marker="o", ms=6, zorder=6, label="Jour observé")
    # moyenne du mois, jour après jour ; elle s'arrête au dernier jour du mois
    C = {d: c for d, c in zip(R["jours"], R["courbe"]) if d <= fin}
    dc = sorted(C)
    vers = [d for d in dc if not obs or d >= obs[-1]]
    a.plot([x(d) for d in vers], [C[d] for d in vers], color=bleu_clair, lw=6, zorder=3, solid_capstyle="round", label="Moyenne du mois, projetée")
    if obs:
        a.plot([x(d) for d in obs], [C[d] for d in obs], color=bleu, lw=6, zorder=4, solid_capstyle="round", label="Moyenne du mois, observée",
               marker="o" if len(obs) == 1 else None, ms=9)
    for i, (d, y) in enumerate(zip(suite, Y[len(lien):]), len(lien)):
        avant, apres = (Y[i - 1] - y) if i else 0, (Y[i + 1] - y) if i + 1 < len(Y) else 0
        if d in C and abs(y - C[d]) > .15:   # le chiffre se place à l'opposé de la courbe bleue
            dessous = y < C[d]
        else:
            dessous = min(avant, apres) > .4 or avant + apres > 3 and min(avant, apres) > -.2
        sens = 1 if avant > 1.5 and apres < 1 else -1 if apres > 1.5 and avant < 1 else 0   # pente forte : on s'écarte de la ligne
        decale = sens * (-16 if dessous else 16)
        a.annotate(nb(y), (x(d), y), xytext=(decale, -13 if dessous else 12), textcoords="offset points", ha="center",
                   va="top" if dessous else "bottom", fontsize=14, fontweight="bold", color=rouge, zorder=8,
                   path_effects=[contour.withStroke(linewidth=4, foreground="white")])
    h, l = a.get_legend_handles_labels()
    ordre = [l.index(t) for t in ("Jour observé", "Jour projeté", "Marge d'erreur", "Moyenne du mois, observée", "Moyenne du mois, projetée") if t in l]
    a.legend([h[i] for i in ordre], [l[i] for i in ordre], loc="lower left", bbox_to_anchor=(-.012, 1.0), ncol=5, frameon=False,
             fontsize=14, handlelength=1.5, columnspacing=1.5)
    if obs:
        a.axvline(x(dernier) + .5, color="#bbb", lw=1.2, zorder=1)
    ticks = [d for d in axe if d.day == 1 or (d.day % 5 == 0 and d.day < 30)]
    if debut not in ticks and all((t - debut).days > 1 for t in ticks):
        ticks.insert(0, debut)
    if fin not in ticks and all((fin - t).days > 1 for t in ticks):
        ticks.append(fin)
    abreges = "janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.".split()
    a.set_xticks([x(d) for d in ticks])
    a.set_xticklabels([f"{'1er' if d.day == 1 else d.day} {abreges[d.month - 1]}" for d in ticks])
    a.set_xlim(-.6, len(axe) - .4)
    a.margins(y=.12)
    a.grid(axis="y", color="#e6e6e6")
    a.set_axisbelow(True)
    a.tick_params(length=0, labelsize=15, colors="#555", pad=8)
    a.locator_params(axis="y", nbins=6, integer=True)
    a.yaxis.set_major_formatter(lambda v, _: f"{nb(v, 0 if abs(v - round(v)) < 1e-6 else 1)}°")
    for z in a.spines.values():
        z.set_visible(False)
    bout, y0, y1 = dc[-1], *a.get_ylim()
    pt = .555 * 9 * 72 / (y1 - y0)   # points par degré
    texte = f"{nb(C[bout])} °C"
    dn = 0
    if bout < fin:   # le mois se termine avant la fin du graphique : un point au bout de la courbe, et la valeur dans le titre
        a.plot(x(bout), C[bout], "o", ms=11, color=bleu, mec="white", mew=2, zorder=7)
    else:
        ecart = (normale(fin) - C[bout]) * pt
        dn = 0 if ecart > 30 or ecart < -46 else 30 - ecart if ecart > -4 else -46 - ecart   # la normale ne touche pas la moyenne
        a.annotate(texte, (x(fin), C[bout]), xytext=(20, 0), textcoords="offset points", va="center", fontsize=25, fontweight="bold",
                   color=bleu, annotation_clip=False)
        a.annotate(f"moyenne au {'1er' if fin.day == 1 else fin.day} {abreges[fin.month - 1]}", (x(fin), C[bout]), xytext=(21, -23),
                   textcoords="offset points", va="center", fontsize=14, color=bleu, annotation_clip=False)
    a.annotate(f"normale : {nb(normale(fin))} °C", (x(fin), normale(fin)), xytext=(21, dn), textcoords="offset points", va="center", fontsize=14,
               color=gris, annotation_clip=False)
    fig.text(.03, .935, "Température moyenne à Uccle, jour après jour", fontsize=26, fontweight="bold", color=noir)
    fig.text(.03, .892, f"Observations jusqu'au {date_fr(dernier, True)}, puis projection pour les 10 jours suivants" if obs
             else f"Début du mois : projection du {date_fr(debut)} au {date_fr(fin, True)}", fontsize=16.5, color=gris)
    jours, m, n = moyenne_a_ce_jour(V, aujourdhui)
    if jours:
        periode = f"Le 1er {MOIS[aujourdhui.month - 1]}" if len(jours) == 1 else f"Du 1er au {jours[-1].day} {MOIS[aujourdhui.month - 1]}"
        fig.text(.03, .832, f"{periode} : {nb(m)} °C en moyenne (normale : {nb(n)} °C)" +
                 (f". Mois entier, projection : {nb(C[bout])} °C" if bout < fin else ""), fontsize=19, fontweight="bold", color=bleu)
    fig.text(.97, .06, "Source : IRM ; prévisions CEPMMT, DWD et Google, via Open-Meteo", ha="right", fontsize=15, fontweight="bold", color=noir)
    signer(fig, .97, .025, "Réalisation : @MeteoPedagogie", ha="right", fontsize=15, fontweight="bold", color=noir)
    fig.savefig("images/uccle_jours.png")
    plt.close(fig)


def annees_reperes(V, annee, aujourdhui):
    """Bilans des années repères ; leurs valeurs sont téléchargées une fois, puis gardées dans donnees/reperes.csv."""
    R = {dt.date.fromisoformat(l["date"]): float(l["temperature"]) for l in lire_csv("donnees/reperes.csv")}
    sortie, neuf = [], False
    for a in REPERES.get(annee, REPERE_SUIVANT):
        B = bilan_annee({**R, **V}, None, a, aujourdhui)
        if not B["complet"]:
            try:
                R.update(moyennes_quotidiennes(dt.date(a, 1, 1), dt.date(a, 12, 31)))
                neuf, B = True, bilan_annee({**R, **V}, None, a, aujourdhui)
            except (requests.RequestException, ValueError, KeyError) as e:
                print(f"Année {a} indisponible :", e)
        if B["complet"]:
            sortie.append(B)
        else:
            print(f"Année {a} incomplète : non tracée")
    if neuf:
        ecrire_csv("donnees/reperes.csv", ["date", "temperature"], [{"date": d.isoformat(), "temperature": x} for d, x in sorted(R.items())])
    return sortie


def image_annee(B, reperes):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager as fm
    from signature import signer
    for p in ("Regular", "Bold"):
        fm.fontManager.addfont(f"polices/Inter-{p}.otf")
    plt.rcParams["font.family"] = "Inter"
    noir, gris, rouge, bleu = "#1a1a1a", "#666666", "#e34a1c", "#2a78d6"
    an, C, P = B["annee"], B["courbe"], B["projection"]
    n = 366 if calendar.isleap(an) else 365
    q = lambda d: d.timetuple().tm_yday
    debuts = [q(dt.date(an, m, 1)) for m in range(1, 13)] + [n + 1]
    milieux = [(a + b) / 2 for a, b in zip(debuts, debuts[1:])]
    fig = plt.figure(figsize=(16, 9), dpi=120, facecolor="white")
    haut, bas = fig.add_axes([.055, .56, .79, .245]), fig.add_axes([.055, .125, .79, .345])
    # barres mensuelles
    E = {m: e for m, (e, _) in B["mois"].items()}
    annuelle = P["suite"][-1][1] if P else C[-1] if B["complet"] else None   # colonne « année » : en fin d'année seulement
    if annuelle is not None:
        E[13] = annuelle
    haut.axhline(0, color="#999", lw=1.5, zorder=3)
    bornes = (min([0, *E.values()]), max([0, *E.values()]))
    et = max(bornes[1] - bornes[0], 3)
    haut.set_ylim(min(bornes[0], -.25 * et if bornes[0] < 0 else -.05 * et) - .16 * et, max(bornes[1], .5 * et) + .16 * et)
    for m, (e, fini) in B["mois"].items():
        haut.bar(milieux[m - 1], e, width=21, color=rouge if e > 0 else bleu, alpha=1 if fini else .45, zorder=2)
        haut.annotate(nb(e, 1, True), (milieux[m - 1], e), xytext=(0, 5 if e >= 0 else -5), textcoords="offset points", ha="center",
                      va="bottom" if e >= 0 else "top", fontsize=16, fontweight="bold", color=noir)
        if not fini:   # de l'autre côté de la ligne, où il n'y a pas de barre
            haut.annotate("projection" if B.get("decembre_projete") else "à ce jour", (milieux[m - 1], 0), xytext=(0, -6 if e >= 0 else 6), textcoords="offset points",
                          ha="center", va="top" if e >= 0 else "bottom", fontsize=13, color=gris)
    if annuelle is not None:
        xa = n + 38
        haut.bar(xa, annuelle, width=32, color=rouge if annuelle > 0 else bleu, alpha=.45 if P else 1, zorder=2, clip_on=False)
        haut.plot([xa - 22, xa + 22], [0, 0], color="#999", lw=1.5, zorder=3, clip_on=False)
        haut.annotate(nb(annuelle, 1, True), (xa, annuelle), xytext=(0, 5 if annuelle >= 0 else -5), textcoords="offset points", ha="center",
                      va="bottom" if annuelle >= 0 else "top", fontsize=22, fontweight="bold", color=noir, annotation_clip=False)
        bas_axe = haut.get_xaxis_transform()
        haut.annotate(f"année {an}", (xa, 0), xycoords=bas_axe, xytext=(0, -7), textcoords="offset points", ha="center", va="top",
                      fontsize=15, fontweight="bold", color=noir, annotation_clip=False)
        if P:
            haut.annotate("projection", (xa, 0), xytext=(0, -6 if annuelle >= 0 else 6), textcoords="offset points", ha="center",
                          va="top" if annuelle >= 0 else "bottom", fontsize=13, color=gris, annotation_clip=False)
    haut.set_yticks([])
    haut.set_xticks(milieux)
    haut.set_xticklabels("janv. févr. mars avr. mai juin juil. août sept. oct. nov. déc.".split())
    haut.set_title("Écart de chaque mois à la normale (°C)", loc="left", fontsize=17, fontweight="bold", color=noir, pad=8)
    # écart depuis le 1er janvier
    bas.axhline(0, color="#999", lw=2, ls=(0, (5, 4)), zorder=1)
    valeurs, etiquettes = [0.0], [(0.0, f"normale : {nb(NORMALE_ANNEE)} °C", 14, gris, "normal")]
    teintes = ["#b5b5b5"] if len(reperes) == 1 else ["#d9a441", "#7fa3c7"]
    for rep, c in zip(reperes, teintes):
        pts = [(q(dt.date(an, d.month, d.day)), v) for d, v in zip(rep["jours"], rep["courbe"]) if (d.month, d.day) != (2, 29)]
        bas.plot(*zip(*pts), color=c, lw=2.4, zorder=2)
        etiquettes.append((rep["courbe"][-1], f"{rep['annee']} : {nb(rep['courbe'][-1], 1, True)} °C", 15, c if len(reperes) > 1 else "#8a8a8a", "bold"))
        valeurs += rep["courbe"][10:]   # leurs tout premiers jours peuvent sortir du cadre
    if C:
        X = [q(d) for d in B["jours"]]
        bas.plot(X, C, color=noir, lw=3.2, zorder=4)
        bas.plot(X[0], C[0], "o", ms=7, color=noir, zorder=4, clip_on=False)   # 1er janvier
        valeurs += C
        x, y = X[-1], C[-1]
        if P:
            bas.plot([x] + [q(d) for d, _ in P["suite"]], [y] + [v for _, v in P["suite"]], color=rouge, lw=3.4, zorder=5)
            x, y = q(P["suite"][-1][0]), P["suite"][-1][1]
            etiquettes.append((y, f"{nb(y, 1, True)} °C", 30, rouge, "bold"))
            sous_titre = f"projection : {nb(P['centre'])} °C"
        else:
            etiquettes.append((y, f"{nb(y, 1, True)} °C", 30, noir, "bold"))
            sous_titre = f"moyenne : {nb(B['moyenne'])} °C" if B["complet"] else "à ce jour"
        bas.plot(x, y, "o", ms=11, color=rouge if P else noir, mec="white", mew=2, zorder=6, clip_on=False)
    b0, b1 = min(-.4, min(valeurs)), max(2.0, max(valeurs))
    bas.set_ylim(b0 - .08 * (b1 - b0), b1 + .12 * (b1 - b0))
    bas.locator_params(axis="y", nbins=5, integer=True)
    bas.yaxis.set_major_formatter(lambda v, _: "0" if abs(v) < 1e-9 else f"{v:+.0f}°".replace("-", "−"))
    bas.grid(axis="y", color="#ebebeb")
    bas.set_axisbelow(True)
    bas.set_xticks([])
    bas.set_title("Écart à la normale depuis le 1er janvier", loc="left", fontsize=17, fontweight="bold", color=noir, pad=8)
    # étiquettes de droite, écartées pour ne pas se toucher
    y0, y1 = bas.get_ylim()
    pt = .345 * 9 * 72 / (y1 - y0)
    etiquettes.sort()
    pos = [e[0] * pt for e in etiquettes]
    # le grand chiffre porte une seconde ligne en dessous : il lui faut plus de place vers le bas
    ecart = [(a[2] + b[2]) / 2 * 1.25 + (20 if b[2] == 30 else 0) for a, b in zip(etiquettes, etiquettes[1:])]
    for _ in range(60):
        for i, g in enumerate(ecart):
            d = g - (pos[i + 1] - pos[i])
            if d > 0:
                pos[i] -= d / 2
                pos[i + 1] += d / 2
    for (y, t, taille, c, gras), p in zip(etiquettes, pos):
        bas.annotate(t, (n + 3, y), xytext=(10, p - y * pt), textcoords="offset points", va="center", fontsize=taille,
                     fontweight=gras, color=c, annotation_clip=False)
        if taille == 30:
            bas.annotate(sous_titre, (n + 3, y), xytext=(11, p - y * pt - 27), textcoords="offset points", va="center", fontsize=15,
                         fontweight="bold", color=c, annotation_clip=False)
    for a in (haut, bas):
        a.set_xlim(0, n + 3)
        a.tick_params(length=0, labelsize=14, colors="#555", pad=7)
        for z in a.spines.values():
            z.set_visible(False)
    fig.text(.03, .935, f"Température moyenne à Uccle : année {an}", fontsize=26, fontweight="bold", color=noir)
    if B["complet"]:
        sous = "Bilan de l'année complète, comparée à la normale 1991-2020"
    elif C:
        sous = f"Observations jusqu'au {date_fr(B['jours'][-1], True)}" + (", puis projection pour l'année entière" if P else "")
    else:
        sous = "Le graphique se construira jour après jour"
    fig.text(.03, .892, sous, fontsize=16.5, color=gris)
    source = "Source : IRM ; prévisions CEPMMT, DWD et Google, via Open-Meteo" if P else "Source : IRM"
    fig.text(.97, .06, source, ha="right", fontsize=15, fontweight="bold", color=noir)
    signer(fig, .97, .025, "Réalisation : @MeteoPedagogie", ha="right", fontsize=15, fontweight="bold", color=noir)
    fig.savefig(f"images/uccle_annee_{an}.png")
    plt.close(fig)


def readme_annee(B, aujourdhui):
    an, L = B["annee"], [f"## Année {B['annee']}", ""]
    if B["jours"]:
        e = B["courbe"][-1]
        L += ["| | |", "|---|---|",
              f"| Écart à la normale depuis le 1er janvier (au {date_fr(B['jours'][-1])}) | **{nb(e, 2, True)} °C** |",
              f"| Température moyenne depuis le 1er janvier | {nb(B['moyenne'], 2)} °C |"]
        if B["projection"]:
            p = B["projection"]
            L.append(f"| **Anomalie annuelle finale (projection)** | **{nb(p['suite'][-1][1], 2, True)} °C** |")
            L.append(f"| **Température moyenne de l'année {an} (projection)** | **{nb(p['centre'], 2)} °C** (± {nb(p['marge'], 2)}) |")
        L.append("")
    L += [f"![Année {an} à Uccle](images/uccle_annee_{an}.png)", ""]
    if not B["projection"] and not B["complet"]:
        L += ["*Observations seulement. La projection pour l'année entière apparaîtra en décembre, au plus tard le 15.*", ""]
    if aujourdhui.month == 1 and os.path.exists(f"images/uccle_annee_{an - 1}.png"):
        L += [f"### Bilan de l'année {an - 1}", "", f"![Année {an - 1} à Uccle](images/uccle_annee_{an - 1}.png)", ""]
    return L


def readme(V, J, R, H, scores, alertes, aujourdhui, B):
    dernier = max(H)
    local = dernier.astimezone(BXL)
    v = [q for q in heures_du_jour(H, aujourdhui) if q is not None]
    obs = [d for d in R["jours"] if d in V and d < aujourdhui]
    mois = f"{MOIS[aujourdhui.month - 1]} {aujourdhui.year}"
    norm = NORMALES[aujourdhui.month - 1]
    L = [f"# Température moyenne à Uccle : {mois}", "",
         f"Dernier relevé pris en compte : **{date_fr(local.date(), True)} à {local.hour} h**, heure belge "
         f"({nb(H[dernier])} °C en moyenne sur l'heure écoulée).", "",
         "| | Température moyenne |", "|---|---|"]
    if obs:
        L.append(f"| Mois jusqu'au {date_fr(obs[-1])} (observé) | {nb(moyenne([V[d] for d in obs]), 2)} °C |")
    if v:
        L.append(f"| Journée du {date_fr(aujourdhui)}, provisoire ({len(v)} h sur 24) | {nb(moyenne(v))} °C |")
    if R["visible"]:
        L += [f"| **Projection pour {mois}** | **{nb(R['centre'])} °C** |",
              f"| Fourchette (8 chances sur 10, indicative) | {nb(R['bas'])} à {nb(R['haut'])} °C |"]
    if obs:
        L.append(f"| Normale des mêmes jours (1er au {date_fr(obs[-1])}) | {nb(moyenne_a_ce_jour(V, aujourdhui)[2])} °C |")
    L += [f"| Normale du mois entier (1991-2020) | {nb(norm)} °C |", ""]
    if not R["visible"]:
        L += [f"*La moyenne finale du mois sera projetée à partir du {date_fr(R['jours'][-1] - HORIZON * JOUR)}, quand les prévisions à {HORIZON} jours couvriront toute la fin du mois.*", ""]
    if alertes:
        L += ["> **À vérifier :** " + " ; ".join(alertes), ""]
    L += ["## Jour après jour, avec les 10 jours suivants", "", "![Température moyenne à Uccle, jour après jour](images/uccle_jours.png)", "",
          f"## Le mois : {mois}", "", "![Température moyenne à Uccle](images/uccle.png)", "", "*Images refaites une fois par jour ; chiffres actualisés chaque heure.*", "",
          ]
    veille = aujourdhui.replace(day=1) - JOUR
    if not R["visible"] and os.path.exists(f"images/uccle_{veille:%Y-%m}.png"):
        L += [f"### Bilan de {MOIS[veille.month - 1]} {veille.year}", "", f"![Bilan du mois](images/uccle_{veille:%Y-%m}.png)", ""]
    L += readme_annee(B, aujourdhui)
    if R["visible"]:
        L += ["## Projection du mois par modèle", "", "| Modèle | Fin de mois |", "|---|---|"]
        L += [f"| {nom} | {nb(R['par'][m], 2)} °C |" for m, nom in TOUS.items() if m in R["par"]]
        L += [f"| **Projection retenue** | **{nb(R['centre'], 2)} °C** |", ""]
    L += ["## Prévision des moyennes quotidiennes", "", "| Jour | " + " | ".join(TOUS.values()) + " | Retenu |", "|---|" + "---|" * (len(TOUS) + 1)]
    for k in range(HORIZON + 1):
        d = aujourdhui + k * JOUR
        L.append(f"| {date_fr(d)} | " + " | ".join(nb(J.get(m, {}).get(d)) for m in TOUS) + f" | **{nb(R['ens'].get(d))}** |")
    L += ["", "La journée en cours mélange les heures déjà observées et les heures prévues. Valeur retenue : jusqu'à 5 jours, moyenne des modèles AIFS, IFS, ICON Global et WeatherNext 2 ; "
          "à 6 et 7 jours, les ensembles européens s'y ajoutent ; de 8 à 10 jours, la même moyenne sans ICON Global. L'IA allemande AICON, à l'essai, s'ajoute aux échéances où elle est utile (voir plus bas).", ""]
    mm = sorted({r["mois"] for r in scores})
    if mm:
        a, m = map(int, mm[-1].split("-"))
        S = {(r["modele"], int(r["echeance"])): r for r in scores if r["mois"] == mm[-1]}
        noms = {**TOUS, "moyenne": "Projection retenue"}
        n = max(int(r["jours"]) for r in S.values())

        def ligne(k):
            t = max(int(S[q]["jours"]) for q in S if q[1] == k)
            return f"{k} jour{'s' * (k > 1)} avant" + (f" (sur {t} jour{'s' * (t > 1)})" if k > 7 else "")

        L += [f"## Quel modèle est le meilleur ? {MOIS[m - 1].capitalize()} {a}", "",
              f"Erreur moyenne sur la température moyenne quotidienne, prévisions brutes, {n} jour{'s' * (n > 1)}. En gras, le meilleur.", "",
              "| Prévision faite | " + " | ".join(noms.values()) + " |", "|---|" + "---|" * len(noms)]
        for k in range(1, HORIZON + 1):
            E = {q: float(S[q, k]["erreur"]) for q in noms if (q, k) in S}
            if E:
                L.append(f"| {ligne(k)} | " + " | ".join(
                    "–" if q not in E else f"**{nb(E[q], 2)} °C**" if E[q] == min(E.values()) else f"{nb(E[q], 2)} °C" for q in noms) + " |")
        L.append("")
        L += section_apprentissage(nb)
        L += ["## Déterministes ou ensembles ?", "",
              "Les mêmes modèles européens (IFS et AIFS) sous deux formes : une prévision unique, ou la moyenne de 51 scénarios.", "",
              "| | " + " | ".join(t for t, _ in FAMILLES.values()) + " |", "|---|---|---|",]
        if R["visible"]:
            L.append(f"| **Projection pour {mois}** | " + " | ".join(
                "–" if not all(m in R["par"] for m in q) else f"{nb(moyenne([R['par'][m] for m in q]), 2)} °C" for _, q in FAMILLES.values()) + " |")
        for k in range(1, HORIZON + 1):
            E = {f: float(S[f, k]["erreur"]) for f in FAMILLES if (f, k) in S}
            if len(E) == 2:
                L.append(f"| Erreur {ligne(k)} | " + " | ".join(
                    f"**{nb(e, 2)} °C**" if e == min(E.values()) else f"{nb(e, 2)} °C" for e in E.values()) + " |")
        L += ["", "De 8 à 10 jours, la comparaison repose sur les prévisions archivées ici depuis le 27 décembre 2026 : premiers résultats à partir du 5 janvier 2027.", ""]
    bouts = [r for r in lire_csv("donnees/mensuel.csv")][-6:]
    if bouts:
        L += ["## Mois terminés", "", "| Mois | Moyenne | Normale | Écart |", "|---|---|---|---|"]
        for r in reversed(bouts):
            a, m = map(int, r["mois"].split("-"))
            L.append(f"| {MOIS[m - 1]} {a} | {nb(float(r['moyenne']), 2)} °C | {nb(float(r['normale']))} °C | {nb(float(r['moyenne']) - float(r['normale']), 1, True)} °C |")
        L.append("")
    L += ["## Méthode", "",
          "- **Moyenne du jour :** les 24 moyennes horaires de l'IRM, de 0 h à 24 h en temps universel (1 h à 1 h en heure belge d'hiver, 2 h à 2 h en été). "
          "Ce calcul est comparé chaque jour à la valeur publiée ; au-delà de 0,1 °C d'écart, la valeur de l'IRM est retenue et l'écart signalé.",
          "- **Prévisions :** moyenne des 24 températures horaires de chaque modèle, jusqu'à 10 jours (7 pour ICON Global et AICON). "
          "Les ensembles européens sont la moyenne de 51 scénarios, WeatherNext 2 de 64. La moitié du biais des 30 derniers jours est corrigée, jusqu'à 5 jours d'échéance.",
          "- **Fourchette :** erreurs passées des prévisions, mesurées d'avril à décembre 2026, puis variabilité naturelle d'Uccle au-delà de 10 jours. Elle est indicative.", "",
          "## Fichiers", "",
          "- `donnees/journalier.csv` : moyennes quotidiennes, calculées et publiées", "- `donnees/horaires_AAAA.csv` : relevés horaires",
          "- `donnees/previsions.csv` : prévisions archivées chaque jour", "- `donnees/projections.csv` : projection du mois, jour après jour",
          "- `donnees/scores.csv` : erreurs des modèles, mois par mois", "- `donnees/apprentissage.csv` : erreurs avec et sans AICON, jour par jour", "- `donnees/mensuel.csv` : mois terminés", "- `donnees/reperes.csv` : années les plus chaudes, pour comparaison", "- `images/uccle_annee_AAAA.png` : graphique de chaque année", "",
          "Sources : [IRM](https://opendata.meteo.be) (CC BY 4.0) ; CEPMMT, DWD et Google (WeatherNext 2) via [Open-Meteo](https://open-meteo.com) (CC BY 4.0). Police : Inter (licence OFL).", "",
          "Réalisation : @MeteoPedagogie <img src='logo/logo-meteo-pedagogie.png' alt='Logo Météo Pédagogie' height='28' align='absmiddle'>"]
    with open("README.md", "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")


def principal(tout=False, maintenant=None):
    global releves
    maintenant = maintenant or dt.datetime.now(UTC)
    aujourdhui = maintenant.date()
    etat = json.load(open("donnees/etat.json", encoding="utf-8")) if os.path.exists("donnees/etat.json") else {}
    alertes = []

    # 1. Relevés horaires, un fichier par an
    H = {}
    for a in (aujourdhui.year - 1, aujourdhui.year):
        for r in lire_csv(f"donnees/horaires_{a}.csv"):
            H[dt.datetime.fromisoformat(r["heure_utc"].replace("Z", "+00:00"))] = float(r["temperature"])
    debut = max(H) - 4 * JOUR if H else dt.datetime.combine((aujourdhui.replace(day=1) - JOUR).replace(day=1), dt.time(1), UTC)
    H.update(releves_horaires(debut))
    H = {t: x for t, x in sorted(H.items()) if t <= maintenant}
    releves = H
    for a in {t.year for t in H if t >= debut}:
        ecrire_csv(f"donnees/horaires_{a}.csv", ["heure_utc", "temperature"],
                   [{"heure_utc": f"{t:%Y-%m-%dT%H:%MZ}", "temperature": x} for t, x in H.items() if t.year == a])
    retard = (maintenant - max(H)) / HEURE
    if retard > 6:
        alertes.append(f"aucun relevé de l'IRM depuis {retard:.0f} heures")

    # 2. Moyennes quotidiennes, contrôlées par la liste de l'IRM
    try:
        publie = liste_publiee()
    except (requests.RequestException, ValueError) as e:
        print("Liste quotidienne indisponible :", e)
        publie = {}
    quotidien = tout or (etat.get("jour") != aujourdhui.isoformat() and maintenant.hour >= 9)
    anciens = lire_csv("donnees/journalier.csv")
    if quotidien:
        connus = {r["date"] for r in anciens} | {d.isoformat() for d in publie}
        premier = dt.date(aujourdhui.year, 1, 1)
        if any((premier + i * JOUR).isoformat() not in connus for i in range((aujourdhui - premier).days - 1)):
            try:
                anciens += [{"date": d.isoformat(), "calcul": x, "irm": "", "ecart": "", "retenu": x}
                            for d, x in moyennes_quotidiennes(premier).items() if d.isoformat() not in connus and d < aujourdhui]
            except (requests.RequestException, ValueError, KeyError) as e:
                print("Début d'année indisponible :", e)
    T = journalier(H, publie, anciens, aujourdhui)
    ecrire_csv("donnees/journalier.csv", ["date", "calcul", "irm", "ecart", "retenu"], T.values())
    V = {d: float(r["retenu"]) for d, r in T.items()}
    for d, r in T.items():
        if d >= aujourdhui - 7 * JOUR and r["ecart"] != "" and abs(float(r["ecart"])) > TOLERANCE:
            alertes.append(f"{nb(abs(float(r['ecart'])), 2)} °C d'écart avec l'IRM le {date_fr(d)}")

    juger(lire_csv("donnees/apprentissage.csv"))

    # 3. Une fois par jour : scores des modèles, mois terminés
    if quotidien:
        try:
            A = anciennes_previsions()
            apprendre(A, V, PART_BIAIS, ECHEANCE_BIAIS, False)
            juger(lire_csv("donnees/apprentissage.csv"))
            etat["biais"], neufs = calcul_scores(A, V)
            faits = {r["mois"] for r in neufs}
            ecrire_csv("donnees/scores.csv", ["mois", "modele", "echeance", "jours", "biais", "erreur"],
                       sorted([r for r in lire_csv("donnees/scores.csv") if r["mois"] not in faits] + neufs,
                              key=lambda r: (r["mois"], r["modele"], int(r["echeance"]))))
        except (requests.RequestException, KeyError, ValueError) as e:
            print("Scores des modèles non actualisés aujourd'hui :", type(e).__name__)
        finis = {}
        for d in V:
            finis.setdefault((d.year, d.month), []).append(V[d])
        ecrire_csv("donnees/mensuel.csv", ["mois", "moyenne", "normale"],
                   [{"mois": f"{a}-{m:02d}", "moyenne": round(moyenne(v), 2), "normale": NORMALES[m - 1]}
                    for (a, m), v in sorted(finis.items())
                    if (a, m) != (aujourdhui.year, aujourdhui.month) and len(v) == calendar.monthrange(a, m)[1]])

    # 4. Prévisions et projection
    J = jours_prevus(H, previsions_en_memoire(maintenant), etat.get("biais", {}), aujourdhui)
    R = projection(V, J, aujourdhui)
    B = bilan_annee(V, R, aujourdhui.year, aujourdhui)
    if R["trous"]:
        alertes.append("jours sans donnée : " + ", ".join(date_fr(d) for d in R["trous"]))
    if quotidien:
        cle = aujourdhui.isoformat()
        L = [r for r in lire_csv("donnees/previsions.csv") if r["emission"] != cle]
        L += [{"emission": cle, "jour": d.isoformat(), "modele": m, "prevision": round(J[m][d], 2)}
              for m in J for d in sorted(J[m]) if d >= aujourdhui]
        ecrire_csv("donnees/previsions.csv", ["emission", "jour", "modele", "prevision"], L)
        champs = ["emission", "mois", *TOUS, "moyenne", "bas", "haut"]
        L = [r for r in lire_csv("donnees/projections.csv") if r["emission"] != cle]
        if R["visible"]:
            L.append({"emission": cle, "mois": cle[:7], **{m: round(x, 2) for m, x in R["par"].items()},
                      "moyenne": round(R["centre"], 2), "bas": round(R["bas"], 2), "haut": round(R["haut"], 2)})
        ecrire_csv("donnees/projections.csv", champs, L)
        image(V, J, R, aujourdhui)
        image_jours(V, R, aujourdhui)
        veille = aujourdhui.replace(day=1) - JOUR   # bilan du mois qui vient de finir
        fini = mois_termine(V, veille.replace(day=1))
        if fini and (tout or aujourdhui.day <= 7):
            image(V, J, fini, aujourdhui, f"images/uccle_{veille:%Y-%m}.png")
        if aujourdhui.month == 1 and aujourdhui.day <= 7:   # bilan de l'année qui vient de finir
            passe = bilan_annee(V, None, aujourdhui.year - 1, aujourdhui)
            if passe["jours"]:
                image_annee(passe, annees_reperes(V, passe["annee"], aujourdhui))
        image_annee(B, annees_reperes(V, B["annee"], aujourdhui))
        etat["jour"] = cle
    readme(V, J, R, H, lire_csv("donnees/scores.csv"), alertes, aujourdhui, B)
    etat["succes"] = maintenant.isoformat(timespec="minutes")
    print(f"{aujourdhui} : {len(H)} relevés, dernier {max(H):%d/%m %H h} UTC, projection {R['centre']:.2f} "
          f"[{R['bas']:.2f} ; {R['haut']:.2f}], {R['par']}")
    return etat, alertes


def lancer(tout=False):
    """Un échec passager n'alerte pas ; un vrai problème fait échouer la tâche une seule fois par jour (e-mail de GitHub)."""
    maintenant = dt.datetime.now(UTC)
    chemin = "donnees/etat.json"
    try:
        etat, alertes = principal(tout, maintenant)
    except Exception as e:
        print("ÉCHEC :", type(e).__name__, e)
        if tout:
            raise
        etat = json.load(open(chemin, encoding="utf-8")) if os.path.exists(chemin) else {}
        dernier = etat.get("succes")
        vieux = not dernier or maintenant - dt.datetime.fromisoformat(dernier) > 6 * HEURE
        alertes = [f"mise à jour impossible ({type(e).__name__})"] if vieux else []
    code = 0
    if alertes:
        print("À VÉRIFIER :", " ; ".join(alertes))
        if etat.get("alerte") != maintenant.date().isoformat():
            etat["alerte"], code = maintenant.date().isoformat(), 1
    with open(chemin, "w", encoding="utf-8") as f:
        json.dump(etat, f, ensure_ascii=False, indent=1)
    return code


if __name__ == "__main__":
    sys.exit(lancer("--tout" in sys.argv))
