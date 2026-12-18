"""Collecte structuree des anomalies detectees par le pipeline."""

from __future__ import annotations

from dataclasses import dataclass

SEVERITES = ("ERREUR", "AVERTISSEMENT", "INFORMATION")
VERDICTS = ("CONFORME", "AVERTISSEMENT", "REFUSE")


@dataclass(frozen=True)
class Diagnostic:
    code: str
    severite: str
    message: str
    details: dict | None = None

    def ligne(self) -> str:
        suffixe = ""
        if self.details:
            paires = ", ".join(f"{cle}={valeur}" for cle, valeur in self.details.items())
            suffixe = f" [{paires}]"
        return f"{self.severite:13s} {self.code:28s} {self.message}{suffixe}"


class ErreurEntree(Exception):
    """Entree illisible ou incoherente : le pipeline ne peut pas demarrer."""

    def __init__(self, code: str, message: str, details: dict | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.details = details or {}

    def diagnostic(self) -> Diagnostic:
        return Diagnostic(self.code, "ERREUR", self.message, self.details)


class Journal:
    def __init__(self) -> None:
        self._diagnostics: list[Diagnostic] = []

    def ajouter(self, code: str, severite: str, message: str, **details) -> Diagnostic:
        if severite not in SEVERITES:
            raise ValueError(f"severite inconnue : {severite}")
        diagnostic = Diagnostic(code, severite, message, details or None)
        self._diagnostics.append(diagnostic)
        return diagnostic

    def erreur(self, code: str, message: str, **details) -> Diagnostic:
        return self.ajouter(code, "ERREUR", message, **details)

    def avertissement(self, code: str, message: str, **details) -> Diagnostic:
        return self.ajouter(code, "AVERTISSEMENT", message, **details)

    def information(self, code: str, message: str, **details) -> Diagnostic:
        return self.ajouter(code, "INFORMATION", message, **details)

    def exiger(self, condition: bool, code: str, message: str, **details) -> None:
        if not condition:
            raise ErreurEntree(code, message, details)

    @property
    def diagnostics(self) -> list[Diagnostic]:
        return list(self._diagnostics)

    def par_severite(self, severite: str) -> list[Diagnostic]:
        return [d for d in self._diagnostics if d.severite == severite]

    @property
    def erreurs(self) -> list[Diagnostic]:
        return self.par_severite("ERREUR")

    @property
    def avertissements(self) -> list[Diagnostic]:
        return self.par_severite("AVERTISSEMENT")

    def compte(self, severite: str) -> int:
        return len(self.par_severite(severite))

    def verdict(self) -> str:
        """Verdict a trois niveaux : une erreur bloque, un avertissement nuance."""

        if self.erreurs:
            return "REFUSE"
        if self.avertissements:
            return "AVERTISSEMENT"
        return "CONFORME"
