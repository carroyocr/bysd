# Publicar Backyard en la Connect IQ Store

Estado y guía de la ficha de Garmin. Actualizado el 30 de noviembre de 2026 (1.17.0 lista para subir; 1.16.0 publicada).

**Solo va a la tienda la app de reloj.** El campo de datos se compila y
funciona, pero se decidió el 26 de agosto de 2026 **no publicarlo**: se queda
en el repo, sin ficha. Los textos que había preparados para su ficha siguen
abajo por si algún día cambia la decisión.

## Estado — la 1.17.0, lista para subir

30 de noviembre de 2026. Un usuario de la tienda (Aakash Bisht, Instinct 2
Solar) escribió por el formulario que «al editar los ajustes la app no
funcionaba»: no había dado con que Manual era el `-2` del ajuste de hora
de salida en Garmin Connect, y hasta que lo puso la app no hacía lo que
esperaba. La regla que sale de ahí: **en el teléfono no hay códigos, hay
listas.**

- La hora de salida pasa a **tres listas**: «Modo de salida» (Auto · Manual
  · Hora fija) y, para la hora fija, «Hora fija: hora» (00:00…23:00) y
  «Hora fija: minuto» (00…55, de cinco en cinco, como la rueda del reloj).
  Son las propiedades `startMode`, `startHour` y `startMinute`;
  `RaceState.leerAjustes` las traduce a la forma interna de siempre
  (`horaSalida`: HHMM, -1 Auto, -2 Manual) y `RaceState.guardarSalida` es
  el único sitio por el que el reloj —menús, rueda y atajos— las escribe.
- `startTime` sigue declarado en `properties.xml` pero fuera de
  `settings.xml`: es donde las versiones anteriores guardaron la salida, y
  la primera lectura tras actualizar lo traslada a las tres listas y lo
  deja en -1. Quien tenía una hora fija puesta la conserva.
- Las seis pantallas de carrera pasan de «posición (0 la oculta)» a una
  lista: Oculta · 1 · … · 6. Mismos valores por debajo; el catálogo del
  reloj no cambia.

Sin cambio en la lista de relojes. Compilada con el SDK 9.3. Los manuales
ES/EN describen los ajustes nuevos. Al publicar, avisar a Aakash.

Novedades para la ficha:

- ES: «Los ajustes del teléfono ya son listas: modo de salida, hora y minuto, y la posición de cada pantalla.»
- EN: "Phone settings are now lists: start mode, hour and minute, and each screen's position."

## Estado — la 1.16.0, publicada

22 de noviembre de 2026. Tres reseñas de la tienda sobre la 1.15.1, las tres
atendidas:

- **Aymeric** («l'utilisation du bouton back arrête l'activité»): en carrera
  BACK se atendía como tecla (`onKey`, el LAP) y el comportamiento `onBack`
  devolvía `false` para que un roce lateral no marcara; en los relojes cuyo
  firmware entrega el botón por `onBack`, eso era el BACK de siempre:
  sacar la única vista y cerrar la app con la grabación abierta. Ahora
  `onBack` se traga el evento mientras hay sesión, sin marcar vuelta.
- **Antoine De Gieter** («stop recording during rest, the GPS trace in the
  base camp is a mess»): ajuste **«Pausar GPS al descansar»**, puesto de
  fábrica. De la marca del yard a la campana la sesión queda parada
  (`Session.stop()`, la pausa de Connect IQ) y la campana la reanuda; en el
  FIT no se abre tramo en esa campana, así cada vuelta de Garmin Connect es
  lo corrido de un yard. La cuenta de la carrera no cambia: la lleva el
  reloj de pared.
- **Daniel Cariaga** («quiero que me marque km a km»): ajuste **«Aviso cada
  km/mi»**, apagado de fábrica. En cada kilómetro (o milla, según el reloj)
  del yard, vibración corta y una pantalla emergente de cinco segundos con el
  tiempo del tramo, que se retira sola o con cualquier cambio de página. No
  toca el FIT: el yard sigue siendo la vuelta.

Sin cambio en la lista de relojes. Compilada con el SDK 9.3. Los manuales
ES/EN llevan los dos ajustes.

Novedades para la ficha:

- ES: «El GPS se pausa mientras descansas, aviso opcional cada km y BACK ya no cierra la carrera.»
- EN: "GPS pauses while you rest, optional alert every km, and BACK no longer ends your race."

## Estado — la 1.15.1, lista para subir

8 de noviembre de 2026. **Se sube como 1.15.1**: el primer paquete de la
1.15.0 —el de la salida Manual sin los atajos— se subió al portal sin llegar
a publicarse, y el portal no admite otro paquete con el mismo número aunque
no se haya publicado (como pasó con la 1.9.0 y la 1.9.1). La 1.15.1 es la
1.15.0 completa, con los atajos; en la ficha irá solo ese número.

 Entra la **salida Manual**, a petición de un usuario
de la tienda (Sebastien Laffineur, por el formulario de contacto de Connect
IQ): en su carrera el director da la salida cuando la da, y las campanas van
cada hora desde ese momento, no desde la hora en punto. Hasta ahora la app
no podía hacer eso: en Auto redondeaba START a la hora en punto (salir a las
8:03 ponía la campana a las 9:00, no a las 9:03) y la hora fija exigía que
el reloj del corredor y el de la organización coincidieran. Con Manual,
**START es la campana del yard 1** y las siguientes caen cada yard desde
ese instante; no hay calentamiento ni arranque solo. Se elige en el menú de
la hora de salida (Auto · Manual · Hora fija), con el botón de menú en la
rueda de la hora al abrir la app, o desde el teléfono con `-2` en el ajuste
de la hora de salida (`-1` sigue siendo Auto). Sin cambio en la lista de
relojes. Compilada con el SDK 9.3. Los manuales ES/EN llevan la opción.

Novedades para la ficha:

- ES: «Salida Manual: la campana del yard 1 suena cuando pulsas START.»
- EN: "Manual start: the yard 1 bell rings when you press START."

Además, dos atajos para la salida que se retrasa cuando ya estás en la
línea: en la línea de salida, **DOWN alterna Auto y Manual** de una
pulsación (y el toque en la línea del modo, en los táctiles); y en el
calentamiento, el menú de START lleva **«Dar la salida ahora»**, que
resella la campana del yard 1 en ese instante. Lo que no se puede arreglar
es pulsar START en Auto justo con una salida pocos minutos tarde: la app ya
dio la campana por sonada a la hora en punto. El manual lo dice.

## Estado — la 1.14.0, publicada

2 de noviembre de 2026. Entra el **Enduro 4** (`enduro4`), a petición de un
usuario de la tienda: misma pantalla que el Enduro 3 (280 × 280 MIP), icono
de 40 px. Y con él los otros relojes nuevos del **SDK 9.3** que cumplen las
reglas: **Approach S72 43 y 47 mm** y **MARQ Gen 3** (AMOLED de 416 y 454 px,
la misma pantalla que los fēnix 8). Solo cambia la lista de relojes. Compilada
con el SDK 9.3, el primero que los trae (hubo que bajarlo en el SdkManager
junto con los dispositivos): **115 relojes, 185 builds**, sin error ni aviso.

Novedades para la ficha:

- ES: «Compatible con el Enduro 4, los Approach S72 y el MARQ Gen 3.»
- EN: "Adds support for the Enduro 4, the Approach S72 and the MARQ Gen 3."

## Estado — la 1.13.0, lista para subir

13 de octubre de 2026. «Yard auto Meta» marcaba la vuelta en cuanto el
corredor entraba en los 30 m del punto de salida con **media vuelta** hecha:
en un circuito que pasa por la meta a mitad de recorrido —un ocho, una ida y
vuelta— la marcaba antes de tiempo, y como esa medida corta entraba en la
calibración (80–120 % del objetivo), el umbral bajaba con ella en las vueltas
siguientes. Desde la 1.13.0 exige el **90 %** de la vuelta
(`RaceState.KM_MINIMOS_META`). Sin cambio en ajustes ni en el disparador por
distancia. Lleva también lo de la 1.12.0, que no se llegó a subir.

## Estado — la 1.12.0, lista para subir

Un corredor, tras unos días de uso (8 de octubre de 2026): en los últimos
tres minutos el corral tapaba todas las pantallas, también a quien seguía en
el circuito y quería saber si llegaba. Desde la 1.12.0 el corral se impone
de lleno solo a quien **ya marcó** la vuelta (descansa) y antes de la salida;
a quien sigue en el circuito le salta cinco segundos en cada umbral (3, 2,
1), con la vibración, y se retira —cualquier botón lo quita antes—, mientras
los aros del Margen y de la Vuelta van del color del corral. Marcar dentro de
esos tres minutos lo deja fijo desde ese momento. Vibraciones y ajustes, sin
cambio. Está en `MainView.onUpdate` (`_corralPasajero`).

## Estado — la 1.11.0, publicada

Tercera ronda de Denis (Forerunner 255), ya con la 1.10.0 instalada, 8 de
octubre de 2026. La da por buena y pide dos cosas de la pantalla Margen, las
dos hechas:

- **Fuera la línea «hecho / objetivo»** («4.1 / 6.7 km»): estaba tres veces
  —el aro de dentro, la línea «Faltan…» y la página Yard— y le robaba sitio
  al ritmo. El objetivo calibrado ya no sale en cifra en ninguna pantalla;
  sigue mandando en el aro y en «Faltan».
- **El ritmo actual, más grande.** Pidió un 10 %; en Garmin las fuentes van
  por escalones, así que la línea sube uno: de XTINY a TINY, y a SMALL con el
  texto grande (`Tema.fuente()` aprende el escalón TINY → SMALL). Al ir
  sola, cabe con su unidad también en grande, que la 1.10.0 había tenido que
  quitar.

El cálculo del margen no se toca: sigue con el ritmo medio asentado, que es
lo que él mismo confirma que quiere.

## Estado — la 1.10.0, publicada

Segunda ronda de Denis (Forerunner 255) con la 1.9.x, 7 de octubre de 2026.
Cinco cosas:

- **En MIP, el texto va en tinta pura.** El reloj dice si su pantalla pide
  protección contra el quemado (solo las AMOLED); en las demás `Tema.tenue()`
  devuelve la tinta y `apagado()` sube un punto. Las AMOLED conservan sus dos
  grises. El aro del tiempo del Margen va en tinta en MIP por lo mismo.
- **Las páginas de una cifra suben la cifra** (Yard, Margen, Total, Reloj) y
  bajan las dos líneas de contexto hacia la mitad de la esfera, donde la
  cuerda es ancha: así el texto grande también les llega a ellas. Las
  pantallas que se imponen (corral, descanso, aviso, calentamiento) siguen
  con la cifra en el centro.
- **El Margen enseña el ritmo actual**, no el medio del yard; el cálculo del
  margen sigue con el medio asentado, que es el que decide si se llega.
- **Ajuste «Margen de seguridad»** (minutos, 0 a 60, de fábrica 0): se resta
  al margen antes de enseñarlo y colorearlo. En `RaceState.margenSegundos`,
  compartido con el campo de datos. También en el menú del reloj.
- Con el texto grande, la línea del Margen pierde la unidad del ritmo para
  caber.

## Estado — la 1.9.2, para alinear el número con la tienda

La 1.9.0 se subió al portal el 7 de octubre de 2026 con el número **1.9.1**
escrito a mano en la ficha, así que la tienda dice 1.9.1 y el reloj decía
1.9.0. La **1.9.2** es el mismo código con el número al día en «Acerca de» y
en el manual; se sube con las notas de abajo y de ahí en adelante el número
de la ficha es el de `AcercaView.VERSION`.

## Estado — la 1.9.0, publicada (como 1.9.1 en la tienda)

La **1.9.0** responde a la primera prueba de Denis con la 1.8.0 en su
Forerunner 255 (7 de octubre de 2026): el gris de las líneas de pie casi no
se leía en la MIP, y los rótulos se le quedaban pequeños. Dos cambios:

- **El texto nunca va en el gris apagado.** Ese gris queda solo para lo
  dibujado (aros de fondo, líneas del marco, migas); todo el texto
  secundario va en el gris medio, en los dos temas.
- **Ajuste «Tamaño de texto»**, normal o grande, en Garmin Connect y en el
  menú del reloj. Con grande cada fuente sube un escalón (rótulos de XTINY a
  TINY, cifras de MEDIUM a HOT, cuadrícula de MILD a MEDIUM) y, donde no
  cabe en la cuerda de la esfera, vuelve a la de siempre. Las fuentes que ya
  son las más gruesas del reloj no suben. Lo decide `Tema.fuente()` y lo
  comprueban los `_txt` de `MainView` y `StartView`.

Y el **QR de «Acerca de» pasa al manual del corredor** (`/garmin`); hasta la
1.8.0 llevaba a la raíz del sitio. Denis sugirió un enlace de Buy Me a
Coffee y se probó en el QR, pero **la tienda de Garmin obliga a marcar
«Payment Required» a cualquier app que pida propinas o donaciones**, aunque
sea gratis, y marcarlo corta las actualizaciones a quien ya la tiene
instalada (lo confirma el propio formulario del portal y un rechazo en el
foro de desarrolladores, febrero de 2024, por el reglamento DSA). Así que la
invitación al café vive en el manual, fuera de Garmin, y en la ficha se
marca **No** en Monetization. **Ni la app ni la descripción de la tienda
deben mencionar donaciones.**

Pendiente de Denis: si lo que quería era un tema sin color, blanco y negro
puro.

## Estado — la 1.8.0, publicada

La **1.8.0** trae el **fondo claro**: un ajuste nuevo, «Fondo» (oscuro o
claro), en Garmin Connect y en el menú del reloj. Lo pidió Denis, un
usuario de la tienda con Forerunner 255 (pantalla MIP, donde el negro se ve
apagado), el 6 de octubre de 2026. Paquete en `build/backyard.iq`: 181
builds de 111 relojes, sin un solo aviso.

El tema vive en `app/source/Tema.mc`: las vistas no nombran el negro ni el
blanco, piden fondo, tinta y grises. Los colores con significado (naranja,
semáforo del corral, rojo, azul) son iguales en los dos temas; el verde
pasa a verde oscuro sobre blanco, y el amarillo del corral se escribe en
tinta, porque amarillo sobre blanco no se lee. El emblema de arranque se
queda sobre negro: el bitmap lo trae pintado.

## Estado — la 1.7.0, publicada

La **1.7.0 salió a la Connect IQ Store** (septiembre de 2026): **181 builds de
111 relojes**, sin un solo aviso. Siguió a la 1.6.0, que también se publicó
(la hora de salida al abrir y el arranque solo), y le sumó el manejo de los
relojes táctiles: la pantalla solo mueve la rueda, enciende ajustes o cambia
de pantalla, y START y LAP son solo los botones.

**Lo que se aprendió del táctil, medido en el simulador del fēnix 8:** un
toque llega PRIMERO como `onSelect` (el START) y deslizar a la derecha como
`onBack` (el LAP); solo si esos devuelven `false` llega el evento crudo,
`onTap` o `onSwipe`. Los botones siguen el mismo camino y acaban en `onKey`
(`KEY_ENTER` el START, `KEY_ESC` el LAP). Por eso los delegados atienden los
botones en `onKey` y devuelven `false` en `onSelect` y `onBack`.

## Estado — la 1.5.0, publicada

La **1.5.0 salió a la Connect IQ Store el 9 de septiembre de 2026**: **181
builds de 111 relojes**, sin un solo error ni aviso. Entra la generación
**fēnix 9** al completo —siete modelos— a petición de un usuario de la tienda
que pidió el fēnix 9 Pro para noviembre.

Trae la **primera familia de pantalla nueva del proyecto**, `round-466x466`
(el fēnix 9 Pro 51 mm). No hizo falta dibujar nada: el emblema de 380 px le
entra centrado igual que en la de 454.

**Una actualización no se sube por «Upload an App».** Esa pantalla es para una
app nueva y rechaza el `.iq` con «The manifest app ID is already in use by
another app», que es correcto: la ficha ya existe. Las versiones nuevas van
desde el panel, abriendo la app en la lista.

## Estado — la 1.4.1, publicada

La **1.4.1 salió a la Connect IQ Store el 27 de agosto de 2026**:
`build/backyard.iq`, 174 builds de los 104 relojes, sin un solo error ni aviso.
Es la primera versión desde la 1.1.0 que cambia el comportamiento de la app y
no la lista de relojes: el margen deja de callarse el primer kilómetro de cada
vuelta, Margen pasa a ser la primera pantalla y la meta automática viene
puesta. Las novedades tal como se pegaron en el portal, más abajo.

## Estado — la 1.4.0, publicada

La **1.4.0 salió a la Connect IQ Store el 26 de agosto de 2026**: 104 relojes y
174 builds. La ficha es «Backyard Ultra — lap, pace & rest», con descripción en
inglés y en español, y pesa 136 KB.

- App: `https://apps.garmin.com/en-US/apps/39077413-5fe7-438d-b932-d85cea576a0f`
  (y `es-ES` para la española). **El segmento de idioma es obligatorio**: sin él
  la ficha no carga, se queda en la portada de la tienda.
- El id de la tienda **no es** el del `manifest.xml`: Garmin asigna el suyo.
- Versión inicial en tienda: 24 de agosto de 2026, con la 1.3.0.

## Estado técnico — listo

- La **app** (`backyard.iq`) y el **campo de datos** (`backyard-margen.iq`)
  compilan para los **174 builds** de los 104 dispositivos, **sin un solo
  error**. Los paquetes de tienda están en `garmin/build/*.iq`. A la tienda
  sube solo el primero.
- Firma con la developer key de `~/Proyectos/bysd-secretos/garmin/`.
- **Sin un solo aviso**, tampoco los del icono del lanzador: hay un icono por
  talla y cada reloj mapea al suyo. Ver la sección al final.

## Reparto de tareas

**Yo (hecho o automatizable):**
- Paquetes `.iq` de tienda generados. ✅
- Textos de la ficha (abajo). ✅
- Iconos por talla, si se decide hacerlos (mejora de calidad, no bloquea).

**Tú (requiere tu cuenta e identidad):**
1. Crear la **cuenta de desarrollador** en https://developer.garmin.com
   (gratis; hay una verificación de desarrollador que puede tardar).
2. **Capturas de pantalla** de cada producto (del reloj o del simulador).
3. Subir cada `.iq`, rellenar la ficha, aceptar los términos y **enviar a
   revisión**. La revisión de Garmin tarda unos días.

Serían **dos fichas separadas**: la app y el campo de datos son productos
distintos con su propio id. Comparten la mitad del código, pero en la tienda
irían por separado. Hoy solo hay ficha de la app.

## El manual, y donde se enlaza

El manual del corredor vive en el sitio, no en la tienda:

- `backyardultrasantodomingo.com/garmin` — español
- `backyardultrasantodomingo.com/garmin/en` — inglés

Se genera desde `garmin/manual/` con `python3 generar.py`, que escribe a la vez
la versión del sitio (en `frontend/public/garmin/`) y la de Artifact. Las dos
salen del mismo fuente, así que no pueden separarse. Publicarlo es desplegar el
frontend: los archivos viajan en el build de CRA, y `render.yaml` lleva las
reglas de reescritura por delante del comodín de la SPA.

**Dónde poner el enlace en la ficha**, y conviene que sea en los dos sitios:

1. **En la descripción**, una línea al final: «Manual completo:
   backyardultrasantodomingo.com/garmin». Es lo único que se ve seguro.
2. **En el campo de sitio web / soporte del portal**, que la tienda muestra
   como enlace en la ficha. El nombre exacto del campo hay que verlo en el
   portal — no está comprobado aquí.

Lo que **no** hay que enlazar es la URL de Artifact: es privada por defecto,
vive en `claude.ai` y puede pedir sesión. Sirve para revisar el manual, no
para enseñárselo a un corredor.

## Pasos en el portal (para cada producto)

1. Entra al portal con tu cuenta. **Las URL llevan segmento de idioma**, igual
   que la ficha pública, y además `/developer` a secas no existe:
   - Gestionar y **actualizar** una app ya publicada:
     `https://apps.garmin.com/en-US/developer/dashboard`
   - Subir una app **nueva**: `https://apps.garmin.com/en-US/developer/upload`

   `https://apps.garmin.com/developer` da un 404 que no explica nada. Las dos
   buenas salen del botón «Submit an App» de
   `https://developer.garmin.com/connect-iq/submit-an-app/`, y comprobadas el
   9 de septiembre de 2026: redirigen al SSO de Garmin con su `returnTo`.
2. **Upload an App** → sube el `.iq` correspondiente.
3. Rellena la ficha con los textos de abajo (nombre, resumen, descripción).
4. Elige **categoría** (Activity Tracking / Running) y las **capturas**.
5. Marca los **países** (los nuevos desarrolladores arrancan sin la UE; se
   amplía después).
6. Acepta los términos y **envía a revisión**.

Para una **beta**, hoy la beta de la tienda solo la descarga el propio
desarrollador; para que la prueben otros corredores, el reparto del `.prg`
por cable sigue siendo el camino. Ver el README para instalar por USB.

---

## Novedades de la versión 1.17.0 (para el campo "What's New")

**ES**

> - Los ajustes del teléfono ya no llevan códigos: el **modo de salida** se
>   elige en una lista (Auto, Manual u Hora fija) y la hora fija tiene su
>   hora y su minuto en listas. Lo que tenías puesto se conserva.
> - La posición de cada pantalla de carrera también es una lista: Oculta o
>   del 1 al 6.

**EN**

> - No more codes in the phone settings: the **start mode** is a list (Auto,
>   Manual or Set time), and the set time has its hour and minute as lists.
>   Whatever you had set is kept.
> - Each race screen's position is a list too: Hidden or 1 to 6.

---

## Novedades de la versión 1.16.0 (para el campo "What's New")

**ES**

> - El GPS se **pausa mientras descansas**: desde que marcas el yard hasta la
>   campana la grabación queda parada, así la traza no recoge el paseo por la
>   carpa ni suma distancia de más. Se reanuda sola con la campana. Se puede
>   apagar en Ajustes («Pausar GPS al descansar»).
> - Nuevo aviso opcional **cada km (o milla)** del yard: vibración corta y
>   cinco segundos en pantalla con el tiempo de ese tramo («Aviso cada
>   km/mi», apagado de fábrica).
> - Arreglado: en algunos relojes el botón BACK cerraba la app en plena
>   carrera. Ahora, con la carrera en marcha, BACK solo marca el yard.

**EN**

> - GPS **pauses while you rest**: from the moment you mark the yard until
>   the bell, recording is paused, so the track doesn't pick up your wander
>   around the tent or add extra distance. It resumes by itself with the
>   bell. Can be turned off in Settings ("Pause GPS during rest").
> - New optional alert **every km (or mile)** of the yard: a short buzz and
>   five seconds on screen with the time for that stretch ("Alert every
>   km/mi", off by default).
> - Fixed: on some watches the BACK button closed the app mid-race. Now,
>   with the race running, BACK only marks the yard.

---

## Novedades de la versión 1.15.1 (para el campo "What's New")

**ES**

> - Nueva opción de salida: **Manual**. Pulsas START cuando el director da
>   la salida y ese momento es la campana del yard 1. Las siguientes
>   campanas suenan cada yard contado desde ahí, aunque la carrera no haya
>   salido a la hora en punto. Auto y Hora fija siguen como antes.
> - Si la salida se retrasa cuando ya estás en la línea: DOWN cambia a
>   Manual al instante. Y si ya habías pulsado START y estás en
>   Calentamiento, el menú de START tiene «Dar la salida ahora».

**EN**

> - New start option: **Manual**. Press START when the race director gives
>   the start, and that moment is the yard 1 bell. Every following bell
>   rings one yard later, counted from there, even if the race didn't start
>   on the hour. Auto and Set time work as before.
> - If the start runs late while you're already on the line: DOWN switches
>   to Manual at once. And if you had already pressed START and
>   you're in Warm-up, the START menu has "Start now".

---

## Novedades de la versión 1.13.0 (para el campo "What's New")

**ES**

> - La meta automática ya no marca al pasar cerca de la salida a mitad de
>   vuelta: ahora exige llevar recorrido el 90 % del circuito, no la mitad.
>   Arregla los recorridos en ocho o de ida y vuelta.
> - Si sigues en el circuito en los últimos tres minutos, el corral ya no te
>   tapa las pantallas: salta un momento en cada aviso (3, 2 y 1 minuto) y
>   vuelve a lo que mirabas. Si ya marcaste, se queda como siempre.

**EN**

> - The automatic finish line no longer marks when you pass near the start
>   mid-loop: it now requires 90 % of the loop covered, not half. Fixes
>   figure-eight and out-and-back courses.
> - If you're still out on the loop in the last three minutes, the corral
>   no longer hides your screens: it pops up briefly at each alert (3, 2
>   and 1 minute) and returns to what you were looking at. If you've
>   already marked, it stays as before.

---

## Novedades de la versión 1.12.0 (para el campo "What's New")

**ES**

> - Si sigues en el circuito en los últimos tres minutos, el corral ya no te
>   tapa las pantallas: salta un momento en cada aviso (3, 2 y 1 minuto) y
>   vuelve a lo que mirabas, con los aros del Margen y de la Vuelta en su
>   color. Si ya marcaste, se queda como siempre.

**EN**

> - If you're still out on the loop in the last three minutes, the corral
>   no longer hides your screens: it pops up briefly at each alert (3, 2
>   and 1 minute) and returns to what you were looking at, with the Margin
>   and Lap rings in its colour. If you've already marked, it stays as before.

---

## Novedades de la versión 1.11.0 (para el campo "What's New")

**ES**

> - La pantalla de Margen enseña el ritmo actual más grande, con su unidad
>   también en texto grande.
> - Fuera la línea «hecho / objetivo» de esa pantalla: lo recorrido ya lo
>   cuenta el aro y lo da exacto la página Yard.

**EN**

> - The Margin screen shows your current pace larger, with its unit also in
>   large text.
> - The «done / target» line is gone from that screen: the ring already
>   shows the distance covered and the Yard screen gives it exactly.

---

## Novedades de la versión 1.10.0 (para el campo "What's New")

**ES**

> - Nuevo ajuste «Margen de seguridad»: los minutos que quieras reservar se
>   restan al margen antes de enseñarlo.
> - La pantalla de Margen enseña el ritmo actual, no el medio del yard.
> - En relojes de pantalla MIP (Forerunner 255/955, fēnix 7, Instinct) todo
>   el texto va en tinta pura, sin grises.
> - Las pantallas de una cifra suben la cifra y dan más sitio a las líneas de
>   abajo, que con el texto grande ahora también crecen.

**EN**

> - New «Safety margin» setting: the minutes you want in reserve are taken
>   off the margin before it is shown.
> - The Margin screen shows your current pace instead of the yard average.
> - On MIP displays (Forerunner 255/955, fēnix 7, Instinct) all text is pure
>   ink, no greys.
> - Single-figure screens move the figure up and make room for the lines
>   below, which now grow with the large text setting too.

---

## Novedades de la versión 1.9.2 (para el campo "What's New")

**ES**

> - El número de versión que enseña el reloj coincide con el de la tienda.

**EN**

> - The version number shown on the watch now matches the store.

---

## Novedades de la versión 1.9.0 (para el campo "What's New")

**ES**

> - Nuevo ajuste «Tamaño de texto»: normal o grande. Con grande, rótulos y
>   cifras suben una talla donde caben.
> - El texto secundario (distancia que falta, hora y batería) ya no va en
>   el gris más apagado, que en pantallas MIP costaba leer.
> - El QR de «Acerca de» lleva ahora al manual del corredor, en
>   backyardultrasantodomingo.com/garmin.

**EN**

> - New «Text size» setting: normal or large. With large, labels and figures
>   go up one size wherever they fit.
> - Secondary text (distance to go, time and battery) no longer uses the
>   dimmest grey, which was hard to read on MIP displays.
> - The QR code in «About» now opens the runner's manual at
>   backyardultrasantodomingo.com/garmin.

---

## Novedades de la versión 1.8.0 (para el campo "What's New")

**ES**

> - Nuevo ajuste «Fondo»: oscuro o claro. En relojes de pantalla MIP
>   (Forerunner 255/955, fēnix 7, Instinct) el fondo claro se lee mejor a
>   plena luz; en los AMOLED el oscuro gasta menos batería.
> - Se cambia desde Garmin Connect o en el reloj, en Ajustes del yard.
> - Los colores que avisan (corral, margen, batería baja) son los mismos en
>   los dos fondos.

**EN**

> - New «Background» setting: dark or light. On MIP displays (Forerunner
>   255/955, fēnix 7, Instinct) the light background reads much better in
>   daylight; on AMOLED, dark saves battery.
> - Change it from Garmin Connect or on the watch, under Yard settings.
> - Warning colours (corral, margin, low battery) are the same on both
>   backgrounds.

---

## Novedades de la versión 1.7.0 (para el campo "What's New")

Publicada. La 1.6.0 también salió, así que a la tienda fueron solo las
líneas del táctil.

**ES**

> - Al abrir la app se elige la hora de salida, propuesta en la siguiente hora
>   en punto.
> - La pantalla de salida muestra la hora, la cuenta atrás y la configuración.
> - Si no pulsas START, la carrera arranca sola a la hora de salida.
> - Relojes táctiles: la hora de salida se cambia con el dedo y los ajustes de
>   la pantalla de salida se encienden y apagan tocándolos.
> - En carrera, la pantalla táctil solo cambia de pantalla: la actividad se
>   para con el botón START y la vuelta se marca con el botón LAP, nunca con
>   un roce.
> - Arreglado: en pantallas pequeñas la hora y la batería del calentamiento
>   se salían de la esfera.

**EN**

> - When the app opens you set the start time, suggested as the next full
>   hour.
> - The start screen shows the start time, the countdown and your settings.
> - If you don't press START, the race starts on its own at the start time.
> - Touchscreen watches: set the start time with your finger, and tap the
>   settings on the start screen to turn them on or off.
> - During the race the touchscreen only changes screens: the activity stops
>   only with the START button and yards are marked only with the LAP button,
>   never by an accidental touch.
> - Fixed: on small screens the warm-up time and battery line ran off the
>   edge.

---

## Novedades de la versión 1.6.0 (para el campo "What's New")

Lo primero al abrir la app es la **hora de salida**: la rueda de hora y minutos
viene puesta en la siguiente hora en punto del reloj (a las 11:30, las 12:00),
START confirma y MENU deja Auto. Después, la línea de salida enseña esa hora
con la cuenta atrás, la vuelta y la configuración (en verde lo encendido), y si
nadie pulsa START la carrera **arranca sola** al llegar la hora. De paso, en el
calentamiento de las esferas pequeñas (fēnix 5) la línea de hora y batería ya
no se sale por los lados.

**ES**

> - Al abrir la app se elige la hora de salida, propuesta en la siguiente hora
>   en punto.
> - La pantalla de salida muestra la hora, la cuenta atrás y la configuración.
> - Si no pulsas START, la carrera arranca sola a la hora de salida.
> - Arreglado: en pantallas pequeñas la hora y la batería del calentamiento
>   se salían de la esfera.

**EN**

> - When the app opens you set the start time, suggested as the next full
>   hour.
> - The start screen shows the start time, the countdown and your settings.
> - If you don't press START, the race starts on its own at the start time.
> - Fixed: on small screens the warm-up time and battery line ran off the
>   edge.

---

## Novedades de la versión 1.5.0 (para el campo "What's New")

La generación **fēnix 9** entera, siete modelos, y con ellos la lista pasa de
104 a **111 relojes** y de 174 a **181 builds**. Salió de una petición desde la
tienda: un usuario pidió el fēnix 9 Pro y avisó de que lo necesitaba para
noviembre.

Seis de los siete entraron sin tocar una línea: caen en familias de pantalla
que ya se compilaban (416, 454, y 260 y 280 los Solar) y en tallas de icono que
ya existían. El séptimo, el **9 Pro 51 mm**, estrena la **primera familia de
pantalla nueva del proyecto**, `round-466x466`. Tampoco pidió dibujo: el
emblema de 380 px le entra centrado igual que en la de 454.

Y de paso se cerró un agujero del verificador de dispositivos, que miraba las
líneas de reloj pero no las de familia: una familia nueva sin su regla compila
sin un aviso y se queda con el emblema de 240 px en una pantalla de 466. Ahora
lo caza, y el aviso se probó quitando la regla a mano.

**Sobre si el texto cabe en 466 px**, que era la duda razonable al estrenar
pantalla: el 9 Pro 51 mm usa las **mismas fuentes en píxeles** que los relojes
de 454 (31.5 px la pequeña, 119.8 la numérica media) sobre una pantalla más
ancha, así que proporcionalmente es la más holgada del catálogo —25.70 % contra
el 26.54 % del 416, que era el peor caso—. Medido en los datos del SDK, no
supuesto.

**ES**

> - La generación fēnix 9 al completo: fēnix 9 (43 y 47 mm), fēnix 9 Pro (43,
>   47 y 51 mm) y fēnix 9 Pro Solar (47 y 51 mm).

**EN**

> - The full fēnix 9 generation: fēnix 9 (43 and 47 mm), fēnix 9 Pro (43, 47
>   and 51 mm) and fēnix 9 Pro Solar (47 and 51 mm).

---

## Novedades de la versión 1.4.1 (para el campo "What's New")

La primera versión desde la 1.1.0 que cambia cómo se comporta la app en vez de
a cuántos relojes llega. Todo sale de una salida de prueba del 27 de agosto:
los dos campos de ritmo salían vacíos durante mucho rato y no se entendía por
qué. La razón era un umbral prestado —el margen no se muestra por debajo de un
kilómetro, porque extrapola, y ese mismo mínimo estaba tapando también la
*visualización* del ritmo—, y de ahí salió el resto.

El margen ya no calla ese primer kilómetro: proyecta con una mezcla del ritmo
de la vuelta y el ritmo medio de la carrera, pesada por la distancia recorrida,
así que la cifra sale al minuto y se asienta sola. En el kilómetro vale
exactamente lo que valía antes.

Y un fallo que la publicación de la meta automática dejaba al descubierto: el
punto de meta se tomaba solo al pulsar START, cuando el GPS a menudo no ha
fijado todavía; si no había fijado, la meta automática no marcaba en toda la
carrera y no lo decía. Ahora se repesca en la campana, que es cuando el
corredor está en la línea por definición.

**ES**

> - La pantalla de **Margen** es ahora la primera: es la que se mira mientras
>   se corre.
> - El **ritmo** aparece al minuto de empezar el yard, no al kilómetro. Antes,
>   los dos campos de ritmo se quedaban en blanco los primeros ocho minutos de
>   cada hora.
> - El **margen** también sale al minuto. Mientras el ritmo del yard se
>   asienta, se apoya en el ritmo medio de tu carrera, así que la cifra no
>   salta minutos enteros de una zancada a otra.
> - **Yard auto Meta viene activado**: el circuito de una backyard acaba donde
>   empezó, y marcarlo a mano treinta veces son treinta ocasiones de
>   olvidarlo. El botón LAP sigue funcionando igual.
> - Arreglado: si al dar la salida el GPS todavía no había fijado, la meta
>   automática no marcaba en toda la carrera. Ahora el punto se toma en la
>   campana, contigo en la línea.
> - Si ya tenías la app, estos dos valores de fábrica no tocan tu
>   configuración: se cambian desde los ajustes.

**EN**

> - The **Margin** screen now comes first: it's the one you look at while
>   running.
> - **Pace** now appears a minute into the yard instead of a kilometre in.
>   Both pace fields used to sit blank for the first eight minutes of every
>   hour.
> - The **margin** appears a minute in too. While the yard's own pace settles,
>   it leans on your average race pace, so the figure no longer jumps whole
>   minutes from one stride to the next.
> - **Auto yard at the finish line is now on by default**: a backyard course
>   ends where it started, and marking it by hand thirty times is thirty
>   chances to forget. The LAP button works exactly as before.
> - Fixed: if GPS hadn't locked when you started the race, the automatic
>   finish line never marked a single yard. The point is now taken at the
>   bell, with you standing on the line.
> - If you already had the app, these two new defaults don't touch your
>   settings — change them from Settings.

---

## Novedades de la versión 1.4.0 (para el campo "What's New")

Cincuenta y seis relojes más, y con ellos la lista pasa de 48 a **104
dispositivos** y de 90 a **174 builds**. No es una versión de código: no se
tocó ni una línea de las vistas. Ninguna familia de pantalla es nueva —las
siete de siempre, más el `round-208x208` que no entró— y lo único que hubo que
hacer a mano fueron cuatro iconos del lanzador que no existían: 30, 38 y 54 px,
y uno de 40x33 —no cuadrado— para los vívoactive 3 Music, con el aro centrado
en vez de aplastado.

Entra por fin toda la línea Forerunner moderna, que era el hueco de verdad: el
165, el 170, el 570 en sus dos tallas y el 970. Y con ellos los Venu y
vívoactive que faltaban, los Instinct AMOLED, la familia MARQ entera, los
Descent, los D2 y los Approach — que serán de buceo, aviación o golf, pero por
dentro son multideporte de gama fēnix y graban una carrera igual.

Esta versión **se lleva también todo lo de la 1.3.0**, que nunca llegó a la
tienda: los fēnix MIP, la generación fēnix 5 de 2017, el Forerunner 645 y los
dos arreglos de relojes viejos (`SPORT_RUNNING` y las ruedas de ajustes).

**ES**

> - Cincuenta y seis relojes más: la línea Forerunner moderna al completo
>   (165, 170, 245, 255, 570, 645, 935, 970 y sus versiones Music), Venu,
>   Venu 2 Plus, Venu 3S, Venu 4, vívoactive 3 Music, 4S y 6, Instinct 3
>   AMOLED, la familia MARQ entera, los Descent, los D2 y los Approach.
> - Con la app llega también el campo de datos del margen a todos ellos.

**Ojo, esta segunda línea hay que quitarla de la ficha ya publicada:** el campo
de datos no se publicó, así que promete algo que nadie puede descargar. El
texto corregido, para pegar en el portal, está justo debajo.

**ES (corregido)**

> - Cincuenta y seis relojes más: la línea Forerunner moderna al completo
>   (165, 170, 245, 255, 570, 645, 935, 970 y sus versiones Music), Venu,
>   Venu 2 Plus, Venu 3S, Venu 4, vívoactive 3 Music, 4S y 6, Instinct 3
>   AMOLED, la familia MARQ entera, los Descent, los D2 y los Approach.

**EN (corregido)**

> - Fifty-six more watches: the whole modern Forerunner line (165, 170, 245,
>   255, 570, 645, 935, 970 and their Music versions), Venu, Venu 2 Plus,
>   Venu 3S, Venu 4, vívoactive 3 Music, 4S and 6, Instinct 3 AMOLED, the
>   full MARQ family, the Descent, D2 and Approach ranges.

**EN**

> - Fifty-six more watches: the whole modern Forerunner line (165, 170, 245,
>   255, 570, 645, 935, 970 and their Music versions), Venu, Venu 2 Plus,
>   Venu 3S, Venu 4, vívoactive 3 Music, 4S and 6, Instinct 3 AMOLED, the
>   full MARQ family, the Descent, D2 and Approach ranges.
> - The margin data field reaches all of them too.

---

## Novedades de la versión 1.3.0 (para el campo "What's New")

Dieciocho relojes más, y por primera vez los **fēnix que no son AMOLED**: el
fēnix 8 Solar no podía ni encolar la descarga en la tienda porque el `.iq` no
llevaba build para él. Entra también la generación **fēnix 5 de 2017** —y con
ella el **Forerunner 645** y el 645 Music, que son de la misma cosecha y de la
misma pantalla—, que solo pedía bajar el `minApiLevel` de la app de 3.2.0 a
3.1.0 (el código no usa nada por encima de 3.1). Ninguna familia de pantalla es nueva —218, 240, 260,
280, 390, 416 y 454 px ya estaban resueltas—, pero sí hubo dos arreglos que
solo se ven en relojes viejos: `Activity.SPORT_RUNNING` (no existe antes de
Connect IQ 3.2 y tumbaba la app al dar la salida) y las ruedas de ajustes, que
en las pantallas MIP salían en blanco sobre blanco.

**ES**

> - Dieciocho relojes más: fēnix 8 Solar (47 y 51 mm), fēnix 8 Pro, fēnix E,
>   fēnix 7 Pro, 7S Pro y 7X Pro (también las versiones sin wifi), epix Pro
>   (42, 47 y 51 mm), la generación fēnix 5 de 2017 — fēnix 5, 5S y 5X, con
>   el tactix Charlie y el fēnix Chronos — y el Forerunner 645 y 645 Music.
> - Las ruedas de los ajustes —hora de salida, duración y distancia— se ven
>   ahora en negro con cifras blancas en todos los relojes. En los de pantalla
>   MIP salían en blanco sobre blanco, ilegibles.

**EN**

> - Eighteen more watches: fēnix 8 Solar (47 and 51 mm), fēnix 8 Pro, fēnix E,
>   fēnix 7 Pro, 7S Pro and 7X Pro (no-wifi versions too), epix Pro (42, 47
>   and 51 mm), the 2017 fēnix 5 generation — fēnix 5, 5S and 5X, plus
>   tactix Charlie and fēnix Chronos — and the Forerunner 645 and 645 Music.
> - The settings wheels — start time, lap duration and distance — are now
>   black with white figures on every watch. On MIP screens they came out
>   white on white, unreadable.

---

## Novedades de la versión 1.2.0 (para el campo "What's New")

**ES**

> - Hora de salida definible, el primer ajuste: fija la hora de tu carrera y
>   las campanas quedan ancladas a ella — antes de esa hora todo es
>   calentamiento, y da igual cuándo pulses START. En Auto, el reloj la
>   deduce solo, como hasta ahora.
> - Seis relojes más: fēnix 5 Plus, 5S Plus y 5X Plus, y Forerunner 745,
>   945 y 945 LTE.

**EN**

> - Start time setting, first in the list: set your race's start time and
>   the bells anchor to it — everything before it is warm-up, no matter when
>   you press START. On Auto, the watch works it out by itself, as before.
> - Six more watches: fēnix 5 Plus, 5S Plus and 5X Plus, and Forerunner
>   745, 945 and 945 LTE.

---

## Novedades de la versión 1.1.0 (para el campo "What's New")

El paquete es `build/backyard.iq` (export de los 52 builds). La versión que
declara la app en "Acerca de" es la constante de `AcercaView.mc`: subir de
versión = actualizarla ahí y regenerar el `.iq`.

**ES**

> - La vuelta ahora se llama Yard, como en el evento, en los seis idiomas.
> - Yard automático: por distancia, por llegada a la meta, o ambos — marca el
>   que ocurra primero. Y para el modo totalmente automático, el botón LAP se
>   puede desactivar.
> - Dos pantallas de datos nuevas: Datos por yard (distancia, ritmo y pulso de
>   la vuelta) y Datos totales (solo lo corrido en yards, sin descansos), con
>   aros de color y nombre para distinguirlas de un vistazo.
> - Catálogo de pantallas: cada una se muestra completa antes de decidir si se
>   activa u oculta, desde el propio reloj.
> - Calentamiento como pantalla única: cuenta atrás a la salida, hora de la
>   campana y check de GPS en verde cuando el reloj fija posición.
> - Aviso de inicio: en cada campana, 5 segundos con el número del yard que
>   arranca.
> - Avisos del corral que se sienten a ciegas: 3 vibraciones a 3 minutos, 2 a
>   2, una larga en el último — y ahora también con tonos. Interruptores de
>   vibración y sonido para apagarlos.
> - El último minuto, en negro gigante sobre rojo.
> - Margen más fiel: el circuito se calibra en el momento de marcar el yard.
> - Acerca de, con la versión y un QR al sitio del evento.

**EN**

> - Laps are now called Yards, as at the event, in all six languages.
> - Auto yard: by distance, by reaching the finish line, or both — whichever
>   comes first. For fully automatic use, the LAP button can be disabled.
> - Two new data screens: Yard data (current lap distance, pace, HR) and Total
>   data (yards only, rest time excluded), with colored rings and labels.
> - Screen catalog: preview every screen right on the watch before choosing to
>   show or hide it.
> - Warm-up as a single screen: countdown to the start, bell time, and a GPS
>   check that turns green when position is fixed.
> - Yard start notice: 5 seconds at every bell with the starting yard number.
> - Corral alerts you can feel blind: 3 short buzzes at 3 minutes, 2 at 2, one
>   long in the final minute — now with tones too. Vibration and sound
>   switches to turn them off.
> - The final minute: giant black digits on red.
> - Truer margin: the course calibrates at the moment the yard is marked.
> - About screen with the version and a QR code to the event site.

---

## Textos de la ficha

### App — «Backyard» (watch-app)

**Resumen (una línea)**
- ES: Tu vuelta, tu ritmo y cuánto podrás descansar, hora tras hora de tu backyard ultra.
- EN: Your lap, your pace, and how long you'll get to rest — every hour of your backyard ultra.

**Descripción**

> Backyard es el compañero para el corredor de una backyard ultra —cualquiera—.
> Te dice en qué vuelta vas, cuánto falta para la próxima campana y, lo más
> importante, **si al ritmo que llevas vas a llegar a tiempo para descansar**.
>
> - **El margen**: en cada vuelta calcula cuánto tiempo te sobrará (o te
>   faltará) para cerrar el circuito antes de la campana. Verde: descansas.
>   Rojo: aprieta.
> - **Las campanas van con el reloj de pared**: al dar la salida, el cero se
>   ancla a la hora en punto. Un retraso en la salida no descuadra nada.
> - **Avisos de corral** a los 3, 2 y 1 minuto antes de cada salida.
> - **La vuelta la cierras tú** con LAP —o sola, al volver al punto de salida—;
>   la siguiente la abre la hora, no un botón.
> - **Sin servidor**: funciona igual en una carrera de 200 corredores que en
>   una de 6.
> - **Pensada para durar**: extraordinariamente liviana, para actividades de
>   hasta 120 horas.
>
> Graba tu actividad y la sube a Garmin Connect como cualquier carrera. Ajusta
> la duración y la distancia de la vuelta desde el teléfono o desde el propio
> reloj.

### Campo de datos — «Backyard Margen» (data field) — SIN PUBLICAR

*Decidido el 26-ago-2026: este producto no va a la tienda. Lo que sigue queda
escrito por si la decisión cambia.*

**Resumen (una línea)**
- ES: El margen de tu backyard —cuánto descanso tendrás al ritmo actual— dentro de tu actividad de correr.
- EN: Your backyard margin — how much rest you'll get at your current pace — inside your run activity.

**Descripción**

> ¿Corres una backyard ultra y quieres seguir un trayecto con el mapa de
> Garmin? Usa tu actividad de **Correr** de siempre —con su navegación
> completa— y añade este campo de datos para ver **el margen del backyard**:
> cuánto tiempo te sobrará para descansar al ritmo que llevas.
>
> Se dibuja en tres tallas según el hueco que le dejes en tu pantalla de
> datos: solo la cifra, la cifra con su significado, o la pantalla entera con
> el aro de la vuelta. Verde si descansas, rojo si no llegas, con el aviso del
> corral en los últimos minutos.
>
> Comparte la lógica con la app **Backyard**; elige la app si quieres la
> experiencia completa, o este campo si quieres el margen junto a la
> navegación nativa.

---

## El icono del lanzador — resuelto

Cada dispositivo pide su tamaño de icono (30, 35, 36, 38, 40, 40x33, 54, 56,
60, 62, 65, 70 px). Ya se generó el icono en las **doce tallas** (en
`shared/resources-icon<N>/`) y
cada reloj mapea al suyo en los `monkey.jungle`. Los `.iq` compilan **sin
ningún aviso de icono** — máxima calidad en todos los relojes, sin depender del
escalado de Garmin.

Grupos por tamaño de icono:

| px | dispositivos |
|---|---|
| 30 | vivoactive4s, legacyherocaptainmarvel, legacysagarey |
| 35 | vivoactive4, legacyherofirstavenger, legacysagadarthvader |
| 36 | fenix5s, fenixchronos |
| 38 | instinctcrossoveramoled |
| 40 | fenix5/5x, fenix5plus/5splus/5xplus, fenix6/6pro/6s/6spro/6xpro, fenix7/7s/7x, fenix7pro/7spro/7xpro (+nowifi), fenix8solar47mm/51mm, enduro, enduro3, fr245/245m, fr255/255s/255m/255sm, fr645/645m, fr745, fr935, fr945/945lte, fr955, marq (los 8), d2delta/deltas, descentmk1/mk2/mk2s |
| 40x33 | vivoactive3m, vivoactive3mlte — **el único no cuadrado** |
| 54 | fr165/165m, fr170/170m, fr57042mm, fr70, venu441mm, vivoactive6 |
| 56 | vivoactive5, approachs50 |
| 60 | fenix843mm, fenixe, epix2, epix2pro42mm/47mm/51mm, fr265/265s, venu, venud, marq2, marq2aviator, d2air, d2mach1, descentg2, descentmk343mm/mk351mm, approachs7042mm, instinct3amoled45mm/50mm |
| 62 | instinct2 |
| 65 | fenix847mm, fenix8pro47mm, fr965, fr57047mm, fr970, venu445mm, d2mach2, d2mach2pro |
| 70 | venu2, venu3, venu2plus, venu3s, d2airx10, approachs7047mm |

Hecho el 21 de agosto de 2026 (commit `837c51f`) y ampliado el 26 de agosto
con las cuatro tallas del barrido de dispositivos (30, 38, 54 y 40x33).
