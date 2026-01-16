import requests
import time

URL = "http://<IP della VM>/"

rps = 30  # richieste al secondo
interval = 1 / rps

while True:
    start = time.time()
    try:
        requests.get(URL, timeout=1)
    except:
        pass
    elapsed = time.time() - start
    time.sleep(max(0, interval - elapsed))
