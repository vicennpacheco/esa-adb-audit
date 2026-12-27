# Repaso de entrevista: fases 1 y 2

Las respuestas son del usuario, con sus palabras.

## ¿Por qué importa que un detector avise de cosas normales? (idea del proyecto)
> Porque satura al operador.

## ¿Por qué agrupar las anotaciones por evento? (PR 5)
> Porque contaríamos la misma avería muchas veces y saldría falseado.

*Dato:* en Mission1, las 55 averías del test ocupan 570 filas. Las 8 más grandes suman 293, más de la mitad.

## ¿Por qué decidir tras una espera fija y no al final del episodio? (PR 8)
> Porque si esperamos al final, el operador se entera demasiado tarde.

*Se puede añadir:* en ese momento nadie sabe cuándo acabará. Usar el final sería mirar el futuro (*data leakage*).

## ¿Por qué reducir la repetición un 100 % no demuestra nada? (PR 4)
> Porque si silencia todo, también se pierden las averías reales.

## ¿Qué hace la memoria cuando llega un aviso que no ha visto antes? (idea del proyecto)
> Lo guarda, pero avisa.

*Matiz:* lo guarda cuando el operador responde, junto con su respuesta («normal» o «avería»).

## Si la memoria calla una avería por error, ¿puede darse cuenta? (PR 6)
> No, porque al operador no le llega el aviso y no puede responder.

*Dato:* en la clase 22 (Mission1, entrenamiento), una memoria tosca que callara toda la clase tras el primer «normal» perdería 14 de las 17 averías. Es un ejemplo, no nuestra memoria.

## ¿Por qué comprobar la huella antes de abrir los sensores, y no después? (PR 7)
> Porque si está modificado, al abrirlo ya podría ejecutar código malo y meter algún malware.

*Matiz:* la huella demuestra que tenemos el mismo archivo que publicó la ESA. No demuestra que sea inofensivo: en la ESA confiamos.

## Si otros ya tuvieron la idea de la memoria, ¿qué aporta tu proyecto? (PR 10)
> Mi proyecto enseña tanto lo bueno como lo malo.

*Se puede añadir:* lo bueno son los avisos repetidos que quita, y lo malo, las averías que calla. KP Labs probó la idea para la ESA, pero escribió que no la midió («we did not assess it quantitatively in this study»).

## ¿Por qué repetir primero un resultado que ya se conoce? (PR 9)
> Porque si ya se conoce, así vemos si hemos fallado.

*Dato:* repetimos el resultado oficial de GlobalSTD en Mission1 light y coincide: 7 de 29 averías y F0,5 de 0,211.
