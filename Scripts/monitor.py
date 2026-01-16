import os
import time
import subprocess
import yagmail #non so se la parte di invio di gmail va su colab, probabilmente si, ma e' una precauzione

from threading import Thread, Lock

from botocore.exceptions import ClientError  # Commenta se test
import boto3  # Commenta se test

"""
PER I TEST SU LINUX
copiaincollare da colab a nano, tramite console in ssh, ho avuto problemi di indentazione che possono dare errore
questo codice non dovrebbe in quando funzionante e scaricato direttamente dalla VM tramite scp

PER I TEST SU COLAB
Bisogna ovviamente aggiustare i path e un proprio file access.log

Inoltre, a meno che non si voglia incollare le entry nel file manualmente e aspettare 30s di buffer
e' meglio commentare se linee SEEK.END e usare 0
Facendo poi partire le funzioni separatamente:
- fai partire normalizer() e crea il file normalizzato
- fai partire soli 2 thread poiche alerter() non puo' lavorare senza il dictionary di monitor() 
"""
LOG_FILE = "/var/log/apache2/access.log" # File di log Apache2
#LOG_FILE = "./sample_data/access.log" # Colab
TUPLE_FILE = "./runtime/normalized.log" # File dove andiamo a mettere i log normalizzati

MAX_FAILED_ATTEMPTS = 10  # tentativi entro TIME_BETWEEN_FAILS da considerare per alert
TIME_BETWEEN_FAILS = 60   # il tempo
POST_GET_TIMEOUT = 5  # secondi per associare GET a POST precedente
INACTIVITY_TIMEOUT = 120  # secondi dopo i quali andiamo a dimenticare un ip che ha cannato il login

# cosa molto brutta ma mi serve un alternativa a ses
app_password = "#### #### #### ####" #ofc censurata per pubblicazione



# PREPARAZIONE AMBIENTE
os.makedirs("./runtime", exist_ok=True)

# fondamentalmente inutile adesso, ma nelle vecchie versioni c'erano piu' file che doveva aprire
runtime_files = [TUPLE_FILE]

for file_path in runtime_files:
    if not os.path.exists(file_path):
        open(file_path, "a").close()
        print(f"[INIT] Created missing file: {file_path}")

print("[INIT] Runtime environment ready.")

failed_attempts = {} # lista dei timestamp dei fallimenti
post_cache = {} # timestamp dei POST
lock = Lock()


# NORMALIZER
def normalizer():
    """
    Normalizza i log trasformandoli in tuple:
    (ip, method, path, timestamp)
    """
    os.makedirs("./runtime", exist_ok=True)

    with open(LOG_FILE, "r") as logfile, open(TUPLE_FILE, "a") as out:
        logfile.seek(0, os.SEEK_END)
        #logfile.seek(0, 0) #usa questa riga per il testing

        while True:
            line = logfile.readline()
            if not line:
                time.sleep(0.2)
                continue

            try:
                ip = line.split(" -")[0]

                # timestamp comparabile epoch, grazie ChatGPT
                # prima veniva utilizzato now, che concettualmente funziona perche lo script va in tempo reale, ma non e' troppo corretto
                raw_time = line.split("[", 1)[1].split("]", 1)[0]
                time_struct = time.strptime(raw_time, "%d/%b/%Y:%H:%M:%S %z")
                timestamp = time.mktime(time_struct)
                request = line.split('"')[1]
                method, path, *_ = request.split()

            except (IndexError, ValueError):
                #vuoto, tanto non succede
                continue
                
            out.write(f"('{ip}', '{method}', '{path}', {timestamp})\n")
            #invio immediatamente per evitare problemi col buffer
            out.flush()
            #visto che il prind va redirezionato verso un file monitor.log nel cron andiamo effettivamente a loggare il tutto
            print(f"[NORMALIZER] New Entry: ('{ip}', '{method}', '{path}', {timestamp})")

# MONITOR
def monitor():
    """
    Individua tentativi di login falliti correlando POST/GET
    Per evitare il "bug" per cui l'utente decide di ricaricare la pagina dopo il login definiamo un login fallito come
        Una richiesta POST
        Seguita entro POST_GET_TIMEOUT secondi da
        Una richiesta GET
        Con path /login.php?error=invalid

    Fail2Ban rendera' cmq quasi inutile questa cosa
    """
    with open(TUPLE_FILE, "r") as f:
        f.seek(0, os.SEEK_END)
        #logfile.seek(0, 0) # usa questa riga per il testing

        while True:
            line = f.readline()
            if not line:
                time.sleep(0.2)
                continue

            try:
                ip, method, path, timestamp = eval(line.strip())
            except Exception: #nonserve ma lo lascio perche' e' successo in precedenza
                print("[MONITOR] Malformed tuple:", line)
                continue

            # Caso 1: POST /authenticate.php
            if method == "POST" and path == "/authenticate.php":
                post_cache[ip] = timestamp
                print(f"[MONITOR] POST cached for {ip}")

            # Caso 2: GET /login.php?error=invalid
            elif method == "GET" and path == "/login.php?error=invalid":
                if ip in post_cache:
                    delta = timestamp - post_cache[ip]

                    if delta <= POST_GET_TIMEOUT:
                        with lock:
                            failed_attempts.setdefault(ip, []).append(timestamp)
                            if len(failed_attempts[ip]) > MAX_FAILED_ATTEMPTS:
                                failed_attempts[ip].pop(0) 
                                #realisticamente non serve, bisognerebe cambiare approccio, tanto dopo un ip dopo 2 minuti viene dimenticato
                                # per causare un problema dovrebbe fallire max-1 log in costantemente, per moltissime volte 

                            print(f"[MONITOR] FAILED login from {ip} (stored={len(failed_attempts[ip])})")
                    else:
                        print(f"[MONITOR] Expired POST for {ip} (delta={delta:.2f}s)")

                    del post_cache[ip]

                else:
                    #falso positivo
                    print(f"[MONITOR] Ignored GET(error) from {ip} (no matching POST)")

            #Caso 3: tutto il resto
            else:
                print(f"[MONITOR] Ignored event: {(ip, method, path)}")

            # tolgo POST scaduti
            expired = [ip for ip, ts in post_cache.items() if timestamp - ts > POST_GET_TIMEOUT]# ChatGPT
            for ip in expired:
                print(f"[MONITOR] Cleaning expired POST for {ip}")
                del post_cache[ip]

# ALERTER, cambiare il nome
def alerter():
    """
    Controlla i tentativi falliti e invia alert via SES.
    Rimuove IP inattivi da più di 5 minuti.
    """

    # Invio email
    session = boto3.Session(profile_name="projectwork-ses")
    ses_client = session.client("ses", region_name="us-east-1")
    SENDER = "alert.projectwork@gmail.com"
    RECIPIENT = "melloni.7264@gmail.com" # potevo fare un vettore


    while True:
        now = time.time()
        with lock:
            for ip, timestamps in list(failed_attempts.items()):
                #ASSOLUTAMENTE necesario per evitare di crashare sopo il primo alert
                if not timestamps:
                    del failed_attempts[ip]  # rimuovi IP vuoto
                    continue

                # pulizia IP inattivi
                if now - timestamps[-1] > INACTIVITY_TIMEOUT:
                    del failed_attempts[ip]
                    print(f"[ALERTER] Removed inactive IP {ip}", flush=True)
                    continue
                #ingoro se la soglia non e' stata raggiunta
                if len(timestamps) < MAX_FAILED_ATTEMPTS:
                    continue

                delta = timestamps[-1] - timestamps[0]
                if delta <= TIME_BETWEEN_FAILS:
                    subject = f"[ALERT] Possible brute force detected from {ip}"
                    body = (
                        f"Possibile brute force. Fail2Ban provvedera' a bloccare le richieste da questo IP\n\n"
                        f"IP address: {ip}\n"
                        f"Tentativi Falliti: {MAX_FAILED_ATTEMPTS}\n"
                        f"Time window: {delta:.2f} seconds\n"
                        f"Timestamp: {timestamps[-1]}\n"
                    )


                    print(f"[ALERTER] POSSIBLE BRUTE FORCE from {ip} ({MAX_FAILED_ATTEMPTS} attempts in {delta:.2f}s)", flush=True)
                    # TUTTA LA PROSSIMA SEZIONE E' DA COMMENTARE SE SI VUOLE ESEGUIRE IL TESTING SU COLAB
                    # """
                    #--------------------------------------------------------------------------------------------
                    # INVIO EMAIL (GMAIL)
                    try:
                        yag = yagmail.SMTP(user=SENDER, password=app_password)
                        yag.send(to=RECIPIENT, subject=subject, contents=body)
                        print(f"[ALERTER] GMAIL ALERT SENT for {ip}", flush=True)
                    except Exception as e:
                        print("[ALERTER] GMAIL ERROR for {ip}: {e.response['Error']['Message']}", flush=True)

                    # INVIO EMAIL (SES
                    try:
                        ses_client.send_email(
                            Source=SENDER,
                            Destination={"ToAddresses": [RECIPIENT]},
                            Message={
                                "Subject": {"Data": subject},
                                "Body": {"Text": {"Data": body}},
                            },
                        )
                        print(f"[ALERTER] SES ALERT EMAIL SENT for {ip}", flush=True)
                    except ClientError as e:
                        print(f"[ALERTER] SES ERROR for {ip}: {e.response['Error']['Message']}", flush=True)
                    #--------------------------------------------------------------------------------------------
                    #"""
                    # svuota lista per non ripetere alert
                    failed_attempts[ip].clear()

        time.sleep(1)

# Personalmente e' meglio fare il testing separatamente
#normalizer()


# faccio partire i thread e li joino
threads = [
    Thread(target=normalizer), #commenta per il testing
    Thread(target=monitor),
    Thread(target=alerter),
]

for t in threads:
    t.start()

for t in threads:
    t.join()
