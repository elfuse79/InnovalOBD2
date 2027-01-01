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
5. Scheda **Grafici e registrazione** per registrare, vedere il grafico e salvare grafico e dati nei file scelti. Gli assi seguono i valori registrati: giri, coppia, pressioni e temperatura possono essere maggiori di 1 e, dove il segnale lo consente, minori di 0.
6. Scheda **Cavo OBD-II** per il collegamento da costruire tra il PEAK e la presa OBD-II, con l'immagine del connettore e la tabella dei pin.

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

## Cavo PEAK e presa OBD-II

Il cavo previsto è il **PCAN-Cable OBD-2** (IPEK-003004): connettore D-Sub a 9 poli verso l'adattatore e spina OBD-II verso il veicolo, 1,0 m, senza resistenze di terminazione.

PEAK assegna di fabbrica solo le linee CAN:

| Segnale | Pin D-Sub PEAK | Pin OBD-II | Sul cavo |
| --- | --- | --- | --- |
| CAN-High | 7 | 6 | Collegato |
| CAN-Low | 2 | 14 | Collegato |
| Massa | 3 e 6 sull'adattatore | 4 e 5 sulla presa del veicolo | Non collegata da PEAK su questo cavo |
| Alimentazione | 1 sull'adattatore, opzionale e non assegnato alla consegna | 16 sulla presa del veicolo | Non collegata da PEAK su questo cavo |

Gli altri contatti della spina OBD sono montati, ma PEAK non li assegna. Nella scheda **Cavo OBD-II** l'immagine mostra il D-Sub del PEAK e la presa OBD-II, con i pin 6 e 14 segnati. Sulla Audi A4 B9 la diagnosi CAN usa questi due pin: D-Sub 7 verso OBD 6, D-Sub 2 verso OBD 14. Il pin 16 resta +12 V della presa e non si collega al PEAK. La tabella riporta gli stessi due fili.
