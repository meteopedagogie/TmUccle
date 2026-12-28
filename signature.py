"""Signature Météo Pédagogie : le texte, puis le logo rond tout à droite."""
import os

import matplotlib.image as mpimg

LOGO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logo", "logo-meteo-pedagogie.png")
_IMAGE = None


def signer(fig, x, y, texte, ha="right", echelle=1.7, ecart=0.45, **kw):
    """Écrit `texte` en (x, y), coordonnées de la figure, et pose le logo juste après.

    Avec ha="right", x est le bord droit du logo : l'ensemble reste aligné à droite.
    """
    global _IMAGE
    if _IMAGE is None:
        _IMAGE = mpimg.imread(LOGO)
    taille = kw.get("fontsize", 14)
    largeur, hauteur = fig.get_size_inches() * fig.dpi
    cote = taille * echelle * fig.dpi / 72
    espace = taille * ecart * fig.dpi / 72
    if ha == "right":
        x -= (cote + espace) / largeur
    t = fig.text(x, y, texte, ha=ha, **kw)
    fig.canvas.draw()
    cadre = t.get_window_extent()
    milieu = (cadre.y0 + cadre.y1) / 2
    ax = fig.add_axes([(cadre.x1 + espace) / largeur, (milieu - cote / 2) / hauteur, cote / largeur, cote / hauteur])
    ax.imshow(_IMAGE)
    ax.axis("off")
    ax.set_zorder(t.get_zorder() + 1)
    return t
