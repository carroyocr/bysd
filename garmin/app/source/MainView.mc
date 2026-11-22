using Toybox.WatchUi as Ui;
using Toybox.Graphics as Gfx;
using Toybox.Lang as Lang;
using Toybox.System as Sys;
using Toybox.Math as Math;
using Toybox.Activity as Activity;
using Toybox.Time as Time;
using Toybox.Position as Position;

// Las pantallas de carrera.
//
// Una sola cifra grande en cada una -salvo la de datos, que es la cuadricula
// clasica de correr-. A las veinte horas, de noche y con la vista cansada,
// solo se lee lo que ocupa media esfera: todo lo demas es contexto que se
// mira cuando sobra tiempo, y en una backyard nunca sobra.
class MainView extends Ui.View {

    // Los ids de pantalla, en el orden de fabrica. El orden real -y cuales se
    // ven- lo deciden los ajustes: estado.ordenPaginas trae los ids visibles
    // ya ordenados, y _pagina es el indice DENTRO de esa lista, no un id.
    enum {
        PAGINA_VUELTA = 0,
        PAGINA_MARGEN = 1,
        PAGINA_DATOS  = 2,
        PAGINA_TUYO   = 3,
        PAGINA_RELOJ  = 4,
        PAGINA_DATOS_VUELTA = 5
    }

    // Cuanto dura el aviso de inicio de vuelta que se impone en la campana.
    static const AVISO_MS = 5000;

    var _estado;
    var _pagina = 0;
    // El aviso de inicio de vuelta: hasta cuando se muestra (reloj de
    // sistema, en ms) y que vuelta ya se aviso, para avisar una sola vez.
    var _avisoHasta = 0;
    var _vueltaAvisada = 0;
    // El corral pasajero, para quien sigue en el circuito: hasta cuando se
    // muestra, el umbral (3, 2 o 1 minuto) que ya salto y en que vuelta.
    var _corralHasta = 0;
    var _umbralMostrado = -1;
    var _vueltaDelCorral = 0;
    // El parcial que ya se retiro -o que un boton quito antes-, por su
    // marca de tiempo: el estado recuerda el ultimo que salto y la vista
    // lo ensena hasta que caduca o hasta que se cambia de pagina.
    var _parcialVisto = 0;
    // Escrito como diccionario para que el comprobador sepa que _s[:clave] es
    // un acceso legitimo y no avise en cada compilacion.
    var _s as Lang.Dictionary = {};

    function initialize(estado) {
        View.initialize();
        _estado = estado;
    }

    function onLayout(dc) {
        // Las cadenas se cargan una vez. La pantalla se repinta cada segundo
        // durante treinta horas: no es sitio para ir a buscar recursos.
        _s = {
            :lap => Ui.loadResource(Rez.Strings.lap),
            :nextStart => Ui.loadResource(Rez.Strings.nextStart),
            :warmup => Ui.loadResource(Rez.Strings.warmup),
            :toTheLine => Ui.loadResource(Rez.Strings.toTheLine),
            :rest => Ui.loadResource(Rez.Strings.rest),
            :running => Ui.loadResource(Rez.Strings.running),
            :margin => Ui.loadResource(Rez.Strings.margin),
            :toGo => Ui.loadResource(Rez.Strings.toGo),
            :distance => Ui.loadResource(Rez.Strings.distance),
            :pace => Ui.loadResource(Rez.Strings.pace),
            :heartRate => Ui.loadResource(Rez.Strings.heartRate),
            :remaining => Ui.loadResource(Rez.Strings.remaining),
            :total => Ui.loadResource(Rez.Strings.total),
            :lapsDone => Ui.loadResource(Rez.Strings.lapsDone),
            :laps => Ui.loadResource(Rez.Strings.laps),
            :clock => Ui.loadResource(Rez.Strings.clock),
            :battery => Ui.loadResource(Rez.Strings.battery),
            :noActivity => Ui.loadResource(Rez.Strings.noActivity),
            :time => Ui.loadResource(Rez.Strings.time),
            :start => Ui.loadResource(Rez.Strings.start),
            :lapStarts => Ui.loadResource(Rez.Strings.lapStarts),
            :split => Ui.loadResource(Rez.Strings.split)
        };
    }

    function avanzar(paso) {
        // Cualquier cambio de pagina salta el aviso de inicio de vuelta y
        // el corral pasajero.
        _avisoHasta = 0;
        _corralHasta = 0;
        _parcialVisto = _estado.parcialEn;
        var n = (_estado.ordenPaginas as Lang.Array<Lang.Number>).size();
        _pagina = (_pagina + paso + n) % n;
    }

    function onUpdate(dc) {
        var w = dc.getWidth();
        var h = dc.getHeight();
        var cx = w / 2;
        var cy = h / 2;
        var radio = (w < h ? w : h) / 2 - 6;

        dc.setColor(Tema.fondo(), Tema.fondo());
        dc.clear();

        // Sin actividad grabando no hay cronometro del que colgar la carrera, y
        // esta app no tiene otro. Se dice y ya: inventar una cuenta atras aqui
        // seria mentir con mucha seguridad aparente.
        //
        // La proyeccion se pide una sola vez y se reparte. Preguntarla en cada
        // pagina abriria un hueco entre la comprobacion y el dibujo: basta que
        // el corredor pare la actividad en ese instante para que lo que aqui
        // era un numero llegue como null a un toFloat().
        //
        // El cast no es adorno: _estado no lleva tipo, asi que lo que devuelve
        // proyeccion() llega aqui como Any y el comprobador no sabe que p[0]
        // es un acceso legitimo. Sin el, dos avisos en cada compilacion.
        var p = _estado.proyeccion();
        if (p == null) {
            _txt(dc, cx, cy, Gfx.FONT_MEDIUM, Tema.tenue(), _s[:noActivity]);
            return;
        }
        var proy = p as Lang.Array<Lang.Number>;
        var vuelta = proy[0];
        var r = proy[1];

        // El corral no es una pagina: se impone. En los ultimos tres minutos
        // de cualquier cuenta atras -la de salida incluida- salta a pantalla
        // completa por encima de la pagina que se este mirando. Se tine con
        // el semaforo (amarillo a 3, naranja a 2, rojo en el ultimo) y vuelve
        // solo cuando suena la campana.
        //
        // Pero se impone de lleno solo a quien ya cerro la vuelta y descansa
        // -ahi lo unico que hay que hacer es llegar a la linea- y antes de la
        // salida, donde no hay nada que navegar. Quien sigue en el circuito
        // tiene otra pregunta, «¿llego o no llego?», y el corral le tapaba la
        // pantalla que la responde (lo pidio un corredor tras unos dias de
        // uso). A el le salta cinco segundos en cada umbral, con la
        // vibracion, y se retira; cualquier boton lo quita antes. Mientras,
        // los aros del Margen y de la Vuelta van del color del corral.
        var aviso = Fmt.colorCorral(r);
        if (aviso != null) {
            if (vuelta == 0 || _estado.marcada() || _corralPasajero(vuelta, r)) {
                _corral(dc, cx, cy, h, radio, vuelta, r, aviso);
                return;
            }
        }

        // El calentamiento es una sola pantalla: antes de la primera campana
        // no hay nada que navegar y solo importa cuando se sale. El corral
        // de los tres minutos finales se impone igual (arriba).
        if (vuelta == 0) {
            _calentamiento(dc, cx, cy, h, radio, r);
            return;
        }

        // El aviso de inicio de vuelta: en cada campana se impone cinco
        // segundos con la vuelta que arranca y se retira solo. Cualquier
        // cambio de pagina lo salta (avanzar lo apaga).
        if (vuelta != _vueltaAvisada) {
            _vueltaAvisada = vuelta;
            _avisoHasta = Sys.getTimer() + AVISO_MS;
        }
        if (_avisoHasta > 0) {
            if (Sys.getTimer() < _avisoHasta) {
                _avisoInicio(dc, cx, cy, h, radio, vuelta);
                return;
            }
            _avisoHasta = 0;
        }

        // Vuelta cerrada con LAP: el corredor llego a meta y descansa. La
        // pantalla se pone verde de esquina a esquina -llegaste, descansa- con
        // el tiempo que falta para la proxima campana y lo acumulado debajo.
        // Se impone igual que el corral, y le cede el sitio cuando faltan tres
        // minutos (el corral se comprueba antes, arriba).
        if (_estado.marcada()) {
            _descanso(dc, cx, cy, h, radio, vuelta, r);
            return;
        }

        // El parcial: al completar un kilometro (o milla) de la vuelta se
        // impone cinco segundos, como el aviso de inicio, con el tiempo de
        // ese tramo. Va detras del corral y del descanso -que mandan mas- y
        // cualquier cambio de pagina lo quita (avanzar lo da por visto).
        var parcialEn = _estado.parcialEn;
        if (parcialEn > 0 && parcialEn != _parcialVisto) {
            if (Sys.getTimer() < parcialEn + AVISO_MS) {
                _parcial(dc, cx, cy, h, radio, vuelta);
                return;
            }
            _parcialVisto = parcialEn;
        }

        // El indice se protege antes de indexar: si un cambio de ajustes desde
        // el telefono acorta la lista a mitad de carrera, se vuelve a la
        // primera pagina en vez de leer fuera.
        var orden = _estado.ordenPaginas as Lang.Array<Lang.Number>;
        if (_pagina >= orden.size()) { _pagina = 0; }
        var id = orden[_pagina];
        if (id == PAGINA_MARGEN) {
            _paginaMargen(dc, cx, cy, h, radio, vuelta, r);
        } else if (id == PAGINA_DATOS) {
            _paginaDatos(dc, cx, cy, w, h);
        } else if (id == PAGINA_DATOS_VUELTA) {
            _paginaDatosVuelta(dc, cx, cy, w, h, vuelta, r);
        } else if (id == PAGINA_TUYO) {
            _paginaTuyo(dc, cx, cy, h, radio, vuelta);
        } else if (id == PAGINA_RELOJ) {
            _paginaReloj(dc, cx, cy, h, radio);
        } else {
            _paginaVuelta(dc, cx, cy, h, radio, vuelta, r);
        }

        _migas(dc, cx, h, orden.size());
    }

    // Si toca ensenar el corral a quien sigue en el circuito: cinco
    // segundos cada vez que se cruza un umbral nuevo (3, 2, 1), igual que el
    // aviso de inicio de vuelta. El umbral se busca como en el tic de las
    // vibraciones: el mas profundo ya cruzado, para que mirar el reloj a
    // falta de un minuto no encadene los tres.
    function _corralPasajero(vuelta, r) {
        if (vuelta != _vueltaDelCorral) {
            _vueltaDelCorral = vuelta;
            _umbralMostrado = -1;
        }
        var umbral = -1;
        for (var i = 0; i < RaceState.AVISOS_CORRAL.size(); i++) {
            if (r <= RaceState.AVISOS_CORRAL[i]) { umbral = i; }
        }
        if (umbral > _umbralMostrado) {
            _umbralMostrado = umbral;
            _corralHasta = Sys.getTimer() + AVISO_MS;
        }
        if (_corralHasta > 0 && Sys.getTimer() < _corralHasta) { return true; }
        _corralHasta = 0;
        return false;
    }

    // --- pantallas ---

    // El corral, la pantalla que se impone en los ultimos tres minutos. A tres
    // y dos minutos -amarillo y naranja- es un aro ancho del color sobre el
    // fondo del tema: se ve el color de un vistazo con casi toda la pantalla
    // en el fondo, que en AMOLED con el tema oscuro es la esquina de la que
    // sale la bateria. Solo el ultimo minuto se llena de rojo de esquina a
    // esquina: es el aviso mas urgente y el mas breve, y ahi el gasto se
    // justifica. El rojo pleno es igual en los dos temas, y su texto va en
    // negro, que sobre el rojo contrasta mas que el blanco.
    //
    // La cuenta grande es el tiempo a la campana, en la fuente mas gruesa;
    // arriba, "A la linea"; abajo, la vuelta que esa campana abre.
    function _corral(dc, cx, cy, h, radio, vuelta, r, aviso) {
        var etiqueta = _s[:lap] + " " + (vuelta + 1).format("%d");
        if (aviso == Gfx.COLOR_RED) {
            // El ultimo minuto: la cuenta en la fuente mas grande y gruesa
            // que da el reloj, y todo en negro, que sobre el rojo pleno
            // contrasta mas que el blanco.
            dc.setColor(aviso, aviso);
            dc.clear();
            _txt(dc, cx, _yArriba(cy, h), Gfx.FONT_XTINY, Gfx.COLOR_BLACK, _s[:toTheLine]);
            _txt(dc, cx, cy, Gfx.FONT_NUMBER_THAI_HOT, Gfx.COLOR_BLACK, Fmt.reloj(r));
            _txt(dc, cx, _ySub(cy, h), Gfx.FONT_XTINY, Gfx.COLOR_BLACK, etiqueta);
            return;
        }
        dc.setColor(Tema.fondo(), Tema.fondo());
        dc.clear();
        _aroAncho(dc, cx, cy, radio, aviso);
        _txt(dc, cx, _yArriba(cy, h), Gfx.FONT_XTINY, Tema.legible(aviso),
             _s[:toTheLine]);
        _txt(dc, cx, cy, Gfx.FONT_NUMBER_HOT, Tema.legible(aviso), Fmt.reloj(r));
        _txt(dc, cx, _ySub(cy, h), Gfx.FONT_XTINY, Tema.tenue(), etiqueta);
    }

    // El descanso, la contraparte del corral: la vuelta esta hecha. Un aro
    // ancho verde sobre el fondo -misma economia de bateria que el corral
    // de tres y dos minutos-, con el tiempo a la proxima campana en grueso y,
    // debajo, lo acumulado: vueltas cerradas y kilometros.
    function _descanso(dc, cx, cy, h, radio, vuelta, r) {
        dc.setColor(Tema.fondo(), Tema.fondo());
        dc.clear();
        _aroAncho(dc, cx, cy, radio, Tema.verde());
        var completadas = _completadas(vuelta);
        _txt(dc, cx, _yArriba(cy, h), Gfx.FONT_XTINY, Tema.verde(), _s[:rest]);
        _txt(dc, cx, cy, Gfx.FONT_NUMBER_HOT, Tema.verde(), Fmt.reloj(r));
        _txt(dc, cx, _ySub(cy, h), Gfx.FONT_XTINY, Tema.tenue(),
             completadas.format("%d") + " " + _s[:laps]);
        _txt(dc, cx, _yPie(cy, h), Gfx.FONT_XTINY, Tema.tenue(),
             Fmt.distancia(completadas * _estado.kmPorVuelta) + " " + Fmt.unidad());
    }

    // El aro ancho compartido por el descanso y el corral de tres y dos
    // minutos: un anillo grueso del color pegado al borde, con el centro del
    // fondo. Se dibuja algo mas adentro que los aros finos para que el grosor
    // no se salga de la esfera. (Empezo en 14, subio a 21 y en el reloj real
    // se veia demasiado: quedo un cuarto mas fino, en 16.)
    function _aroAncho(dc, cx, cy, radio, color) {
        _arco(dc, cx, cy, radio - 6, 1.0, color, 16);
    }

    // El calentamiento: el tramo previo a la primera campana, como pantalla
    // unica. No es la vuelta 1 -en el FIT queda en su propio tramo- y por
    // eso la esfera lo dice. La cuenta a la salida en grueso, la hora de la
    // campana debajo, y al pie la hora del dia con la bateria.
    function _calentamiento(dc, cx, cy, h, radio, r) {
        _arco(dc, cx, cy, radio, 1.0, Tema.apagado(), 4);
        _txt(dc, cx, _yArriba(cy, h), Gfx.FONT_XTINY, Tema.tenue(), _s[:warmup]);
        _txt(dc, cx, cy, Gfx.FONT_NUMBER_HOT, Tema.tinta(), Fmt.reloj(r));

        if (_estado.campana0 != null) {
            var g = Time.Gregorian.info(new Time.Moment(_estado.campana0),
                                        Time.FORMAT_SHORT);
            _txt(dc, cx, _ySub(cy, h), Gfx.FONT_XTINY, Gfx.COLOR_ORANGE,
                 _s[:start] + " " + _horaTexto(g.hour, g.min));
        }

        // La hora con la bateria, del texto largo al corto segun quepa en la
        // cuerda de la esfera a esa altura: en el fenix 5 (240 px) "12:07 PM
        // · Battery 50%" se salia por los dos lados. Primero cae la palabra
        // y, si ni asi, la bateria entera.
        var reloj = Sys.getClockTime();
        var hora = _horaTexto(reloj.hour, reloj.min);
        var bateria = Sys.getSystemStats().battery;
        var yPie = _yPie(cy, h);
        var opciones = [ hora ];
        if (bateria != null) {
            var pct = bateria.format("%d") + "%";
            opciones = [ hora + " · " + _s[:battery] + " " + pct,
                         hora + " · " + pct, hora ];
        }
        var cabe = _cuerda(dc, cx, cy, yPie, Gfx.FONT_XTINY);
        var linea = opciones[opciones.size() - 1];
        for (var i = 0; i < opciones.size(); i++) {
            if (dc.getTextWidthInPixels(opciones[i], Gfx.FONT_XTINY) <= cabe) {
                linea = opciones[i];
                break;
            }
        }
        _txt(dc, cx, yPie, Gfx.FONT_XTINY, Tema.tenue(), linea);

        // El check del GPS: verde cuando el reloj ya fijo posicion, gris
        // mientras busca. Es lo que se mira de reojo antes de la salida.
        var colorGps = _gpsListo() ? Tema.verde() : Tema.tenue();
        var yGps = _yPie2(cy, h);
        _check(dc, cx - (h * 5 / 100), yGps, h, colorGps);
        _txt(dc, cx + (h * 3 / 100), yGps, Gfx.FONT_XTINY, colorGps, "GPS");
    }

    // El ancho util de una linea de texto centrada en y: la cuerda del
    // circulo de la esfera en el borde del texto mas alejado del centro, con
    // un poco de aire. En pantallas no redondas, el ancho entero.
    function _cuerda(dc, cx, cy, y, fuente) {
        var w = dc.getWidth();
        if (Sys.getDeviceSettings().screenShape != Sys.SCREEN_SHAPE_ROUND) {
            return w;
        }
        var r = w / 2;
        var dy = (y - cy).abs() + (dc.getFontHeight(fuente) / 2);
        if (dy >= r) { return 0; }
        return (2 * Math.sqrt((r * r) - (dy * dy))).toNumber() - (w * 6 / 100);
    }

    function _gpsListo() {
        var info = Position.getInfo();
        return info != null && info.accuracy != null
            && info.accuracy >= Position.QUALITY_USABLE;
    }

    // Una palomita dibujada a mano: las fuentes numericas del reloj no traen
    // el caracter, y un simbolo que a veces sale y a veces no, no es simbolo.
    function _check(dc, x, y, h, color) {
        var u = h * 15 / 1000;
        if (u < 4) { u = 4; }
        dc.setPenWidth(3);
        dc.setColor(color, Gfx.COLOR_TRANSPARENT);
        dc.drawLine(x - u, y, x - (u / 3), y + u);
        dc.drawLine(x - (u / 3), y + u, x + u, y - u);
    }

    // La hora del dia como la quiere el reloj: "6:34 AM" o "18:34".
    function _horaTexto(hora, minuto) {
        if (Sys.getDeviceSettings().is24Hour) {
            return hora.format("%d") + ":" + minuto.format("%02d");
        }
        var marca = hora < 12 ? "AM" : "PM";
        var h12 = hora % 12;
        if (h12 == 0) { h12 = 12; }
        return h12.format("%d") + ":" + minuto.format("%02d") + " " + marca;
    }

    // El aviso de inicio de vuelta: cinco segundos en cada campana, con el
    // numero de la vuelta que arranca. Aro naranja ancho, como el resto de
    // los estados que se imponen.
    function _avisoInicio(dc, cx, cy, h, radio, vuelta) {
        _aroAncho(dc, cx, cy, radio, Gfx.COLOR_ORANGE);
        _txt(dc, cx, _yArriba(cy, h), Gfx.FONT_XTINY, Tema.tenue(),
             _s[:lapStarts]);
        _txt(dc, cx, cy - (h * 12 / 100), Gfx.FONT_XTINY, Gfx.COLOR_ORANGE,
             _s[:lap]);
        _txt(dc, cx, cy + (h * 6 / 100), Gfx.FONT_NUMBER_HOT, Tema.tinta(),
             vuelta.format("%d"));
        _txt(dc, cx, _yPie(cy, h), Gfx.FONT_XTINY, Tema.tenue(),
             (_estado.duracionVuelta / 60).format("%d") + " min · "
             + Fmt.distancia(_estado.kmPorVuelta) + " " + Fmt.unidad());
    }

    // El parcial: la pantalla emergente del kilometro (o milla) que se acaba
    // de completar en la vuelta. Un aro fino de la tinta, el tiempo de ese
    // tramo en grueso -que en un kilometro es a la vez el ritmo- y, debajo,
    // cual es ("3 km") y en que vuelta se va. Si el tramo no tiene tiempo
    // -se cruzaron dos de golpe- la cifra grande es el propio parcial.
    function _parcial(dc, cx, cy, h, radio, vuelta) {
        _arco(dc, cx, cy, radio, 1.0, Tema.tinta(), 4);
        var cual = _estado.parcialNumero.format("%d") + " " + Fmt.unidad();
        _txt(dc, cx, _yArriba(cy, h), Gfx.FONT_XTINY, Tema.tenue(), _s[:split]);
        if (_estado.parcialSegundos != null) {
            _txt(dc, cx, cy, Gfx.FONT_NUMBER_HOT, Tema.tinta(),
                 Fmt.reloj(_estado.parcialSegundos));
            _txt(dc, cx, _ySub(cy, h), Gfx.FONT_XTINY, Tema.verde(), cual);
        } else {
            _txt(dc, cx, cy, Gfx.FONT_NUMBER_HOT, Tema.tinta(), cual);
        }
        _txt(dc, cx, _yPie(cy, h), Gfx.FONT_XTINY, Tema.tenue(),
             _s[:lap] + " " + vuelta.format("%d") + " · "
             + Fmt.reloj(_estado.segundosEnLaVuelta()));
    }

    // El rotulo de arriba presenta la cifra ("Proxima salida") y debajo va que
    // se esta haciendo ("Vuelta 7 · corriendo" o "· De descanso"). El corral
    // ya no llega aqui: se intercepta en onUpdate y se impone a pantalla
    // completa antes de dibujar ninguna pagina.
    function _paginaVuelta(dc, cx, cy, h, radio, vuelta, r) {
        var descansando = _estado.marcada();

        // El aro se vacia con la hora: lo que queda de aro es lo que queda de
        // vuelta. Es la misma cifra del centro, legible sin leer.
        var corral = Fmt.colorCorral(r);
        _arco(dc, cx, cy, radio, r.toFloat() / _estado.duracionVuelta,
              corral == null ? Gfx.COLOR_ORANGE : corral, 7);

        _txt(dc, cx, _yArribaAlta(cy, h), Gfx.FONT_XTINY, Tema.tenue(),
             _s[:nextStart]);
        _txt(dc, cx, _yCifra(cy, h), Gfx.FONT_NUMBER_MEDIUM, Tema.tinta(),
             Fmt.reloj(r));
        _txt(dc, cx, _ySubAlta(cy, h), Gfx.FONT_XTINY, Tema.tinta(),
             _s[:lap] + " " + vuelta.format("%d") + " · "
             + (descansando ? _s[:rest] : _s[:running]));
    }

    function _paginaMargen(dc, cx, cy, h, radio, vuelta, r) {
        var km = _estado.kmEnLaVuelta();
        var objetivo = _estado.kmObjetivo();
        var margen = _estado.margenSegundos();
        var vaSobrado = (margen != null && margen >= 0);

        // Dos aros. Fuera, gris, el tiempo consumido. Dentro, en color, la
        // distancia recorrida. Si el de dentro adelanta al de fuera se llega
        // antes de la campana, y eso se ve sin leer un solo digito. En la
        // vuelta 0 no hay tiempo consumido ni distancia: ningun aro.
        if (vuelta >= 1) {
            // En los ultimos tres minutos el aro del tiempo toma el color del
            // corral: el aviso sigue a la vista sin tapar la cifra.
            var corral = Fmt.colorCorral(r);
            _arco(dc, cx, cy, radio, 1.0 - (r.toFloat() / _estado.duracionVuelta),
                  corral == null ? Tema.tenue() : corral, 7);
            if (km != null && objetivo > 0) {
                _arco(dc, cx, cy, radio - 11, km / objetivo,
                      vaSobrado ? Tema.verde() : Gfx.COLOR_RED, 5);
            }
        }

        _txt(dc, cx, _yArribaAlta(cy, h), Gfx.FONT_XTINY, Tema.tenue(),
             vuelta < 1 ? _s[:warmup] : _s[:margin]);

        if (margen == null) {
            // El guion dura ahora lo que tarda el reloj en medir el primer
            // minuto de la vuelta: sin distancia no hay ritmo, y sin ritmo no
            // hay nada que proyectar. A partir de ahi la cifra ya sale, aunque
            // se asiente durante el primer kilometro (ver ritmoParaMargen).
            _txt(dc, cx, _yCifra(cy, h), Gfx.FONT_NUMBER_MEDIUM, Tema.tenue(),
                 "--:--");
        } else {
            _txt(dc, cx, _yCifra(cy, h), Gfx.FONT_NUMBER_MEDIUM,
                 vaSobrado ? Tema.verde() : Gfx.COLOR_RED, Fmt.margen(margen));
        }

        // Las dos lineas de contexto: el ritmo, y lo que falta con el tiempo
        // que costara. Son dos ritmos distintos a proposito: el que se
        // ENSENA es el de ahora mismo -quien va a tramos de correr y caminar
        // quiere ver a cuanto va en este tramo; lo pidio un usuario-, y el
        // que se MULTIPLICA por lo que falta es el asentado del yard, el
        // mismo del margen, porque es el que decide si se llega.
        //
        // Hasta la 1.10.0 la primera linea llevaba tambien lo hecho contra
        // el objetivo («4.1 / 6.7 km»), y el mismo usuario pidio quitarlo:
        // estaba tres veces -en el aro de dentro, en la linea de abajo y en
        // la pagina Yard- y le robaba sitio al ritmo. Sin eso el ritmo va
        // solo, un escalon mas grande (TINY, y SMALL con el texto grande),
        // y cabe con su unidad tambien en grande.
        var ritmo = _estado.ritmoActual();
        var ritmoProyectado = _estado.ritmoParaMargen();
        _txt(dc, cx, _ySubAlta(cy, h), Gfx.FONT_TINY, Tema.tenue(),
             Fmt.ritmo(ritmo) + " /" + Fmt.unidad());
        var faltan = null;
        if (km != null && objetivo > 0) {
            faltan = objetivo - km;
            if (faltan < 0) { faltan = 0.0; }
        }
        var linea = _s[:toGo] + " " + Fmt.distancia(faltan) + " " + Fmt.unidad();
        if (faltan != null && ritmoProyectado != null) {
            linea = linea + " ≈ " + Fmt.reloj((faltan * ritmoProyectado).toNumber());
        }
        _txt(dc, cx, _yPieAlta(cy, h), Gfx.FONT_XTINY, Tema.tenue(), linea);
    }

    // La pagina de datos globales: lo de toda la carrera SIN los descansos
    // -distancia, ritmo y pulso son solo de las vueltas- salvo el tiempo,
    // que si lo suma todo, vueltas y descansos. Aro azul con su nombre en
    // la pildora: el azul es el color de lo global, para no confundirla con
    // la gemela de la vuelta.
    function _paginaDatos(dc, cx, cy, w, h) {
        var s = _estado.segundosDeCarrera();
        if (s != null && s < 0) { s = 0; }
        var pulso = _estado.pulsoMedioVueltas();
        _cuadricula(dc, cx, cy, w, h, Gfx.COLOR_BLUE, _s[:total],
            [_s[:distance], _s[:pace], _s[:heartRate], _s[:time]],
            [Fmt.distancia(_estado.kmTotalesDeVueltas()),
             Fmt.ritmo(_estado.ritmoMedioVueltas()),
             pulso == null ? "--" : pulso.format("%d"),
             Fmt.espera(s)]);
    }

    // La gemela de la vuelta en curso: lo recorrido, el ritmo medio de la
    // vuelta -el mismo que alimenta el margen-, el pulso actual y lo que
    // queda a la campana. Aro naranja, el color de la vuelta en toda la app.
    function _paginaDatosVuelta(dc, cx, cy, w, h, vuelta, r) {
        var info = Activity.getActivityInfo();
        var pulso = info == null ? null : info.currentHeartRate;
        _cuadricula(dc, cx, cy, w, h, Gfx.COLOR_ORANGE,
            _s[:lap] + " " + vuelta.format("%d"),
            [_s[:distance], _s[:pace], _s[:heartRate], _s[:remaining]],
            [Fmt.distancia(_estado.kmEnLaVuelta()),
             Fmt.ritmo(_estado.ritmoSegPorKm()),
             pulso == null ? "--" : pulso.format("%d"),
             Fmt.reloj(r)]);
    }

    // La cuadricula que comparten las dos paginas de datos: cuatro cifras de
    // un vistazo en el reparto clasico de Garmin para esfera redonda -uno
    // arriba a lo ancho, dos en el centro, que es donde la esfera es mas
    // ancha y caben lado a lado sin pisarse, y uno abajo-, mas el aro del
    // color de la pagina con su nombre en una pildora montada sobre el aro.
    // Los rotulos y valores van en arrays de cuatro: las VM viejas (enduro)
    // no aceptan metodos de mas de nueve argumentos.
    function _cuadricula(dc, cx, cy, w, h, color, nombre, rotulos, valores) {
        var rs = rotulos as Lang.Array<Lang.String>;
        var vs = valores as Lang.Array<Lang.String>;
        var radio = (w < h ? w : h) / 2 - 6;

        dc.setPenWidth(4);
        dc.setColor(color, Gfx.COLOR_TRANSPARENT);
        dc.drawCircle(cx, cy, radio);

        // La pildora: el fondo corta el aro por detras del texto. Se mide con
        // la fuente que de verdad se dibuja, que con el texto grande es TINY.
        var fn = Tema.fuente(Gfx.FONT_XTINY);
        var dim = dc.getTextDimensions(nombre, fn) as Lang.Array<Lang.Number>;
        var pw = dim[0] + 18;
        var ph = dim[1] + 2;
        var py = cy - radio + (h * 8 / 100);
        dc.setColor(Tema.fondo(), Gfx.COLOR_TRANSPARENT);
        dc.fillRoundedRectangle(cx - pw / 2, py - ph / 2, pw, ph, ph / 2);
        dc.setPenWidth(2);
        dc.setColor(color, Gfx.COLOR_TRANSPARENT);
        dc.drawRoundedRectangle(cx - pw / 2, py - ph / 2, pw, ph, ph / 2);
        _txt(dc, cx, py, fn, color, nombre);

        // Las lineas del marco, tenues: son mueble, no dato.
        var yArriba = cy - (h * 8 / 100);
        var yAbajo = cy + (h * 15 / 100);
        dc.setPenWidth(1);
        dc.setColor(Tema.apagado(), Gfx.COLOR_TRANSPARENT);
        dc.drawLine(cx - (w * 36 / 100), yArriba, cx + (w * 36 / 100), yArriba);
        dc.drawLine(cx - (w * 36 / 100), yAbajo, cx + (w * 36 / 100), yAbajo);
        dc.drawLine(cx, yArriba, cx, yAbajo);

        // Los de arriba y abajo tienen la cuerda de la esfera; los dos del
        // centro se reparten el ancho y no pueden pisarse.
        _campo(dc, cx, cy - (h * 30 / 100), h, rs[0], vs[0], w * 70 / 100);
        _campo(dc, cx - (w * 22 / 100), cy - (h * 5 / 100), h, rs[1], vs[1], w * 42 / 100);
        _campo(dc, cx + (w * 22 / 100), cy - (h * 5 / 100), h, rs[2], vs[2], w * 42 / 100);
        _campo(dc, cx, cy + (h * 18 / 100), h, rs[3], vs[3], w * 70 / 100);
    }

    // Un campo de la pagina de datos: el rotulo pequeno y la cifra debajo,
    // ninguno mas ancho que su hueco.
    function _campo(dc, x, yRotulo, h, rotulo, valor, ancho) {
        _txtAncho(dc, x, yRotulo, Gfx.FONT_XTINY, Tema.tenue(), rotulo, ancho);
        _txtAncho(dc, x, yRotulo + (h * 11 / 100), Gfx.FONT_NUMBER_MILD,
                  Tema.tinta(), valor, ancho);
    }

    // Lo acumulado. Arriba, sin etiqueta, el tiempo que se lleva en carrera:
    // en una backyard esa cifra es la que se cuenta luego, y no cabe confundirla
    // con nada mas.
    // Con la vuelta en curso ya marcada, cuenta como completada: el corredor
    // cruzo la meta aunque la hora no haya cerrado. En la vuelta 0 no hay
    // nada completado; sin el tope, la cuenta daba -1.
    function _completadas(vuelta) {
        if (vuelta < 1) { return 0; }
        return (vuelta - 1) + (_estado.marcada() ? 1 : 0);
    }

    function _paginaTuyo(dc, cx, cy, h, radio, vuelta) {
        var completadas = _completadas(vuelta);
        // Antes de la campana de salida el tiempo de carrera es negativo; en
        // esta pagina eso se escribe como cero, no como una cuenta atras.
        var s = _estado.segundosDeCarrera();
        if (s != null && s < 0) { s = 0; }
        _txt(dc, cx, _yArribaAlta(cy, h), Gfx.FONT_XTINY, Tema.tenue(),
             _s[:total]);
        _txt(dc, cx, _yCifra(cy, h), Gfx.FONT_NUMBER_MEDIUM, Tema.tinta(),
             completadas.format("%d"));
        _txt(dc, cx, _ySubAlta(cy, h), Gfx.FONT_XTINY, Tema.tinta(),
             _s[:lapsDone]);
        _txt(dc, cx, _yPieAlta(cy, h), Gfx.FONT_XTINY, Tema.tenue(),
             Fmt.espera(s) + " · "
             + Fmt.distancia(completadas * _estado.kmPorVuelta) + " "
             + Fmt.unidad());
    }

    // La hora del dia y la bateria. En una carrera de treinta horas, saber si
    // la bateria aguanta la noche es informacion de carrera, no un lujo. La
    // hora obedece al formato del reloj; el am/pm va abajo, pequeno, porque
    // las fuentes numericas grandes no tienen letras.
    function _paginaReloj(dc, cx, cy, h, radio) {
        var reloj = Sys.getClockTime();
        var hora = reloj.hour;
        var marca = null;
        if (!Sys.getDeviceSettings().is24Hour) {
            marca = hora < 12 ? "AM" : "PM";
            hora = hora % 12;
            if (hora == 0) { hora = 12; }
        }

        _txt(dc, cx, _yArribaAlta(cy, h), Gfx.FONT_XTINY, Tema.tenue(),
             _s[:clock]);
        _txt(dc, cx, _yCifra(cy, h), Gfx.FONT_NUMBER_MEDIUM, Tema.tinta(),
             hora.format("%d") + ":" + reloj.min.format("%02d"));

        // La bateria en rojo por debajo del 20 %: a esa altura ya es un dato
        // que decide si se cambia el modo de energia o se busca el cargador.
        var bateria = Sys.getSystemStats().battery;
        var poca = bateria != null && bateria <= 20;
        _txt(dc, cx, _ySubAlta(cy, h), Gfx.FONT_XTINY,
             poca ? Gfx.COLOR_RED : Tema.tinta(),
             bateria == null ? _s[:battery]
                             : _s[:battery] + " " + bateria.format("%d") + "%");
        _txt(dc, cx, _yPieAlta(cy, h), Gfx.FONT_XTINY, Tema.tenue(), marca);
    }

    // --- piezas de dibujo ---

    // Dos geometrias. La de siempre, con la cifra en el centro exacto, para
    // las pantallas que se imponen (corral, descanso, aviso, calentamiento):
    // ahi la cifra va en la fuente mas gruesa y manda ella.
    function _yArriba(cy, h) { return cy - (h * 22 / 100); }
    function _ySub(cy, h)    { return cy + (h * 16 / 100); }
    function _yPie(cy, h)    { return cy + (h * 27 / 100); }
    function _yPie2(cy, h)   { return cy + (h * 35 / 100); }

    // Y la alta, para las paginas de una cifra (Yard, Margen, Total, Reloj):
    // la cifra sube un poco del centro, donde sobraba aire, y las dos lineas
    // de contexto bajan hacia la mitad de la esfera, que es donde la cuerda
    // es ancha y caben enteras tambien con el texto grande. Lo sugirio el
    // usuario del Forerunner 255: en la 1.9.0 solo le crecia la cifra.
    function _yArribaAlta(cy, h) { return cy - (h * 27 / 100); }
    function _yCifra(cy, h)      { return cy - (h * 7 / 100); }
    function _ySubAlta(cy, h)    { return cy + (h * 12 / 100); }
    function _yPieAlta(cy, h)    { return cy + (h * 24 / 100); }

    // Un texto centrado en (x, y). La fuente que llega es la de siempre; con
    // el texto grande sube un escalon, y si asi no cabe en la cuerda de la
    // esfera a esa altura vuelve a la de siempre: mejor pequeno que cortado.
    function _txt(dc, x, y, fuente, color, texto) {
        if (texto == null) { return; }
        var f = Tema.fuente(fuente);
        if (f != fuente) {
            var cabe = _cuerda(dc, dc.getWidth() / 2, dc.getHeight() / 2, y, f)
                     - (2 * (x - (dc.getWidth() / 2)).abs());
            if (dc.getTextWidthInPixels(texto, f) > cabe) { f = fuente; }
        }
        dc.setColor(color, Gfx.COLOR_TRANSPARENT);
        dc.drawText(x, y, f, texto,
                    Gfx.TEXT_JUSTIFY_CENTER | Gfx.TEXT_JUSTIFY_VCENTER);
    }

    // Lo mismo, con un ancho maximo propio en vez de la cuerda: para los
    // campos de la cuadricula, que se reparten la esfera entre varios.
    function _txtAncho(dc, x, y, fuente, color, texto, ancho) {
        if (texto == null) { return; }
        var f = Tema.fuente(fuente);
        if (f != fuente && dc.getTextWidthInPixels(texto, f) > ancho) {
            f = fuente;
        }
        dc.setColor(color, Gfx.COLOR_TRANSPARENT);
        dc.drawText(x, y, f, texto,
                    Gfx.TEXT_JUSTIFY_CENTER | Gfx.TEXT_JUSTIFY_VCENTER);
    }

    // Connect IQ mide los angulos con el cero a las tres en punto y creciendo
    // en sentido antihorario. Aqui siempre se dibuja desde las doce y hacia la
    // derecha, que es como se lee un reloj.
    function _arco(dc, cx, cy, radio, fraccion, color, grosor) {
        if (fraccion == null || fraccion <= 0) { return; }

        // El barrido se redondea a grados enteros aqui, y no al final, porque
        // drawArc solo entiende grados enteros. Haciendolo al final, un aro
        // casi lleno acababa en el mismo grado en que empieza y desaparecia
        // justo despues de la campana, que es cuando mas lleno deberia verse.
        var grados = (360 * fraccion).toNumber();
        if (grados < 1) { grados = 1; }
        if (grados > 359) { grados = 359; }

        // El angulo final se normaliza a 0-360: sin esto un aro de mas de un
        // cuarto de vuelta acaba en grados negativos.
        var fin = 90 - grados;
        while (fin < 0) { fin += 360; }
        dc.setPenWidth(grosor);
        dc.setColor(color, Gfx.COLOR_TRANSPARENT);
        dc.drawArc(cx, cy, radio, Gfx.ARC_CLOCKWISE, 90, fin);
    }

    // Dibuja una pagina suelta con datos de muestra: la vuelta 8 con la
    // hora a medio consumir. Es para el catalogo de pantallas de los
    // ajustes, donde el corredor la ve entera antes de decidir si la
    // activa. Lo que necesita actividad (km, ritmo, pulso) sale con
    // guiones, que para reconocer la pantalla basta.
    function dibujarPagina(dc, id) {
        var w = dc.getWidth();
        var h = dc.getHeight();
        var cx = w / 2;
        var cy = h / 2;
        var radio = (w < h ? w : h) / 2 - 6;
        dc.setColor(Tema.fondo(), Tema.fondo());
        dc.clear();
        var vuelta = 8;
        var r = (_estado.duracionVuelta * 2) / 5;
        if (id == PAGINA_MARGEN) {
            _paginaMargen(dc, cx, cy, h, radio, vuelta, r);
        } else if (id == PAGINA_DATOS) {
            _paginaDatos(dc, cx, cy, w, h);
        } else if (id == PAGINA_DATOS_VUELTA) {
            _paginaDatosVuelta(dc, cx, cy, w, h, vuelta, r);
        } else if (id == PAGINA_TUYO) {
            _paginaTuyo(dc, cx, cy, h, radio, vuelta);
        } else if (id == PAGINA_RELOJ) {
            _paginaReloj(dc, cx, cy, h, radio);
        } else {
            _paginaVuelta(dc, cx, cy, h, radio, vuelta, r);
        }
    }

    // Con una sola pagina visible no hay nada que navegar y las migas sobran.
    function _migas(dc, cx, h, n) {
        if (n < 2) { return; }
        var y = h - (h * 7 / 100);
        var paso = 9;
        var x0 = cx - (paso * (n - 1) / 2);
        for (var i = 0; i < n; i++) {
            dc.setColor(i == _pagina ? Tema.tinta() : Tema.apagado(),
                        Gfx.COLOR_TRANSPARENT);
            dc.fillCircle(x0 + (i * paso), y, 2);
        }
    }
}
