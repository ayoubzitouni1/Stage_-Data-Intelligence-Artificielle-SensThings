# T3-Shield — Plan B pour la démonstration live

Objectif : ne jamais interrompre la présentation devant le jury. Chaque panne a une parade qui **continue la démonstration en direct** en dernier recours, avec, dans tous les cas, la vidéo de secours pré-enregistrée comme filet final.

**Règle d'or : avoir la vidéo de 2 minutes (`DEMO_STORYBOARD.md`) exportée sur une clé USB et lisible hors ligne.** Si tout échoue, elle seule suffit à montrer le travail.

---

## Diagnostic rapide (à faire dans l'ordre, ~30 secondes)

```powershell
# 1. Docker Desktop tourne-t-il ?
docker ps

# 2. Les process Python attendus sont-ils là ?
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Select-Object ProcessId, CommandLine
```

On doit voir : `main_dashboard` (8000), `main_ingestion` (8001), `main_websocket` (8002), `main_worker`, et éventuellement `demo.main` (8100) et `simulator.main`.

---

## Panne 1 — Le backend ne démarre pas du tout

**Symptôme** : aucune commande `uvicorn` ne répond, erreurs Python au lancement.

**Parade immédiate** : basculer sur le **serveur de démonstration seul** (`app.demo.main`, port 8100) — il ne dépend **ni de MongoDB ni de Redis**, c'est le module le plus robuste du projet (conçu explicitement pour ça, voir l'en-tête de `app/demo/main.py`). Toute la démonstration live (voir `LIVE_DEMO_PLAN.md`) peut se dérouler avec ce seul serveur.

```powershell
cd t3-shield-backend
..\.venv\Scripts\python.exe -m uvicorn app.demo.main:app --port 8100
```

Si même ceci échoue : lancer la vidéo de secours et expliquer oralement l'architecture à partir des diapositives de soutenance.

## Panne 2 — MongoDB indisponible

**Symptôme** : `main_dashboard`/`main_ingestion`/`main_worker` plantent au démarrage ou timeoutent.

**Vérification** : `sc query MongoDB` doit indiquer `RUNNING`. Sinon : `net start MongoDB` (invite PowerShell en administrateur).

**Parade si MongoDB refuse de repartir** : abandonner le tableau de bord de production, rester entièrement sur le serveur de démonstration (port 8100). Dire simplement : *« Le tableau de bord de production a un souci technique de dernière minute, je vous montre le moteur sur mon serveur de démonstration, qui est strictement le même code. »*

## Panne 3 — Redis indisponible

**Symptôme** : `docker ps` ne montre pas `t3-redis`, ou le dashboard log une erreur de connexion Redis.

```powershell
# Si Docker Desktop n'est pas lancé :
Start-Process "C:\Program Files\Docker\Docker\Docker Desktop.exe"
# Attendre ~15-20 s qu'il soit prêt, puis :
docker start t3-redis
```

**Parade si ça ne suffit pas à temps** : même repli que la panne 2 — serveur de démonstration seul (aucune dépendance Redis).

## Panne 4 — Données absentes ou aberrantes (dates anciennes, compteurs à zéro)

**Symptôme** : le tableau de bord affiche des anomalies vieilles de plusieurs semaines, ou aucune donnée du tout.

```powershell
cd t3-shield-backend
..\.venv\Scripts\python.exe -m scripts.seed_demo --wipe-data
# PUIS redémarrer dashboard-api et ingestion-api (cache de permissions en mémoire)
```

**Parade si pas le temps de relancer proprement** : ignorer le tableau de bord de production, se concentrer sur le serveur de démonstration (port 8100) dont les données sont générées à la volée par les scénarios, jamais périmées.

## Panne 5 — Une anomalie ne se déclenche pas pendant la démo live

**Symptôme** : clic sur un scénario, rien n'apparaît dans le panneau Anomalies.

**Causes déjà rencontrées et écartées à l'avance** : les scénarios ont une graine fixe (`random.seed(42)`), donc si ça a fonctionné pendant la répétition, ça fonctionnera pendant la présentation — **sauf** si le serveur de démonstration a été redémarré entre-temps sans relancer `build_scenarios()` correctement (peu probable, c'est appelé à chaque clic).

**Parade immédiate** : cliquer sur **« ▶ Run Demo »** (tous les scénarios) plutôt que sur un scénario isolé — si un seul scénario semble ne pas répondre, le rejeu complet donnera quand même un résultat riche à commenter. En dernier recours, cliquer sur **« Réinitialiser »** puis réessayer une seule fois.

## Panne 6 — Le WebSocket / flux temps réel ne s'affiche pas

**Symptôme** : le panneau « Flux temps réel » du tableau de bord de production reste vide ou indique « déconnecté ».

**Impact réel** : mineur — aucune fonctionnalité de détection n'en dépend, seul l'affichage temps réel est concerné.

**Parade** : ignorer ce panneau et continuer sur les autres écrans (KPIs, tableau des anomalies, qui sont chargés par API classique, indépendante du WebSocket) — dire simplement *« le flux temps réel a un délai, mais toutes les données sont bien là »* en pointant le tableau des anomalies qui, lui, se met à jour au rechargement.

## Panne 7 — Le simulateur de trafic échoue au login (erreur 403)

**Cause connue** (déjà rencontrée pendant la préparation) : `SIMULATOR_API_URL` pointe vers le mauvais service. Les vérificateurs se connectent via l'**API d'ingestion**, pas via l'API du tableau de bord.

**Correction** :
```powershell
$env:SIMULATOR_API_URL = "http://127.0.0.1:8001/api/v1/ingest"
$env:SIMULATOR_INGEST_URL = "http://127.0.0.1:8001/api/v1/ingest"
$env:MONGODB_URI = "mongodb://127.0.0.1:27017/t3shield"
..\.venv\Scripts\python.exe -m app.simulator.main
```

**Parade si pas le temps de corriger** : le tableau de bord de production reste consultable même sans trafic simulé actif (il affiche simplement moins de mouvement) — basculer sur le serveur de démonstration pour la partie dynamique.

## Panne 8 — Port déjà occupé (« address already in use »)

**Symptôme** : un service refuse de démarrer avec une erreur de bind sur le port.

**Cause** : une instance précédente tourne encore (rencontré pendant la préparation : deux processus `demo.main` simultanés).

```powershell
Get-CimInstance Win32_Process -Filter "Name='python.exe'" | Select-Object ProcessId, CommandLine
Stop-Process -Id <PID_du_process_en_trop> -Force
```

---

## Filet de sécurité final

Dans l'ordre de préférence si tout échoue en direct :

1. **Vidéo de 2 minutes** pré-enregistrée (`DEMO_STORYBOARD.md`), lue depuis une clé USB — ne dépend d'aucun serveur.
2. **Captures d'écran réelles** déjà présentes dans `rapport/figures/application/` (dashboard, plan de salle, scores de risque, explication XAI) — projetables depuis le PDF du rapport ou la présentation PowerPoint, sans lancer aucun serveur.
3. **Explication orale sur diapositives**, en s'appuyant sur les slides 9 à 18 de `soutenance/T3-Shield_Soutenance_Ayoub_Zitouni.pptx`, qui couvrent déjà l'architecture, le moteur, le score de risque et l'explicabilité avec des captures réelles intégrées.

Dans tous les cas, rester factuel : *« Un souci technique m'empêche de vous montrer le système en direct, mais voici exactement ce qu'il produit »* — le jury juge le travail, pas la logistique du jour.
