"""Informe HTML autocontenido (se abre en cualquier navegador y se puede imprimir como PDF)."""
from __future__ import annotations

import html
from datetime import datetime

from .insights import num

ICONO = {"tendencia": "📈", "patron": "📅", "alerta": "⚠️", "categoria": "🏷️", "concentracion": "🎯",
         "pronostico": "🔮", "calidad": "🧹"}


def generar(empresa: str, kpis: dict, insights: list[dict], figuras: list, log_limpieza: list[str],
            resumen_ia: str | None, etiqueta: str, es_dinero: bool) -> str:
    q = (lambda x: f"$ {num(x)}") if es_dinero else num
    tarjetas = [("Total del periodo", q(kpis["total"])), ("Promedio por día", q(kpis["promedio_dia"]))]
    if "variacion_pct" in kpis:
        tarjetas.append(("Últimas 4 semanas vs. anteriores", f"{'+' if kpis['variacion_pct'] >= 0 else ''}{num(kpis['variacion_pct'], 1)} %"))
    if "mejor_dia" in kpis:
        tarjetas.append(("Día más fuerte", kpis["mejor_dia"]))
    t_html = "".join(f"<div class='kpi'><div class='k'>{html.escape(a)}</div><div class='v'>{html.escape(b)}</div></div>" for a, b in tarjetas)
    i_html = "".join(f"<div class='ins'><b>{ICONO.get(i['tipo'], '•')} {html.escape(i['titulo'])}</b><p>{html.escape(i['texto'])}</p></div>"
                     for i in insights)
    f_html = "".join(f.to_html(full_html=False, include_plotlyjs="cdn" if k == 0 else False, config={"displaylogo": False})
                     for k, f in enumerate(figuras))
    ia = f"<h2>Resumen ejecutivo</h2><div class='ia'>{html.escape(resumen_ia).replace(chr(10), '<br>')}</div>" if resumen_ia else ""
    log = "".join(f"<li>{html.escape(x)}</li>" for x in log_limpieza)
    return f"""<!doctype html><html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Informe de datos · {html.escape(empresa)}</title>
<style>body{{font-family:Inter,Arial,sans-serif;color:#1f1e1c;max-width:1000px;margin:0 auto;padding:28px 18px;background:#fff}}
h1{{color:#1c5cab;margin:0 0 4px}}h2{{color:#1c5cab;margin-top:34px;border-bottom:2px solid #e3edf9;padding-bottom:6px}}
.sub{{color:#6b6a66;margin:0 0 20px}}.kpis{{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:12px}}
.kpi{{border:1px solid #e1e0d9;border-radius:10px;padding:14px}}.k{{font-size:13px;color:#6b6a66}}.v{{font-size:24px;font-weight:700;margin-top:4px}}
.ins{{border-left:4px solid #2a78d6;background:#f5f8fd;border-radius:6px;padding:10px 14px;margin:10px 0}}.ins p{{margin:6px 0 0}}
.ia{{background:#fff8e6;border-radius:8px;padding:14px;line-height:1.5}}li{{margin:4px 0}}.pie{{color:#898781;font-size:12px;margin-top:40px}}
@media print{{.ins{{break-inside:avoid}}}}</style></head><body>
<h1>Informe de datos · {html.escape(empresa)}</h1>
<p class="sub">{html.escape(etiqueta)} · del {kpis['desde']:%d/%m/%Y} al {kpis['hasta']:%d/%m/%Y} · generado el {datetime.now():%d/%m/%Y %H:%M}</p>
<div class="kpis">{t_html}</div>{ia}
<h2>Hallazgos principales</h2>{i_html}
<h2>Gráficas</h2>{f_html}
<h2>Calidad de los datos</h2><ul>{log}</ul>
<p class="pie">Generado con Insights Pymes · Los hallazgos son automáticos: confírmalos con quien conoce la operación antes de tomar decisiones.</p>
</body></html>"""
