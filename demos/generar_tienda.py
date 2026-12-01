"""Genera el demo 'Minimercado La Esquina' (empresa ficticia): ventas diarias por sede y categoría.

Trae errores a propósito, como los de una pyme real: filas duplicadas, categorías mal escritas,
valores con formato de pesos, devoluciones negativas, celdas vacías y fechas en formato dd/mm/aaaa.
Uso: python demos/generar_tienda.py
"""
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

rng = np.random.default_rng(7)
SEDES = {"Sede Centro": 1.0, "Sede Norte": 0.75, "Sede Chía": 0.55}
CATS = {  # categoría: (venta diaria base COP, ticket promedio, tendencia anual)
    "Lácteos": (620_000, 9_500, 0.02), "Bebidas": (780_000, 7_800, 0.06), "Aseo": (410_000, 14_000, -0.04),
    "Snacks": (350_000, 5_200, 0.10), "Panadería": (290_000, 4_300, 0.03), "Frutas y verduras": (520_000, 11_000, 0.01),
    "Licores": (450_000, 38_000, 0.08), "Carnes": (690_000, 27_000, -0.12)}
DIA = [0.85, 0.82, 0.88, 0.92, 1.12, 1.38, 1.05]
MES = {1: 0.88, 2: 0.9, 3: 0.95, 4: 0.97, 5: 1.0, 6: 1.04, 7: 1.02, 8: 0.98, 9: 0.96, 10: 1.0, 11: 1.05, 12: 1.32}
PAGO = ["Efectivo", "Tarjeta débito", "Tarjeta crédito", "Nequi", "Daviplata"]
INI, FIN = date(2024, 12, 1), date(2026, 11, 29)

filas = []
d = INI
while d <= FIN:
    t = (d - INI).days / 365
    for sede, ps in SEDES.items():
        for cat, (base, ticket, tend) in CATS.items():
            v = base * ps * DIA[d.weekday()] * MES[d.month] * (1 + tend * t)
            if d.day in (15, 16, 30, 31, 1):
                v *= 1.08
            if cat == "Licores" and d.weekday() in (4, 5):
                v *= 1.35
            if cat == "Carnes" and d >= date(2026, 11, 2):           # cae: abrió una carnicería cerca (historia del demo)
                v *= 0.72
            if sede == "Sede Chía" and date(2026, 3, 9) <= d <= date(2026, 3, 11):   # corte de energía
                v *= 0.1
            v *= rng.normal(1, 0.09)
            unidades = max(1, int(v / ticket * rng.normal(1, 0.05)))
            filas.append({"Fecha": d.strftime("%d/%m/%Y"), "Sede": sede, "Categoría": cat,
                          "Medio de pago principal": rng.choice(PAGO, p=[0.34, 0.22, 0.14, 0.2, 0.1]),
                          "Unidades": unidades, "Valor venta": round(v, -2)})
    d += timedelta(days=1)
df = pd.DataFrame(filas)
# --- errores típicos
idx = df.sample(frac=0.03, random_state=1).index
df.loc[idx, "Categoría"] = df.loc[idx, "Categoría"].str.upper()
idx = df.sample(frac=0.02, random_state=2).index
df.loc[idx, "Categoría"] = df.loc[idx, "Categoría"].str.lower() + " "
idx = df.sample(frac=0.01, random_state=3).index
df.loc[idx, "Sede"] = df.loc[idx, "Sede"].str.replace("Sede ", "sede ")
df["Valor venta"] = df["Valor venta"].astype(object)
idx = df.sample(frac=0.05, random_state=4).index
df.loc[idx, "Valor venta"] = df.loc[idx, "Valor venta"].map(lambda x: f"$ {x:,.0f}".replace(",", "."))
idx = df.sample(frac=0.004, random_state=5).index
df.loc[idx, "Valor venta"] = -df.loc[idx, "Valor venta"].map(lambda x: float(str(x).replace("$", "").replace(".", "")) * 0.1)
idx = df.sample(frac=0.006, random_state=6).index
df.loc[idx, "Valor venta"] = None
df = pd.concat([df, df.sample(frac=0.008, random_state=8)]).sort_index(kind="stable").reset_index(drop=True)
salida = Path(__file__).parent / "minimercado_la_esquina_ventas.csv"
df.to_csv(salida, index=False, sep=";", encoding="utf-8")
print(f"{len(df):,} filas → {salida}")
