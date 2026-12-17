# T3-Shield — Analyse du projet pour la vidéo de démonstration

Document de travail. Résultat de l'exploration réelle du dépôt `t3-shield-backend/` et de tests effectifs des services (démarrage, appels API, rejeu de scénarios) le 2026-09-24. Rien ci-dessous n'est déduit du rapport seul — chaque ligne a été vérifiée sur le code ou sur une réponse d'API réelle.

---

## 1. Ce qui existe réellement

Le projet est **un backend unique** (`t3-shield-backend/`, Python/FastAPI) qui expose **quatre services** à partir de la même base de code, plus **deux interfaces web** servies en HTML/JS embarqué (pas de framework front séparé, pas de React/Vue) :

| Interface | Où | Alimentée par | État |
|---|---|---|---|
| **Serveur de démonstration** | `app/demo/main.py`, HTML dans `app/demo/ui.py` | En mémoire, aucune base de données | ✅ Testé, fonctionnel |
| **Tableau de bord superviseur (production)** | `app/main_dashboard.py`, HTML dans `app/static/dashboard.html` | MongoDB + Redis + worker réels | ✅ Testé, fonctionnel |
| **Documentation Swagger** | `/docs` sur le port 8000 (dashboard) et 8001 (ingestion) | Générée automatiquement par FastAPI | ✅ Existe (non testée visuellement ici, mais routes confirmées dans le code) |

### 1.1 Serveur de démonstration (port 8100) — le plus riche pour filmer

Confirmé par lecture de `app/demo/main.py`, `app/demo/ui.py`, `app/demo/scenarios.py` et par appels API réels :

- **14 scénarios étiquetés**, rejouables individuellement (bouton dédié) ou tous ensemble (bouton « ▶ Run Demo ») : `normal`, `offline`, `signal_loss`, `immobility`, `speed`, `jump`, `sharp_turn`, `zone_exit`, `forbidden`, `sensor_fault`, `low_battery`, `inconsistency`, `missing_data`, `behavior`.
- **Plan de salle animé** (canvas 2D) : zone autorisée en vert, zone interdite en rouge, un point + une trace par appareil simulé qui se déplace en temps réel pendant le rejeu.
- **13 règles** appliquées réellement (catalogue vérifié via `GET /api/state` → `rules`).
- **1 modèle ML réellement chargé au démarrage** : un Isolation Forest entraîné automatiquement sur du trafic normal synthétique (confirmé dans les logs : *« isolation_forest fitted on 908 samples »*). Les autres modèles (LOF, One-Class SVM, auto-encodeur) existent dans le code (`app/services/analytics/ml/models.py`) mais **ne sont pas chargés par défaut dans la démo** — seul l'Isolation Forest tourne.
- **Score de risque 0–100** par appareil, avec code couleur (vert normal / jaune elevated / rouge critique), triés du plus élevé au plus faible. Confirmé en direct : le scénario « forbidden » produit un score de **100, niveau critical**, en quelques secondes.
- **Panneau XAI réel** : chaque anomalie est cliquable et déplie une explication factuelle (poids, seuil, valeur mesurée, et pour les anomalies comportementales : moyenne/écart-type de la baseline de l'appareil et z-score). Testé : le scénario `behavior` produit l'explication *« Vitesse 2,57 m/s inhabituelle… baseline 0,44±0,10 m/s, z=20,7 »* — capture déjà présente dans `rapport/figures/application/demo-xai.png`.
- **Chronologie par appareil** (menu déroulant) : fusion télémétrie + anomalies + transitions de risque.
- **Panneau Métriques** (bouton dédié) : précision/rappel/F1/FPR par règle sur les 14 scénarios étiquetés.
- **Export CSV du dataset** (lien de téléchargement direct).
- **Diffusion WebSocket** locale au serveur de démo (journal texte en bas de page).

**Point important, à ne pas confondre** : il n'y a **pas de panneau « Profil comportemental »** dédié dans l'interface de démo. Le profil existe bien côté API (`GET /api/profile/{device}`) et **alimente** l'explication XAI des anomalies comportementales (le z-score et la baseline affichés viennent de là), mais il n'y a pas d'écran séparé qui liste les profils. Dans la vidéo, il faut dire que le profil « nourrit l'explication », pas montrer un écran « Profil » qui n'existe pas.

**Autre point important** : il n'y a **pas de trajectoire séparée** dans l'interface — le plan de salle animé (canvas) *est* la visualisation de trajectoire. Ne pas chercher un onglet « Trajectoire » distinct.

### 1.2 Tableau de bord de production (port 8000) — le vrai produit

Confirmé par lecture de `app/static/dashboard.html` et par connexion réelle (compte `sup.casa` / `T3Shield2026!`, sans MFA) :

- Page de connexion réelle.
- 4 tuiles KPI : Analyses (total), Devices en ligne / hors ligne, Anomalies (total), Anomalies ouvertes, Risque max.
- Tableau **Appareils** : série, centre, état (en ligne / défaut / hors ligne), batterie, température, risque, dernière vue.
- Tableau **Anomalies récentes** : sévérité, règle, appareil, message, case à cocher pour acquitter (fonctionnalité réelle testée : `PATCH /api/v1/anomalies/{id}`).
- Tableau **Dernières analyses de salle**.
- Panneau **Anomalies par sévérité** (barres).
- Panneau **Appareils à risque** (triés par score).
- Panneau **Flux temps réel** (WebSocket) : messages `analysis.new`, `session.update`, etc.

Ce tableau de bord est alimenté soit par le **simulateur de trafic** (`app.simulator.main`, trafic continu réaliste avec ~30 % d'analyses positives), soit par le **rejoueur de scénarios contre l'API réelle** (`app.simulator.scenario_runner`, utilisé dans le rapport §4.9.4 pour `low_battery` et `sensor_fault`).

### 1.3 Ce qui N'EXISTE PAS et qu'il ne faut PAS montrer ni dire

Vérifié par grep exhaustif dans le code — à éviter absolument dans la vidéo et le script oral :

- ❌ **Pas de SHAP ni de LIME.** L'explicabilité est une attribution maison (poids de règle + écarts au profil), pas une bibliothèque XAI standard. Ne jamais dire « SHAP » ou « LIME » en présentant l'écran d'explication.
- ❌ **Pas de heatmap ni de jumeau numérique en production.** Le plan de salle animé n'existe que dans le serveur de démonstration, pas dans le tableau de bord de production. Ne pas dire « le jumeau numérique de production » — c'est une perspective non réalisée (rapport, conclusion).
- ❌ **Pas de LOF, One-Class SVM ou auto-encodeur actifs dans la démo.** Le badge ML de l'interface affichera seulement `ML: isolation_forest`. Ne pas dire « quatre modèles tournent en ce moment » — dire plutôt « quatre modèles sont implémentés, celui utilisé ici est l'Isolation Forest ».
- ❌ **Pas de position réelle des dispositifs.** Toutes les coordonnées (x, y) sont simulées. Le dire explicitement si le jury pose la question, ne pas laisser croire que le GPS/RSSI réel alimente le plan de salle.
- ❌ **Pas de frontend React/Vue séparé.** C'est du HTML/JS servi directement par FastAPI. Ne pas parler de « l'application frontend » comme d'un projet distinct.

---

## 2. Fonctionnalités facilement démontrables (fiables pour la vidéo)

Classées par fiabilité testée :

1. **Scénario « Entrée en zone interdite »** (`forbidden`) — ⭐ le plus fiable et le plus visuel. Déclenche `ZONE_EXIT` (high) + `FORBIDDEN_ZONE` (critical) en moins d'une seconde de temps réel, score de risque → 100/critical instantanément. Testé trois fois, résultat identique à chaque fois.
2. **Scénario « Comportement inhabituel »** (`behavior`) — le plus riche pour l'explicabilité (z-score, baseline). Prend environ 3 secondes à se rejouer (26 étapes). Testé, fonctionne.
3. **Connexion au tableau de bord** (`sup.casa` / `T3Shield2026!`) — pas de MFA, une seule requête. Testé, fiable.
4. **Tableau des appareils** dans le tableau de bord de production — se peuple automatiquement dès que le simulateur tourne (testé, 3 appareils en ligne en moins de 10 s).
5. **Acquittement d'une anomalie** (clic sur ✓) dans le tableau de bord — endpoint testé et fonctionnel.

## 3. Fonctionnalités à éviter en démonstration live (fragiles ou lentes)

- **Rejeu complet des 14 scénarios** (« ▶ Run Demo ») : fonctionne parfaitement mais prend 15 à 25 secondes et remplit le plan de salle de 14 trajectoires superposées — visuellement chargé pour une vidéo de 2 minutes. À réserver pour la démonstration live (3-5 min), pas pour la vidéo.
- **Rejeu de scénarios contre l'API réelle** (`scenario_runner.py`) : fonctionne (confirmé dans le rapport, §4.9.4) mais nécessite d'attendre le prochain passage du worker (jusqu'à 30 s) avant que l'anomalie n'apparaisse dans le tableau de bord — trop lent pour un enregistrement fluide.
- **Panneau Métriques** : intéressant mais textuel/tabulaire, peu visuel pour une vidéo courte — mieux adapté à la démonstration live ou aux questions du jury.
- **Documentation Swagger** : utile pour la démonstration live si le jury demande à voir les API, mais n'apporte rien de visuel pour la vidéo de 2 minutes.

## 4. Problème réel rencontré et sa solution (à appliquer avant l'enregistrement)

En explorant le projet, la base contenait des anomalies accumulées depuis des sessions de test précédentes (certaines dataient de plusieurs semaines : *« Aucune télémétrie depuis 3 001 719 s »*). C'est inoffensif pour le fonctionnement mais **catastrophique visuellement** dans une vidéo (un jury verrait un appareil « hors ligne depuis 34 jours »).

**Solution déjà validée** : le script `scripts/seed_demo.py` accepte un drapeau `--wipe-data` qui vide la télémétrie/les anomalies tout en recréant les comptes et appareils de démo. Cette commande fait partie de l'outillage existant du projet (ce n'est pas une modification du comportement métier) et **doit être exécutée juste avant l'enregistrement** :

```
python -m scripts.seed_demo --wipe-data
```

Puis redémarrer `main_dashboard` et `main_ingestion` (le cache des permissions est en mémoire, TTL 5 min).

## 5. Ordre recommandé pour la vidéo (résumé)

1. Titre (actif : diapositive 1 de la présentation déjà existante, `soutenance/T3-Shield_Soutenance_Ayoub_Zitouni.pptx`)
2. Tableau de bord de production — vue globale (KPIs)
3. Tableau de bord de production — zoom sur un appareil (données IoT réelles)
4. Serveur de démonstration — clic sur « Entrée en zone interdite » puis « Comportement inhabituel »
5. Chronologie de l'appareil `SIM-FORBID` (analyse comportementale dans le temps)
6. Score de risque (zoom sur la barre `FORBID = 100 critical`)
7. Explication XAI (carte `behavior` dépliée : z-score, baseline)
8. Conclusion visuelle

## 6. Risques identifiés pour le jour de l'enregistrement

| Risque | Probabilité | Impact | Parade |
|---|---|---|---|
| Docker Desktop pas démarré → Redis indisponible | Moyenne (déjà rencontré aujourd'hui) | Le dashboard de prod ne démarre pas | Démarrer Docker Desktop 2 min avant, vérifier `docker ps` |
| Ancienne télémétrie encore visible | Élevée si `--wipe-data` oublié | Dates aberrantes à l'écran | Toujours lancer `seed_demo --wipe-data` juste avant |
| Cache de permissions périmé après le seed | Élevée si les services ne sont pas redémarrés | Login refusé ou données incohérentes | Toujours redémarrer `main_dashboard`/`main_ingestion` après le seed |
| Simulateur pointant vers la mauvaise URL de login | Déjà rencontré aujourd'hui (403) | Aucun trafic simulé | Utiliser `SIMULATOR_API_URL=http://127.0.0.1:8001/api/v1/ingest` (pas `:8000`) |
| Port 8100 déjà occupé par une instance précédente | Rencontré aujourd'hui | Nouveau serveur démo refuse de démarrer, ancien état affiché | Vérifier les process avant de relancer (voir DEMO_BACKUP.md) |
| Entraînement du modèle ML au démarrage prend 1-2 s | Faible | Léger délai au premier chargement de la page démo | Ouvrir la page démo 10 s avant de commencer à filmer |
