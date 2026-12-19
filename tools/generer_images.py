"""Génère les images de marque (icône et logo) dans custom_components/domoticz_mqtt/brand/.

Usage : python tools/generer_images.py   (nécessite Pillow ; outil de développement uniquement)
Dessin original : une maison (domotique) traversée par deux flèches opposées (échange Domoticz <-> Home Assistant).
"""
import pathlib

from PIL import Image, ImageDraw, ImageFont

SORTIE = pathlib.Path(__file__).parent.parent / "custom_components" / "domoticz_mqtt" / "brand"
POLICES = "/usr/share/fonts/truetype/dejavu/"
HAUT, BAS = (38, 176, 232), (13, 71, 161)  # dégradé bleu clair -> bleu foncé
BLANC = (255, 255, 255, 255)


def trait(draw, points, largeur, couleur=BLANC):
    """Polyligne à bouts et jonctions arrondis."""
    draw.line(points, fill=couleur, width=largeur, joint="curve")
    for x, y in (points[0], points[-1]):
        draw.ellipse((x - largeur / 2, y - largeur / 2, x + largeur / 2, y + largeur / 2), fill=couleur)


def fleche(draw, debut, fin, echelle, largeur=22, tete=44):
    """Flèche horizontale (debut -> fin), coordonnées dans le repère 512."""
    (x0, y), (x1, _) = debut, fin
    sens = 1 if x1 > x0 else -1
    trait(draw, [(x0 * echelle, y * echelle), ((x1 - sens * tete * 0.5) * echelle, y * echelle)], int(largeur * echelle))
    draw.polygon(
        [(x1 * echelle, y * echelle),
         ((x1 - sens * tete) * echelle, (y - tete * 0.8) * echelle),
         ((x1 - sens * tete) * echelle, (y + tete * 0.8) * echelle)],
        fill=BLANC,
    )


def icone(taille=2048):
    """Icône carrée : fond arrondi en dégradé + maison + flèches d'échange."""
    e = taille / 512
    degrade = Image.linear_gradient("L").resize((taille, taille))
    fond = Image.composite(Image.new("RGB", (taille, taille), BAS), Image.new("RGB", (taille, taille), HAUT), degrade)
    masque = Image.new("L", (taille, taille), 0)
    ImageDraw.Draw(masque).rounded_rectangle((0, 0, taille - 1, taille - 1), radius=int(112 * e), fill=255)
    calque = Image.new("RGBA", (taille, taille), (0, 0, 0, 0))
    d = ImageDraw.Draw(calque)
    # toit puis murs de la maison
    trait(d, [(88 * e, 238 * e), (256 * e, 92 * e), (424 * e, 238 * e)], int(26 * e))
    trait(d, [(134 * e, 198 * e), (134 * e, 424 * e), (378 * e, 424 * e), (378 * e, 198 * e)], int(26 * e))
    # échange : une flèche vers la droite, une vers la gauche
    fleche(d, (186, 304), (326, 304), e)
    fleche(d, (326, 366), (186, 366), e)
    image = fond.convert("RGBA")
    image.alpha_composite(calque)
    image.putalpha(masque)
    return image


def logo(couleur_texte, hauteur=512):
    """Logo horizontal : icône + « Domoticz » et « MQTT Bridge »."""
    e = hauteur / 256
    gras = ImageFont.truetype(POLICES + "DejaVuSans-Bold.ttf", int(70 * e))
    fin = ImageFont.truetype(POLICES + "DejaVuSans.ttf", int(46 * e))
    largeur = int(hauteur + 28 * e + max(gras.getlength("Domoticz"), fin.getlength("MQTT Bridge")) + 20 * e)
    image = Image.new("RGBA", (largeur, hauteur), (0, 0, 0, 0))
    image.alpha_composite(icone(4 * hauteur).resize((hauteur, hauteur), Image.LANCZOS))
    d = ImageDraw.Draw(image)
    x = hauteur + 28 * e
    d.text((x, 62 * e), "Domoticz", font=gras, fill=couleur_texte)
    d.text((x, 142 * e), "MQTT Bridge", font=fin, fill=couleur_texte)
    return image


if __name__ == "__main__":
    SORTIE.mkdir(parents=True, exist_ok=True)
    grande = icone()
    grande.resize((512, 512), Image.LANCZOS).save(SORTIE / "icon@2x.png")
    grande.resize((256, 256), Image.LANCZOS).save(SORTIE / "icon.png")
    for nom, couleur in (("logo", (31, 41, 55, 255)), ("dark_logo", (243, 244, 246, 255))):
        grand = logo(couleur)
        grand.save(SORTIE / f"{nom}@2x.png")
        grand.resize((grand.width // 2, grand.height // 2), Image.LANCZOS).save(SORTIE / f"{nom}.png")
    print("images générées dans", SORTIE)
