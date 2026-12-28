# Avisos sin anotar · Diagnóstico en entrenamiento

**A igual número de avisos, ¿se conservan más averías usando la memoria o subiendo el umbral?**

Responder con el total de Mission1. Mostrar cada ventana como detalle y Mission2 por separado. **Ningún resultado autoriza a silenciar avisos.** Solo se ha autorizado preparar esta [propuesta](https://github.com/vicennpacheco/esa-adb-audit/issues/91). El test sigue cerrado.

## Lo que ya vimos

GlobalSTD a 5σ, hueco de 1 h y espera de 6 h. Con la memoria publicada (A), el operador no responde a los avisos sin anotar.

| Entrenamiento full | Sin anotar / avisos | Sin anotar con A | Averías avisadas a 5σ | Perdidas con A |
|---|---:|---:|---:|---:|
| [Mission1](entrenamiento-resumen.csv) | 6.571/7.244 | 3.760 | 35/53 | 3/35 |
| [Mission2](mission2-resumen.csv) | 699/936 | 694 | 9/23 | 0/9 |

Elegimos GlobalSTD por volumen. SMED solo da 16/135 sin anotar en Mission1. Ya vimos ambas misiones y probamos 64 configuraciones en Mission1. Podemos localizar daños, pero no demostrar seguridad. Incluso con averías independientes de igual riesgo, 0/35 pérdidas admite hasta unas 82/1.000 y 0/9 unas 283/1.000 (límite binomial unilateral con confianza 95/100).

## Qué cambia

Repetir las [cuatro ventanas de Mission1](entrenamiento-protocolo.md) y los [tres semestres de Mission2](mission2-protocolo.md), antes de 2007-01-01 y 2001-10-01 respectivamente. Ajustar el detector y reiniciar A con el pasado confirmado en cada ventana. Mantener histórico, aprendizaje, contraste, todos los canales, señal de 9 h, referencia de 7 días, umbral 0,5 y duración máxima de 24 h. Si las cifras anteriores difieren, parar y documentarlo.

A+ cambia solo `unannotated_is_normal=True`. El operador responde «normal» al emitir un aviso sin ninguna anotación. Solo influye en decisiones posteriores. Los silencios no reciben respuesta. **Puede faltar una etiqueta.** Aprender miles de casos como normales puede ocultar averías.

## Cómo comparar

En cada ventana ejecutar GlobalSTD sin memoria con 61 umbrales fijos de 5 a 20σ en pasos de 0,25. Reconstruir episodios y avisos para cada uno. Subir el umbral puede partir episodios y aumentar el recuento. Recorrer toda la rejilla y publicar la curva completa de avisos y averías conservadas.

Elegir el **menor umbral que emita tantos avisos como A+ o menos**, contando también los anotados. Se elige sin mirar etiquetas de evaluación, pero viendo el volumen de toda la ventana. Esa ventaja favorece al control y solo sirve para comparar a posteriori. Publicar la diferencia de volumen. Si ningún nivel cumple en alguna ventana, dejar sin resolver el total y mostrar las curvas.

Contar cuántas averías de las 35 avisadas a 5σ en Mission1 (9 en Mission2) conserva cada método, una vez por ID. A igual volumen gana quien conserva más. Si conservan igual número, gana quien avisa menos. A+ puede ganar así frente a otros controles. El umbral elegido nunca emite más que A+. Si ambas cifras coinciden, empatan. Si conservar más cuesta más avisos, la pregunta queda abierta. Si subir el umbral gana o empata, la memoria sobra para esta comparación.

## Qué publicar

Usar 5σ sin memoria como referencia. Dar las mismas medidas para A, A+, cada umbral, enfriamientos de 1, 3 y 7 días y 2.000 sorteos con tantos silencios como A+ por ventana (semilla 0, como en `judge`).

- Averías perdidas por ID. De las tres que perdió A en Mission1 (`id_2`, `id_8`, `id_108`), indicar cuáles vuelve a perder A+ y cuáles recupera. Listar aparte las pérdidas nuevas. Para cada aviso callado por la memoria indicar el precedente que lo silenció y si estaba sin anotar.
- Retraso entre primeras emisiones por avería conservada. Dar número de retrasos, mediana y máximo de los positivos. A+ solo quita avisos. No puede adelantar ni añadir detecciones. Para el control, separar adelantos y detecciones nuevas. Estas carecen de retraso comparable y no compensan pérdidas.
- Avisos sin anotar restantes y por 1.000 h válidas. Avisos totales por semana (168 × emitidos / horas válidas).

## Permiso y coste

Tras TSPulse, pedir permiso expreso para una sola ejecución en [Mission1](precedentes.md) y [Mission2](mission2.md). Aunque se mantienen el umbral de A y k, la respuesta es otra variante y el control usa nuevos umbrales.

Prever 1–2 h de CPU y varios GB de RAM y disco, estimación basada en la [primera medición](entrenamiento.md). Verificar huellas de `channels/*.parquet`, `channels.csv`, `labels.csv` y `anomaly_types.csv`. Reconstruir las alarmas de GlobalSTD porque no se guardaron.

## Cambios antes de medir

Neon confirmó las cifras y señaló problemas en el criterio de éxito, el ajuste cada 28 días y los empates. Pasamos a un diagnóstico con umbrales fijos y aclaramos cómo contar pérdidas y retrasos.

Tras la segunda revisión de Neon, una ejecución interrumpida puede repetirse en otra carpeta de salida aunque ya se vieran cifras en `.partial`, porque con el mismo commit y las mismas huellas de entrada el cálculo es determinista.
