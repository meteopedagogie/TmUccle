# Température moyenne à Uccle : décembre 2026

Dernier relevé pris en compte : **27 décembre 2026 à 19 h**, heure belge (7,4 °C en moyenne sur l'heure écoulée).

| | Température moyenne |
|---|---|
| Mois jusqu'au 26 décembre (observé) | 7,09 °C |
| Journée du 27 décembre, provisoire (18 h sur 24) | 6,5 °C |
| **Projection pour décembre 2026** | **7,1 °C** |
| Fourchette (8 chances sur 10, indicative) | 7,0 à 7,2 °C |
| Normale 1991-2020 | 4,3 °C |

![Température moyenne à Uccle](images/uccle.png)

*Image refaite une fois par jour ; chiffres actualisés chaque heure.*

## Projection du mois par modèle

| Modèle | Fin de mois |
|---|---|
| Européen IA (AIFS) | 7,22 °C |
| Européen classique (IFS) | 7,11 °C |
| ICON Global | 7,09 °C |
| **Moyenne des trois** | **7,14 °C** |

## Prévision des moyennes quotidiennes

| Jour | Européen IA (AIFS) | Européen classique (IFS) | ICON Global | Moyenne |
|---|---|---|---|---|
| 27 décembre | 6,9 | 6,7 | 6,7 | **6,8** |
| 28 décembre | 9,7 | 9,0 | 8,7 | **9,2** |
| 29 décembre | 8,6 | 7,7 | 6,8 | **7,7** |
| 30 décembre | 8,9 | 8,0 | 8,2 | **8,4** |
| 31 décembre | 5,2 | 4,8 | 5,1 | **5,0** |
| 1er janvier | 4,6 | 3,6 | 4,0 | **4,0** |
| 2 janvier | 3,5 | 2,0 | 2,7 | **2,8** |
| 3 janvier | 2,5 | −0,1 | – | **1,2** |

La journée en cours mélange les heures déjà observées et les heures prévues.

## Quel modèle est le meilleur ? Décembre 2026

Erreur moyenne sur la température moyenne quotidienne, prévisions brutes, 26 jours. En gras, le meilleur.

| Prévision faite | Européen IA (AIFS) | Européen classique (IFS) | ICON Global | Moyenne des trois |
|---|---|---|---|---|
| 1 jour avant | **0,55 °C** | 0,70 °C | 0,64 °C | 0,57 °C |
| 2 jours avant | 0,73 °C | 0,90 °C | 0,78 °C | **0,69 °C** |
| 3 jours avant | 0,79 °C | 0,97 °C | 0,96 °C | **0,72 °C** |
| 4 jours avant | **0,84 °C** | 1,15 °C | 1,05 °C | 0,87 °C |
| 5 jours avant | **1,07 °C** | 1,57 °C | 1,50 °C | 1,26 °C |
| 6 jours avant | **1,27 °C** | 2,00 °C | 2,00 °C | 1,53 °C |
| 7 jours avant | **1,80 °C** | 2,64 °C | – | – |

## Mois terminés

| Mois | Moyenne | Normale | Écart |
|---|---|---|---|
| novembre 2026 | 4,82 °C | 7,2 °C | −2,4 °C |

## Méthode

- **Moyenne du jour :** les 24 moyennes horaires de l'IRM, de 0 h à 24 h en temps universel (1 h à 1 h en heure belge d'hiver, 2 h à 2 h en été). Ce calcul est comparé chaque jour à la valeur publiée ; au-delà de 0,1 °C d'écart, la valeur de l'IRM est retenue et l'écart signalé.
- **Prévisions :** moyenne des 24 températures horaires de chaque modèle, jusqu'à 7 jours. La moitié du biais des 30 derniers jours est corrigée, jusqu'à 5 jours d'échéance.
- **Fourchette :** erreurs passées de la moyenne des trois modèles, puis variabilité naturelle d'Uccle au-delà de 7 jours. Elle est indicative.

## Fichiers

- `donnees/journalier.csv` : moyennes quotidiennes, calculées et publiées
- `donnees/horaires_AAAA.csv` : relevés horaires
- `donnees/previsions.csv` : prévisions archivées chaque jour
- `donnees/projections.csv` : projection du mois, jour après jour
- `donnees/scores.csv` : erreurs des modèles, mois par mois
- `donnees/mensuel.csv` : mois terminés

Sources : [IRM](https://opendata.meteo.be) (CC BY 4.0) ; CEPMMT et DWD via [Open-Meteo](https://open-meteo.com) (CC BY 4.0). Police : Inter (licence OFL).

Réalisation : @MeteoPedagogie
