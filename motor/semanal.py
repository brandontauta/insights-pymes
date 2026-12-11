"""Resumen semanal y alertas (WBS 4.3).

Compara la última semana completa (lunes a domingo) con el promedio de las 4 semanas anteriores
y dispara alertas con umbrales que la empresa puede ajustar.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import numpy as np
import pandas as pd

from . import analisis, perfilado
from .insights import num
from .pronostico import FESTIVOS

DIAS_LARGO = ["lunes", "martes", "miércoles", "jueves", "viernes", "sábado", "domingo"]


@dataclass
class Umbrales:
    caida_total_pct: float = 15.0        # alerta si la semana cae más que esto vs. el promedio de las 4 anteriores
    subida_total_pct: float = 25.0       # aviso si sube más que esto (posible evento o error de registro)
    caida_categoria_pct: float = 20.0    # alerta por categoría
    min_registros_semana: int = 10       # no alertar categorías o días con pocos registros por semana
    vacios_pct: float = 5.0              # alerta de calidad


@dataclass
class Resumen:
    desde: pd.Timestamp
    hasta: pd.Timestamp
    total: float
    promedio_4: float
    variacion_pct: float
    semana_anterior: float
    mejor_dia: tuple
    alertas: list = field(default_factory=list)
    top: pd.DataFrame | None = None
    proxima_semana: float | None = None


def ultima_semana_completa(df: pd.DataFrame, fecha: str) -> tuple[pd.Timestamp, pd.Timestamp] | None:
    fin = df[fecha].max().normalize()
    domingo = fin - pd.Timedelta(days=(fin.dayofweek + 1) % 7)   # último domingo con datos
    lunes = domingo - pd.Timedelta(days=6)
    if lunes < df[fecha].min().normalize() + pd.Timedelta(days=28):
        return None
    return lunes, domingo


def resumir(df: pd.DataFrame, fecha: str, medida: str | None, categorias: list[str],
            umbrales: Umbrales | None = None, pron: dict | None = None) -> Resumen | None:
    u = umbrales or Umbrales()
    rango = ultima_semana_completa(df, fecha)
    if rango is None:
        return None
    lunes, domingo = rango
    serie = analisis.serie_diaria(df, fecha, medida)
    semanas = [serie[lunes - pd.Timedelta(days=7 * k): domingo - pd.Timedelta(days=7 * k)].sum() for k in range(0, 5)]
    actual, previas = semanas[0], semanas[1:]
    prom = float(np.mean(previas))
    var = (actual / prom - 1) * 100 if prom else np.nan
    sem = serie[lunes:domingo]
    mejor = sem.idxmax()
    dinero = perfilado.es_dinero(medida)
    unidad = medida.lower() if medida else "registros"

    def q(x):
        return f"$ {num(x)}" if dinero else f"{num(x)} {unidad}"

    alertas = []

    def alerta(nivel, titulo, detalle):
        alertas.append({"nivel": nivel, "titulo": titulo, "detalle": detalle})

    if not np.isnan(var):
        if var <= -u.caida_total_pct:
            alerta("alta", f"La semana cayó {num(abs(var), 1)} %",
                   f"Del {lunes:%d/%m} al {domingo:%d/%m} hubo {q(actual)}, frente a un promedio de {q(prom)} en las 4 semanas anteriores.")
        elif var >= u.subida_total_pct:
            alerta("media", f"La semana subió {num(var, 1)} %",
                   f"Hubo {q(actual)} frente a un promedio de {q(prom)}. Confirma si fue un evento o promoción, o un error de registro.")
    # días atípicos de la semana
    base = serie.groupby(serie.index.dayofweek).transform(lambda x: x.rolling(7, center=True, min_periods=3).median())
    for d in sem.index:
        b = base.get(d)
        if b and b > 0 and (medida or b >= u.min_registros_semana):
            desvio = (serie[d] / b - 1) * 100
            if abs(desvio) >= 35:
                fest = " (festivo)" if d in FESTIVOS else ""
                alerta("media", f"{DIAS_LARGO[d.dayofweek].capitalize()} {d:%d/%m}{fest}: {num(desvio, 0)} % frente a lo normal",
                       f"Se registraron {q(serie[d])} cuando lo normal para ese día es cerca de {q(b)}.")
    # categorías que caen
    top = None
    v = analisis.valores(df, medida)
    for k, cat in enumerate(categorias[:3]):
        en_sem = (df[fecha] >= lunes) & (df[fecha] < domingo + pd.Timedelta(days=1))
        antes = (df[fecha] >= lunes - pd.Timedelta(days=28)) & (df[fecha] < lunes)
        act = v[en_sem].groupby(df.loc[en_sem, cat]).sum()
        ant = v[antes].groupby(df.loc[antes, cat]).sum() / 4
        n = df.loc[en_sem | antes, cat].value_counts()
        t = pd.DataFrame({"semana": act, "promedio_4": ant}).fillna(0)
        t["variacion_pct"] = np.where(t["promedio_4"] > 0, (t["semana"] / t["promedio_4"].replace(0, np.nan) - 1) * 100, np.nan)
        if k == 0:
            top = t.sort_values("semana", ascending=False).head(8)
            top.index.name = cat
        malas = t[(t["variacion_pct"] <= -u.caida_categoria_pct) & (n.reindex(t.index).fillna(0) / 5 >= u.min_registros_semana)]
        for nombre, r in malas.sort_values("variacion_pct").head(3).iterrows():
            alerta("alta" if r["variacion_pct"] <= -2 * u.caida_categoria_pct else "media",
                   f"{nombre} ({cat}) cayó {num(abs(r['variacion_pct']), 0)} %",
                   f"Esta semana: {q(r['semana'])}; promedio de las 4 anteriores: {q(r['promedio_4'])}.")
    # calidad de la semana
    vacios = df.loc[(df[fecha] >= lunes) & (df[fecha] <= domingo + pd.Timedelta(days=1))].isna().mean() * 100
    for col, p in vacios.items():
        if p >= u.vacios_pct:
            alerta("media", f"Datos incompletos en '{col}' ({num(p, 1)} % vacíos)", "Revisa el registro en el sistema de origen esta semana.")
    prox = None
    if pron is not None:
        prox = float(pron["pronostico"]["pronostico"].head(7).sum())
    orden = {"alta": 0, "media": 1}
    alertas.sort(key=lambda a: orden[a["nivel"]])
    return Resumen(lunes, domingo, float(actual), prom, float(var), float(previas[0]),
                   (DIAS_LARGO[mejor.dayofweek], float(sem.max())), alertas, top, prox)


def informe_html(empresa: str, r: Resumen, medida: str | None) -> str:
    """Informe semanal corto, pensado para correo o WhatsApp (sin gráficas pesadas)."""
    import html
    dinero = perfilado.es_dinero(medida)
    q = (lambda x: f"$ {num(x)}") if dinero else (lambda x: num(x))
    etiqueta = medida or "Registros"
    color = "#c0392b" if r.variacion_pct <= -5 else "#2e7d32" if r.variacion_pct >= 5 else "#52514e"
    al = "".join(f"<li class='{a['nivel']}'><b>{'🔴' if a['nivel'] == 'alta' else '🟠'} {html.escape(a['titulo'])}</b><br>{html.escape(a['detalle'])}</li>"
                 for a in r.alertas) or "<li>✅ Sin alertas esta semana.</li>"
    filas = ""
    if r.top is not None:
        for nombre, f in r.top.iterrows():
            v = f["variacion_pct"]
            filas += (f"<tr><td>{html.escape(str(nombre))}</td><td class='n'>{q(f['semana'])}</td><td class='n'>{q(f['promedio_4'])}</td>"
                      f"<td class='n'>{'—' if pd.isna(v) else ('+' if v >= 0 else '') + num(v, 0) + ' %'}</td></tr>")
        filas = (f"<h2>Por {html.escape(r.top.index.name)}</h2><table><tr><th>{html.escape(r.top.index.name)}</th><th>Esta semana</th>"
                 f"<th>Promedio 4 sem.</th><th>Variación</th></tr>{filas}</table>")
    prox = f"<p>🔮 <b>Próxima semana (pronóstico):</b> {q(r.proxima_semana)}</p>" if r.proxima_semana else ""
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Informe semanal · {html.escape(empresa)}</title><style>
body{{font-family:Inter,Arial,sans-serif;color:#1f1e1c;max-width:720px;margin:0 auto;padding:24px 16px}}h1{{color:#1c5cab;font-size:22px;margin:0}}
h2{{color:#1c5cab;font-size:16px;margin-top:26px}}.sub{{color:#6b6a66;margin:4px 0 18px}}.kpis{{display:flex;gap:10px;flex-wrap:wrap}}
.kpi{{flex:1;min-width:150px;border:1px solid #e1e0d9;border-radius:10px;padding:12px}}.k{{font-size:12px;color:#6b6a66}}.v{{font-size:22px;font-weight:700}}
ul{{padding-left:0;list-style:none}}li{{background:#fdf4ef;border-left:4px solid #eb6834;border-radius:6px;padding:8px 12px;margin:8px 0}}
li.alta{{background:#fdeeee;border-left-color:#c0392b}}table{{border-collapse:collapse;width:100%;font-size:13px}}th{{background:#1c5cab;color:#fff;text-align:left;padding:6px 8px}}
td{{border-bottom:1px solid #e1e0d9;padding:6px 8px}}td.n{{text-align:right;white-space:nowrap}}.pie{{color:#898781;font-size:12px;margin-top:30px}}</style></head><body>
<h1>Informe semanal · {html.escape(empresa)}</h1>
<p class="sub">{html.escape(etiqueta)} · semana del {r.desde:%d/%m/%Y} al {r.hasta:%d/%m/%Y}</p>
<div class="kpis"><div class="kpi"><div class="k">Esta semana</div><div class="v">{q(r.total)}</div></div>
<div class="kpi"><div class="k">vs. promedio 4 semanas</div><div class="v" style="color:{color}">{'+' if r.variacion_pct >= 0 else ''}{num(r.variacion_pct, 1)} %</div></div>
<div class="kpi"><div class="k">Mejor día</div><div class="v">{r.mejor_dia[0].capitalize()}</div></div></div>
<h2>Alertas ({len(r.alertas)})</h2><ul>{al}</ul>{prox}{filas}
<p class="pie">Generado automáticamente por Insights Pymes. Las alertas usan umbrales ajustables; confírmalas con el equipo antes de actuar.</p>
</body></html>"""
