# Avisos sin anotar · Propuesta para entrenamiento

**¿Reduce la memoria los avisos sin anotar sin esconder averías y mejor que una regla sencilla?**

Solo se autoriza preparar esta [propuesta](https://github.com/vicennpacheco/esa-adb-audit/issues/91), análisis secundario del [diseño, §5.4](../superpowers/specs/2026-12-26-esa-adb-audit-design.md). Se mantiene el veredicto sobre repeticiones. Test cerrado.

## Lo que ya vimos

GlobalSTD a 5σ, hueco de 1 h y espera de 6 h. A es la memoria publicada cuando el operador deja sin respuesta los avisos sin anotar.

| Entrenamiento full | Sin anotar / avisos | Sin anotar con A | Averías avisadas | Perdidas con A |
|---|---:|---:|---:|---:|
| [Mission1](entrenamiento-resumen.csv) | 6.571/7.244 | 3.760 | 35/53 | 3/35 |
| [Mission2](mission2-resumen.csv) | 699/936 | 694 | 9/23 | 0/9 |

Mission1 es la principal por volumen. SMED solo da 16/135 sin anotar allí. Mission2 aporta otro patrón, solo descriptivo con menos de diez averías avisadas. Conservamos la pareja publicada para aislar el cambio de respuesta. Ya vimos ambas misiones y en Mission1 se probaron 64 configuraciones, 16 para esta pareja. Solo queda explorar el efecto y buscar daños concretos.

## Una sola comparación

Repetir las [cuatro ventanas de Mission1](entrenamiento-protocolo.md) y los [tres semestres de Mission2](mission2-protocolo.md), siempre antes de 2007-01-01 y 2001-10-01 respectivamente. Ajustar GlobalSTD y reiniciar A en cada ventana con el pasado confirmado. Histórico, aprendizaje y contraste, todos los canales, señal de 9 h, referencia de 7 días, umbral 0,5 y máximo de 24 h por decisión. Si no se reproducen las cifras anteriores, parar y documentarlo.

Llamaremos A+ a la misma memoria al cambiar solo `unannotated_is_normal=True`. Cada aviso emitido sin asociación alguna recibe «normal» al decidir. Solo influye después. Los silencios no reciben respuesta. Las categorías gap e invalid cuentan como anotación. **Puede faltar una etiqueta.** Enseñar miles de normales puede tapar averías. Contar respuestas añadidas e identificar el precedente de cada silencio sobre una avería.

## Control obligatorio a igual volumen

Igualar el **total visible**, incluidos avisos anotados. El objetivo final se desconoce. Ajustar solo por recuentos pasados, sin consultar etiquetas ni resultados de evaluación.

1. Empezar cada ventana a 5σ. Incluir las primeras cuatro semanas de calibración. Cada 28 días, tomar los avisos visibles de A+ en el bloque anterior y sumar el déficit acumulado del control frente a ella o restar su exceso.
2. Para cada nivel de 5 a 20σ en pasos de 0,25, contar las decisiones sin memoria del bloque anterior simulando ese nivel desde el inicio de la ventana. Si queda un bloque corto, prorratear ambos recuentos, dejando intacto el déficit. Elegir el más cercano al objetivo, en empate el menor umbral. Contarlos todos porque subir el umbral puede dividir episodios.
3. Aplicarlo solo al bloque siguiente. Reconstruir actividad, avisos y asociaciones propios sin reiniciar episodios ni decisiones pendientes. Publicar niveles y diferencias por ventana. No ajustar al total final.

## Cómo decidir

Por ventana y misión, dar avisos por semana (168 × emitidos / horas válidas), sin anotar por 1.000 h válidas y averías avisadas / totales. Frente a 5σ sin memoria, listar por ID pérdidas, nuevas detecciones y diferencia entre primeras emisiones asociadas. Separar adelantos y retrasos, dar su número y máximo, revisar bordes. Una detección nueva nunca compensa una pérdida.

En Mission1 exigir **al menos 3.286/6.571 sin anotar evitados, 0/35 pérdidas y 0/35 retrasos**. La mitad mantiene la exigencia de reducción del diseño y supera los 2.811/6.571 ya evitados. No tenemos un margen aceptado de daño ni de espera adicional a las 6 h.

- Comparar por orden menos pérdidas, menos IDs retrasados y menos avisos sin anotar. Si el umbral gana o empata emitiendo igual o menos, **la memoria sobra**. Publicar cualquier diferencia de volumen. Si el ganador emite más o A+ empata emitiendo menos, queda sin resolver. Exigir que A+ gane sin emitir más que el control de umbral.
- Descartar A+ si un enfriamiento de 1, 3 o 7 días la iguala o supera sin emitir más. Como control retrospectivo, sortear los mismos silencios por ventana como en `judge`, semilla 0. Recontar las tres medidas por sorteo. Exigir menos de 100/2.000 sorteos que igualen o mejoren las tres a la vez, siguiendo el diseño. El azar no corrige la búsqueda anterior.

## Alcance, coste y permiso

Con averías independientes de igual riesgo, el límite binomial superior unilateral con confianza 95/100 y cero pérdidas es `1 − 0,05^(1/n)`. Con 0/35 admite unas 82/1.000 pérdidas reales y con 0/9 unas 283/1.000. Descartar 1/20 requiere al menos 59 avisadas sin pérdida. Hay concentración por clase y ventana. No sumar misiones ni contar dos veces una avería.

**Recomiendo no ejecutarla para autorizar silencios.** Solo serviría como diagnóstico. Tras TSPulse, pedir una excepción expresa al cierre de [Mission1](precedentes.md) y [Mission2](mission2.md). A conserva su umbral y no se cambia ningún k, pero la respuesta es otra variante y el control usa nuevos umbrales. Permiso solo para esta ejecución y controles, fijados en un commit antes de medir, sin reajustes.

Prever 1–2 h de CPU y varios GB de RAM y disco. Estimación basada en los [16 minutos y 2,2 GB anteriores](entrenamiento.md) y los 61 niveles, reutilizando puntuaciones por instante. Por misión se necesitan `channels/*.parquet`, `channels.csv`, `labels.csv` y `anomaly_types.csv`. Verificar huellas y regenerar rejillas. Las alarmas de GlobalSTD no se guardaron y hay que reconstruirlas. Conservar en local actividad, asociaciones, decisiones, respuestas, versiones, configuración, semilla, commit, tiempos y memoria.
