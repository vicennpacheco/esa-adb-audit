# ¿Qué tendría que aprender la memoria para callar con seguridad?

27 de diciembre de 2026 · Aprobado por el usuario el mismo día, antes de medir (ver «Decisiones del usuario»). Rige el [diseño aprobado](2026-12-26-esa-adb-audit-design.md). Este documento no modifica protocolos anteriores ni autoriza ejecutar el test.

**Empezaría por localizar la señal y comprobar qué averías se confunden con rutinas.** Si un aviso de una hora queda rodeado de ocho horas irrelevantes, aprender pesos sobre ese resumen puede fijar el error. Y si una avería se parece de verdad a una rutina, reconocer mejor el tipo puede empeorar la seguridad. Hasta resolver ambas dudas dejaría el sistema en modo de recomendación, mostrando el precedente al operador y emitiendo el aviso.

## Qué sabemos y qué falta explicar

Recuentos de entrenamiento comunicados para este diseño, sin mediciones nuevas. SMED, hueco de 1 h, espera de 6 h. El azar iguala o mejora ambas cifras a la vez.

| Misión y memoria | Repeticiones evitadas | Averías perdidas | Sorteos que la igualan |
|---|---:|---:|---:|
| Mission1, A | 5/25 | 2/48 | 25/2.000 |
| Mission1, F | 11/25 | 4/48 | 0/2.000 |
| Mission2, A transferida, principal | 2/183 | 0/13 | 1.271/2.000 |
| Mission2, F transferida, secundaria | 97/183 | 4/13 | 515/2.000 |
| Mission2, clase verdadera, control | 173/183 | 0/13 | 0/2.000 |

En [Mission1 con A](../../resultados/entrenamiento.md) el contraste bajó las pérdidas de 8/48 a 2/48. En la [segunda ronda con F](https://github.com/vicennpacheco/esa-adb-audit/blob/9e78e624d8b073667463d5f195a42387f5e4f8b8/docs/resultados/descriptor-v2.md) se compararon solo los canales que sobresalían en alguno de los dos casos. También cambió el umbral. A igual umbral de 0,5, F evitó 7/25 y perdió 0/48. No basta con corregir la elección. En 3 de sus 4 pérdidas con umbral 1, el raro tenía la misma clase que la avería (2 o 22). El control por clase perdió 12/48. La clase verdadera es información privilegiada y tampoco constituye una cota superior.

El [protocolo de Mission2](../../resultados/mission2-protocolo.md) anticipaba eventos breves y frecuentes. En una exploración posterior, fuera del protocolo, A recuperó la misma clase en 54/179 **avisos** con una sola clase de raro conocido. Barajar clases por evento dio 32,6 aciertos de media sobre 179 y 1/1.000 sorteos lo igualó. Con referencia de 24 h fueron 60/179. Hay indicios de señal. Falta saber cuántos eventos distintos explican esos avisos, si basta con elegir la clase frecuente y qué ocurre con las averías. Esas seis coincidencias adicionales no justifican cambiar la referencia.

## Qué información existe al decidir

- Al abrir una ventana temporal de validación en B se fijan escalas y pesos con el pasado. El archivo inicial incluye eventos confirmados con fin estrictamente anterior a B, incluso sin alarma, como en `event_examples`. Es un supuesto fuerte sobre la disponibilidad de un registro revisado. Se excluyen raros solapados con averías conocidas. Para cada evento se simulan aperturas a 0 h, 2 h, 1 día, 3 y 7 días desde su inicio. Solo valen ejemplos cuya decisión ya pasó antes de B y cuyo recorte ve el evento. El inicio anotado sirve para preparar el archivo confirmado.
- En vivo, s es la apertura de **esta** notificación y t = s + 6 h. Se conocen la señal y la actividad del detector hasta t. Se conserva el máximo de 24 h por notificación. A ya está anclada a s y describe (s − 3 h, t]. Ignoramos el inicio y fin verdaderos, los canales anotados, la clase, si es conocido y el final futuro del episodio. No se centra una ventana en el máximo futuro ni se rellena hacia atrás.
- El operador da **normal o avería** sobre lo emitido. En `replay` gana avería si coinciden, no hay respuesta sin anotación y un silencio no enseña nada. La respuesta llega en el máximo entre t y el último fin asociado. Solo entra antes de decisiones estrictamente posteriores. Se guarda el vector que se usó al decidir, sin recalcularlo al cierre. Los pesos quedan fijos durante la ventana.
- El archivo completo se reconstruye al cambiar de ventana de desarrollo. Eso simula disponer de un archivo al desplegar, no aprendizaje continuo entre ventanas. Dentro de un test único no se reconstruye. Sin archivo se informa la variante vacía.
- Reservar clase, subclase e ID para puntuar, agrupar y auditar. Ni siquiera dos respuestas «normal» garantizan el mismo tipo. Solo estudiaría «misma maniobra» como etiqueta de aprendizaje si operaciones mantuviera un catálogo estable y confirmara el código y la hora de cada respuesta. No tenemos esa garantía. El control por clase sigue separado.

## Medir antes de ajustar un umbral

Usaría dos lecturas del mismo historial. La primera aísla el parecido. La segunda incluye el efecto de callar y dejar de recibir respuestas.

**Banco fijo de recuperación.** En cada ventana se toman las notificaciones de SMED sin memoria y el archivo congelado al inicio. Así todos los candidatos ven los mismos casos y ninguna respuesta depende de la política. Para cada ID puntuable usar la primera notificación asociada, por hora de decisión e ID de notificación. Mantener todos los avisos en la evaluación final. Si una notificación cubre varias averías, cada ID cuenta una vez y se señala el vínculo. Separar raros solapados, clases desconocidas y avisos con varias clases de raro en una tabla de cobertura. Ninguna ambigüedad elimina una avería.

1. Agrupar ejemplos históricos por ID con su menor distancia. Desempatar normales por orden de inserción y favorecer emitir en empate con avería, con la tolerancia de la memoria. Un ID con cinco recortes ocupa un puesto. Informar cuántos recortes aporta porque el mínimo aún lo favorece.
2. **Recuperación R.** Entre raros conocidos avisados de clase inequívoca, contar aquellos cuyo primer vecino es un raro de la misma clase y gana al contraste. Dar aciertos/total, también aciertos/con precedente disponible y cuántos carecen de precedente al inicio. Un vector ausente o sin precedente correcto aporta cero al total. Como detalle, promediar el inverso del puesto del primer raro correcto (primero vale 1, segundo 1/2, ausente 0). Mostrar por ventana, por clase y la media dando el mismo peso a cada clase, en particular por el peso de la 19 en Mission2.
3. **Confusión C.** Entre todas las averías avisadas, contar IDs cuyo vecino ganador es normal, incluso si comparte clase con la avería. Dar IDs, distancias a normal y avería, y casos sin contraste disponible. Contar aparte abstenciones por falta de señal. C mide exposición antes del umbral. Una pérdida real exige callar todos los avisos que detectaban esa avería.
4. **Azar de recuperación.** Para cada consulta con vector válido, elegir un ID uniforme del archivo disponible. La probabilidad de acertar es el número de raros de su clase dividido por todos los IDs disponibles. Para C es el número de normales dividido por ese mismo total. Archivo vacío o abstención aporta cero. Sumar probabilidades para obtener recuentos esperados. Añadir 1.000 permutaciones con semilla 0 de las clases entre IDs raros del archivo de cada ventana, con sus recortes juntos, consultas y distancias fijas. Publicar cuántas igualan R. Este control conserva la frecuencia de clases y la ventaja de tener varios recortes. No prueba seguridad ni corrige la búsqueda.
5. Comparar por pares de IDs antes y después. Para pasar al ensayo de silencios exigir más aciertos que el azar uniforme y que A, sin aumentar C respecto a A. Publicar las averías nuevas aunque el total empate. Para una mejora dedicada solo a seguridad admitir igual R que A por encima del azar y menor C. Mostrar si la dirección cambia al quitar una ventana o la clase dominante, sin volver a elegir. Un intercambio de una avería por muchos aciertos nunca se premia con una suma ponderada.

Así se aprovechan también las averías, las posiciones y los márgenes. Sigue habiendo pocos eventos independientes. Ni los pares ni los recortes multiplican la muestra. **La segunda lectura** repite el flujo completo con histórico, aprendizaje y contraste, incluyendo avisos sin anotar. Solo ella decide utilidad.

## Cinco hipótesis baratas de descartar

Una comprobación por fila sobre el banco anterior, antes de aprender. Cambiar una cosa cada vez, también en los ejemplos históricos. Registrar R, C, cobertura y cambios por ID. Son diagnósticos de desarrollo, sin barrido de combinaciones. Las anotaciones que explican un error a posteriori nunca llegan al descriptor.

| Hipótesis | Comprobación | Qué la debilitaría |
|---|---|---|
| Una hora se diluye en nueve | Comparar A con la primera hora desde s manteniendo exactamente la referencia anterior a s − 3 h. Separar después por fracción de la ventana anotada. Comparar cambio de media, pico y dispersión por separado. | Los eventos cortos bien centrados no ganan puestos. El pico ya puede sobrevivir a ocho horas de calma. |
| El aviso llega desplazado | Medir después el desfase entre s y el primer tramo anotado, y la actividad hasta t. Contrastar dos recortes de igual longitud, primera hora y hora que termina en la última muestra activa conocida hasta t. Para el archivo sin detector usar el mismo recorte inicial en ambas comparaciones. | Los fallos no se concentran en los desplazados o mover la consulta no ayuda. Un tramo de alarma puede persistir tras la señal. |
| Otros eventos alteran la referencia | Conservar el recorte de A. Contrastar 7 días y 24 h, con el mismo extremo derecho. Separar por cantidad de referencia ocupada por eventos ya confirmados al abrir la ventana. | El cambio no se concentra en referencias ocupadas. Acortar también cambia el ruido y los ciclos observados. |
| Se pierde el orden | Dividir el recorte inicial en dos mitades y comparar sus medias en orden frente a las mismas dos medias ordenadas por valor por canal. Verificar con un ejemplo sintético de subida y bajada invertidas. | Mantener el orden no mejora la recuperación ni reduce confusiones. |
| Los canales útiles pesan poco | Descomponer la distancia cuadrática por canal en parejas correctas y equivocadas. Contrastar A con la máscara de F manteniendo recortes. Separar cambios de vecino de abstenciones por máscara vacía. | Las mejoras proceden solo de abstenerse o se acercan también las averías. No elegir sensores por su ID. |

Añadir una comprobación de viabilidad. Contar cuántos raros conocidos tienen **todos** sus avisos con algún precedente normal utilizable, y cuántos comparten avisos imprescindibles con averías. Para un límite optimista permitir todos los normales confirmables hasta cada decisión como si se emitiera siempre. Si ni así hay precedentes para la mitad, ningún cambio de distancia con ese archivo basta. El control por clase responde a otra pregunta.

## Tres pasos, con un límite de búsqueda

Mantener A de referencia. Los pasos usan el mismo recorte de una hora para poder atribuir los cambios. La referencia de 7 días termina en s − 3 h, igual que en A. No se convierte cada diagnóstico favorable en otra configuración. Una señal que sugiera otra fase se documenta para el futuro.

**1. Recorte sencillo.** Resumir (s, s + 1 h] con los tres números actuales por canal y la distancia cuadrática media con raíz. Usar las aperturas simuladas del archivo con idéntica regla y exigir intersección del recorte con el evento histórico. La decisión sigue llegando a las 6 h. No atribuirle una reducción de latencia. Si el primer tramo deja fuera señal tardía, contarlo. Si no pasa la comparación R y C, descartar su uso para silenciar. Si ya cumple el criterio final, parar la búsqueda de alternativas aprendidas.

**2. Aprender tres pesos con respuestas binarias.** Solo si el recorte conserva señal y el diagnóstico por componentes sugiere que las averías difieren en magnitud o variabilidad. Evitar 58 coeficientes por sensor. Aprender qué diferencia separa mejor una pareja normal–avería de dos normales. Es una ayuda al contraste, con el riesgo de acercar rutinas distintas.

- En el prefijo confirmado, usar el primer recorte válido de cada ID. Para cada evento con normales anteriores, compararlo con cada normal distinto ya cerrado antes de su apertura y con recorte ya disponible. Dar el mismo peso a cada evento consulta repartido entre sus parejas. Excluir duplicados y parejas del mismo ID. El objetivo binario es «la consulta es avería». Las clases ESA no intervienen.
- Para cada componente j (media, pico, dispersión), calcular la media entre canales de las diferencias al cuadrado. Sean D y N sus promedios en consultas avería y normal respectivamente. Fijar el peso en 1 + (D − N)/(D + N), o 1 si ambos son cero. Así el peso está entre 0 y 2. Dividir la suma ponderada de diferencias por la suma de pesos y tomar la raíz. Usar la misma distancia para normales y averías y enseñar el caso y las tres contribuciones.
- Si falta un grupo o todos los pesos se anulan, volver al paso 1 y registrar la ventana sin ajuste. Comparar con el paso 1 además de A. Abandonar si no mejora al menos una de R y C sin empeorar la otra frente al paso 1, o si depende solo de una ventana. No aprender una red con parejas que comparten los mismos pocos fallos.

**3. Forma con TSPulse congelado.** Con permiso para las dependencias, comparar los dos descriptores previstos que faltan. TSPulse solo y combinado con el sencillo del paso 1. Para el mismo intervalo dividir la hora en 512 celdas iguales y tomar en cada extremo derecho la última muestra disponible del recorte, sin usar la siguiente. En las celdas iniciales vacías usar máscara. Es repetición de muestras, especialmente a 30 s, sin resolución nueva. Si falta un canal entero, emitir. Usar la revisión y extracción de la [prueba sintética](../../investigacion/tspulse.md), modo evaluación, sin gradientes, máscara explícita `user`, salida `decoder/register` de 240 valores por canal. Verificar dos ejecuciones idénticas.

Comparar la distancia de forma y la sencilla tras dividir cada una por su mediana positiva entre pares de IDs históricos, un primer recorte por ID. Combinar con igual peso sobre distancias al cuadrado y tomar la raíz. La normalización interna de TSPulse puede borrar amplitud. El bloque sencillo la conserva. Si no hay escala válida el bloque no es evaluable. Abandonar como candidato si la forma no mejora R y C según la regla anterior frente al sencillo. Mantener la comparación descriptiva prevista en el diseño.

**Única cabeza opcional.** Si la forma recupera más raros pero confunde averías y el paso 2 separó magnitudes, aplicar su misma fórmula a los dos bloques normalizados del combinado. Solo aprende dos pesos. Descartarla si no mejora al combinado bajo la misma regla. No ajustar las capas de TSPulse. En particular, 25 averías en todo el entrenamiento de Mission2 siguen siendo 25 aunque se fabriquen miles de parejas. Si no se autoriza TSPulse, quedará pendiente la comparación exigida por el diseño original.

## Qué entrena, qué elige y qué comprueba

**Cambio a la sección 7, aprobado el 27 de diciembre de 2026 solo para esta fase.** La regla anterior admite una pérdida de una por cada diez averías sumando GlobalSTD y SMED. Llegó a admitir 5/83, incluidas 4/48 de SMED. Conservar los veredictos anteriores. Para esta fase fijar por escrito y en un commit antes de medir los candidatos, su orden, los cortes, los umbrales, las semillas y las condiciones de parada.

1. **Ajustar en prefijos de Mission1 full.** Conservar los cuatro intervalos de `training.py`, con fronteras 2000-07-01, 2001-01-01, 2003-01-01, 2005-01-01 y 2007-01-01, extremo final excluido. En cada uno reconstruir desde el pasado los ejemplos, escalas y pesos. No dividir parejas al azar. Ningún ID puntuado puede estar en el ajuste de esa ventana. Auditar avisos decididos al otro lado de un corte con la comprobación de bordes existente.
2. **Elegir solo con SMED en esas cuatro ventanas juntas.** Para comparar escalas, dividir la distancia final de cada candidato por su mediana positiva histórica, como arriba, y ensayar solo 0,25 y 0,5 de esa escala. Si no se puede estimar, emitir y registrar la falta de escala. Como máximo cinco variantes nuevas por dos umbrales, además de los controles originales. Callar solo con un normal dentro del umbral y estrictamente más cercano que cualquier avería. Sin evidencia o con empate de contraste, emitir.
3. **La misma regla para elegir y juzgar.** Exigir al menos 10 averías y 10 raros conocidos avisados sin memoria. Por ID, evitar al menos la mitad (13/25 con la base actual), perder como máximo una avería en total (1/48) y obtener menos de 100/2.000 sorteos que eviten tantas o más repeticiones y pierdan tantas o menos averías. Semilla 0, mismo número de notificaciones calladas en cada ventana, como en `judge`. Registrar también las pérdidas de borde y bloquear la elección si ocultan un incumplimiento. Entre umbrales aptos del primer paso que cumple, preferir menos pérdidas, más repeticiones evitadas, menos silencios y menor umbral, en ese orden. Dentro del paso 3 probar primero el combinado fijo, luego TSPulse solo y al final la cabeza si procede. Solo los candidatos que pasan recuperación pueden elegirse. Publicar todos los intentos y las exclusiones. GlobalSTD, enfriamiento, archivo congelado, memoria vacía, sin contraste y clase verdadera son comparaciones secundarias. El azar de silencios no corrige la selección.
4. **Transferir una vez a entrenamiento de Mission2**, únicamente si se aprueba una fase nueva tras cerrar su protocolo vigente. Guardar primero la elección de Mission1. Mantener los tres semestres entre 2000-04-01 y 2001-10-01, rejilla de 18 s, archivo y escalas del prefijo local. Transportar regla y umbral sin retoques. Para la versión aprendida distinguir transferir el algoritmo (reestimar pesos con cada prefijo local) de transportar pesos literales. Recomiendo lo primero. Como comprobación secundaria de lo segundo, fijar pesos del prefijo de Mission1 anterior a 2000-04-01 para no usar fechas posteriores, y declarar inviable si falta algún grupo. Los relojes están anonimizados. Se comparan canales dentro de cada misión y solo se trasladan pesos de componentes. No emparejar sensores o clases por número. No usar Mission2 para volver a elegir ni invertir la dirección tras ver el resultado.
5. **Comprobar al final.** Mission1 de entrenamiento se ha visto tres veces y Mission2 ya se está viendo. Ni los cortes temporales ni una transferencia posterior restauran independencia. Solo quedan sin evaluar los dos tests para esta memoria. Ya se conocen recuentos de etiquetas. Congelar juntos código, configuración, ajuste final en cada prefijo completo, controles y salidas secundarias antes de abrir ninguno. El ejecutable debe rechazar cualquier discrepancia. Una ejecución principal por misión, sin adaptar la segunda a la primera. Ante un error conservar ambas salidas y documentarlo. Mission1 full sigue siendo principal. En Mission2 el número de averías del diseño impide alcanzar el mínimo de 10, por lo que solo cabe describir repeticiones y pérdidas. No afirmar seguridad operativa.

## Coste y antecedentes

Con 14 GB de RAM y 2–3 GB libres, usar NumPy y pandas ya instalados para los dos primeros pasos. Reutilizar avisos y descriptores por ventana, leer la rejilla en disco por bloques y acumular medias por consulta sin construir un tensor de todas las parejas. La primera ronda documentó 2,2 GB de pico. No dar por hecho que cabe junto al modelo. Separar extracción, cálculo de distancias y simulación en procesos sucesivos. Si el pico se aproxima a la memoria libre, llevar la ejecución completa al PC de 32 GB.

TSPulse requiere permiso para añadir PyTorch, granite-tsfm y sus dependencias, entre ellas transformers y safetensors. No hace falta scikit-learn para los pesos. Con lote 1 y 58 canales el estudio sintético anterior registró 442,7 MiB y unos 73 ms por ventana en CPU. Un vector en formato float32 ocupa 58 × 240 × 4 = 55.680 bytes. Mil ventanas supondrían unos 56 MB y 73 s solo de inferencia, estimación sin lectura ni preparación. Guardar vectores localmente por revisión, recorte, máscara y misión. Probar la RTX 3050 Ti solo si la inferencia domina el tiempo total y ya se dispone del entorno autorizado. Comparar tiempo completo y decisiones con CPU sobre las mismas entradas sintéticas antes de cambiar. Sin ventaja clara quedarse en CPU.

Dos antecedentes orientan las comparaciones.

- [Tang, Liu y Long, *Interpretable Time-series Classification on Few-shot Samples*](https://arxiv.org/pdf/2006.02031), sección III. Aprenden distancias a prototipos de clase y muestran fragmentos discriminativos y ejemplos representativos. Aquí interesa comprobar el valor de fragmentos cortos y enseñar un precedente real. Suponer tipos conocidos para cada respuesta cambiaría el problema.
- [Wang y Chen, *Online reduction of chattering alarms due to random noise and oscillation*](https://skoge.folk.ntnu.no/prost/proceedings/ifac2014/media/files/0114.pdf), IFAC 2014. Usan duraciones e intervalos para detectar conmutaciones repetidas y aplicar temporizadores. Justifica comparar con una regla temporal barata. Reconocer una rutina separada por días y preservar averías de su misma clase exige otra comprobación.

## Cuándo terminar y qué entregar

Parar si el límite optimista hace inalcanzable la mitad, si el primer candidato sencillo cumple o si se agotan los pasos permitidos. Parar la búsqueda no elimina las comparaciones descriptivas comprometidas. No ampliar umbrales, ventanas ni modelos por quedarse a un evento. Si ninguno pasa, registrar «sin candidato elegible», mantener la emisión por defecto y no gastar el test en escoger un sustituto. Acordar con el usuario si se congela igualmente una evaluación descriptiva de los métodos originales.

El informe separará falta de precedentes, errores de recuperación, confusiones dentro de clase, abstenciones y pérdidas finales con sus IDs. Repetir como sensibilidad los errores de operador ya previstos. Si mejora el vecino pero se siguen perdiendo averías, la conclusión defendible es que en este entrenamiento reconocer rutinas no bastó para autorizar silencios. Quedaría una herramienta que muestra casos parecidos para revisión humana. Su utilidad para el operador también requeriría evaluación.

### Reparto propuesto

Cada fila de implementación empieza por pruebas sintéticas. Mantener intactos evaluador, asociación, operador, particiones y dependencias sin permiso. Otra persona o modelo de otro proveedor revisará la memoria.

| Tarea | Dificultad | Comprobación para cerrarla |
|---|---|---|
| Registrar decisiones y protocolo | Básica | Lista cerrada de candidatos y tabla de elegibilidad con 12/25 y 13/25, una y dos pérdidas, 99 y 100 sorteos de 2.000 |
| Construir el banco por ID | Exigente | Cinco recortes y tres avisos del mismo evento dan un puesto y un voto. Cambiar el futuro o responder justo en t no cambia la decisión |
| Calcular R, C y azar | Media | Archivo sintético de dos normales y una avería, un solo normal correcto, da azar 1/3 para R y 2/3 para C |
| Comprobar recortes y referencia | Media | Pulso desplazado, señal invertida y referencia contaminada dan los cambios calculados a mano |
| Ponderar componentes | Media | D igual a N da peso 1, falta de parejas activa el respaldo y permutar canales juntos no cambia la distancia |
| Extraer TSPulse, si se autoriza | Exigente | 512 entradas por canal, máscara, doble ejecución idéntica y contraste entre amplitudes sintéticas |
| Integrar selección y transferencia | Exigente | Dos pérdidas de SMED descalifican aunque GlobalSTD vaya bien. Alterar Mission2 no cambia la elección |
| Revisar registros e informe | Básica | Cada cifra se rastrea a IDs, semilla, versiones y commit. Se distinguen exploración, sintéticos y prueba final |

## Decisiones del usuario
El 27 de diciembre de 2026, antes de medir ningún candidato, el usuario aprobó:

1. Elegir solo con SMED y con la misma regla con la que se juzga: como mucho 1 avería perdida, no el 10 %.
2. Probar como máximo cinco variantes nuevas. Si ninguna cumple, se publica «sin candidato elegible».
3. Instalar TSPulse y sus dependencias, entre ellas PyTorch, solo al llegar al paso 3.
4. Transferir el candidato elegido una sola vez al entrenamiento de Mission2, sin retocarlo después.

El archivo histórico y las respuestas binarias son los supuestos del diseño original y no cambian. **El test sigue sin autorizarse:** hay que preguntar antes de usarlo.
