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

1. **Lo normal de cada canal.** Se toman 300 momentos repartidos por igual en todo lo anterior a la ventana y se quitan aquellos cuya ventana toca una anotación. Solo cuentan los eventos ya terminados al empezar la ventana de validación, porque el operador los confirma al acabar. El periodo de referencia anterior sí puede contener anotaciones, igual que en cualquier aviso. En cada uno se mide el *tamaño* del canal: la media cuadrática de sus tres números. El límite de lo normal es el valor que solo supera el 1 % de esos momentos.
2. **Canales que se salen.** Los que superan su límite.
3. **Si en el aviso no se sale ninguno, se avisa.** La memoria no tiene en qué basarse para decir que lo reconoce.
4. **Si se sale alguno,** la distancia es la de siempre (raíz de la media de las diferencias al cuadrado), pero solo sobre los canales que se salen en el aviso *o* en el caso pasado. Un raro que mueve otros canales queda lejos, porque se cuentan los de los dos.

El contraste, el aprendizaje y los ejemplos históricos no cambian.

### Los dos números nuevos
Son una **heurística**: razonables, pero sin demostrar que sean los mejores. Se fijan ahora y no se prueban otros.

- **1 %.** Con 58 canales, por azar se saldrían de media 0,6 en un momento tranquilo. Con un 5 % serían 3, tantos como mueve una avería de clase 7. Un 0,1 % no se puede estimar con medio año de historia. Usar el máximo dejaría que un solo momento raro sin anotar decidiera el límite.
- **300 momentos.** Quedan al menos 242 de 300 tras quitar los anotados, en las cuatro ventanas. Si quedaran menos de 100, el programa se detiene.

**El límite se apoya en muy pocos valores.** Con 242 momentos, el cuantil 0,99 cae entre el tercer y el cuarto valor más alto, y NumPy interpola entre los dos. Un par de momentos raros sin anotar puede moverlo. Por eso `run.json` guarda, para cada ventana, pareja y referencia, cuántos momentos quedaron y cuántos canales se salen de media en los avisos sin anotación.

### Qué pasa con el umbral
Conserva su unidad: diferencia media en escala logarítmica, donde 1 es un factor de unas 2,7 veces. Pero **el mismo umbral suele ser más exigente que en A**, porque ya no se promedia con canales en calma. No siempre: si los canales que no cuentan son los que más difieren, la distancia baja. Se usan los mismos cuatro valores y la misma regla para elegir.

### Entre cuáles se elige
La memoria principal lleva **siempre contraste**. Se elige solo entre las 8 configuraciones con contraste de cada pareja, también al dejar una ventana fuera. Las 8 sin contraste se siguen midiendo y enseñando. En la primera ronda no cambia nada: todas las elegidas, incluidas las de dejar una fuera, ya tenían contraste.

Si gana un umbral extremo (0,125 o 1), se dice y no se amplía la rejilla.

## Qué se deja fuera y por qué
- **Escala con suelo por canal.** Se apoyaba en que los canales 64 y 65 causaban las pérdidas, y es falso. Además, rebajarlos acercaría entre sí los momentos tranquilos (de 0,61 a 0,39) y la memoria callaría más con el mismo umbral. F no la necesita: si 64 y 65 parpadean a menudo en calma, su límite ya lo recoge.
- **TSPulse y la combinación.** Se dejan para [otra ronda](tspulse.md), por tres razones:
  - *Más variantes sobre los mismos 30 raros* hacen más fácil que una gane por suerte.
  - *Falta resolver la escala.* El modelo no distingue desviaciones menores de 0,03, y 26 de los 58 canales están por debajo. Con señales **sintéticas**, un escalón se separa de la calma 30,7 con amplitud 1 y 7,0 con amplitud 0,01. Dividir antes por la escala del canal lo arregla, pero entonces tres parpadeos en un canal quieto pesan un 40 % de lo que pesa un escalón de verdad (11,5 frente a 29,0).
  - *Coste.* Con 58 canales **sintéticos**, 128 momentos tardan 38 s (la mitad es leer los datos) y usan 625 MB. Cada decisión con 300 casos pasa de 0,23 a 49 ms. Es asumible con SMED (135 avisos). Con los 7.247 de GlobalSTD son unos 6 minutos por configuración, unas 3 horas para las 32 con hueco 1 h.

## Qué no cambia
Ventanas, hueco, espera, referencia, umbrales, contraste, detectores, ejemplos históricos, máximo del 10 % al elegir, elección por separado en cada pareja y todos los controles: silencio aleatorio, enfriamientos, clase perfecta, memoria vacía y sin aprender, dejar una ventana fuera y respuestas equivocadas. Tampoco se toca el relleno de los cortes.

## Cuántas comparaciones
- **Una principal:** F con SMED, hueco 1 h y espera 6 h. Es la pareja que la primera ronda ya proponía. SMED, porque casi todos los avisos de GlobalSTD no corresponden a ningún evento.
- **Siete secundarias:** las otras parejas y GlobalSTD. Se enseñan todas y no pueden sustituir a la principal.
- **En total:** 64 configuraciones nuevas (32 elegibles, las que llevan contraste), que con las de la primera ronda suman 128. Las comparaciones pasan de 8 a 16. El informe dará estas cifras junto al resultado, y dirá en la primera línea que es la segunda ronda sobre los mismos raros. El control aleatorio no corrige esta búsqueda.

## Qué se considera éxito
El criterio del diseño, sin cambios, en la comparación principal: evitar al menos la mitad de las repeticiones (13 de 25, si SMED sigue avisando de 25), perder como mucho 1 avería de 48 y que menos del 5 % de los silencios al azar lo igualen.

**F se abandona si** no cumple cualquiera de los tres. No se prueban otros porcentajes, otros umbrales ni otra pareja. Que mejore a A sin llegar se cuenta como lo que es: no llega.

## Diagnóstico aparte: ¿era dilución?
No decide el éxito. Mira si F corrige las averías de clase 7 que A perdió con hueco 1 h y espera 6 h:

- **Caso principal:** id_92, con SMED.
- **Secundarios:** id_2, id_8 e id_108, con GlobalSTD.

Se repite A tal como fue, con los mismos avisos, ejemplos y parámetros, y en cada silencio se pregunta qué haría si solo cambiara la distancia. Se separan tres cosas:

- (a) no se sale ningún canal, y por eso se avisa;
- (b) cambia el caso más parecido;
- (c) se avisa por la distancia.

**La conclusión se limita a si cambiar solo la distancia habría levantado esos silencios de A.** F por su cuenta puede elegir otro umbral y recibir otras respuestas; lo que hace de verdad con esas averías se lee en su medición. Si id_92 se sigue callando, la dilución no basta para explicarlo. Si se avisa por (a), F no lo ha reconocido: solo admite que no lo ve. Cuatro casos ya vistos no prueban la hipótesis en general.

Se ejecuta con `python -m esa_audit.dilution`, que exige que la medición de F haya terminado. Está probado solo con datos sintéticos.

## Qué esperamos, escrito antes de mirar
- **Menos averías perdidas,** en buena parte por el paso 3. id_2 y id_108 apenas mueven sus canales, así que quizá no se salga ninguno. Eso no sería reconocerlas, sino admitir que no se ven. El informe separará los avisos que se emiten por el paso 3 de los que se emiten por la distancia.
- **También menos repeticiones evitadas.** El paso 3 y un umbral que suele ser más exigente harán callar menos, así que es probable que F **no** llegue a la mitad.
- **id_89 puede seguir perdiéndose.** Mueve 19 canales y el raro que la calló mueve también los canales 41 a 46. No es un caso de dilución.

## Límites conocidos
- Cada caso se compara sobre un grupo de canales distinto, así que la distancia a un raro y a una avería no promedian siempre los mismos números.
- Lo normal se aprende del pasado. Si el satélite cambia, se saldrán más canales. Se dará cuántos se salen de media en los avisos sin anotación, al lado de los 0,6 que saldrían por azar en calma.
- **Alguna muestra anotada cuenta como normal.** La rejilla repite la última medida, pero la máscara solo tapa los puntos que caen dentro de la anotación. Una muestra anotada entre dos puntos pasa al siguiente sin tapar. En Mission1, 108 de 1.878 intervalos no contienen ningún punto de la rejilla; en Mission2, 46 de 4.758. Tapando un punto más, la escala de Mission1 cambia como mucho un 17,9 % en el corte de 2000-07-01 y un 5,9 % en el de 2005-01-01, las dos veces en el canal 75. La mediana de los canales cambia menos de un 0,001 %. **No se cambia ahora**, para no mover A, F y Mission2 a mitad del experimento. Se decidió antes de leer ningún resultado de F. Después habrá un análisis de sensibilidad aparte, que no sustituye a ninguna comparación principal.

## Aparte, sin tocar
Los canales 64 y 65 disparan casi todas las alarmas de GlobalSTD fuera de anotaciones desde 2003. Es un problema del detector, no de la memoria, y esta ronda no lo cambia.

## Cambios del protocolo
**2026-12-27, tras la revisión independiente de Astra.** Aún no se había visto ningún resultado de F.

1. **Empates.** La distancia de F hacía una raíz por canal y volvía a elevar al cuadrado. El redondeo rompía empates exactos y callaba un aviso que debía salir. Ahora se suman los cuadrados y se hace una sola raíz.
2. **Elección.** Se podía elegir una configuración sin contraste y juzgar luego la de contraste. Ahora se elige solo entre las que lo llevan.
3. **Dilución.** La regla anterior («se descarta si F sigue perdiendo las averías de clase 7») mezclaba varios motivos. La sustituye el diagnóstico de arriba.
4. **Cuantil.** Se mantienen el 1 % y los 300 momentos. Se añade que son una heurística y en cuántos valores se apoyan.
5. **Anotaciones abiertas.** Los momentos tranquilos, las escalas de GlobalSTD y el calentamiento de SMED solo usan eventos terminados antes de la ventana. En Mission1 no hay ninguno abierto en los cuatro cortes: las alarmas y escalas de GlobalSTD y las etiquetas de SMED salen idénticas. El borde izquierdo de los momentos tranquilos coincide ahora con el del descriptor.
6. **Validación.** Los límites de lo normal tienen que ser finitos, no negativos y uno por canal.
7. **Umbral.** Decía que siempre era más exigente que en A. Suele serlo, no siempre.

**2026-12-27, tras el segundo repaso de Astra.** La medición de F ya estaba en marcha, con el commit `905b65e`, pero nadie había leído sus resultados.

8. **Empates otra vez.** La suma también redondea, en el decimal 16. Ahora dos distancias a menos de 10⁻⁹ cuentan como empate, y en un empate se avisa. La medición en marcha solo vale si ninguna de sus decisiones estaba tan justa. Se comprueba repitiéndola y contando, antes de leer el resultado, los empates, umbrales y límites de canal a menos de 10⁻⁹. Si hay alguno, se repite con el código corregido y se conservan las dos.
9. **Diagnóstico.** Se acota lo que permite concluir y se dan los silencios levantados con su total.
10. **Límite de la máscara.** Se añade a «Límites conocidos» que alguna muestra anotada cuenta como normal, y que no se corrige durante el experimento.

**2026-12-27, tras repetir la medición de `905b65e`.** Los seis CSV salieron idénticos. Se leyó solo el recuento del punto 8, no los resultados: de 2.535.056 decisiones, 27 callaron con un empate, ninguna estaba en el límite del umbral y 8.718 tenían algún canal del aviso justo en su límite de lo normal. También había 162 límites en los ejemplos.

11. **Esa medición no vale,** según la regla del punto 8. Se conserva y se repite con el código corregido.
12. **Límite de canal.** Quedarse justo en el límite no es salirse. Ahora un canal se sale solo si lo supera en más de 10⁻⁹, la misma tolerancia que en los empates.
