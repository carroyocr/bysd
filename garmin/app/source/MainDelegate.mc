using Toybox.WatchUi as Ui;
using Toybox.Application as App;

// Botones y gestos durante la carrera.
//
// Se respeta la costumbre de cualquier reloj Garmin de correr, que el corredor
// ya tiene en el dedo: arriba y abajo cambian de pantalla; el boton de abajo a
// la derecha -LAP- marca que la vuelta termino; el de arriba a la derecha
// -START/STOP- para y abre el menu de guardar. Abrir vuelta no lo hace ningun
// boton: lo hace la hora.
//
// En Connect IQ ese LAP llega como onBack y ese START como onSelect, asi que
// lo que aqui parece del reves es justo lo natural en la muneca.
class MainDelegate extends Ui.BehaviorDelegate {

    var _vista;
    var _estado;

    function initialize(vista, estado) {
        BehaviorDelegate.initialize();
        _vista = vista;
        _estado = estado;
    }

    function onNextPage() {
        _vista.avanzar(1);
        Ui.requestUpdate();
        return true;
    }

    function onPreviousPage() {
        _vista.avanzar(-1);
        Ui.requestUpdate();
        return true;
    }

    // Durante el calentamiento el menu de ajustes sigue abierto: la campana
    // de la vuelta 1 no ha sonado y todavia se puede corregir la vuelta.
    // Despues, nada: cambiar la duracion en carrera moveria las campanas.
    // Los tres caminos (onMenu, KEY_MENU cruda, toque sostenido) son los
    // mismos de la linea de salida, por la misma manía del fenix 8.
    function onMenu() {
        var v = _estado.vuelta();
        if (v != null && v == 0) {
            AjustesMenuDelegate.abrir(_estado);
            return true;
        }
        return false;
    }

    // En carrera la pantalla tactil solo cambia de pantalla. En el fenix 8
    // un toque llega primero como onSelect -el START- y deslizar a la
    // derecha como onBack -el LAP-: atenderlos ahi paraba la actividad o
    // marcaba la vuelta con un roce. Por eso onSelect y onBack devuelven
    // false y los botones se atienden aqui, como teclas: KEY_ENTER es START
    // y KEY_ESC es LAP. El toque y los gestos laterales se tragan en onTap
    // y onSwipe. (Tampoco hay onHold: un dedo apoyado no abre menus.)
    function onKey(evento) {
        var tecla = evento.getKey();
        if (tecla == Ui.KEY_MENU) { return onMenu(); }
        if (tecla == Ui.KEY_ENTER) { return _start(); }
        if (tecla == Ui.KEY_ESC) { return _lap(); }
        return false;
    }

    function onSelect() {
        return false;
    }

    // BACK como comportamiento -no como tecla- llega por dos caminos: el
    // roce lateral en la pantalla tactil, y en algunos relojes el propio
    // boton, que el firmware entrega aqui sin pasar por onKey. Devolver
    // false, como antes, dejaba que el sistema hiciera el BACK de siempre:
    // sacar la unica vista y cerrar la app con la actividad grabando. Un
    // usuario de la tienda lo sufrio asi («le bouton back arrete
    // l'activite»). Con sesion grabando se traga SIN marcar vuelta -un roce
    // no es un LAP-; el boton de verdad ya marco en onKey si tocaba. Sin
    // sesion, el BACK de siempre, por lo mismo que en _lap.
    function onBack() {
        var app = App.getApp();
        return app != null && app.grabando();
    }

    function onTap(evento) {
        return true;
    }

    // START/STOP para y abre el menu de guardar, como en cualquier actividad
    // de Garmin. No sale de la app sin preguntar: debajo hay una actividad
    // grabando y una backyard no tiene segunda salida.
    function _start() {
        // Sin sesion grabando no hay nada que guardar ni descartar: el menu
        // solo confundiria. No deberia pasar, pero si pasa, mejor un boton
        // muerto que un menu que no hace nada.
        var app = App.getApp();
        if (app == null || !app.grabando()) { return true; }
        // Los rotulos van como id de recurso, sin loadResource: cargados a
        // mano en este contexto, el Menu2 del fenix 8 los dibujaba en blanco
        // (el menu salia vacio y parecia no hacer nada). Con el id, el menu
        // los resuelve el solo y se ve en los seis idiomas.
        // Durante el calentamiento -START pulsado antes de la hora y la
        // salida real que llega antes de lo que la app espera- el menu
        // ofrece ademas dar la salida ahora: la campana del yard 1 pasa a
        // ser este instante, como en Manual. Va dentro del menu a proposito,
        // para que un roce de START no de la salida.
        var v = _estado.vuelta();
        var calentando = v != null && v == 0;
        var menu = new Ui.Menu2({ :title => calentando ? Rez.Strings.warmup
                                                       : Rez.Strings.endTitle });
        if (calentando) {
            menu.addItem(new Ui.MenuItem(Rez.Strings.startNow, null,
                                         :salirAhora, null));
        }
        menu.addItem(new Ui.MenuItem(Rez.Strings.resume, null, :seguir, null));
        menu.addItem(new Ui.MenuItem(Rez.Strings.save, null, :guardar, null));
        menu.addItem(new Ui.MenuItem(Rez.Strings.discard, null, :descartar, null));
        Ui.pushView(menu, new MenuFinDelegate(_estado), Ui.SLIDE_UP);
        return true;
    }

    // LAP marca que la vuelta termino y empieza el descanso; solo vale el
    // primero de cada vuelta, los demas se ignoran. La vuelta siguiente la
    // abre la hora, no este boton. Devolver true se traga el BACK: durante la
    // carrera no hay retroceso, la unica salida es el menu de START.
    function _lap() {
        var app = App.getApp();
        // La regla de "no hay retroceso" protege la actividad que se esta
        // grabando. Si no hay ninguna -un cierre que se torcio a medias-,
        // tragarse el BACK dejaria al corredor atrapado en una pantalla
        // muerta, sin mas salida que apagar el reloj. Devolver false deja que
        // el sistema haga el BACK de siempre: salir de la app.
        if (app == null || !app.grabando()) { return false; }
        // Con el LAP apagado (modo totalmente automatico) el boton no marca,
        // pero se lo traga igual: el retroceso sigue sin existir en carrera.
        if (!_estado.lapApagado) {
            app.marcarVuelta();
        }
        return true;
    }

    // En los relojes tactiles el gesto hace lo mismo que los botones: quien
    // corre con guantes usa los botones, quien no, desliza.
    function onSwipe(evento) {
        var direccion = evento.getDirection();
        if (direccion == Ui.SWIPE_UP) {
            return onNextPage();
        }
        if (direccion == Ui.SWIPE_DOWN) {
            return onPreviousPage();
        }
        return true;
    }
}

// En este menu y en el de confirmar no hay ni Ui.Confirmation ni timers, y es
// a proposito: el dialogo nativo lo cierra el sistema por su cuenta JUSTO
// DESPUES de que respondemos, y cambiar de vista en ese instante era una
// carrera de tiempos. En el fenix 8 se perdia: el dialogo y la pantalla de
// cierre quedaban dibujando a la vez, alternando en los dos buferes del
// AMOLED, y se veian superpuestos (los aros de guardar y descartar mezclados
// con el cuadro rojo del dialogo). Aqui cada transicion la hacemos nosotros
// y no hay nada que pueda cruzarse: la pantalla de cierre se muestra primero
// y el trabajo de verdad lo hace ella en su onShow.
class MenuFinDelegate extends Ui.Menu2InputDelegate {

    var _estado;

    function initialize(estado) {
        Menu2InputDelegate.initialize();
        _estado = estado;
    }

    function onSelect(item) {
        var id = item.getId();
        if (id == :salirAhora) {
            // Pasa a Manual y vuelve a sellar el ancla en este instante.
            // El resello solo actua si la campana 1 no ha sonado, que es
            // justo cuando el menu ofrecio la opcion; la campana la toca el
            // latido siguiente, que cierra el calentamiento en el FIT.
            App.Properties.setValue("startTime", RaceState.SALIDA_MANUAL);
            _estado.leerAjustes();
            SalidaPickerDelegate.resellar(_estado);
            Ui.popView(Ui.SLIDE_DOWN);
        } else if (id == :guardar) {
            Ui.switchToView(new SalidaView(true), new SalidaDelegate(),
                            Ui.SLIDE_IMMEDIATE);
        } else if (id == :descartar) {
            // Descartar treinta horas por un toque seria imperdonable: es la
            // unica opcion del menu que pide confirmacion.
            var menu = new Ui.Menu2({ :title => Rez.Strings.discardSure });
            menu.addItem(new Ui.MenuItem(Rez.Strings.discardYes, null, :si, null));
            menu.addItem(new Ui.MenuItem(Rez.Strings.discardNo, null, :no, null));
            Ui.pushView(menu, new ConfirmarDescarteDelegate(), Ui.SLIDE_UP);
        } else {
            Ui.popView(Ui.SLIDE_DOWN);
        }
    }

    function onBack() {
        Ui.popView(Ui.SLIDE_DOWN);
    }
}

class ConfirmarDescarteDelegate extends Ui.Menu2InputDelegate {

    function initialize() {
        Menu2InputDelegate.initialize();
    }

    function onSelect(item) {
        if (item.getId() == :si) {
            Ui.switchToView(new SalidaView(false), new SalidaDelegate(),
                            Ui.SLIDE_IMMEDIATE);
        } else {
            Ui.popView(Ui.SLIDE_IMMEDIATE);
        }
    }

    function onBack() {
        Ui.popView(Ui.SLIDE_IMMEDIATE);
    }
}
