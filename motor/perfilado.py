"""Lectura de archivos y detección automática del rol de cada columna.

Roles posibles:
  fecha       columna con fechas (o fecha y hora)
  medida      número que se puede sumar (ventas, unidades, visitantes, horas)
  categoria   texto con pocos valores distintos (sucursal, categoría, área)
  id          identificador único por fila (no se analiza)
  texto       texto libre (descripciones, comentarios)
  personal    datos personales (correos, teléfonos, nombres): se anonimizan
"""
from __future__ import annotations

import io
import re
import unicodedata

import numpy as np
import pandas as pd

ROLES = ["fecha", "medida", "categoria", "id", "texto", "personal", "ignorar"]

PISTAS_FECHA = ("fecha", "date", "dia", "día", "periodo", "creacion", "creación", "hora", "time")
PISTAS_ID = ("id", "codigo", "código", "ticket", "factura", "documento", "nit", "cedula", "cédula", "consecutivo")
PISTAS_MEDIDA = ("valor", "venta", "total", "monto", "precio", "cantidad", "unidades", "visitantes", "ingreso",
                 "costo", "horas", "importe", "neto", "bruto", "kg", "litros")
PISTAS_CATEGORIA = ("categor", "tipo", "producto", "linea", "línea", "sede", "sucursal", "tienda", "area", "área",
                    "canal", "acceso", "segmento", "zona", "ciudad", "region", "región")
PISTAS_PERSONAL = ("nombre", "solicitante", "cliente", "correo", "email", "mail", "telefono", "teléfono",
                   "celular", "direccion", "dirección")
RE_CORREO = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
RE_TELEFONO = re.compile(r"(?<!\d)3\d{9}(?!\d)")
RE_DOCUMENTO = re.compile(r"(?i)(?:c[ée]dula|cc|documento)\s*[:#]?\s*\d{6,10}")


def sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(s)) if unicodedata.category(c) != "Mn")


def leer_archivo(contenido: bytes, nombre: str) -> pd.DataFrame:
    """Lee CSV (detecta separador y codificación) o Excel (primera hoja)."""
    nombre = nombre.lower()
    if nombre.endswith((".xlsx", ".xls", ".xlsm")):
        return pd.read_excel(io.BytesIO(contenido))
    for cod in ("utf-8-sig", "latin-1"):
        try:
            texto = contenido.decode(cod)
            break
        except UnicodeDecodeError:
            continue
    primera = texto.splitlines()[0] if texto else ""
    sep = max([",", ";", "\t", "|"], key=primera.count)
    return pd.read_csv(io.StringIO(texto), sep=sep, dtype=str, keep_default_na=True)


def a_numero(s: pd.Series) -> pd.Series:
    """Convierte texto a número aceptando formatos como '$ 1.234.567,89' o '1,234.5'."""
    if pd.api.types.is_numeric_dtype(s):
        return pd.to_numeric(s, errors="coerce")
    t = s.astype("string").str.strip().str.replace(r"[\s$€%]|COP|USD", "", regex=True)
    # Formato colombiano: punto de miles y coma decimal ('1.234.567' o '1.234,5' o '12,5')
    latino = t.str.match(r"^-?\d{1,3}(\.\d{3})+(,\d+)?$", na=False) | t.str.match(r"^-?\d+,\d{1,2}$", na=False)
    t = t.where(~latino, t.str.replace(".", "", regex=False).str.replace(",", ".", regex=False))
    # Formato inglés: coma de miles ('1,234,567.5')
    t = t.where(latino, t.str.replace(",", "", regex=False))
    return pd.to_numeric(t, errors="coerce")


def a_fecha(s: pd.Series) -> pd.Series:
    """Convierte a fecha probando ISO (2026-11-30) y día primero (30/11/2026)."""
    if pd.api.types.is_datetime64_any_dtype(s):
        return s
    t = s.astype("string").str.strip()
    iso = pd.to_datetime(t, errors="coerce", format="ISO8601")
    if iso.notna().mean() >= 0.8:
        return iso
    return pd.to_datetime(t, errors="coerce", dayfirst=True, format="mixed")


def _contiene(nombre: str, pistas) -> bool:
    n = sin_tildes(nombre.lower())
    return any(sin_tildes(p) in n for p in pistas)


def detectar_roles(df: pd.DataFrame) -> dict[str, str]:
    roles = {}
    n = max(len(df), 1)
    for col in df.columns:
        s = df[col]
        no_nulos = s.dropna()
        if no_nulos.empty:
            roles[col] = "ignorar"
            continue
        muestra = no_nulos.astype("string").head(500)
        unicos = no_nulos.nunique()
        # Datos personales: correos o teléfonos en la columna, o nombre de columna típico
        pct_pii = muestra.str.contains(RE_CORREO.pattern, regex=True, na=False).mean()
        if pct_pii > 0.5 or (_contiene(col, PISTAS_PERSONAL) and unicos > 5 and not _contiene(col, ("area", "área", "tipo"))):
            roles[col] = "personal"
            continue
        # Fecha
        if _contiene(col, PISTAS_FECHA) or pd.api.types.is_datetime64_any_dtype(s):
            if a_fecha(muestra).notna().mean() >= 0.8:
                roles[col] = "fecha"
                continue
        if not pd.api.types.is_numeric_dtype(s) and muestra.str.match(r"^\d{1,4}[-/]\d{1,2}[-/]\d{1,4}").mean() > 0.8:
            roles[col] = "fecha"
            continue
        # Identificador
        if _contiene(col, PISTAS_ID) and unicos / n > 0.9:
            roles[col] = "id"
            continue
        # Medida numérica
        num = a_numero(muestra)
        if num.notna().mean() >= 0.9:
            roles[col] = "id" if (unicos / n > 0.98 and not _contiene(col, PISTAS_MEDIDA) and (num % 1 == 0).all()) else "medida"
            continue
        # Categoría o texto libre
        largo = muestra.str.len().mean()
        if unicos <= max(60, 0.05 * n) and largo < 60:
            roles[col] = "categoria"
        else:
            roles[col] = "texto"
    return roles


PISTAS_DINERO = ("valor", "venta", "precio", "monto", "ingreso", "costo", "importe", "neto", "bruto", "total", "pago")


def es_dinero(col: str | None) -> bool:
    return bool(col) and _contiene(col, PISTAS_DINERO)


def sugerir_principales(df: pd.DataFrame, roles: dict[str, str]) -> dict:
    """Elige la fecha principal, la medida principal y las categorías más útiles."""
    fechas = [c for c, r in roles.items() if r == "fecha"]
    fechas.sort(key=lambda c: (not _contiene(c, ("fecha", "date", "creacion", "creación")), _contiene(c, ("cierre", "fin"))))
    medidas = [c for c, r in roles.items() if r == "medida"]
    medidas.sort(key=lambda c: (not _contiene(c, PISTAS_MEDIDA), -float(a_numero(df[c]).abs().sum() or 0)))
    cats = [c for c, r in roles.items() if r == "categoria"]
    cats.sort(key=lambda c: (0 if _contiene(c, ("categor",)) else 1 if _contiene(c, PISTAS_CATEGORIA) else 2,
                             abs(df[c].nunique() - 8)))
    return {"fecha": fechas[0] if fechas else None,
            "medida": medidas[0] if medidas else None,   # None = contar registros
            "categorias": cats}
