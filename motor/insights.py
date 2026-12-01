"""Insights en español: lo que un analista le diría al dueño del negocio.

1. Reglas (siempre funcionan, sin costo).
2. Resumen ejecutivo con IA (opcional): solo si hay una clave ANTHROPIC_API_KEY configurada.
   A la IA se le envían únicamente los resultados agregados, nunca la tabla con datos de la empresa.
"""
from __future__ import annotations

import json
import os

import numpy as np
import pandas as pd

from . import analisis, perfilado
from .pronostico import FESTIVOS

DIAS_LARGO = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


def num(x: float, dec: int = 0) -> str:
    """Formato colombiano: 1.234.567,8"""
    if x is None or (isinstance(x, float) and np.isnan(x)):
        return "—"
    s = f"{x:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def generar(df: pd.DataFrame, fecha: str | None, medida: str | None, categorias: list[str],
            diag: dict | None = None, pron: dict | None = None) -> list[dict]:
    ins = []
    dinero = perfilado.es_dinero(medida)
    unidad = medida.lower() if medida else "registros"

    def q(x):
        return f"$ {num(x)}" if dinero else f"{num(x)} {unidad}"

    que = f"«{medida}»" if medida else "registros"

    def add(tipo, titulo, texto, peso):
        ins.append({"tipo": tipo, "titulo": titulo, "texto": texto, "peso": peso})

    if fecha:
        serie = analisis.serie_diaria(df, fecha, medida)
        k = analisis.kpis(serie)
        if "variacion_pct" in k and not np.isnan(k["variacion_pct"]):
            v = k["variacion_pct"]
            dir_ = "subieron" if v > 0 else "bajaron"
            add("tendencia", f"Las últimas 4 semanas {dir_} {num(abs(v), 1)} %",
                f"Entre el {k['hasta'] - pd.Timedelta(days=27):%d/%m/%Y} y el {k['hasta']:%d/%m/%Y} se registraron "
                f"{q(k['ultimas_4'])}, frente a {q(k['anteriores_4'])} en las 4 semanas anteriores.",
                abs(v) + 5)
        if k.get("ratio_mejor_peor", 1) >= 1.3:
            mejor = DIAS_LARGO[analisis.DIAS.index(k["mejor_dia"])]
            peor = DIAS_LARGO[analisis.DIAS.index(k["peor_dia"])]
            add("patron", f"El {mejor} es el día más fuerte",
                f"En promedio, el {mejor} registra {num(k['ratio_mejor_peor'], 1)} veces lo del {peor} en {que}. "
                f"Conviene ajustar personal, inventario y promociones a ese patrón.",
                10 + k["ratio_mejor_peor"] * 3)
        at = analisis.atipicos(serie)
        if len(at):
            r = at.iloc[0]
            sentido = "por encima" if r["desvio_pct"] > 0 else "por debajo"
            n_fest = int(at["fecha"].isin(FESTIVOS).sum())
            nota_fest = (f" {n_fest} de los {len(at)} días atípicos fueron festivos: conviene planearlos aparte."
                         if n_fest >= 2 else " Ese día fue festivo." if r["fecha"] in FESTIVOS else "")
            otros = len(at) - 1
            add("alerta", f"Día atípico: {r['fecha']:%d/%m/%Y}",
                f"Ese día hubo {q(r['valor'])}, {num(abs(r['desvio_pct']))} % {sentido} de lo normal para "
                f"un {DIAS_LARGO[r['fecha'].dayofweek]}." + (f" Hay {otros} días atípicos más: revisa si fueron eventos, "
                                                               f"promociones o fallas de registro." if otros else "") + nota_fest, 12)
        for cat in categorias[:2]:
            cam = analisis.cambio_por_categoria(df, fecha, cat, medida)
            if len(cam) >= 2:
                sube, baja = cam.iloc[-1], cam.iloc[0]
                if sube["variacion_pct"] > 10:
                    add("categoria", f"{sube.name} crece {num(sube['variacion_pct'], 0)} % ({cat})",
                        f"Pasó de {q(sube['anteriores_4'])} a {q(sube['ultimas_4'])} al comparar las últimas 4 semanas "
                        f"con las 4 anteriores.", 8 + min(sube["variacion_pct"], 50) / 5)
                if baja["variacion_pct"] < -10:
                    add("categoria", f"{baja.name} cae {num(abs(baja['variacion_pct']), 0)} % ({cat})",
                        f"Pasó de {q(baja['anteriores_4'])} a {q(baja['ultimas_4'])} en las últimas 4 semanas. Vale la pena "
                        f"revisar la causa: inventario, precio, competencia o un cambio en el registro.",
                        9 + min(abs(baja["variacion_pct"]), 50) / 5)
    for cat in categorias[:2]:
        p = analisis.pareto(df, cat, medida)
        if 2 <= len(p) and p["vital"].sum() < len(p):
            n = int(p["vital"].sum())
            add("concentracion", f"{n} de {len(p)} valores de '{cat}' concentran el {num(p.loc[p['vital'], 'pct'].sum(), 0)} %",
                f"Los principales son {', '.join(p.loc[p['vital'], 'categoria'].head(4))}. Ahí está el mayor impacto: "
                f"cualquier mejora en esos {n} se nota en el total.", 11)
    if pron:
        pr = pron["pronostico"]
        tot = pr["pronostico"].sum()
        pico = pr.loc[pr["pronostico"].idxmax()]
        conf = "confiable" if pron["confiable"] else "orientativo (error alto; úsalo con cautela)"
        add("pronostico", f"Pronóstico para las próximas 4 semanas: {q(tot)}",
            f"El día de mayor demanda sería el {DIAS_LARGO[pico['fecha'].dayofweek]} {pico['fecha']:%d/%m/%Y}, con "
            f"unos {q(pico['pronostico'])}. Error medido en datos pasados: {num(pron['mape'][pron['modelo']], 1)} % — {conf}.",
            14)
    if diag:
        prob = [c for c in diag["por_columna"] if c["problema"]]
        if diag["duplicados"] or prob:
            add("calidad", "La calidad de los datos se puede mejorar",
                f"Se encontraron {diag['duplicados']} filas duplicadas y {len(prob)} columnas con problemas "
                f"(vacíos, valores mal escritos o datos personales). La plataforma los corrigió para este análisis, "
                f"pero conviene arreglarlos en el sistema de origen.", 6)
    return sorted(ins, key=lambda d: -d["peso"])


def resumen_ia(insights: list[dict], contexto: str, api_key: str | None = None) -> str | None:
    """Resumen ejecutivo con Claude. Devuelve None si no hay clave o si falla (la app sigue con las reglas)."""
    api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
    if not api_key:
        return None
    try:
        import anthropic
        cliente = anthropic.Anthropic(api_key=api_key)
        hallazgos = json.dumps([{"titulo": i["titulo"], "detalle": i["texto"]} for i in insights], ensure_ascii=False)
        msg = cliente.messages.create(
            model="claude-sonnet-5-5", max_tokens=700,
            messages=[{"role": "user", "content":
                       f"Eres analista de datos de una pyme colombiana. Contexto: {contexto}.\n"
                       f"Hallazgos calculados (no inventes cifras distintas):\n{hallazgos}\n\n"
                       "Escribe un resumen ejecutivo en español para el gerente: 1 párrafo de situación y 3 recomendaciones "
                       "concretas en viñetas. Máximo 180 palabras. Sin tecnicismos."}])
        return msg.content[0].text
    except Exception:
        return None
