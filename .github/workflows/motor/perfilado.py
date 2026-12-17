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
PISTAS_ID = ("id", "codigo", "código", "ticket", "factura", "documento", "nit", "cedula", "cédula", "consecutivo",
             "serial", "serie", "s/n", "imei", "mac", "placa", "rt", "item", "ítem", "hostname", "ip")
PISTAS_MEDIDA = ("valor", "venta", "total", "monto", "precio", "cantidad", "unidades", "visitantes", "ingreso",
                 "costo", "horas", "importe", "neto", "bruto", "kg", "litros")
PISTAS_CATEGORIA = ("categor", "tipo", "producto", "linea", "línea", "sede", "sucursal", "tienda", "area", "área",
                    "canal", "acceso", "segmento", "zona", "ciudad", "region", "región", "hoja", "marca", "estado",
                    "ubicac", "modelo", "plan", "piso", "bodega")
PISTAS_PERSONAL = ("nombre", "solicitante", "cliente", "correo", "email", "mail", "telefono", "teléfono",
                   "celular", "direccion", "dirección", "usuario", "clave", "contraseña", "password")
NO_PERSONAL = ("ubicac", "equipo", "plataforma", "producto", "medio", "host", "modelo", "pantalla", "ip", "sede", "tienda")
RE_CORREO = re.compile(r"[\w.+-]+@[\w-]+\.[\w.]+")
RE_TELEFONO = re.compile(r"(?<!\d)3\d{9}(?!\d)")
RE_DOCUMENTO = re.compile(r"(?i)(?:c[ée]dula|cc|documento)\s*[:#]?\s*\d{6,10}")


def sin_tildes(s: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", str(s)) if unicodedata.category(c) != "Mn")


TODAS = "🧩 Todas las hojas (unidas)"
NO_DATOS = ("eda", "resumen", "dashboard", "instruc", "portada", "indice", "índice", "grafic", "gráfic", "leeme", "léeme")


def _es_excel(nombre: str) -> bool:
    return nombre.lower().endswith((".xlsx", ".xls", ".xlsm"))


def _filas_crudas(contenido: bytes, nombre: str, max_filas: int = 200_000) -> dict[str, list[list]]:
    """Lee cada hoja como filas de valores. Se detiene tras 50 filas vacías seguidas
    (algunos Excel declaran un millón de filas aunque solo usen unas pocas)."""
    if nombre.lower().endswith(".xls"):
        hojas = pd.read_excel(io.BytesIO(contenido), sheet_name=None, header=None)
        return {h: d.where(d.notna(), None).values.tolist() for h, d in hojas.items()}
    from openpyxl import load_workbook
    wb = load_workbook(io.BytesIO(contenido), read_only=True, data_only=True)
    salida = {}
    for ws in wb.worksheets:
        filas, vacias = [], 0
        for fila in ws.iter_rows(values_only=True):
            if all(v is None or (isinstance(v, str) and not v.strip()) for v in fila):
                vacias += 1
                if vacias >= 50:
                    break
                filas.append(list(fila))
                continue
            vacias = 0
            filas.append(list(fila))
            if len(filas) >= max_filas:
                break
        while filas and all(v is None or (isinstance(v, str) and not v.strip()) for v in filas[-1]):
            filas.pop()
        salida[ws.title] = filas
    wb.close()
    return salida


def _lleno(v) -> bool:
    return v is not None and not (isinstance(v, float) and np.isnan(v)) and not (isinstance(v, str) and (not v.strip() or v.startswith("#")))


def detectar_encabezado(filas: list[list]) -> int:
    """Índice de la fila de títulos: salta títulos sueltos, notas y filas vacías del inicio."""
    if not filas:
        return 0
    ancho = max(sum(_lleno(v) for v in f) for f in filas[:30]) or 1
    for i, f in enumerate(filas[:20]):
        llenos = [v for v in f if _lleno(v)]
        textos = [v for v in llenos if isinstance(v, str)]
        if len(llenos) >= max(2, 0.6 * ancho) and len(textos) >= 0.7 * len(llenos):
            siguiente = filas[i + 1] if i + 1 < len(filas) else []
            if sum(_lleno(v) for v in siguiente) >= 1:
                return i
    return 0


def _tabla(filas: list[list]) -> pd.DataFrame:
    if not filas:
        return pd.DataFrame()
    h = detectar_encabezado(filas)
    ancho = max(len(f) for f in filas)
    filas = [list(f) + [None] * (ancho - len(f)) for f in filas]
    cab, vistos = [], {}
    for j, v in enumerate(filas[h]):
        n = re.sub(r"\s+", " ", str(v).replace("✎", "")).strip() if _lleno(v) else f"Columna {j + 1}"
        vistos[n] = vistos.get(n, 0) + 1
        cab.append(n if vistos[n] == 1 else f"{n} ({vistos[n]})")
    df = pd.DataFrame(filas[h + 1:], columns=cab)
    errores = {"#VALUE!", "#REF!", "#N/A", "#DIV/0!", "#NAME?", "#NUM!", "#NULL!", "#¡VALOR!", "#¡REF!", "#N/D"}
    df = df.map(lambda v: (None if v.strip() in errores else v.strip()) if isinstance(v, str) else v).replace({"": None})
    for c in df.columns:                                 # columnas con texto y números mezclados → todo texto
        tipos = {type(v) for v in df[c].dropna()}
        if str in tipos and len(tipos) > 1:
            df[c] = df[c].map(lambda v: v if v is None or isinstance(v, str) else (str(int(v)) if isinstance(v, float) and v.is_integer() else str(v)))
    df = df.loc[:, df.notna().any()]                     # columnas totalmente vacías
    df = df.dropna(how="all").reset_index(drop=True)     # filas totalmente vacías
    return df


def listar_hojas(contenido: bytes, nombre: str) -> list[dict]:
    """Hojas con datos de un Excel, de la más útil para analizar a la menos útil."""
    if not _es_excel(nombre):
        return []
    info = []
    for hoja, filas in _filas_crudas(contenido, nombre).items():
        df = _tabla(filas)
        if df.empty or df.shape[1] < 2:
            continue
        celdas = int(df.notna().sum().sum())
        castigo = 0.2 if _contiene(hoja, NO_DATOS) else 1.0
        info.append({"hoja": hoja, "filas": len(df), "columnas": df.shape[1], "puntaje": celdas * castigo})
    return sorted(info, key=lambda x: -x["puntaje"])


def _nombre_comun(col: str) -> str:
    n = sin_tildes(str(col).lower()).strip(" .:")
    n = re.sub(r"\s+", " ", n)
    return {"s/n": "serial", "sn": "serial", "no. serie": "serial", "numero de serie": "serial", "serie": "serial",
            "ubicacion ": "ubicacion", "user": "usuario", "ip": "ip", "direccion ip": "ip"}.get(n, n)


def unir_hojas(contenido: bytes, nombre: str) -> pd.DataFrame:
    """Apila todas las hojas con datos en una sola tabla, con la columna 'Hoja' (por ejemplo, el tipo de activo).
    Las columnas con el mismo nombre (sin tildes ni mayúsculas) se juntan."""
    partes, nombres = [], {}
    for hoja, filas in _filas_crudas(contenido, nombre).items():
        if _contiene(hoja, NO_DATOS):
            continue
        df = _tabla(filas)
        if df.empty or df.shape[1] < 2:
            continue
        ren = {}
        for c in df.columns:
            k = _nombre_comun(c)
            nombres.setdefault(k, str(c).strip().capitalize() if str(c).isupper() and len(str(c).strip()) > 4 else str(c).strip())
            ren[c] = nombres[k]
        df = df.loc[:, ~pd.Index([ren[c] for c in df.columns]).duplicated()].rename(columns=ren)
        partes.append(df.assign(Hoja=hoja))
    if not partes:
        return pd.DataFrame()
    t = pd.concat(partes, ignore_index=True, sort=False)
    return t[["Hoja"] + [c for c in t.columns if c != "Hoja"]]


def leer_archivo(contenido: bytes, nombre: str, hoja: str | None = None) -> pd.DataFrame:
    """Lee CSV (detecta separador y codificación) o Excel. En Excel usa la hoja indicada, o la que tenga más datos;
    detecta la fila de títulos aunque haya filas de título o notas encima; con hoja=TODAS une todas las hojas."""
    if _es_excel(nombre):
        if hoja == TODAS:
            return unir_hojas(contenido, nombre)
        crudas = _filas_crudas(contenido, nombre)
        if hoja is None or hoja not in crudas:
            mejores = listar_hojas(contenido, nombre)
            hoja = mejores[0]["hoja"] if mejores else next(iter(crudas))
        return _tabla(crudas[hoja])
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
    n = sin_tildes(str(nombre).lower())
    palabras = set(re.findall(r"[a-z0-9/]+", n))
    # pistas cortas (id, ip, rt, mac) solo cuentan como palabra completa; las largas, como parte del nombre
    return any((sin_tildes(p) in palabras) if len(p) <= 3 else (sin_tildes(p) in n) for p in pistas)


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
        if pct_pii > 0.5 or (_contiene(col, PISTAS_PERSONAL) and unicos > 5 and not _contiene(col, ("area", "área", "tipo") + NO_PERSONAL)):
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
        # Identificador (la proporción de únicos se mide sobre las celdas llenas)
        n_llenas = max(len(no_nulos), 1)
        if _contiene(col, PISTAS_ID) and unicos / n_llenas > 0.8:
            roles[col] = "id"
            continue
        # Medida numérica
        num = a_numero(muestra)
        if num.notna().mean() >= 0.9:
            entero = bool((num.dropna() % 1 == 0).all())
            largo_num = num.dropna().abs().astype(float).map(lambda x: len(str(int(x))) if x == x else 0).median() if entero else 0
            es_id = entero and not _contiene(col, PISTAS_MEDIDA) and (unicos / n_llenas > 0.98 or largo_num >= 9)
            roles[col] = "id" if es_id else "medida"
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
    medidas = [c for c in medidas if _contiene(c, PISTAS_MEDIDA)] or [c for c in medidas if roles.get(c) == "medida" and fechas]
    medidas.sort(key=lambda c: (not _contiene(c, PISTAS_MEDIDA), -float(a_numero(df[c]).abs().sum() or 0)))
    cats = [c for c, r in roles.items() if r == "categoria"]
    cats.sort(key=lambda c: (0 if _contiene(c, ("categor", "hoja")) else 1 if _contiene(c, PISTAS_CATEGORIA) else 2,
                             (df[c].isna() | df[c].astype(str).eq("Sin dato")).mean() > 0.5, abs(df[c].nunique() - 8)))
    return {"fecha": fechas[0] if fechas else None,
            "medida": medidas[0] if medidas else None,   # None = contar registros
            "categorias": cats}
