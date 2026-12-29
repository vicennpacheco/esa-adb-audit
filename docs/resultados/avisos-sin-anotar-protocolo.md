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

A+ cambia solo `unannotated_is_normal=True`. El operador responde «normal» al emitir un aviso sin anotar. Solo influye en decisiones posteriores. Los silencios no reciben respuesta.

**«Sin anotar» solo significa que la alarma activa no coincide con ningún evento en la ventana de decisión.** Los huecos de comunicación y los segmentos inválidos también cuentan como anotaciones. Puede faltar una etiqueta. La respuesta «normal» es una suposición del experimento.

Por ejemplo, una alarma continua de 31 h abre ventanas de 0 a 6 h y de 24 a 30 h. A las 6 h el operador puede responder «normal». Una avería entre las horas 10 y 12 queda fuera incluso de la referencia a 5σ. Si dura hasta la hora 26, la referencia la avisa a las 30 h. Si A+ calla ese segundo aviso por parecido con el primero, pierde la avería. Si la avería dura más y otra alarma la detecta después, A+ puede avisar con retraso. Por eso conservar todas las averías de la referencia tampoco demuestra seguridad.

## Cómo comparar

En cada ventana ejecutar GlobalSTD sin memoria con 61 umbrales fijos de 5 a 20σ en pasos de 0,25. Reconstruir episodios y avisos para cada uno. Subir el umbral puede partir episodios y aumentar el recuento. Recorrer toda la rejilla y publicar la curva completa de avisos y averías conservadas.

En cada ventana, el presupuesto es el total de avisos de A+, incluidos los anotados. Elegir **el mayor número de avisos que no pase del presupuesto**. Si varios niveles dan ese número, elegir el menor umbral. Se usa el volumen de toda la ventana sin mirar las averías conservadas. Esa ventaja favorece al control y solo sirve para comparar a posteriori. Publicar la diferencia de volumen y sumar los controles elegidos en cada ventana. Si falta un recuento o ningún nivel cabe, dejar sin resolver la comparación con el umbral en esa ventana y en el total. Publicar las curvas igualmente.

Ejemplo inventado. A+ emite 9 avisos y conserva 3/3 averías. A 5,25σ salen 7 avisos y a 5,50σ salen 9, ambos con 2/3 averías. Se elige 5,50σ y gana A+. Con solo la opción de 7 avisos quedaría sin resolver.

Contar cuántas averías de las 35 avisadas a 5σ en Mission1 (9 en Mission2) conserva cada método, una vez por ID. A igual volumen gana quien conserva más. Si conservan igual número, gana quien avisa menos. Si ambas cifras coinciden, empatan. Si conservar más cuesta más avisos, queda sin resolver.

Sin averías avisadas a 5σ, la conservación es **no evaluable** (`not_evaluable`). No hay ganador ni empate. Se muestran los avisos y se incluyen en el total, que se compara de nuevo con todas las averías de la misión. Un recuento ausente tampoco da ganador. Sin horas válidas no hay tasas y sin retrasos positivos no hay mediana ni máximo.

## Qué publicar

Usar 5σ sin memoria como referencia. Dar las mismas medidas para A, A+, cada umbral, enfriamientos de 1, 3 y 7 días y 2.000 sorteos con tantos silencios como A+ por ventana (semilla 0, como en `judge`).

- Averías perdidas por ID. De las tres que perdió A en Mission1 (`id_2`, `id_8`, `id_108`), indicar cuáles vuelve a perder A+ y cuáles recupera. Listar aparte las pérdidas nuevas. Para cada aviso callado por la memoria indicar el precedente que lo silenció y si estaba sin anotar.
- Retraso entre primeras emisiones por avería conservada. Dar número de retrasos, mediana y máximo de los positivos. A+ solo quita avisos. No puede adelantar ni añadir detecciones. Para el control, separar adelantos y detecciones nuevas. Estas carecen de retraso comparable y no compensan pérdidas.
- Avisos sin anotar restantes y por 1.000 h válidas. Avisos totales por semana (168 × emitidos / horas válidas).

## Qué aprenderíamos

| Resultado frente al umbral en Mission1 | Qué cambiaría |
|---|---|
| Gana A+ | Revisar con un operador los precedentes de los silencios, especialmente las pérdidas y retrasos frente a A. Estudiar si merece la pena pedir más respuestas. |
| Gana el umbral | Priorizar el ajuste del detector para reducir avisos. |
| Empate | Preferir el umbral por sencillez y comprobar si ambos pierden los mismos ID. |
| Sin resolver | Mostrar el coste en avisos de conservar más averías o la falta de un control comparable. No elegir método. |
| No evaluable | Informar del volumen y dejar pendiente la conservación hasta tener evidencia suficiente. |

Si A+ pierde una avería que A conservaba, documentar el caso aunque gane en el total. Mission2 se interpreta aparte. **Ningún resultado activa silencios automáticos ni cambia el veredicto principal.**

## Permiso, procedencia y coste

**Sin medir y sin permiso para medir.** Pedir permiso expreso para una sola ejecución en [Mission1](precedentes.md) y [Mission2](mission2.md). Aunque se mantienen el umbral de A y k, la respuesta es otra variante y el control usa nuevos umbrales.

Prever 1–2 h de CPU y varios GB de RAM y disco, estimación basada en la [primera medición](entrenamiento.md). Reconstruir las alarmas de GlobalSTD porque no se guardaron.

Las mediciones originales de A en [Mission1](entrenamiento.md) y [Mission2](mission2.md) no registraron los SHA-256 de los canales ni de los tres CSV. Git contiene los MD5 de los ZIP oficiales, que no identifican cada archivo convertido. No podemos demostrar que las entradas sean idénticas a aquellas. Antes de ejecutar A+ se exigen tres comprobaciones en ambas misiones.

1. Reproducir todos los recuentos, horas e ID de A en las siete ventanas publicadas.
2. Comparar los SHA-256 de la rejilla reconstruida y de `channels.csv`, `labels.csv` y `anomaly_types.csv` con los registros posteriores de [TSPulse en Mission1](tspulse.md) (`85cd214`) y [Mission2](tspulse-mission2.md) (`debbf9c`). La opción `--tspulse` recibe sus dos `run.json` locales en ese orden. Comparar también cada Parquet de canal y `labels.csv` con el JSON de SMED de cada ventana en `smed/`. Estos registros independientes no viajan con Git.
3. Volver a calcular las huellas de los archivos de entrada tras la preparación. Si falta una referencia o algo difiere, parar y documentarlo.

El programa bloquea la carpeta de datos durante toda la ejecución. Antes de A+ reserva el commit limpio y las entradas. Si se corta el cálculo, solo se puede repetir con ambos idénticos y en otra salida, conservando la carpeta `.partial`. Cuando las tablas están listas, se registra el destino antes de renombrar la carpeta. Si se corta la publicación, el siguiente intento solo termina la publicación y la marca, aunque se pida otra salida. Una marca terminada impide repetir. Usar la misma carpeta de datos y guardar la salida en el mismo volumen de disco.

## Cambios antes de medir

| Cambio | Por qué | ¿Hace más fácil que gane A+? |
|---|---|---|
| Sustituir el criterio inicial de éxito por un diagnóstico de avisos y conservación. Informar por separado de retrasos, enfriamientos y azar. | El entrenamiento ya se exploró y no hay un margen de daño aceptado. | **Sí.** Puede ganar la comparación aun con pérdidas o retrasos y sin superar todos los controles. |
| Sustituir el ajuste cada 28 días por umbrales fijos elegidos al terminar cada ventana. | Separar el efecto del umbral de los errores al prever el volumen. | El control conoce el presupuesto final. Puede cambiar el ganador en ambos sentidos. |
| Comparar avisos y averías sin desempatar por retrasos. No compensar pérdidas con detecciones nuevas. | Separar conservación, demora y detecciones fuera de la referencia. | **Puede favorecer a A+** si retrasa avisos o el control detecta otras averías. |
| Elegir el volumen más cercano por debajo o igual, en vez del primer umbral admisible. Desempatar por menor umbral. | Una alarma puede dividirse al subir el nivel. | **Sí, puede pasar de sin resolver a victoria de A+**, como en el ejemplo de 9 avisos. También puede mejorar el control. |
| Sin referencia evaluable o con datos ausentes, no dar ganador. Exigir la tabla completa de A. | Evitar victorias por datos que faltan. | No. |
| Contrastar huellas con TSPulse y SMED además de repetir la lectura. | Un archivo equivocado también puede permanecer estable. | No. |
| Permitir repetir solo un cálculo interrumpido e idéntico. Bloquear ejecuciones simultáneas y terminar una publicación pendiente sin recalcular. | Conservar una única medición y sus archivos tras un corte. | No. |
