# Coste de la memoria sencilla con datos sintéticos

> **Todos los datos de esta medición son sintéticos.** No se ha leído telemetría real ni se ha tocado el test. No demuestra que esto funcione a bordo de un satélite.

**Fecha:** 2026-12-28 (22:56 UTC) · **Procesador:** AMD64 Family 25 Model 80 Stepping 0, AuthenticAMD · **Python:** 3.12.16 · **NumPy:** 2.5.5 · **Carga:** portátil ocupado por otros agentes durante la medición; los tiempos son pesimistas y ruidosos.

Se midió con datos sintéticos del tamaño real: 58 canales cada 30 s y 47 canales cada 18 s. Se describió un aviso (9 h de señal más 7 días de referencia, ya en memoria) y se decidió con `NearestMemory` (100, 1.000 y 10.000 casos; umbral 0,5, con contraste, sin filtro `usual`). En cada operación se hicieron 10 llamadas de calentamiento y 200 repeticiones medidas con `time.perf_counter`; se da la mediana y el percentil 95. Los vectores son `float64` y sus bytes se calcularon con `nbytes`. El pico es el máximo de `tracemalloc` durante **una** operación, con los casos ya construidos: `tracemalloc` no cuenta todo el proceso (ni la rejilla ya cargada, ni objetos de Python como claves o etiquetas, ni bibliotecas nativas).

| Canales / paso | Operación | Casos | Mediana (ms) | p95 (ms) | Bytes por vector | Bytes de vectores en total | Pico `tracemalloc` (B) |
|---|---|---:|---:|---:|---:|---:|---:|
| 58 / 30 s | describir | — | 10,27 | 17,93 | 1.392 | — | 449.260 |
| 58 / 30 s | decidir | 100 | 0,089 | 0,163 | 1.392 | 139.200 | 345.696 |
| 58 / 30 s | decidir | 1.000 | 1,360 | 1,605 | 1.392 | 1.392.000 | 2.851.296 |
| 58 / 30 s | decidir | 10.000 | 13,681 | 15,991 | 1.392 | 13.920.000 | 28.001.088 |
| 47 / 18 s | describir | — | 11,25 | 13,82 | 1.128 | — | 742.706 |
| 47 / 18 s | decidir | 100 | 0,087 | 0,110 | 1.128 | 112.800 | 292.896 |
| 47 / 18 s | decidir | 1.000 | 1,257 | 1,735 | 1.128 | 1.128.000 | 2.323.296 |
| 47 / 18 s | decidir | 10.000 | 12,779 | 15,560 | 1.128 | 11.280.000 | 22.721.088 |

En describir, «bytes por vector» es el tamaño del único vector producido; no hay casos guardados. El percentil 95 de 30 s sale mayor que el de 18 s aunque su rejilla es más pequeña; puede deberse a la carga del portátil, pero no se ha comprobado.

**Qué crece con los casos y qué no.** Describir un aviso no depende del número de casos guardados: depende de canales, paso, ventana y referencia (y su pico de temporales es pequeño). En cambio, los vectores guardados crecen linealmente con los casos: 1.392 B por caso con 58 canales y 1.128 B con 47 (tres números `float64` por canal). La decisión también crece con los casos porque cada llamada apila todos los ejemplos y calcula sus distancias: de 100 a 10.000 casos, la mediana pasa de ~0,09 ms a ~13 ms y el pico de temporales de ~0,3 MB a ~23–28 MB. No incluye el resto del proceso ni la rejilla. Solo los valores de esa rejilla (177 h en `float32`) ocupan, por cálculo, 4,9 MB con 58 canales cada 30 s (21.240 filas) y 6,7 MB con 47 cada 18 s (35.400 filas).

**Qué faltaría comprobar antes de hablar de a bordo.** Un procesador de satélite es otra cosa: habría que medir en el hardware de vuelo real (arquitectura, frecuencia y RAM limitadas), con el proceso completo (rejilla en memoria, detector, sistema operativo y persistencia), comprobar que Python/NumPy/pandas existen o portar el código, probar telemetría real con huecos y canales variables, y verificar el margen de tiempo real. TSPulse no se ha medido aquí.

Repetir cuando el equipo esté libre (escribe el CSV `docs/resultados/coste-memoria.csv`):

```
uv run python docs/resultados/coste_memoria.py --note "equipo libre"
```
