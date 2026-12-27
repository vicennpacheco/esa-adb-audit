# Protocolo de la segunda ronda: comparar solo los canales que se salen de lo normal

> **Aviso.** Es la segunda ronda sobre las mismas 53 averías y los mismos 30 raros conocidos. Ya sabemos cuáles se perdieron y por qué, y la idea nueva sale de mirarlos. **Un buen resultado aquí es optimista y no confirma nada.** Solo diría que merece la pena llevarla al protocolo del test.

Escrito antes del código y sin haber medido la variante con telemetría real. Solo se ha contado, usando las etiquetas anteriores a 2007, cuántos momentos tranquilos hay disponibles. La medición no se lanza hasta que el director revise este documento y el usuario lo apruebe.

## Qué se quiere arreglar
En la [primera ronda](entrenamiento.md#por-qué-falla) la memoria callaba averías por parecerse a raros de otra clase. Con hueco 1 h y espera 6 h, y sin contar los canales 64 y 65:

- El tamaño típico del descriptor es 0,43 en calma. Las cinco averías perdidas miden entre 0,45 y 0,56.
- Dos momentos tranquilos cualesquiera están a 0,39 de distancia, y el umbral elegido es 0,5.

La hipótesis es que un evento de pocos canales se diluye entre los 174 números y la memoria acaba comparando calma con calma. No está probada. Esta ronda la pone a prueba.

## Variantes

| | Qué es | Papel |
|---|---|---|
| **A** | La memoria actual | Referencia. Ya está medida; se repite solo para comprobar que da lo mismo. |
| **F** | A, comparando solo los canales que se salen de lo normal | **Principal y única candidata**, elegida ahora. |

### Cómo funciona F
El descriptor no cambia: tres números por canal. Cambia qué canales se comparan.

1. **Lo normal de cada canal.** Se toman 300 momentos repartidos por igual en todo lo anterior a la ventana y se quitan los que tocan una anotación. En cada uno se mide el *tamaño* del canal: la media cuadrática de sus tres números. El límite de lo normal es el valor que solo supera el 1 % de esos momentos.
2. **Canales que se salen.** Los que superan su límite.
3. **Si en el aviso no se sale ninguno, se avisa.** La memoria no tiene en qué basarse para decir que lo reconoce.
4. **Si se sale alguno,** la distancia es la de siempre, pero solo sobre los canales que se salen en el aviso *o* en el caso pasado. Un raro que mueve otros canales queda lejos, porque se cuentan los de los dos.

El contraste, el aprendizaje y los ejemplos históricos no cambian.

### Los dos números nuevos
Se fijan ahora y no se prueban otros.

- **1 %.** Con 58 canales, por azar se saldrían de media 0,6 en un momento tranquilo. Con un 5 % serían 3, tantos como mueve una avería de clase 7. Un 0,1 % no se puede estimar con medio año de historia. Usar el máximo dejaría que un solo momento raro sin anotar decidiera el límite.
- **300 momentos.** Quedan al menos 242 de 300 tras quitar los anotados, en las cuatro ventanas. Si quedaran menos de 100, el programa se detiene.

### Qué pasa con el umbral
Conserva su unidad: diferencia media en escala logarítmica, donde 1 es un factor de unas 2,7 veces. Pero **el mismo umbral es más exigente que en A**, porque ya no se promedia con canales en calma. Se usan los mismos cuatro valores y la misma regla para elegir. Si gana un extremo (0,125 o 1), se dice y no se amplía la rejilla.

## Qué se deja fuera y por qué
- **Escala con suelo por canal.** Se apoyaba en que los canales 64 y 65 causaban las pérdidas, y es falso. Además, rebajarlos acercaría entre sí los momentos tranquilos (de 0,61 a 0,39) y la memoria callaría más con el mismo umbral. F no la necesita: si 64 y 65 parpadean a menudo en calma, su límite ya lo recoge.
- **TSPulse y la combinación.** Se dejan para otra ronda, por tres razones:
  - *Más variantes sobre los mismos 30 raros* hacen más fácil que una gane por suerte.
  - *Falta resolver la escala.* El modelo no distingue desviaciones menores de 0,03, y 26 de los 58 canales están por debajo. Con señales **sintéticas**, un escalón se separa de la calma 30,7 con amplitud 1 y 7,0 con amplitud 0,01. Dividir antes por la escala del canal lo arregla, pero entonces tres parpadeos en un canal quieto pesan un 40 % de lo que pesa un escalón de verdad (11,5 frente a 29,0).
  - *Coste.* Con 58 canales **sintéticos**, 128 momentos tardan 38 s (la mitad es leer los datos) y usan 625 MB. Cada decisión con 300 casos pasa de 0,23 a 49 ms. Es asumible con SMED (135 avisos). Con los 7.247 de GlobalSTD son unos 6 minutos por configuración, unas 3 horas para las 32 con hueco 1 h.

## Qué no cambia
Ventanas, hueco, espera, referencia, umbrales, contraste, detectores, ejemplos históricos, máximo del 10 % al elegir, elección por separado en cada pareja y todos los controles: silencio aleatorio, enfriamientos, clase perfecta, memoria vacía y sin aprender, dejar una ventana fuera y respuestas equivocadas. Tampoco se toca el relleno de los cortes.

## Cuántas comparaciones
- **Una principal:** F con SMED, hueco 1 h y espera 6 h. Es la pareja que la primera ronda ya proponía. SMED, porque casi todos los avisos de GlobalSTD no corresponden a ningún evento.
- **Siete secundarias:** las otras parejas y GlobalSTD. Se enseñan todas y no pueden sustituir a la principal.
- **En total:** 64 configuraciones nuevas, que con las de la primera ronda suman 128. Las comparaciones pasan de 8 a 16. El informe dará estas cifras junto al resultado, y dirá en la primera línea que es la segunda ronda sobre los mismos raros. El control aleatorio no corrige esta búsqueda.

## Qué se considera éxito
El criterio del diseño, sin cambios, en la comparación principal: evitar al menos la mitad de las repeticiones (13 de 25, si SMED sigue avisando de 25), perder como mucho 1 avería de 48 y que menos del 5 % de los silencios al azar lo igualen.

**F se abandona si** no cumple cualquiera de los tres. No se prueban otros porcentajes, otros umbrales ni otra pareja. Que mejore a A sin llegar se cuenta como lo que es: no llega.

**La hipótesis de la dilución se descarta** si F sigue perdiendo las averías de clase 7 por parecerse a raros de otra clase.

## Qué esperamos, escrito antes de mirar
- **Menos averías perdidas,** en buena parte por el paso 3. id_2 y id_108 apenas mueven sus canales, así que quizá no se salga ninguno. Eso no sería reconocerlas, sino admitir que no se ven. El informe separará los avisos que se emiten por el paso 3 de los que se emiten por la distancia.
- **También menos repeticiones evitadas.** El paso 3 y un umbral más exigente hacen callar menos, así que es probable que F **no** llegue a la mitad.
- **id_89 puede seguir perdiéndose.** Mueve 19 canales y el raro que la calló mueve también los canales 41 a 46. No es un caso de dilución.

## Límites conocidos
- Cada caso se compara sobre un grupo de canales distinto, así que la distancia a un raro y a una avería no promedian siempre los mismos números.
- Lo normal se aprende del pasado. Si el satélite cambia, se saldrán más canales. Se dará cuántos se salen de media en los avisos sin anotación, al lado de los 0,6 que saldrían por azar en calma.

## Aparte, sin tocar
Los canales 64 y 65 disparan casi todas las alarmas de GlobalSTD fuera de anotaciones desde 2003. Es un problema del detector, no de la memoria, y esta ronda no lo cambia.

## Cambios del protocolo
Ninguno todavía. Cualquier cambio posterior se anota aquí, con la fecha y lo que ya se había visto.
