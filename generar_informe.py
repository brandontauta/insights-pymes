"""Genera el informe semanal de cada empresa configurada (WBS 4.3: informe automático + alertas).

Lo ejecuta GitHub Actions cada lunes (ver .github/workflows/informe_semanal.yml), pero también se puede correr a mano:
    python generar_informe.py
Lee informes_config.json, guarda los informes en la carpeta informes/ y, si hay datos de correo configurados
(variables SMTP_SERVIDOR, SMTP_USUARIO, SMTP_CLAVE), envía cada informe a los destinatarios de esa empresa.
"""
from __future__ import annotations

import json
import os
import re
import smtplib
import sys
from datetime import datetime
from email.message import EmailMessage
from pathlib import Path

from motor import analisis, calidad, perfilado, pronostico, semanal

RAIZ = Path(__file__).parent
SALIDA = RAIZ / "informes"


def slug(texto: str) -> str:
    t = perfilado.sin_tildes(texto).lower()
    return re.sub(r"[^a-z0-9]+", "-", t).strip("-")


def procesar(cfg: dict) -> dict:
    ruta = RAIZ / cfg["archivo"]
    df_raw = perfilado.leer_archivo(ruta.read_bytes(), ruta.name)
    roles = perfilado.detectar_roles(df_raw)
    roles.update(cfg.get("roles", {}))
    s0 = perfilado.sugerir_principales(df_raw, roles)
    df, _ = calidad.limpiar(df_raw, roles, cfg.get("fecha") or s0["fecha"])
    sug = perfilado.sugerir_principales(df, {c: r for c, r in roles.items() if c in df.columns})
    fecha = cfg.get("fecha") or sug["fecha"]
    medida = cfg.get("medida", sug["medida"])
    cats = cfg.get("categorias") or sug["categorias"]
    pron = pronostico.pronosticar(analisis.serie_diaria(df, fecha, medida))
    umbrales = semanal.Umbrales(**cfg.get("umbrales", {}))
    r = semanal.resumir(df, fecha, medida, cats, umbrales, pron)
    if r is None:
        raise ValueError("No hay suficientes semanas de datos (mínimo 5).")
    html = semanal.informe_html(cfg["empresa"], r, medida)
    carpeta = SALIDA / slug(cfg["empresa"])
    carpeta.mkdir(parents=True, exist_ok=True)
    archivo = carpeta / f"semana_{r.desde:%Y-%m-%d}.html"
    archivo.write_text(html, encoding="utf-8")
    return {"empresa": cfg["empresa"], "archivo": archivo, "resumen": r, "html": html, "destinatarios": cfg.get("destinatarios", [])}


def enviar_correo(res: dict) -> bool:
    servidor, usuario, clave = (os.environ.get(k) for k in ("SMTP_SERVIDOR", "SMTP_USUARIO", "SMTP_CLAVE"))
    if not (servidor and usuario and clave and res["destinatarios"]):
        return False
    r = res["resumen"]
    msg = EmailMessage()
    altas = sum(a["nivel"] == "alta" for a in r.alertas)
    msg["Subject"] = (f"Informe semanal {res['empresa']} ({r.desde:%d/%m}–{r.hasta:%d/%m})"
                      + (f" · {altas} alerta(s) alta(s)" if altas else ""))
    msg["From"], msg["To"] = usuario, ", ".join(res["destinatarios"])
    msg.set_content("Tu cliente de correo no muestra HTML. Abre el adjunto.")
    msg.add_alternative(res["html"], subtype="html")
    with smtplib.SMTP_SSL(servidor, int(os.environ.get("SMTP_PUERTO", "465"))) as s:
        s.login(usuario, clave)
        s.send_message(msg)
    return True


def indice(resultados: list[dict]) -> None:
    filas = []
    for carpeta in sorted(p for p in SALIDA.iterdir() if p.is_dir()):
        for f in sorted(carpeta.glob("semana_*.html"), reverse=True):
            filas.append(f"<li><a href='{carpeta.name}/{f.name}'>{carpeta.name} · semana del {f.stem[7:]}</a></li>")
    (SALIDA / "index.html").write_text(
        "<!doctype html><meta charset='utf-8'><title>Informes semanales</title><body style='font-family:Arial;max-width:700px;margin:30px auto'>"
        f"<h1>Informes semanales · Insights Pymes</h1><p>Última generación: {datetime.now():%d/%m/%Y %H:%M}</p><ul>{''.join(filas)}</ul></body>",
        encoding="utf-8")


def main() -> int:
    config = json.loads((RAIZ / "informes_config.json").read_text(encoding="utf-8"))
    SALIDA.mkdir(exist_ok=True)
    resultados, errores = [], 0
    for cfg in config["empresas"]:
        try:
            res = procesar(cfg)
            enviado = enviar_correo(res)
            r = res["resumen"]
            print(f"✓ {res['empresa']}: semana {r.desde:%d/%m}–{r.hasta:%d/%m}, {len(r.alertas)} alerta(s)"
                  f"{', enviado por correo' if enviado else ''} → {res['archivo'].relative_to(RAIZ)}")
            resultados.append(res)
        except Exception as e:   # una empresa con error no detiene a las demás
            errores += 1
            print(f"✗ {cfg.get('empresa')}: {e}")
    indice(resultados)
    return 1 if errores and not resultados else 0


if __name__ == "__main__":
    sys.exit(main())
