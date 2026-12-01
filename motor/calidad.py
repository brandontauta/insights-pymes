"""Diagnóstico de calidad y limpieza automática de una tabla."""
from __future__ import annotations

import hashlib

import pandas as pd

from .perfilado import RE_CORREO, RE_DOCUMENTO, RE_TELEFONO, a_fecha, a_numero, sin_tildes


def _clave_categoria(v: str) -> str:
    """Clave para unir variantes mal escritas: 'IMPRESORAS', 'impresora ' e 'Impresoras' son la misma."""
    k = sin_tildes(str(v)).lower().strip()
    k = " ".join(k.split())
    return k[:-1] if k.endswith("s") else k


def diagnosticar(df: pd.DataFrame, roles: dict[str, str]) -> dict:
    """Mide los problemas antes de limpiar. No modifica la tabla."""
    filas = len(df)
    diag = {"filas": filas, "columnas": df.shape[1],
            "duplicados": int(df.duplicated().sum()),
            "completitud_pct": round(float(df.notna().mean().mean() * 100), 1),
            "por_columna": []}
    for col, rol in roles.items():
        s = df[col]
        fila = {"columna": col, "rol": rol, "vacios": int(s.isna().sum()),
                "vacios_pct": round(float(s.isna().mean() * 100), 1), "problema": ""}
        if rol == "fecha":
            malas = int((a_fecha(s).isna() & s.notna()).sum())
            if malas:
                fila["problema"] = f"{malas} fechas no válidas"
        elif rol == "medida":
            num = a_numero(s)
            malas = int((num.isna() & s.notna()).sum())
            neg = int((num < 0).sum())
            ceros = int((num == 0).sum())
            partes = []
            if malas:
                partes.append(f"{malas} valores no numéricos")
            if neg:
                partes.append(f"{neg} negativos")
            if ceros and ceros / max(filas, 1) < 0.05:
                partes.append(f"{ceros} ceros (posibles fallas de registro)")
            fila["problema"] = "; ".join(partes)
        elif rol == "categoria":
            vals = s.dropna().astype(str)
            variantes = vals.groupby(vals.map(_clave_categoria)).nunique()
            n_var = int((variantes > 1).sum())
            if n_var:
                fila["problema"] = f"{n_var} categorías escritas de varias formas"
        elif rol in ("texto", "personal"):
            t = s.dropna().astype(str)
            pii = int((t.str.contains(RE_CORREO.pattern, regex=True) | t.str.contains(RE_TELEFONO.pattern, regex=True)
                       | t.str.contains(RE_DOCUMENTO.pattern, regex=True)).sum())
            if rol == "personal":
                fila["problema"] = "datos personales: se anonimizan"
            elif pii:
                fila["problema"] = f"{pii} registros con datos personales en el texto"
        diag["por_columna"].append(fila)
    return diag


def limpiar(df: pd.DataFrame, roles: dict[str, str], fecha: str | None) -> tuple[pd.DataFrame, list[str]]:
    """Devuelve la tabla limpia y la bitácora de lo que se hizo."""
    log = []
    d = df.copy()
    n0 = len(d)
    d = d.drop_duplicates()
    if n0 - len(d):
        log.append(f"Se eliminaron {n0 - len(d):,} filas duplicadas.".replace(",", "."))
    for col, rol in roles.items():
        if rol == "ignorar":
            d = d.drop(columns=col)
        elif rol == "fecha":
            d[col] = a_fecha(d[col])
        elif rol == "medida":
            antes = d[col].isna().sum()
            d[col] = a_numero(d[col])
            nuevos = int(d[col].isna().sum() - antes)
            if nuevos:
                log.append(f"'{col}': {nuevos} valores no numéricos quedaron vacíos.")
        elif rol == "categoria":
            s = d[col].astype("string").str.strip()
            s = s.str.replace(r"\s+", " ", regex=True)
            clave = s.map(lambda v: _clave_categoria(v) if pd.notna(v) else v)
            # cada variante toma la forma escrita más frecuente
            forma = s.groupby(clave).agg(lambda x: x.value_counts().index[0])
            nueva = clave.map(forma)
            cambios = int((nueva != s).fillna(False).sum())
            vacios = int(nueva.isna().sum())
            d[col] = nueva.fillna("Sin dato")
            if cambios:
                log.append(f"'{col}': {cambios} valores mal escritos se unificaron.")
            if vacios:
                log.append(f"'{col}': {vacios} vacíos se marcaron como 'Sin dato'.")
        elif rol == "personal":
            d[col] = d[col].map(lambda v: "P-" + hashlib.sha256(str(v).encode()).hexdigest()[:8] if pd.notna(v) else v)
            log.append(f"'{col}': datos personales reemplazados por un código anónimo.")
        elif rol == "texto":
            t = d[col].astype("string")
            enmascarado = (t.str.replace(RE_CORREO.pattern, "[correo]", regex=True)
                            .str.replace(RE_TELEFONO.pattern, "[teléfono]", regex=True)
                            .str.replace(RE_DOCUMENTO.pattern, "[documento]", regex=True))
            cambios = int((enmascarado != t).fillna(False).sum())
            d[col] = enmascarado
            if cambios:
                log.append(f"'{col}': se ocultaron datos personales en {cambios} textos.")
    if fecha and fecha in d:
        sin_fecha = int(d[fecha].isna().sum())
        if sin_fecha:
            d = d[d[fecha].notna()]
            log.append(f"Se descartaron {sin_fecha} filas sin fecha válida en '{fecha}'.")
    if not log:
        log.append("No se encontraron problemas que corregir.")
    return d.reset_index(drop=True), log
