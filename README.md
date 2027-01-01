# InnovalOBD2

Applicazione per PC Windows. Legge i codici di guasto OBD-II e alcuni dati motore tramite un adattatore PEAK-System PCAN, di solito un PCAN-USB.

L'interfaccia è in italiano. Se l'adattatore o il driver non ci sono, il programma si apre lo stesso e lo dice chiaramente. Non mostra dati inventati come se fossero letture dell'auto.

## Driver PEAK

1. Scaricare il pacchetto driver Windows dalla pagina PEAK-System: [https://www.peak-system.com/support/downloads/drivers/](https://www.peak-system.com/support/downloads/drivers/) (Device Driver Setup 5.x).
2. Installare il driver **prima** di collegare il PCAN-USB. Il pacchetto include PCAN-Basic (`PCANBasic.dll`).
3. Collegare il PCAN-USB al PC e il cavo OBD alla presa diagnosi del veicolo.
4. In Gestione dispositivi l'adattatore deve comparire senza errori. PCAN-View, incluso nei driver, può verificare che il dispositivo sia visto.

Serve Python 3.10 o successivo a 64 bit, con tcl/tk (incluso nell'installer ufficiale di python.org).

## Avvio

Doppio clic su `Avvia-InnovalOBD2.bat`.

Oppure, dal prompt nella cartella del programma:

```bat
py -3 -m pip install -r requirements.txt
py -3 -m innovalobd2
```

Poi:

1. Quadro del veicolo acceso.
2. Scheda **Collegamento**, pulsante **Collega adattatore**.
3. Scheda **Allarmi** per leggere i codici memorizzati e in attesa. **Cancella codici** chiede conferma.
4. Scheda **Dati motore** per i valori live.
5. Scheda **Grafici e registrazione** per registrare, vedere il grafico e salvare grafico e dati nei file scelti.

La **modalità simulazione** è separata e marcata in arancione. Serve a provare l'interfaccia senza auto. I suoi numeri non sono dati del veicolo.

## Valori e veicolo

L'OBD-II standard non fornisce ogni grandezza su ogni auto. InnovalOBD2 usa solo PID standard. Se l'ECU non risponde, compare: **L'ECU non ha fornito il valore**.

| Valore | Origine | Note |
| --- | --- | --- |
| Giri motore | PID 0x0C | Di solito disponibile |
| Temperatura liquido di raffreddamento | PID 0x05 | Di solito disponibile |
| Coppia erogata | PID 0x62 e 0x63 | I N·m si calcolano solo se arrivano sia la coppia percentuale sia la coppia di riferimento |
| Pressione turbo | PID 0x70 | Solo se l'ECU dichiara il sensore. Molte auto non lo supportano |
| Pressione olio motore | Nessun PID standard | L'app non usa PID del costruttore e non inventa il valore |

Il collegamento prova CAN 11 bit e 29 bit a 500 kbit/s e 250 kbit/s, i casi più comuni per OBD-II su CAN.
