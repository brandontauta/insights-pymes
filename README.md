# Insights Pymes — MVP

**"Tu departamento de datos externo."** Una pyme sube un Excel o CSV y la plataforma:

1. **Reconoce sola cada columna**: fecha, medida, categoría, identificador, texto o dato personal.
2. **Revisa y limpia los datos**: duplicados, vacíos, categorías mal escritas, formatos de pesos y fechas. Además anonimiza los datos personales (Ley 1581).
3. **Arma el dashboard**: tendencia, día de la semana, Pareto y evolución por categoría.
4. **Escribe los hallazgos en español**: qué subió, qué bajó, qué se concentra, qué días fueron atípicos.
5. **Pronostica las próximas 4 semanas**, validando el modelo con backtesting.
6. **Entrega un informe** descargable para el gerente.

Cliente piloto: **C.C. Fontanar** (afluencia y mesa de ayuda TI). Hay una segunda demo, **Minimercado La Esquina** (empresa ficticia), que muestra que la plataforma no está hecha a la medida de un solo cliente.

## Estructura

```
app.py                 pantallas (Streamlit)
motor/
  perfilado.py         lectura de archivos y detección del rol de cada columna
  calidad.py           diagnóstico y limpieza (incluye anonimización)
  analisis.py          KPIs, Pareto, cambios por categoría, días atípicos
  pronostico.py        regresión estacional + backtesting (modelo C del piloto)
  insights.py          hallazgos en español (reglas) + resumen con IA opcional
  graficos.py          gráficas Plotly
  informe.py           informe HTML descargable
  semanal.py           resumen semanal y alertas por umbral
generar_informe.py     informe semanal automático (lo corre GitHub Actions cada lunes)
informes_config.json   empresas, archivos y destinatarios del informe semanal
tests/                 pruebas automáticas (pytest)
.github/workflows/     pruebas en cada cambio + informe de los lunes
demos/                 datos de ejemplo (Fontanar y Minimercado La Esquina)
.streamlit/config.toml colores y límite de carga (50 MB)
DOCUMENTACION_TECNICA.md  arquitectura, decisiones y operación
```

Para correr las pruebas: `python -m pip install pytest` y luego `python -m pytest -v`.

## 1. Correr en tu PC (unos 5 minutos)

En PowerShell, dentro de esta carpeta:

```
python -m pip install -r requirements.txt
python -m streamlit run app.py
```

Funciona con Python 3.11 o superior. Se usa `python -m streamlit` porque en Windows el comando `streamlit` a secas a veces no se encuentra.

Se abre en el navegador en `http://localhost:8501`.

## 2. Publicarla gratis con un enlace (unos 30–45 minutos)

1. Crea una cuenta en **github.com** si no tienes una.
2. Crea un repositorio nuevo con **New repository**: nombre `insights-pymes`, tipo **Public**, y luego **Create repository**.
3. En el repositorio, entra a **Add file › Upload files** y arrastra **todo el contenido** de esta carpeta, incluidas las carpetas `motor`, `demos` y `.streamlit`. Termina con **Commit changes**.
   - Si `.streamlit` no sube porque Windows oculta las carpetas que empiezan con punto, no pasa nada: la app funciona igual, solo con los colores por defecto.
4. Entra a **share.streamlit.io** y elige **Continue with GitHub**.
5. **Create app › Deploy a public app from GitHub**, con estos datos:
   - Repository: `tu-usuario/insights-pymes`
   - Branch: `main`
   - Main file path: `app.py`
   - App URL: el nombre que quieras, por ejemplo `insights-pymes-brandon`

   Pulsa **Deploy**. La primera vez tarda unos 3 minutos.
6. Queda en `https://<nombre>.streamlit.app`. Ese es el enlace para la Wiki, el profesor y los compañeros.

**Ponerla dentro de la Wiki (Google Sites):** usa **Insertar › Incorporar › Por URL** y pega el enlace terminado en `?embed=true`. Por ejemplo: `https://insights-pymes-brandon.streamlit.app/?embed=true`.

> En el plan gratuito, la app "se duerme" si nadie la usa en unos días. Ábrela una vez antes de presentar y pulsa **"Yes, get this app back up"** si aparece.

## 3. Resumen ejecutivo con IA (opcional)

Sin configurar nada, los hallazgos salen de reglas y no tienen costo. Para que además la app escriba un resumen ejecutivo con IA:

1. Crea una clave en **console.anthropic.com**. Tiene costo por uso, de unos pocos centavos de dólar por informe.
2. En Streamlit Cloud, entra a tu app › **Settings › Secrets** y pega:
   ```
   ANTHROPIC_API_KEY = "tu-clave"
   ```

A la IA solo se le envían los hallazgos ya calculados (cifras agregadas). Nunca se le envía la tabla de la empresa.

## Alcance del MVP (y lo que queda para la fase 2)

| En el MVP | Fase 2 |
|---|---|
| Archivos Excel o CSV con forma de tabla | PDFs, bases de datos, conexión directa a ERP o POS (Siigo, Alegra…) |
| Detección automática de columnas, editable por el usuario | Plantillas de KPIs por industria |
| Limpieza y anonimización automáticas | Varias empresas, cada una con usuario y contraseña |
| Dashboard automático | Dashboards que arma el usuario |
| Hallazgos por reglas + resumen con IA opcional | Alertas por WhatsApp |
| Informe semanal automático con alertas (correo opcional) | Panel de alertas en tiempo real |
| Pronóstico de 4 semanas validado | Pronóstico por sede o producto |

**Privacidad:** los archivos se procesan en memoria y no se guardan en ningún servidor.
