# Protocolo de Mission2: ¿sirve la memoria en otro satélite?

> Son datos de **entrenamiento** de Mission2, no del test, que empieza el 2001-10-01. Este documento se guarda antes del código y antes de pasar ningún detector o memoria por esa telemetría.

**La idea.** Mission1 ya la hemos mirado dos veces. Mission2 no. Si una memoria fijada en Mission1 funciona en Mission2 sin tocar nada, es una prueba de que generaliza. Es lo que pedía el diseño (sección 7).

## Qué se ha mirado ya de Mission2
Solo lo anterior a 2001-10-01, y nada de detectores ni memorias:

- **Etiquetas:** cuántos eventos hay, cuándo, cuánto duran, de qué clase son y cuántos canales tocan.
- **Telemetría:** cada cuánto llegan las muestras, si hay cortes o huecos, y el rango y la dispersión de cada canal.

El repositorio contiene además cifras publicadas de otros detectores en el test de Mission2. No se han usado para nada de lo que sigue.

| Antes del test, canales objetivo | Mission1 | Mission2 |
|---|---:|---:|
| Averías | 63 | 25 |
| Raros | 42 | 257 |
| Raros de una clase ya vista | 34 de 42 | 239 de 257 |
| Clases con averías y raros a la vez | 2 | 0 |
| Duración mediana, raros / averías | 4 h 30 min / 4 h 3 min | 1 h 6 min / 1 h 1 min |
| Canales medianos, raros / averías | 12 / 3 | 19 / 5 |

En Mission2, 4 averías son de clase «unknown» y una sola clase, la 19, tiene 108 de los 257 raros.

## Comparación principal
**La memoria transferida de Mission1, con SMED, hueco 1 h y espera 6 h, sin elegir nada en Mission2.** Es la memoria con contraste, histórico y aprendizaje.

### Qué memoria se transfiere
Lo decide solo la [segunda ronda en Mission1](descriptor-v2-protocolo.md), con esta regla:

1. Si F cumple allí sus tres criterios en su comparación principal, se transfiere **F** con la referencia y el umbral que la regla de siempre haya elegido para hueco 1 h y espera 6 h.
2. En cualquier otro caso (falla, no es evaluable o ninguna configuración es elegible), se transfiere **A**, tal como quedó en la primera ronda: referencia de 7 días y umbral 0,5.

El contraste va siempre puesto. **Antes de ejecutar SMED en Mission2 se anota al final de este documento, en un commit, qué memoria sale y con qué umbral.**

### Qué se considera éxito
El criterio del diseño, sin cambios. Para poder juzgar, SMED tiene que avisar sin memoria de al menos 10 averías y 10 raros conocidos. Entonces la memoria tiene que cumplir las tres:

- evitar al menos la mitad de los raros conocidos avisados;
- perder como mucho 1 avería;
- que menos del 5 % de los silencios al azar la igualen.

## Ventanas
Se cuentan semestres hacia atrás desde el inicio del test. Lo que sobra al principio, tres meses, es el calentamiento.

| Ventana | Averías | Raros | Raros conocidos | Conocidos sin solape con averías | Historia previa: averías / raros |
|---|---:|---:|---:|---:|---:|
| 2000-04-01 a 2000-10-01 | 17 | 86 | 78 | 77 | 2 / 57 |
| 2000-10-01 a 2001-04-01 | 6 | 59 | 57 | 54 | 19 / 143 |
| 2001-04-01 a 2001-10-01 | 0 | 55 | 54 | 54 | 25 / 202 |
| **Total** | **23** | **200** | **189** | **185** | |

**Por qué bastan tres meses.** Mission2 da una muestra cada 18 s: son unas 437.000 por canal. Medio año de Mission1 da 173.000 en un canal de 90 s y 526.000 en uno de 30 s. Además, la memoria empieza ya con 57 raros vistos.

También se miró, solo con las etiquetas, empezar en julio como en Mission1. Quedarían 11 averías y SMED tendría que avisar de 10 para poder juzgar. Es un motivo de tamaño de muestra, no de resultados.

Ningún evento cruza el borde entre dos ventanas. Con semestres naturales no sería así: id_633 está abierto el 2001-01-01 e id_154 el 2001-07-01.

## Qué cambia respecto a Mission1
**Solo la rejilla: 18 s en lugar de 30 s.** Los 47 canales tienen una muestra cada 18 s, sin cortes de más de 2 min 10 s ni valores vacíos. Con 30 s se perderían 2 de cada 5. La regla vale para las dos misiones: *la rejilla usa el ritmo del canal más rápido*. En Mission1 eso da los 30 s de siempre. También es el paso oficial del benchmark para Mission2.

**Lo demás se transfiere tal cual**, aunque algunas cosas encajen peor. Adaptarlas sería ajustar Mission2:

- **Referencia de 7 días.** En Mission2 los eventos son mucho más seguidos: en los 7 días anteriores a cada uno ya han terminado 3 de mediana. «Lo normal» incluirá restos de otros eventos.
- **Espera de 6 h y ventana de 9 h.** El evento típico dura 1 h, así que la decisión llega cuando ya ha terminado y el evento ocupa una novena parte de la ventana.
- **SMED** cuenta muestras, no horas. Sus 100 muestras son 30 min aquí, frente a 50 min o 2 h 30 min en Mission1. Se dejan sus parámetros publicados y `--max-gap 1h`.
- **Momentos tranquilos de F.** Quedan al menos 221 de 300 en todas las ventanas. El mínimo es 100.
- **Canales 25 a 28.** Sus valores son del orden de 10⁻¹¹. No hace falta tratarlos aparte: el descriptor y GlobalSTD dividen por la escala de cada canal, y SMED aprende un umbral por canal con cálculos de 64 bits.

No cambian los umbrales, el máximo del 10 % al elegir, los ejemplos históricos ni los controles.

## Comparaciones secundarias
Se enseñan todas y ninguna puede sustituir a la principal.

| Qué | Cuántas |
|---|---:|
| Transferidas: la configuración elegida en Mission1 para cada pareja, con A y con F, y con SMED y GlobalSTD | 16, incluida la principal |
| Elegidas dentro de Mission2 con la misma rejilla y la misma regla, con A y con F | 16, tras probar 128 configuraciones |

Las transferidas se ejecutan y se guardan **antes** que la elección dentro de Mission2. Igual que en Mission1, solo se elige entre las configuraciones con contraste, 64 de las 128, y las demás se enseñan. La comparación entre ambas dirá cuánto se pierde por no adaptar. Las elegidas dentro son optimistas, igual que en Mission1.

**Si una pareja secundaria no tiene configuración elegible en Mission1,** porque todas pierden más del 10 % de las averías, esa memoria no se transfiere para esa pareja. Se escribe «sin configuración elegible», no se sustituye por otra y se dice cuántas comparaciones quedan de las 16. Lo mismo vale para la elección dentro de Mission2. No es lo mismo que fallar: no se ha medido.

Se dará también el resultado por clase, porque la 19 puede decidir el total ella sola.

## Qué esperamos, escrito antes de mirar
- **Evitará una parte mayor de repeticiones que en Mission1,** seguramente más de la mitad. Hay muchos más ejemplos y las mismas clases vuelven cada pocos días.
- **Lo más probable es que falle por perder más de 1 avería.** 17 de las 23 caen en la primera ventana, cuando la memoria solo conoce 2 averías anteriores y el contraste apenas tiene con qué comparar. Además, las averías mueven pocos canales, que es donde ya falló en Mission1.
- **Que ninguna clase mezcle averías y raros no ayuda directamente:** la memoria no ve las clases. En Mission1 las averías perdidas tampoco eran de la clase del raro que las calló.

## Qué concluiremos

Depende de qué memoria se transfirió de verdad. **Si F no cumple en Mission1, Mission2 prueba A, y un éxito allí es de A, no de F.**

| F en Mission1 | Se transfiere | La transferida en Mission2 | Conclusión |
|---|---|---|---|
| Cumple | F | Cumple | F generaliza en entrenamiento. Se propone congelarla para el test. |
| Cumple | F | Falla | El resultado de F en Mission1 no se transfiere. No se presenta como un método general, y se dice que en Mission1 ya se habían visto los casos. |
| Falla | A | Cumple | A sirve en un satélite con mucha repetición, no en general: en Mission1 no llegó. No dice nada bueno de F. No rescata a Mission1, que es el resultado principal del diseño, y no se cambia el criterio. |
| Falla | A | Falla | Ni A ni F sirven con este descriptor. Se publica así. |
| No evaluable | A | Cumple o falla | Lo mismo sobre A. De F no se concluye nada: no se pudo juzgar. |
| Sin configuración elegible | A | Cumple o falla | Lo mismo sobre A. De F se dice que ninguna configuración respetó el máximo del 10 %. |
| Cualquiera | F o A | No evaluable | No se concluye nada sobre Mission2. Se dan los recuentos y no se cambian las ventanas. |

La otra memoria también se mide en Mission2, pero es secundaria: no puede cambiar la conclusión.

En ningún caso se prueban después otras ventanas, umbrales o detectores en Mission2 para mejorar el resultado. Desde la primera ejecución, Mission2 también estará vista.

## Límites
- **23 averías son pocas.** Perder 1 de 23 sería compatible con perder hasta un 19 % de verdad, y perder 0 de 23, con un 12 %. Son límites superiores unilaterales exactos al 95 %. El denominador real será el número de averías que SMED avise sin memoria, 23 o menos, así que los límites reales serán iguales o peores. Se calcularán con él.
- **La última ventana no tiene averías.** Solo mide repeticiones.
- **Se juntan tres ventanas** con historias muy distintas: 3, 9 y 15 meses.
- **El operador simulado es casi perfecto,** como en Mission1.
- **Alguna muestra anotada cuenta como normal.** La rejilla repite la última medida, pero la máscara solo tapa los puntos que caen dentro de la anotación. Una muestra anotada entre dos puntos pasa al siguiente sin tapar. En Mission1, 108 de 1.878 intervalos no contienen ningún punto de la rejilla; en Mission2, 46 de 4.758. El efecto en las escalas de Mission2 no se ha calculado. En Mission1 llega al 17,9 % en un canal (el 75, en el corte de 2000-07-01) y al 5,9 % en el de 2005-01-01; la mediana cambia menos de un 0,001 %. **No se cambia ahora**, para no mover A, F y Mission2 a mitad del experimento. Se decidió antes de leer ningún resultado de F. Después habrá un análisis de sensibilidad aparte, que no sustituye a ninguna comparación principal.

## Cómo se ejecuta
En este orden. Nada de esto se ha lanzado todavía.

1. Rellenar «Memoria transferida» y guardarlo en un commit.
2. SMED, una vez por ventana (`START` y `END` son sus bordes):
   ```
   uv run --locked --project tools/smed python tools/smed/run_smed.py --mission mission2 \
     --channels-dir data/mission2/channels --labels data/mission2/labels.csv \
     --channels $(awk -F, '$5=="YES"{print $1}' data/mission2/channels.csv) \
     --max-gap 1h --warmup-start 2000-01-01 --score-start START --score-end END \
     --out data/mission2/smed/START_END.parquet
   ```
3. Las cuatro mediciones, cada una en su carpeta. Se empieza por la memoria transferida, y cada una se conserva entera antes de lanzar la siguiente. El programa se niega a escribir en una carpeta con archivos.

   | Orden | Medición | Carpeta | Opciones |
   |---|---|---|---|
   | 1.º o 2.º | A, transferida | `data/m2-a-transferida` | `--configs ...` |
   | 1.º o 2.º | F, transferida | `data/m2-f-transferida` | `--focus --configs ...` |
   | 3.º | A, elegida dentro | `data/m2-a-elegida` | |
   | 4.º | F, elegida dentro | `data/m2-f-elegida` | `--focus` |

   ```
   uv run python -m esa_audit.training --mission mission2 --out CARPETA OPCIONES
   ```
   `--configs` recibe las elegidas en Mission1, una por pareja y siempre con contraste. Las tablas y las figuras dicen `transferred` o `chosen`.

**Coste,** cronometrado por piezas con señales **sintéticas** del tamaño de Mission2. Un solo proceso:

| Paso | Tiempo | Memoria |
|---|---:|---:|
| SMED, 47 canales y tres ventanas | unos 20 min | 0,6 GB |
| Parte fija de cada medición (rejilla, GlobalSTD, descriptores del histórico) | unos 2 min | en torno a 1,2 GB, estimado |
| Por cada 1.000 avisos de una pareja, con A y la rejilla completa | hasta 1,6 min | |
| Lo mismo con F | hasta 6 min | |

El número de avisos no se sabe hasta ejecutar los detectores. Si GlobalSTD avisara tanto como en Mission1 (unos 20.000 sumando parejas), serían como mucho 35 min con A y 2 h con F. En Mission1 esta misma cuenta da el doble de lo que se tardó de verdad.

## Memoria transferida
*Anotada el 2026-12-27, antes de pasar ningún detector o memoria por Mission2.*

**Se transfiere A, porque F no cumple en Mission1.** En su comparación principal (SMED, hueco 1 h y espera 6 h) evita 11 de 25 repeticiones, y hacían falta 13. Pierde 4 de 48 averías, y el máximo era 1. Sí gana al azar: 0 de 2.000. Es la medición del commit `87d1d5f`, y el director obtuvo los mismos recuentos y averías con código propio.

**Comparación principal:** `gap1h-wait6h-ref168h-t0.5-contrast` con la memoria A.

| Pareja | A (commit `6025c62`) | F (commit `87d1d5f`) |
|---|---|---|
| hueco 1 h, espera 1 h | `gap1h-wait1h-ref168h-t0.25-contrast` | `gap1h-wait1h-ref168h-t1-contrast` |
| hueco 1 h, espera 6 h | `gap1h-wait6h-ref168h-t0.5-contrast` | `gap1h-wait6h-ref168h-t1-contrast` |
| hueco 6 h, espera 1 h | `gap6h-wait1h-ref168h-t0.5-contrast` | `gap6h-wait1h-ref168h-t1-contrast` |
| hueco 6 h, espera 6 h | `gap6h-wait6h-ref168h-t0.5-contrast` | `gap6h-wait6h-ref168h-t1-contrast` |

Las ocho son elegibles, así que quedan las 16 comparaciones transferidas. Las de F son todas secundarias.

## Cambios del protocolo
**2026-12-27, tras la revisión de la segunda ronda de Mission1.** Aún no se había ejecutado nada en Mission2. La memoria transferida y las elegidas dentro llevan siempre contraste, y las máscaras solo usan eventos ya terminados, como en el protocolo de Mission1.

**2026-12-27, tras la revisión independiente de Astra.** Aún no se había ejecutado nada en Mission2 y nadie había leído los resultados de F. La regla que decide qué memoria se transfiere no cambia.

1. Cuatro carpetas de salida y su orden. Antes no se decía y una medición podía pisar otra.
2. Qué pasa con una pareja sin configuración elegible.
3. La tabla de conclusiones dice qué memoria se transfirió y separa «falla», «no evaluable» y «sin configuración elegible».
4. Los límites del 12 % y el 19 % se describen bien, y se avisa de que el denominador real puede ser menor.
5. Se añade el límite de la máscara.

**2026-12-27, tras la última revisión de Astra.** SMED ya se estaba ejecutando en Mission2, pero nadie había abierto sus alarmas ni medido ninguna memoria.

7. **Redondeo en el límite.** Astra construyó dos casos en los que una diferencia en el decimal 16 decide si se calla: una distancia un paso por encima del umbral y un canal un paso por encima de su límite. No se pasa a aritmética exacta: el umbral es un número redondo elegido a mano, y nada real depende de su decimal 16. A cambio, cada medición cuenta sus decisiones a menos de 10⁻¹² de cualquiera de esos límites. Si no hay ninguna, el redondeo no ha podido cambiar nada. Si hay alguna, se resuelven esas decisiones con aritmética exacta y se dan los dos resultados.
