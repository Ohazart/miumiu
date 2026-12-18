"""Interface en ligne de commande : arguments, codes de sortie, point d'entree -m."""

import json
import subprocess
import sys

from intrados.cli import CODE_ENTREE_INVALIDE, CODES_SORTIE, main, main_verification

from conftest import ecrire_export


def test_les_codes_de_sortie_distinguent_les_trois_verdicts():
    assert CODES_SORTIE == {"CONFORME": 0, "AVERTISSEMENT": 1, "REFUSE": 2}
    assert CODE_ENTREE_INVALIDE == 3


def test_un_calcul_conforme_sort_avec_le_code_zero(dossier_export, tmp_path):
    code = main(["--dossier", dossier_export, "--sortie", str(tmp_path / "sortie"), "--silencieux"])
    assert code == 0
    assert (tmp_path / "sortie" / "rapport_triangulation.json").is_file()


def test_un_avertissement_sort_avec_le_code_un(tmp_path, jeu):
    dossier = ecrire_export(str(tmp_path / "export_mm"), jeu, unite="Millimeters")
    code = main(["--dossier", dossier, "--sortie", str(tmp_path / "sortie"), "--unite", "m", "--silencieux"])
    assert code == 1


def test_une_entree_invalide_sort_avec_le_code_trois(tmp_path):
    code = main(["--dossier", str(tmp_path / "absent"), "--sortie", str(tmp_path / "sortie")])
    assert code == CODE_ENTREE_INVALIDE


def test_le_mode_strict_est_expose(dossier_export, tmp_path):
    sortie = tmp_path / "sortie"
    code = main(
        ["--dossier", dossier_export, "--sortie", str(sortie), "--mode", "strict", "--silencieux"]
    )
    assert code in (0, 1)
    contenu = json.loads((sortie / "rapport_triangulation.json").read_text(encoding="utf-8"))
    assert contenu["mode"] == "strict"
    assert contenu["mesh"]["new_vertices"] == 0


def test_ecarter_les_plis_est_refuse_en_mode_strict(dossier_export, tmp_path):
    code = main(
        [
            "--dossier",
            dossier_export,
            "--sortie",
            str(tmp_path / "sortie"),
            "--mode",
            "strict",
            "--plis",
            "ecarter",
            "--silencieux",
        ]
    )
    assert code == CODE_ENTREE_INVALIDE


def test_l_option_verifier_relance_un_controle_independant(dossier_export, tmp_path):
    sortie = tmp_path / "sortie"
    code = main(
        ["--dossier", dossier_export, "--sortie", str(sortie), "--verifier", "--silencieux"]
    )
    assert code == 0
    rapport = sortie / "verification_triangulation.txt"
    assert rapport.is_file()
    texte = rapport.read_text(encoding="utf-8")
    assert "VERIFICATION INDEPENDANTE" in texte
    assert "CONFORME" in texte
    assert "contraintes_non_couvertes" in texte


def test_le_point_d_entree_verification_est_utilisable(dossier_export, tmp_path):
    sortie = tmp_path / "sortie"
    main(["--dossier", dossier_export, "--sortie", str(sortie), "--silencieux"])
    code = main_verification(["--sortie", str(sortie), "--dossier", dossier_export, "--silencieux"])
    assert code == 0


def test_le_module_est_executable_par_python_m():
    resultat = subprocess.run(
        [sys.executable, "-m", "intrados", "--help"],
        capture_output=True,
        text=True,
    )
    assert resultat.returncode == 0
    assert "--mode" in resultat.stdout


def test_un_dossier_sans_export_est_refuse(tmp_path):
    code = main(["--dossier", str(tmp_path / "absent"), "--sortie", str(tmp_path / "sortie")])
    assert code == CODE_ENTREE_INVALIDE
