#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Prende i nove inediti del mese dal foglio di Ricky e li scrive in
raccolta/inediti.json, che il labirinto legge all'apertura della pagina.

Come funziona
-------------
1. Ricky scrive i suoi aforismi in un Foglio Google: una riga per aforisma,
   con MESE (01/2027), NUMERO (da 1 a 9) e AFORISMA.
2. Quel foglio e' pubblicato sul web in formato CSV. L'indirizzo NON sta
   scritto qui: sta nel segreto FOGLIO_INEDITI della repository, e il giro
   notturno lo passa a questo programma come variabile d'ambiente FOGLIO.
   Il codice e' pubblico; l'indirizzo del foglio no.
3. Del foglio si prendono solo le righe del mese in corso. I mesi dopo
   restano nel foglio: sul sito, dove chiunque puo' leggere il file, non
   arriva mai un aforisma prima del suo mese.
4. Si scrive solo se il mese in corso ha tutti e nove gli aforismi. Con
   meno di nove il file resta com'era: meglio i nove del mese prima che un
   labirinto con dei buchi.

Questo programma non fallisce MAI il giro notturno. Se manca il segreto, se
Google non risponde, se il foglio e' scritto storto: lo dice nel registro
ed esce pulito. Un suo errore fermerebbe anche la raccolta degli articoli,
che non c'entra niente.

Si lancia da solo ogni notte (.github/workflows/raccolta.yml).
Per provarlo su un file scaricato, senza scrivere niente:
    python3 raccolta/inediti.py --prova foglio.csv
"""
import csv, io, json, os, re, sys
from datetime import datetime
from urllib.request import Request, urlopen

try:
    from zoneinfo import ZoneInfo
    ORA_ITALIANA = ZoneInfo('Europe/Rome')
except Exception:                       # pragma: no cover
    ORA_ITALIANA = None

QUI = os.path.dirname(os.path.abspath(__file__))
USCITA = os.path.join(QUI, 'inediti.json')


def scrivi_registro(messaggio):
    print('inediti: ' + messaggio, flush=True)


def scarica(indirizzo):
    # Google risponde con un rinvio a un altro indirizzo: urlopen lo segue da se'
    richiesta = Request(indirizzo, headers={
        'User-Agent': 'rickyfarina.it/1.0 (inediti del labirinto)'})
    with urlopen(richiesta, timeout=30) as risposta:
        return risposta.read().decode('utf-8-sig', 'replace')


def mese_da_cella(testo):
    """Il mese come 'MM/AAAA', qualunque cosa ne abbia fatto Google.

       Nel foglio e' scritto come testo, 01/2027. Ma se qualcuno ritocca la
       cella, Google puo' trasformarla in una data e il CSV la restituisce
       come 1/3/2027 (all'italiana, giorno prima), 3/1/2027 (all'americana,
       mese prima) oppure 2027-03-01. Il giorno e' sempre l'uno: e' da li'
       che si capisce in che ordine sono scritti."""
    t = (testo or '').strip()
    m = re.fullmatch(r'(\d{1,2})\s*[/.\-]\s*(\d{4})', t)
    if m:
        mm, aa = int(m.group(1)), int(m.group(2))
        return '%02d/%04d' % (mm, aa) if 1 <= mm <= 12 else None
    m = re.fullmatch(r'(\d{4})-(\d{1,2})-(\d{1,2})', t)
    if m:
        return '%02d/%s' % (int(m.group(2)), m.group(1))
    m = re.fullmatch(r'(\d{1,2})[/.](\d{1,2})[/.](\d{4})', t)
    if m:
        a, b, aa = int(m.group(1)), int(m.group(2)), m.group(3)
        if a == 1 and 1 <= b <= 12:
            return '%02d/%s' % (b, aa)      # 1/3/2027 all'italiana: marzo
        if b == 1 and 1 <= a <= 12:
            return '%02d/%s' % (a, aa)      # 3/1/2027 all'americana: marzo
    return None


def numero_da_cella(testo):
    try:
        n = int(float((testo or '').strip().replace(',', '.')))
    except ValueError:
        return None
    return n if 1 <= n <= 9 else None


def leggi_foglio(testo_csv):
    """Tutte le righe valide del foglio, come {mese: {numero: aforisma}}.
       Le righe di istruzioni in cima si saltano: si comincia dopo
       l'intestazione MESE / NUMERO / AFORISMA."""
    righe = list(csv.reader(io.StringIO(testo_csv)))
    inizio = None
    for i, r in enumerate(righe):
        if r and r[0].strip().upper() == 'MESE':
            inizio = i + 1
            break
    if inizio is None:
        raise ValueError("nel foglio non trovo l'intestazione MESE")
    mesi = {}
    for r in righe[inizio:]:
        r = (r + ['', '', ''])[:3]
        mese, numero, testo = mese_da_cella(r[0]), numero_da_cella(r[1]), r[2].strip()
        if not (mese and numero and testo):
            continue
        mesi.setdefault(mese, {})[numero] = testo
    return mesi


def mese_in_corso():
    adesso = datetime.now(ORA_ITALIANA) if ORA_ITALIANA else datetime.now()
    return '%02d/%04d' % (adesso.month, adesso.year)


def principale(argomenti):
    prova = '--prova' in argomenti
    try:
        if prova:
            percorso = argomenti[argomenti.index('--prova') + 1]
            testo = open(percorso, encoding='utf-8-sig').read()
        else:
            indirizzo = os.environ.get('FOGLIO', '').strip()
            if not indirizzo:
                scrivi_registro('manca il segreto FOGLIO_INEDITI, non faccio niente')
                return
            testo = scarica(indirizzo)
        mesi = leggi_foglio(testo)
    except Exception as e:
        scrivi_registro('non sono riuscito a leggere il foglio (%s), lascio tutto com\'era' % e)
        return

    pieni = sorted(m for m, v in mesi.items() if len(v) == 9)
    scrivi_registro('letti %d mesi con almeno un aforisma; completi: %s'
                    % (len(mesi), ', '.join(pieni) or 'nessuno'))

    questo = mese_in_corso()
    del_mese = mesi.get(questo, {})
    if len(del_mese) < 9:
        mancano = [str(n) for n in range(1, 10) if n not in del_mese]
        scrivi_registro('per %s ce ne sono %d su 9 (mancano i numeri %s): '
                        'lascio quelli che ci sono gia\'' % (questo, len(del_mese), ', '.join(mancano)))
        return

    dati = {'mese': questo, 'inediti': [del_mese[n] for n in range(1, 10)]}
    nuovo = json.dumps(dati, ensure_ascii=False, indent=1) + '\n'
    vecchio = open(USCITA, encoding='utf-8').read() if os.path.exists(USCITA) else ''
    if nuovo == vecchio:
        scrivi_registro('i nove di %s sono gia\' sul sito' % questo)
        return
    if prova:
        scrivi_registro('PROVA, non scrivo niente. Scriverei:\n' + nuovo)
        return
    with open(USCITA, 'w', encoding='utf-8') as f:
        f.write(nuovo)
    scrivi_registro('scritti i nove di %s' % questo)


if __name__ == '__main__':
    principale(sys.argv[1:])
