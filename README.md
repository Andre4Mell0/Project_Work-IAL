Il funzionamento del progetto e' trattato e provato nel file `report_finale.pdf`

### PREREQUISITI
* sistema operativo: Ubuntu 22.04.5 LTS
* scheda di rete: modalità bridge
* OpenSSH: abilitato, per comodità

### PACCHETTI APT DA INSTALLARE
* apache2
* mysql-server
* php php-mysql
* php-cli
* php-curl
* php-mbstring
* python3
* python3-pip
* fail2ban
* verificare che i servizi Apache, MySQL e Fail2Ban siano avviati e persistenti al reboot

### LIBRERIE DI PYTHON DA INSTALLARETRAMITE PIP
* yagmail
* boto3

### CONFIGURARE LA WEB APP
Copiare le seguenti pagine PHP nella root di Apache, io ho usato `/var/www/html/`:
* index.php
* login.php
* authenticate.php
* dashboard.php
* (tenere a mente, vedi cron) il file di log `/var/log/apache2/access.log` deve poter essere letto dallo script
* i filtri Fail2Ban e lo script dipendono dalla struttura delle richieste della webapp: modificare path o parametri GET/POST richiede l’aggiornamento di molti parametri ed è pertanto sconsigliato

### CONFIGURARE IL DB DI MYSQL
* creazione di un utente MySQL che verrà usato per contattare il DB da PHP; le credenziali andranno in chiaro, scelta consapevole a scopo dimostrativo
* adattare la sezione “3. Connect to your database” nel file `authenticate.php`, in modo che le credenziali e il nome del DB coincidano con i propri
* creare una tabella `users` che abbia almeno i campi: `id`, `username`, `password` (il campo `password` è fuorviante: può essere rinominato `password_hash`, a patto di fare lo stesso nel file `authenticate.php`)
* compilare il DB aggiungendo un `id` (auto increment va bene), `username` e hash bcrypt della password desiderata (io ho usato un fattore di 11)

### CONFIGURARE FAIL2BAN
* mettere i filtri e le jail consegnati nelle directory corrette. I path corretti dei file sono `/etc/fail2ban/` + il nome con cui sono stati consegnati, sostituendo `.` con `/`
  Es: `jail.d.logguard.conf` deve diventare `/etc/fail2ban/jail.d/logguard.conf`
* eseguire un riavvio per garantirne il funzionamento
* (opzionale) personalizzare valori come tempi e tentativi

### CONFIGURARE AWS
* creare un bucket S3 privato
* creare una policy read/write su S3
* creare una policy write su Pinpoint Email, SES e SES v2
* creare due utenze IAM
* associare ciascuna utenza alla rispettiva policy
* usare il comando `aws configure --profile` per entrambe le utenze; io non ho specificato il nome della prima, rendendola default
* verificare le email di mittente e destinatario e crearne le rispettive identità

### CONFIGURARE GMAIL
* creare una mail dedicata agli alert
* generare e annotare una “Password per app” da usare in futuro nello script

### CONFIGURARE LO SCRIPT
* mettere lo script in una directory sicura, come `/opt/monitor/`
* cambiare il path se necessario
* cambiare il nome del profilo AWS IAM usato dallo script e la regione
* cambiare gli indirizzi email
* cambiare la `app_password` di Gmail
* (opzionale) personalizzare valori come tempi e tentativi


### CONFIGURARE CRON
* aggiungere le due linee alla crontab di root
* se non si utilizza root, controllare che non ci siano conflitti di permessi che impediscono allo script di funzionare
* adattare il nome del bucket al proprio
* se la propria utenza IAM dedicata a S3 non è quella di default, adattare il comando `cp`
* (opzionale) personalizzare il tempo del backup

### TESTING
* se si vuole solo testare lo script, ci si può limitare a visitare la pagina di Google Colab (link in `monitor.py`) e seguire i suggerimenti; richiede di generare in precedenza un file `access.log` coerente con la webapp, preferibilmente ricco di entry
* eseguire un reboot completo della macchina
* verificare che `monitor.py` sia avviato
* a seconda di come è stato modificato il file cron, `monitor.py` sta loggando nel file `monitor.log` nella stessa directory
* ottenere l’IP della VM tramite `ip a` o simili
* tramite un altro dispositivo nella rete, contattare il server da un browser, preferibilmente una macchina diversa dall’host in quanto si verrà bannati per *n* minuti
* effettuare abbastanza login errati da generare un alert; il default è 10 in 60 secondi
* rimuovere il ban, attendere il ban time o usare una macchina diversa
* usare uno script custom o lo script `simple_bruteforce.py`, dopo averne corretto l’IP, per generare troppe richieste; il default è 300 in 60 secondi


