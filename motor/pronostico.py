"""Pronóstico diario genérico (el modelo C del piloto Fontanar, sin supuestos del negocio).

log(1 + y) ~ día de la semana + mes (si hay más de un año) + quincena + festivos de Colombia.
Se valida con backtesting (4 ventanas de 4 semanas) contra un modelo ingenuo y se usa el mejor.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

# Festivos de Colombia 2024–2027 (Ley Emiliani incluida)
FESTIVOS = pd.to_datetime([
    "2024-01-01", "2024-01-08", "2024-03-25", "2024-03-28", "2024-03-29", "2024-05-01", "2024-05-13", "2024-06-03",
    "2024-06-10", "2024-07-01", "2024-07-20", "2024-08-07", "2024-08-19", "2024-10-14", "2024-11-04", "2024-11-11",
    "2024-12-08", "2024-12-25",
    "2025-01-01", "2025-01-06", "2025-03-24", "2025-04-17", "2025-04-18", "2025-05-01", "2025-06-02", "2025-06-23",
    "2025-06-30", "2025-07-20", "2025-08-07", "2025-08-18", "2025-10-13", "2025-11-03", "2025-11-17", "2025-12-08",
    "2025-12-25",
    "2026-01-01", "2026-01-12", "2026-03-23", "2026-04-02", "2026-04-03", "2026-05-01", "2026-05-18", "2026-06-08",
    "2026-06-15", "2026-06-29", "2026-07-20", "2026-08-07", "2026-08-17", "2026-10-12", "2026-11-02", "2026-11-16",
    "2026-12-08", "2026-12-25",
    "2027-01-01", "2027-01-11", "2027-03-22", "2027-03-25", "2027-03-26", "2027-05-01", "2027-05-10", "2027-05-31",
    "2027-06-07", "2027-07-05", "2027-07-20", "2027-08-07", "2027-08-16", "2027-10-18", "2027-11-01", "2027-11-15",
    "2027-12-08", "2027-12-25"])


def _X(idx: pd.DatetimeIndex, con_mes: bool) -> np.ndarray:
    festivo = idx.isin(FESTIVOS)
    dow = np.where(festivo, 6, idx.dayofweek)          # un festivo se comporta como domingo
    cols = [np.ones(len(idx))]
    cols += [(dow == d).astype(float) for d in range(1, 7)]
    if con_mes:
        cols += [(idx.month == m).astype(float) for m in range(2, 13)]
    cols += [np.isin(idx.day, [15, 16, 30, 31, 1]).astype(float), festivo.astype(float)]
    return np.column_stack(cols)


def _ajustar(y: pd.Series, con_mes: bool):
    X = _X(y.index, con_mes)
    beta, *_ = np.linalg.lstsq(X, np.log1p(y.values), rcond=None)
    sd = float((np.log1p(y.values) - X @ beta).std())
    return beta, sd


def _mape(real, pred):
    real = np.asarray(real, float)
    m = real > 0
    return float(np.mean(np.abs(real[m] - pred[m]) / real[m]) * 100) if m.any() else np.nan


def pronosticar(serie: pd.Series, dias: int = 28) -> dict | None:
    """Devuelve backtesting, modelo elegido y pronóstico; None si la historia es muy corta."""
    serie = serie.astype(float)
    if len(serie) < 84 or (serie > 0).mean() < 0.5:
        return None
    con_mes = (serie.index.max() - serie.index.min()).days >= 395
    ventanas = []
    n_v = min(4, (len(serie) - 56) // 28)
    for k in range(n_v, 0, -1):
        ini = len(serie) - 28 * k
        train, test = serie.iloc[:ini], serie.iloc[ini:ini + 28]
        naive = np.tile(train.iloc[-7:].values, 4)[:len(test)]
        beta, _ = _ajustar(train, con_mes)
        reg = np.expm1(_X(test.index, con_mes) @ beta)
        ventanas.append({"ventana": f"{test.index[0]:%d/%m/%y}–{test.index[-1]:%d/%m/%y}",
                         "ingenuo": _mape(test, naive), "regresion": _mape(test, reg)})
    bt = pd.DataFrame(ventanas)
    mape = {"ingenuo": float(bt["ingenuo"].mean()), "regresion": float(bt["regresion"].mean())}
    modelo = min(mape, key=mape.get)
    futuro = pd.date_range(serie.index.max() + pd.Timedelta(days=1), periods=dias)
    if modelo == "regresion":
        beta, sd = _ajustar(serie, con_mes)
        p = np.expm1(_X(futuro, con_mes) @ beta)
        lo, hi = np.expm1(np.log1p(p) - 1.96 * sd), np.expm1(np.log1p(p) + 1.96 * sd)
    else:
        p = np.tile(serie.iloc[-7:].values, dias // 7 + 1)[:dias]
        err = mape["ingenuo"] / 100
        lo, hi = p * (1 - 2 * err), p * (1 + 2 * err)
    pron = pd.DataFrame({"fecha": futuro, "pronostico": np.maximum(p, 0), "minimo": np.maximum(lo, 0), "maximo": hi})
    return {"backtesting": bt, "mape": mape, "modelo": modelo, "pronostico": pron,
            "usa_mes": con_mes, "confiable": mape[modelo] <= 15}
