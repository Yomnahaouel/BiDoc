"""Tests de la localisation des polices (T06, nettoyage T36).

Les polices système étant installées sur cette machine (sinon le projet
entier ne pourrait pas générer de PDF arabes), les tests de ce module
portent surtout sur le cas d'absence — simulé en vidant les listes de
candidats, plutôt que sur la détection réelle, déjà exercée indirectement
par tous les tests de eval/rendu_pdf.py."""

import eval.polices as module_polices
from eval.polices import trouver_police_arabe, trouver_police_latine


def test_trouver_police_arabe_trouve_une_police_reelle():
    # La machine de développement a nécessairement une police arabe
    # utilisable (sinon eval/rendu_pdf.py ne fonctionnerait pas du tout).
    chemin = trouver_police_arabe()
    assert chemin  # non vide
    import os

    assert os.path.isfile(chemin)


def test_trouver_police_latine_retourne_none_ou_un_fichier():
    chemin = trouver_police_latine()
    if chemin is not None:
        import os

        assert os.path.isfile(chemin)


def test_trouver_police_arabe_leve_une_erreur_si_aucune_trouvee(monkeypatch):
    monkeypatch.setattr(module_polices, "CANDIDATS_POLICE_ARABE", [])
    monkeypatch.setattr(module_polices, "MOTIFS_RECHERCHE_ARABE", ["/chemin/inexistant/*.ttf"])
    try:
        trouver_police_arabe()
        raise AssertionError("une RuntimeError était attendue")
    except RuntimeError as exc:
        assert "fonts-noto-naskh-arabic" in str(exc) or "police" in str(exc).lower()


def test_trouver_police_arabe_trouve_via_motif_de_recherche(monkeypatch, tmp_path):
    police_factice = tmp_path / "UnePoliceArabe.ttf"
    police_factice.write_bytes(b"contenu factice")

    monkeypatch.setattr(module_polices, "CANDIDATS_POLICE_ARABE", [])
    monkeypatch.setattr(module_polices, "MOTIFS_RECHERCHE_ARABE", [str(tmp_path / "*Arabe*.ttf")])

    assert trouver_police_arabe() == str(police_factice)


def test_trouver_police_latine_retourne_none_si_aucune_trouvee(monkeypatch):
    monkeypatch.setattr(module_polices, "CANDIDATS_POLICE_LATINE", [])
    assert trouver_police_latine() is None
