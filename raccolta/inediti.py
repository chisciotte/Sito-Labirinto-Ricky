#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
I nove inediti del labirinto: dal foglio di Ricky al sito, ogni notte.

Fa due cose:
  - mette i nove del MESE IN CORSO in raccolta/inediti.json, che il
    labirinto legge all'apertura della pagina;
  - mette i MESI PASSATI nell'Archivio del labirinto, nella pagina Aforismi
    (aforismi/index.html), fra i segni <!-- LABIRINTO:INIZIO --> e
    <!-- LABIRINTO:FINE -->.
Ricky scrive e basta: quando un mese finisce, i suoi nove passano
nell'archivio da soli. Nessuno li copia a mano e lui non deve pubblicarli
da nessuna parte.

Come funziona
-------------
1. Ricky scrive i suoi aforismi in un Foglio Google: una riga per aforisma,
   con MESE (01/2027), NUMERO (da 1 a 9) e AFORISMA.
2. Quel foglio e' pubblicato sul web in formato CSV. L'indirizzo NON sta
   scritto qui: sta nel segreto FOGLIO_INEDITI della repository, e il giro
   notturno lo passa a questo programma come variabile d'ambiente FOGLIO.
   Il codice e' pubblico; l'indirizzo del foglio no.
3. Il labirinto cambia solo se il mese in corso ha tutti e nove gli
   aforismi. Con meno di nove restano quelli di prima: meglio i nove del
   mese scorso che un labirinto con dei buchi.
4. Nell'archivio entrano i mesi completi gia' passati, dal piu' recente.
   Mai il mese che il labirinto sta mostrando: quelli si leggono solo li'.
5. Quello che e' entrato nell'archivio non si perde: resta in
   raccolta/inediti-archivio.json anche se un giorno sparisce dal foglio.
   Se invece Ricky corregge un mese passato nel foglio, vale la correzione.
6. Dal foglio non esce MAI un mese futuro: ne' nei file, ne' nella pagina.
   Il sito e' pubblico, e un aforisma non deve arrivarci prima del suo mese.

Questo programma non fallisce MAI il giro notturno. Se manca il segreto, se
Google non risponde, se il foglio e' scritto storto: lo dice nel registro
ed esce pulito. Un suo errore fermerebbe anche la raccolta degli articoli,
che non c'entra niente.

Si lancia da solo ogni notte (.github/workflows/raccolta.yml).
Per provarlo su un file scaricato, senza scrivere niente:
    python3 raccolta/inediti.py --prova foglio.csv
"""
import csv, html, io, json, os, re, sys
from datetime import datetime
from urllib.request import Request, urlopen

try:
    from zoneinfo import ZoneInfo
    ORA_ITALIANA = ZoneInfo('Europe/Rome')
except Exception:                       # pragma: no cover
    ORA_ITALIANA = None

QUI = os.path.dirname(os.path.abspath(__file__))
SITO = os.path.dirname(QUI)
DEL_MESE = os.path.join(QUI, 'inediti.json')
MEMORIA = os.path.join(QUI, 'inediti-archivio.json')
PAGINA = os.path.join(SITO, 'aforismi', 'index.html')
SEGNI = re.compile(r'(<!-- LABIRINTO:INIZIO -->)(.*?)(\n[ \t]*<!-- LABIRINTO:FINE -->)', re.S)
MESI = ['gennaio', 'febbraio', 'marzo', 'aprile', 'maggio', 'giugno', 'luglio',
        'agosto', 'settembre', 'ottobre', 'novembre', 'dicembre']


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


def ordine(mese):
    """'03/2027' -> (2027, 3): per confrontare e ordinare i mesi."""
    mm, aa = mese.split('/')
    return (int(aa), int(mm))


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


def leggi_json(percorso, vuoto):
    try:
        with open(percorso, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return vuoto


def come_html(testo):
    return html.escape(testo, quote=False).replace('\n', '<br>')


def blocco_archivio(memoria, mesi_da_mostrare):
    """L'archivio come sta nella pagina: un cassetto per mese, dal piu'
       recente, nella stessa forma scritta a mano finora."""
    pezzi = []
    for m in mesi_da_mostrare:
        mm, aa = ordine(m)[1], ordine(m)[0]
        voci = '\n'.join('            <li><p>%s</p></li>' % come_html(t)
                         for t in memoria[m])
        pezzi.append(
            '        <details class="mese-blocco">\n'
            '          <summary><span class="mese">%s %d</span>'
            '<span class="segno" aria-hidden="true">+</span></summary>\n'
            '          <ul class="detti">\n%s\n          </ul>\n'
            '        </details>' % (MESI[mm - 1], aa, voci))
    return ('\n' + '\n'.join(pezzi)) if pezzi else ''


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

    questo = mese_in_corso()
    pieni = sorted((m for m, v in mesi.items() if len(v) == 9), key=ordine)
    scrivi_registro('letti %d mesi con almeno un aforisma; completi: %s'
                    % (len(mesi), ', '.join(pieni) or 'nessuno'))

    # ---- il labirinto: i nove del mese in corso
    scritto = leggi_json(DEL_MESE, {})
    nuovo_mese = None
    del_mese = mesi.get(questo, {})
    if len(del_mese) == 9:
        dati = {'mese': questo, 'inediti': [del_mese[n] for n in range(1, 10)]}
        if dati != scritto:
            nuovo_mese = json.dumps(dati, ensure_ascii=False, indent=1) + '\n'
            scritto = dati
    else:
        mancano = [str(n) for n in range(1, 10) if n not in del_mese]
        scrivi_registro('per %s ce ne sono %d su 9 (mancano i numeri %s): '
                        'nel labirinto restano quelli che ci sono gia\''
                        % (questo, len(del_mese), ', '.join(mancano)))
    nel_labirinto = scritto.get('mese')

    # ---- l'archivio: i mesi completi passati, mai quelli futuri
    memoria = leggi_json(MEMORIA, {})
    for m in pieni:
        if ordine(m) < ordine(questo):
            memoria[m] = [mesi[m][n] for n in range(1, 10)]
    memoria = {m: v for m, v in memoria.items() if ordine(m) < ordine(questo)}
    da_mostrare = sorted((m for m in memoria if m != nel_labirinto),
                         key=ordine, reverse=True)
    nuova_memoria = json.dumps(dict(sorted(memoria.items(), key=lambda kv: ordine(kv[0]))),
                               ensure_ascii=False, indent=1) + '\n'
    vecchia_memoria = open(MEMORIA, encoding='utf-8').read() if os.path.exists(MEMORIA) else ''

    pagina_vecchia = open(PAGINA, encoding='utf-8').read() if os.path.exists(PAGINA) else ''
    pagina_nuova = pagina_vecchia
    if SEGNI.search(pagina_vecchia):
        blocco = blocco_archivio(memoria, da_mostrare)
        pagina_nuova = SEGNI.sub(lambda m: m.group(1) + blocco + m.group(3),
                                 pagina_vecchia, count=1)
    else:
        scrivi_registro('nella pagina Aforismi non trovo i segni LABIRINTO: '
                        'l\'archivio non lo tocco')

    # ---- scrittura
    cambi = []
    if nuovo_mese:
        cambi.append((DEL_MESE, nuovo_mese, 'scritti nel labirinto i nove di %s' % questo))
    if nuova_memoria != vecchia_memoria and (memoria or vecchia_memoria):
        cambi.append((MEMORIA, nuova_memoria, 'memoria dell\'archivio aggiornata'))
    if pagina_nuova != pagina_vecchia:
        cambi.append((PAGINA, pagina_nuova, 'archivio nella pagina Aforismi: %s'
                       % (', '.join(da_mostrare) or 'vuoto')))
    if not cambi:
        scrivi_registro('niente da cambiare (nel labirinto: %s; in archivio: %s)'
                        % (nel_labirinto or 'la riserva', ', '.join(da_mostrare) or 'nessun mese'))
        return
    for percorso, contenuto, frase in cambi:
        if prova:
            scrivi_registro('PROVA, non scrivo. ' + frase)
            continue
        with open(percorso, 'w', encoding='utf-8') as f:
            f.write(contenuto)
        scrivi_registro(frase)


if __name__ == '__main__':
    principale(sys.argv[1:])
