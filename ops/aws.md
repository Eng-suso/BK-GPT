# Il pilota su AWS

Deciso da Sohayb il 2026-12-22: il pilota parte su AWS, non più sulla VM Oracle. L'architettura non cambia: una
macchina, Docker Compose, traffico solo dal tunnel Cloudflare. Qui c'è cosa creare e come dimostrare che è chiuso
(SEC-19, 20, 22, 23). Avvio e aggiornamento dell'app: [README.md](README.md) § Produzione.

## Cosa creare

| Cosa | Scelta | Perché |
|---|---|---|
| Macchina | EC2 arm64 con **32 GB** (`r7g.xlarge`), scelta da Sohayb il 2026-12-25 | event log fino a 1 GB e due log grandi aperti insieme ([misure](../docs/launch/benchmark-file-grandi.md)). L'immagine è già `linux/arm64` |
| In alternativa | EC2 arm64 con **16 GB** (`t4g.xlarge`) | tutto funziona, con limiti più bassi sugli event log. I container chiedono fino a 13,2 GB: 8 non bastano |
| Regione | nell'UE, la stessa per macchina e bucket | dati dei clienti. Da scrivere anche in `docs/compliance/fornitori-e-invii-dati.md` |
| Disco | EBS `gp3`, 100 GB, cifrato. Mentre legge un file da 1 GB ne servono fino a 6 liberi | prima di creare la macchina: EC2 → Settings → *Always encrypt new EBS volumes* |
| Rete | security group **senza regole in ingresso**, uscita libera: la limita `egress`, dentro Docker (SEC-25) | entra solo `cloudflared`, che apre lui la connessione |
| Accesso | Session Manager, ruolo con la sola `AmazonSSMManagedInstanceCore`, nessuna chiave SSH | niente porta 22 e ogni accesso resta registrato |
| Metadati | IMDSv2 `required`, hop limit **1** | un container compromesso non può prendere le credenziali della macchina |
| Backup | bucket S3 privato, con versioni | un backup sovrascritto o cancellato si recupera |

Sui 32 GB si aggiunge un file al comando di avvio, `-f docker-compose.32gb.yml` ([README.md](README.md) § Produzione). Si
può cambiare macchina in ogni momento: i dati stanno sul disco, e cambia solo quel file. I log già caricati oltre il limite
dei 16 GB restano conservati, ma lì analizzarli può superare la memoria.

Costo: a differenza della VM Oracle gratuita, questa si paga a ore. Guardare il prezzo della regione scelta prima di
crearla, e mettere un avviso in AWS Budgets.

## Il bucket dei backup

- *Block all public access* attivo, versioning attivo, cifratura predefinita (SSE-S3).
- Lifecycle: scadenza a 35 giorni, versioni non correnti dopo altri 7. È l'unica pulizia: chi scrive i backup non può
  cancellare.
- Un utente IAM solo per scrivere, con questa policy. Chi entra nella macchina non può leggere né cancellare i backup:

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Effect": "Allow",
    "Action": ["s3:PutObject", "s3:AbortMultipartUpload"],
    "Resource": "arn:aws:s3:::<bucket>/prod/*"
  }]
}
```

Una chiave IAM fissa e non il ruolo della macchina: con hop limit 1 i container non vedono il ruolo, ed è voluto.
Per il ripristino servono credenziali diverse, che leggono: si usano solo in quel momento ([backup/README.md](backup/README.md)).

## Le password

- Il file `ops/.env` sta solo sulla macchina, `chmod 600`, proprietario chi lancia Docker. Una copia in un password
  manager, mai nel repository o in chat.
- La chiave privata dei backup non sta mai sulla macchina.
- Accesso alla console AWS con MFA, e nessuna chiave dell'utente root.

## La prova

In AWS CloudShell, dopo aver copiato `ops/aws_check.py`:

```bash
python3 aws_check.py --region <regione> --instance i-... --bucket <bucket>
```

Solo letture. Ogni riga deve dire `PASS`: l'output è l'evidenza per la checklist. Lo script non vede tre cose, da
verificare a mano:

- **TLS:** `https://<dominio>/health/ready` risponde, e in Cloudflare *Always Use HTTPS* è attivo.
- **Backup:** `docker inspect --format '{{.State.Health.Status}}' delir-backup` dice `healthy`, e un ripristino di prova
  riesce.
- **Memoria:** dopo un'ora d'uso con fonti vere, `docker stats` lontano dai limiti.
