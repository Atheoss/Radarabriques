"""Base SQLite : catalogue des sets, historique des prix et publications.

Les dates sont stockées en texte ISO 8601 UTC (ex. 2026-12-09T14:00:00+00:00),
ce qui permet de les comparer directement en SQL.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable
from pathlib import Path

from .flux import Offre

SCHEMA = """
CREATE TABLE IF NOT EXISTS sets (
    numero      TEXT PRIMARY KEY,   -- ex. '75313' ; nom NULL = inconnu de Brickset
    nom         TEXT,
    theme       TEXT,
    annee       INTEGER,
    prix_public REAL,
    ean         TEXT,
    image       TEXT,
    maj_le      TEXT
);
CREATE INDEX IF NOT EXISTS idx_sets_ean ON sets(ean);

-- Une ligne par période pendant laquelle un marchand a gardé le même prix et le même stock :
-- si rien ne change d'un passage à l'autre, on met seulement à jour vu_le.
CREATE TABLE IF NOT EXISTS releves (
    id        INTEGER PRIMARY KEY,
    numero    TEXT NOT NULL,
    marchand  TEXT NOT NULL,
    prix      REAL NOT NULL,
    en_stock  INTEGER NOT NULL,
    lien      TEXT,
    titre     TEXT,
    debut     TEXT NOT NULL,
    vu_le     TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_releves_set ON releves(numero, vu_le);
CREATE INDEX IF NOT EXISTS idx_releves_set_marchand ON releves(numero, marchand, id);

CREATE TABLE IF NOT EXISTS publications (
    id         INTEGER PRIMARY KEY,
    numero     TEXT NOT NULL,
    marchand   TEXT NOT NULL,
    prix       REAL NOT NULL,
    publie_le  TEXT NOT NULL,
    message_id INTEGER
);
CREATE INDEX IF NOT EXISTS idx_publications_set ON publications(numero, publie_le);
"""


def ouvrir(chemin: str) -> sqlite3.Connection:
    if chemin != ":memory:":
        Path(chemin).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(chemin)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


# --- Catalogue des sets -----------------------------------------------------

def numeros_connus(conn: sqlite3.Connection) -> set[str]:
    return {ligne[0] for ligne in conn.execute("SELECT numero FROM sets WHERE nom IS NOT NULL")}


def numero_par_ean(conn: sqlite3.Connection, ean: str | None) -> str | None:
    if not ean:
        return None
    ligne = conn.execute("SELECT numero FROM sets WHERE ean = ? AND nom IS NOT NULL", (ean,)).fetchone()
    return ligne[0] if ligne else None


def infos_set(conn: sqlite3.Connection, numero: str) -> sqlite3.Row | None:
    return conn.execute("SELECT * FROM sets WHERE numero = ?", (numero,)).fetchone()


def est_inconnu(conn: sqlite3.Connection, numero: str) -> bool:
    """Vrai si Brickset a déjà été interrogé sur ce numéro sans le trouver."""
    infos = infos_set(conn, numero)
    return infos is not None and infos["nom"] is None


def sets_a_rafraichir(conn: sqlite3.Connection, numeros: Iterable[str], avant: str) -> list[str]:
    """Numéros jamais interrogés ou dont les infos datent d'avant `avant`."""
    a_jour = {ligne[0] for ligne in conn.execute("SELECT numero FROM sets WHERE maj_le >= ?", (avant,))}
    return sorted(set(numeros) - a_jour)


def maj_set(conn: sqlite3.Connection, infos: dict, maintenant: str) -> None:
    conn.execute(
        """
        INSERT INTO sets (numero, nom, theme, annee, prix_public, ean, image, maj_le)
        VALUES (:numero, :nom, :theme, :annee, :prix_public, :ean, :image, :maj_le)
        ON CONFLICT(numero) DO UPDATE SET
            nom = excluded.nom, theme = excluded.theme, annee = excluded.annee,
            prix_public = excluded.prix_public, ean = excluded.ean,
            image = excluded.image, maj_le = excluded.maj_le
        """,
        {**infos, "maj_le": maintenant},
    )


def marquer_inconnu(conn: sqlite3.Connection, numero: str, maintenant: str) -> None:
    conn.execute(
        "INSERT INTO sets (numero, maj_le) VALUES (?, ?) ON CONFLICT(numero) DO UPDATE SET maj_le = excluded.maj_le",
        (numero, maintenant),
    )


# --- Historique des prix ----------------------------------------------------

def enregistrer_releve(conn: sqlite3.Connection, offre: Offre, maintenant: str) -> None:
    derniere = conn.execute(
        "SELECT id, prix, en_stock FROM releves WHERE numero = ? AND marchand = ? ORDER BY id DESC LIMIT 1",
        (offre.numero, offre.marchand),
    ).fetchone()
    if derniere and abs(derniere["prix"] - offre.prix) < 0.005 and derniere["en_stock"] == int(offre.en_stock):
        conn.execute("UPDATE releves SET vu_le = ?, lien = ? WHERE id = ?", (maintenant, offre.lien, derniere["id"]))
    else:
        conn.execute(
            "INSERT INTO releves (numero, marchand, prix, en_stock, lien, titre, debut, vu_le)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (offre.numero, offre.marchand, offre.prix, int(offre.en_stock), offre.lien, offre.titre,
             maintenant, maintenant),
        )


def plus_bas_prix(conn: sqlite3.Connection, numero: str, depuis: str) -> float | None:
    """Plus bas prix en stock, tous marchands confondus, observé depuis `depuis`."""
    ligne = conn.execute(
        "SELECT MIN(prix) FROM releves WHERE numero = ? AND en_stock = 1 AND vu_le >= ?",
        (numero, depuis),
    ).fetchone()
    return ligne[0]


def premier_releve(conn: sqlite3.Connection, numero: str) -> str | None:
    return conn.execute("SELECT MIN(debut) FROM releves WHERE numero = ?", (numero,)).fetchone()[0]


# --- Publications -----------------------------------------------------------

def derniere_publication(conn: sqlite3.Connection, numero: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM publications WHERE numero = ? ORDER BY publie_le DESC LIMIT 1", (numero,)
    ).fetchone()


def enregistrer_publication(
    conn: sqlite3.Connection, offre: Offre, publie_le: str, message_id: int | None
) -> None:
    conn.execute(
        "INSERT INTO publications (numero, marchand, prix, publie_le, message_id) VALUES (?, ?, ?, ?, ?)",
        (offre.numero, offre.marchand, offre.prix, publie_le, message_id),
    )
