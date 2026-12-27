# ¿Hasta cuándo repetir una medida?

Mission1 full, solo entrenamiento, 58 canales. **Propongo dejar de repetir cuando la edad de la última medida supere diez ritmos del canal.** En ese instante la celda pasa a `NaN`. Basta mirar el reloj y la última muestra. La decisión sigue abierta.

El límite va de 5 minutos a 2 h 30 min. Respeta los canales lentos, aunque permite arrastrar un valor antiguo durante esas 2 h 30 min. **Alternativa sencilla: una hora fija.** Acorta esa espera en los canales de 15 min, pero permite repetir hasta 120 veces una medida de un canal de 30 s. Ninguna opción se eligió por avisos o aciertos de un detector.

![Descriptores que cambian frente al relleno ilimitado](cortes.svg)

## Cuánto silencio hay

Como punto de partida tomo el factor diez de [Brancato et al.](https://doi.org/10.1016/j.ast.2026.113957). Adapto su mediana de toda la misión. En enero de 2000, antes del primer evento estudiado, redondeo los intervalos al segundo y doy a cada uno tantos votos como segundos dura. Uso la mediana de esos votos, con un mínimo de 30 s por la rejilla. En el canal 74 enero da 3 s y el entrenamiento completo da 30 s.

Así las ráfagas pesan por el tiempo que ocupan. En cada canal del 64 al 66 la mediana simple de entrenamiento es 3 s. Con intervalos redondeados, 1 190 663 superarían 30 s. La mediana ponderada es 180 s y solo 9 superan 1 800 s. Hay intervalos de unos 157 s, pero ese ritmo no domina en ningún canal con esta medida.

Cada fila da cifras **por canal**. Un corte es todo el intervalo entre dos muestras separadas por más de diez ritmos, excluidas las muestras. La fracción divide la suma de esas duraciones por el tiempo entre primera y última lectura. Todo en segundos, redondeado al entero. El p99 interpola entre observaciones y con tan pocos cortes se acerca al máximo.

| Canales | Ritmo | Cortes | Mediana | p99 | Máximo | Segundos en cortes / observados |
|---|---:|---:|---:|---:|---:|---:|
| 12–40 | 90 | 4 | 2655 | 20820 | 21330 | 27630/220924773 |
| 41–46 | 30 | 14 | 600 | 18622 | 21270 | 28913/220924773 |
| 47–49 | 30 | 8 | 810 | 20071 | 21270 | 29250/220924773 |
| 50–52 | 90 | 3 | 4140 | 20986 | 21330 | 26460/220924683 |
| 57–60 | 30 | 8 | 810 | 20071 | 21270 | 29280/220924773 |
| 61–63 | 900 | 6 | 69242 | 157065 | 159672 | 479319/220923513 |
| 64–66 | 180 | 9 | 19155 | 69816 | 71262 | 224928/220924593 |
| 70 | 30 | 9 | 51039 | 154446 | 158562 | 477729/220924773 |
| 71 | 30 | 9 | 51039 | 154449 | 158562 | 477729/220924773 |
| 72 | 30 | 9 | 51039 | 154446 | 158562 | 477759/220924773 |
| 73, 75 | 30 | 9 | 51069 | 154446 | 158562 | 477729/220924773 |
| 74 | 30 | 9 | 51039 | 154449 | 158562 | 477759/220924773 |
| 76 | 30 | 9 | 51039 | 154449 | 158562 | 477759/220924743 |

El máximo son **44 h 21 min 12 s**. Al unir cortes solapados quedan 9 tramos (133,85 h). Nunca hay un solo canal en corte. Dentro de la unión hay 8 tramos con los 58 a la vez (7,03 h). Un corte largo puede contener varios tramos simultáneos.

## ¿Coinciden con las etiquetas?

Solo 4/9 tramos de la unión tocan alguna etiqueta `Communication Gap`, y 3/4 IDs de esa categoría tocan la unión. Para los 58 a la vez son 1/8 tramos y 1/4 IDs. Es coincidencia temporal, sin exigir el mismo canal.

Cada columna cuenta cada ID una vez. Uso el inicio más temprano y el fin más tardío del manifiesto. Las horas previas excluyen el inicio. La última columna reúne las 24 h previas y el evento sin sumar dos veces.

| Canales en corte | Evento | 4 h antes | 24 h antes | Durante | En algún momento |
|---|---|---:|---:|---:|---:|
| Alguno | Avería | 5/63 | 5/63 | 5/63 | 5/63 |
| Alguno | Raro | 0/42 | 0/42 | 0/42 | 0/42 |
| Todos | Avería | 0/63 | 0/63 | 1/63 | 1/63 |
| Todos | Raro | 0/42 | 0/42 | 0/42 | 0/42 |

## Qué cambia en el descriptor

Tomo una foto por ID una hora después del inicio, con las 2 h recientes frente a las 24 h anteriores, como en la demo. Mantengo fija la desviación típica de la rejilla de enero (1 si es constante). Mido la distancia entre el descriptor limitado y el original del mismo evento, la raíz de la media de las diferencias al cuadrado en sus 174 componentes. Cero significa que nada cambió.

| Límite | Cambian cerca de cortes | Distancia mediana / máxima en esos cinco | Incompletos al inicio + 1 h | Incompletos justo antes de volver los datos |
|---|---:|---:|---:|---:|
| Sin límite | 0/5 | 0 / 0 | 0/105 | 0/9 |
| 5 × ritmo | 5/5 | 0,08261 / 0,09102 | 0/105 | 6/9 |
| 10 × ritmo | 5/5 | 0,07310 / 0,07955 | 0/105 | 6/9 |
| 10 min | 5/5 | 0,06586 / 0,07140 | 0/105 | 6/9 |
| 1 h | 3/5 | 0,00030 / 0,00074 | 0/105 | 6/9 |
| 6 h | 0/5 | 0 / 0 | 0/105 | 5/9 |

Con 10 min cambian también 46/100 eventos alejados de cortes. Los canales 61–63 tardan normalmente 15 min entre medidas. El descriptor ignora celdas vacías, pero si un canal pierde toda la referencia o toda la ventana reciente, la memoria siempre emite y no aprende ese ejemplo. La última columna prueba ese riesgo al final de cada uno de los nueve tramos, elegido a posteriori. No mide avisos reales.

## Reproducir

```sh
uv sync --locked
uv run python docs/investigacion/cortes.py data/mission1
```

El script hace dos pasadas de un canal cada vez, ambas con filtro PyArrow `timestamp < 2007-01-01`. Primero localiza cortes y después lee valores para las fotos. No modifica la rejilla de GlobalSTD ni el parámetro `--max-gap` de SMED, que corta tramos de aviso en la última muestra previa al hueco.
