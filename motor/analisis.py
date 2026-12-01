"""Cálculos del dashboard: serie de tiempo, KPIs, Pareto y comparativos."""
from __future__ import annotations

import numpy as np
import pandas as pd

DIAS = ["Lun", "Mar", "Mié", "Jue", "Vie", "Sáb", "Dom"]


def valores(df: pd.DataFrame, medida: str | None) -> pd.Series:
    """La medida a sumar; si no hay medida, cada fila cuenta 1 (conteo de registros)."""
    return df[medida].fillna(0) if medida else pd.Series(1, index=df.index)


def serie_diaria(df: pd.DataFrame, fecha: str, medida: str | None) -> pd.Series:
    v = valores(df, medida)
    s = v.groupby(df[fecha].dt.normalize()).sum().sort_index()
    return s.asfreq("D", fill_value=0)


def granularidad(serie: pd.Series) -> tuple[str, str]:
    dias = (serie.index.max() - serie.index.min()).days
    if dias > 400:
        return "MS", "mes"
    if dias > 90:
        return "W-MON", "semana"
    return "D", "día"


def kpis(serie: pd.Series) -> dict:
    """Totales y comparación de las últimas 4 semanas contra las 4 anteriores."""
    k = {"total": float(serie.sum()), "promedio_dia": float(serie.mean()),
         "desde": serie.index.min(), "hasta": serie.index.max(), "dias": int(len(serie))}
    if len(serie) >= 56:
        ult, ant = serie.iloc[-28:].sum(), serie.iloc[-56:-28].sum()
        k["ultimas_4"] = float(ult)
        k["anteriores_4"] = float(ant)
        k["variacion_pct"] = float((ult / ant - 1) * 100) if ant else np.nan
    por_dia = serie.groupby(serie.index.dayofweek).mean()
    if len(por_dia) == 7 and por_dia.min() > 0:
        k["mejor_dia"] = DIAS[int(por_dia.idxmax())]
        k["peor_dia"] = DIAS[int(por_dia.idxmin())]
        k["ratio_mejor_peor"] = float(por_dia.max() / por_dia.min())
    return k


def perfil_semanal(serie: pd.Series) -> pd.DataFrame:
    p = serie.groupby(serie.index.dayofweek).mean()
    return pd.DataFrame({"dia": [DIAS[i] for i in p.index], "promedio": p.values})


def pareto(df: pd.DataFrame, categoria: str, medida: str | None) -> pd.DataFrame:
    v = valores(df, medida).groupby(df[categoria]).sum().sort_values(ascending=False)
    p = pd.DataFrame({"categoria": v.index.astype(str), "valor": v.values})
    total = p["valor"].sum()
    p["pct"] = p["valor"] / total * 100 if total else 0
    p["pct_acum"] = p["pct"].cumsum()
    corte = int((p["pct_acum"] < 80).sum()) + 1
    p["vital"] = np.arange(len(p)) < corte
    return p


def cambio_por_categoria(df: pd.DataFrame, fecha: str, categoria: str, medida: str | None, minimo_pct: float = 3) -> pd.DataFrame:
    """Variación de cada categoría: últimas 4 semanas vs. las 4 anteriores (solo categorías con peso)."""
    fin = df[fecha].max().normalize()
    v = valores(df, medida)
    ult = v[df[fecha] > fin - pd.Timedelta(days=28)].groupby(df[categoria]).sum()
    ant = v[(df[fecha] <= fin - pd.Timedelta(days=28)) & (df[fecha] > fin - pd.Timedelta(days=56))].groupby(df[categoria]).sum()
    ventana = df[fecha] > fin - pd.Timedelta(days=56)
    filas = df.loc[ventana, categoria].value_counts()
    t = pd.DataFrame({"ultimas_4": ult, "anteriores_4": ant}).fillna(0)
    t = t[(t["anteriores_4"] > 0) & (filas.reindex(t.index).fillna(0) >= 30)]   # evita conclusiones con pocos datos
    peso = t["ultimas_4"] / max(t["ultimas_4"].sum(), 1) * 100
    t = t[peso >= minimo_pct]
    t["variacion_pct"] = (t["ultimas_4"] / t["anteriores_4"] - 1) * 100
    return t.sort_values("variacion_pct")


def atipicos(serie: pd.Series, z: float = 3.0) -> pd.DataFrame:
    """Días muy por encima o por debajo de lo normal para su día de la semana."""
    if len(serie) < 28:
        return pd.DataFrame(columns=["fecha", "valor", "esperado", "desvio_pct"])
    # Lo "normal" = mediana del mismo día de la semana en las 3 semanas antes y después (respeta temporadas)
    base = serie.groupby(serie.index.dayofweek).transform(lambda x: x.rolling(7, center=True, min_periods=3).median())
    resid = serie - base
    mad = (resid - resid.median()).abs().median() * 1.4826 or resid.std()
    zs = resid / mad if mad else resid * 0
    out = pd.DataFrame({"fecha": serie.index, "valor": serie.values, "esperado": base.values, "z": zs.values})
    out = out[out["z"].abs() >= z].copy()
    out["desvio_pct"] = (out["valor"] / out["esperado"].replace(0, np.nan) - 1) * 100
    return out.reindex(out["z"].abs().sort_values(ascending=False).index).head(8)
