#!/usr/bin/env python3
"""Jahreswechsel bei Quellen mit einer Datei je Kalenderjahr (Lernrunde 2027-01-01).

Anlass: Am 1.1.2027 fehlte bei mehreren Quellen die Datei des neuen Jahres noch (HTTP 404). Der ganze
Abruf scheiterte, obwohl alle bisherigen Jahre abrufbar waren.

Regel: Nur HTTP 404, nur fuer das laufende Jahr und nur in den ersten FRIST_TAGE Tagen des Jahres gilt
«noch nicht erschienen». Jeder andere Fehler und jedes andere Jahr bleibt ein Abruffehler. Das Skript darf
fuer das fehlende Jahr keine Werte schreiben, auch keine Nullen: Die Reihe endet im Vorjahr.
"""
FRIST_TAGE = 31


def in_frist(jahr, heute):
    return jahr == heute.year and heute.timetuple().tm_yday <= FRIST_TAGE


def fehlt_noch(fehler, jahr, heute):
    return getattr(fehler, "code", None) == 404 and in_frist(jahr, heute)
