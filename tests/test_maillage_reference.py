import pytest

from intrados.csv_rhino import lire_maillage_reference, lire_objets
from intrados.validation import ErreurEntree


def _ecrire(dossier, sommets, faces, entete_faces="maillage;A;B;C;D"):
    dossier.mkdir(parents=True, exist_ok=True)
    with open(dossier / "mesh_sommets.csv", "w", encoding="utf-8") as flux:
        flux.write("maillage;idx;X;Y;Z\n")
        for maillage, idx, x, y, z in sommets:
            flux.write(f"{maillage};{idx};{x};{y};{z}\n")
    with open(dossier / "mesh_faces.csv", "w", encoding="utf-8") as flux:
        flux.write(entete_faces + "\n")
        for ligne in faces:
            flux.write(";".join(str(valeur) for valeur in ligne) + "\n")
    return dossier


def test_quadrilatere_decoupe_en_deux_triangles(tmp_path):
    sommets = [(0, 0, 0.0, 0.0, 0.0), (0, 1, 1.0, 0.0, 0.0), (0, 2, 1.0, 1.0, 0.0), (0, 3, 0.0, 1.0, 0.0)]
    faces = [(0, 0, 1, 2, 3)]
    reference = lire_maillage_reference(str(_ecrire(tmp_path / "m", sommets, faces)))
    assert reference.quadrangles == 1
    assert reference.nb_faces == 2
    assert reference.aire == pytest.approx(1.0)


def test_triangle_detecte_par_la_convention_rhino(tmp_path):
    sommets = [(0, 0, 0.0, 0.0, 0.0), (0, 1, 1.0, 0.0, 0.0), (0, 2, 0.0, 1.0, 0.0)]
    faces = [(0, 0, 1, 2, 2)]
    reference = lire_maillage_reference(str(_ecrire(tmp_path / "m", sommets, faces)))
    assert reference.quadrangles == 0
    assert reference.nb_faces == 1
    assert reference.aire == pytest.approx(0.5)


def test_colonne_type_face_prioritaire(tmp_path):
    sommets = [(0, 0, 0.0, 0.0, 0.0), (0, 1, 1.0, 0.0, 0.0), (0, 2, 1.0, 1.0, 0.0), (0, 3, 0.0, 1.0, 0.0)]
    faces = [(0, 0, 1, 2, 2, "TRIANGLE")]
    dossier = _ecrire(tmp_path / "m", sommets, faces, "maillage;A;B;C;D;type_face")
    reference = lire_maillage_reference(str(dossier))
    assert reference.quadrangles == 0
    assert reference.nb_faces == 1


def test_plusieurs_maillages_decales(tmp_path):
    sommets = [
        (0, 0, 0.0, 0.0, 0.0),
        (0, 1, 1.0, 0.0, 0.0),
        (0, 2, 0.0, 1.0, 0.0),
        (1, 0, 10.0, 0.0, 0.0),
        (1, 1, 11.0, 0.0, 0.0),
        (1, 2, 10.0, 1.0, 0.0),
    ]
    faces = [(0, 0, 1, 2, 2), (1, 0, 1, 2, 2)]
    reference = lire_maillage_reference(str(_ecrire(tmp_path / "m", sommets, faces)))
    assert reference.nb_sommets == 6
    assert reference.nb_faces == 2
    assert reference.faces[1].tolist() == [3, 4, 5]


def test_face_degeneree_ecartee(tmp_path):
    sommets = [(0, 0, 0.0, 0.0, 0.0), (0, 1, 1.0, 0.0, 0.0), (0, 2, 0.0, 1.0, 0.0)]
    faces = [(0, 0, 1, 2, 2), (0, 0, 0, 1, 1)]
    reference = lire_maillage_reference(str(_ecrire(tmp_path / "m", sommets, faces)))
    assert reference.nb_faces == 1
    assert reference.faces_degenerees == 1


def test_indice_hors_maillage_refuse(tmp_path):
    sommets = [(0, 0, 0.0, 0.0, 0.0), (0, 1, 1.0, 0.0, 0.0), (0, 2, 0.0, 1.0, 0.0)]
    faces = [(0, 0, 1, 2, 7)]
    with pytest.raises(ErreurEntree) as erreur:
        lire_maillage_reference(str(_ecrire(tmp_path / "m", sommets, faces)))
    assert erreur.value.code == "MAILLAGE_INDICE_INVALIDE"


def test_face_orpheline_refusee(tmp_path):
    sommets = [(0, 0, 0.0, 0.0, 0.0), (0, 1, 1.0, 0.0, 0.0), (0, 2, 0.0, 1.0, 0.0)]
    faces = [(1, 0, 1, 2, 2)]
    with pytest.raises(ErreurEntree) as erreur:
        lire_maillage_reference(str(_ecrire(tmp_path / "m", sommets, faces)))
    assert erreur.value.code == "MAILLAGE_FACE_ORPHELINE"


def test_absence_de_reference(tmp_path):
    assert lire_maillage_reference(str(tmp_path)) is None


def test_objets_rhino_lus(tmp_path):
    chemin = tmp_path / "objets_rhino.csv"
    chemin.write_text(
        "type;index;guid;nom;calque\n"
        "CONTOUR;0;abc-123;contour principal;Calque A\n",
        encoding="utf-8",
    )
    objets = lire_objets(str(chemin))
    assert len(objets) == 1
    assert objets[0].guid == "abc-123"
    assert objets[0].calque == "Calque A"
