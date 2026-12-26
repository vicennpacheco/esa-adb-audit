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

## Si la memoria calla un aviso por error, ¿qué peligro hay? (PR 6)
> *(pendiente)*
