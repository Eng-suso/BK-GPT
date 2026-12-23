# Il servizio di backup: pg_dump della stessa versione del server (Postgres 16),
# age per cifrare, rclone per portare il file fuori dalla VM.
#
#   docker build -t delir-backup ops/backup
FROM pgvector/pgvector:pg16@sha256:e6d8e5e37ceb25639628e11ca011b90ff6f2b7beb9c2698b2575f3b0038a4c30

# `upgrade`: le correzioni di Debian uscite dopo l'immagine di base. `gosu` serve al server, qui no.
RUN apt-get update \
    && apt-get upgrade -y \
    && rm -f /usr/local/bin/gosu \
    && apt-get install -y --no-install-recommends age rclone python3 ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --chmod=0755 backup.sh restore.sh run.sh /backup/
# python3 intero, non -minimal: manifesto e controllo di salute usano json.
WORKDIR /backup

# Lo stesso utente dell'app (10001): legge i file caricati e, in un ripristino, li
# riscrive di sua proprieta' (`backup` in Debian esiste gia'). Un volume nuovo prende il proprietario di queste cartelle.
RUN useradd --system --uid 10001 --home-dir /backup delir \
    && mkdir -p /status /appdata /restore-appdata \
    && chown delir /status /appdata /restore-appdata
USER delir

# Ne' segreti ne' chiavi nell'immagine: tutto arriva dall'ambiente. La chiave
# privata age non entra mai qui: serve solo per ripristinare, fuori dalla VM.
ENTRYPOINT ["/backup/run.sh"]
CMD ["schedule"]
