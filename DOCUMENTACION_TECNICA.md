# Documentación técnica · Insights Pymes

Versión MVP · diciembre de 2026 · Autor: Brandon Tauta

## 1. Arquitectura

```
Usuario (navegador)
   │  sube Excel/CSV
   ▼
app.py (Streamlit) ──► motor/perfilado.py   lectura + rol de cada columna
                   ──► motor/calidad.py     diagnóstico + limpieza + anonimización
                   ──► motor/analisis.py    KPIs, Pareto, cambios, días atípicos
                   ──► motor/pronostico.py  regresión estacional + backtesting
                   ──► motor/insights.py    hallazgos en español (+ IA opcional)
                   ──► motor/semanal.py     resumen semanal y alertas por umbral
                   ──► motor/graficos.py    gráficas Plotly
                   ──► motor/informe.py     informe HTML completo

GitHub Actions
   ├─ pruebas.yml          corre tests/ en cada cambio (Python 3.11 y 3.12)
   └─ informe_semanal.yml  cada lunes 7:00 a. m.: generar_informe.py → informes/ (+ correo opcional)

Streamlit Community Cloud: publica app.py desde la rama main (se actualiza sola con cada cambio).
```

El motor no depende de Streamlit: los mismos módulos los usan la app, el informe automático y las pruebas.

## 2. Flujo de datos

1. **Lectura** (`perfilado.leer_archivo`): Excel (primera hoja) o CSV. Detecta el separador (`,` `;` tab `|`) y la codificación (UTF-8 o latin-1).
2. **Roles** (`perfilado.detectar_roles`): cada columna recibe un rol según su nombre y su contenido.
   - **personal:** más del 50 % de los valores son correos, o el nombre de la columna es típico (nombre, correo, teléfono).
   - **fecha:** el 80 % o más de los valores se leen como fecha.
   - **id:** nombre típico de identificador y más del 90 % de valores únicos.
   - **medida:** el 90 % o más de los valores son numéricos.
   - **categoría:** pocos valores distintos (≤ 60 o ≤ 5 % de las filas) y textos cortos.
   - **texto:** todo lo demás.
3. **Limpieza** (`calidad.limpiar`):
   - Quita duplicados exactos.
   - Convierte fechas y números (formato colombiano `$ 1.234.567,5` y formato inglés).
   - Unifica variantes de una categoría (sin tildes, mayúsculas ni plural): cada grupo toma la forma escrita más frecuente.
   - Reemplaza los datos personales por un código SHA-256 (`P-xxxxxxxx`) y oculta correos, celulares y cédulas en los textos libres.
   - Descarta las filas sin fecha válida.
4. **Análisis:** serie diaria (suma de la medida o conteo de filas), KPIs y comparación de las últimas 4 semanas con las 4 anteriores, Pareto (corte al 80 %), cambios por categoría (mínimo 30 filas y 3 % de peso) y días atípicos (desvío robusto frente a la mediana del mismo día de la semana en ±3 semanas).
5. **Pronóstico** (`pronostico.pronosticar`):
   - Modelo: `log(1+y) ~ día de la semana + mes (si hay ≥ 395 días) + quincena + festivo`. Los festivos de Colombia 2024–2027 se tratan como domingo.
   - Validación: backtesting en hasta 4 ventanas de 28 días contra un modelo ingenuo (repite la última semana); gana el de menor MAPE.
   - Salida: pronóstico de 28 días con un intervalo del 95 %. Se marca como «confiable» si el MAPE es ≤ 15 %.
   - Requiere 84 días o más de historia.
6. **Alertas** (`semanal.resumir`):
   - Base: última semana completa (lunes a domingo) contra el promedio de las 4 anteriores.
   - Umbrales por defecto: caída total del 15 %, subida del 25 %, caída por categoría del 20 % y 5 % de vacíos.
   - No alerta sobre categorías o días con menos de 10 registros por semana.

## 3. Decisiones de diseño

| Decisión | Motivo |
|---|---|
| Sin tendencia lineal en el pronóstico | Con menos de 2 años de historia, la tendencia se confunde con el efecto del mes. En el piloto disparó el error al 30,9 % en una ventana. |
| Reglas para los hallazgos, IA solo opcional | Costo cero, resultados reproducibles y sin enviar datos de la empresa a terceros. |
| Procesamiento en memoria, sin base de datos | MVP sin costos de infraestructura; menor riesgo de privacidad. |
| Streamlit + Python | Reutiliza el código del piloto; se publica gratis con un enlace. |

## 4. Pruebas

Las pruebas están en `tests/test_motor.py`: 26 casos con pytest, que verifican los criterios del Plan de Calidad (duplicados, completitud, cero datos personales, MAPE ≤ 12 %) y la robustez de lectura. Se ejecutan con `python -m pytest -v` y en GitHub Actions con cada cambio.

## 5. Operación

- **Publicar un cambio:** subir los archivos al repositorio. Streamlit Cloud redespliega solo en unos 2 minutos.
- **Agregar una empresa al informe semanal:** agregar una entrada en `informes_config.json` con su archivo en el repositorio.
- **Activar el envío por correo:** en GitHub › Settings › Secrets and variables › Actions, crear `SMTP_SERVIDOR` (por ejemplo `smtp.gmail.com`), `SMTP_USUARIO` y `SMTP_CLAVE` (para Gmail, una contraseña de aplicación). Luego poner los correos en `destinatarios`.
- **Activar el resumen con IA:** secreto `ANTHROPIC_API_KEY` en Streamlit Cloud.

## 6. Limitaciones conocidas

- Solo archivos con forma de tabla y la primera hoja del Excel.
- Pronóstico diario agregado. No hay pronóstico por sede o producto.
- Con una sola temporada alta en la historia (por ejemplo, un solo diciembre), su efecto se estima con poca evidencia.
- El intervalo del 95 % cubrió el 89 % de los días en el piloto: se comunica como rango orientativo.
- Los demos usan datos sintéticos (plan B del riesgo R01). Las métricas con datos reales pueden variar (riesgo R11).
