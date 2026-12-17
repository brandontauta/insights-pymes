"""Gráficas Plotly que comparten la app y el informe descargable."""
from __future__ import annotations

import pandas as pd
import plotly.graph_objects as go

from . import analisis
from .insights import num

AZUL, AZUL_CLARO, NARANJA, GRIS, TINTA = "#2a78d6", "#b7d3f6", "#eb6834", "#898781", "#1f1e1c"
PALETA = ["#2a78d6", "#eb6834", "#3a9b5c", "#8b5cc4", "#d1a20f", "#d4497b", "#1fa2a8", "#6b6a66"]


def _estilo(fig: go.Figure, titulo: str, alto: int = 360) -> go.Figure:
    fig.update_layout(title=dict(text=titulo, x=0, xanchor="left", font=dict(size=15, color=TINTA)),
                      height=alto, margin=dict(l=10, r=10, t=50, b=10), plot_bgcolor="white", paper_bgcolor="white",
                      font=dict(family="Inter, Arial, sans-serif", size=12, color="#52514e"),
                      legend=dict(orientation="h", y=1.02, x=1, xanchor="right", yanchor="bottom"),
                      hoverlabel=dict(bgcolor="white"), separators=",.")
    fig.update_xaxes(showgrid=False, linecolor="#c3c2b7")
    fig.update_yaxes(gridcolor="#ecebe6", zeroline=False, tickformat=",.0f")
    return fig


def tendencia(serie: pd.Series, etiqueta: str, freq: str, nombre_freq: str) -> go.Figure:
    s = serie.resample(freq).sum() if freq != "D" else serie
    if freq != "D" and len(s) > 2:
        s = s.iloc[1:-1]   # quita periodos incompletos en los extremos
    fig = go.Figure(go.Scatter(x=s.index, y=s.values, mode="lines", line=dict(color=AZUL, width=2.4),
                               fill="tozeroy", fillcolor="rgba(42,120,214,0.08)", name=etiqueta,
                               hovertemplate="%{x|%d/%m/%Y}<br>%{y:,.0f}<extra></extra>"))
    fig.update_xaxes(tickformat="%d/%m" if freq == "D" else "%m/%Y")
    return _estilo(fig, f"{etiqueta} por {nombre_freq}")


def por_dia_semana(serie: pd.Series, etiqueta: str) -> go.Figure:
    p = analisis.perfil_semanal(serie)
    top = p["promedio"].max()
    fig = go.Figure(go.Bar(x=p["dia"], y=p["promedio"], marker_color=[AZUL if v == top else AZUL_CLARO for v in p["promedio"]],
                           text=[num(v) for v in p["promedio"]], textposition="outside",
                           hovertemplate="%{x}: %{y:,.0f}<extra></extra>"))
    fig.update_yaxes(range=[0, top * 1.18])
    return _estilo(fig, f"{etiqueta}: promedio por día de la semana", 330)


def pareto(p: pd.DataFrame, categoria: str, etiqueta: str) -> go.Figure:
    p = p.head(15)
    fig = go.Figure()
    fig.add_bar(x=p["categoria"], y=p["valor"], marker_color=[AZUL if v else AZUL_CLARO for v in p["vital"]], name=etiqueta,
                hovertemplate="%{x}<br>%{y:,.0f}<extra></extra>")
    fig.add_scatter(x=p["categoria"], y=p["pct_acum"], yaxis="y2", mode="lines+markers", line=dict(color=NARANJA, width=2),
                    marker=dict(size=6), name="% acumulado", hovertemplate="%{y:.0f} %<extra></extra>")
    fig.update_layout(yaxis2=dict(overlaying="y", side="right", range=[0, 105], tickvals=[0, 20, 40, 60, 80, 100], ticktext=["0 %", "20 %", "40 %", "60 %", "80 %", "100 %"], showgrid=False),
                      shapes=[dict(type="line", xref="paper", x0=0, x1=1, yref="y2", y0=80, y1=80,
                                   line=dict(color=NARANJA, width=1, dash="dot"))])
    fig.update_layout(showlegend=False)
    n = int(p["vital"].sum())
    return _estilo(fig, f"Pareto por {categoria}: {n} concentran el {p.loc[p['vital'], 'pct'].sum():.0f} %".replace(".", ","), 380)


def por_categoria_en_el_tiempo(df: pd.DataFrame, fecha: str, categoria: str, medida: str | None, freq: str, etiqueta: str) -> go.Figure:
    v = analisis.valores(df, medida)
    top = v.groupby(df[categoria]).sum().nlargest(6).index
    cat = df[categoria].where(df[categoria].isin(top), "Otros")
    t = v.groupby([df[fecha].dt.to_period("M" if freq == "MS" else "W" if freq.startswith("W") else "D").dt.start_time, cat]).sum().unstack(fill_value=0)
    if len(t) > 2:
        t = t.iloc[1:-1]
    fig = go.Figure()
    for i, c in enumerate(t.columns):
        fig.add_scatter(x=t.index, y=t[c], mode="lines", stackgroup="uno", name=str(c),
                        line=dict(width=0.6, color=PALETA[i % len(PALETA)]), hovertemplate="%{x|%d/%m/%Y}<br>%{y:,.0f}<extra>" + str(c) + "</extra>")
    fig.update_xaxes(tickformat="%d/%m" if freq == "D" else "%m/%Y")
    _estilo(fig, f"{etiqueta} por {categoria} en el tiempo", 420)
    fig.update_layout(legend=dict(orientation="h", y=-0.12, x=0, xanchor="left", yanchor="top"), margin=dict(b=40))
    return fig


def pronostico(serie: pd.Series, pron: dict, etiqueta: str) -> go.Figure:
    h = serie.iloc[-84:]
    p = pron["pronostico"]
    fig = go.Figure()
    fig.add_scatter(x=h.index, y=h.values, mode="lines", line=dict(color=GRIS, width=1.6), name="Real")
    fig.add_scatter(x=list(p["fecha"]) + list(p["fecha"][::-1]), y=list(p["maximo"]) + list(p["minimo"][::-1]),
                    fill="toself", fillcolor="rgba(42,120,214,0.15)", line=dict(width=0), name="Rango probable (95 %)",
                    hoverinfo="skip")
    fig.add_scatter(x=p["fecha"], y=p["pronostico"], mode="lines", line=dict(color=AZUL, width=2.4), name="Pronóstico",
                    hovertemplate="%{x|%a %d/%m}<br>%{y:,.0f}<extra></extra>")
    fig.update_xaxes(tickformat="%d/%m")
    return _estilo(fig, f"{etiqueta}: últimos 3 meses y pronóstico de 4 semanas", 380)


def completitud(df: pd.DataFrame, max_columnas: int = 15) -> go.Figure:
    """Porcentaje de celdas llenas por columna (útil cuando el archivo no tiene fechas, como un inventario)."""
    pct = (df.notna().mean() * 100).sort_values().tail(max_columnas)
    fig = go.Figure(go.Bar(x=pct.values, y=[str(c)[:30] for c in pct.index], orientation="h",
                           marker_color=[AZUL if v >= 80 else NARANJA for v in pct.values],
                           hovertemplate="%{y}: %{x:.0f} % lleno<extra></extra>"))
    fig = _estilo(fig, "Qué tan completas están las columnas (% de celdas llenas)", max(260, 26 * len(pct) + 80))
    fig.update_xaxes(range=[0, 100], ticksuffix=" %", showgrid=True, gridcolor="#ecebe6")
    fig.update_yaxes(tickformat=None, gridcolor="white")
    return fig
